import os
import re
import shutil
import subprocess
import zipfile

from renpybuild.context import Context
from renpybuild.task import task

version = "5a1679f0fa2a0720b5e3076c5ec6fc1e3ffa0e0d"


@task(kind="host", always=True)
def download(c: Context):
    c.var("version", version)

    url = "https://github.com/mikr/xcodeprojer/archive/{{ version }}.zip"
    dest = c.expand("xcodeprojer-{{ version }}.zip")

    c.download(url, dest)


@task(kind="host", always=True)
def unpack(c: Context):
    c.var("version", version)

    if c.path("{{ tmp }}/source/xcodeprojer-{{ version }}/xcodeprojer.py").is_file():
        return

    c.clean("{{ tmp }}/source/xcodeprojer-{{ version }}")

    with zipfile.ZipFile(c.path("{{ tmp }}/tars/xcodeprojer-{{ version }}.zip")) as zf:
        zf.extractall(c.path("{{ tmp }}/source"))


@task(kind="host", always=True)
def copytree(c: Context):
    c.var("version", version)

    # This task runs on every build, including ones that don't include iOS and so won't
    # recreate the prebuilt libraries. Keep them outside of renios while it's replaced.
    prebuilt = c.path("{{ renios }}/prototype/prebuilt")
    saved = c.path("{{ tmp }}/renios-prebuilt")

    if prebuilt.exists():
        c.rmtree("{{ tmp }}/renios-prebuilt")
        shutil.move(prebuilt, saved)

    c.copytree("{{ root }}/renios", "{{ renios }}")

    c.copy("{{ tmp }}/source/xcodeprojer-{{ version }}/xcodeprojer.py", "{{ renios }}/buildlib/xcodeprojer.py")

    c.rmtree("{{ renios }}/prototype/prebuilt")
    c.rmtree("{{ renios }}/prototype/base")
    c.rmtree("{{ renios }}/prototype/prototype.xcodeproj/project.xcworkspace")
    c.rmtree("{{ renios }}/prototype/prototype.xcodeproj/xcshareddata")
    c.rmtree("{{ renios }}/prototype/prototype.xcodeproj/xcuserdata")

    c.run("""find {{ renios }}/prototype/ -name ._* -delete""")

    if saved.exists():
        shutil.move(saved, prebuilt)


def check_sdk(c: Context, name, paths):

    for d in paths:
        fn = d / name

        output = subprocess.check_output([c.expand("{{ otool }}"), "-l", str(fn)], text=True)
        members = re.split(r"^.*\.a\(([^)]+)\)(?: \(architecture [^)]+\))?:$", output, flags=re.MULTILINE)
        if len(members) == 1:
            raise RuntimeError(f"No archive members found in {fn}")

        for obj, commands in zip(members[1::2], members[2::2]):
            if "asm" not in obj and not re.search(r"^\s*minos\s+\d", commands, re.MULTILINE):
                raise RuntimeError(f"{fn}({obj}) does not have a minos defined")


def lipo(c: Context, namefilter):

    paths = [
        c.path("{{ tmp }}/install.ios-arm64/lib"),
    ]

    c.run("install -d {{ renios }}/prototype/prebuilt/release")

    for i in paths[0].glob("*.a"):
        if i.is_symlink():
            continue

        i = i.name

        if not namefilter(i):
            continue

        check_sdk(c, i, paths)

        print("(Release) Lipo and strip:", i)

        c.var("i", i)
        c.run(
            """
        {{ lipo }}
        -create
        -segalign arm64 8
{% for p in paths %}
        {{ p }}/{{ i }}
{% endfor %}
        -output {{ renios }}/prototype/prebuilt/release/{{ i }}
        """,
            paths=paths,
        )

        os.chmod(c.path("{{ renios }}/prototype/prebuilt/release/{{ i }}"), 0o755)

    # debug.

    paths = [
        c.path("{{ tmp }}/install.ios-sim-x86_64/lib"),
        c.path("{{ tmp }}/install.ios-sim-arm64/lib"),
    ]

    c.run("install -d {{ renios }}/prototype/prebuilt/debug")

    for i in paths[0].glob("*.a"):
        if i.is_symlink():
            continue

        i = i.name

        if not namefilter(i):
            continue

        check_sdk(c, i, paths)

        print("(Debug) Lipo and strip:", i)

        c.var("i", i)
        c.run(
            """
        {{ lipo }}
        -create
        -segalign arm64 8
        -segalign x86_64 8
{% for p in paths %}
        {{ p }}/{{ i }}
{% endfor %}
        -output {{ renios }}/prototype/prebuilt/debug/{{ i }}
        """,
            paths=paths,
        )

        os.chmod(c.path("{{ renios }}/prototype/prebuilt/debug/{{ i }}"), 0o755)


@task(kind="platform", platforms="ios", always=True)
def lipo_all(c: Context):
    # Start empty, so libraries that are no longer built don't linger.
    c.rmtree("{{ renios }}/prototype/prebuilt")

    def namefilter(i):

        if i.startswith("libpython") and not i.startswith("libpython3"):
            return False

        return True

    lipo(c, namefilter)


@task(kind="platform", platforms="ios", always=True)
def unpack_metalangle(c: Context):
    c.clean("{{ renios }}/prototype/Frameworks")
    c.chdir("{{ renios }}/prototype/Frameworks")

    c.run("tar xaf {{ source }}/MetalANGLE.xcframework.tar.gz")
