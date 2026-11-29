"""Turn 35: `kiln check`'s warnings are true of the program as it runs.

Two differential tests, in the style of test_check_agrees.py:

* Unreachable code. Every statement line carries a unique `mark(k)` call
  (inside `return`, `break`, `if` conditions, loop headers...), so a run
  records exactly which lines executed. A line warned unreachable must never
  run, for any input. This held from the start. The test also covers the new
  case: code after a `while true` loop with no `break`.

* Unused variables. The test swaps in tracing versions of the compiler's
  `let` and variable-read code, so every read is traced to the `let` that
  made the binding. A variable warned unused must never be read. A deep
  generator (functions nested four levels, with two names reused
  everywhere) found 19 false warnings in 6,000 programs. All of them came
  from a read in a closure called before a later `let` of the same name in
  an enclosing function: the runtime reads the *outer* binding, but the
  checker credited the later one. Those reads are now settled at each call
  site (FnInfo.reads), with conservative fallbacks, and the result is 0
  false warnings in 36,000 programs.

  Every line runs, so the test also counts the reverse, a local variable
  never read but not warned. That went from 1,075 to about 90 per 6,000
  programs. The rest are deliberate conservative choices; the test bounds
  them but doesn't require zero.
"""
import random
import re
import unittest
from kiln import Interpreter, ast as A, compiler as C
from kiln.checker import check
from kiln.errors import KilnError


# -- unreachable code ---------------------------------------------------------

class _Marked:
    def __init__(self, r):
        self.r, self.k, self.lines = r, 0, []

    def mark(self):
        self.k += 1
        return f"mark({self.k})"

    def emit(self, d, text):
        self.lines.append("  " * d + text)

    def block(self, d, loop, n=None):
        for _ in range(n or self.r.randint(1, 4)):
            self.stmt(d, loop)

    def stmt(self, d, loop):
        r, k = self.r, self.r.random()
        if d > 3:
            k *= 0.45
        if k < 0.3:
            return self.emit(d, self.mark())
        if k < 0.4:
            return self.emit(d, f"return {self.mark()}")
        if k < 0.47 and loop:
            return self.emit(d, f"break {self.mark()}")
        if k < 0.52 and loop:
            return self.emit(d, f"if {self.mark()} > 0 {{ continue }}")
        if k < 0.57:
            return self.emit(d, f"error({self.mark()})")
        if k < 0.75:
            self.emit(d, f"if {self.mark()} * 0 + x > {r.randint(0, 5)} {{")
            self.block(d + 1, loop)
            if r.random() < 0.6:
                self.emit(d, "} else {")
                self.block(d + 1, loop)
            return self.emit(d, "}")
        if k < 0.8:
            self.emit(d, "while true {")
            self.block(d + 1, True)
            return self.emit(d, "}")
        if k < 0.87:
            self.emit(d, f"for i in range({self.mark()} * 0 + {r.randint(0, 3)}) {{")
            self.block(d + 1, True)
            return self.emit(d, "}")
        self.emit(d, f"match {self.mark()} * 0 + x {{")
        for pat in r.sample(["0", "1", "2", "_", "n if n > 3"], r.randint(1, 3)):
            self.emit(d + 1, f"{pat} -> {{")
            self.block(d + 2, loop)
            self.emit(d + 1, "}")
        self.emit(d, "}")


def marked_program(r):
    g = _Marked(r)
    g.emit(0, "let f = fn(x) {")
    g.block(1, False, r.randint(2, 6))
    g.emit(0, "}")
    g.emit(0, "for x in range(7) { try(f, x) }")
    return "let seen = []\nlet mark = fn(n) { push(seen, n); n }\n" + "\n".join(g.lines) + "\nseen\n"


def lines_run(src):
    """The marks a program hits, under a step budget (`while true` may spin)."""
    it = Interpreter()
    it.globals.define("SRC", src)
    return set(it.run('let c = context(%{steps: 5000}); try(eval, c, SRC); eval(c, "seen")'))


class TestUnreachable(unittest.TestCase):
    def test_warned_lines_never_run(self):
        warned = 0
        for seed in (1, 2):
            r = random.Random(seed)
            for _ in range(500):
                src = marked_program(r)
                diags = check(src)
                self.assertEqual([d.msg for d in diags if d.severity == "error"], [], src)
                ran, lines = lines_run(src), src.split("\n")
                for d in diags:
                    if "unreachable code" in d.msg:
                        warned += 1
                        marks = {int(m) for m in re.findall(r"mark\((\d+)\)", lines[int(d.pos) - 1])}
                        self.assertFalse(marks & ran, f"{d.msg} (line {int(d.pos)}), but it ran:\n{src}")
        self.assertGreater(warned, 1000)        # the generator really does make dead code

    def warnings(self, src):
        return [(int(d.pos), d.msg) for d in check(src) if d.severity == "warning"]

    def test_while_true_without_break(self):
        self.assertEqual(self.warnings("let f = fn() {\n  while true { nil }\n  print(1)\n}\n"),
                         [(3, "unreachable code: control never gets past the 'while true' on line 2, "
                              "which has no break")])
        for src in ["let f = fn() {\n  while true { break }\n  1\n}\n",
                    "let f = fn() {\n  while true { if 1 > 0 { break 5 } }\n  1\n}\n",
                    "let f = fn(n) {\n  while n > 0 { nil }\n  1\n}\n"]:
            self.assertEqual(self.warnings(src), [], src)

    def test_a_break_in_a_nested_loop_or_function_doesnt_count(self):
        for inner in ["for x in [1] { break }", "while 1 > 0 { break }", "let g = fn() -> 1"]:
            src = f"let f = fn() {{\n  while true {{ {inner} }}\n  print(1)\n}}\n"
            self.assertEqual([w[0] for w in self.warnings(src) if "unreachable" in w[1]], [3], src)


