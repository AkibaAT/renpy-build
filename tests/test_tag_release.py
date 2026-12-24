import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from tools import tag_release

VERSIONS = """
import pathlib
pathlib.Path(__file__).with_name("vc_version.py").write_text("version = '8.6.2.26122401'\\n")
"""


class TagReleaseTests(unittest.TestCase):

    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)

        environ = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
        for role in ("AUTHOR", "COMMITTER"):
            environ |= {f"GIT_{role}_NAME": "Test", f"GIT_{role}_EMAIL": "test@example.com"}

        environment = patch.dict(os.environ, environ)
        environment.start()
        self.addCleanup(environment.stop)

        self.repos = [root / "renpy-build", root / "renpy"]

        for repo in self.repos:
            origin = repo.with_suffix(".git")
            subprocess.run(["git", "init", "--quiet", "--bare", str(origin)], check=True)
            subprocess.run(["git", "init", "--quiet", "--initial-branch", "okapy/8.6.2", str(repo)], check=True)
            (repo / "renpy").mkdir()
            (repo / "renpy/versions.py").write_text(VERSIONS)
            tag_release.git(repo, "add", ".")
            tag_release.git(repo, "commit", "--quiet", "--message", "First")
            tag_release.git(repo, "branch", "okapy/8.5.3")
            tag_release.git(repo, "remote", "add", "origin", str(origin))
            tag_release.git(repo, "push", "--quiet", "origin", "--all")

    def tags(self) -> list[str]:
        return [tag_release.git(repo, "tag") for repo in self.repos]

    def test_tags_the_branch_in_both_repositories(self) -> None:
        for repo in self.repos:
            tag_release.git(repo, "checkout", "--quiet", "--detach")
            tag_release.git(repo, "commit", "--quiet", "--allow-empty", "--message", "Elsewhere")

        self.assertEqual(tag_release.tag_release(self.repos, "okapy/8.6.2"), "v8.6.2.26122401")

        for repo in self.repos:
            commits = tag_release.git(repo, "rev-parse", "v8.6.2.26122401^{commit}", "okapy/8.6.2").split()
            self.assertEqual(*commits)

        with self.assertRaisesRegex(SystemExit, "already has"):
            tag_release.tag_release(self.repos, "okapy/8.6.2")

    def test_refuses_unpushed_branch(self) -> None:
        tag_release.git(self.repos[0], "commit", "--quiet", "--allow-empty", "--message", "Second")

        with self.assertRaisesRegex(SystemExit, "isn't pushed"):
            tag_release.tag_release(self.repos, "okapy/8.6.2")

        self.assertEqual(self.tags(), ["", ""])

    def test_refuses_wrong_branch(self) -> None:
        for branch, message in (("okapy/8.5.3", "contains Ren'Py 8.6.2"), ("okapy/1.0", "has no branch")):
            with self.subTest(branch=branch), self.assertRaisesRegex(SystemExit, message):
                tag_release.tag_release(self.repos, branch)

        self.assertEqual(self.tags(), ["", ""])


if __name__ == "__main__":
    unittest.main()
