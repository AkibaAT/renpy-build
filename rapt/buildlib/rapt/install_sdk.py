#!/usr/bin/env python

import os
import zipfile
import shutil
import subprocess
import stat
import hashlib
import re
import tarfile
import urllib.parse

from . import plat

__ = plat.__

##############################################################################


def run(interface, *args, **kwargs):
    """
    Runs the supplied arguments.
    """

    try:
        interface.call(args, **kwargs)
        return True
    except (subprocess.CalledProcessError, OSError):
        return False


def run_slow(interface, *args, **kwargs):
    """
    Runs the supplied arguments in a manner that lets the program
    be cancelled.
    """

    try:
        interface.call(args, cancel=True, **kwargs)
    except (subprocess.CalledProcessError, OSError):
        return False
    return True


##############################################################################
def bundled_jdk_complete(root):
    home = plat.bundled_home(root)
    return all(os.path.isfile(os.path.join(home, "bin", plat.exe(name))) for name in ("java", "javac", "keytool"))


def parse_java_version(pattern, output):
    m = re.search(pattern, output)
    if not m:
        return None
    major = int(m.group(1))
    return int(m.group(2)) if major == 1 and m.group(2) else major


def run_capture(args, env=None):
    startupinfo = None
    if plat.windows:
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW

    try:
        proc = subprocess.run(
            args,
            cwd=plat.RAPT_PATH,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            startupinfo=startupinfo,
            env=env,
        )
        return proc.returncode, proc.stdout
    except OSError as e:
        return None, str(e)


def check_java(interface, java_home=None):
    """
    Checks for a working JDK of a supported version.
    """

    staging = java_home is not None
    if staging:
        java, javac, keytool = (os.path.join(java_home, "bin", plat.exe(n)) for n in ("java", "javac", "keytool"))
    else:
        java_home, java, javac, keytool = plat.java_home, plat.java, plat.javac, plat.keytool

    env = plat.java_environ(java_home)

    def fail(message):
        if staging:
            hint = __("RAPT's downloaded JDK could not be used. You can set an existing JDK in rapt/jdk.txt or RAPT_JDK.")
        elif plat.jdk_mode == "bundled":
            hint = __("Remove rapt/Jdk to re-download it, or set an existing JDK in rapt/jdk.txt or RAPT_JDK.")
        else:
            link = "{a=https://adoptium.net/}https://adoptium.net/{/a}" if plat.renpy else "https://adoptium.net/"
            hint = __("Please install JDK {} to {} from:\n\n{}\n\nYou can also update or remove rapt/jdk.txt or RAPT_JDK.").format(
                plat.jdk_min_version, plat.jdk_max_version, link
            )
            if plat.jdk_mode == "system":
                hint += " " + __("When using the system JDK, JAVA_HOME is also checked.")
        interface.fail(message + "\n\n" + hint)

    def check_version(tool, pattern, label):
        rc, out = run_capture([tool, "-version"], env=env)
        version = parse_java_version(pattern, out) if rc == 0 else None
        if version is None:
            interface.log(f"{tool} failed ({rc}):\n{out.strip()}")
            fail(__("I was unable to run {} to check the Java Development Kit.").format(label))
        return version

    interface.info(__("I'm checking the Java Development Kit."))

    javac_ver = check_version(javac, r"\bjavac\s+(\d+)(?:\.(\d+))?", "javac")
    java_ver = check_version(java, r'version\s+"(\d+)(?:\.(\d+))?', "java")

    for version in (javac_ver, java_ver):
        if not (plat.jdk_min_version <= version <= plat.jdk_max_version):
            fail(__("Java {} was found, which is not supported. Building Android apps requires JDK {} to {}.").format(version, plat.jdk_min_version, plat.jdk_max_version))

    if javac_ver != java_ver:
        fail(__("I found javac {} and java {}, which don't have the same major version.").format(javac_ver, java_ver))

    rc, out = run_capture([keytool, "-help"], env=env)
    if rc != 0:
        interface.log(f"{keytool} failed ({rc}):\n{out.strip()}")
        fail(__("I was unable to run keytool in the Java Development Kit."))

    interface.success(__("The JDK is present and working (Java {}). Good!").format(java_ver))


