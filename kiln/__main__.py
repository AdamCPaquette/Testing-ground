"""Command line entry point.

    python -m kiln file.kn      run a file (after `kiln check` finds no errors)
    python -m kiln -e 'code'    run a snippet (likewise)
    ... --no-check              skip that check
    ... --profile               then print time per Kiln function (stderr)
    python -m kiln test [paths] run *_test.kn files (default: tests/)
    python -m kiln check [paths] find mistakes without running (default: .)
    python -m kiln              start a REPL
"""
import sys
from .interpreter import Interpreter, show
from .errors import KilnError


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


def _run(interp, src, name, checked=True):
    if checked:
        status = _check_first(src, name)
        if status is not None:
            return status
    try:
        interp.run(src, name)
    except KilnError as e:
        print(e.render(), file=sys.stderr)
        return 1
    return 0


def main(argv):
    if len(argv) > 1 and argv[1] == "test":
        from .testing import main as run_tests
        return run_tests(argv[2:])
    if len(argv) > 1 and argv[1] == "check":
        from .checker import main as run_check
        return run_check(argv[2:])
    checked = "--no-check" not in argv
    profiler = None
    if "--profile" in argv:
        from .profiler import Profiler
        profiler = Profiler()
    argv = [a for a in argv if a not in ("--no-check", "--profile")]
    interp = Interpreter(out=_Echo(), profiler=profiler)
    if len(argv) > 1:
        if len(argv) > 2 and argv[1] == "-e":
            src, name = argv[2], "<-e>"
        else:
            with open(argv[1]) as f:
                src, name = f.read(), argv[1]
        status = _run(interp, src, name, checked)
        if profiler is not None:
            print(profiler.report(), file=sys.stderr)
        return status
    print("kiln repl — ctrl-d to exit")
    n = 0
    while True:
        try:
            src = input("kn> ")
        except EOFError:
            print()
            return 0
        n += 1
        try:
            # Each entry gets its own source name, so errors inside functions
            # defined on earlier lines still quote the right text.
            v = interp.run(src, f"<repl:{n}>")
            if v is not None:
                print(show(v))
        except KilnError as e:
            print(e.render())


if __name__ == "__main__":
    sys.exit(main(sys.argv))
