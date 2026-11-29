"""Turn 23: The Last Firing, played through the real CLI with piped stdin."""
import io
import os
import unittest
from contextlib import redirect_stdout, redirect_stderr
from unittest import mock
from kiln.__main__ import main

GAME = os.path.join(os.path.dirname(__file__), "..", "examples", "adventure", "main.kn")
WALKTHROUGH = """take lamp
e
take matches
light lamp
dip
w
d
take clay
u
throw clay on wheel
e
glaze pot
w
x wheel
take key
n
use key on padlock
n
put pot in kiln
light kiln
"""


def play(stdin):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err), mock.patch("sys.stdin", io.StringIO(stdin)):
        status = main(["kiln", GAME])
    return status, out.getvalue(), err.getvalue()


class TestAdventure(unittest.TestCase):
    def test_walkthrough_reaches_the_best_ending(self):
        status, out, err = play(WALKTHROUGH)
        self.assertEqual((status, err), (0, ""))
        self.assertTrue(out.startswith("THE LAST FIRING"))
        self.assertIn("Dip what?", out)                  # a stray command is harmless
        flat = " ".join(out.split())                    # the ending is word-wrapped
        self.assertIn("deep, shining blue", flat)
        self.assertIn("best ending, 20 moves", flat)
        self.assertLessEqual(max(len(l) for l in out.splitlines()), 72 + len("> "))

    def test_end_of_input_just_stops(self):
        status, out, _ = play("look\n")
        self.assertEqual(status, 0)
        self.assertEqual(out.count("The Studio"), 2)


    def test_map_survives_word_wrapping(self):
        # Turn 24: play() wraps replies, but lines that fit are kept verbatim.
        status, out, _ = play("map\n")
        self.assertEqual(status, 0)
        self.assertIn("║   The Studio   ║─────╎       ?        ╎", out)
        self.assertIn("\n         ×\n", out)

if __name__ == "__main__":
    unittest.main()
