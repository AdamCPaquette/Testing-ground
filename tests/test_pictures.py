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
        self.assertIn("6 pictures up to date", out.getvalue())

    def test_they_are_svg_with_strokes_and_names(self):
        with open(os.path.join(ROOT, "docs", "pictures", "the-last-firing.svg"), encoding="utf-8") as f:
            svg = f.read()
        self.assertTrue(svg.startswith('<svg xmlns="http://www.w3.org/2000/svg"'))
        self.assertIn('stroke-width="1.2"', svg)          # the double-lined current room
        self.assertIn('stroke-dasharray="3 3"', svg)      # stairs
        for letter in "TheStudio":
            self.assertIn(f">{letter}</text>", svg)

    def test_the_replay_is_animated_and_its_tint_moves(self):
        # Turn 42: the best ending of The Last Firing, one frame per map change.
        import re
        with open(os.path.join(ROOT, "docs", "pictures", "the-last-firing-replay.svg"), encoding="utf-8") as f:
            svg = f.read()
        frames = re.findall(r'<g class="f f\d+">(.*?)</g>\n(?=<g class="f|</svg>)', svg, re.S)
        self.assertGreater(len(frames), 5)
        self.assertIn("@keyframes kf", svg)
        tints = [re.search(r'<rect class="tint"[^>]*>', fr).group(0) for fr in frames]
        self.assertGreater(len(set(tints)), 3)                  # the player moves about
        self.assertIn("lock", frames[0])                        # the cellar and the shed are barred
        self.assertNotIn("lock", frames[-1])                    # and both are open by the end


if __name__ == "__main__":
    unittest.main()
