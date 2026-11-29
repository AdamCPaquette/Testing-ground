"""Turn 2: for-in loops, break/continue, the pipe operator, and the prelude."""
import unittest
from kiln import run, Interpreter
from kiln.interpreter import KilnRuntimeError
from kiln.lexer import KilnSyntaxError


def val(src):
    return run(src)[0]


class TestForLoops(unittest.TestCase):
    def test_for_over_list(self):
        self.assertEqual(val("let s = 0; for x in [1, 2, 3] { s = s + x }; s"), 6)

    def test_for_over_string_and_range(self):
        self.assertEqual(val('let out = []; for c in "abc" { push(out, c) }; out'),
                         ["a", "b", "c"])
        self.assertEqual(val("let s = 0; for i in range(5) { s = s + i }; s"), 10)

    def test_loop_variable_is_fresh_each_iteration(self):
        src = """
        let fs = []
        for i in range(3) { push(fs, fn() -> i) }
        map(fs, fn(f) -> f())
        """
        self.assertEqual(val(src), [0, 1, 2])

    def test_loop_variable_does_not_leak(self):
        with self.assertRaises(KilnRuntimeError):
            val("for x in [1] { x }; x")

    def test_mutating_while_iterating_is_safe(self):
        self.assertEqual(val("let xs = [1, 2]; for x in xs { push(xs, x) }; xs"), [1, 2, 1, 2])

    def test_cannot_iterate_number(self):
        with self.assertRaisesRegex(KilnRuntimeError, "cannot iterate over number"):
            val("for x in 5 { x }")

    def test_loop_value_is_last_iteration(self):
        self.assertEqual(val("for x in [1, 2, 3] { x * 10 }"), 30)
        self.assertIsNone(val("for x in [] { x }"))


class TestBreakContinue(unittest.TestCase):
    def test_break_with_value(self):
        self.assertEqual(val("for x in [1, 4, 9, 16] { if x > 5 { break x } }"), 9)

    def test_bare_break_is_nil(self):
        self.assertIsNone(val("for x in [1, 2] { break }"))

    def test_break_value_must_be_on_same_line(self):
        src = "let n = 0\nwhile true { n = n + 1; if n == 3 { break\n } }\nn"
        self.assertEqual(val(src), 3)

    def test_continue(self):
        src = "let out = []; for x in range(6) { if x % 2 == 0 { continue }; push(out, x) }; out"
        self.assertEqual(val(src), [1, 3, 5])

    def test_break_in_while(self):
        self.assertEqual(val("let i = 0; while true { i = i + 1; if i == 7 { break i * 2 } }"), 14)

    def test_break_only_exits_inner_loop(self):
        src = """
        let pairs = []
        for a in range(3) {
          for b in range(3) { if b > a { break }; push(pairs, [a, b]) }
        }
        len(pairs)
        """
        self.assertEqual(val(src), 6)

    def test_return_inside_loop_inside_fn(self):
        self.assertEqual(val("let f = fn() { for x in [1, 2, 3] { if x == 2 { return x * 100 } } }; f()"), 200)

    def test_stray_break_and_continue(self):
        with self.assertRaisesRegex(KilnRuntimeError, "'break' outside of a loop"):
            val("break")
        with self.assertRaisesRegex(KilnRuntimeError, "'continue' outside of a loop"):
            val("let f = fn() { continue }; for x in [1] { f() }")


class TestPipe(unittest.TestCase):
    def test_pipe_into_bare_function(self):
        self.assertEqual(val("[1, 2, 3] |> len"), 3)

    def test_pipe_inserts_first_argument(self):
        self.assertEqual(val("let add = fn(a, b) -> a - b; 10 |> add(3)"), 7)

    def test_pipeline_chain_across_lines(self):
        src = """
        range(10)
          |> filter(fn(x) -> x % 2 == 0)
          |> map(fn(x) -> x * x)
          |> sum
        """
        self.assertEqual(val(src), 120)

    def test_pipe_binds_looser_than_arithmetic_and_or(self):
        self.assertEqual(val("1 + 2 |> str"), "3")
        self.assertEqual(val("nil or [5] |> len"), 1)

    def test_pipe_in_let_and_assignment(self):
        self.assertEqual(val("let n = [1, 2] |> len; n = n |> str; n"), "2")

    def test_left_side_evaluates_first(self):
        _, printed = run('let f = fn() { print("f"); fn(x) -> x }; print("v") |> f()()')
        self.assertEqual(printed, ["v", "f"])

    def test_pipe_into_non_function(self):
        with self.assertRaisesRegex(KilnRuntimeError, "not callable"):
            val("1 |> 2")


class TestPrelude(unittest.TestCase):
    def test_map_filter_reduce(self):
        self.assertEqual(val("map([1, 2, 3], fn(x) -> x + 1)"), [2, 3, 4])
        self.assertEqual(val("filter(range(6), fn(x) -> x > 3)"), [4, 5])
        self.assertEqual(val("reduce([1, 2, 3, 4], fn(a, b) -> a * b, 1)"), 24)

    def test_queries(self):
        self.assertEqual(val("find([3, 8, 12], fn(x) -> x > 5)"), 8)
        self.assertIsNone(val("find([1], fn(x) -> x > 5)"))
        self.assertIs(val("any([1, 2], fn(x) -> x == 2)"), True)
        self.assertIs(val("all([1, 2], fn(x) -> x == 2)"), False)
        self.assertIs(val("all([], fn(x) -> false)"), True)
        self.assertIs(val('contains(["a", "b"], "b")'), True)
        self.assertEqual(val("count(range(10), fn(x) -> x % 3 == 0)"), 4)

    def test_shaping(self):
        self.assertEqual(val("reverse([1, 2, 3])"), [3, 2, 1])
        self.assertEqual(val("take(range(10), 3)"), [0, 1, 2])
        self.assertEqual(val("drop(range(5), 3)"), [3, 4])
        self.assertEqual(val('enumerate(["a", "b"])'), [[0, "a"], [1, "b"]])
        self.assertEqual(val("zip([1, 2, 3], [4, 5])"), [[1, 4], [2, 5]])
        self.assertEqual(val('join([1, "b", 2.0], "-")'), "1-b-2.0")
        self.assertEqual(val('"kiln" |> reverse |> join("")'), "nlik")

    def test_each_returns_collection(self):
        value, printed = run("each([1, 2], print)")
        self.assertEqual((value, printed), ([1, 2], ["1", "2"]))

    def test_user_can_shadow_prelude_without_breaking_it(self):
        src = "let push = fn(a, b) -> 0; map([1, 2], fn(x) -> x * 3)"
        self.assertEqual(val(src), [3, 6])

    def test_prelude_functions_are_named(self):
        self.assertEqual(val("str(map)"), "<fn map>")

    def test_interpreter_state_persists_across_runs(self):
        interp = Interpreter()
        interp.run("let xs = range(4)")
        self.assertEqual(interp.run("xs |> map(fn(x) -> x * 2) |> sum"), 12)


class TestKeywords(unittest.TestCase):
    def test_new_keywords_are_reserved(self):
        with self.assertRaises(KilnSyntaxError):
            val("let for = 1")


if __name__ == "__main__":
    unittest.main()
