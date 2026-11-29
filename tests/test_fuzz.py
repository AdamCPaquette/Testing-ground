"""Turn 32: fuzz the language itself (lexer, parser, checker, compiler and
runtime), and the fixes for what it found.

Three generators feed source text to `check` and to a sandboxed `eval`:
  - token soup: random runs of Kiln tokens;
  - programs: random well-formed expressions over a few shapes, built from
    awkward leaves (big ints, 1e308, -0.0, nil, functions...);
  - mutations: the repo's own .kn files with spans deleted, duplicated or
    spliced, plus pathological nesting (20,000 parentheses and the like).
Whatever the input, only Kiln errors may come out, and each must render.
The seeds are fixed, so a failure here replays exactly.

The generators found no crash: the earlier hardening turns held up. What they
did find came from also checking results: a program ending in `-3` on its own
line returned a function, which is how `let a = 5` / `-3` turned out to set a
to 2. Probing numbers by hand afterwards found `10 ** 400 * 1.0` crashing
with a Python OverflowError, and `1e308 * 10` quietly producing `inf`.
"""
import glob
import io
import os
import random
import unittest
from kiln import Interpreter, run
from kiln.checker import check
from kiln.errors import KilnError, KilnSyntaxError
from kiln.host import Host, KilnExit
from kiln.interpreter import KilnRuntimeError

ROOT = os.path.join(os.path.dirname(__file__), "..")
TOKENS = ("let fn if else match while for in break return import true false nil and or not "
          "+ - * / // % ** == != < <= > >= = |> -> ... ( ) [ ] { } %{ , : ; . _ | "
          "x y f xs 0 1 -1 2.5 1e308 0x10 \"s\" \"a{x}b\" `raw` \"\\{\" \n").split(" ")
LEAVES = ["1", "0", "-3", "2.5", "1e308", "(10 ** 400)", "0.1", "-0.0", "x", "xs", "\"ab\"", "nil",
          "true", "[]", "%{}", "f", "len", "\"{x}\""]


def soup(r):
    return " ".join(r.choice(TOKENS) for _ in range(r.randint(1, 30)))


def expr(r, d):
    if d <= 0 or r.random() < 0.2:
        return r.choice(LEAVES)
    e = lambda: expr(r, d - 1)
    op = r.choice(["+", "-", "*", "/", "//", "%", "**", "==", "<", "and", "or", "|>"])
    return r.choice([
        lambda: f"({e()} {op} {e()})",
        lambda: f"[{e()}, {e()}, ...{e()}]",
        lambda: f"%{{a: {e()}, [{e()}]: {e()}, ...{e()}}}",
        lambda: f"{e()}({e()})",
        lambda: f"{e()}[{e()}]",
        lambda: f"{e()}.a",
        lambda: f"fn(x) -> {e()}",
        lambda: f"if {e()} {{ {e()} }} else {{ {e()} }}",
        lambda: f"match {e()} {{ [a, ...b] -> {e()}, %{{a}} -> {e()}, n if n > 1 -> {e()}, _ -> {e()} }}",
        lambda: f"{{ let x = {e()}; {e()} }}",
        lambda: f"for x in {e()} {{ {e()} }}",
        lambda: f"while {e()} {{ break {e()} }}",
        lambda: f"try(fn() -> {e()})",
        lambda: f"\"<{{{e()}}}>\"",
    ])()


def program(r):
    pre = "let x = 3\nlet xs = [1, 2, 3]\nlet f = fn(a) -> a\n"
    return pre + "\n".join(expr(r, r.randint(1, 5)) for _ in range(r.randint(1, 4)))


def corpus():
    paths = sorted(glob.glob(os.path.join(ROOT, "**", "*.kn"), recursive=True))
    texts = []
    for p in paths:
        with open(p, encoding="utf-8") as f:
            texts.append(f.read()[:3000])
    return texts


def mutate(r, texts):
    s = r.choice(texts)
    for _ in range(r.randint(1, 4)):
        if not s:
            break
        i = r.randrange(len(s))
        j = min(len(s), i + r.randint(0, 20))
        k = r.randrange(4)
        if k == 0:
            s = s[:i] + s[j:]
        elif k == 1:
            s = s[:i] + r.choice(TOKENS) + s[i:]
        elif k == 2:
            s = s[:i] + s[i:j] * r.randint(2, 4) + s[j:]
        else:
            m = r.randrange(len(s))
            s = s[:i] + s[m:m + 10] + s[i:]
    return s


