"""Turn 31: the builtins are documented (kiln/builtins.kn), and none of them
crash the interpreter, whatever they are passed."""
import io
import itertools
import os
import re
import unittest
from kiln import Interpreter
from kiln.errors import KilnError
from kiln.host import Host, KilnExit
from kiln.interpreter import KilnRuntimeError

ROOT = os.path.join(os.path.dirname(__file__), "..")


def _read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


def python_builtins():
    prelude = set(re.findall(r"^let (\w+) = ", _read("kiln/prelude.kn"), re.M))
    it = Interpreter()
    return {k for k in it.builtins.vars if k not in prelude and not k.startswith("_")}


class TestDocumented(unittest.TestCase):
    def test_every_builtin_is_in_builtins_kn(self):
        listed = re.findall(r"^let (\w+) = (\w+)  # \(", _read("kiln/builtins.kn"), re.M)
        self.assertTrue(all(a == b for a, b in listed), "each line re-binds a builtin to itself")
        names = {a for a, _ in listed}
        self.assertEqual(python_builtins() - names, set(), "undocumented builtins: add them to kiln/builtins.kn")
        self.assertEqual(names - python_builtins(), set(), "kiln/builtins.kn lists names that aren't builtins")

    def test_the_reference_groups_siblings(self):
        page = _read("docs/api.md")
        self.assertIn("## The builtins", page)
        self.assertIn("#### `upper(s)` · `lower(s)`", page)
        self.assertIn("#### `slice(xs, start, end?)`", page)
        self.assertIn("| `builtins` | 61 | 61 |", page)


# Every value shape that tends to break things: nil, bools, zero and negative
# numbers, a float, a huge int, infinity, empty and non-empty strings, lists and maps.
VALUES = [None, True, 0, -1, 2.5, 10 ** 30, float("inf"), "", "ab", [], [1, "a"], {}, {"a": 1}]
# Builtins that would block, write files, print to the real terminal, or exit.
SKIP = {"exit", "print", "eprint", "read_line", "read_stdin", "write_file", "append_file", "test"}


def _fresh(v):
    return list(v) if isinstance(v, list) else dict(v) if isinstance(v, dict) else v


class TestFuzz(unittest.TestCase):
    def test_no_builtin_raises_a_python_error(self):
        # Every builtin with 0, 1 and 2 arguments drawn from VALUES (and every
        # 7th 3-argument combination): each call returns or raises a Kiln
        # error. Before turn 31 this found push("s", 1), pop([]), floor(inf),
        # sin(inf), range(10 ** 30) and repeat("", 10 ** 30) crashing.
        it = Interpreter(host=Host(stdin=io.StringIO(""), stderr=io.StringIO()))
        crashes = {}
        for name in sorted(python_builtins() - SKIP):
            b = it.builtins.vars[name]
            for n in range(4):
                for i, args in enumerate(itertools.product(VALUES, repeat=n)):
                    if n == 3 and i % 7:
                        continue
                    try:
                        it.call(b, [_fresh(a) for a in args], None)
                    except (KilnError, KilnExit):
                        pass
                    except Exception as e:      # noqa: BLE001 - that's the point
                        crashes.setdefault(name, f"{name}{tuple(args)!r}: {type(e).__name__}: {e}")
        self.assertEqual(crashes, {})

    def test_the_crashes_it_found_are_kiln_errors_now(self):
        cases = {
            'push("s", 1)': "push() expects a list",
            "pop([])": "pop() of an empty list",
            "pop(%{})": "pop() expects a list",
            # Turn 32: inf can't be made in Kiln any more, so these now stop at
            # the multiplication. (The fuzz above still passes inf from Python.)
            "floor(1e308 * 10)": "1e+308 * 10 is too large for a float",
            "sin(1e308 * 10)": "1e+308 * 10 is too large for a float",
            "range(10 ** 30)": "range(): number too large",
        }
        for src, msg in cases.items():
            with self.assertRaisesRegex(KilnRuntimeError, re.escape(msg), msg=src):
                Interpreter().run(src)
        self.assertEqual(Interpreter().run("try(pop, []).err"), "pop() of an empty list")


if __name__ == "__main__":
    unittest.main()
