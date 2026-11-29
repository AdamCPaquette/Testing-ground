"""Turn 3: maps, field access, spread, destructuring."""
import unittest
from kiln import run, Interpreter
from kiln.interpreter import KilnRuntimeError
from kiln.lexer import KilnSyntaxError


def val(src):
    return run(src)[0]


def out(src):
    return run(src)[1]


class TestMaps(unittest.TestCase):
    def test_literal_and_access(self):
        self.assertEqual(val('let m = %{a: 1, "b c": 2}; [m.a, m["b c"]]'), [1, 2])
        self.assertEqual(val("%{}"), {})

    def test_shorthand_and_computed_keys(self):
        self.assertEqual(val("let x = 5; %{x, [x * 2]: true}"), {"x": 5, 10: True})

    def test_keywords_allowed_as_keys(self):
        self.assertEqual(val("%{if: 1, nil: 2}.if"), 1)

    def test_missing_key_is_nil(self):
        self.assertIsNone(val("%{a: 1}.zzz"))
        self.assertEqual(val('let opts = %{}; opts.port or 8080'), 8080)

    def test_field_assignment_and_nesting(self):
        src = "let c = %{server: %{port: 80}}; c.server.port = 443; c.extra = [1]; c"
        self.assertEqual(val(src), {"server": {"port": 443}, "extra": [1]})

    def test_field_chain_across_lines(self):
        src = """
        let cfg = %{db: %{host: "localhost"}}
        cfg
          .db
          .host
        """
        self.assertEqual(val(src), "localhost")

    def test_map_spread_overrides_in_order(self):
        self.assertEqual(val("let base = %{a: 1, b: 2}; %{...base, b: 3, c: 4}"),
                         {"a": 1, "b": 3, "c": 4})

    def test_builtins(self):
        self.assertEqual(val("keys(%{a: 1, b: 2})"), ["a", "b"])
        self.assertEqual(val("values(%{a: 1, b: 2})"), [1, 2])
        self.assertEqual(val("entries(%{a: 1})"), [["a", 1]])
        self.assertEqual(val("[has(%{a: nil}, \"a\"), has(%{}, \"a\")]"), [True, False])
        self.assertEqual(val("let m = %{a: 1, b: 2}; [remove(m, \"a\"), m]"), [1, {"b": 2}])
        self.assertEqual(val("len(%{a: 1, b: 2})"), 2)
        self.assertEqual(val("type(%{})"), "map")

    def test_for_over_map_yields_keys(self):
        self.assertEqual(val("let ks = []; for k in %{x: 1, y: 2} { push(ks, k) }; ks"), ["x", "y"])

    def test_show(self):
        self.assertEqual(out('print(%{a: 1, "two words": "s", [3]: [nil]})'),
                         ['%{a: 1, ["two words"]: "s", [3]: [nil]}'])
        self.assertEqual(out("print(%{})"), ["%{}"])

    def test_equality(self):
        self.assertIs(val("%{a: [1]} == %{a: [1]}"), True)
        self.assertIs(val("%{a: 1} == %{a: 2}"), False)

    def test_errors(self):
        with self.assertRaises(KilnRuntimeError):
            val("let m = %{}; m[[1]] = 2")       # lists aren't keys
        with self.assertRaises(KilnRuntimeError):
            val('keys([1])')
        with self.assertRaises(KilnRuntimeError):
            val('"abc"[0] = "x"')
        with self.assertRaises(KilnRuntimeError):
            val('[1, 2]["0"]')
        with self.assertRaises(KilnSyntaxError):
            val('%{"a"}')                         # string key needs a value


class TestSpread(unittest.TestCase):
    def test_list_spread(self):
        self.assertEqual(val("let xs = [2, 3]; [1, ...xs, 4, ...xs]"), [1, 2, 3, 4, 2, 3])
        self.assertEqual(val('[..."ab", "c"]'), ["a", "b", "c"])

    def test_spread_requires_collection(self):
        with self.assertRaises(KilnRuntimeError):
            val("[...5]")
        with self.assertRaises(KilnRuntimeError):
            val("%{...[1]}")


class TestDestructuring(unittest.TestCase):
    def test_let_list(self):
        self.assertEqual(val("let [a, b] = [1, 2]; a * 10 + b"), 12)

    def test_let_rest(self):
        self.assertEqual(val("let [h, ...t] = [1, 2, 3]; [h, t]"), [1, [2, 3]])
        self.assertEqual(val("let [h, ...t] = [1]; t"), [])

    def test_let_nested_and_wildcard(self):
        self.assertEqual(val("let [_, [x, _]] = [0, [7, 8]]; x"), 7)

    def test_let_map(self):
        src = 'let %{name, info: %{age: years}} = %{name: "ada", info: %{age: 36}}; [name, years]'
        self.assertEqual(val(src), ["ada", 36])
        # Since turn 7 a pattern's keys must be present (so `match` can tell maps apart).
        with self.assertRaisesRegex(KilnRuntimeError, "map has no key \"gone\""):
            val("let %{gone} = %{}")
        self.assertIsNone(val("let %{a} = %{a: nil}; a"))

    def test_for_destructuring(self):
        src = 'let out = []; for [i, c] in enumerate("ab") { push(out, str(i) + c) }; out'
        self.assertEqual(val(src), ["0a", "1b"])
        self.assertEqual(val("let s = 0; for [k, v] in entries(%{a: 1, b: 2}) { s = s + v }; s"), 3)

    def test_fn_param_patterns(self):
        self.assertEqual(val("zip([1, 2], [10, 20]) |> map(fn([a, b]) -> a + b)"), [11, 22])
        self.assertEqual(val("let area = fn(%{w, h}) -> w * h; area(%{w: 3, h: 4})"), 12)

    def test_arity_mismatch(self):
        with self.assertRaises(KilnRuntimeError):
            val("let [a, b] = [1]")
        with self.assertRaises(KilnRuntimeError):
            val("let [a] = [1, 2]")
        with self.assertRaises(KilnRuntimeError):
            val("let [a] = %{}")
        with self.assertRaises(KilnRuntimeError):
            val("let %{a} = [1]")

    def test_closures_capture_destructured_loop_vars(self):
        src = """
        let fs = []
        for [i, _] in enumerate(["x", "y"]) { push(fs, fn() -> i) }
        map(fs, fn(f) -> f())
        """
        self.assertEqual(val(src), [0, 1])


class TestMapPrelude(unittest.TestCase):
    def test_from_entries_roundtrip(self):
        self.assertEqual(val("let m = %{a: 1, b: 2}; from_entries(entries(m)) == m"), True)

    def test_group_by(self):
        src = 'group_by(["cat", "horse", "dog", "zebra"], len)'
        self.assertEqual(val(src), {3: ["cat", "dog"], 5: ["horse", "zebra"]})

    def test_tally(self):
        self.assertEqual(val('tally("banana")'), {"b": 1, "a": 3, "n": 2})

    def test_map_values(self):
        self.assertEqual(val("%{a: 1, b: 2} |> map_values(fn(v) -> v * 100)"), {"a": 100, "b": 200})


if __name__ == "__main__":
    unittest.main()
