"""Turn 8: `kiln check` (static analysis) and return/break/continue as expressions."""
import io
import os
import unittest
from contextlib import redirect_stdout
from kiln import run
from kiln.checker import check, main as check_main, find_kiln_files
from kiln.interpreter import KilnRuntimeError

ROOT = os.path.join(os.path.dirname(__file__), "..")


def diags(src):
    return [(d.severity, d.msg) for d in check(src)]


def msgs(src, severity=None):
    return [m for s, m in diags(src) if severity in (None, s)]


class TestNameResolution(unittest.TestCase):
    def test_clean_program(self):
        self.assertEqual(diags("let x = 1; let f = fn(y) -> x + y; print(f(2))"), [])

    def test_undefined_with_suggestion(self):
        self.assertEqual(msgs("let total = 1; print(totl)"),
                         ["undefined name 'totl' (did you mean 'total'?)"])
        self.assertEqual(msgs("pritn(1)"), ["undefined name 'pritn' (did you mean 'print'?)"])

    def test_assign_to_undefined(self):
        self.assertEqual(msgs("z = 4"), ["cannot assign to undefined 'z' (use let)"])

    def test_used_before_defined_in_straight_line_code(self):
        self.assertEqual(msgs("print(y); let y = 1"), ["'y' is used before it is defined"])
        self.assertEqual(msgs("let y = y + 1"), ["'y' is used before it is defined"])

    def test_functions_see_later_definitions(self):
        src = """
        let is_even = fn(n) -> if n == 0 { true } else { is_odd(n - 1) }
        let is_odd = fn(n) -> if n == 0 { false } else { is_even(n - 1) }
        let fact = fn(n) -> if n < 2 { 1 } else { n * fact(n - 1) }
        print(is_even(4), fact(5))
        """
        self.assertEqual(diags(src), [])

    def test_block_scoping(self):
        self.assertEqual(msgs("if true { let inner = 1; inner }; inner"), ["undefined name 'inner'"])
        self.assertEqual(msgs("for x in [1] { x }; x"), ["undefined name 'x'"])
        self.assertEqual(msgs("match 1 { n -> n }; n"), ["undefined name 'n'"])

    def test_outer_name_visible_before_inner_let_shadows_it(self):
        self.assertEqual(diags("let x = 1; let f = fn() { print(x); let x = 2; x }; f()"), [])

    def test_templates_and_patterns_are_checked(self):
        self.assertEqual(msgs('"{nope}"'), ["undefined name 'nope'"])
        self.assertEqual(diags("let [a, ...rest] = [1, 2]; let %{k: v} = %{k: 1}; print(a, rest, v)"), [])

    def test_prelude_and_builtins_are_known(self):
        self.assertEqual(diags("[3, 1] |> sort |> map(fn(x) -> x) |> join(\",\") |> upper"), [])


