# This sets up various variables and commands based on the platform we're on.

import os
import platform
import shutil

##############################################################################
# These are set based on the platform we're on.
windows = False
macintosh = False
linux = False


def translate(s):
    """
    This is intended to be replaced when this module is imported from Ren'Py
    proper, to translate `s` itself.
    """

    return s


def __(s):
    """
    This is imported into the other modules. It's called to translate `s`,
    which is
    """

    return translate(s)


if platform.win32_ver()[0]:
    windows = True

    adb = "platform-tools\\adb.exe"
    sdkmanager = "cmdline-tools\\latest\\bin\\sdkmanager.bat"

    gradlew = "project/gradlew.bat"

elif platform.mac_ver()[0]:
    macintosh = True

    adb = "platform-tools/adb"
    sdkmanager = "cmdline-tools/latest/bin/sdkmanager"

    gradlew = "project/gradlew"

else:
    linux = True

    adb = "platform-tools/adb"
    sdkmanager = "cmdline-tools/latest/bin/sdkmanager"

    gradlew = "project/gradlew"

# The path to RAPT.
RAPT_PATH = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def path(path, relative=False):
    """
    Turns a relative path into an absolute path relative to the RAPT
    directory.
    """

    if not path:
        return RAPT_PATH

    if not relative:
        path = os.path.join(RAPT_PATH, path)

    return path


sdk_version = "11076708_latest"

# Must be supported by the bundled Gradle version.
jdk_version = "21.0.13.1+2"

# SHA-256 of each supported Temurin archive.
jdk_sha256 = {
    "x64_windows": "bbebea1469996b276683c9299c227b294f85c847039c82633218186a4ad4fbf2",
    "x64_mac": "1b5eff1741bb83d32e2e19aade71452bb42e40f047c01d3e178d438304c9a26d",
    "aarch64_mac": "48067f2b7c958ed104a9d8a5749be7d25220b0a356b4d2d1bcfaab3e16ad0b14",
    "x64_linux": "bb8a93f9ae6e7a693b2b721e85dbeff26ae1a77447985a8d7afcdd9c7cf6222e",
    "aarch64_linux": "8c72816a6b308842d5ed1f13e5826b69c567da4784f7238d7e800efa71fe54b1",
}

machine = platform.machine().lower()
machine = {"amd64": "x64", "x86_64": "x64", "arm64": "aarch64"}.get(machine, machine)

if windows:
    # Windows on ARM emulates x64.
    jdk_platform = "x64_windows"
elif macintosh:
    jdk_platform = machine + "_mac"
else:
    jdk_platform = machine + "_linux"

java_home = os.path.join(RAPT_PATH, "Jdk", "jdk-" + jdk_version)

if macintosh:
    java_home = os.path.join(java_home, "Contents", "Home")

java = os.path.join(java_home, "bin", "java.exe" if windows else "java")
keytool = os.path.join(java_home, "bin", "keytool.exe" if windows else "keytool")


def java_environ():
    """
    Returns an environment that makes scripts use RAPT's JDK.
    """

    return {**os.environ, "JAVA_HOME": java_home}


try:
    with open(path("sdk.txt")) as f:
        sdk = f.read().strip()
except:
    sdk = path("Sdk")

adb = os.path.join(sdk, adb)
sdkmanager = os.path.join(sdk, sdkmanager)

gradlew = path(gradlew)

# This gets set in the Ren'Py launcher if we're a Ren'Py build.
renpy = False


def rename(src, dst):
    """
    Renames src to dst.
    """

    if os.path.isdir(dst):
        shutil.rmtree(dst)
    elif os.path.exists(dst):
        os.unlink(dst)

    try:
        os.replace(src, dst)
        return
    except Exception:
        pass

    if os.path.isdir(src):
        shutil.copytree(src, dst)
        shutil.rmtree(src)
    else:
        shutil.copy(src, dst)
        os.unlink(src)
