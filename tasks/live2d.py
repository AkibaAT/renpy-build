import glob
import os

from renpybuild.context import Context
from renpybuild.task import task, annotator

CUBISM_PATTERN = "CubismSdkForNative-[45]-*.zip"


def find_cubism_zip(c: Context) -> str | None:
    tars_path = c.path("{{ tars }}")
    cubism_files = glob.glob(str(tars_path / CUBISM_PATTERN))

    if not cubism_files:
        return None

    # Sort and use the latest version (lexicographically last)
    cubism_files.sort()
    return os.path.basename(cubism_files[-1])


@annotator
def annotate(c: Context):
    # The Cubism SDK is optional, so only set CUBISM when its zip is present.
    if find_cubism_zip(c) is None:
        return

    c.include("{{ install }}/cubism/Core/include")
    c.env("CUBISM", "{{ install }}/cubism")


@task(platforms="all")
def build(c: Context):
    c.clean()

    cubism_zip = find_cubism_zip(c)

    if cubism_zip is None:
        print(f"No Cubism SDK found matching pattern {CUBISM_PATTERN} in {c.path('{{ tars }}')}")
        return

    # Extract directory name from zip filename (remove .zip extension)
    cubism_dir = cubism_zip[:-4]

    c.var("cubism_zip", cubism_zip)
    c.var("cubism_dir", cubism_dir)
    c.var("live2d", c.path("{{ root }}/live2d"))

    print(f"Using Cubism SDK: {cubism_zip}")

    c.run("unzip -q {{ tars }}/{{ cubism_zip }}")

    c.rmtree("{{ install }}/cubism")
    c.run("mv {{cubism_dir}} {{ install }}/cubism")
