"""Turn 29: kiln doc, an API reference generator written in Kiln (kiln/doc.kn)."""
import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from kiln.__main__ import main

ROOT = os.path.join(os.path.dirname(__file__), "..")
MODULES = ["kiln/builtins.kn", "kiln/prelude.kn", "kiln/lib/json.kn", "kiln/lib/random.kn", "kiln/lib/prop.kn", "kiln/lib/draw.kn"]

SAMPLE = '''# sample: a module for testing kiln doc.
#
#   let s = import "sample"
#   s.double(2)    # -> 4

let json = import "json"
let _hidden = fn() -> 1

# -- turn 9: arithmetic --------------------------------------------------------

# Twice `x`.
let double = fn(x) -> x * 2
let halve = fn([a, b], %{c}) -> a / 2

# The answer.
let ANSWER = 42
'''


def cli(*args):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        status = main(["kiln", "doc", *args])
    return status, out.getvalue(), err.getvalue()


class TestDoc(unittest.TestCase):
    def test_docs_api_is_up_to_date(self):
        cwd = os.getcwd()
        os.chdir(ROOT)
        try:
            status, out, err = cli(*MODULES, "--check", "docs/api.md")
        finally:
            os.chdir(cwd)
        self.assertEqual(status, 0, err + "\n(re-run: python -m kiln doc " + " ".join(MODULES) + " -o docs/api.md)")
        self.assertIn("draw 40/40", out)

    def test_a_module_page(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "sample.kn")
            with open(path, "w") as f:
                f.write(SAMPLE)
            status, out, err = cli(path)
        self.assertEqual((status, err), (0, ""))
        self.assertIn("| `sample` | 3 | 2 |", out)
        self.assertIn("## `sample`\n\nsample: a module for testing kiln doc.\n\n```kiln\nlet s = import \"sample\"\n", out)
        self.assertIn("### Arithmetic\n", out)                  # "turn 9:" is history, not API
        self.assertIn("#### `sample.double(x)`\n\nTwice `x`.", out)
        self.assertIn("#### `sample.halve([a, b], %{c})`\n\n*Undocumented.*", out)
        self.assertIn("#### `sample.ANSWER`\n\nThe answer.\n\n*number 42.*", out)
        self.assertNotIn("_hidden", out)
        self.assertNotIn("sample.json", out)                    # a re-exported module isn't API

    def test_write_check_and_usage(self):
        with tempfile.TemporaryDirectory() as d:
            path, md = os.path.join(d, "sample.kn"), os.path.join(d, "api.md")
            with open(path, "w") as f:
                f.write(SAMPLE)
            self.assertEqual(cli(path, "--check", md)[0], 1)      # missing
            self.assertIn("documented: sample 2/3", cli(path, "-o", md)[1])
            self.assertEqual(cli(path, "--check", md)[0], 0)
            with open(path, "a") as f:
                f.write("# Thrice.\nlet triple = fn(x) -> x * 3\n")
            status, _, err = cli(path, "--check", md)
            self.assertEqual(status, 1)
            self.assertIn("out of date", err)
        self.assertEqual(cli()[0], 2)



DOCTESTS = '''# demo: doctests.
#
#   demo.double(21)              # -> 42
#   let x = demo.double(2)
#   x + 1                        # -> 5
#   demo.double(1)               # -> 3
#
#   this block has no arrow, so it never runs
#
#   demo.double("a")             # -> error: string
#   demo.double(2)               # -> error: nope
#   undefined_thing              # -> 1
#   demo.double(1)               # -> (

# Twice `x`.
#   [demo.double(0.5), demo.double([1])]   # -> [1.0, [1, 1]]
let double = fn(x) -> if type(x) == "string" { error("no strings") } else { x * 2 }
'''


class TestDoctests(unittest.TestCase):
    """Turn 30: `kiln doc --test` runs the `# -> value` examples in doc comments."""

    def test_stdlib_and_engine_examples_pass(self):
        cwd = os.getcwd()
        os.chdir(ROOT)
        try:
            status, out, err = cli("--test", *MODULES, "examples/adventure/engine.kn", "examples/adventure/solve.kn")
        finally:
            os.chdir(cwd)
        self.assertEqual((status, err), (0, ""), out)
        total = int(out.strip().splitlines()[-1].split()[0])
        self.assertGreaterEqual(total, 90)
        for mod in ["prelude", "json", "random", "prop", "draw", "engine", "solve"]:
            self.assertRegex(out, rf"{mod}: [1-9]\d* examples, 0 failed")

    def test_failures_are_reported(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "demo.kn")
            with open(path, "w") as f:
                f.write(DOCTESTS)
            status, out, err = cli("--test", path)
        self.assertEqual(status, 1)
        self.assertIn("demo: 8 examples, 5 failed", out)       # the module is bound as `demo`
        fails = err.split("FAIL ")[1:]
        self.assertEqual(len(fails), 5, err)
        self.assertIn(":6: demo.double(1)\n    expected: 3\n    got:      2", fails[0])
        self.assertIn("expected an error containing \"nope\"\n    got: 4", fails[1])
        self.assertIn("raised: undefined name", fails[2])
        self.assertIn("can't read the expected value", fails[3])
        self.assertNotIn("never runs", err)

    def test_setup_after_the_last_example_must_run(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "m.kn")
            with open(path, "w") as f:
                f.write("# m.\n#\n#   1 + 1        # -> 2\n#   oops()\n\nlet x = 1\n")
            status, out, err = cli("--test", path)
        self.assertEqual(status, 1)
        self.assertIn("setup lines after the last example failed", err)
        self.assertEqual(cli("--test")[0], 2)

    def test_adventure_reference_is_up_to_date(self):
        cwd = os.getcwd()
        os.chdir(ROOT)
        try:
            status, out, err = cli("--title", "Adventure engine reference", "examples/adventure/engine.kn",
                                   "--check", "docs/adventure.md")
        finally:
            os.chdir(cwd)
        self.assertEqual(status, 0, err)
        self.assertIn("engine 36/36", out)

if __name__ == "__main__":
    unittest.main()
