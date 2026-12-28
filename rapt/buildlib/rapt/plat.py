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

# Must be supported by the bundled Gradle version (Gradle 9.1.0 supports up to JDK 25).
jdk_version = "21.0.13.1+2"
jdk_min_version = 21
jdk_max_version = 25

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
    jdk_platform = "x64_windows" if machine in ("x64", "aarch64") else machine + "_windows"
elif macintosh:
    jdk_platform = machine + "_mac"
else:
    jdk_platform = machine + "_linux"


def exe(name):
    return name + ".exe" if windows else name


def bundled_home(root):
    home = os.path.join(root, "jdk-" + jdk_version)
    return os.path.join(home, "Contents", "Home") if macintosh else home


bundled_java_home = bundled_home(path("Jdk"))

jdk_mode = "bundled"
java_home = bundled_java_home
java = ""
javac = ""
keytool = ""


def normalize_java_home(p, relative_to_rapt=True):
    """
    Resolves `p` to a JDK home directory, checking macOS Contents/Home and a
    nested jdk-* directory when present.
    """

    p = os.path.expanduser(p.strip())
    if not os.path.isabs(p):
        p = os.path.normpath(os.path.join(RAPT_PATH, p)) if relative_to_rapt else os.path.abspath(p)

    roots = [p, os.path.join(p, "jdk-" + jdk_version)]
    try:
        nested = [entry.path for entry in os.scandir(p) if entry.is_dir() and entry.name.startswith("jdk-")]
    except OSError:
        nested = []
    if len(nested) == 1 and nested[0] not in roots:
        roots.append(nested[0])

    for root in roots:
        candidates = (root, os.path.join(root, "Contents", "Home")) if macintosh else (root,)
        for candidate in candidates:
            if os.path.isfile(os.path.join(candidate, "bin", exe("javac"))):
                return candidate

    return p


def refresh_jdk():
    """
    Updates the active JDK paths from RAPT_JDK or rapt/jdk.txt.
    """

    global jdk_mode, java_home, java, javac, keytool

    from_env = False
    raw = os.environ.get("RAPT_JDK", "").strip()
    if raw:
        from_env = True
    else:
        try:
            with open(path("jdk.txt"), encoding="utf-8") as f:
                raw = f.read().strip()
        except OSError:
            raw = ""

    lowered = raw.lower()
    if not lowered or lowered == "bundled":
        jdk_mode = "bundled"
        java_home = bundled_java_home
    elif lowered == "system":
        jdk_mode = "system"
        raw_home = os.environ.get("JAVA_HOME", "").strip()
        java_home = normalize_java_home(raw_home, relative_to_rapt=False) if raw_home else None
    else:
        jdk_mode = "custom"
        java_home = normalize_java_home(raw, relative_to_rapt=not from_env)

    if java_home:
        bin_dir = os.path.join(java_home, "bin")
        java = os.path.join(bin_dir, exe("java"))
        javac = os.path.join(bin_dir, exe("javac"))
        keytool = os.path.join(bin_dir, exe("keytool"))
    else:
        java = exe("java")
        javac = exe("javac")
        keytool = exe("keytool")


def java_environ(home=None):
    """
    Returns an environment dict configured with JAVA_HOME and PATH for the
    active JDK (or `home` if provided).
    """

    env = dict(os.environ)
    active = java_home if home is None else home

    if active:
        env["JAVA_HOME"] = active
        bin_dir = os.path.join(active, "bin")
        env["PATH"] = bin_dir + os.pathsep + env["PATH"] if env.get("PATH") else bin_dir
    else:
        env.pop("JAVA_HOME", None)

    return env


refresh_jdk()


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