DEEP = ["(" * 20000 + "1" + ")" * 20000, "[" * 5000 + "]" * 5000, "-" * 20000 + "1",
        "not " * 20000 + "true", "fn() -> " * 3000 + "1", "\"{" * 1000 + "1" + "}\"" * 1000,
        "{ " * 5000 + "1" + " }" * 5000, "1" + " + 1" * 20000, "1" * 5000, "9" * 400 + ".0e5"]


def survive(src):
    """Run `src` through check and a sandboxed eval; only Kiln errors may escape."""
    try:
        check(src, "<fuzz>")
    except KilnError as e:
        e.render()
    it = Interpreter(host=Host(stdin=io.StringIO(""), stderr=io.StringIO(), argv=[]))
    it.globals.define("SRC", src)
    try:
        it.run('let r = try(eval, context(%{allow: [], steps: 20000}), SRC)\n'
               'if r.err != nil { [r.report, r.trace] } else { repr(r.ok) }')
    except (KilnError, KilnExit) as e:
        e.render()


class TestFuzz(unittest.TestCase):
    def fuzz(self, name, gen, n, seed):
        r = random.Random(seed)
        for i in range(n):
            src = gen(r)
            try:
                survive(src)
            except Exception as ex:      # anything but a Kiln error is a bug
                self.fail(f"{name} #{i} (seed {seed}) crashed with {type(ex).__name__}: {ex}\n{src[:500]!r}")

    def test_token_soup(self):
        self.fuzz("soup", soup, 400, 1)

    def test_random_programs(self):
        self.fuzz("program", program, 300, 2)

    def test_mutated_repo_sources(self):
        texts = corpus()
        self.fuzz("mutation", lambda r: mutate(r, texts), 150, 3)

    def test_pathological_nesting(self):
        for src in DEEP:
            with self.subTest(src=src[:30]):
                survive(src)


class TestWhatTheFuzzerFound(unittest.TestCase):
    def test_a_line_starting_with_minus_negates(self):
        # `let a = 5` then `-3` used to set a to 2.
        self.assertEqual(run("let a = 5\n-3\na")[0], 5)
        self.assertEqual(run("1\n-1")[0], -1)
        self.assertEqual(run("let a = 5\n-a")[0], -5)
        # A spaced `- 3`, or a `-` ending the line, still subtracts across lines.
        self.assertEqual(run("let a = 10\nlet b = a\n  - 3\nb")[0], 7)
        self.assertEqual(run("let a = 10 -\n  3\na")[0], 7)
        self.assertEqual(run("match -1 {\n  1 -> 0\n  -1 -> 2\n}")[0], 2)

    def test_the_checker_flags_a_thrown_away_negation(self):
        diags = check("let a = 5\n-3\na")
        self.assertEqual([d.severity for d in diags], ["warning"])
        self.assertIn("'- x' with a space", str(diags[0]))
        self.assertEqual(check("let a = 5\n  - 3\na"), [])
        self.assertEqual(check("let a = 5\n-a"), [])          # the last line is the value

    def test_numbers_stay_finite(self):
        for src in ["1e308 * 10", "-1e308 - 1e308", "1e308 / 1e-10", "1e308 + 1e308",
                    "10 ** 400 * 1.0", "1.0 * 10 ** 400", "10 ** 400 + 0.5", "10 ** 400 / 3",
                    "10 ** 400 // 2.0", "10 ** 400 % 2.5"]:
            with self.subTest(src=src), self.assertRaisesRegex(KilnRuntimeError, "too large for a float"):
                run(src)
        self.assertIn("a 401-digit integer * 1.0", str(self._err("10 ** 400 * 1.0")))
        self.assertEqual(run("10 ** 400 > 0.5")[0], True)      # comparing is exact, and fine

    def test_exact_big_division_still_works(self):
        self.assertEqual(run("10 ** 400 / 10 == 10 ** 399")[0], True)
        self.assertEqual(run("[7 / 2, 6 / 3, -6 / 3, -7 // 2, 1e308 + 1]")[0], [3.5, 2, -2, -4, 1e308])

    def test_literals_too_big(self):
        with self.assertRaisesRegex(KilnSyntaxError, "too large for a float"):
            run("1e999")
        with self.assertRaisesRegex(KilnSyntaxError, "5,000 digits is too long"):
            run("1" * 5000)
        self.assertEqual(run("1e308")[0], 1e308)

    def _err(self, src):
        try:
            run(src)
        except KilnError as e:
            return e
