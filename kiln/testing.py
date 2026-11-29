"""A tiny test runner for tests written in Kiln.

A test file is any `*_test.kn`. It registers tests with the `test` builtin:

    test("map doubles", fn() {
      assert_eq([1, 2] |> map(fn(x) -> x * 2), [2, 4])
    })

`python -m kiln test [paths...]` (default: `tests/`) runs every test file in
a fresh interpreter, then each registered test, and prints a report. Output a
test prints is shown only if it fails.

`--coverage` also reports which statement lines of the code under test (every
Kiln file that ran, except the test files) the tests reached (kiln/coverage.py).

`--missed` (turn 59), with `--coverage`, lists every missed line instead of
cutting the list short at 60 characters.

`--doc` (turn 56) also runs the examples in doc comments, as `kiln doc --test`
does, for every other `.kn` file under the paths that has any (default: the
whole tree, `.`). Each module's examples are reported as one test, and with
`--coverage` the lines they reach count too.
"""
import io
import os
import re
from dataclasses import dataclass, field
from .errors import KilnError, Frame
from .interpreter import Interpreter
from .host import Host, KilnExit


@dataclass
class Result:
    file: str
    name: str
    ok: bool
    report: str = ""
    output: list = field(default_factory=list)


def find_test_files(paths):
    files = []
    for p in paths:
        if os.path.isfile(p):
            files.append(p)
        for root, dirs, names in os.walk(p):
            dirs[:] = sorted(d for d in dirs if not d.startswith((".", "__")))
            files += [os.path.normpath(os.path.join(root, n)) for n in sorted(names) if n.endswith("_test.kn")]
    return files


# A doctest line, as kiln/doc.kn reads them: a comment whose text is indented
# two more spaces and has an arrow.
_EXAMPLE = re.compile(r"^#   .*# -> ", re.M)


def find_doc_files(paths):
    """Every .kn file under `paths`, except test files, with an example in its comments."""
    files = []
    for p in paths:
        candidates = [p] if os.path.isfile(p) else []
        for root, dirs, names in os.walk(p):
            dirs[:] = sorted(d for d in dirs if not d.startswith((".", "__")))
            candidates += [os.path.join(root, n) for n in sorted(names)]
        for path in candidates:
            if path.endswith(".kn") and not path.endswith("_test.kn"):
                with open(path, encoding="utf-8") as f:
                    if _EXAMPLE.search(f.read()):
                        files.append(os.path.normpath(path))
    return files


def doc_examples(src):
    """The example blocks in a module's comments, by kiln/doc.kn's rules.

    A block is a run of comment lines (with `#` in column 0) whose text is
    indented two spaces; it counts if at least one line has an arrow. Each
    line is (line number, code, expected), expected None for a setup line.
    """
    blocks, block = [], []

    def close():
        if any(e[2] is not None for e in block):
            blocks.append(list(block))
        block.clear()

    for n, line in enumerate(src.split("\n"), 1):
        text = ""
        if line.startswith("#"):
            body = line.strip()[1:]
            text = body[1:] if body.startswith(" ") else body
        if text.startswith("  "):
            code = text[2:]
            at = code.rfind(ARROW)
            block.append((n, code, None) if at < 0 else (n, code[:at].strip(), code[at + len(ARROW):].strip()))
        else:
            close()
    close()
    return blocks


ARROW = "# -> "


