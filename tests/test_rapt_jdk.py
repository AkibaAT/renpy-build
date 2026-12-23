import hashlib
import importlib
import io
import os
from pathlib import Path
import shutil
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT: Path = Path(__file__).resolve().parents[1]
BUILDLIB: Path = ROOT / "rapt" / "buildlib"


class Failed(Exception):
    pass


class FakeInterface:
    def __init__(self, archive: Path) -> None:
        self.archive = archive
        self.urls: list[str] = []

    def info(self, message: str) -> None:
        pass

    success = info

    def fail(self, message: str) -> None:
        raise Failed(message)

    def download(self, url: str, dest: str) -> None:
        self.urls.append(url)
        shutil.copy(self.archive, dest)

    def background(self, function) -> None:
        function()


class JdkTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.rapt = self.root / "rapt"
        shutil.copytree(BUILDLIB, self.rapt / "buildlib", ignore=shutil.ignore_patterns("__pycache__"))

        self.addCleanup(self.unload)
        path = patch.object(sys, "path", [str(self.rapt / "buildlib"), *sys.path])
        path.start()
        self.addCleanup(path.stop)

    def unload(self) -> None:
        for name in [i for i in sys.modules if i == "rapt" or i.startswith("rapt.")]:
            del sys.modules[name]

    def load(self, system: str = "Linux", machine: str = "x86_64") -> None:
        self.unload()

        with (
            patch("platform.win32_ver", return_value=("11" if system == "Windows" else "", "", "", "")),
            patch("platform.mac_ver", return_value=("15.0" if system == "Darwin" else "", ("", "", ""), "")),
            patch("platform.machine", return_value=machine),
        ):
            self.plat = importlib.import_module("rapt.plat")
            self.install_sdk = importlib.import_module("rapt.install_sdk")

    def make_archive(self) -> Path:
        name = Path(self.plat.java).relative_to(self.rapt / "Jdk").as_posix()
        data = b"java"

        if self.plat.windows:
            archive = self.root / "jdk.zip"
            with zipfile.ZipFile(archive, "w") as zf:
                zf.writestr(name, data)
        else:
            archive = self.root / "jdk.tar.gz"
            with tarfile.open(archive, "w:gz") as tf:
                info = tarfile.TarInfo(name)
                info.size = len(data)
                info.mode = 0o755
                tf.addfile(info, io.BytesIO(data))

        self.plat.jdk_sha256[self.plat.jdk_platform] = hashlib.sha256(archive.read_bytes()).hexdigest()
        return archive

    def test_installs_on_each_platform(self) -> None:
        cases = [
            ("Windows", "AMD64", "x64_windows", ".zip"),
            ("Windows", "ARM64", "x64_windows", ".zip"),
            ("Darwin", "arm64", "aarch64_mac", ".tar.gz"),
            ("Darwin", "x86_64", "x64_mac", ".tar.gz"),
            ("Linux", "x86_64", "x64_linux", ".tar.gz"),
            ("Linux", "aarch64", "aarch64_linux", ".tar.gz"),
        ]

        for system, machine, name, extension in cases:
            with self.subTest(system=system, machine=machine):
                shutil.rmtree(self.rapt / "Jdk", ignore_errors=True)
                self.load(system, machine)
                interface = FakeInterface(self.make_archive())

                self.install_sdk.install_jdk(interface)
                self.install_sdk.install_jdk(interface)

                self.assertEqual(len(interface.urls), 1)
                self.assertIn("%2B", interface.urls[0])
                self.assertIn(f"-jdk_{name}_hotspot_", interface.urls[0])
                self.assertTrue(interface.urls[0].endswith(extension))
                self.assertTrue(Path(self.plat.java).exists())
                self.assertEqual(sorted(os.listdir(self.rapt)), ["Jdk", "buildlib"])

    def test_replaces_other_version(self) -> None:
        self.load()
        other = self.rapt / "Jdk" / "jdk-1.0"
        other.mkdir(parents=True)

        self.install_sdk.install_jdk(FakeInterface(self.make_archive()))

        self.assertFalse(other.exists())
        self.assertTrue(os.access(self.plat.java, os.X_OK))

    def test_rejects_damaged_download(self) -> None:
        self.load()
        archive = self.make_archive()
        archive.write_bytes(b"damaged")

        with self.assertRaisesRegex(Failed, "damaged"):
            self.install_sdk.install_jdk(FakeInterface(archive))

        self.assertEqual(os.listdir(self.rapt), ["buildlib"])

    def test_rejects_unsupported_machine(self) -> None:
        self.load(machine="riscv64")

        with self.assertRaisesRegex(Failed, "type of computer"):
            self.install_sdk.install_jdk(FakeInterface(self.root))

    def test_system_java_is_ignored(self) -> None:
        with patch.dict(os.environ, JAVA_HOME="/system/java"):
            self.load()
            self.assertEqual(self.plat.java_environ()["JAVA_HOME"], self.plat.java_home)
            self.assertEqual(os.environ["JAVA_HOME"], "/system/java")

        self.assertTrue(self.plat.java.startswith(str(self.rapt)))
        self.assertTrue(self.plat.keytool.startswith(str(self.rapt)))


if __name__ == "__main__":
    unittest.main()
