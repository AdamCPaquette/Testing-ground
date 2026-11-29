"""Turn 62: `kiln check` on random well-typed programs (tests/kiln/programs.kn).

The programs are all correct, so any error is a false alarm. Their unused
bindings are known from the tree (`unused`), so the warnings must be exactly
those: no false alarms and nothing missed.
"""
import os
import re
import unittest
from kiln import Interpreter
from kiln.checker import check

ROOT = os.path.join(os.path.dirname(__file__), "..")

DRAW = """
let p = import "tests/kiln/programs"
let r = (import "random").rng({seed})
map(range({n}), fn(i) {{
  let program = p.programs.view(p.programs.draw(r, 1 + i % 100))
  [p.source(program), p.unused(program[0])]
}})
"""
UNUSED = re.compile(r"^unused (variable|loop variable|match binding) '(\w+)' \(name it _\w+ to silence this\)$")


def programs(n, seed):
    return Interpreter().run(DRAW.format(n=n, seed=seed), os.path.join(ROOT, "draw_programs.kn"))


def verdict(src):
    """(errors, unused bindings as "kind name", other warnings) from kiln check."""
    errors, unused, other = [], [], []
    for d in check(src, "<program>"):
        m = UNUSED.match(d.msg)
        if d.severity == "error":
            errors.append(d.msg)
        elif m:
            unused.append(f"{m[1]} {m[2]}")
        else:
            other.append(d.msg)
    return errors, unused, other


class TestCheckOnRandomPrograms(unittest.TestCase):
    def test_no_false_alarms_and_exactly_the_unused_bindings(self):
        for src, want in programs(300, 62):
            with self.subTest(src=src):
                self.assertEqual(verdict(src), ([], want, []))

    def test_the_programs_exercise_the_warnings(self):
        cases = programs(300, 62)
        flagged = [want for _src, want in cases if want]
        self.assertGreater(len(flagged), 50)
        kinds = {w.split(" ")[0] for want in flagged for w in want}
        self.assertEqual(kinds, {"variable", "loop"})
        self.assertGreater(max(len(src) for src, _ in cases), 1000)

    def test_a_mistake_is_caught(self):
        # The same comparison notices a real problem: rename one use.
        src, _ = next((s, w) for s, w in programs(100, 62) if "(x + " in s)
        broken = src.replace("(x + ", "(q + ", 1)
        errors, _, _ = verdict(broken)
        self.assertEqual(errors, ["undefined name 'q'"])


class TestImmediatelyCalledFunctions(unittest.TestCase):
    """What the random programs found: `(fn() -> ...)()` runs now (turn 62)."""

    def diags(self, body):
        return [(d.severity, d.msg) for d in check(f"let m = fn(z) {{ {body} }}\nm(1)\n")]

    def test_its_body_reads_the_outer_binding(self):
        self.assertEqual(self.diags("let z = (fn() -> z)(); 2"),
                         [("warning", "unused variable 'z' (name it _z to silence this)")])
        self.assertEqual(self.diags("let z = (fn() -> z)(); z"), [])

    def test_a_later_name_is_not_there_yet(self):
        self.assertEqual(self.diags("(fn() -> b)(); let b = 1; b"),
                         [("error", "the function on line 1 is called before 'b' is defined: its body uses 'b' on line 1")])
        # A function it returns runs later, so that one is fine.
        self.assertEqual(self.diags("let g = (fn() -> fn() -> b)(); let b = 1; g()"), [])

    def test_its_arguments_are_counted(self):
        self.assertEqual(self.diags("(fn(a) -> a)(1, 2)"), [("error", "the function on line 1 takes 1 arg, got 2")])
        # Turn 63: the message names the line the function starts on, not the
        # line of the call, which may be further down.
        self.assertEqual(self.diags("(fn(a) ->\n  a + 1)(1, 2)"),
                         [("error", "the function on line 1 takes 1 arg, got 2")])
        self.assertEqual(self.diags("(fn(a) -> a)(z)"), [])


if __name__ == "__main__":
    unittest.main()
