"""Turn 63: `kiln check` against real runs, on random programs that call
functions before the names their bodies need are defined.

Each program is a run of top-level `let`s: values in order (`let v2 = v0 +
f1()`) and functions at random places (`let f1 = fn() -> v3 + f0()`) whose
bodies may name values defined earlier or later, with calls mixed in. Running it either works or stops
with "undefined name". The checker must agree exactly: an error if and only
if the run fails that way. (Turn 62's programs are all correct, so they test
only the false-alarm side. About four in five of these fail.)

Function calls only go to lower-numbered functions, so nothing recurses for
ever, but numbers are shuffled against the order in the text, so a call
often runs through a function defined further down.
"""
import random
import unittest
from kiln import Interpreter
from kiln.checker import check
from kiln.errors import KilnError


def program(rng):
    n_vals, n_fns = rng.randint(1, 4), rng.randint(1, 4)
    vals = [f"v{i}" for i in range(n_vals)]
    fns = [f"f{i}" for i in range(n_fns)]

    def term(fn_below, val_below):
        """A number (half the time), a value name numbered below `val_below`,
        or a call of a function numbered below `fn_below`."""
        if rng.random() < 0.5 or (fn_below == 0 and val_below == 0):
            return str(rng.randint(0, 9))
        if fn_below > 0 and (val_below == 0 or rng.random() < 0.5):
            return f"f{rng.randrange(fn_below)}()"
        return f"v{rng.randrange(val_below)}"

    def expr(fn_below, val_below):
        return " + ".join(term(fn_below, val_below) for _ in range(rng.randint(1, 3)))

    # Values come in order, each reading only earlier values (and calling any
    # function). Functions go in at random places, and their bodies may read
    # any value. So a run fails only by calling a function too early, or one
    # whose body (directly or through other functions) needs a value that
    # isn't there yet.
    stmts = [f"let v{i} = {expr(n_fns, i)}" for i in range(n_vals)]
    # Functions lean toward the top, so more programs get to run cleanly.
    for i in range(n_fns):
        at = min(rng.randint(0, len(stmts)), rng.randint(0, len(stmts)), rng.randint(0, len(stmts)))
        stmts.insert(at, f"let f{i} = fn() -> {expr(i, n_vals)}")
    calls = [f"print({rng.choice(fns)}())" for _ in range(rng.randint(0, 2))]
    for c in calls:
        stmts.insert(rng.randint(0, len(stmts)), c)
    return "\n".join(stmts) + "\n"


def runs(src):
    """None if the program runs, else the error message. Printed output is
    collected (`out` is a list), not shown."""
    try:
        Interpreter(out=[]).run(src, "<program>")
    except KilnError as e:
        return str(e)
    return None


def check_errors(src):
    return [d.msg for d in check(src, "<program>") if d.severity == "error"]


def cases(n, seed):
    rng = random.Random(seed)
    return [program(rng) for _ in range(n)]


class TestCheckAgreesWithRuns(unittest.TestCase):
    def test_an_error_exactly_when_the_run_fails(self):
        for src in cases(400, 63):
            failed = runs(src)
            errors = check_errors(src)
            with self.subTest(src=src):
                if failed is not None:
                    self.assertIn("undefined name", failed)
                self.assertEqual(bool(errors), failed is not None,
                                 f"run: {failed!r}, check: {errors!r}")

    def test_both_outcomes_come_up_often(self):
        results = [runs(src) is None for src in cases(400, 63)]
        self.assertGreater(results.count(True), 50)      # 77 at seed 63
        self.assertGreater(results.count(False), 50)     # 323

    def test_calls_through_later_functions_come_up(self):
        # The interesting case: the failing name is reached through a chain of
        # calls ("through f2 -> f0"), not read directly.
        msgs = [m for src in cases(400, 63) for m in check_errors(src)]
        self.assertTrue(any("(through " in m for m in msgs), msgs[:5])


if __name__ == "__main__":
    unittest.main()
