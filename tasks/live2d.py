import re
import shlex
import shutil
from pathlib import Path

from renpybuild.context import Context
from renpybuild.task import task, annotator

cubism_pattern = "CubismSdkForNative-5-*.zip"


def cubism_version(path: Path):
    release, beta, rest = path.stem.lower().partition("-beta")
    return (
        [int(i) for i in re.findall(r"\d+", release)],
        not beta,
        [int(i) for i in re.findall(r"\d+", rest)],
        path.name,
    )


def find_cubism_zip(c: Context) -> Path | None:
    tars = Path(c.get("tars"))
    if not tars.is_dir():
        return None
    matches = [p for p in tars.glob(cubism_pattern) if p.is_file()]
    return max(matches, key=cubism_version) if matches else None


@annotator
def annotate(c: Context):
    # The Cubism SDK is optional, so only set CUBISM when its zip is present.
    if find_cubism_zip(c) is None:
        return

    c.include("{{ install }}/cubism/Core/include")
    c.env("CUBISM", "{{ install }}/cubism")


@task(platforms="all", always=True)
def build(c: Context):
    archive_path = find_cubism_zip(c)
    cubism_dir = c.path("{{ install }}/cubism")

    if archive_path is None:
        c.rmtree("{{ install }}/cubism")
        return

    st = archive_path.stat()
    stamp = f"{archive_path}:{st.st_mtime_ns}:{st.st_size}"
    marker = cubism_dir / ".archive"
    if marker.is_file() and marker.read_text() == stamp:
        return

    c.clean()
    c.rmtree("{{ install }}/cubism")

    c.run("unzip -q {{ archive }}", archive=shlex.quote(str(archive_path)))

    top_dirs = [p for p in c.cwd.iterdir() if p.is_dir() and p.name != "__MACOSX"]
    if len(top_dirs) != 1:
        raise RuntimeError(f"Expected a single top-level directory in {archive_path}")

    shutil.move(top_dirs[0], cubism_dir)
    marker.write_text(stamp)
