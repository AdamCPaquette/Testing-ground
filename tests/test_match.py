"""Turn 4: match expressions, literal patterns, alternatives and guards."""
import os
import unittest
from kiln import run
from kiln.interpreter import KilnRuntimeError
from kiln.lexer import KilnSyntaxError


def val(src):
    return run(src)[0]


class TestMatch(unittest.TestCase):
    def test_literal_arms(self):
        src = 'let f = fn(v) -> match v { 0 -> "zero", "hi" -> "greeting", true -> "yes", nil -> "nothing", _ -> "?" }'
        self.assertEqual(val(src + '; map([0, "hi", true, nil, 7], f)'),
                         ["zero", "greeting", "yes", "nothing", "?"])

    def test_literal_equality_is_kiln_equality(self):
        self.assertEqual(val('match 1.0 { 1 -> "one", _ -> "no" }'), "one")
        self.assertEqual(val('match true { 1 -> "one", _ -> "no" }'), "no")

    def test_negative_literals_on_new_lines(self):
        src = """
        let sign = fn(n) -> match n {
          0 -> "zero"
          -1 -> "minus one"
          -2.5 | -3 -> "odd ones"
          _ -> "other"
        }
        map([0, -1, -3, -2.5, 4], sign)
        """
        self.assertEqual(val(src), ["zero", "minus one", "odd ones", "odd ones", "other"])

    def test_subtraction_across_lines_still_works(self):
        self.assertEqual(val("let a = 10\nlet b = a\n  - 3\nb"), 7)

    def test_list_patterns_and_rest(self):
        src = """
        let f = fn(xs) -> match xs {
          [] -> "empty"
          [x] -> x
          [0, ...rest] -> rest
          [a, b] -> a + b
          [_, ...rest] -> len(rest)
        }
        [f([]), f([7]), f([0, 1, 2]), f([2, 3]), f([1, 1, 1, 1])]
        """
        self.assertEqual(val(src), ["empty", 7, [1, 2], 5, 3])

    def test_map_patterns(self):
        src = """
        let area = fn(s) -> match s {
          %{kind: "circle", r} -> 3 * r * r
          %{kind: "rect", w, h} -> w * h
          %{kind} -> "unknown " + kind
        }
        [area(%{kind: "circle", r: 2}), area(%{kind: "rect", w: 3, h: 4}), area(%{kind: "blob"})]
        """
        self.assertEqual(val(src), [12, 12, "unknown blob"])

    def test_map_pattern_requires_its_keys(self):
        # Turn 7: a key named in a pattern must be present, so %{b: nil} means
        # "b is there and is nil", and %{ok: v} no longer matches every map.
        self.assertEqual(val('match %{a: 1} { %{b: _} -> "has b", _ -> "no b" }'), "no b")
        self.assertEqual(val('match %{b: nil} { %{b: nil} -> "nil b", _ -> "other" }'), "nil b")
        self.assertEqual(val('match %{err: "x"} { %{ok: v} -> v, %{err} -> err }'), "x")

    def test_guards(self):
        src = """
        let cmp = fn(pair) -> match pair {
          [a, b] if a < b -> "lt"
          [a, b] if a > b -> "gt"
          _ -> "eq"
        }
        map([[1, 2], [3, 1], [5, 5]], cmp)
        """
        self.assertEqual(val(src), ["lt", "gt", "eq"])

    def test_guard_failure_falls_through_to_next_alternative(self):
        src = 'match [1, 0] { [x, 0] | [0, x] if x > 5 -> "big", [x, _] | [_, x] -> x }'
        self.assertEqual(val(src), 1)
        src = 'match [0, 9] { [x, 0] | [0, x] if x > 5 -> "big", _ -> "no" }'
        self.assertEqual(val(src), "big")

    def test_arm_bindings_do_not_leak(self):
        with self.assertRaises(KilnRuntimeError):
            val("match [1, 2] { [a, b] -> a }; a")
        # a failed arm must not leave half its bindings behind either
        self.assertEqual(val("let a = 1; match [9, 2] { [a, 3] -> 0, _ -> a }"), 1)

    def test_block_bodies_and_return(self):
        src = """
        let f = fn(x) {
          match x {
            [n] -> { let m = n * 2; return m }
            _ -> nil
          }
          "unreachable"
        }
        f([21])
        """
        self.assertEqual(val(src), 42)

    def test_semicolon_and_comma_separators(self):
        self.assertEqual(val("match 2 { 1 -> 10; 2 -> 20, 3 -> 30 }"), 20)

    def test_match_is_an_expression(self):
        self.assertEqual(val('let x = match 3 { 3 -> "three" } + "!"; x'), "three!")
        self.assertEqual(val("[1, 2] |> fn(p) -> match p { [a, b] -> a * b }"), 2)

    def test_break_from_match_inside_loop(self):
        src = "for x in [1, 2, 3, 4] { match x { 3 -> { break x * 10 }, _ -> nil } }"
        self.assertEqual(val(src), 30)

    def test_no_arm_matches(self):
        with self.assertRaisesRegex(KilnRuntimeError, r'no match arm fits \[1, "a"\]'):
            val('match [1, "a"] { [x] -> x }')

    def test_alternatives_must_bind_same_names(self):
        with self.assertRaisesRegex(KilnSyntaxError, "same names"):
            val("match 1 { [a] | [b] -> 0 }")
        self.assertEqual(val("match [3] { [a] | [_, a] -> a }"), 3)

    def test_syntax_errors(self):
        with self.assertRaises(KilnSyntaxError):
            val("match 1 { 1 2 }")
        with self.assertRaises(KilnSyntaxError):
            val("match 1 { 1 -> 2")


class TestLiteralPatternsElsewhere(unittest.TestCase):
    def test_refutable_let(self):
        self.assertEqual(val('let [0, x] = [0, "ok"]; x'), "ok")
        with self.assertRaisesRegex(KilnRuntimeError, "expected 0, got 1"):
            val("let [0, x] = [1, 2]")

    def test_destructuring_errors_still_raise(self):
        with self.assertRaisesRegex(KilnRuntimeError, "expected 2 items"):
            val("let [a, b] = [1]")


class TestCalculusExample(unittest.TestCase):
    def test_example_runs(self):
        with open(os.path.join(os.path.dirname(__file__), "..", "examples", "calculus.kn")) as f:
            _, printed = run(f.read())
        self.assertIn("d/dx 5*x^2 + 4*x = 10*x + 4", printed)


class TestReadmeSnippet(unittest.TestCase):
    def test_readme_tour_runs(self):
        """The ```kiln block in README.md is real Kiln; keep it that way."""
        with open(os.path.join(os.path.dirname(__file__), "..", "README.md")) as f:
            snippet = f.read().split("```kiln")[1].split("```")[0]
        _, printed = run(snippet + '\nprint(area(%{kind: "rect", w: 2, h: 2}))')
        self.assertEqual(printed[-1], "a square!")


if __name__ == "__main__":
    unittest.main()
