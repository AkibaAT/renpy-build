#!/usr/bin/env python

import hashlib
import os
import tarfile
import urllib.parse
import zipfile
import shutil
import subprocess
import stat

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
def unpack_jdk(archive):
    """
    Extracts the JDK `archive` into RAPT.
    """

    staging = plat.path("Jdk.tmp")

    if os.path.exists(staging):
        shutil.rmtree(staging)

    if plat.windows:
        with zipfile.ZipFile(archive) as zf:
            zf.extractall(staging)
    else:
        with tarfile.open(archive) as tf:
            tf.extractall(staging, filter="data")

    # Renamed last, so a partial JDK is never used.
    plat.rename(staging, plat.path("Jdk"))


def install_jdk(interface):
    """
    Downloads the JDK into RAPT, if it's not already there.
    """

    if os.path.exists(plat.java):
        return

    if plat.jdk_platform not in plat.jdk_sha256:
        interface.fail(__("Android packages can't be built on this type of computer."))

    filename = f"OpenJDK21U-jdk_{plat.jdk_platform}_hotspot_{plat.jdk_version.replace('+', '_')}"
    filename += ".zip" if plat.windows else ".tar.gz"

    url = "https://github.com/adoptium/temurin21-binaries/releases/download/"
    url += urllib.parse.quote(f"jdk-{plat.jdk_version}/{filename}")

    archive = plat.path(filename)

    interface.info(__("I'm downloading the Java Development Kit. This might take a while."))

    interface.download(url, archive)

    with open(archive, "rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()

    if digest != plat.jdk_sha256[plat.jdk_platform]:
        os.unlink(archive)
        interface.fail(__("The Java Development Kit download is damaged. Please try again."))

    interface.info(__("I'm extracting the Java Development Kit."))

    interface.background(lambda: unpack_jdk(archive))

    os.unlink(archive)

    if not os.path.exists(plat.java):
        interface.fail(
            __("I was unable to extract the Java Development Kit. Please check that you have enough free disk space.")
        )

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
