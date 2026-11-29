"""Turn 33: `kiln check` agrees with the runtime about names.

The generator writes small programs full of scopes (let, assignment, `if
true` blocks, one-pass `for` loops, nested functions, shadowing), in which
every line runs: each function is called right after it's defined, and
values are all integers, so nothing else can fail. For such a program the
checker must report a scope error exactly when running it hits one: no
false alarms, and nothing missed.

Its first run found 17 misses in 3,000 programs, all one shape: a function
called before a name its body needs is defined. That is now an error
(`f() is called before 'b' is defined`). Two refinements came from the
generator too: an outer definition can answer the lookup in the meantime,
and one beyond a function boundary defers the question to the caller.
"""
import random
import unittest
from kiln import Interpreter
from kiln.checker import check
from kiln.errors import KilnError

VARS = ["a", "b", "c"]
FNS = ["f", "g"]
SCOPE = ("undefined name", "cannot assign to undefined", "used before it is defined", "is called before")


def expr(r, d=0):
    k = r.random()
    if d > 2 or k < 0.4:
        return str(r.randint(0, 9))
    if k < 0.75:
        return r.choice(VARS)
    return f"{expr(r, d + 1)} + {expr(r, d + 1)}"


def block(r, d, n=None):
    return [line for _ in range(n if n is not None else r.randint(1, 3)) for line in stmt(r, d)]


def stmt(r, d):
    k, ind = r.random(), "  " * d
    if d > 2:
        k *= 0.5                                  # keep nesting shallow
    if k < 0.25:
        return [f"{ind}let {r.choice(VARS)} = {expr(r)}"]
    if k < 0.45:
        return [f"{ind}{r.choice(VARS)} = {expr(r)}"]
    if k < 0.55:
        return [f"{ind}{expr(r)}"]
    if k < 0.7:
        return [f"{ind}if true {{", *block(r, d + 1), f"{ind}}}"]
    if k < 0.8:
        return [f"{ind}for {r.choice(VARS)} in [1] {{", *block(r, d + 1), f"{ind}}}"]
    f, p = r.choice(FNS), r.choice(VARS)
    return [f"{ind}let {f} = fn({p}) {{", *block(r, d + 1), f"{ind}  {expr(r)}", f"{ind}}}", f"{ind}{f}(1)"]


def program(r):
    return "\n".join(block(r, 0, r.randint(2, 6))) + "\n"


def verdicts(src):
    static = [d.msg for d in check(src) if d.severity == "error" and any(s in d.msg for s in SCOPE)]
    try:
        Interpreter().run(src)
        dynamic = None
    except KilnError as e:
        dynamic = str(e).splitlines()[0]
    return static, dynamic


class TestCheckerAgreesWithRuntime(unittest.TestCase):
    def test_generated_programs(self):
        for seed in (1, 2):
            r = random.Random(seed)
            for _ in range(700):
                src = program(r)
                static, dynamic = verdicts(src)
                failed = dynamic is not None and any(s in dynamic for s in SCOPE)
                self.assertEqual(bool(static), failed, f"\n{src}\ncheck: {static}\nrun: {dynamic}")


class TestCalledTooEarly(unittest.TestCase):
    def errors(self, src):
        return [d.msg for d in check(src) if d.severity == "error"]

    def test_direct(self):
        self.assertEqual(self.errors("let f = fn() -> b\nf()\nlet b = 1\n"),
                         ["f() is called before 'b' is defined: its body uses 'b' on line 1"])

    def test_through_other_functions(self):
        src = "let f = fn() -> g()\nlet g = fn() -> h()\nlet h = fn() -> b\nf()\nlet b = 1\n"
        self.assertEqual(self.errors(src),
                         ["f() is called before 'b' is defined: its body uses 'b' on line 3 (through f -> g -> h)"])

    def test_calling_a_function_defined_later_is_caught_too(self):
        self.assertEqual(self.errors("let f = fn() -> g()\nf()\nlet g = fn() -> 1\n"),
                         ["f() is called before 'g' is defined: its body uses 'g' on line 1"])

    def test_fine_cases(self):
        for src in [
            "let f = fn() -> b\nlet b = 1\nf()\n",                         # called after
            "let even = fn(n) -> if n == 0 { true } else { odd(n - 1) }\n"
            "let odd = fn(n) -> if n == 0 { false } else { even(n - 1) }\neven(4)\n",
            "let main = fn() -> f()\nlet f = fn() -> b\nlet b = 1\nmain()\n",  # runs later
            "let b = 0\nlet g = fn() { let f = fn() -> b; f(); let b = 1; b }\ng()\n",  # outer b answers
            "let f = fn() -> b\nf = fn() -> 1\nf()\nlet b = 1\n",          # reassigned: unknown body
            "let f = fn() -> fn() -> b\nlet k = f()\nlet b = 1\nk()\n",    # the closure runs later
        ]:
            self.assertEqual(self.errors(src), [], src)
            Interpreter().run(src)

    def test_deferred_to_the_outer_call(self):
        src = "let g = fn() {\n  let f = fn() -> b\n  f()\n  let b = 0\n  1\n}\ng()\nlet b = 3\n"
        self.assertEqual(self.errors(src), ["g() is called before 'b' is defined: its body uses 'b' on line 2"])
        with self.assertRaisesRegex(KilnError, "undefined name 'b'"):
            Interpreter().run(src)


if __name__ == "__main__":
    unittest.main()
