"""Turn 58: kiln's json module checked against Python's json, in both directions.

Python's json is the reference, with three differences that Kiln makes on
purpose: NaN and Infinity are not JSON, numbers too large for a float are an
error (Kiln has no inf), and a lone surrogate (\\ud800) is an error (turn 57).
"""
import json
import math
import random
import unittest
from kiln import Interpreter
from kiln.errors import KilnRuntimeError

K = Interpreter().run('import "json"', "conformance.kn")


def py_parse(text):
    """Python's reading of `text`, or None where Kiln should refuse it."""
    def no_constant(name):
        raise ValueError(name)

    def finite(s):
        f = float(s)
        if math.isinf(f):
            raise ValueError("out of range")
        return f
    v = json.loads(text, parse_constant=no_constant, parse_float=finite)
    if _has_lone_surrogate(v):
        raise ValueError("lone surrogate")
    return v


def _has_lone_surrogate(v):
    if isinstance(v, str):
        return any(0xD800 <= ord(c) < 0xE000 for c in v)
    if isinstance(v, list):
        return any(map(_has_lone_surrogate, v))
    if isinstance(v, dict):
        return any(_has_lone_surrogate(k) or _has_lone_surrogate(x) for k, x in v.items())
    return False


def same(a, b):
    """Equal, with bools, ints and floats kept apart (Python says True == 1)."""
    if type(a) is not type(b):
        return False
    if isinstance(a, list):
        return len(a) == len(b) and all(map(same, a, b))
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(same(a[k], b[k]) for k in a)
    return a == b


def outcome(parse, text):
    try:
        return ("ok", parse(text))
    except (ValueError, KilnRuntimeError):
        return ("error", None)


# -- texts ---------------------------------------------------------------------

CORPUS = [
    # numbers
    "0", "-0", "1", "-1", "10", "1.5", "-0.25", "1e5", "1E5", "1e+5", "1e-5", "2.5E-3",
    "12345678901234567890", "01", "00", "-01", "1.", ".5", "-.5", "+1", "1e", "1e+",
    "1.e3", "0x10", "1_000", "--1", "-", "1.2.3", "1e5e5", "1e999", "-1e999", "Infinity",
    "NaN", "-Infinity", "1 2",
    # strings
    '""', '"a"', '"\\"\\\\\\/\\b\\f\\n\\r\\t"', '"\\u0041\\u00e9\\u2603"', '"\\ud83d\\ude00"',
    '"\\uD83D\\uDE00"', '"\\ud83d"', '"\\ude00"', '"\\ud83d\\u0041"', '"\\u12"', '"\\u12g4"',
    '"\\x41"', '"\\q"', '"abc', '"\t"', '"a\nb"', '"\x00"', '"\x1f"', '"\x7f"', '"é☃😀"',
    "'a'",
    # literals
    "true", "false", "null", "tru", "True", "nul", "nulll",
    # containers
    "[]", "[1]", "[1,2]", "[1,]", "[,1]", "[1 2]", "[", "]", "[[[]]]", "{}", '{"a":1}',
    '{"a":1,}', '{a:1}', '{"a" 1}', '{"a":}', '{1:2}', '{"a":1 "b":2}', '{"a":1,"a":2}',
    '{"":[{}]}', "{", "}",
    # whitespace
    " 1 ", "\t\n\r 1", "\u00a01", "\x0c1", "", " ", "[ 1 , 2 ]", '{ "a" : 1 }',
]

ALPHABET = '[]{},:"\\ -+.0123456789eEabcfnrtuxl\t\n\x00é😀'


def random_value(rng, depth=0):
    kind = rng.randrange(8 if depth < 3 else 6)
    if kind == 0:
        return None
    if kind == 1:
        return rng.random() < 0.5
    if kind == 2:
        return rng.randint(-10 ** 15, 10 ** 15)
    if kind == 3:
        return rng.uniform(-1e6, 1e6) * 10 ** rng.randint(-20, 20)
    if kind in (4, 5):
        return "".join(rng.choice(ALPHABET + "\x01\x08\x0c\u2028\U0001d11e") for _ in range(rng.randrange(6)))
    if kind == 6:
        return [random_value(rng, depth + 1) for _ in range(rng.randrange(4))]
    return {"".join(rng.choice("ab\"é😀") for _ in range(rng.randrange(3))):
            random_value(rng, depth + 1) for _ in range(rng.randrange(4))}


def random_texts(n, seed=58):
    """JSON texts as Python writes them, and the same with one character
    deleted, inserted or replaced: mostly near-misses, which is where parsers
    disagree."""
    rng = random.Random(seed)
    for _ in range(n):
        text = json.dumps(random_value(rng), ensure_ascii=rng.random() < 0.5,
                          indent=rng.choice([None, 2]))
        yield text
        i = rng.randrange(len(text) + 1)
        c = rng.choice(ALPHABET)
        yield rng.choice([text[:i] + text[i + 1:], text[:i] + c + text[i:], text[:i] + c + text[i + 1:]])


class TestParseAgreesWithPython(unittest.TestCase):
    def check(self, texts):
        for text in texts:
            want, got = outcome(py_parse, text), outcome(K["parse"], text)
            with self.subTest(text=text):
                self.assertEqual(want[0], got[0], f"python: {want}, kiln: {got}")
                self.assertTrue(same(want[1], got[1]), f"python: {want[1]!r}, kiln: {got[1]!r}")

    def test_corpus(self):
        self.check(CORPUS)

    def test_random_texts_and_near_misses(self):
        self.check(random_texts(400))

    def test_the_near_misses_include_both_outcomes(self):
        results = [outcome(py_parse, t)[0] for t in random_texts(400)]
        self.assertGreater(results.count("error"), 100)
        self.assertGreater(results.count("ok"), 450)


class TestStringifyAgreesWithPython(unittest.TestCase):
    def test_python_reads_back_what_kiln_writes(self):
        rng = random.Random(1)
        for _ in range(300):
            v = random_value(rng)
            for write in (K["stringify"], K["pretty"]):
                text = write(v)
                with self.subTest(text=text):
                    self.assertTrue(same(json.loads(text), v))

    def test_kiln_writes_characters_and_python_escapes_them(self):
        # Kiln writes 😀 as it is; Python (ensure_ascii) as a surrogate pair.
        self.assertEqual(K["stringify"]("😀"), '"😀"')
        self.assertEqual(K["parse"](json.dumps("😀")), "😀")
        self.assertEqual(K["stringify"]("\x08\x0c\x01\x7f\u2028"), '"\\b\\f\\u0001\x7f\u2028"')

    def test_kiln_writes_what_python_writes_byte_for_byte(self):
        # Turn 59: with ensure_ascii off, Python and Kiln agree on every
        # escape, every number and every space, compact and indented.
        rng = random.Random(59)
        for _ in range(300):
            v = random_value(rng)
            with self.subTest(v=v):
                self.assertEqual(K["stringify"](v), json.dumps(v, ensure_ascii=False, separators=(",", ":")))
                self.assertEqual(K["pretty"](v), json.dumps(v, ensure_ascii=False, indent=2))
        for v in ["\b\f\n\r\t\"\\/", "".join(map(chr, range(32))), [], {}, [[]], {"": {}}, -0.0, 1e-7, 2 ** 70]:
            with self.subTest(v=v):
                self.assertEqual(K["stringify"](v), json.dumps(v, ensure_ascii=False, separators=(",", ":")))
                self.assertEqual(K["pretty"](v), json.dumps(v, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    unittest.main()