def run_doc(path):
    """Run one module's doc examples; one Result for all of them.

    The same rules and messages as `kiln doc --test` (kiln/doc.kn), but run
    from here, so that under --coverage only the examples' own code counts,
    not the doc tool's (which uses the prelude too).
    """
    from .interpreter import _eq, repr_, error_value
    interp = Interpreter(host=Host(stdin=io.StringIO("")))
    fns = interp.builtins.vars
    box = fns["context"].func({"allow": ["import"]})
    evaluate = fns["eval"].func
    name = f"{path}#examples"

    def run(src, source=name):
        saved, interp.output = interp.output, []
        try:
            interp.depth = 0
            return True, evaluate(box, src, *([] if source is None else [source]))
        except KilnError as e:
            return False, error_value(e)["err"]
        except KilnExit as e:
            return False, f"exit({e.code})"
        finally:
            interp.output = saved

    with open(path, encoding="utf-8") as f:
        src = f.read()
    module = os.path.basename(path)[:-3] if path.endswith(".kn") else os.path.basename(path)
    if module != "prelude":
        # Unnamed, so the path is read from the working directory, as doc.kn does.
        ok, err = run(f"let {module} = import {repr_(path)}", None)
        if not ok:
            return Result(path, "doc examples", False, f"{path}: can't import the module: {err}")
    checked, failures = 0, []
    for block in doc_examples(src):
        setup = []
        for line, code, expected in block:
            if expected is None:
                setup.append(code)
                continue
            checked += 1
            where = f"{path}:{line}: {code}"
            ok, got = run("\n".join(setup + [code]))
            setup = []
            if expected.startswith("error:"):
                want = expected[6:].strip()
                if ok:
                    failures.append(f"{where}\n    expected an error containing {repr_(want)}\n    got: {repr_(got)}")
                elif want not in got:
                    failures.append(f"{where}\n    expected an error containing {repr_(want)}\n    got the error: {got}")
                continue
            ok_want, want = run(expected)
            if not ok_want:
                failures.append(f"{where}\n    can't read the expected value {repr_(expected)}: {want}")
            elif not ok:
                failures.append(f"{where}\n    expected: {expected}\n    raised: {got}")
            elif not _eq(got, want):
                failures.append(f"{where}\n    expected: {expected}\n    got:      {repr_(got)}")
        if setup:
            ok, err = run("\n".join(setup))
            if not ok:
                failures.append(f"{path}:{block[-1][0]}: setup lines after the last example failed: {err}")
    return Result(path, f"doc examples ({checked})", not failures, "\n".join(failures))


def run_file(path):
    """Run one test file; return a list of Results (a load error counts as one failure)."""
    # Tests get an empty stdin, so a stray read_line() returns nil instead of hanging.
    interp = Interpreter(host=Host(stdin=io.StringIO("")))
    with open(path) as f:
        src = f.read()
    try:
        interp.run(src, path)
    except KilnError as e:
        return [Result(path, "<load>", False, e.render(), list(interp.output))]
    except KilnExit as e:
        return [Result(path, "<load>", False, f"the file called exit({e.code})", list(interp.output))]
    results = []
    for name, fn in interp.tests:
        start = len(interp.output)
        try:
            interp.depth = 0
            interp.call(fn, [], None)
            results.append(Result(path, name, True))
        except KilnError as e:
            # The outermost frame is the runner calling the test itself; drop it.
            if e.trace and e.trace[-1].pos is None:
                e.trace.pop()
            results.append(Result(path, name, False, e.render(), interp.output[start:]))
        except KilnExit as e:
            results.append(Result(path, name, False, f"the test called exit({e.code})", interp.output[start:]))
    return results


def main(paths, out=print):
    if "--coverage" in paths:
        from .coverage import Coverage, table
        width = None if "--missed" in paths else 60
        with Coverage() as cov:
            status = main([p for p in paths if p not in ("--coverage", "--missed")], out)
        out("")
        for line in table(cov.report(include=lambda f: not f.endswith("_test.kn")), width):
            out(line)
        return status
    doc = "--doc" in paths
    paths = [p for p in paths if p != "--doc"]
    if doc and not paths:
        paths = ["."]
    files = find_test_files(paths or ["tests"])
    doc_files = find_doc_files(paths) if doc else []
    if not files and not doc_files:
        out("no *_test.kn files found")
        return 1
    passed = failed = 0
    jobs = [(path, run_file) for path in files] + [(path, lambda p: [run_doc(p)]) for path in doc_files]
    for path, run in jobs:
        out(path)
        for r in run(path):
            if r.ok:
                passed += 1
                out(f"  ok    {r.name}")
            else:
                failed += 1
                out(f"  FAIL  {r.name}")
                for line in r.report.splitlines():
                    out("        " + line)
                if r.output:
                    out("        output:")
                    for line in r.output:
                        out("          " + line)
    out(f"\n{passed} passed, {failed} failed")
    return 1 if failed else 0
