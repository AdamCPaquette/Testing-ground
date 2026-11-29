"""Command line entry point.

    python -m kiln file.kn a b  run a file (after `kiln check` finds no errors);
                                args() is ["a", "b"]
    python -m kiln -e 'code' a  run a snippet (likewise)
    ... --no-check              skip that check
    ... --profile               then print time per Kiln function (stderr)
    python -m kiln test [paths] run *_test.kn files (default: tests/)
    python -m kiln check [paths] find mistakes without running (default: .)
    python -m kiln              start a REPL
"""
import sys
from .interpreter import Interpreter, show
from .errors import KilnError
from .host import Host, KilnExit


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
    if len(argv) > 1 and argv[1] == "check":
        from .checker import main as run_check
        return run_check(argv[2:])
    # Flags come first; everything after the program is the program's args().
    rest, checked, profiler = argv[1:], True, None
    while rest and rest[0] in ("--no-check", "--profile"):
        flag = rest.pop(0)
        if flag == "--no-check":
            checked = False
        else:
            from .profiler import Profiler
            profiler = Profiler()
    if rest:
        if rest[0] == "-e" and len(rest) > 1:
            src, name, prog_args = rest[1], "<-e>", rest[2:]
        else:
            with open(rest[0]) as f:
                src, name, prog_args = f.read(), rest[0], rest[1:]
        interp = Interpreter(out=_Echo(), profiler=profiler, host=Host(argv=prog_args))
        status = _run(interp, src, name, checked)
        if profiler is not None:
            print(profiler.report(), file=sys.stderr)
        return status
    interp = Interpreter(out=_Echo(), profiler=profiler)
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
        except KilnExit as e:
            return e.code
        except KilnError as e:
            print(e.render())


if __name__ == "__main__":
    sys.exit(main(sys.argv))
