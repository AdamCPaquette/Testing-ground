"""Command line entry point.

    python -m kiln file.kn a b  run a file (after `kiln check` finds no errors);
                                args() is ["a", "b"]
    python -m kiln -e 'code' a  run a snippet (likewise)
    ... --no-check              skip that check
    ... --profile               then print time per Kiln function (stderr)
    ... --safe [--allow files,import] [--steps N]
                                run sandboxed: only the allowed capabilities
                                (files stdio process clock import), and at most
                                N steps (calls, loop iterations, items built)
    python -m kiln test [--coverage [--missed]] [--doc] [paths]
                                run *_test.kn files (default: tests/); --coverage reports lines run;
                                --doc also runs doc examples (default path then: .)
    python -m kiln check [paths] find mistakes without running (default: .)
    python -m kiln notebook f.kn  run f.kn cell by cell (# %%), write f.md (kiln/notebook.kn)
    python -m kiln doc m.kn... [-o out.md | --check out.md]
                                API reference from module comments (kiln/doc.kn)
    python -m kiln              start the REPL (written in Kiln: kiln/repl.kn)
"""
import os
import sys
from .interpreter import Interpreter, show
from .errors import KilnError
from .host import Host, KilnExit

REPL_PATH = os.path.join(os.path.dirname(__file__), "repl.kn")
NOTEBOOK_PATH = os.path.join(os.path.dirname(__file__), "notebook.kn")
DOC_PATH = os.path.join(os.path.dirname(__file__), "doc.kn")


class _Echo(list):
    def append(self, line):
        print(line)


def _check_first(src, name):
    """Refuse to run a program the checker finds *errors* in (warnings are
    left to `kiln check`). Returns an exit status, or None to go ahead."""
    from .checker import check
    errors = [d for d in check(src, name) if d.severity != "warning"]
    if not errors:
        return None
    for d in errors:
        print(d.render(), file=sys.stderr)
        print(file=sys.stderr)
    n = len(errors)
    print(f"not running {name}: kiln check found {n} error{'s' * (n != 1)} "
          f"(use --no-check to run anyway)", file=sys.stderr)
    return 1


def _run(interp, src, name, checked=True, sandbox=None):
    if checked:
        status = _check_first(src, name)
        if status is not None:
            return status
    try:
        if sandbox is None:
            interp.run(src, name)
        else:                                 # the whole program in context(%{allow, steps})
            make_context, evaluate = interp.builtins.vars["context"].func, interp.builtins.vars["eval"].func
            evaluate(make_context(sandbox), src, name)
    except KilnExit as e:
        return e.code
    except KilnError as e:
        print(e.render(), file=sys.stderr)
        return 1
    return 0


def main(argv):
    if len(argv) > 1 and argv[1] == "test":
        from .testing import main as run_tests
        return run_tests(argv[2:])
    if len(argv) > 1 and argv[1] == "notebook":    # itself a Kiln program: kiln/notebook.kn
        interp = Interpreter(out=_Echo(), host=Host(argv=argv[2:]))
        return _run(interp, _read(NOTEBOOK_PATH), NOTEBOOK_PATH, checked=False)
    if len(argv) > 1 and argv[1] == "doc":         # also a Kiln program: kiln/doc.kn
        interp = Interpreter(out=_Echo(), host=Host(argv=argv[2:]))
        return _run(interp, _read(DOC_PATH), DOC_PATH, checked=False)
    if len(argv) > 1 and argv[1] == "check":
        from .checker import main as run_check
        return run_check(argv[2:])
    # Flags come first; everything after the program is the program's args().
    rest, checked, profiler, sandbox = argv[1:], True, None, None
    while rest and rest[0] in ("--no-check", "--profile", "--safe", "--allow", "--steps"):
        flag = rest.pop(0)
        if flag == "--no-check":
            checked = False
        elif flag == "--profile":
            from .profiler import Profiler
            profiler = Profiler()
        else:                                 # --safe, --allow a,b, --steps n: run sandboxed
            sandbox = sandbox or {"allow": []}
            if flag != "--safe":
                if not rest:
                    print(f"kiln: {flag} needs a value", file=sys.stderr)
                    return 2
                value = rest.pop(0)
                if flag == "--allow":
                    sandbox["allow"] = [g for g in value.split(",") if g]
                elif value.replace("_", "").isdigit():
                    sandbox["steps"] = int(value.replace("_", ""))
                else:
                    print(f"kiln: --steps needs a positive integer, got {value!r}", file=sys.stderr)
                    return 2
    if rest:
        if rest[0] == "-e" and len(rest) > 1:
            src, name, prog_args = rest[1], "<-e>", rest[2:]
        else:
            with open(rest[0]) as f:
                src, name, prog_args = f.read(), rest[0], rest[1:]
        interp = Interpreter(out=_Echo(), profiler=profiler, host=Host(argv=prog_args))
        status = _run(interp, src, name, checked, sandbox)
        if profiler is not None:
            print(profiler.report(), file=sys.stderr)
        return status
    # No program: the REPL, which is itself a Kiln program (kiln/repl.kn).
    interp = Interpreter(out=_Echo(), profiler=profiler)
    try:
        interp.run(_read(REPL_PATH), REPL_PATH)
    except KilnExit as e:
        return e.code
    except KilnError as e:                    # a bug in the REPL itself
        print(e.render(), file=sys.stderr)
        return 1
    return 0


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv))
    except BrokenPipeError:                   # `kiln prog.kn | head`: stop quietly, like Unix tools
        sys.stderr.close()
        os._exit(0)
