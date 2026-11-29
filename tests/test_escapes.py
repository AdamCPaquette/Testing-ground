"""Turn 20: an adversarial review of the sandbox (turns 18-19).

Each test is an attack that worked before this turn. Its docstring says
what it did then; the assertion is how it is stopped now. Budgets are small
so that a regression shows up as a failure or a visibly slow test, not a
machine-eating hang.
"""
import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from kiln import Interpreter, run
from kiln.__main__ import main
from kiln.checker import check
from kiln.interpreter import KilnRuntimeError, _brief, repr_

BUDGET = 100_000
LIMIT = "step limit exceeded"


def attack(src, budget=BUDGET, allow=()):
    """Run `src` in a sandbox; return its error message (or None if it finished)."""
    it = Interpreter()
    it.globals.define("SRC", src)
    it.globals.define("OPTS", {"allow": list(allow), "steps": budget})
    r = it.run("try(eval, context(OPTS), SRC)")
    return r.get("err")


DAG = "let a = [1]; for _i in range(40) { a = [a, a] }; "          # 40 steps, 2^40 leaves when printed
DEEP = "let a = []; for _i in range(30000) { a = [a] }; "         # 30,000 levels


class TestSharedStructure(unittest.TestCase):
    """[a, a] costs 2 steps but prints `a` twice: 40 doublings is a 2^40-item value."""

    def test_str(self):
        """Was: hung, building a multi-terabyte string."""
        self.assertIn(LIMIT, attack(DAG + "str(a)"))
        self.assertIn("showing a value", attack(DAG + "print(a)"))

    def test_interpolation_and_repr(self):
        """Was: hung."""
        self.assertIn(LIMIT, attack(DAG + '"{a}"'))
        self.assertIn(LIMIT, attack(DAG + "repr(a)"))

    def test_maps_too(self):
        """Was: hung."""
        self.assertIn(LIMIT, attack("let m = %{a: 1}; for _i in range(40) { m = %{l: m, r: m} }; str(m)"))

    def test_structural_equality(self):
        """Was: hung (two separately built DAGs compare leaf by leaf)."""
        self.assertIn("comparing with '=='", attack(DAG + "let b = [1]; for _i in range(40) { b = [b, b] }; a == b"))
        self.assertIn(LIMIT, attack(DAG + "contains([a], [a])"))
        self.assertIn(LIMIT, attack(DAG + "index_of([a], a)"))
        self.assertIn(LIMIT, attack(DAG + "assert_eq(a, [a])"))

    def test_sorting(self):
        """Was: hung."""
        self.assertIn("sort()", attack(DAG + "sort([a, a])"))
        self.assertIn("sort_by()", attack(DAG + "sort_by([1, 2], fn(_x) -> a)"))

    def test_json_is_metered_because_it_is_kiln(self):
        self.assertIn(LIMIT, attack(DAG + 'let j = import "json"; j.stringify(a)', allow=["import"]))

    def test_error_messages_are_bounded(self):
        """Was: hung while *building the error message* for `a - 1`."""
        err = attack(DAG + "a - 1")
        self.assertTrue(err.startswith("cannot apply '-' to list [[["))
        self.assertLess(len(err), 1200)
        self.assertTrue(err.endswith("…") or "…" in err)


class TestDeepNesting(unittest.TestCase):
    """30,000 levels of [[[...]]] exhausted Python's stack in show, ==, sort."""

    def test_outside_any_sandbox(self):
        """Was: a raw RecursionError that `try` couldn't catch, crashing the program."""
        deep = DEEP + "let b = []; for _i in range(30000) { b = [b] }; "
        for expr in ["str(a)", "a == b", "sort([a, b])", "print(a)"]:
            self.assertEqual(run(deep + f"try(fn() -> {expr}).err")[0][:22], "nested too deeply to h", expr)

    def test_in_a_generous_sandbox(self):
        self.assertIn("nested too deeply", attack(DEEP + "str(a)", budget=10_000_000))

    def test_deeply_nested_source(self):
        """Was: kiln -e crashed in the checker with a RecursionError traceback."""
        src = "(" * 5000 + "1" + ")" * 5000
        self.assertEqual([d.msg[:17] for d in check(src)], ["nested too deeply"])
        self.assertIn("nested too deeply", attack(f'eval(context(), "{src}")', budget=10_000_000))
        err = io.StringIO()
        with redirect_stderr(err), redirect_stdout(io.StringIO()):
            self.assertEqual(main(["kiln", "-e", src]), 1)
        self.assertIn("nested too deeply", err.getvalue())


