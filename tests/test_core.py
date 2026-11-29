import unittest
from kiln import run
from kiln.interpreter import KilnRuntimeError
from kiln.lexer import KilnSyntaxError


def val(src):
    return run(src)[0]


def out(src):
    return run(src)[1]


class TestCore(unittest.TestCase):
    def test_arithmetic(self):
        self.assertEqual(val("1 + 2 * 3"), 7)
        self.assertEqual(val("(1 + 2) * 3"), 9)
        self.assertEqual(val("10 / 2"), 5)
        self.assertEqual(val("7 / 2"), 3.5)
        self.assertEqual(val("-3 + 1_000"), 997)
        self.assertEqual(val("17 % 5"), 2)

    def test_strings_and_lists(self):
        self.assertEqual(val('"kil" + "n"'), "kiln")
        self.assertEqual(val("[1, 2] + [3]"), [1, 2, 3])
        self.assertEqual(val("let xs = [1, 2, 3]; xs[1] = 9; xs"), [1, 9, 3])
        self.assertEqual(val('len("hello")'), 5)

    def test_equality_is_typed(self):
        self.assertIs(val("1 == 1.0"), True)
        self.assertIs(val("1 == true"), False)
        self.assertIs(val('nil == false'), False)

    def test_blocks_are_expressions(self):
        self.assertEqual(val("let x = { let y = 2; y * 10 }; x"), 20)
        self.assertEqual(val("if 1 < 2 { \"yes\" } else { \"no\" }"), "yes")
        self.assertIsNone(val("if false { 1 }"))

    def test_else_if_chain(self):
        src = """
        let grade = fn(n) {
          if n >= 90 { "A" } else if n >= 80 { "B" } else { "C" }
        }
        [grade(95), grade(85), grade(10)]
        """
        self.assertEqual(val(src), ["A", "B", "C"])

    def test_closures(self):
        src = """
        let counter = fn() { let n = 0; fn() { n = n + 1; n } }
        let c = counter()
        c(); c(); c()
        """
        self.assertEqual(val(src), 3)

    def test_recursion_and_return(self):
        src = """
        let fib = fn(n) { if n < 2 { return n } fib(n - 1) + fib(n - 2) }
        fib(15)
        """
        self.assertEqual(val(src), 610)

    def test_arrow_functions(self):
        self.assertEqual(val("let double = fn(x) -> x * 2; double(21)"), 42)

    def test_while_loop(self):
        src = "let i = 0; let s = 0; while i < 5 { s = s + i; i = i + 1 }; s"
        self.assertEqual(val(src), 10)

    def test_print(self):
        self.assertEqual(out('print("a", 1, 2.0, [1, "b"], nil, true)'),
                         ['a 1 2.0 [1, "b"] nil true'])

    def test_short_circuit(self):
        self.assertEqual(val("nil or 5"), 5)
        self.assertEqual(val("false and undefined_thing"), False)

    def test_errors(self):
        with self.assertRaises(KilnRuntimeError):
            val("nope")
        with self.assertRaises(KilnRuntimeError):
            val("1 / 0")
        with self.assertRaises(KilnRuntimeError):
            val("x = 3")
        with self.assertRaises(KilnSyntaxError):
            val("let = 4")
        with self.assertRaises(KilnSyntaxError):
            val('"unterminated')


if __name__ == "__main__":
    unittest.main()
