"""Turn 6: string interpolation and the string / number / ordering stdlib."""
import os
import unittest
from kiln import run, Interpreter
from kiln.interpreter import KilnRuntimeError
from kiln.lexer import KilnSyntaxError


def val(src):
    return run(src)[0]


class TestInterpolation(unittest.TestCase):
    def test_basic_holes(self):
        self.assertEqual(val('let n = 3; "n={n}, n*2={n * 2}"'), "n=3, n*2=6")
        self.assertEqual(val('"{1}{2}"'), "12")
        self.assertEqual(val('let who = "ada"; "{who}"'), "ada")

    def test_values_use_str_form(self):
        self.assertEqual(val('"{[1, "a"]} {%{k: nil}} {true} {2.0}"'), '[1, "a"] %{k: nil} true 2.0')

    def test_strings_without_holes_are_plain(self):
        self.assertEqual(val('"plain"'), "plain")
        self.assertEqual(val('"a } b"'), "a } b")

    def test_escaped_braces(self):
        self.assertEqual(val('"\\{x\\} {1}"'), "{x} 1")

    def test_nested_strings_and_holes(self):
        self.assertEqual(val('let xs = [1, 2]; "{join(xs, ", ")} | {"inner {len(xs)}"}"'), "1, 2 | inner 2")

    def test_maps_and_blocks_inside_holes(self):
        self.assertEqual(val('"{%{a: 1}.a} {{ let t = 2; t * t }}"'), "1 4")
        self.assertEqual(val('"{match 2 { 2 -> "two", _ -> "?" }}"'), "two")

    def test_multiline_hole(self):
        self.assertEqual(val('"sum: {\n  [1, 2, 3]\n    |> sum\n}"'), "sum: 6")

    def test_hole_sees_local_scope(self):
        self.assertEqual(val('let f = fn(x) -> "<{x}>"; map([1, 2], f)'), ["<1>", "<2>"])

    def test_string_patterns_still_need_plain_strings(self):
        with self.assertRaises(KilnSyntaxError):
            val('match "a" { "{1}" -> 1 }')

    def test_syntax_errors_with_exact_columns(self):
        cases = [('print("a {} b")', "empty {}", 10),
                 ('print("a {x")', "unclosed '{'", 10),
                 ('print("a {x 1} b")', "expected '}'", 13)]
        for src, msg, col in cases:
            with self.assertRaisesRegex(KilnSyntaxError, msg) as cm:
                val(src)
            self.assertEqual(cm.exception.pos.col + 1, col, src)

    def test_runtime_error_points_inside_hole(self):
        with self.assertRaises(KilnRuntimeError) as cm:
            val('let x = 1\nprint("a {x + nope} b")')
        e = cm.exception
        self.assertEqual((int(e.pos), e.pos.col), (2, 14))
        self.assertIn("2 | print(\"a {x + nope} b\")", e.render())

    def test_lines_after_multiline_string_stay_correct(self):
        with self.assertRaises(KilnRuntimeError) as cm:
            val('let s = "a {\n1\n} b"\nnope')
        self.assertEqual(int(cm.exception.pos), 4)

    def test_braces_in_str_output_round_trip(self):
        interp = Interpreter()
        shown = interp.run('str(%{a: "x\\{y\\}\\n"})')
        self.assertEqual(shown, '%{a: "x\\{y\\}\\n"}')
        self.assertEqual(interp.run(shown), {"a": "x{y}\n"})


