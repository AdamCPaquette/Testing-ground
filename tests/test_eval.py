"""Turn 16: context() / eval(), repr(), now(), and the REPL rewritten in Kiln."""
import io
import os
import re
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from unittest import mock
from kiln import run, Interpreter
from kiln.__main__ import main
from kiln.checker import check
from kiln.host import Host
from kiln.interpreter import KilnRuntimeError
from kiln.lexer import KilnSyntaxError


def val(src):
    return run(src)[0]


class TestEval(unittest.TestCase):
    def test_eval_returns_the_last_value(self):
        self.assertEqual(val('let c = context(); [eval(c, "1 + 2"), eval(c, ""), eval(c, "nil")]'), [3, None, None])

    def test_definitions_persist_within_a_context(self):
        self.assertEqual(val('let c = context(); eval(c, "let x = 20"); eval(c, "x = x + 1"); eval(c, "x * 2")'), 42)

    def test_contexts_are_isolated_from_each_other_and_the_caller(self):
        src = '''
        let secret = 1
        let a = context()
        let b = context()
        eval(a, "let x = 1")
        [try(eval, b, "x").err, try(eval, a, "secret").err, eval(a, "x")]
        '''
        self.assertEqual(val(src), ["undefined name 'x'", "undefined name 'secret'", 1])

    def test_contexts_see_builtins_prelude_and_modules(self):
        self.assertEqual(val('eval(context(), "[1, 2] |> map(fn(n) -> n * 10) |> sum")'), 30)
        self.assertEqual(val('eval(context(), "let j = import \\"json\\"; j.stringify([1])")'), "[1]")

    def test_functions_cross_the_boundary(self):
        src = 'let c = context(); let f = eval(c, "let k = 3; fn(x) -> x * k"); eval(c, "k = 4"); f(10)'
        self.assertEqual(val(src), 40)
        self.assertEqual(val('let c = context(); eval(c, "let g = fn(h) -> h(1)"); eval(c, "g")(fn(n) -> n + 1)'), 2)

    def test_top_level_return_ends_only_that_source(self):
        self.assertEqual(val('let c = context(); [eval(c, "return 5; 6"), 7]'), [5, 7])
        with self.assertRaisesRegex(KilnRuntimeError, "'break' outside of a loop"):
            val('eval(context(), "break")')

    def test_argument_checks(self):
        with self.assertRaisesRegex(KilnRuntimeError, "eval\\(\\) expects a context"):
            val('eval(%{}, "1")')
        with self.assertRaisesRegex(KilnRuntimeError, "eval\\(\\) expects a string"):
            val("eval(context(), 5)")
        self.assertEqual([d.msg for d in check("eval(context())")], ["eval() takes 2 to 3 args, got 1"])

    def test_context_is_its_own_type(self):
        self.assertEqual(val("let c = context(); [type(c), str(c), c == c, c == context()]"),
                         ["context", "<context>", True, False])


class TestEvalErrors(unittest.TestCase):
    def test_runtime_errors_point_into_the_evaluated_source(self):
        r = val('try(eval, context(), "let f = fn() -> nope\\nf()", "<cell>")')
        self.assertEqual((r["err"], r["kind"], r["file"], r["line"]), ("undefined name 'nope'", "runtime", "<cell>", 1))
        self.assertIn("<cell>:1:17", r["report"])
        self.assertIn("1 | let f = fn() -> nope", r["report"])
        self.assertIn("in f, called at <cell>:2:2", r["report"])

    def test_syntax_errors_are_catchable(self):
        r = val('try(eval, context(), "let = 1")')
        self.assertEqual((r["kind"], r["incomplete"]), ("syntax", False))
        self.assertTrue(r["report"].startswith("syntax error:"))
        with self.assertRaises(KilnSyntaxError):           # uncaught, it's still a syntax error
            val('eval(context(), "let = 1")')

    def test_incomplete_input_is_detected(self):
        cases = {
            "1 +": True, "fn(x) {": True, "[1, 2": True, "%{a: 1,": True, "match x {": True,
            '"unterminated': True, '"hole {1 + ': True, "if x { 1 } else": True,
            "1 )": False, "let = 2": False, "}": False, "1 + 2": None,
        }
        for src, want in cases.items():
            interp = Interpreter()
            interp.globals.define("src", src)
            r = interp.run("try(eval, context(), src)")
            got = r.get("incomplete") if "err" in r else None
            self.assertEqual(got, want, src)

    def test_end_of_input_wording(self):
        with self.assertRaisesRegex(KilnSyntaxError, "unexpected end of input"):
            val("1 +")
        with self.assertRaisesRegex(KilnSyntaxError, "expected '\\)', got end of input"):
            val("f(1")


