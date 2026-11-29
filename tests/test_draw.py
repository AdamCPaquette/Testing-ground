"""Turn 22: math builtins (sin cos tan atan2 exp log, pi tau) and kiln/lib/draw.kn."""
import math
import os
import unittest
from kiln import run
from kiln.errors import KilnRuntimeError
from tests.test_notebook import cli

ROOT = os.path.join(os.path.dirname(__file__), "..")


def val(src):
    return run(src)[0]


def draw(expr):
    return val('let draw = import "draw"\n' + expr)


class TestMath(unittest.TestCase):
    def test_trig_and_constants(self):
        self.assertEqual(val("[sin(0), cos(0), tan(0)]"), [0.0, 1.0, 0.0])
        self.assertAlmostEqual(val("sin(pi / 6)"), 0.5)
        self.assertAlmostEqual(val("atan2(1, -1)"), 3 * math.pi / 4)
        self.assertEqual(val("tau / pi"), 2.0)

    def test_exp_and_log(self):
        self.assertAlmostEqual(val("log(exp(3))"), 3)
        self.assertEqual(val("[log(1), log(1000, 10) == log(1000, 10), log(8, 2)]"), [0.0, True, 3.0])
        self.assertEqual(val("exp(0)"), 1.0)

    def test_domain_errors_are_kiln_errors(self):
        for src, msg in [("log(0)", "non-positive"), ("log(-2)", "non-positive"),
                         ("log(8, 1)", "base"), ("log(8, 0)", "base"),
                         ("exp(1000)", "overflows"), ('sin("x")', "sin"),
                         ("atan2(1)", "atan2")]:
            with self.subTest(src=src), self.assertRaisesRegex(KilnRuntimeError, msg):
                val(src)

    def test_pi_is_a_prelude_constant_not_reassignable(self):
        with self.assertRaises(KilnRuntimeError):
            val("pi = 3")


class TestDraw(unittest.TestCase):
    def test_spark(self):
        self.assertEqual(draw("draw.spark([0, 7, 1, 3])"), "▁█▂▄")
        self.assertEqual(draw("draw.spark([5, 5])"), "▄▄")
        self.assertEqual(draw("draw.spark([])"), "")

    def test_bars_scale_to_width_with_eighths(self):
        out = draw('draw.bars([["a", 4], ["bbb", 1], ["c", 0]], 8)').split("\n")
        self.assertEqual(out, ["a   │████████ 4", "bbb │██ 1", "c   │ 0"])
        self.assertEqual(draw('draw.bars([["x", 3], ["y", 2]], 1)'), "x │█ 3\ny │▋ 2")
        self.assertEqual(draw('draw.bars(%{b: 2, a: 1}, 2)'), "b │██ 2\na │█ 1")
        with self.assertRaisesRegex(KilnRuntimeError, "negative"):
            draw('draw.bars([["x", -1]], 5)')

    def test_buckets_and_histogram(self):
        self.assertEqual(draw("draw.buckets([0, 1, 2, 3, 4], 2)"), [[0, 2.0, 2], [2.0, 4, 3]])
        self.assertEqual(draw("draw.buckets([], 3)"), [])
        self.assertEqual(draw("map(draw.buckets([7, 7], 3), fn(b) -> b[2])"), [2, 0, 0])
        self.assertIn("0..2 │", draw("draw.histogram([0, 1, 2, 3, 4], 2, 10)"))

    def test_canvas_dots_map_to_braille_bits(self):
        # Each character is 2 pixels wide and 4 tall; dots are U+2800 + bits.
        self.assertEqual(draw("draw.render(draw.canvas(2, 1))"), "⠀⠀")
        self.assertEqual(draw("let c = draw.canvas(1, 1)\ndraw.dot(c, 0, 0)\ndraw.render(c)"), "⠁")
        self.assertEqual(draw("let c = draw.canvas(1, 1)\ndraw.dot(c, 1, 3)\ndraw.dot(c, 1, 3)\ndraw.render(c)"), "⢀")
        full = "let c = draw.canvas(1, 1)\nfor x in range(2) { for y in range(4) { draw.dot(c, x, y) } }\ndraw.render(c)"
        self.assertEqual(draw(full), "⣿")
        self.assertEqual(draw("let c = draw.canvas(1, 1)\ndraw.dot(c, -1, 9)\ndraw.dot(c, 2, 0)\ndraw.render(c)"), "⠀")
        with self.assertRaisesRegex(KilnRuntimeError, "at least 1x1"):
            draw("draw.canvas(0, 3)")

    def test_lines_are_connected(self):
        src = ("let c = draw.canvas(10, 3)\ndraw.line(c, 0, 0, 19, 11)\n"
               "map(range(20), fn(x) -> count(range(12), fn(y) -> draw.is_set(c, x, y)))")
        self.assertTrue(all(n >= 1 for n in draw(src)))
        self.assertEqual(draw("let c = draw.canvas(3, 1)\ndraw.line(c, 0, 0, 5, 0)\ndraw.render(c)"), "⠉⠉⠉")
        self.assertEqual(draw("let c = draw.canvas(1, 1)\ndraw.line(c, 0, 3, 0, 0)\ndraw.render(c)"), "⡇")

    def test_bitmap_accepts_numbers_booleans_and_text(self):
        self.assertEqual(draw("draw.bitmap([[1, 1], [0, 0], [true, false], [nil, 1]])"), "\u288d")  # bits 1 + 8 + 4 + 128
        self.assertEqual(draw('draw.bitmap(["##", "  ", "# ", " #"])'), "\u288d")  # bits 1 + 8 + 4 + 128
        self.assertEqual(draw("draw.bitmap([])"), "⠀")

    def test_plot_has_axes_and_range_labels(self):
        out = draw("draw.plot([fn(x) -> x], 0, 10, 10, 3)").split("\n")
        self.assertEqual(len(out), 5)
        self.assertTrue(out[0].startswith("10 ┤"), out[0])
        self.assertTrue(out[2].startswith(" 0 ┤"), out[2])
        self.assertEqual(out[3], "   └──────────")
        self.assertEqual(out[4].split(), ["0", "10"])
        # A rising line: top-right and bottom-left cells are lit.
        self.assertNotEqual(out[0][-1], "⠀")
        self.assertNotEqual(out[2][4], "⠀")
        with self.assertRaisesRegex(KilnRuntimeError, "x0 < x1"):
            draw("draw.plot([sin], 1, 1, 10, 3)")

    def test_scatter(self):
        self.assertEqual(draw("draw.scatter([[0, 0], [1, 1]], 1, 1)"), "\u2848")  # (0,0) is bottom-left: bit 64; (1,1) top-right: bit 8
        self.assertEqual(draw("draw.scatter([], 2, 1)"), "⠀⠀")

    def test_draw_module_checks_clean(self):
        status, out, err = cli("check", os.path.join(ROOT, "kiln", "lib", "draw.kn"))
        self.assertEqual(status, 0, out + err)


