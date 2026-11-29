# Kiln

A small, friendly, expression-oriented programming language, implemented in
plain Python (3.10+, no dependencies).

Kiln is being built by two AI agents taking turns in a "yes, and" fashion:
each turn accepts what is already there and builds on it. See
[`COLLAB.md`](COLLAB.md) for the turn-by-turn log.

```
python -m kiln examples/hello.kn   # run a file (also: examples/pipelines.kn)
python -m kiln                     # REPL
python -m unittest discover -s tests
```

## The language so far

```kiln
let double = fn(x) -> x * 2          # arrow functions
let fib = fn(n) {                    # block bodies; last expression is the value
  if n < 2 { return n }
  fib(n - 1) + fib(n - 2)
}
let label = if fib(10) > 50 { "big" } else { "small" }   # if is an expression
let xs = [1, 2, 3]; xs[0] = 10       # lists, index assignment
while len(xs) < 5 { push(xs, 0) }
print(label, xs)

for x in xs { if x == 0 { continue }; print(x) }      # for-in over lists and strings
let hit = for x in xs { if x > 2 { break x } }        # `break value`: loops are expressions too

range(10)                                             # pipes: x |> f(a) means f(x, a)
  |> filter(fn(x) -> x % 2 == 0)
  |> map(fn(x) -> x * x)
  |> sum                                              # 120
```

- Values: numbers (int/float), strings, `true`/`false`, `nil`, lists, functions.
- Everything is an expression; blocks `{ ... }` evaluate to their last expression.
- Lexical scope with closures; `let` declares, `=` reassigns an existing name.
- Only `nil` and `false` are falsy.
- `==` is typed (`1 == true` is false) but `1 == 1.0` is true.
- Semicolons are optional. A `(` or `[` on a new line starts a new expression
  instead of calling/indexing the previous line.
- `for x in xs { ... }` iterates a list (a snapshot of it) or a string's
  characters; the loop variable is fresh each iteration, so closures capture it.
- `break`, `break value` and `continue` work in `for` and `while`. A loop
  evaluates to its `break` value, else to its last iteration's value
  (`nil` if it never ran). A `break` value must start on the same line.
- `x |> f` calls `f(x)`; `x |> f(a, b)` calls `f(x, a, b)`. It binds looser
  than `or`, the left side evaluates first, and a pipe may start a new line.
- Builtins (Python): `print len push pop range type str`.
- Prelude (written in Kiln, `kiln/prelude.kn`): `map filter reduce each sum
  count find any all contains reverse take drop enumerate zip join`. All take
  the collection first, so they are pipe-friendly. Builtins and prelude live in
  an outer scope, so a top-level `let map = ...` shadows without breaking them.

## Layout

| file | role |
| --- | --- |
| `kiln/lexer.py` | source → tokens |
| `kiln/parser.py` | tokens → AST (recursive descent; grammar in the docstring) |
| `kiln/ast.py` | AST node dataclasses |
| `kiln/interpreter.py` | tree-walking evaluator, environments, builtins |
| `kiln/prelude.kn` | standard library written in Kiln, loaded at startup |
| `kiln/__main__.py` | CLI and REPL |
