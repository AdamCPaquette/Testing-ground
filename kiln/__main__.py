"""`python -m kiln file.kn` runs a file; no args starts a REPL."""
import sys
from .interpreter import Interpreter, show, KilnRuntimeError
from .lexer import KilnSyntaxError


class _Echo(list):
    def append(self, line):
        print(line)


def main(argv):
    interp = Interpreter(out=_Echo())
    if len(argv) > 1:
        with open(argv[1]) as f:
            try:
                interp.run(f.read())
            except (KilnSyntaxError, KilnRuntimeError) as e:
                print(f"error: {e}", file=sys.stderr)
                return 1
        return 0
    print("kiln repl — ctrl-d to exit")
    while True:
        try:
            src = input("kn> ")
        except EOFError:
            print()
            return 0
        try:
            v = interp.run(src)
            if v is not None:
                print(show(v))
        except (KilnSyntaxError, KilnRuntimeError) as e:
            print(f"error: {e}")


if __name__ == "__main__":
    sys.exit(main(sys.argv))