def install_jdk(interface):
    """
    Ensures a working JDK is available, downloading Eclipse Temurin into
    rapt/Jdk when using the bundled JDK mode.
    """

    plat.refresh_jdk()
    current = plat.path("Jdk")

    if plat.jdk_mode != "bundled" or bundled_jdk_complete(current):
        check_java(interface)
        return

    if plat.jdk_platform not in plat.jdk_sha256:
        interface.fail(__("I can't download a JDK for this kind of computer. Set an existing JDK ({} to {}) in rapt/jdk.txt or RAPT_JDK.").format(plat.jdk_min_version, plat.jdk_max_version))

    major = plat.jdk_version.split(".", 1)[0]
    ext = ".zip" if plat.windows else ".tar.gz"
    filename = f"OpenJDK{major}U-jdk_{plat.jdk_platform}_hotspot_{plat.jdk_version.replace('+', '_')}{ext}"
    url = f"https://github.com/adoptium/temurin{major}-binaries/releases/download/" + urllib.parse.quote(f"jdk-{plat.jdk_version}/{filename}")

    archive = plat.path(filename)
    staging = plat.path("Jdk.tmp")

    interface.info(__("I'm downloading the Java Development Kit. This might take a while."))

    try:
        interface.download(url, archive)

        with open(archive, "rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != plat.jdk_sha256[plat.jdk_platform]:
                interface.fail(__("The Java Development Kit download is damaged. Please try again."))

        interface.info(__("I'm extracting the Java Development Kit."))
        shutil.rmtree(staging, ignore_errors=True)

        extract_error = None

        def extract():
            nonlocal extract_error
            try:
                if plat.windows:
                    with zipfile.ZipFile(archive) as zf:
                        zf.extractall(staging)
                else:
                    with tarfile.open(archive) as tf:
                        tf.extractall(staging, filter="data")
            except Exception as e:
                extract_error = e
                interface.log(f"Could not extract JDK archive: {e}")

        interface.background(extract)
        if extract_error is not None or not bundled_jdk_complete(staging):
            interface.fail(__("I was unable to extract the Java Development Kit. Please check that you have enough free disk space."))

        check_java(interface, plat.bundled_home(staging))
        plat.rename(staging, current)
    finally:
        try:
            os.unlink(archive)
        except OSError:
            pass
        shutil.rmtree(staging, ignore_errors=True)

    interface.success(__("I've finished installing the Java Development Kit."))


class _FixedZipFile(zipfile.ZipFile):
    """
    A patched version of zipfile.ZipFile that adds support for:

    * Unix permissions bits.
    * Unix symbolic links.
    """

    def _extract_member(self, member, targetpath, pwd):

        if not isinstance(member, zipfile.ZipInfo):
            member = self.getinfo(member)

        # build the destination pathname, replacing
        # forward slashes to platform specific separators.
        arcname = member.filename.replace("/", os.path.sep)

        if os.path.altsep:
            arcname = arcname.replace(os.path.altsep, os.path.sep)
        # interpret absolute pathname as relative, remove drive letter or
        # UNC path, redundant separators, "." and ".." components.
        arcname = os.path.splitdrive(arcname)[1]
        invalid_path_parts = ("", os.path.curdir, os.path.pardir)
        arcname = os.path.sep.join(x for x in arcname.split(os.path.sep) if x not in invalid_path_parts)

        targetpath = os.path.join(targetpath, arcname)
        targetpath = os.path.normpath(targetpath)

        # Create all upper directories if necessary.
        upperdirs = os.path.dirname(targetpath)
        if upperdirs and not os.path.exists(upperdirs):
            os.makedirs(upperdirs)

        if member.filename[-1] == "/":
            if not os.path.isdir(targetpath):
                os.mkdir(targetpath)
            return targetpath

        attr = member.external_attr >> 16

        if stat.S_ISLNK(attr):
            with self.open(member, pwd=pwd) as source:
                linkto = source.read()

            os.symlink(linkto, targetpath)

        else:
            with self.open(member, pwd=pwd) as source, open(targetpath, "wb") as target:
                shutil.copyfileobj(source, target)

            if attr:
                os.chmod(targetpath, attr)

        return targetpath


def unpack_sdk(interface):

    if os.path.exists(plat.sdkmanager):
        interface.success(__("The Android SDK has already been unpacked."))
        return

    if "RAPT_NO_TERMS" not in os.environ:
        interface.terms(
            "https://developer.android.com/studio/terms", __("Do you accept the Android SDK Terms and Conditions?")
        )

    if plat.windows:
        archive = f"commandlinetools-win-{plat.sdk_version}.zip"
    elif plat.macintosh:
        archive = f"commandlinetools-mac-{plat.sdk_version}.zip"
    elif plat.linux:
        archive = f"commandlinetools-linux-{plat.sdk_version}.zip"

    url = "https://dl.google.com/android/repository/" + archive

    interface.info(__("I'm downloading the Android SDK. This might take a while."))

    interface.download(url, plat.path(archive))

    interface.info(__("I'm extracting the Android SDK."))

    # We have to do this because Python has a small (260?) path length
    # limit on windows, and the Android SDK has very long filenames.
    old_cwd = os.getcwd()
    os.chdir(plat.path("."))

    zip = _FixedZipFile(archive)
    zip.extractall("Sdk")
    zip.close()

    # sdkmanager won't run unless we reorganize the unpack.
    os.rename("Sdk/cmdline-tools", "Sdk/latest")
    os.mkdir("Sdk/cmdline-tools")
    os.rename("Sdk/latest", "Sdk/cmdline-tools/latest")

    os.chdir(old_cwd)

    interface.success(__("I've finished unpacking the Android SDK."))


def get_packages(interface):

    packages = []

    wanted_packages = [
        ("platform-tools", "platform-tools"),
        ("platforms;android-36", "platforms/android-36"),
    ]

    for i, j in wanted_packages:
        if not os.path.exists(os.path.join(plat.sdk, j)):
            packages.append(i)

    if packages:
        interface.info(__("I'm about to download and install the required Android packages. This might take a while."))

        if not run_slow(interface, plat.sdkmanager, "--update", yes=True, env=plat.java_environ()):
            interface.fail(__("I was unable to accept the Android licenses."))

        if not run_slow(interface, plat.sdkmanager, "--licenses", yes=True, env=plat.java_environ()):
            interface.fail(__("I was unable to accept the Android licenses."))

        if not run_slow(interface, plat.sdkmanager, *packages, yes=True, env=plat.java_environ()):
            interface.fail(__("I was unable to install the required Android packages."))

    interface.success(__("I've finished installing the required Android packages."))


def install_sdk(interface):

    # Create the project directory.
    import rapt.build

    rapt.build.copy_project(False)

    install_jdk(interface)

    unpack_sdk(interface)

    get_packages(interface)

    interface.final_success(__("It looks like you're ready to start packaging games."))