class TestRepeatedLinearWork(unittest.TestCase):
    """Build a value with S steps, redo an O(S) builtin on it R times: S*R work for S+R steps."""

    def test_builtins_pay_for_what_they_build(self):
        """Was: about B²/4 work for budget B (split, keys, upper, slice, ...)."""
        big = 'let s = repeat("a", 30000); '
        self.assertIn("split()", attack(big + 'for _i in range(1000) { split(s, "") }'))
        self.assertIn("upper()", attack(big + "for _i in range(1000) { upper(s) }"))
        self.assertIn("keys()", attack("let m = from_entries(map(range(5000), fn(i) -> [i, i])); "
                                       "for _i in range(1000) { keys(m) }"))

    def test_returning_an_argument_is_free(self):
        """push returns its list; charging its length would make a push loop quadratic."""
        self.assertIsNone(attack("let out = []; for i in range(20000) { push(out, i) }; len(out)"))

    def test_string_comparison_search_and_printing(self):
        self.assertIn("comparing with '=='", attack('let s = repeat("a", 40000); let t = repeat("a", 40000); '
                                                     "for _i in range(1000) { s == t }"))
        self.assertIn("comparing with '<'", attack('let s = repeat("a", 40000); let t = repeat("a", 40000); '
                                                    "for _i in range(1000) { s < t }"))
        self.assertIn("index_of()", attack('let s = repeat("a", 40000); for _i in range(1000) { index_of(s, "b") }'))
        self.assertIn("print()", attack('let s = repeat("x", 40000); for _i in range(1000) { print(s) }'))

    def test_superlinear_number_conversions(self):
        """Decimal <-> big int conversion is superlinear in the digits."""
        self.assertIn("num()", attack('let d = repeat("9", 40000); for _i in range(100) { num(d) }'))
        self.assertIn("showing a big integer", attack("let b = 7 ** 30000; for _i in range(100) { str(b) }"))


class TestOtherEscapes(unittest.TestCase):
    def test_replace_growth(self):
        """Was: replace(s, "a", s) built len(s)² characters for one step."""
        self.assertIn("replace()", attack('let s = repeat("a", 2000); replace(s, "a", s)'))
        self.assertIsNone(attack('replace("a-b-c", "-", "+")'))

    def test_assigning_to_builtins(self):
        """Was: `push = 1` overwrote the shared builtin, breaking map() for every
        later context (and for the host program)."""
        msg = "cannot assign to builtin 'push' (use let to shadow it)"
        self.assertEqual(attack("push = 1"), msg)
        with self.assertRaisesRegex(KilnRuntimeError, "cannot assign to builtin 'map'"):
            run("map = 1")
        self.assertEqual([d.msg for d in check("len = 2")], ["cannot assign to builtin 'len' (use let to shadow it)"])
        self.assertEqual(run("let push = fn(xs, x) -> 0; push([], 1)")[0], 0)    # shadowing is fine
        self.assertEqual(run("map([1], fn(x) -> x + 1)")[0], [2])


class TestBrief(unittest.TestCase):
    def test_brief_matches_repr_when_short(self):
        for v in [1, 2.0, "q\"{x}", None, True, [1, [2, "a"]], {"k": [None]}, {}, [], {1: "x"}]:
            self.assertEqual(_brief(v), repr_(v))

    def test_brief_is_bounded(self):
        self.assertEqual(len(_brief(list(range(100_000)))), 1001)
        deep = []
        for _ in range(100):
            deep = [deep]
        self.assertIn("[…]", _brief(deep))


class TestSafeFlag(unittest.TestCase):
    def cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            status = main(["kiln", *args])
        return status, out.getvalue(), err.getvalue()

    def test_safe_denies_everything(self):
        status, out, err = self.cli("--safe", "-e", 'print(1); read_file("README.md")')
        self.assertEqual((status, out), (1, "1\n"))
        self.assertIn('read_file() is not allowed in this context (needs "files")', err)

    def test_allow_and_steps(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "f.txt")
            with open(path, "w") as f:
                f.write("hi")
            status, out, _ = self.cli("--allow", "files,process", "-e", f'print(read_file("{path}")); exit(3)')
        self.assertEqual((status, out), (3, "hi\n"))
        status, _, err = self.cli("--steps", "1_000", "-e", "while true { nil }")
        self.assertEqual(status, 1)
        self.assertIn("this context allows 1,000 steps", err)

    def test_bad_flags(self):
        self.assertEqual(self.cli("--allow", "net", "-e", "1")[0], 1)
        self.assertEqual(self.cli("--steps", "lots", "-e", "1")[0], 2)
        self.assertEqual(self.cli("--steps")[0], 2)


if __name__ == "__main__":
    unittest.main()
