#!/usr/bin/env python3

"""Creates the tags that a release is built from."""

import argparse
import pathlib
import re
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]


def git(repo: pathlib.Path, *args: str, check: bool = True) -> str:
    """Runs git in `repo` and returns its output."""

    return subprocess.run(["git", "-C", str(repo), *args], check=check, stdout=subprocess.PIPE, text=True).stdout.strip()


def get_version(renpy: pathlib.Path, branch: str) -> str:
    """Returns the version of `branch` without checking it out."""

    with tempfile.TemporaryDirectory() as directory:
        clone = pathlib.Path(directory)
        git(renpy, "clone", "--quiet", "--shared", "--no-checkout", "--branch", branch, str(renpy), directory)
        git(clone, "checkout", "--quiet", "HEAD", "--", "renpy/versions.py")
        subprocess.run([sys.executable, "-I", "renpy/versions.py"], cwd=clone, check=True)
        vc_version = (clone / "renpy/vc_version.py").read_text()

    match = re.search(r"^version = '([\d.]+)'$", vc_version, re.MULTILINE)
    assert match is not None
    return match[1]


def tag_release(repos: list[pathlib.Path], branch: str) -> str:
    """
    Tags the tip of `branch` in each of `repos`. The last one is renpy, which
    has the version. Returns the tag.
    """

    for repo in repos:
        local, remote = (
            git(repo, "rev-parse", "--verify", "--quiet", ref, check=False)
            for ref in (f"refs/heads/{branch}", f"refs/remotes/origin/{branch}")
        )

        if not local:
            raise SystemExit(f"{repo} has no branch {branch}.")

        if local != remote:
            raise SystemExit(f"{branch} in {repo} isn't pushed to origin.")

    version = get_version(repos[-1], branch)
    semver = version.rpartition(".")[0]
    tag = f"v{version}"

    if branch not in ("release", f"okapy/{semver}"):
        raise SystemExit(f"{branch} contains Ren'Py {version}.")

    for repo in repos:
        if git(repo, "tag", "--list", tag):
            raise SystemExit(f"{repo} already has {tag}. A new release needs a new renpy commit.")

    for repo in repos:
        git(repo, "tag", "--annotate", "--message", f"Oka'Py {version}", tag, f"refs/heads/{branch}")

    return tag


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("branch", help="release or okapy/<version>")
    parser.add_argument("--renpy", type=pathlib.Path, default=ROOT / "renpy", help="the renpy repository")
    args = parser.parse_args()

    repos = [ROOT, args.renpy.resolve()]
    tag = tag_release(repos, args.branch)

    print(f"Created {tag}. To publish it, push renpy-build first:\n")

    for repo in repos:
        print(f"    git -C {repo} push origin {tag}")


if __name__ == "__main__":
    main()
