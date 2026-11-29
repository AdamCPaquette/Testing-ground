"""Turn 56: `kiln test --doc` runs the examples in doc comments as tests."""
import io
import os
import re
import tempfile
import textwrap
import unittest
from contextlib import redirect_stdout, redirect_stderr
from kiln.__main__ import main
from kiln.testing import main as run_tests, find_doc_files, run_doc, doc_examples

ROOT = os.path.join(os.path.dirname(__file__), "..")


def module(text, name="m.kn", d=None):
    d = d or tempfile.mkdtemp()
    path = os.path.join(d, name)
    with open(path, "w") as f:
        f.write(textwrap.dedent(text))
    return path


def runner(*args):
    out = []
    status = run_tests(list(args), out.append)
    return status, "\n".join(out)


class TestDocRunner(unittest.TestCase):
    def test_examples_pass_and_fail_with_doc_tools_messages(self):
        path = module("""\
            # Twice.
            #   m.twice(2)      # -> 4
            #   m.twice(3)      # -> 7
            #   m.twice("a")    # -> error: cannot apply
            #   m.twice(nil)    # -> error: nope
            let twice = fn(x) -> x * 2
            """)
        r = run_doc(path)
        self.assertEqual((r.ok, r.name), (False, "doc examples (4)"))
        self.assertIn(f"{path}:3: m.twice(3)\n    expected: 7\n    got:      6", r.report)
        self.assertIn(f"{path}:5: m.twice(nil)\n    expected an error containing \"nope\"\n    got the error:", r.report)
        self.assertNotIn(":4:", r.report)
        self.assertNotIn("FAIL", r.report)

    def test_setup_lines_and_their_failures(self):
        path = module("""\
            # Setup lines run before the next checked line, and not after it.
            #   let x = 20
            #   x + 1           # -> 21
            #
            #   let y = 1
            #   y               # -> 1
            #   let broken = nope
            let a = 1
            """)
        r = run_doc(path)
        self.assertEqual(r.name, "doc examples (2)")
        self.assertEqual(r.report, f"{path}:7: setup lines after the last example failed: undefined name 'nope'")

    def test_a_module_that_cannot_be_imported(self):
        path = module("#   1   # -> 1\nlet = oops\n")
        r = run_doc(path)
        self.assertFalse(r.ok)
        self.assertIn("can't import the module", r.report)

    def test_which_files_are_doc_tested(self):
        d = tempfile.mkdtemp()
        has = module("#   1 + 1   # -> 2\n", "has.kn", d)
        module("# Just prose, and   # -> an arrow in a sentence\n", "prose.kn", d)
        module("#   1   # -> 1\n", "x_test.kn", d)
        module("#   1   # -> 1\n", "notes.txt", d)
        self.assertEqual(find_doc_files([d]), [has])

    def test_the_cli_runs_tests_and_examples_together(self):
        d = tempfile.mkdtemp()
        module('test("t", fn() -> assert_eq(1, 1))\n', "a_test.kn", d)
        module("#   [1, 2] |> map(fn(x) -> x * 3)   # -> [3, 6]\n", "lib.kn", d)
        status, out = runner(d)                      # without --doc: just the test file
        self.assertEqual((status, out.splitlines()[-1]), (0, "1 passed, 0 failed"))
        status, out = runner("--doc", d)
        self.assertEqual(status, 0)
        self.assertIn("  ok    doc examples (1)", out)
        self.assertTrue(out.endswith("2 passed, 0 failed"), out)

    def test_coverage_counts_examples_against_the_module_not_their_own_lines(self):
        # An example evaluated under the module's own name would mark the
        # module's line 2 (the unused function's body) as run.
        path = module("""\
            let unused = fn() {
              42
            }

            # Adds one.
            #   let x = 1
            #   x + 1   # -> 2
            let one = 1
            """)
        # Run from the module's folder with a relative path, as in the repo,
        # where the module's import name and its file name are the same.
        out = io.StringIO()
        cwd = os.getcwd()
        os.chdir(os.path.dirname(path))
        try:
            with redirect_stdout(out):
                status = main(["kiln", "test", "--doc", "--coverage", "m.kn"])
        finally:
            os.chdir(cwd)
        self.assertEqual(status, 0)
        rows = [l for l in out.getvalue().splitlines() if "m.kn" in l and "%" in l]
        self.assertEqual(len(rows), 1, rows)
        row = rows[0]
        self.assertTrue(row.rstrip().endswith("missed: 2"), row)
        self.assertNotIn("#examples", out.getvalue())
        self.assertNotIn("<eval", out.getvalue())


class TestAgreesWithKilnDoc(unittest.TestCase):
    def test_every_module_counts_and_passes_the_same_as_kiln_doc_test(self):
        cwd = os.getcwd()
        os.chdir(ROOT)
        try:
            files = find_doc_files(["kiln", "examples"])
            self.assertGreaterEqual(len(files), 9)
            out = io.StringIO()
            with redirect_stdout(out), redirect_stderr(io.StringIO()):
                status = main(["kiln", "doc", "--test", *files])
            self.assertEqual(status, 0)
            counts = dict(re.findall(r"^(\w+): (\d+) examples, 0 failed$", out.getvalue(), re.M))
            for path in files:
                r = run_doc(path)
                name = os.path.basename(path)[:-3]
                with self.subTest(module=name):
                    self.assertTrue(r.ok, r.report)
                    self.assertEqual(r.name, f"doc examples ({counts[name]})")
        finally:
            os.chdir(cwd)

    def test_parsing_matches_on_the_stdlib(self):
        with open(os.path.join(ROOT, "kiln", "prelude.kn")) as f:
            blocks = doc_examples(f.read())
        checked = sum(1 for b in blocks for (_n, _c, want) in b if want is not None)
        self.assertEqual(checked, 35)


if __name__ == "__main__":
    unittest.main()
