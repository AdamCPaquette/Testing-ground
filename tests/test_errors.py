"""Turn 5: positions, rendered errors, call stacks, stack overflow, hints."""
import unittest
from kiln import Interpreter, run
from kiln.errors import KilnError, KilnRuntimeError, KilnSyntaxError, Pos
from kiln import lexer


def err(src, file="t.kn"):
    try:
        Interpreter().run(src, file)
    except KilnError as e:
        return e
    raise AssertionError("expected an error")


class TestPositions(unittest.TestCase):
    def test_pos_is_an_int_line(self):
        p = Pos(3, 4, "f.kn")
        self.assertEqual(p, 3)
        self.assertEqual(f"{p}", "3")
        self.assertEqual(p.where(), "f.kn:3:5")

    def test_tokens_know_columns(self):
        toks = lexer.tokenize("let x =\n  42", "c.kn")
        num = [t for t in toks if t.kind == "NUM"][0]
        self.assertEqual((int(num.line), num.line.col, num.line.file), (2, 2, "c.kn"))

    def test_column_after_multiline_string(self):
        toks = lexer.tokenize('"a\nbc" + z')
        z = [t for t in toks if t.value == "z"][0]
        self.assertEqual((int(z.line), z.line.col), (2, 6))


class TestCompatibility(unittest.TestCase):
    def test_old_imports_and_str_form(self):
        from kiln.interpreter import KilnRuntimeError as A
        from kiln.lexer import KilnSyntaxError as B
        self.assertIs(A, KilnRuntimeError)
        self.assertIs(B, KilnSyntaxError)
        self.assertEqual(str(err("1 / 0")), "line 1: division by zero")


class TestRendering(unittest.TestCase):
    def test_snippet_and_caret(self):
        text = err("let a = 1\nlet b = a / 0").render()
        self.assertIn("--> t.kn:2:11", text)
        self.assertIn("2 | let b = a / 0", text)
        caret = [l for l in text.splitlines() if l.strip().endswith("^")][0]
        self.assertEqual(caret.index("^"), text.splitlines()[3].index("/"))

    def test_syntax_errors_render(self):
        e = err('let s = "open')
        self.assertIsInstance(e, KilnSyntaxError)
        self.assertTrue(e.render().startswith("syntax error: unterminated string"))
        self.assertIn("t.kn:1:9", e.render())

    def test_call_stack_crosses_prelude(self):
        e = err("let inv = fn(x) -> 1 / x\nlet f = fn(xs) -> xs |> map(inv)\nf([1, 0])")
        self.assertEqual([f.name for f in e.trace], ["inv", "map", "f"])
        self.assertEqual(e.trace[0].pos.file, "<prelude>")
        self.assertIn("in map, called at t.kn:2:", e.render())

    def test_errors_without_position_point_at_call_site(self):
        e = err("let f = fn(a, b) -> a\n\nf(1)")
        self.assertEqual(int(e.pos), 3)
        self.assertIn("takes 2 args", e.msg)
        e = err('len(5)')
        self.assertEqual(e.pos.col, 3)

    def test_error_inside_earlier_source_quotes_that_source(self):
        interp = Interpreter()
        interp.run("let boom = fn() -> nope", "<repl:1>")
        with self.assertRaises(KilnError) as cm:
            interp.run("boom()", "<repl:2>")
        text = cm.exception.render()
        self.assertIn("<repl:1>:1:20", text)
        self.assertIn("in boom, called at <repl:2>:1:5", text)


class TestStackOverflow(unittest.TestCase):
    def test_runaway_recursion_is_a_kiln_error(self):
        e = err("let down = fn(n) -> down(n + 1)\ndown(0)")
        self.assertIn("stack overflow", e.msg)
        self.assertIn("(x", e.render())          # repeated frames are collapsed
        self.assertLess(len(e.render().splitlines()), 20)

    def test_deep_but_finite_recursion_works(self):
        src = "let deep = fn(n) -> if n == 0 { 0 } else { 1 + deep(n - 1) }\ndeep(1990)"
        self.assertEqual(run(src)[0], 1990)

    def test_interpreter_usable_after_overflow(self):
        interp = Interpreter()
        with self.assertRaises(KilnRuntimeError):
            interp.run("let f = fn() -> f()\nf()")
        self.assertEqual(interp.run("1 + 1"), 2)


class TestFriendlierMessages(unittest.TestCase):
    def test_did_you_mean(self):
        self.assertIn("did you mean 'total'", err("let total = 1\ntotl + 1").msg)
        self.assertIn("did you mean 'filter'", err("filtr([1], fn(x) -> x)").msg)
        self.assertNotIn("did you mean", err("zzzzqqq").msg)

    def test_index_messages(self):
        self.assertEqual(err("[1, 2][2]").msg, "index 2 out of range for list of length 2")
        self.assertEqual(err("5[0]").msg, "cannot index number 5 with 0")
        self.assertEqual(err("let x = 5; x[0] = 1").msg, "cannot set index 0 on number 5")
        self.assertEqual(run("[1, 2, 3][-1]")[0], 3)

    def test_operator_message_quotes_strings(self):
        self.assertEqual(err('"a" + 1').msg, "cannot apply '+' to string \"a\" and number 1")

    def test_negation_has_position(self):
        self.assertEqual(int(err('\n-"x"').pos), 2)


if __name__ == "__main__":
    unittest.main()
