import hashlib
import importlib
import os
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import requests

BUILDLIB = Path(__file__).resolve().parents[1] / "rapt" / "buildlib"


class Failed(Exception):
    pass


class FakeInterface:

    def __init__(self, archive: Path | None = None) -> None:
        self.archive = archive
        self.urls: list[str] = []

    def info(self, message: str) -> None:
        pass

    success = log = info

    def fail(self, message: str) -> None:
        raise Failed(message)

    def download(self, url: str, dest: str) -> None:
        self.urls.append(url)
        assert self.archive is not None
        shutil.copy(self.archive, dest)

    def background(self, function) -> None:
        function()


class JdkTests(unittest.TestCase):

    def setUp(self) -> None:
        tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(tmpdir.cleanup)
        self.root = Path(tmpdir.name)
        self.rapt = self.root / "rapt"
        shutil.copytree(BUILDLIB, self.rapt / "buildlib", ignore=shutil.ignore_patterns("__pycache__"))
        self.addCleanup(self.unload)

        for p in (
            patch.object(sys, "path", [str(self.rapt / "buildlib"), *sys.path]),
            patch.dict(
                os.environ,
                {k: v for k, v in os.environ.items() if k not in ("RAPT_JDK", "RAPT_NO_TERMS", "JAVA_HOME")},
                clear=True,
            ),
        ):
            p.start()
            self.addCleanup(p.stop)

    def unload(self) -> None:
        for name in [i for i in sys.modules if i == "rapt" or i.startswith("rapt.")]:
            del sys.modules[name]

    def load(self, *, win: bool = False, mac: bool = False, machine: str | None = None) -> None:
        self.unload()
        if machine is None:
            machine = "arm64" if mac else "x86_64"
        with (
            patch("platform.win32_ver", return_value=("10", "", "", "") if win else ("", "", "", "")),
            patch("platform.mac_ver", return_value=("15.0", ("", "", ""), "") if mac else ("", ("", "", ""), "")),
            patch("platform.machine", return_value=machine),
        ):
            self.plat = importlib.import_module("rapt.plat")
            self.install_sdk = importlib.import_module("rapt.install_sdk")

    def make_fake_jdk(
        self,
        directory: Path,
        javac_ver: str | None = "21.0.5",
        java_ver: str | None = "21.0.5",
        keytool: bool = True,
    ) -> Path:
        bin_dir = directory / "bin"
        bin_dir.mkdir(parents=True, exist_ok=True)
        for name, body in (
            ("javac", f'echo "javac {javac_ver}"' if javac_ver else None),
            ("java", f'echo \'openjdk version "{java_ver}" 2026-01-01\' >&2' if java_ver else None),
            ("keytool", "exit 0" if keytool else None),
        ):
            if body is not None:
                script = bin_dir / name
                script.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
                script.chmod(script.stat().st_mode | stat.S_IXUSR)
        return directory

    def make_archive(self, version: str | None = None) -> Path:
        version = version or self.plat.jdk_version.split("+", 1)[0]
        home = f"jdk-{self.plat.jdk_version}"
        archive = self.root / "jdk.tar.gz"
        with tempfile.TemporaryDirectory() as staging:
            jdk = self.make_fake_jdk(Path(staging) / home, version, version)
            with tarfile.open(archive, "w:gz") as tf:
                tf.add(jdk, arcname=home)
        self.plat.jdk_sha256[self.plat.jdk_platform] = hashlib.sha256(archive.read_bytes()).hexdigest()
        return archive

    @unittest.skipIf(sys.platform == "win32", "uses POSIX shell scripts for fake JDK binaries")
    def test_install_downloads_and_reuses_bundled_jdk(self) -> None:
        self.load()
        iface = FakeInterface(self.make_archive())
        self.install_sdk.install_jdk(iface)
        self.install_sdk.install_jdk(iface)

        version = self.plat.jdk_version
        major = version.split(".", 1)[0]
        expected_url = (
            f"https://github.com/adoptium/temurin{major}-binaries/releases/download/"
            f"jdk-{version.replace('+', '%2B')}/OpenJDK{major}U-jdk_x64_linux_hotspot_{version.replace('+', '_')}.tar.gz"
        )
        self.assertEqual(iface.urls, [expected_url])
        self.assertEqual(sorted(os.listdir(self.rapt)), ["Jdk", "buildlib"])

    def test_install_cleans_up_on_bad_checksum(self) -> None:
        self.load()
        bad = self.root / "bad.tar.gz"
        bad.write_bytes(b"damaged")
        with self.assertRaisesRegex(Failed, "damaged"):
            self.install_sdk.install_jdk(FakeInterface(bad))
        self.assertEqual(os.listdir(self.rapt), ["buildlib"])

    def test_install_preserves_original_error_when_unlink_fails(self) -> None:
        self.load()
        bad = self.root / "bad.tar.gz"
        bad.write_bytes(b"damaged")
        with patch("rapt.install_sdk.os.unlink", side_effect=PermissionError("locked")):
            with self.assertRaisesRegex(Failed, "damaged"):
                self.install_sdk.install_jdk(FakeInterface(bad))

    def test_normalize_java_home(self) -> None:
        self.load()
        shared = self.root / "shared-jdk"
        nested = self.make_fake_jdk(shared / f"jdk-{self.plat.jdk_version}")
        self.assertEqual(self.plat.normalize_java_home(str(shared)), str(nested))

        older_shared = self.root / "older-shared-jdk"
        older_nested = self.make_fake_jdk(older_shared / "jdk-21.0.10+7")
        self.assertEqual(self.plat.normalize_java_home(str(older_shared)), str(older_nested))

        ambiguous = self.root / "ambiguous-jdk"
        self.make_fake_jdk(ambiguous / "jdk-21.0.9+1")
        self.make_fake_jdk(ambiguous / "jdk-21.0.10+7")
        self.assertEqual(self.plat.normalize_java_home(str(ambiguous)), str(ambiguous))

        self.load(mac=True)
        mac_bundle = self.root / "temurin-21.jdk"
        mac_home = self.make_fake_jdk(mac_bundle / "Contents" / "Home")
        self.assertEqual(self.plat.normalize_java_home(str(mac_bundle)), str(mac_home))

    def test_interface_call_yes_raises_on_failure(self) -> None:
        self.load()
        interface_mod = importlib.import_module("rapt.interface")
        iface = interface_mod.Interface()
        with self.assertRaises(subprocess.CalledProcessError):
            iface.call([sys.executable, "-c", "import sys; sys.exit(2)"], yes=True)

    def test_interface_download_streams_and_cleans_up_on_error(self) -> None:
        self.load()
        interface_mod = importlib.import_module("rapt.interface")

        class TestInterface(interface_mod.Interface):
            def fail(self, prompt: str) -> None:
                raise Failed(prompt)

        class FakeResponse:
            def __init__(self, chunks, status_error: Exception | None = None, stream_error: Exception | None = None):
                self.chunks = chunks
                self.status_error = status_error
                self.stream_error = stream_error

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def raise_for_status(self) -> None:
                if self.status_error is not None:
                    raise self.status_error

            def iter_content(self, chunk_size: int = 1):
                for chunk in self.chunks:
                    yield chunk
                if self.stream_error is not None:
                    raise self.stream_error

        iface = TestInterface()
        dest = self.root / "downloaded.bin"

        with patch.object(requests, "get", return_value=FakeResponse([b"abc", b"", b"def"])) as get_mock:
            iface.download("https://example.invalid/jdk.tar.gz", str(dest))
        get_mock.assert_called_once_with("https://example.invalid/jdk.tar.gz", stream=True, timeout=60)
        self.assertEqual(dest.read_bytes(), b"abcdef")

        dest.unlink()
        with (
            patch.object(
                requests,
                "get",
                return_value=FakeResponse([b"partial"], stream_error=requests.RequestException("cut off")),
            ),
            self.assertRaisesRegex(Failed, "cut off"),
        ):
            iface.download("https://example.invalid/jdk.tar.gz", str(dest))
        self.assertFalse(dest.exists())

        with (
            patch.object(
                requests,
                "get",
                return_value=FakeResponse([], status_error=requests.HTTPError("404")),
            ),
            self.assertRaisesRegex(Failed, "404"),
        ):
            iface.download("https://example.invalid/missing.tar.gz", str(dest))
        self.assertFalse(dest.exists())

    def test_jdk_platform_mapping_and_unsupported_arch(self) -> None:
        for kwargs, expected in (
            ({"win": True, "machine": "AMD64"}, "x64_windows"),
            ({"win": True, "machine": "ARM64"}, "x64_windows"),
            ({"mac": True, "machine": "arm64"}, "aarch64_mac"),
            ({"mac": True, "machine": "x86_64"}, "x64_mac"),
            ({"machine": "aarch64"}, "aarch64_linux"),
            ({"machine": "riscv64"}, "riscv64_linux"),
        ):
            with self.subTest(expected=expected):
                self.load(**kwargs)
                self.assertEqual(self.plat.jdk_platform, expected)

        self.load(machine="riscv64")
        iface = FakeInterface()
        with self.assertRaisesRegex(Failed, "can't download a JDK"):
            self.install_sdk.install_jdk(iface)
        self.assertEqual(iface.urls, [])

    def test_install_extracts_windows_zip_archive(self) -> None:
        self.load(win=True, machine="ARM64")
        home = f"jdk-{self.plat.jdk_version}"
        archive = self.root / "jdk.zip"
        with ZipFile(archive, "w") as zf:
            for name in ("java.exe", "javac.exe", "keytool.exe"):
                zf.writestr(f"{home}/bin/{name}", "stub")
        self.plat.jdk_sha256[self.plat.jdk_platform] = hashlib.sha256(archive.read_bytes()).hexdigest()

        iface = FakeInterface(archive)
        with patch.object(self.install_sdk, "check_java") as check_mock:
            self.install_sdk.install_jdk(iface)

        version = self.plat.jdk_version
        major = version.split(".", 1)[0]
        expected_url = (
            f"https://github.com/adoptium/temurin{major}-binaries/releases/download/"
            f"jdk-{version.replace('+', '%2B')}/OpenJDK{major}U-jdk_x64_windows_hotspot_{version.replace('+', '_')}.zip"
        )
        self.assertEqual(iface.urls, [expected_url])
        check_mock.assert_called_once()
        self.assertEqual(sorted(os.listdir(self.rapt)), ["Jdk", "buildlib"])
        self.assertTrue((self.rapt / "Jdk" / home / "bin" / "javac.exe").is_file())

    @unittest.skipIf(sys.platform == "win32", "uses POSIX shell scripts for fake JDK binaries")
    def test_check_java_validation(self) -> None:
        for name, javac_ver, java_ver, keytool, pattern in (
            ("old", "1.8.0_402", "1.8.0_402", True, "not supported"),
            ("new", "26", "26", True, "not supported"),
            ("mismatch", "25", "21", True, "same major version"),
            ("no-javac", None, "21.0.5", True, "javac"),
            ("no-keytool", "21.0.5", "21.0.5", False, "keytool"),
        ):
            with self.subTest(name=name):
                jdk = self.make_fake_jdk(self.root / name, javac_ver, java_ver, keytool)
                with patch.dict(os.environ, RAPT_JDK=str(jdk)):
                    self.load()
                    with self.assertRaisesRegex(Failed, pattern):
                        self.install_sdk.install_jdk(FakeInterface())

    def test_configuration_precedence(self) -> None:
        env_jdk = self.make_fake_jdk(self.root / "env-jdk")
        file_jdk = self.make_fake_jdk(self.root / "file-jdk")
        system_jdk = self.make_fake_jdk(self.root / "sys-jdk")
        (self.rapt / "jdk.txt").write_text(f"{file_jdk}\n", encoding="utf-8")

        with patch.dict(os.environ, RAPT_JDK=str(env_jdk)):
            self.load()
            self.assertEqual(self.plat.jdk_mode, "custom")
            self.assertEqual(self.plat.java_home, str(env_jdk))
            env = self.plat.java_environ()
            self.assertEqual(env["JAVA_HOME"], str(env_jdk))
            self.assertEqual(env["PATH"].split(os.pathsep)[0], str(env_jdk / "bin"))

        self.plat.refresh_jdk()
        self.assertEqual(self.plat.jdk_mode, "custom")
        self.assertEqual(self.plat.java_home, str(file_jdk))

        (self.rapt / "jdk.txt").write_text("system\n", encoding="utf-8")
        with patch.dict(os.environ, JAVA_HOME=str(system_jdk)):
            self.plat.refresh_jdk()
            self.assertEqual(self.plat.jdk_mode, "system")
            self.assertEqual(self.plat.java_home, str(system_jdk))

        (self.rapt / "jdk.txt").unlink()
        self.plat.refresh_jdk()
        self.assertEqual(self.plat.jdk_mode, "bundled")
        self.assertEqual(self.plat.java_home, self.plat.bundled_java_home)


if __name__ == "__main__":
    unittest.main()
