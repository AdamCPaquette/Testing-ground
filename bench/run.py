"""Kiln micro-benchmarks: python3 bench/run.py [path-to-a-kiln-checkout]

Each workload runs 3 times in a fresh interpreter; the best time is shown.
Pass another checkout (e.g. a git worktree of an older commit) to compare.
"""
import os
import sys
import time
sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), ".."))
from kiln.interpreter import Interpreter
W = {
 "fib(22)": "let fib = fn(n) -> if n < 2 { n } else { fib(n - 1) + fib(n - 2) }; fib(22)",
 "while loop 200k": "let i = 0; let s = 0; while i < 200000 { s = s + i % 7; i = i + 1 }; s",
 "for + push 100k": "let out = []; for x in range(100000) { if x % 3 == 0 { push(out, x * 2) } }; len(out)",
 "map/filter/reduce": "range(30000) |> map(fn(x) -> x * x) |> filter(fn(x) -> x % 2 == 0) |> sum",
 "json round-trip": 'let json = import "json"; let v = map(range(150), fn(i) -> %{id: i, name: "n{i}", tags: ["a", "b"], ok: i % 2 == 0}); json.parse(json.stringify(v)) == v',
 "match-heavy": 'let f = fn(v) -> match v { [] -> 0, [x] -> x, [a, b, ...r] -> a + b + len(r), %{k} -> k, _ -> -1 }; let s = 0; for i in range(30000) { s = s + f([i, 1, 2]) + f(%{k: 1}) }; s',
}
# An interpreter running on the interpreter (turn 13): a tail-recursive loop and
# a recursive fib, both in the Lisp from examples/lisp. Skipped in checkouts
# that predate it.
_ROOT = sys.path[0]
_LISP = os.path.join(os.path.abspath(_ROOT), "examples", "lisp", "lisp.kn")
if os.path.exists(_LISP):
    W["lisp in kiln"] = (f'let lisp = import "{_LISP}"; lisp.run("(define (loop i acc) (if (= i 0) acc '
                         '(loop (- i 1) (+ acc i)))) (define (fib n) (if (< n 2) n (+ (fib (- n 1)) '
                         '(fib (- n 2))))) (loop 1000 0) (fib 12)")')
for name, src in W.items():
    best = 1e9
    for _ in range(3):
        it = Interpreter()
        t = time.perf_counter(); it.run(src); best = min(best, time.perf_counter() - t)
    print(f"{name:20s} {best*1000:8.1f} ms")
