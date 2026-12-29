import argparse
import io
import os
import shlex
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from renpybuild.context import Context
from tasks import live2d, rapt, renios, steam, toolchain


class TaskTests(unittest.TestCase):

    def setUp(self) -> None:
        tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(tmpdir.cleanup)
        self.root = Path(tmpdir.name)
        env = patch.dict(os.environ, RENPY_BUILD_TMP="tmp")
        env.start()
        self.addCleanup(env.stop)
        self.tars = self.root / "tars"

    def context(self, platform: str = "linux", arch: str = "x86_64") -> Context:
        return Context(platform, arch, self.root, argparse.Namespace())

    def test_live2d_archive_selection_and_build(self) -> None:
        self.tars.mkdir(parents=True)
        (self.tars / "CubismSdkForNative-5-r.4.1.zip").touch()
        (self.tars / "CubismSdkForNative-5-r.10-beta.1.zip").touch()
        newest = self.tars / "CubismSdkForNative-5-r.10.zip"
        with ZipFile(newest, "w") as zf:
            zf.writestr("CubismSdkForNative-5-r.10/Core/include/Live2DCubismCore.h", "h")

        self.assertEqual(live2d.find_cubism_zip(self.context()), newest)

        c = self.context()
        c.set_names("arch", "build", "live2d")
        live2d.build(c)
        self.assertEqual(c.path("{{ install }}/cubism/Core/include/Live2DCubismCore.h").read_text(), "h")

        with patch.object(c, "run") as run_mock:
            live2d.build(c)
            run_mock.assert_not_called()

        for p in self.tars.iterdir():
            p.unlink()
        live2d.build(c)
        self.assertFalse(c.path("{{ install }}/cubism").exists())

    def test_steam_cleans_stale_artifacts_without_sdk(self) -> None:
        host = self.context("host", "host")
        host.set_names("host", "unpack_sdk", "steam")
        arch = self.context("linux", "x86_64")
        arch.set_names("arch", "build", "steam")

        self.tars.mkdir(parents=True)
        archive = self.tars / steam.sdk
        with ZipFile(archive, "w") as zf:
            zf.writestr("sdk/dummy", "steam")

        steam.unpack_sdk(host)
        self.assertEqual(host.path("{{ install }}/steam/sdk/dummy").read_text(), "steam")
        with patch.object(steam.zipfile, "ZipFile") as zip_mock:
            steam.unpack_sdk(host)
            zip_mock.assert_not_called()

        archive.unlink()
        for path in (
            host.path("{{ pytmp }}/steam/steamapi.py"),
            host.path("{{ renpy }}/steamapi.py"),
            arch.path("{{ dlpa }}/libsteam_api.so"),
        ):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()

        steam.unpack_sdk(host)
        steam.build(arch)
        self.assertFalse(host.path("{{ install }}/steam").exists())
        self.assertFalse(host.path("{{ pytmp }}/steam").exists())
        self.assertFalse(host.path("{{ renpy }}/steamapi.py").exists())
        self.assertFalse(arch.path("{{ dlpa }}/libsteam_api.so").exists())

    def test_rapt_copy_excludes_local_state(self) -> None:
        source = self.root / "rapt"
        for rel in (
            "android.py",
            "prototype/renpyandroid/src/main/java/org/renpy/android/Constants.java",
            "Jdk/bin/java",
            "Sdk/tools",
            "jdk.txt",
            "android.keystore",
            "project/local.properties",
            "prototype/.gradle/cache",
        ):
            p = source / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.touch()

        for directory in (
            f"markupsafe-{rapt.markupsafe_version}/src/markupsafe",
            f"jinja2-{rapt.jinja_version}/jinja2",
        ):
            (self.root / "tmp/source" / directory).mkdir(parents=True)

        c = self.context("host", "host")
        c.set_names("host", "copy", "rapt")
        rapt.copy(c)
        self.assertEqual({p.name for p in c.path("{{ rapt }}").iterdir()}, {"android.py", "prototype", "buildlib"})
        self.assertTrue(c.path("{{ rapt }}/prototype/renpyandroid/src/main/java/org/renpy/android").is_dir())
        self.assertFalse(c.path("{{ rapt }}/prototype/.gradle").exists())

    def test_ios_check_sdk_checks_last_object(self) -> None:
        c = self.context("ios", "arm64")
        c.set_names("platform", "lipo_all", "renios")
        first = (
            "Archive : libtest.a\n"
            "libtest.a(first.o) (architecture arm64):\n"
            "Load command 0\n"
            "      cmd LC_BUILD_VERSION\n"
            "    minos 15.0\n"
        )
        missing = "libtest.a(last.o) (architecture arm64):\nLoad command 0\n      cmd LC_SEGMENT_64\n"

        with patch.object(subprocess, "check_output", return_value=first):
            renios.check_sdk(c, "libtest.a", [self.root])

        with (
            patch.object(subprocess, "check_output", return_value=first + missing),
            self.assertRaisesRegex(RuntimeError, r"libtest\.a\(last\.o\)"),
        ):
            renios.check_sdk(c, "libtest.a", [self.root])

    def test_renios_unpack_skips_when_current_version_present(self) -> None:
        c = self.context("host", "host")
        c.set_names("host", "unpack", "renios")
        tar_dir = c.path("{{ tmp }}/tars")
        tar_dir.mkdir(parents=True, exist_ok=True)
        archive = tar_dir / f"xcodeprojer-{renios.version}.zip"
        with ZipFile(archive, "w") as zf:
            zf.writestr(f"xcodeprojer-{renios.version}/xcodeprojer.py", "# ok\n")

        renios.unpack(c)
        self.assertEqual(c.path(f"{{{{ tmp }}}}/source/xcodeprojer-{renios.version}/xcodeprojer.py").read_text(), "# ok\n")

        with patch.object(renios.zipfile, "ZipFile") as zip_mock:
            renios.unpack(c)
            zip_mock.assert_not_called()

    def test_build_environment_quotes_python_and_toolchain_preserves_cross(self) -> None:
        with patch.object(sys, "executable", "/opt/my python/bin/python3"):
            c = self.context("mac", "x86_64")
            c.set_names("cross", "build_mac", "toolchain")
            self.assertEqual(c.expand("{{ python }}"), shlex.quote("/opt/my python/bin/python3"))

        marker = c.path("{{ cross }}/keep")
        marker.touch()
        with self.assertRaisesRegex(RuntimeError, r"MacOSX12\.3\.sdk\.tar\.bz2"):
            toolchain.build_mac(c)
        self.assertTrue(marker.exists())

    def test_build_ios_patches_readonly_tbd(self) -> None:
        self.tars.mkdir(parents=True)
        archive = self.tars / "iPhoneOS.sdk.tar.gz"
        content = b"targets: [ arm64-ios, arm64e-ios, arm64e.x1-ios ]\n"
        with tarfile.open(archive, "w:gz") as tf:
            info = tarfile.TarInfo("iPhoneOS.sdk/usr/lib/libiconv.2.tbd")
            info.size = len(content)
            info.mode = 0o444
            tf.addfile(info, io.BytesIO(content))

        c = self.context("ios", "arm64")
        c.set_names("cross", "build_ios", "toolchain")
        toolchain.build_ios(c)

        patched = c.path("{{ cross }}/iPhoneOS.sdk/usr/lib/libiconv.2.tbd").read_text(encoding="utf-8")
        self.assertEqual(patched, "targets: [ arm64-ios, arm64e-ios ]\n")
        self.assertEqual(os.readlink(c.path("{{ cross }}/sdk")), "iPhoneOS.sdk")


if __name__ == "__main__":
    unittest.main()
