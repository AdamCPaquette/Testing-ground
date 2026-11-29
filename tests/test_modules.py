"""Turn 9: import, module resolution and caching, cycles, checker support, slice/ord/chr."""
import os
import tempfile
import textwrap
import unittest
from kiln import Interpreter, run
from kiln.checker import check
from kiln.errors import KilnRuntimeError, KilnSyntaxError

ROOT = os.path.join(os.path.dirname(__file__), "..")


def project(files):
    """Write {name: source} into a temp dir; return the dir."""
    d = tempfile.mkdtemp()
    for name, src in files.items():
        path = os.path.join(d, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(textwrap.dedent(src))
    return d


def run_file(path):
    interp = Interpreter()
    with open(path) as f:
        value = interp.run(f.read(), path)
    return value, interp.output


class TestImport(unittest.TestCase):
    def test_exports_and_private_names(self):
        d = project({"lib.kn": "let _hidden = 1\nlet shown = _hidden + 1\nlet f = fn() -> _hidden\n",
                     "main.kn": 'let m = import "lib"\n[keys(m), m.shown, m.f()]\n'})
        self.assertEqual(run_file(os.path.join(d, "main.kn"))[0], [["shown", "f"], 2, 1])

    def test_relative_to_importing_file_and_runs_once(self):
        d = project({"pkg/a.kn": 'print("a runs")\nlet b = import "b"\nlet v = b.v + 1\n',
                     "pkg/b.kn": 'print("b runs")\nlet v = 10\n',
                     "main.kn": 'let %{v} = import "pkg/a"\nlet again = import "pkg/b.kn"\n[v, again.v]\n'})
        value, out = run_file(os.path.join(d, "main.kn"))
        self.assertEqual(value, [11, 10])
        self.assertEqual(out, ["a runs", "b runs"])

    def test_modules_do_not_see_importer_globals(self):
        d = project({"lib.kn": "let peek = fn() -> secret\n",
                     "main.kn": 'let secret = 1\nlet m = import "lib"\nm.peek()\n'})
        with self.assertRaisesRegex(KilnRuntimeError, "undefined name 'secret'"):
            run_file(os.path.join(d, "main.kn"))

    def test_strict_pattern_catches_misspelt_import(self):
        d = project({"lib.kn": "let area = 1\n", "main.kn": 'let %{aera} = import "lib"\n'})
        with self.assertRaisesRegex(KilnRuntimeError, 'map has no key "aera"'):
            run_file(os.path.join(d, "main.kn"))

    def test_missing_module(self):
        with self.assertRaisesRegex(KilnRuntimeError, 'cannot find module "nope"'):
            run('import "nope"')

    def test_import_needs_literal_path(self):
        with self.assertRaisesRegex(KilnSyntaxError, "plain string path"):
            run('let p = "x"; import p')

    def test_cycle_is_reported_with_the_chain(self):
        d = project({"a.kn": 'let b = import "b"\n', "b.kn": 'let a = import "a"\n'})
        with self.assertRaisesRegex(KilnRuntimeError, r"import cycle: .*a\.kn -> .*b\.kn -> .*a\.kn"):
            run_file(os.path.join(d, "a.kn"))

    def test_error_in_module_has_import_frame(self):
        d = project({"bad.kn": "let x = 1 / 0\n", "main.kn": '\nimport "bad"\n'})
        with self.assertRaises(KilnRuntimeError) as cm:
            run_file(os.path.join(d, "main.kn"))
        e = cm.exception
        self.assertTrue(e.pos.file.endswith("bad.kn"))
        self.assertEqual(e.trace[-1].name, 'import "bad"')
        self.assertIn("main.kn:2:1", e.render())

    def test_stdlib_fallback(self):
        self.assertEqual(run('let %{parse} = import "json"; parse("[1]")')[0], [1])

    def test_multi_file_example_runs(self):
        _, out = run_file(os.path.join(ROOT, "examples", "modules", "main.kn"))
        self.assertEqual(out[0], "circle: area 7, perimeter 9")
        self.assertIn('largest first: ["rect","circle","square"]', out)


class TestCheckerModules(unittest.TestCase):
    def diags(self, files, main="main.kn"):
        d = project(files)
        path = os.path.join(d, main)
        with open(path) as f:
            return [(x.severity, x.msg) for x in check(f.read(), path)]

    def test_unknown_export_with_suggestion(self):
        got = self.diags({"lib.kn": "let area = fn(s) -> s\n",
                          "main.kn": 'let %{aera} = import "lib"\nlet m = import "lib"\nm.arae\n'})
        self.assertIn(("error", "module \"lib\" has no export 'aera' (did you mean 'area'?)"), got)
        self.assertIn(("error", "module 'm' has no export 'arae' (did you mean 'area'?)"), got)

    def test_private_names_are_not_exports(self):
        got = self.diags({"lib.kn": "let _x = 1\n", "main.kn": 'let m = import "lib"\nm._x\n'})
        self.assertEqual(got, [("error", "module 'm' has no export '_x'")])

    def test_arity_of_imported_functions(self):
        got = self.diags({"lib.kn": "let f = fn(a, b) -> a\n",
                          "main.kn": 'let %{f} = import "lib"\nlet m = import "lib"\nf(1)\nm.f(1, 2, 3)\n'})
        self.assertIn(("error", "f() takes 2 args, got 1"), got)
        self.assertIn(("error", "m.f() takes 2 args, got 3"), got)

    def test_missing_module(self):
        self.assertEqual(self.diags({"main.kn": 'import "ghost"\n'}),
                         [("error", 'cannot find module "ghost"')])

    def test_clean_import_has_no_findings(self):
        self.assertEqual(self.diags({"lib.kn": "let f = fn(a) -> a\n",
                                     "main.kn": 'let m = import "lib"\nm.f(1)\nlet %{f} = import "lib"\nf(2)\n'}), [])

    def test_cyclic_modules_do_not_hang_the_checker(self):
        self.assertEqual(self.diags({"a.kn": 'let b = import "b"\nlet x = 1\n',
                                     "b.kn": 'let a = import "a"\nlet y = a.x\n'}, main="b.kn"), [])


class TestNewBuiltins(unittest.TestCase):
    def test_slice(self):
        self.assertEqual(run('[slice([1, 2, 3, 4], 1, 3), slice("kiln", 2), slice("kiln", -2)]')[0],
                         [[2, 3], "ln", "ln"])
        with self.assertRaisesRegex(KilnRuntimeError, "slice\\(\\) expects a list or string"):
            run("slice(5, 0)")

    def test_ord_chr(self):
        self.assertEqual(run('[ord("A"), chr(9731)]')[0], [65, "☃"])
        with self.assertRaisesRegex(KilnRuntimeError, "one character"):
            run('ord("ab")')
        with self.assertRaisesRegex(KilnRuntimeError, "code point"):
            run("chr(-1)")

    def test_builtin_arity_message_is_kiln_flavoured(self):
        with self.assertRaisesRegex(KilnRuntimeError, r"^line 1: index_of\(\) takes 2 args, got 3$"):
            run('index_of("a", "b", 1)')


class TestEscapes(unittest.TestCase):
    def test_new_escapes(self):
        self.assertEqual(run('"\\r\\0"')[0], "\r\0")
        self.assertEqual(run('str(["\\r"])')[0], '["\\r"]')

    def test_unknown_escape_is_a_syntax_error(self):
        with self.assertRaisesRegex(KilnSyntaxError, "unknown escape '\\\\q'"):
            run('"a\\qb"')


if __name__ == "__main__":
    unittest.main()