# -- unused variables ---------------------------------------------------------

def deep_program(r):
    names = ["a", "b"]
    out, fns = ["let a = 0", "let b = 0"], []

    def expr():
        return r.choice(names * 2 + ["1", "2"]) + ("" if r.random() < 0.6 else f" + {r.choice(names)}")

    def block(d):
        for _ in range(r.randint(1, 3)):
            k, ind = r.random(), "  " * d
            if k < 0.35 or d >= 4:
                out.append(f"{ind}let {r.choice(names)} = {expr()}")
            elif k < 0.5:
                out.append(f"{ind}{expr()}")
            else:
                f = f"f{len(fns)}"
                fns.append(f)
                out.append(f"{ind}let {f} = fn() {{")
                block(d + 1)
                out.extend([f"{ind}  {expr()}", f"{ind}}}", f"{ind}{f}()"])

    block(0)
    return "\n".join(out) + "\n"


class _Tracer:
    """Record which `let` each variable read resolves to, by patching the compiler."""

    def __enter__(self):
        self.made, self.reads = {}, set()
        self.saved = C._COMPILERS[A.Let], C._COMPILERS[A.Var]
        let, var = self.saved

        def t_let(n):
            inner = let(n)
            if n.name.__class__ is not str:
                return inner
            name, line = n.name, int(n.line)

            def run(it, env):
                v = inner(it, env)
                self.made[(id(env), name)] = (line, env)
                return v
            return run

        def t_var(n):
            inner, name = var(n), n.name

            def run(it, env):
                e = env
                while e is not None:
                    if name in e.vars:
                        b = self.made.get((id(e), name))
                        if b and b[1] is e:
                            self.reads.add((b[0], name))
                        break
                    e = e.parent
                return inner(it, env)
            return run

        C._COMPILERS[A.Let], C._COMPILERS[A.Var] = t_let, t_var
        return self

    def __exit__(self, *exc):
        C._COMPILERS[A.Let], C._COMPILERS[A.Var] = self.saved

    def run(self, src):
        self.made.clear()
        self.reads.clear()
        Interpreter().run(src)
        local = {(line, name) for (_, name), (line, env) in self.made.items()
                 if env.parent is not None and env.parent.parent is not None}   # not builtins/top level
        return local, self.reads


class TestUnused(unittest.TestCase):
    def test_warned_variables_are_never_read(self):
        misses = runs = 0
        with _Tracer() as t:
            for seed in (3, 4):
                r = random.Random(seed)
                for _ in range(1000):
                    src = deep_program(r)
                    diags = check(src)
                    if any(d.severity == "error" for d in diags):
                        continue
                    try:
                        local, reads = t.run(src)
                    except KilnError:
                        continue
                    runs += 1
                    warned = {(int(d.pos), d.msg.split("'")[1]) for d in diags
                              if d.msg.startswith("unused variable")}
                    self.assertEqual(warned & reads, set(), f"warned unused, but read:\n{src}")
                    misses += len({b for b in local - reads - warned if not b[1].startswith("_")})
        self.assertGreater(runs, 1800)
        self.assertLess(misses, runs * 0.05)    # ~1.5% now; it was ~18% before turn 35

    def warnings(self, src):
        return [(int(d.pos), d.msg) for d in check(src) if d.severity == "warning"]

    def test_a_binding_read_before_a_later_let_counts_as_read(self):
        src = ("let h = fn() {\n  let a = 1\n  let g = fn() {\n    let k = fn() -> a\n    k()\n"
               "    let a = 2\n    a\n  }\n  g()\n}\nh()\n")
        self.assertEqual(self.warnings(src), [])        # was: unused variable 'a' (line 2)

    def test_a_later_let_only_read_too_early_is_unused(self):
        src = "let f0 = fn() {\n  let f1 = fn() -> b\n  f1()\n  let b = 1\n  2\n}\nlet b = 0\nf0()\n"
        # f1() runs before f0's `let b`, so it reads the top-level b; f0's b is never read.
        self.assertEqual(self.warnings(src), [(4, "unused variable 'b' (name it _b to silence this)")])

    def test_unseen_calls_count_as_reads(self):
        for call in ["map([1], fn(_x) -> f1())", "let k = f1\n  k()", "f1 = fn() -> 3\n  f1()"]:
            src = f"let f0 = fn() {{\n  let f1 = fn() -> b\n  {call}\n  let b = 1\n  2\n}}\nlet b = 0\nf0()\n"
            self.assertEqual([w for w in self.warnings(src) if "unused" in w[1]], [], src)


if __name__ == "__main__":
    unittest.main()