class TestOtherChecks(unittest.TestCase):
    def test_break_and_continue_outside_loops(self):
        self.assertEqual(msgs("break"), ["'break' outside of a loop"])
        self.assertEqual(msgs("for _x in [1] { let f = fn() { continue }; f() }"),
                         ["'continue' outside of a loop"])
        self.assertEqual(diags("while true { if 1 { break } }"), [])

    def test_arity(self):
        self.assertEqual(msgs("let f = fn(a, b) -> a; f(1)"), ["f() takes 2 args, got 1"])
        self.assertEqual(msgs("map([1])"), ["map() takes 2 args, got 1"])
        self.assertEqual(msgs("[1] |> map(fn(x) -> x, 2)"), ["map() takes 2 args, got 3"])
        self.assertEqual(msgs("[1] |> len(2)"), ["len() takes 1 arg, got 2"])
        self.assertEqual(msgs('split("a", ",", 3)'), ["split() takes 1 to 2 args, got 3"])
        self.assertEqual(diags('split("a b"); round(1.5); round(1.55, 1)'), [])

    def test_arity_unknown_after_reassignment(self):
        self.assertEqual(diags("let f = fn(a) -> a; f = fn(a, b) -> a; f(1, 2)"), [])

    def test_arity_of_later_defined_function(self):
        self.assertEqual(msgs("let g = fn() -> h(1, 2); let h = fn(x) -> x; g()"),
                         ["h() takes 1 arg, got 2"])

    def test_unreachable_arm(self):
        src = 'match 1 { 0 -> "a", other -> other, 2 -> "never" }'
        self.assertEqual(msgs(src, "warning"), ["unreachable match arm: the arm on line 1 always matches"])
        self.assertEqual(diags('match 1 { n if n > 0 -> n, _ -> 0 }'), [])

    def test_duplicate_pattern_names(self):
        self.assertEqual(msgs("let [a, a] = [1, 2]; a", "warning"),
                         ["'a' appears twice in one pattern; the last one wins"])

    def test_unused_locals(self):
        self.assertEqual(msgs("let f = fn() { let tmp = 1; 2 }; f()"),
                         ["unused variable 'tmp' (name it _tmp to silence this)"])
        self.assertEqual(msgs("for i in range(2) { nil }"),
                         ["unused loop variable 'i' (name it _i to silence this)"])
        self.assertEqual(diags("for _i in range(2) { nil }; let top_level_is_an_export = 1"), [])
        self.assertEqual(diags("let f = fn(unused_param) -> 0; f(1)"), [])   # params are exempt

    def test_syntax_error_is_one_diagnostic(self):
        [d] = check("let = 1")
        self.assertEqual(d.kind, "syntax error")

    def test_diagnostics_render_with_carets(self):
        [d] = check("let x = 1\nprint(x, nope)")
        self.assertEqual(d.render().splitlines()[-1].index("^"), len("  2 | print(x, "))


class TestCheckCommand(unittest.TestCase):
    def test_whole_repo_checks_clean(self):
        files = find_kiln_files([ROOT])
        self.assertGreaterEqual(len(files), 8)       # examples, prelude, Kiln tests
        for path in files:
            with open(path) as f:
                self.assertEqual([d.render() for d in check(f.read(), path)], [], path)

    def test_exit_status(self):
        lines = []
        self.assertEqual(check_main([os.path.join(ROOT, "examples")], out=lines.append), 0)
        self.assertIn("0 errors, 0 warnings", lines[-1])
        bad = os.path.join(os.path.dirname(__file__), "_bad_check.kn")
        with open(bad, "w") as f:
            f.write("prnt(1)\n")
        try:
            lines = []
            self.assertEqual(check_main([bad], out=lines.append), 1)
            self.assertIn("1 error, 0 warnings", lines[-1])
        finally:
            os.remove(bad)


class TestJumpsAsExpressions(unittest.TestCase):
    def test_return_in_match_arm_without_braces(self):
        src = """
        let parse = fn(s) {
          let n = match num(s) { nil -> return "bad: {s}", v -> v }
          n * 2
        }
        [parse("21"), parse("x")]
        """
        self.assertEqual(run(src)[0], [42, "bad: x"])

    def test_return_and_break_after_or_and(self):
        self.assertEqual(run("let f = fn(x) { let v = x or return -1; v + 1 }; [f(nil), f(1)]")[0], [-1, 2])
        self.assertEqual(run("for x in range(9) { x > 4 and break x * 10 }")[0], 50)
        self.assertEqual(run("let out = []; for x in range(5) { x % 2 == 0 or continue; push(out, x) }; out")[0],
                         [0, 2, 4])

    def test_bare_return_before_closers(self):
        self.assertIsNone(run("let f = fn() { [1, return] }; f()")[0])
        self.assertEqual(run("let f = fn(x) { if x { return }; 5 }; [f(true), f(false)]")[0], [None, 5])

    def test_return_value_may_still_start_on_next_line(self):
        self.assertEqual(run("let f = fn() {\n  return\n    42\n}\nf()")[0], 42)

    def test_stray_break_expression_is_still_an_error(self):
        with self.assertRaisesRegex(KilnRuntimeError, "'break' outside of a loop"):
            run("let x = nil or break")
        self.assertEqual(run("let x = 1 or break; x")[0], 1)      # short-circuits


if __name__ == "__main__":
    unittest.main()
