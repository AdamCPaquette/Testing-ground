"""Turn 17: capture(), and `kiln notebook` (kiln/notebook.kn)."""
import io
import os
import tempfile
import textwrap
import unittest
from contextlib import redirect_stdout, redirect_stderr
from unittest import mock
from kiln import run
from kiln.__main__ import main
from kiln.checker import check
from kiln.errors import KilnRuntimeError

ROOT = os.path.join(os.path.dirname(__file__), "..")


def cli(*args):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err), mock.patch("sys.stdin", io.StringIO("")):
        status = main(["kiln", *args])
    return status, out.getvalue(), err.getvalue()


def notebook(src):
    """Render `src` as a notebook; return (status, markdown, stdout)."""
    d = tempfile.mkdtemp()
    path = os.path.join(d, "nb.kn")
    with open(path, "w") as f:
        f.write(textwrap.dedent(src))
    status, out, _ = cli("notebook", path)
    with open(os.path.join(d, "nb.md")) as f:
        return status, f.read(), out


class TestCapture(unittest.TestCase):
    def test_collects_print_and_returns_value(self):
        self.assertEqual(run('capture(fn(x) { print("a", x); print("b"); x * 2 }, 21)')[0],
                         {"value": 42, "output": ["a 21", "b"]})

    def test_output_outside_is_untouched_and_nesting_works(self):
        value, out = run('print("before")\n'
                         'let r = capture(fn() { print("outer"); capture(fn() -> print("inner")) })\n'
                         'print("after")\nr')
        self.assertEqual(out, ["before", "after"])
        self.assertEqual(value, {"value": {"value": None, "output": ["inner"]}, "output": ["outer"]})

    def test_errors_propagate_and_output_is_restored(self):
        value, out = run('let r = try(capture, fn() { print("lost?"); 1 / 0 })\nprint("still here")\nr.err')
        self.assertEqual((value, out), ("division by zero", ["still here"]))

    def test_with_try_inside_keeps_both(self):
        self.assertEqual(run('let c = context()\ncapture(fn() -> try(eval, c, "print(1)\\nnope")).output')[0], ["1"])


class TestNotebook(unittest.TestCase):
    def test_cells_prose_code_output_value(self):
        status, md, out = notebook('''\
            # Intro prose.

            # %% First
            # Some *markdown*.
            let x = 20
            print("x is", x)
            x + 1
            ''')
        self.assertEqual(status, 0)
        self.assertIn("wrote", out)
        self.assertEqual(md, textwrap.dedent('''\
            Intro prose.

            ## First

            Some *markdown*.

            ```kiln
            let x = 20
            print("x is", x)
            x + 1
            ```

            ```text
            x is 20
            => 21
            ```
            '''))

    def test_definitions_carry_across_cells_and_lets_show_no_value(self):
        _, md, _ = notebook('''\
            # %% a
            let f = fn(n) {
              n * 3
            }
            # %% b
            f(5)
            ''')
        self.assertNotIn("<fn f>", md)
        self.assertIn("=> 15", md)

    def test_nil_value_shows_nothing(self):
        _, md, _ = notebook('# %%\nprint("hi")\n')
        self.assertIn("```text\nhi\n```", md)
        self.assertNotIn("=>", md)

    def test_error_in_place_file_line_numbers_and_later_cells_run(self):
        status, md, out = notebook('''\
            # %% def
            let boom = fn() -> 1 / 0
            # %% bad
            print("partial")
            boom()
            # %% after
            "still ran"
            ''')
        self.assertEqual(status, 1)
        self.assertIn("1 error", out)
        self.assertIn("partial\nerror: division by zero", md)
        self.assertIn("nb.kn#cell1:2:22", md)          # the file's own line 2, in cell 1's source
        self.assertIn("2 | let boom = fn() -> 1 / 0", md)
        self.assertIn("called at", md)
        self.assertIn('=> "still ran"', md)

    def test_syntax_error_in_a_cell(self):
        status, md, _ = notebook("# %%\nlet = 1\n# %%\n2\n")
        self.assertEqual(status, 1)
        self.assertIn("syntax error", md)
        self.assertIn("=> 2", md)

    def test_check_mode(self):
        d = tempfile.mkdtemp()
        path = os.path.join(d, "n.kn")
        with open(path, "w") as f:
            f.write("# %%\n1 + 1\n")
        self.assertEqual(cli("notebook", path, "--check")[0], 1)       # no .md yet
        self.assertEqual(cli("notebook", path)[0], 0)
        status, out, _ = cli("notebook", path, "--check")
        self.assertEqual((status, "up to date" in out), (0, True))
        with open(path, "a") as f:
            f.write("# %%\n3\n")
        status, _, err = cli("notebook", path, "--check")
        self.assertEqual((status, "out of date" in err), (1, True))

    def test_output_path_and_usage(self):
        d = tempfile.mkdtemp()
        src, dst = os.path.join(d, "a.kn"), os.path.join(d, "out.md")
        with open(src, "w") as f:
            f.write("1")
        self.assertEqual(cli("notebook", src, "-o", dst)[0], 0)
        self.assertTrue(os.path.exists(dst))
        self.assertEqual(cli("notebook")[0], 2)
        status, _, err = cli("notebook", os.path.join(d, "missing.kn"))
        self.assertEqual(status, 1)
        self.assertTrue(err.startswith("notebook: "), err)

    def test_notebook_tool_checks_clean(self):
        with open(os.path.join(ROOT, "kiln", "notebook.kn")) as f:
            self.assertEqual(check(f.read(), "kiln/notebook.kn"), [])


