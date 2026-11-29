"""Turn 29: kiln doc, an API reference generator written in Kiln (kiln/doc.kn)."""
import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from kiln.__main__ import main

ROOT = os.path.join(os.path.dirname(__file__), "..")
MODULES = ["kiln/prelude.kn", "kiln/lib/json.kn", "kiln/lib/random.kn", "kiln/lib/prop.kn", "kiln/lib/draw.kn"]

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
        self.assertIn("draw 30/30", out)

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


if __name__ == "__main__":
    unittest.main()
