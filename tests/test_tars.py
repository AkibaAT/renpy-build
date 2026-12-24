import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from renpybuild import __main__ as cli


class SetupTarsTests(unittest.TestCase):

    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.src = self.root / "renpy" / "tars" / "sdk.zip"
        self.dst = self.root / "tars" / "sdk.zip"

        root = patch.object(cli, "root", self.root, create=True)
        root.start()
        self.addCleanup(root.stop)

    def test_copies_only_new_and_changed_files(self) -> None:
        self.src.parent.mkdir(parents=True)
        self.src.write_text("one")

        cli.setup_tars_directories()
        self.assertEqual(self.dst.read_text(), "one")

        with patch.object(cli.shutil, "copy2") as copy:
            cli.setup_tars_directories()
        copy.assert_not_called()

        self.src.write_text("changed")
        os.utime(self.src, (1, 1))
        cli.setup_tars_directories()
        self.assertEqual(self.dst.read_text(), "changed")

    def test_missing_directory_is_ignored(self) -> None:
        cli.setup_tars_directories()
        self.assertFalse(self.dst.parent.exists())


if __name__ == "__main__":
    unittest.main()
