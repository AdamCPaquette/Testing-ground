"""The outside world, as Kiln programs see it: arguments, stdin, stderr, files, exit.

Every I/O builtin (and `now()`) goes through a `Host` object, never straight to `sys`, so
tests (and embedders) can hand an Interpreter a fake one:

    Interpreter(host=Host(stdin=io.StringIO("a\\nb\\n"), argv=["x"]))

The default Host is the real process: `sys.stdin`, `sys.stdout` (for
`read_line` prompts), `sys.stderr`, and files relative to the current
directory.
"""
import os
import sys
import time


class KilnExit(Exception):
    """Raised by `exit(code)`. Deliberately *not* a KilnError, so `try` can't
    swallow it; the CLI turns it into the process exit status."""
    def __init__(self, code):
        super().__init__(code)
        self.code = code


class Host:
    def __init__(self, stdin=None, stdout=None, stderr=None, argv=(), clock=None):
        self._stdin, self._stdout, self._stderr = stdin, stdout, stderr
        self.argv = list(argv)
        self.clock = time.perf_counter if clock is None else clock

    # Resolved lazily so a Host made at import time still follows sys.* if
    # it is redirected later (as unittest's output capture does).
    @property
    def stdin(self):
        return self._stdin if self._stdin is not None else sys.stdin

    @property
    def stdout(self):
        return self._stdout if self._stdout is not None else sys.stdout

    @property
    def stderr(self):
        return self._stderr if self._stderr is not None else sys.stderr

    def read_line(self, prompt=None):
        if prompt is not None:
            self.stdout.write(prompt)
            self.stdout.flush()
        line = self.stdin.readline()
        if line == "":
            return None                       # end of input
        return line[:-1] if line.endswith("\n") else line

    def read_all(self):
        return self.stdin.read()

    def error_line(self, text):
        self.stderr.write(text + "\n")
        self.stderr.flush()


def builtins(host, need, show, KilnRuntimeError, charge=lambda n, what: None):
    """The I/O builtins, bound to one Host. `need` is the interpreter's type checker."""

    def _fail(name, path, e):
        reason = e.strerror or str(e)
        raise KilnRuntimeError(f"{name}(): cannot {name.split('_')[0]} {show_path(path)}: {reason}") from None

    def show_path(path):
        return '"' + path + '"'

    def read_line(prompt=None):
        if prompt is not None:
            need("string", "read_line", prompt)
        return host.read_line(prompt)

    def read_file(path):
        need("string", "read_file", path)
        try:
            with open(path, encoding="utf-8") as f:
                return f.read()
        except (OSError, UnicodeDecodeError) as e:
            _fail("read_file", path, e)

    def _writer(name, mode):
        def write(path, text):
            need("string", name, path, text)
            try:
                with open(path, mode, encoding="utf-8") as f:
                    f.write(text)
            except OSError as e:
                _fail(name, path, e)
            return None
        return write

    def list_dir(path="."):
        need("string", "list_dir", path)
        try:
            return sorted(os.listdir(path))
        except OSError as e:
            raise KilnRuntimeError(f"list_dir(): cannot list {show_path(path)}: {e.strerror or e}") from None

    def make_dir(path):
        # Turn 40: with any missing parents; an existing directory is fine.
        need("string", "make_dir", path)
        try:
            os.makedirs(path, exist_ok=True)
        except OSError as e:
            raise KilnRuntimeError(f"make_dir(): cannot make {show_path(path)}: {e.strerror or e}") from None
        return None

    def is_dir(path):
        return os.path.isdir(need("string", "is_dir", path))

    def exists(path):
        return os.path.exists(need("string", "exists", path))

    def eprint(*args):
        line = " ".join(show(a) for a in args)
        charge(len(line), "eprint()")
        host.error_line(line)
        return None

    def exit_(code=0):
        if isinstance(code, bool) or not isinstance(code, int):
            raise KilnRuntimeError(f"exit() expects an integer status, got {show(code)}")
        raise KilnExit(code)

    return {
        "args": lambda: list(host.argv),
        "now": lambda: host.clock(),          # seconds, for timing (not a calendar date)
        "read_line": read_line,
        "read_stdin": lambda: host.read_all(),
        "read_file": read_file,
        "write_file": _writer("write_file", "w"),
        "append_file": _writer("append_file", "a"),
        "exists": exists,
        "is_dir": is_dir,
        "list_dir": list_dir,
        "make_dir": make_dir,
        "eprint": eprint,
        "exit": exit_,
    }
