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
"""
import io
import os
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
            files += [os.path.join(root, n) for n in sorted(names) if n.endswith("_test.kn")]
    return files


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
        with Coverage() as cov:
            status = main([p for p in paths if p != "--coverage"], out)
        out("")
        for line in table(cov.report(include=lambda f: not f.endswith("_test.kn"))):
            out(line)
        return status
    files = find_test_files(paths or ["tests"])
    if not files:
        out("no *_test.kn files found")
        return 1
    passed = failed = 0
    for path in files:
        out(path)
        for r in run_file(path):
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
