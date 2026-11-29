"""Turn 10: the random and prop modules (their own tests are in tests/kiln/),
plus `python -m kiln` refusing to run programs that `kiln check` finds errors in."""
import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from kiln import run
from kiln.__main__ import main
from kiln.testing import run_file


def cli(*args):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        status = main(["kiln", *args])
    return status, out.getvalue(), err.getvalue()


class TestCheckBeforeRun(unittest.TestCase):
    def test_check_errors_stop_the_run(self):
        status, out, err = cli("-e", 'print("side effect"); prnt(1)')
        self.assertEqual(status, 1)
        self.assertEqual(out, "")                     # nothing ran
        self.assertIn("undefined name 'prnt' (did you mean 'print'?)", err)
        self.assertIn("not running <-e>: kiln check found 1 error (use --no-check", err)

    def test_no_check_runs_anyway(self):
        status, out, err = cli("--no-check", "-e", 'print("side effect"); prnt(1)')
        self.assertEqual((status, out), (1, "side effect\n"))
        self.assertIn("undefined name 'prnt'", err)

    def test_warnings_do_not_block(self):
        status, out, _ = cli("-e", "let f = fn() { let unused = 1; 2 }; print(f())")
        self.assertEqual((status, out), (0, "2\n"))

    def test_files_are_checked_too(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "bad.kn")
            with open(path, "w") as f:
                f.write("let f = fn(a) -> a\nprint(f(1, 2))\n")
            status, out, err = cli(path)
        self.assertEqual((status, out), (1, ""))
        self.assertIn("f() takes 1 arg, got 2", err)


class TestPropModule(unittest.TestCase):
    def test_failing_property_in_a_test_file(self):
        src = ('let %{ints, lists, property} = import "prop"\n'
               'property("all small", lists(ints(0, 1000)), fn(xs) -> all(xs, fn(x) -> x < 700))\n')
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "p_test.kn")
            with open(path, "w") as f:
                f.write(src)
            [r] = run_file(path)
        self.assertFalse(r.ok)
        self.assertIn("input:    [700]", r.report)
        self.assertIn("reason:   returned false", r.report)

    def test_random_is_deterministic_across_interpreters(self):
        src = 'let random = import "random"; let r = random.rng(2024); map(range(3), fn(_i) -> random.int(r, 0, 99))'
        self.assertEqual(run(src)[0], run(src)[0])

    def test_lib_modules_are_importable_by_name(self):
        self.assertEqual(run('let %{forall, ints} = import "prop"; forall(ints(0, 9), fn(n) -> n < 10)')[0], True)


class TestReadmeBlocks(unittest.TestCase):
    def test_every_kiln_block_parses(self):
        from kiln.parser import parse
        with open(os.path.join(os.path.dirname(__file__), "..", "README.md")) as f:
            blocks = f.read().split("```kiln")[1:]
        self.assertGreaterEqual(len(blocks), 3)
        for block in blocks:
            parse(block.split("```")[0], "<README>")


if __name__ == "__main__":
    unittest.main()