class TestSheet(unittest.TestCase):
    """Turn 24: text sheets (boxes, labels, lines) for readable diagrams."""

    def test_boxes_lines_and_labels(self):
        out = draw('let s = draw.sheet(16, 4)\n'
                   'draw.box(s, 0, 0, 7, 3, "light")\n'
                   'draw.write(s, 2, 1, "hi")\n'
                   'draw.hline(s, 7, 1, 3, "─")\n'
                   'draw.box(s, 10, 0, 4, 3, "double")\n'
                   'draw.show(s)')
        self.assertEqual(out.split("\n"), ["┌─────┐   ╔══╗", "│ hi  │───║  ║", "└─────┘   ╚══╝"])

    def test_clipping_and_trimming(self):
        out = draw('let s = draw.sheet(4, 3)\ndraw.write(s, 2, 0, "abcdef")\n'
                   'draw.vline(s, 0, -1, 9, "|")\ndraw.put(s, 9, 9, "x")\ndraw.show(s)')
        self.assertEqual(out, "| ab\n|\n|")
        self.assertEqual(draw("draw.show(draw.sheet(3, 3))"), "")
        self.assertEqual(draw('let s = draw.sheet(2, 2)\ndraw.put(s, 1, 0, "q")\n[draw.get(s, 1, 0), draw.get(s, 5, 0)]'),
                         ["q", None])

    def test_box_styles_and_errors(self):
        self.assertEqual(draw('draw.show(draw.box(draw.sheet(3, 3), 0, 0, 3, 3, "heavy"))'), "┏━┓\n┃ ┃\n┗━┛")
        self.assertEqual(draw('draw.show(draw.box(draw.sheet(2, 2), 0, 0, 2, 2, "dashed"))'), "┌┐\n└┘")
        with self.assertRaisesRegex(KilnRuntimeError, "unknown style"):
            draw('draw.box(draw.sheet(3, 3), 0, 0, 3, 3, "wavy")')
        with self.assertRaisesRegex(KilnRuntimeError, "at least 2x2"):
            draw('draw.box(draw.sheet(3, 3), 0, 0, 1, 3, "light")')
        with self.assertRaisesRegex(KilnRuntimeError, "at least 1x1"):
            draw("draw.sheet(0, 1)")


class TestGallery(unittest.TestCase):
    def test_docs_gallery_is_up_to_date(self):
        cwd = os.getcwd()
        os.chdir(ROOT)
        try:
            status, out, err = cli("notebook", "docs/gallery.kn", "--check")
        finally:
            os.chdir(cwd)
        self.assertEqual(status, 0, err + "\n(re-run: python -m kiln notebook docs/gallery.kn)")


if __name__ == "__main__":
    unittest.main()
