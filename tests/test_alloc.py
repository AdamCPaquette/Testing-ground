"""Turn 19: allocation costs steps in sandboxes; raw strings; big-int printing."""
import unittest
from kiln import run, lexer
from kiln.errors import KilnRuntimeError, KilnSyntaxError


def sandboxed(src, steps=100_000):
    """Run src in context(%{steps}) and return its value, or the error message."""
    prog = f"match try(eval, context(%{{allow: [], steps: {steps}}}), `{src}`) {{ %{{ok: v}} -> v, %{{err}} -> err }}"
    return run(prog)[0]


class TestAllocationCostsSteps(unittest.TestCase):
    ATTACKS = {
        "range": ("len(range(10 ** 8))", "range() needs 100,000,000 steps"),
        "repeat": ('repeat("x", 10 ** 9)', "repeat() needs 1,000,000,000 steps"),
        "string doubling": ('let s = "ab"; for _i in range(40) { s = s + s }; 1', "joining with '+'"),
        "list doubling": ("let xs = [1]; for _i in range(40) { xs = xs + xs }; 1", "joining with '+'"),
        "spread doubling": ("let xs = [1]; for _i in range(40) { xs = [...xs, ...xs] }; 1", "spreading into a list"),
        "map spread": ("let m = %{}; for i in range(20) { m = %{...m, [i]: i} }; let big = from_entries(range(90000) |> map(fn(i) -> [i, i])); %{...big}", "step limit exceeded"),
        "interpolation doubling": ('let s = "x"; for _i in range(40) { s = "{s}{s}" }; 1', "building a string"),
        "big int squaring": ("let n = 3; for _i in range(30) { n = n * n }; 1", "a big integer"),
        "join": ('join(range(5000), repeat(",", 40))', "join() needs"),
    }

    def test_each_attack_is_stopped_before_allocating(self):
        for name, (src, want) in self.ATTACKS.items():
            with self.subTest(name):
                got = sandboxed(src)
                self.assertIsInstance(got, str, f"{name} was not stopped")
                self.assertIn(want, got)
                self.assertIn("step limit exceeded", got)

    def test_ordinary_work_still_fits(self):
        self.assertEqual(sandboxed("len(range(1000))"), 1000)
        self.assertEqual(sandboxed('let s = ""; for i in range(100) { s = s + "ab" }; len(s)'), 200)
        self.assertEqual(sandboxed("join(range(10), \"-\")"), "0-1-2-3-4-5-6-7-8-9")
        self.assertEqual(sandboxed("let n = 3; for _i in range(5) { n = n * n }; n > 0"), True)

    def test_cost_is_exact(self):
        # len(range(10)) is 2 calls + 10 items = 12 steps, so 12 fits exactly.
        self.assertEqual(sandboxed("len(range(10))", steps=12), 10)
        # Order: range's call (1), its 10 items, then len's call (1).
        self.assertIn("allows 11 steps", sandboxed("len(range(10))", steps=11))          # len's call is the 12th
        self.assertIn("range() needs 10 steps but only 9 are left", sandboxed("len(range(10))", steps=10))

    def test_big_powers_are_charged_by_size(self):
        # 3 ** 60000 is ~95,000 bits (under the 100,000-bit cap): ~1,485 steps.
        self.assertIn("a big integer needs 1,485 steps", sandboxed("let _p = 3 ** 60000; 1", steps=1000))
        self.assertEqual(sandboxed("let _p = 3 ** 60000; 1", steps=2000), 1)

    def test_no_charging_outside_sandboxes(self):
        self.assertEqual(run('let s = "ab"; for _i in range(20) { s = s + s }; len(s)')[0], 2 ** 21)
        self.assertEqual(len(run("range(200000)")[0]), 200000)

    def test_caught_allocation_error_does_not_refund(self):
        src = "let r = try(fn() -> range(10 ** 6)); len(range(10))"
        self.assertIn("step limit exceeded", sandboxed(src, steps=50))


class TestRawStrings(unittest.TestCase):
    def test_no_escapes_no_holes(self):
        self.assertEqual(run(r'`a {b} \n "c"`')[0], 'a {b} \\n "c"')

    def test_multiline_and_line_numbers_after(self):
        value = run("`x\ny\nz`")[0]
        self.assertEqual(value, "x\ny\nz")
        with self.assertRaises(KilnRuntimeError) as cm:
            run("let s = `one\ntwo`\nnope")
        self.assertEqual(int(cm.exception.pos), 3)

    def test_eval_code_without_escaping(self):
        self.assertEqual(run("eval(context(), `let f = fn(x) { x * 2 }; f(21)`)")[0], 42)

    def test_raw_string_inside_an_interpolation_hole(self):
        self.assertEqual(run('"[{`}`}]"')[0], "[}]")

    def test_patterns_and_keys(self):
        self.assertEqual(run("match `a` { `a` -> 1, _ -> 2 }")[0], 1)
        self.assertEqual(run("%{`k`: 1}.k")[0], 1)

    def test_unterminated(self):
        with self.assertRaisesRegex(KilnSyntaxError, "unterminated raw string"):
            run("`abc")

    def test_tokens(self):
        [tok, _eof] = lexer.tokenize("`{x}`")
        self.assertEqual((tok.kind, tok.value), ("STR", "{x}"))


class TestBigInts(unittest.TestCase):
    def test_print_and_parse_past_pythons_4300_digit_limit(self):
        self.assertEqual(run("len(str(2 ** 20000))")[0], 6021)
        self.assertEqual(run("let b = 7 ** 30000; num(str(b)) == b")[0], True)
        self.assertEqual(run("print(10 ** 5000)")[1][0][:3], "100")

    def test_absurd_ints_are_a_kiln_error(self):
        with self.assertRaisesRegex(KilnRuntimeError, "integer too large to show"):
            run("let n = 10; for _i in range(20) { n = n * n }; str(n)")
        self.assertEqual(run("let n = 10; for _i in range(20) { n = n * n }; try(fn() -> str(n)).err")[0][:26],
                         "integer too large to show ")


if __name__ == "__main__":
    unittest.main()
