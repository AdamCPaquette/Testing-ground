"""Turn 36: `kiln test --coverage` (kiln/coverage.py)."""
import io
import os
import tempfile
import textwrap
import unittest
from contextlib import redirect_stdout
from kiln import Interpreter
from kiln import compiler as C
from kiln import interpreter as I
from kiln.coverage import Coverage, statement_lines, ranges, table
from kiln.testing import main as run_tests

MODULE = textwrap.dedent("""\
    # m: a module with a branch the test never takes.
    let grade = fn(n) {
      if n >= 50 {
        "pass"
      } else {
        "fail"
      }
    }
    let kind = fn(x) -> match x {
      [] -> "empty"
      _ -> "other"
    }
    let unused = fn() -> 1
    """)

TEST = textwrap.dedent("""\
    let m = import "m"
    test("grades", fn() {
      assert_eq(m.grade(70), "pass")
      assert_eq(m.kind([]), "empty")
    })
    """)


class TestStatementLines(unittest.TestCase):
    def test_statements_arms_and_arrow_bodies(self):
        # let lines, the if (3), both branches' statements (4, 6), the match
        # arms' bodies (10, 11), and arrow bodies (9's match, 13's 1).
        self.assertEqual(statement_lines(MODULE, "m.kn"), [2, 3, 4, 6, 9, 10, 11, 13])
        self.assertEqual(statement_lines("let f = fn(x) ->\n  x + 1\nif f(1) > 1 { 2 } else if true { 3 }\n", "t.kn"),
                         [1, 2, 3])

    def test_ranges(self):
        self.assertEqual(ranges([3, 4, 5, 9, 11, 12]), "3-5, 9, 11-12")
        self.assertEqual(ranges([]), "")


class TestCoverage(unittest.TestCase):
    def test_a_run_reports_what_it_missed(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "m.kn"), "w") as f:
                f.write(MODULE)
            with open(os.path.join(d, "m_test.kn"), "w") as f:
                f.write(TEST)
            lines = []
            status = run_tests(["--coverage", d], out=lines.append)
        self.assertEqual(status, 0)
        self.assertIn("\n1 passed, 0 failed", lines)
        rows = [l for l in lines if "m.kn" in l and "%" in l]
        self.assertEqual(len(rows), 1, lines)              # the test file itself isn't measured
        self.assertIn("6/8", rows[0])
        self.assertIn("missed: 6, 11", rows[0])            # the else branch and the other arm
        # (unused's body, `-> 1`, is on its `let` line, which ran: this is
        # line coverage, like Python's.)
        self.assertTrue(any(l.startswith("  kiln/prelude.kn") for l in lines))
        self.assertTrue(lines[-1].lstrip().startswith("total"))

    def test_coverage_cleans_up_after_itself(self):
        compilers, prelude = dict(C._COMPILERS), I._prelude_ast
        with Coverage() as cov:
            self.assertEqual(Interpreter().run("let f = fn(x) -> x * 2\nf(21)"), 42)
        self.assertEqual(C._COMPILERS, compilers)
        self.assertIs(I._prelude_ast, prelude)
        self.assertIn(("<input>", 2), cov.hits)
        # Code compiled after it ends isn't measured, and still works.
        before = set(cov.hits)
        self.assertEqual(Interpreter().run("1 + 1"), 2)
        self.assertEqual(cov.hits, before)

    def test_the_repo_suite_covers_the_stdlib(self):
        # The point of the tool: every statement of the standard modules and
        # the prelude runs under `kiln test`. A new untested branch shows up here.
        out = io.StringIO()
        cwd = os.getcwd()
        os.chdir(os.path.join(os.path.dirname(__file__), ".."))
        try:
            with redirect_stdout(out):
                status = run_tests(["--coverage", "tests"])
        finally:
            os.chdir(cwd)
        self.assertEqual(status, 0)
        rows = {l.split()[0]: l for l in out.getvalue().splitlines() if "%" in l}
        for path in ["kiln/prelude.kn", "kiln/lib/json.kn", "kiln/lib/random.kn", "kiln/lib/prop.kn",
                     "kiln/lib/draw.kn", "examples/lisp/lisp.kn", "examples/adventure/game.kn",
                     "examples/adventure/lighthouse.kn", "examples/adventure/telegraph.kn",
                     "examples/adventure/solve.kn"]:
            self.assertIn("100%", rows.get(path, ""), f"{path}: {rows.get(path)}")
        # The engine keeps one defensive arm no caller reaches (`_list_names([])`, line 117).
        self.assertTrue(rows["examples/adventure/engine.kn"].endswith("missed: 117"), rows["examples/adventure/engine.kn"])

    def test_the_doc_examples_alone_cover_the_stdlib(self):
        # Turn 61: the examples in the doc comments, run with `kiln test
        # --doc`, reach every statement of the prelude, the builtins and the
        # standard modules on their own. An undocumented branch shows up here.
        out = io.StringIO()
        cwd = os.getcwd()
        os.chdir(os.path.join(os.path.dirname(__file__), ".."))
        try:
            with redirect_stdout(out):
                status = run_tests(["--doc", "--coverage", "kiln"])
        finally:
            os.chdir(cwd)
        self.assertEqual(status, 0)
        rows = {l.split()[0]: l for l in out.getvalue().splitlines() if "%" in l}
        for path in ["kiln/prelude.kn", "kiln/builtins.kn", "kiln/lib/json.kn", "kiln/lib/random.kn",
                     "kiln/lib/prop.kn", "kiln/lib/draw.kn"]:
            self.assertIn("100%", rows.get(path, ""), f"{path}: {rows.get(path)}")

    def test_missed_lists_every_line(self):
        # Turn 59: the report cuts a long list of missed lines short at 60
        # characters; --missed (or width=None) prints all of them.
        rows = [("m.kn", list(range(1, 200, 2)), set())]
        cut = table(rows)[1]
        self.assertTrue(cut.endswith(", ..."), cut)
        full = table(rows, None)[1]
        self.assertTrue(full.endswith("missed: " + ranges(list(range(1, 200, 2)))), full)
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "m.kn"), "w") as f:
                f.write(MODULE)
            with open(os.path.join(d, "m_test.kn"), "w") as f:
                f.write(TEST)
            lines = []
            self.assertEqual(run_tests(["--coverage", "--missed", d], out=lines.append), 0)
        self.assertTrue(any("m.kn" in l and "missed: 6, 11" in l for l in lines), lines)

    def test_empty_table(self):
        self.assertEqual(table([]), ["coverage: no Kiln code outside the test files ran"])
