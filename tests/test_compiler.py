"""Turn 12: closure compilation. These target what the compiler decides ahead
of time; the rest of the suite already pins down the language's semantics."""
import unittest
from kiln import run, Interpreter
from kiln import ast as A
from kiln.compiler import code
from kiln.parser import parse
from kiln.interpreter import KilnRuntimeError


def val(src):
    return run(src)[0]


class TestCompiledCodeIsShared(unittest.TestCase):
    def test_code_is_cached_on_the_node(self):
        tree = parse("1 + 2")
        self.assertIs(code(tree), code(tree))

    def test_prelude_code_serves_every_interpreter(self):
        # The prelude AST (and so its compiled closures) is shared; output must
        # still go to the interpreter that ran it.
        a, b = Interpreter(), Interpreter()
        a.run("each([1, 2], print)")
        b.run("each([3], print)")
        self.assertEqual((a.output, b.output), (["1", "2"], ["3"]))

    def test_one_function_many_closures(self):
        src = "let adders = map(range(3), fn(n) -> fn(x) -> x + n); map(adders, fn(f) -> f(10))"
        self.assertEqual(val(src), [10, 11, 12])

    def test_same_tree_run_twice(self):
        tree, it = parse("let n = 0; n = n + 1; n"), Interpreter()
        self.assertEqual([it.eval_Block(tree, it.globals, new_scope=True) for _ in range(2)], [1, 1])


class TestScopesDecidedAtCompileTime(unittest.TestCase):
    def test_letless_block_still_assigns_outward(self):
        self.assertEqual(val("let x = 1; if true { x = x + 1 }; { x = x * 10 }; x"), 20)

    def test_let_in_block_stays_local(self):
        with self.assertRaisesRegex(KilnRuntimeError, "undefined name 'y'"):
            val("if true { let y = 1 }; y")
        self.assertEqual(val("let y = 1; { let y = 2; y }; y"), 1)

    def test_closures_in_letless_blocks(self):
        self.assertEqual(val("let fs = []; let i = 0; while i < 3 { push(fs, fn() -> i); i = i + 1 }; map(fs, fn(f) -> f())"),
                         [3, 3, 3])     # while shares one binding; for gives a fresh one per pass
        self.assertEqual(val("let fs = []; for i in range(3) { push(fs, fn() -> i) }; map(fs, fn(f) -> f())"),
                         [0, 1, 2])

    def test_underscore_params_bind_nothing(self):
        with self.assertRaisesRegex(KilnRuntimeError, "undefined name '_'"):
            val("let f = fn(_) -> _; f(1)")
        self.assertEqual(val("let f = fn(_, b) -> b; f(1, 2)"), 2)

    def test_function_params_shadow_outer_names(self):
        self.assertEqual(val("let x = 1; let f = fn(x) -> x * 2; [f(5), x]"), [10, 1])


class TestCompiledPatterns(unittest.TestCase):
    def test_match_arms_without_bindings_see_outer_scope(self):
        self.assertEqual(val('let label = "n"; match 0 { 0 -> label, _ -> "?" }'), "n")
        self.assertEqual(val('let k = 3; match [1, 2] { [_, _] if k > 2 -> "big", _ -> "small" }'), "big")

    def test_failed_alternative_leaves_no_bindings(self):
        self.assertEqual(val("let a = 1; match [9, 2] { [a, 3] | [_, a, _] -> a, _ -> a }"), 1)

    def test_nested_patterns(self):
        src = 'match %{p: [1, %{q: "x"}]} { %{p: [1, %{q}]} -> q, _ -> nil }'
        self.assertEqual(val(src), "x")
        self.assertEqual(val('match %{p: [1, %{q: "x"}]} { %{p: [2, _]} -> 1, %{p: [_, %{r}]} -> 2, _ -> 3 }'), 3)

    def test_pattern_errors_keep_their_messages(self):
        with self.assertRaisesRegex(KilnRuntimeError, "expected 2 items to destructure, got 3"):
            val("let [a, b] = [1, 2, 3]")
        with self.assertRaisesRegex(KilnRuntimeError, "map has no key \"b\""):
            val("let %{b} = %{a: 1}")
        with self.assertRaisesRegex(KilnRuntimeError, "cannot destructure number 5 as a list"):
            val("for [x] in [5] { x }")
        with self.assertRaisesRegex(KilnRuntimeError, "expected 0, got 1"):
            val("let f = fn([0, x]) -> x; f([1, 2])")

    def test_successful_pattern_lets(self):
        self.assertEqual(val("let [a, ...r] = [1, 2, 3]; let %{k: [b]} = %{k: [4]}; [a, r, b]"), [1, [2, 3], 4])
        self.assertEqual(val("let out = []; for [i, %{n}] in enumerate([%{n: 5}]) { push(out, i + n) }; out"), [5])


class TestErrorsStillPointAtSource(unittest.TestCase):
    def test_positions_survive_compilation(self):
        with self.assertRaises(KilnRuntimeError) as cm:
            val("let xs = [1]\nlet f = fn() -> xs[3]\nf()")
        e = cm.exception
        self.assertEqual((int(e.pos), e.pos.col), (2, 18))
        self.assertIn("in f, called at", e.render())


if __name__ == "__main__":
    unittest.main()
