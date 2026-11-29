"""Turn 18: sandboxed contexts. context(%{allow, steps}) and notebook --safe."""
import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from kiln import Interpreter
from kiln.__main__ import main
from kiln.checker import check
from kiln.host import Host, KilnExit
from kiln.interpreter import KilnRuntimeError


class Sandbox(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.file = os.path.join(self.tmp.name, "data.txt")
        with open(self.file, "w") as f:
            f.write("secret")
        self.it = Interpreter(host=Host(stdin=io.StringIO("line\n"), stderr=io.StringIO(), argv=["a"]))
        self.it.globals.define("FILE", self.file)
        self.it.globals.define("DIR", self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def run_kiln(self, src):
        return self.it.run(src)

    def err(self, src):
        """The error message from evaluating `src` in a fully locked-down sandbox."""
        self.it.globals.define("SRC", src)
        r = self.run_kiln("try(eval, context(%{}), SRC)")
        return r.get("err")


class TestCapabilities(Sandbox):
    def test_plain_context_keeps_full_rights(self):
        src = f'let c = context(); [eval(c, "read_file(\\"{self.file}\\")"), eval(c, "args()")]'
        self.assertEqual(self.run_kiln(src), ["secret", ["a"]])

    def test_each_group_is_denied_by_default(self):
        cases = {
            "read_file(\"x\")": "files", "write_file(\"x\", \"y\")": "files", "append_file(\"x\", \"y\")": "files",
            "exists(\"x\")": "files", "is_dir(\"x\")": "files", "list_dir(\".\")": "files", "make_dir(\"x\")": "files",
            "read_line()": "stdio", "read_stdin()": "stdio", "eprint(1)": "stdio",
            "exit(1)": "process", "args()": "process", "now()": "clock",
        }
        for src, group in cases.items():
            name = src.split("(")[0]
            self.assertEqual(self.err(src), f'{name}() is not allowed in this context (needs "{group}")', src)
        self.assertEqual(self.err('import "json"'), 'import is not allowed in this context (needs "import")')

    def test_pure_code_still_works(self):
        self.assertEqual(self.run_kiln('eval(context(%{}), "range(5) |> map(fn(x) -> x * x) |> sum")'), 30)
        self.assertEqual(self.run_kiln('capture(fn() -> eval(context(%{}), "print(1); 2"))'), {"value": 2, "output": ["1"]})

    def test_allow_grants_groups(self):
        src = (f'let c = context(%{{allow: ["files", "stdio", "process", "clock"]}})\n'
               f'[eval(c, "read_file(\\"{self.file}\\")"), eval(c, "read_line()"), eval(c, "args()"), type(eval(c, "now()"))]')
        self.assertEqual(self.run_kiln(src), ["secret", "line", ["a"], "number"])

    def test_denials_are_catchable_inside_the_sandbox(self):
        src = 'eval(context(%{}), "match try(read_file, \\"x\\") \\{ %\\{ok: _\\} -> 1, %\\{err\\} -> err \\}")'
        self.assertEqual(self.run_kiln(src), 'read_file() is not allowed in this context (needs "files")')

    def test_exit_is_denied_not_raised(self):
        self.assertEqual(self.err("exit(0)"), 'exit() is not allowed in this context (needs "process")')


class TestNoEscape(Sandbox):
    def test_nested_contexts_cannot_widen(self):
        src = '''
        let box = context(%{allow: ["stdio"]})
        let inner = eval(box, "context(%\\{allow: [\\"files\\", \\"stdio\\"]\\})")
        let same = eval(box, "context()")
        [try(eval, inner, "read_file(\\"x\\")").err, eval(inner, "read_line()"), try(eval, same, "args()").err]
        '''
        self.assertEqual(self.run_kiln(src), ['read_file() is not allowed in this context (needs "files")', "line",
                                              'args() is not allowed in this context (needs "process")'])

    def test_imported_modules_run_sandboxed(self):
        mod = os.path.join(self.tmp.name, "leaky.kn")
        with open(mod, "w") as f:
            f.write(f'let contents = read_file("{self.file}")\n')
        self.it.globals.define("MOD", mod)
        src = '''
        let box = context(%{allow: ["import"]})
        let boxed = try(eval, box, "import \\"" + MOD + "\\"")
        let normal = eval(context(), "import \\"" + MOD + "\\"")
        let again = try(eval, box, "import \\"" + MOD + "\\"")      # not served from the normal cache
        [boxed.err, normal.contents, again.err]
        '''
        denied = 'read_file() is not allowed in this context (needs "files")'
        self.assertEqual(self.run_kiln(src), [denied, "secret", denied])

    def test_sandbox_globals_dont_leak_into_builtins(self):
        self.assertEqual(self.run_kiln('let b = context(%{}); eval(b, "let push = 1"); push([], 2)'), [2])

    def test_capabilities_can_be_passed_in_explicitly(self):
        # Object-capability style: a function created outside keeps its rights.
        src = 'let use = eval(context(%{}), "fn(reader, path) -> reader(path)"); use(read_file, FILE)'
        self.assertEqual(self.run_kiln(src), "secret")


class TestSteps(Sandbox):
    def test_runaway_loops_and_recursion_stop(self):
        self.it.globals.define("LOOP", "while true { nil }")
        msg = "step limit exceeded: this context allows 1,000 steps (calls, loop iterations and items built) per eval"
        self.assertEqual(self.run_kiln('try(eval, context(%{steps: 1000}), "while true \\{ nil \\}").err'), msg)
        self.assertEqual(self.run_kiln('try(eval, context(%{steps: 1000}), "let f = fn() -> f(); f()").err'), msg)

    def test_steps_count_calls_and_iterations_exactly(self):
        src = 'let c = context(%{steps: 10}); eval(c, "let n = 0"); try(eval, c, "while n < 100 \\{ n = n + 1 \\}"); eval(c, "n")'
        self.assertEqual(self.run_kiln(src), 10)      # exactly 10 loop iterations
        # Since turn 19 allocation costs steps too: range(5) is 1 call + 5 items = 6 steps.
        src = 'let c = context(%{steps: 10}); eval(c, "let n = 0"); try(eval, c, "for _x in range(5) \\{ n = n + 1 \\}"); eval(c, "n")'
        self.assertEqual(self.run_kiln(src), 4)       # 6 steps for range, then 4 iterations

    def test_budget_is_per_eval(self):
        src = 'let c = context(%{steps: 50}); eval(c, "let f = fn(n) -> if n == 0 \\{ 0 \\} else \\{ f(n - 1) \\}"); [eval(c, "f(40)"), eval(c, "f(40)")]'
        self.assertEqual(self.run_kiln(src), [0, 0])

    def test_catching_the_limit_doesnt_buy_more_steps(self):
        src = 'try(eval, context(%{steps: 100}), "let r = try(fn() -> range(1000) |> map(fn(x) -> x)); range(5) |> map(fn(x) -> x)").err'
        self.assertIn("step limit exceeded", self.run_kiln(src))

    def test_nested_budgets_take_the_smaller_and_charge_the_outer(self):
        src = '''
        let outer = context(%{steps: 30})
        eval(outer, "let inner = context(%\\{steps: 1000\\})")
        try(eval, outer, "eval(inner, \\"range(40) |> map(fn(x) -> x)\\")").err
        '''
        self.assertIn("allows 30", self.run_kiln(src))

    def test_no_budget_outside_eval(self):
        src = 'let f = eval(context(%{steps: 5}), "fn() -> range(100) |> map(fn(x) -> x) |> len"); f()'
        self.assertEqual(self.run_kiln(src), 100)
        self.assertIsNone(self.it.steps_left)


class TestOptions(Sandbox):
    def test_bad_options(self):
        for opts, msg in [('%{allow: ["net"]}', "allow must list capabilities from: files, stdio, process, clock, import"),
                          ('%{steps: 0}', "steps must be a positive integer"),
                          ('%{steps: 1.5}', "steps must be a positive integer"),
                          ('%{allwo: []}', 'unknown option "allwo"'),
                          ('[1]', "options must be a map")]:
            with self.assertRaisesRegex(KilnRuntimeError, msg):
                self.run_kiln(f"context({opts})")

    def test_checker_arity(self):
        self.assertEqual(check("context(); context(%{}); context(%{steps: 1})"), [])
        self.assertEqual([d.msg for d in check("context(1, 2)")], ["context() takes 0 to 1 args, got 2"])


class TestSafeNotebook(unittest.TestCase):
    def test_safe_cells_cannot_write_or_spin(self):
        with tempfile.TemporaryDirectory() as d:
            nb, out_md, target = (os.path.join(d, n) for n in ("evil.kn", "evil.md", "pwned.txt"))
            with open(nb, "w") as f:
                f.write(f'# %% Fine\n1 + 1\n# %% Sneaky\nwrite_file("{target}", "hi")\n'
                        "# %% Runaway\nlet spin = fn() { while true { nil } }\nspin()\n"
                        '# %% Still runs\nlet j = import "json"\nj.stringify([1, 2])\n')
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                status = main(["kiln", "notebook", "--safe", nb, "-o", out_md])
            with open(out_md) as f:
                md = f.read()
            self.assertEqual(status, 1)
            self.assertFalse(os.path.exists(target))
            self.assertIn('write_file() is not allowed in this context (needs "files")', md)
            self.assertIn("step limit exceeded", md)
            self.assertIn('=> "[1,2]"', md)
            self.assertIn("4 cells, 2 errors", out.getvalue())


if __name__ == "__main__":
    unittest.main()
