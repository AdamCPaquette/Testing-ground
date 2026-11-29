"""Turn 39: the SVG pictures in docs/pictures/ match what docs/pictures.kn draws."""
import io
import os
import unittest
from contextlib import redirect_stdout, redirect_stderr
from kiln.__main__ import main

ROOT = os.path.join(os.path.dirname(__file__), "..")


class TestPictures(unittest.TestCase):
    def test_pictures_are_up_to_date(self):
        cwd = os.getcwd()
        os.chdir(ROOT)
        out, err = io.StringIO(), io.StringIO()
        try:
            with redirect_stdout(out), redirect_stderr(err):
                status = main(["kiln", "docs/pictures.kn", "--check"])
        finally:
            os.chdir(cwd)
        self.assertEqual(status, 0, err.getvalue())
        self.assertIn("3 pictures up to date", out.getvalue())

    def test_they_are_svg_with_strokes_and_names(self):
        with open(os.path.join(ROOT, "docs", "pictures", "the-last-firing.svg"), encoding="utf-8") as f:
            svg = f.read()
        self.assertTrue(svg.startswith('<svg xmlns="http://www.w3.org/2000/svg"'))
        self.assertIn('stroke-width="1.2"', svg)          # the double-lined current room
        self.assertIn('stroke-dasharray="3 3"', svg)      # stairs
        for letter in "TheStudio":
            self.assertIn(f">{letter}</text>", svg)


if __name__ == "__main__":
    unittest.main()