class TestStringLib(unittest.TestCase):
    def test_split(self):
        self.assertEqual(val('split("a,b,,c", ",")'), ["a", "b", "", "c"])
        self.assertEqual(val('split("  two   words ")'), ["two", "words"])
        self.assertEqual(val('split("abc", "")'), ["a", "b", "c"])
        self.assertEqual(val('lines("x\\ny")'), ["x", "y"])

    def test_case_trim_affixes(self):
        self.assertEqual(val('[upper("ab"), lower("CD"), trim("  e ")]'), ["AB", "cd", "e"])
        self.assertEqual(val('[starts_with("kiln", "ki"), ends_with("kiln", "x")]'), [True, False])
        self.assertEqual(val('replace("a-b-c", "-", "+")'), "a+b+c")
        self.assertEqual(val('repeat("ab", 3)'), "ababab")

    def test_index_of_and_contains(self):
        self.assertEqual(val('[index_of("hello", "l"), index_of("hello", "z")]'), [2, None])
        self.assertEqual(val('[index_of([1, 2.0], 2), index_of([true], 1)]'), [1, None])
        self.assertIs(val('contains_text("kiln", "il")'), True)

    def test_padding(self):
        self.assertEqual(val('"[{pad_left(7, 3)}][{pad_right("ab", 4)}][{pad_left("long", 2)}]"'),
                         "[  7][ab  ][long]")

    def test_num(self):
        self.assertEqual(val('map(["42", " 7 ", "-1.5", "1_000", "x", "", "nan", "inf"], num)'),
                         [42, 7, -1.5, 1000, None, None, None, None])
        self.assertEqual(val("num(3)"), 3)

    def test_string_comparison(self):
        self.assertEqual(val('["a" < "b", "b" <= "a", "z" > "y", "x" >= "x"]'), [True, False, True, True])
        with self.assertRaisesRegex(KilnRuntimeError, "cannot apply '<'"):
            val('"a" < 1')

    def test_type_errors_name_the_builtin(self):
        with self.assertRaisesRegex(KilnRuntimeError, r"upper\(\) expects a string, got number 3"):
            val("upper(3)")
        with self.assertRaisesRegex(KilnRuntimeError, r"split\(\) expects a string"):
            val('split("a", 1)')


class TestNumbersAndOrdering(unittest.TestCase):
    def test_math(self):
        self.assertEqual(val("[abs(-3), floor(2.7), ceil(2.1), floor(-1.5)]"), [3, 2, 3, -2])
        self.assertEqual(val("[round(2.567, 2), round(3.7), sqrt(16), sqrt(2.25)]"), [2.57, 4, 4, 1.5])
        with self.assertRaisesRegex(KilnRuntimeError, "negative"):
            val("sqrt(-1)")

    def test_sort(self):
        self.assertEqual(val("sort([3, 1.5, 2])"), [1.5, 2, 3])
        self.assertEqual(val('sort(["pear", "apple"])'), ["apple", "pear"])
        self.assertEqual(val("sort([[2, 1], [1, 9], [1, 2]])"), [[1, 2], [1, 9], [2, 1]])
        self.assertEqual(val("let xs = [2, 1]; sort(xs); xs"), [2, 1])   # sort copies

    def test_sort_by_is_stable_and_supports_compound_keys(self):
        src = """
        let people = [%{n: "cy", a: 30}, %{n: "al", a: 25}, %{n: "bo", a: 30}]
        [sort_by(people, fn(p) -> p.a) |> map(fn(p) -> p.n),
         sort_by(people, fn(p) -> [-p.a, p.n]) |> map(fn(p) -> p.n)]
        """
        self.assertEqual(val(src), [["al", "cy", "bo"], ["bo", "cy", "al"]])

    def test_unorderable(self):
        with self.assertRaisesRegex(KilnRuntimeError, "mix of numbers and strings"):
            val('sort([1, "a"])')
        with self.assertRaisesRegex(KilnRuntimeError, "can't order bool"):
            val("sort([true, false])")
        with self.assertRaisesRegex(KilnRuntimeError, "can't order nil"):
            val("sort_by([1], fn(x) -> nil)")

    def test_error_in_key_fn_has_a_frame(self):
        with self.assertRaises(KilnRuntimeError) as cm:
            val("sort_by([1, 2], fn(x) -> x.y)")
        self.assertIn("called by a builtin", cm.exception.render())

    def test_prelude_helpers(self):
        self.assertEqual(val('[min([4, 2, 9]), max(["a", "z"]), min([])]'), [2, "z", None])
        self.assertEqual(val("uniq([1, 2, 1.0, 3, 2])"), [1, 2, 3])
        self.assertEqual(val("flat_map([1, 2], fn(x) -> [x, x * 10])"), [1, 10, 2, 20])
        self.assertEqual(val('chars("ab")'), ["a", "b"])


class TestReportExample(unittest.TestCase):
    def test_example_runs(self):
        with open(os.path.join(os.path.dirname(__file__), "..", "examples", "report.kn")) as f:
            _, printed = run(f.read())
        self.assertEqual(printed[1], "  1. the    ****** 6")
        self.assertEqual(printed[-1], "DONE {braces stay literal}")


if __name__ == "__main__":
    unittest.main()