class TestFigures(unittest.TestCase):
    """Turn 40: a cell whose value is an SVG is written beside the .md and embedded."""

    SRC = textwrap.dedent("""\
        # %% Setup
        let draw = import "draw"
        # %% A box, drawn!
        draw.svg(draw.sheet_of("┌┐"))
        # %%
        print("two")
        "<svg/>"
        # %%
        "<sv not an image"
        """)

    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.src = os.path.join(self.d, "nb.kn")
        with open(self.src, "w") as f:
            f.write(self.SRC)

    def fig(self, name):
        return os.path.join(self.d, "nb", name)

    def test_figures_are_written_and_linked(self):
        status, out, _ = cli("notebook", self.src)
        self.assertEqual(status, 0)
        self.assertIn("(4 cells, 0 errors, 2 figures)", out)
        with open(os.path.join(self.d, "nb.md")) as f:
            md = f.read()
        self.assertIn("```\n\n![A box, drawn!](nb/02-a-box-drawn.svg)\n", md)
        self.assertIn("```text\ntwo\n```\n\n![cell 3](nb/03.svg)\n", md)
        self.assertIn('=> "<sv not an image"', md)
        self.assertNotIn("=> \"<svg", md)
        with open(self.fig("02-a-box-drawn.svg")) as f:
            self.assertTrue(f.read().startswith("<svg xmlns="))
        with open(self.fig("03.svg")) as f:
            self.assertEqual(f.read(), "<svg/>")

    def test_check_covers_figures_and_leftovers(self):
        cli("notebook", self.src)
        self.assertEqual(cli("notebook", self.src, "--check")[0], 0)
        with open(self.fig("03.svg"), "w") as f:
            f.write("<svg>old</svg>")
        status, _, err = cli("notebook", self.src, "--check")
        self.assertEqual(status, 1)
        self.assertIn("out of date with", err)
        self.assertIn("03.svg", err)
        self.assertNotIn("nb.md", err)
        cli("notebook", self.src)
        with open(self.fig("09-gone.svg"), "w") as f:
            f.write("<svg/>")
        status, _, err = cli("notebook", self.src, "--check")
        self.assertEqual(status, 1)
        self.assertIn("09-gone.svg any more", err)

    def test_figures_in_safe_mode_and_with_o(self):
        out_md = os.path.join(self.d, "sub", "out.md")
        os.mkdir(os.path.join(self.d, "sub"))
        self.assertEqual(cli("notebook", "--safe", self.src, "-o", out_md)[0], 0)
        self.assertTrue(os.path.exists(os.path.join(self.d, "sub", "out", "03.svg")))
        with open(out_md) as f:
            self.assertIn("](out/03.svg)", f.read())


class TestTour(unittest.TestCase):
    def test_docs_tour_is_up_to_date(self):
        cwd = os.getcwd()
        os.chdir(ROOT)
        try:
            status, out, err = cli("notebook", "docs/tour.kn", "--check")
        finally:
            os.chdir(cwd)
        self.assertEqual(status, 0, err + "\n(re-run: python -m kiln notebook docs/tour.kn)")


if __name__ == "__main__":
    unittest.main()
