"""Line coverage for Kiln code: which statements did a run reach?

    python -m kiln test --coverage [paths]

While a Coverage is active, every node the compiler compiles is wrapped so
running it records its (file, line). This is the same trick as the tracer in
tests/test_check_warnings.py, applied to every node class. A file's
*statement lines* are the first lines of its statements, match-arm bodies
and `->` function bodies. A statement line counts as covered when anything
on it ran. Lines that only close a block (`}`) don't count. Literals carry
positions (kiln/ast.py), so a statement that is just `"fail"` is measured.

Compiled code is cached on AST nodes, so only code parsed while coverage is
on is measured. Test files and modules are parsed per run, and the shared
prelude AST is set aside and re-parsed for the duration.
"""
import os
from . import ast as A
from . import compiler as C
from . import interpreter as I
from .parser import parse

PRELUDE_NAME = "<prelude>"


class Coverage:
    def __init__(self):
        self.hits = set()                 # (file, line) of every node that ran

    def __enter__(self):
        self.saved = dict(C._COMPILERS)
        self.saved_prelude = I._prelude_ast
        I._prelude_ast = None             # re-parse, so the prelude is compiled with us on
        hits = self.hits

        def wrap(compile_):
            def compile_with_coverage(n, *rest):
                inner = compile_(n, *rest)
                pos = getattr(n, "line", None)
                file = getattr(pos, "file", None)
                if file is None:
                    return inner
                key = (file, int(pos))

                def run(it, env):
                    hits.add(key)
                    return inner(it, env)
                return run
            return compile_with_coverage

        for cls, compile_ in self.saved.items():
            C._COMPILERS[cls] = wrap(compile_)
        return self

    def __exit__(self, *exc):
        C._COMPILERS.clear()
        C._COMPILERS.update(self.saved)
        I._prelude_ast = self.saved_prelude

    # -- reporting -------------------------------------------------------------

    def files(self):
        return sorted({f for f, _ in self.hits})

    def report(self, include=lambda f: True):
        """[(file, statement lines, covered lines)] for each measured file."""
        out = []
        for f in self.files():
            # Code with no file behind it (an `eval` given no name, which is
            # "<eval:1>") has no lines to report against (turn 56).
            if not include(f) or (f != PRELUDE_NAME and not os.path.isfile(f)):
                continue
            lines = statement_lines(_source(f), f)
            covered = {n for n in lines if (f, n) in self.hits}
            out.append((f, lines, covered))
        return out


def _source(file):
    path = I._PRELUDE_PATH if file == PRELUDE_NAME else file
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def _first_line(node):
    from .checker import _first_pos
    pos = _first_pos(node)
    return int(pos) if pos else None


def statement_lines(src, file):
    """The first line of every statement in `src`, as a sorted list."""
    lines = set()

    def add(node):
        n = _first_line(node)
        if n:
            lines.add(n)

    def walk(node):
        if isinstance(node, list):
            for x in node:
                walk(x)
            return
        if not hasattr(node, "__dataclass_fields__"):
            return
        if isinstance(node, A.Block):
            for s in node.body:
                add(s)
        elif isinstance(node, A.MatchArm) and not isinstance(node.body, A.Block):
            add(node.body)
        elif isinstance(node, A.FnLit) and not isinstance(node.body, A.Block):
            add(node.body)
        elif isinstance(node, A.If) and node.else_ is not None and not isinstance(node.else_, A.Block):
            add(node.else_)
        for name in node.__dataclass_fields__:
            walk(getattr(node, name))

    walk(parse(src, file))
    return sorted(lines)


def ranges(nums):
    """[3, 4, 5, 9] -> "3-5, 9"."""
    out, start, prev = [], None, None
    for n in nums:
        if start is None:
            start = prev = n
        elif n == prev + 1:
            prev = n
        else:
            out.append(f"{start}-{prev}" if prev > start else f"{start}")
            start = prev = n
    if start is not None:
        out.append(f"{start}-{prev}" if prev > start else f"{start}")
    return ", ".join(out)


def table(rows, width=60):
    """The coverage report as text lines."""
    if not rows:
        return ["coverage: no Kiln code outside the test files ran"]
    name_w = max(len(_display(f)) for f, _, _ in rows)
    out = ["coverage (statement lines the tests ran):"]
    total = hit = 0
    for f, lines, covered in rows:
        total, hit = total + len(lines), hit + len(covered)
        pct = 100 * len(covered) // len(lines) if lines else 100
        missed = ranges([n for n in lines if n not in covered])
        if width is not None and len(missed) > width:
            missed = missed[:width].rsplit(",", 1)[0] + ", ..."
        out.append(f"  {_display(f).ljust(name_w)}  {len(covered):>5}/{len(lines):<5} {pct:>3}%"
                   + (f"   missed: {missed}" if missed else ""))
    pct = 100 * hit // total if total else 100
    out.append(f"  {'total'.ljust(name_w)}  {hit:>5}/{total:<5} {pct:>3}%")
    return out


def _display(f):
    if f == PRELUDE_NAME:
        return "kiln/prelude.kn"
    rel = os.path.relpath(f)
    return os.path.abspath(f) if rel.startswith("..") else rel
