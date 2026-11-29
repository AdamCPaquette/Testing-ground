"""Turn 7: error/try/assert builtins and the Kiln test runner."""
import os
import tempfile
import unittest
from kiln import run
from kiln import testing
from kiln.errors import KilnRuntimeError

HERE = os.path.dirname(__file__)


def val(src):
    return run(src)[0]


class TestKilnSuites(unittest.TestCase):
    def test_every_kiln_written_test_passes(self):
        files = testing.find_test_files([os.path.join(HERE, "kiln")])
        self.assertGreaterEqual(len(files), 2)
        for path in files:
            for r in testing.run_file(path):
                with self.subTest(file=os.path.basename(path), test=r.name):
                    self.assertTrue(r.ok, r.report)


class TestErrorBuiltins(unittest.TestCase):
    def test_error_raises_with_value(self):
        with self.assertRaisesRegex(KilnRuntimeError, "boom"):
            val('error("boom")')
        with self.assertRaises(KilnRuntimeError) as cm:
            val("error(%{code: 7})")
        self.assertEqual(cm.exception.value, {"code": 7})
        self.assertEqual(cm.exception.msg, "%{code: 7}")

    def test_try_shape(self):
        self.assertEqual(val("try(fn() -> 5)"), {"ok": 5})
        r = val("\n\ntry(fn() -> nope)")
        self.assertEqual((r["err"], r["line"], r["file"]), ("undefined name 'nope'", 3, "<input>"))

    def test_try_does_not_swallow_return(self):
        self.assertEqual(val("let f = fn() { try(fn() -> 1); return 2; 3 }; f()"), 2)


class TestRunner(unittest.TestCase):
    def write(self, src):
        d = tempfile.mkdtemp()
        path = os.path.join(d, "sample_test.kn")
        with open(path, "w") as f:
            f.write(src)
        return d, path

    def test_reports_pass_fail_and_output(self):
        d, path = self.write('test("good", fn() -> assert(true))\n'
                             'test("bad", fn() { print("debug!"); assert_eq(1, 2) })\n')
        results = testing.run_file(path)
        self.assertEqual([(r.name, r.ok) for r in results], [("good", True), ("bad", False)])
        self.assertEqual(results[1].output, ["debug!"])
        self.assertIn("expected 2, got 1", results[1].report)
        self.assertIn("sample_test.kn:2:", results[1].report)
        lines = []
        self.assertEqual(testing.main([d], out=lines.append), 1)
        self.assertEqual(lines[-1], "\n1 passed, 1 failed")

    def test_load_error_is_one_failure(self):
        _, path = self.write("let = 1")
        [r] = testing.run_file(path)
        self.assertEqual((r.name, r.ok), ("<load>", False))
        self.assertIn("syntax error", r.report)

    def test_tests_run_in_order_sharing_file_state(self):
        d, _ = self.write('let n = [0]\n'
                          'test("a", fn() { n[0] = n[0] + 1; assert_eq(n[0], 1) })\n'
                          'test("b", fn() -> assert_eq(n[0], 1))\n')
        self.assertEqual(testing.main([d], out=lambda s: None), 0)

    def test_test_requires_a_function(self):
        with self.assertRaisesRegex(KilnRuntimeError, "expected a function"):
            val('test("x", 5)')


if __name__ == "__main__":
    unittest.main()
