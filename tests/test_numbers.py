"""Turn 13: number literals (hex/bin/oct, exponents), // and **."""
import os
import unittest
from kiln import run, Interpreter
from kiln.errors import KilnRuntimeError, KilnSyntaxError

ROOT = os.path.join(os.path.dirname(__file__), "..")


def val(src):
    return run(src)[0]


class TestLiterals(unittest.TestCase):
    def test_bases(self):
        self.assertEqual(val("[0xff, 0XFF, 0b1010, 0o17, 0x_ff_ff, 0b1111_0000]"),
                         [255, 255, 10, 15, 65535, 240])

    def test_exponents_make_floats(self):
        self.assertEqual(val("[1e3, 2.5e-3, 6.02E+23, 1_000e0]"), [1000.0, 0.0025, 6.02e23, 1000.0])
        self.assertIsInstance(val("1e3"), float)

    def test_bad_literals(self):
        for src in ["0x", "0b", "12abc", "0b102", "1e", "3x"]:
            with self.subTest(src=src), self.assertRaises(KilnSyntaxError):
                val(src)

    def test_dot_after_int_is_field_access(self):
        # `3.foo` lexes as 3 then .foo (field access), which fails at run time.
        with self.assertRaisesRegex(KilnRuntimeError, 'cannot index number 3 with "foo"'):
            val("3.foo")

    def test_printed_floats_read_back(self):
        for x in ["1e20", "1.5e-07", "123.0"]:
            with self.subTest(x=x):
                self.assertEqual(val(f"num(str({x})) == {x}"), True)
                self.assertEqual(val(f"{val(f'str({x})')} == {x}"), True)


class TestOperators(unittest.TestCase):
    def test_floor_division(self):
        self.assertEqual(val("[7 // 2, -7 // 2, 7.5 // 2, 6 // 3, 6.0 // 3]"), [3, -4, 3.0, 2, 2.0])
        self.assertIsInstance(val("6 // 3"), int)
        with self.assertRaisesRegex(KilnRuntimeError, "division by zero"):
            val("1 // 0")

    def test_floor_division_precedence(self):
        self.assertEqual(val("1 + 7 // 2 * 2"), 7)

    def test_power(self):
        self.assertEqual(val("[2 ** 10, 2 ** -1, 2 ** 0.5 ** 2, 9 ** 0.5]"), [1024, 0.5, 2 ** 0.25, 3.0])

    def test_power_is_right_assoc_and_tighter_than_minus(self):
        self.assertEqual(val("[2 ** 3 ** 2, -2 ** 2, (-2) ** 2, 2 * 3 ** 2, 2 ** -2 ** 2]"),
                         [512, -4, 4, 18, 2 ** -4])

    def test_power_binds_after_postfix(self):
        self.assertEqual(val("let xs = [3]; let f = fn() -> 2; xs[0] ** f()"), 9)

    def test_power_errors(self):
        with self.assertRaisesRegex(KilnRuntimeError, "too large"):
            val("10 ** 10 ** 10")
        with self.assertRaisesRegex(KilnRuntimeError, "zero to a negative power"):
            val("0 ** -1")
        with self.assertRaisesRegex(KilnRuntimeError, r"\(-8\) \*\* 0.5 is not a real number"):
            val("(-8) ** 0.5")
        with self.assertRaisesRegex(KilnRuntimeError, "overflows"):
            val("10.0 ** 400")
        with self.assertRaisesRegex(KilnRuntimeError, "cannot apply '\\*\\*'"):
            val('"a" ** 2')

    def test_star_star_on_next_line_starts_nothing(self):
        with self.assertRaises(KilnSyntaxError):
            val("2\n** 3")


class TestLispExample(unittest.TestCase):
    def test_demo_runs(self):
        interp = Interpreter()
        path = os.path.join(ROOT, "examples", "lisp", "main.kn")
        with open(path) as f:
            interp.run(f.read(), path)
        self.assertIn("qsort: (1 1 2 3 3 4 5 5 5 6 9)", interp.output)
        self.assertIn("sum-to 2500: 3126250", interp.output)
        self.assertEqual(interp.output[-1], "=> 18446744073709551616")


if __name__ == "__main__":
    unittest.main()
