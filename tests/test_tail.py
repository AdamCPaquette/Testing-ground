"""Turn 15: `return` in tail position compiles to a plain value; unreachable-code warnings."""
import unittest
from kiln import run
from kiln import compiler as C
from kiln import interpreter as I
from kiln.checker import check


class Counting(I._ReturnSignal):
    raised = 0

    def __init__(self, value):
        Counting.raised += 1
        super().__init__(value)


def raises(src):
    """(value, how many _ReturnSignals were raised) for a fresh parse of src."""
    old = C._ReturnSignal
    C._ReturnSignal, Counting.raised = Counting, 0
    try:
        return run(src)[0], Counting.raised
    finally:
        C._ReturnSignal = old


class TestTailReturns(unittest.TestCase):
    def test_tail_returns_do_not_raise(self):
        cases = {
            "let f = fn(x) { return x + 1 }; f(1)": 2,
            "let f = fn(x) -> return x * 2; f(4)": 8,
            "let f = fn(x) { let y = x; if y > 0 { return 1 } else { return -1 } }; f(5) + f(-5)": 0,
            'let f = fn(x) -> match x { 0 -> return "zero", n if n > 0 -> { return "pos" }, _ -> "neg" }; '
            '[f(0), f(3), f(-1)]': ["zero", "pos", "neg"],
            "let f = fn() { { { return 7 } } }; f()": 7,
            "let f = fn(x) { if x { if true { return 1 } else { 2 } } else { return 3 } }; [f(true), f(false)]": [1, 3],
        }
        for src, want in cases.items():
            with self.subTest(src=src):
                self.assertEqual(raises(src), (want, 0))

    def test_non_tail_returns_still_exit_early(self):
        cases = {
            "let f = fn(x) { if x > 0 { return 1 }; 0 }; [f(1), f(-1)]": ([1, 0], 1),
            "let f = fn() { while true { return 5 } }; f()": (5, 1),
            "let f = fn(xs) { for x in xs { if x > 2 { return x } }; nil }; f([1, 3, 4])": (3, 1),
            "let f = fn(x) { let v = x or return 0; v * 10 }; [f(2), f(nil)]": ([20, 0], 1),
            "let f = fn() { return 1; 2 }; f()": (1, 1),     # not the last statement
        }
        for src, want in cases.items():
            with self.subTest(src=src):
                self.assertEqual(raises(src), want)

    def test_top_level_return_still_ends_the_program(self):
        self.assertEqual(run("let x = 1\nreturn x + 1\nx = 99")[0], 2)


class TestUnreachable(unittest.TestCase):
    def warnings(self, src):
        return [(int(d.pos or 0), d.msg) for d in check(src) if d.severity == "warning"]

    def test_after_return_break_continue(self):
        self.assertEqual(self.warnings("let f = fn() {\n  return 1\n  print(2)\n}"),
                         [(3, "unreachable code: control always leaves at the 'return' on line 2")])
        self.assertEqual(self.warnings("while true {\n  break\n  print(1)\n}"),
                         [(3, "unreachable code: control always leaves at the 'break' on line 2")])
        self.assertEqual(self.warnings("for x in [1] {\n  continue\n  print(x)\n}"),
                         [(3, "unreachable code: control always leaves at the 'continue' on line 2")])

    def test_after_error_and_exit(self):
        self.assertEqual(self.warnings('error("x")\nprint(1)'),
                         [(2, "unreachable code: control always leaves at the error() call on line 1")])

    def test_shadowed_error_is_not_divergent(self):
        self.assertEqual(self.warnings('let error = fn(m) -> m\nerror("x")\nprint(1)'), [])

    def test_if_else_and_match_where_every_branch_leaves(self):
        src = "let f = fn(x) {\n  if x { return 1 } else { return 2 }\n  print(3)\n}"
        self.assertEqual(self.warnings(src), [(3, "unreachable code: control always leaves at the if/else on line 2")])
        src = 'let f = fn(x) {\n  match x { 0 -> return 1, _ -> error("no") }\n  print(3)\n}'
        self.assertEqual(self.warnings(src), [(3, "unreachable code: control always leaves at the match on line 2")])

    def test_one_branch_leaving_is_fine(self):
        self.assertEqual(self.warnings("let f = fn(x) {\n  if x { return 1 }\n  2\n}"), [])
        self.assertEqual(self.warnings("let f = fn(x) {\n  match x { 0 -> return 1, _ -> nil }\n  2\n}"), [])
        self.assertEqual(self.warnings("let f = fn(x) {\n  let v = x or return 0\n  v\n}"), [])

    def test_only_first_unreachable_statement_is_reported(self):
        self.assertEqual(len(self.warnings("let f = fn() {\n  return 1\n  print(2)\n  print(3)\n}")), 1)

    def test_a_lambda_that_returns_does_not_make_its_definition_divergent(self):
        self.assertEqual(self.warnings("let g = fn() -> return 1\nprint(g())"), [])

    def test_warning_does_not_block_running(self):
        self.assertEqual(run("let f = fn() { return 1; print(2) }; f()")[0], 1)


if __name__ == "__main__":
    unittest.main()
