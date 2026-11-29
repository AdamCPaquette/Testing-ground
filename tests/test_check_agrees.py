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



# -- turn 34: arity ------------------------------------------------------------
#
# The same agreement, for argument counts. Programs define functions of 0-3
# parameters, alias them (`let g = f`), shadow them in blocks and function
# bodies (sometimes calling the outer one first, before the inner `let`), and
# call them directly, through pipes, and through prelude functions and
# builtins. Every call target is defined when the call runs, every line runs,
# and a call's argument count is sometimes off by one. `check` must report an
# arity error exactly when running the program hits one.

ARITY = ("takes",)
FN_NAMES = ["f", "g", "h"]


def arity_program(r):
    env = [{}]                                    # what each name means at run time: arity
    defining = []                                 # inside `let f = fn...`, f means itself

    def known():
        out = {}
        for frame in env:
            out.update(frame)
        return {k: v for k, v in out.items() if k not in defining}

    def args(n):
        return ", ".join(str(r.randint(0, 9)) for _ in range(n))

    def call(ind, forced=None):
        fns = known()
        if forced is not None:
            name, want = forced, env[-1][forced]
        elif not fns or r.random() < 0.15:
            name, n = r.choice([("len", 1), ("max", 1), ("sum", 1), ("abs", 1), ("map", 2)])
            want = n
            if name == "map":
                return f"{ind}" + r.choice(["map([1], fn(x) -> x)"] * 3 + ["map([1])", "map([1], fn(x) -> x, 2)"])
        else:
            name = r.choice(sorted(fns))
            want = fns[name]
        n = want if r.random() < 0.75 else max(0, want + r.choice([-1, 1]))
        if r.random() < 0.25 and n >= 1:          # x |> f(rest) passes x first
            x = "[1, 2]" if name in ("len", "max", "sum") else str(r.randint(0, 9))
            return f"{ind}{x} |> {name}({args(n - 1)})" if n > 1 or r.random() < 0.5 else f"{ind}{x} |> {name}"
        if name in ("len", "max", "sum") and n == 1:
            return f"{ind}{name}([{args(2)}])"
        return f"{ind}{name}({args(n)})"

    def stmts(d, count):
        out = []
        for _ in range(count):
            k, ind = r.random(), "  " * d
            if d > 2:
                k *= 0.6
            if k < 0.35:
                out.append(call(ind))
            elif k < 0.6:
                name, n = r.choice(FN_NAMES), r.randint(0, 3)
                params = ", ".join(["a", "b", "c"][:n])
                env.append({})
                defining.append(name)
                body = stmts(d + 1, r.randint(0, 2))
                defining.pop()
                env.pop()
                out += [f"{ind}let {name} = fn({params}) {{", *body, f"{ind}  0", f"{ind}}}"]
                env[-1][name] = n
                out.append(call(ind, name))           # so its body runs
            elif k < 0.7 and known():
                name, src = r.choice(FN_NAMES), r.choice(sorted(known()))
                n = known()[src]
                out.append(f"{ind}let {name} = {src}")
                env[-1][name] = n
            elif k < 0.85:
                env.append({})
                body = stmts(d + 1, r.randint(1, 3))
                env.pop()
                out += [f"{ind}if true {{", *body, f"{ind}}}"]
            else:                                 # a function called right away
                env.append({})
                defining.append("run")
                body = stmts(d + 1, r.randint(1, 3))
                defining.pop()
                env.pop()
                out += [f"{ind}let run = fn() {{", *body, f"{ind}  0", f"{ind}}}", f"{ind}run()"]
        return out

    return "\n".join(stmts(0, r.randint(2, 6))) + "\n"


def arity_verdicts(src):
    static = [d.msg for d in check(src) if d.severity == "error"]
    try:
        Interpreter().run(src)
        dynamic = None
    except KilnError as e:
        dynamic = str(e).splitlines()[0]
    return static, dynamic


class TestCheckerAgreesAboutArity(unittest.TestCase):
    def test_generated_programs(self):
        for seed in (1, 2):
            r = random.Random(seed)
            for _ in range(600):
                src = arity_program(r)
                static, dynamic = arity_verdicts(src)
                if dynamic is not None and "takes" not in dynamic:
                    # The generator's model of the runtime is simple; about 1 in
                    # 2,000 programs recurse through a name redefined later.
                    # Those aren't arity questions.
                    continue
                self.assertTrue(all("takes" in m for m in static), f"\n{src}\ncheck: {static}")
                self.assertEqual(bool(static), dynamic is not None, f"\n{src}\ncheck: {static}\nrun: {dynamic}")

    def test_an_outer_function_called_before_an_inner_let(self):
        # The call is to the outer f: the inner one doesn't exist yet.
        ok = "let f = fn(a) -> a\nlet h = fn() {\n  let x = f(1)\n  let f = fn(a, b) -> a\n  x + f(1, 2)\n}\nh()\n"
        self.assertEqual(arity_verdicts(ok), ([], None))
        bad = "let f = fn(a) -> a\nif true {\n  f(1, 2)\n  let _f = 0\n  let f = fn(a, b) -> a\n  f(1, 2)\n}\n"
        self.assertEqual(arity_verdicts(bad), (["f() takes 1 arg, got 2"], "line 3: f() takes 1 arg, got 2"))

    def test_aliases_carry_arity(self):
        self.assertEqual(arity_verdicts("let f = fn(a) -> a\nlet g = f\ng(1, 2)\n")[0], ["g() takes 1 arg, got 2"])
        self.assertEqual(arity_verdicts("let g = len\ng()\n")[0], ["g() takes 1 arg, got 0"])
        # A reassigned name could hold anything, so its aliases aren't judged.
        self.assertEqual(check("let f = fn(a) -> a\nf = fn(a, b) -> a\nlet g = f\ng(1, 2)\n"), [])

    def test_the_runtime_message_is_singular_for_one(self):
        self.assertEqual(arity_verdicts("let f = fn(a) -> a\nf()\n")[1], "line 2: f() takes 1 arg, got 0")

if __name__ == "__main__":
    unittest.main()
