from renpybuild.context import Context
from renpybuild.task import task

import os
import shlex

mingw_version_tag = "20241217"
mingw_version = f"llvm-mingw-{mingw_version_tag}-ucrt-ubuntu-20.04-x86_64"

@task(kind="cross", platforms="windows")
def download(c: Context):

    c.var("mingw_version_tag", mingw_version_tag)
    c.var("mingw_version", mingw_version)

    url = "https://github.com/mstorsjo/llvm-mingw/releases/download/{{ mingw_version_tag }}/{{ mingw_version }}.tar.xz"
    dest = f"{mingw_version}.tar.xz"

    c.download(url, dest)


@task(kind="cross", platforms="windows")
def unpack(c: Context):
    c.var("mingw_version", mingw_version)

    c.clean("{{cross}}")
    c.chdir("{{cross}}")

    c.run("tar xaf {{ tmp }}/tars/{{mingw_version}}.tar.xz")
    c.run("ln -s {{mingw_version}} llvm-mingw")


@task(kind="cross", platforms="android", always=True)
def build_android(c: Context):

    if c.path("{{cross}}/{{ndk_version}}").exists():
        return

    archive = c.path("{{ tars }}/{{ ndk_version }}-linux.zip")

    if not archive.is_file():
        raise RuntimeError(c.expand("Missing required Android NDK archive: {{ tars }}/{{ ndk_version }}-linux.zip"))

    c.clean("{{cross}}")
    c.chdir("{{cross}}")

    c.run("unzip -q {{ archive }}", archive=shlex.quote(str(archive)))


@task(kind="cross", platforms="mac")
def build_mac(c: Context):
    tarball = c.path("{{ tars }}/MacOSX12.3.sdk.tar.bz2")

    if not tarball.is_file():
        raise RuntimeError(c.expand("Missing required macOS SDK tarball: {{ tars }}/MacOSX12.3.sdk.tar.bz2"))

    c.clean("{{ cross }}")
    c.chdir("{{ cross }}")

    c.run("tar xaf {{ archive }}", archive=shlex.quote(str(tarball)))
    c.run("ln -s MacOSX.sdk sdk")


@task(kind="cross", platforms="ios", archs="armv7s,arm64")
def build_ios(c: Context):
    tarball = c.path("{{ tars }}/iPhoneOS.sdk.tar.gz")

    if not tarball.is_file():
        raise RuntimeError(c.expand("Missing required iOS SDK tarball: {{ tars }}/iPhoneOS.sdk.tar.gz"))

    c.clean("{{ cross }}")
    c.chdir("{{ cross }}")

    c.run("tar xaf {{ archive }}", archive=shlex.quote(str(tarball)))

    sdk_dir = c.path("iPhoneOS.sdk")

    if not sdk_dir.exists():
        raise RuntimeError(c.expand("Expected unpacked SDK directory missing: {{ cross }}/iPhoneOS.sdk"))

    for tbd in sdk_dir.rglob("*.tbd"):
        if tbd.is_symlink():
            continue

        text = tbd.read_text(encoding="utf-8")
        new_text = text.replace("[ arm64-ios, arm64e-ios, arm64e.x1-ios ]", "[ arm64-ios, arm64e-ios ]")
        new_text = new_text.replace("[ arm64e-ios, arm64e.x1-ios ]", "[ arm64-ios, arm64e-ios ]")

        if new_text != text:
            mode = tbd.stat().st_mode
            if not (mode & 0o200):
                tbd.chmod(mode | 0o200)
            tbd.write_text(new_text, encoding="utf-8")

    os.symlink("iPhoneOS.sdk", c.path("sdk"))


@task(kind="cross", platforms="ios", archs="sim-arm64,sim-x86_64")
def build_ios_sim(c: Context):
    tarball = c.path("{{ tars }}/iPhoneSimulator.sdk.tar.gz")

    if not tarball.is_file():
        raise RuntimeError(c.expand("Missing required iOS simulator SDK tarball: {{ tars }}/iPhoneSimulator.sdk.tar.gz"))

    c.clean("{{ cross }}")
    c.chdir("{{ cross }}")

    c.run("tar xaf {{ archive }}", archive=shlex.quote(str(tarball)))

    sdk_dir = c.path("iPhoneSimulator.sdk")

    if not sdk_dir.exists():
        raise RuntimeError(c.expand("Expected unpacked SDK directory missing: {{ cross }}/iPhoneSimulator.sdk"))

    os.symlink("iPhoneSimulator.sdk", c.path("sdk"))


@task(platforms="ios")
def mockrt(c: Context):
    c.clean()
    c.run("{{ CC }} {{ CFLAGS }} -c {{ source }}/mockrt.c")
    c.run("mkdir -p {{ install }}/lib")
    c.run("{{ AR }} --format=darwin rc {{ install }}/lib/libmockrt.a mockrt.o")
    c.run("{{ RANLIB }} {{ install }}/lib/libmockrt.a")


@task(platforms="web")
def emsdk(c: Context):
    # c.var("emsdk_version", "3.1.67")
    c.var("emsdk_version", "5.0.2")

    c.clean("{{ cross }}")
    c.clone("https://github.com/emscripten-core/emsdk/", directory="{{ cross }}")

    c.chdir("{{ cross }}")
    c.run("./emsdk install {{ emsdk_version }}")
    c.run("./emsdk activate {{ emsdk_version }}")


@task(platforms="web")
def embuilder(c: Context):
    c.run("embuilder build bzip2")
    c.run("embuilder build zlib")
    c.run("embuilder build libjpeg")
    c.run("embuilder build libpng")