class TestReprAndNow(unittest.TestCase):
    def test_repr(self):
        self.assertEqual(val('[repr("a\\"b"), repr(1), repr([nil, "x"]), repr(%{k: "v"})]'),
                         ['"a\\"b"', "1", '[nil, "x"]', '%{k: "v"}'])

    def test_now_uses_the_host_clock(self):
        ticks = iter([10.0, 10.25])
        it = Interpreter(host=Host(clock=lambda: next(ticks)))
        self.assertEqual(it.run("let a = now(); now() - a"), 0.25)


def repl(session):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err), mock.patch("sys.stdin", io.StringIO(session)):
        status = main(["kiln"])
    return status, out.getvalue(), err.getvalue()


def outputs(text):
    """The REPL's output with prompts turned into line breaks, minus the banner."""
    lines = text.replace("kn> ", "\n").replace("... ", "\n").splitlines()
    return [l for l in lines if l and not l.startswith("kiln repl")]


class TestKilnRepl(unittest.TestCase):
    def test_values_errors_and_multiline_input(self):
        session = 'let sq = fn(x) {\n  x * x\n}\nsq(12)\n"s"\nnil\n[1,\n2]\n'
        status, out, err = repl(session)
        self.assertEqual((status, err), (0, ""))
        self.assertEqual(outputs(out), ["<fn sq>", "144", '"s"', "[1, 2]"])

    def test_errors_quote_earlier_entries(self):
        _, out, _ = repl("let boom = fn() -> nope\nboom()\n")
        self.assertIn("--> <repl:1>:1:20", out)
        self.assertIn("in boom, called at <repl:2>:1:5", out)

    def test_incomplete_then_blank_line_shows_the_error(self):
        _, out, _ = repl("1 +\n\n2\n")
        self.assertIn("syntax error: unexpected end of input", out)
        self.assertEqual(outputs(out)[-1], "2")

    def test_user_code_cannot_see_the_repls_names(self):
        _, out, _ = repl("session\n")
        self.assertIn("undefined name 'session'", out)

    def test_commands(self):
        with tempfile.TemporaryDirectory() as d:
            lib = os.path.join(d, "lib.kn")
            with open(lib, "w") as f:
                f.write("let triple = fn(n) -> n * 3\n")
            session = f"let a = 1\n:reset\na\n:load {lib}\ntriple(5)\n:time 2 + 2\n:nope\n:help\n:quit\nprint(\"never\")\n"
            status, out, _ = repl(session)
        self.assertEqual(status, 0)
        self.assertIn("(fresh session)", out)
        self.assertIn("undefined name 'a'", out)
        self.assertIn("15", outputs(out))
        self.assertTrue(re.search(r"\n?4\n\([0-9.]+ ms\)", out.replace("kn> ", "\n")))
        self.assertIn("unknown command :nope (try :help)", out)
        self.assertIn(":load <file>", out)
        self.assertNotIn("never", out)

    def test_exit_from_user_code_sets_the_status(self):
        self.assertEqual(repl("exit(4)\n")[0], 4)

    def test_the_repl_itself_checks_clean(self):
        path = os.path.join(os.path.dirname(__file__), "..", "kiln", "repl.kn")
        with open(path) as f:
            self.assertEqual([d.render() for d in check(f.read(), path)], [])


if __name__ == "__main__":
    unittest.main()
