import unittest

from tasks.live2d import cubism_version


class CubismVersionTests(unittest.TestCase):

    def test_sorts_by_release(self) -> None:
        releases = ["4-r.7", "5-r.4.1", "5-r.5-beta.1", "5-r.5", "5-r.10"]
        names = [f"CubismSdkForNative-{i}.zip" for i in releases]
        self.assertEqual(sorted(reversed(names), key=cubism_version), names)


if __name__ == "__main__":
    unittest.main()
