import re

from renpybuild.context import Context
from renpybuild.task import task, annotator

CUBISM_PATTERN = "CubismSdkForNative-[45]-*.zip"


def cubism_version(name: str) -> tuple[list[int], bool, str]:
    """
    Returns a key that sorts betas before their final release.
    """

    release, beta, _ = name.partition("-beta")
    return [int(i) for i in re.findall(r"\d+", release)], not beta, name


def find_cubism_zip(c: Context) -> str | None:
    names = [i.name for i in c.path("{{ tars }}").glob(CUBISM_PATTERN)]
    return max(names, key=cubism_version, default=None)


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

    cubism_dir = cubism_zip.removesuffix(".zip")

    c.var("cubism_zip", cubism_zip)
    c.var("cubism_dir", cubism_dir)
    c.var("live2d", c.path("{{ root }}/live2d"))

    print(f"Using Cubism SDK: {cubism_zip}")

    c.run("unzip -q {{ tars }}/{{ cubism_zip }}")

    c.rmtree("{{ install }}/cubism")
    c.run("mv {{cubism_dir}} {{ install }}/cubism")
