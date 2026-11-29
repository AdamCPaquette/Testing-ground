"""Turn 14: I/O. args(), stdin, stderr, files and exit, all through kiln.host.Host."""
import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from unittest import mock
from kiln import Interpreter
from kiln.__main__ import main
from kiln.checker import check
from kiln.host import Host, KilnExit
from kiln.interpreter import KilnRuntimeError
from kiln.testing import run_file

ROOT = os.path.join(os.path.dirname(__file__), "..")


def with_host(src, stdin="", argv=()):
    out, err = io.StringIO(), io.StringIO()
    it = Interpreter(host=Host(stdin=io.StringIO(stdin), stdout=out, stderr=err, argv=argv))
    value = it.run(src)
    return value, it.output, out.getvalue(), err.getvalue()


def cli(*args, stdin=""):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err), mock.patch("sys.stdin", io.StringIO(stdin)):
        status = main(["kiln", *args])
    return status, out.getvalue(), err.getvalue()


class TestStdio(unittest.TestCase):
    def test_args(self):
        self.assertEqual(with_host("args()", argv=["a", "b"])[0], ["a", "b"])
        self.assertEqual(with_host("args()")[0], [])

    def test_read_line(self):
        value, _, prompts, _ = with_host('[read_line("> "), read_line(), read_line(), read_line()]',
                                         stdin="one\ntwo\r\nlast")
        self.assertEqual(value, ["one", "two\r", "last", None])   # nil at end of input
        self.assertEqual(prompts, "> ")

    def test_read_stdin(self):
        self.assertEqual(with_host("read_stdin() |> lines", stdin="a\nb\n")[0], ["a", "b"])

    def test_eprint_goes_to_stderr(self):
        _, printed, _, err = with_host('print("out"); eprint("bad", [1], nil)')
        self.assertEqual((printed, err), (["out"], "bad [1] nil\n"))

    def test_exit_is_not_catchable(self):
        with self.assertRaises(KilnExit) as cm:
            with_host("try(exit, 3)")
        self.assertEqual(cm.exception.code, 3)
        with self.assertRaisesRegex(KilnRuntimeError, "exit\\(\\) expects an integer"):
            with_host('exit("no")')


class TestFiles(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = lambda name: os.path.join(self.dir.name, name)

    def tearDown(self):
        self.dir.cleanup()

    def run_kiln(self, src):
        return with_host(src.replace("DIR", self.dir.name))[0]

    def test_write_read_append(self):
        src = 'write_file("DIR/a.txt", "x\\n"); append_file("DIR/a.txt", "é☃\\n"); read_file("DIR/a.txt")'
        self.assertEqual(self.run_kiln(src), "x\né☃\n")
        with open(self.path("a.txt"), encoding="utf-8") as f:
            self.assertEqual(f.read(), "x\né☃\n")

    def test_exists_is_dir_list_dir(self):
        os.mkdir(self.path("sub"))
        for name in ("b.kn", "a.kn"):
            open(self.path(name), "w").close()
        self.assertEqual(self.run_kiln('[exists("DIR/a.kn"), exists("DIR/zz"), is_dir("DIR/sub"), is_dir("DIR/a.kn")]'),
                         [True, False, True, False])
        self.assertEqual(self.run_kiln('list_dir("DIR")'), ["a.kn", "b.kn", "sub"])

    def test_make_dir_makes_parents_and_accepts_existing(self):
        self.assertIsNone(self.run_kiln('make_dir("DIR/x/y"); make_dir("DIR/x/y")'))
        self.assertTrue(os.path.isdir(self.path("x/y")))
        open(self.path("f"), "w").close()
        with self.assertRaisesRegex(KilnRuntimeError, 'make_dir\\(\\): cannot make ".*f/g"'):
            self.run_kiln('make_dir("DIR/f/g")')

    def test_errors_are_kiln_errors(self):
        with self.assertRaisesRegex(KilnRuntimeError, 'read_file\\(\\): cannot read ".*nope": No such file'):
            self.run_kiln('read_file("DIR/nope")')
        with self.assertRaisesRegex(KilnRuntimeError, "write_file\\(\\) expects a string"):
            self.run_kiln('write_file("DIR/x", 5)')
        with self.assertRaisesRegex(KilnRuntimeError, "list_dir\\(\\): cannot list"):
            self.run_kiln('list_dir("DIR/nope")')
        self.assertEqual(self.run_kiln('match try(read_file, "DIR/nope") { %{ok: _} -> "?", %{err} -> "caught" }'),
                         "caught")


class TestCommandLine(unittest.TestCase):
    def test_program_args_follow_the_program(self):
        self.assertEqual(cli("-e", "print(args())", "x", "--no-check")[1], '["x", "--no-check"]\n')
        self.assertEqual(cli("--no-check", "-e", "print(args())")[1], "[]\n")
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "p.kn")
            with open(path, "w") as f:
                f.write("print(args())\nexit(len(args()))\n")
            self.assertEqual(cli(path, "1", "2")[:2], (2, '["1", "2"]\n'))

    def test_exit_status_and_stdin(self):
        self.assertEqual(cli("-e", "exit(7)")[0], 7)
        self.assertEqual(cli("-e", "print(read_line())", stdin="hello\n")[1], "hello\n")

    def test_checker_knows_io_arity(self):
        self.assertEqual([d.msg for d in check("read_file()")], ["read_file() takes 1 arg, got 0"])
        # Errors only: since turn 15 the second exit() is (rightly) an unreachable-code warning.
        errors = [d for d in check('read_line(); read_line("> "); exit(); exit(1)') if d.severity == "error"]
        self.assertEqual(errors, [])


class TestExamples(unittest.TestCase):
    def test_wc(self):
        with tempfile.TemporaryDirectory() as d:
            a = os.path.join(d, "a.txt")
            with open(a, "w") as f:
                f.write("one two\nthree\n")
            status, out, err = cli(os.path.join(ROOT, "examples", "wc.kn"), a, a, os.path.join(d, "missing"))
        self.assertEqual(status, 1)
        rows = [line.split() for line in out.splitlines()]
        self.assertEqual(rows, [["2", "3", "14", a], ["2", "3", "14", a], ["4", "6", "28", "total"]])
        self.assertIn("wc: read_file(): cannot read", err)
        self.assertEqual(cli(os.path.join(ROOT, "examples", "wc.kn"), stdin="a b\nc\n")[1].split(), ["2", "3", "6"])

    def test_lisp_repl(self):
        session = '(define (sq x)\n  (* x x))\n(sq 12)\n(display "hi" (list 1 2))\n(car (quote ()))\n(+ 1 2) (+ 3 4)\n'
        status, out, err = cli(os.path.join(ROOT, "examples", "lisp", "repl.kn"), stdin=session)
        self.assertEqual(status, 0)
        results = [line for line in out.replace("lisp> ", "\n").replace("  ... ", "\n").splitlines() if line]
        self.assertEqual(results, ["144", "hi (1 2)", "3", "7"])
        self.assertEqual(err, "lisp: car of ()\n")


class TestRunnerIsHermetic(unittest.TestCase):
    def test_tests_see_empty_stdin_and_exit_is_a_failure(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "io_test.kn")
            with open(path, "w") as f:
                f.write('test("stdin is empty", fn() -> assert_eq(read_line(), nil))\n'
                        'test("exit fails the test", fn() -> exit(2))\n'
                        'test("later tests still run", fn() -> nil)\n')
            results = run_file(path)
        self.assertEqual([r.ok for r in results], [True, False, True])
        self.assertIn("called exit(2)", results[1].report)


if __name__ == "__main__":
    unittest.main()
