"""Turn 11: the Kiln profiler, dispatch table, and builtins moved out of the prelude."""
import subprocess
import sys
import os
import unittest
from kiln import Interpreter, run, ast as A
from kiln import interpreter as I
from kiln.profiler import Profiler
from kiln.errors import KilnRuntimeError

ROOT = os.path.join(os.path.dirname(__file__), "..")


class FakeClock:
    """Advances one tick per reading, so timings are deterministic."""
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        self.t += 1.0
        return self.t


def profiled(src):
    prof = Profiler(clock=FakeClock())
    Interpreter(profiler=prof).run(src)
    return prof, {s.name: s for s in prof.stats.values()}


class TestProfiler(unittest.TestCase):
    def test_counts_calls_per_function(self):
        _, st = profiled("let sq = fn(x) -> x * x\nlet f = fn() -> sq(2) + sq(3)\nf(); f()")
        self.assertEqual(st["f"].calls, 2)
        self.assertEqual(st["sq"].calls, 4)
        self.assertEqual(st["sq"].where, "<input>:1:10")

    def test_builtins_and_prelude_are_attributed(self):
        _, st = profiled("[1, 2] |> map(fn(x) -> str(x))")
        self.assertEqual(st["map"].where.split(":")[0], "<prelude>")
        self.assertEqual((st["str"].where, st["str"].calls), ("builtin", 2))

    def test_self_time_excludes_callees_and_total_counts_recursion_once(self):
        prof, st = profiled("let down = fn(n) -> if n == 0 { 0 } else { down(n - 1) }\ndown(3)")
        d = st["down"]
        self.assertEqual(d.calls, 4)
        # Only `down` runs, so its self time summed over all four activations must
        # equal the outermost activation's total: recursion isn't double-counted.
        self.assertAlmostEqual(d.self_time, d.total)
        self.assertGreater(d.total, 0)

    def test_prelude_loading_is_not_profiled(self):
        prof, _ = profiled("1")
        self.assertEqual(prof.stats, {})

    def test_errors_still_unwind_the_profiler(self):
        prof = Profiler(clock=FakeClock())
        interp = Interpreter(profiler=prof)
        with self.assertRaises(KilnRuntimeError):
            interp.run("let f = fn() -> 1 / 0\nf()")
        self.assertEqual(prof.stack, [])
        self.assertEqual(interp.run("try(fn() -> nope).err"), "undefined name 'nope'")
        self.assertEqual(prof.stack, [])

    def test_report_format(self):
        prof, _ = profiled("let f = fn() -> 1\nf()")
        lines = prof.report().splitlines()
        self.assertTrue(lines[0].startswith("profile: 1 calls to 1 functions"))
        self.assertIn("f  (<input>:1:9)", lines[2])

    def test_cli_flag(self):
        r = subprocess.run([sys.executable, "-m", "kiln", "--profile", "-e",
                            "let f = fn() -> 7\nprint(f())"],
                           capture_output=True, text=True, cwd=ROOT)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, "7\n")
        self.assertIn("profile:", r.stderr)
        self.assertIn("f  (<-e>:1:9)", r.stderr)


class TestDispatch(unittest.TestCase):
    def test_every_node_class_has_a_compiler(self):
        # Turn 12 replaced the eval_* dispatch table with closure compilation.
        from kiln import ast as A, compiler
        not_expressions = {"PName", "PList", "PMap", "PLit", "MatchArm", "Spread"}
        nodes = {name for name in dir(A)
                 if isinstance(getattr(A, name), type) and hasattr(getattr(A, name), "__dataclass_fields__")}
        self.assertEqual({c.__name__ for c in compiler._COMPILERS}, nodes - not_expressions)

    def test_fast_numeric_path_keeps_semantics(self):
        self.assertEqual(run("[1 + 2.5, 7 - 10, 3 * 0.5, 2 < 3, 1 == 1.0, 1 != 2]")[0],
                         [3.5, -3, 1.5, True, True, True])
        self.assertEqual(run("[6 / 3, 7 / 2, 7 % 3]")[0], [2, 3.5, 1])
        with self.assertRaises(KilnRuntimeError):
            run("true + 1")                  # bools never take the numeric fast path
        self.assertIs(run("true == 1")[0], False)


class TestMovedBuiltins(unittest.TestCase):
    def test_join(self):
        self.assertEqual(run('[join([1, "a", nil, [2]], "-"), join([], ","), join("abc", ".")]')[0],
                         ['1-a-nil-[2]', "", "a.b.c"])
        with self.assertRaisesRegex(KilnRuntimeError, "join\\(\\) expects a list, string or map"):
            run('join(5, ",")')

    def test_contains_keeps_typed_equality(self):
        self.assertEqual(run('[contains([1, 2], 2.0), contains([1], true), contains("abc", "b"), '
                             'contains(%{k: 1}, "k"), contains([[1]], [1])]')[0],
                         [True, False, True, True, True])

    def test_user_can_still_shadow_them(self):
        self.assertEqual(run('let join = fn(a, b) -> "mine"; join([1], ",")')[0], "mine")


if __name__ == "__main__":
    unittest.main()
