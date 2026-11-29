"""Turn 23: The Last Firing, played through the real CLI with piped stdin."""
import io
import os
import tempfile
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


def play(stdin, *args):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err), mock.patch("sys.stdin", io.StringIO(stdin)):
        status = main(["kiln", GAME, *args])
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
        self.assertIn("║   The Studio   ╟─────╎       ?        ╎", out)
        self.assertIn("\n         ×\n", out)
    def test_save_file_survives_between_runs(self):
        # Turn 25: `save` writes the file named on the command line; a later run can `load` it.
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "game.save")
            self.assertEqual(play("load\n", path)[1].count("Couldn't load: there is no saved game"), 1)
            self.assertIn("Saved.", play("take lamp\ne\nsave\n", path)[1])
            status, out, err = play("load\ni\n", path)
        self.assertEqual((status, err), (0, ""))
        self.assertIn("Loaded.\nThe Glaze Room", out)
        self.assertIn("You are carrying an oil lamp.", out)


    def test_undo_through_the_cli(self):
        # Turn 26: undo works inside play(), and after the game has ended.
        status, out, _ = play("take lamp\nundo\ni\nquit\nundo\nlook\nquit\n\n")
        self.assertEqual(status, 0)
        self.assertIn("Undone: take lamp", out)
        self.assertIn("You are empty-handed.", out)
        self.assertEqual(out.count("Type undo to take that back"), 2)
        self.assertIn("Undone: quit", out)
        self.assertEqual(out.count("go home"), 2)

    def test_main_picks_the_second_game(self):
        # Turn 28: `main.kn lighthouse` plays The Keeper's Light.
        moves = ["n", "e", "take tinderbox", "w", "s", "d", "e", "take oil", "unbar door",
                 "w", "w", "n", "n", "u", "fill lamp", "light lamp"]
        status, out, err = play("\n".join(moves) + "\n", "lighthouse")
        self.assertEqual((status, err), (0, ""))
        self.assertTrue(out.startswith("THE KEEPER'S LIGHT"))
        self.assertIn("the ship is safe; 16 moves", " ".join(out.split()))

    def test_solve_prints_the_shortest_win(self):
        # Turn 48: `main.kn <game> --solve` searches for the best ending.
        status, out, err = play("", "lighthouse", "--solve")
        self.assertEqual((status, err), (0, ""))
        self.assertTrue(out.startswith("THE KEEPER'S LIGHT: 12 moves ("), out)
        self.assertIn("down, east, take can, unbar door", out)

    def test_main_picks_the_third_game(self):
        # Turn 43: `main.kn telegraph` plays The Snowbound Wire, with exits taken by name.
        moves = ["take telegram", "n", "take capsule", "put telegram in capsule", "s", "d", "take corn",
                 "e", "take crowbar", "w", "u", "n", "open hatch with crowbar", "climb ladder",
                 "feed pigeon", "tie capsule to pigeon", "release pigeon"]
        status, out, err = play("\n".join(moves) + "\n", "telegraph")
        self.assertEqual((status, err), (0, ""))
        self.assertTrue(out.startswith("THE SNOWBOUND WIRE"))
        self.assertIn("Exits: ladder, chute.", out)
        self.assertIn("the message got through; 17 moves", " ".join(out.split()))


if __name__ == "__main__":
    unittest.main()
