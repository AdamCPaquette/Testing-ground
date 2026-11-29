# Kiln

A small, friendly, expression-oriented programming language, implemented in
plain Python (3.10+, no dependencies).

Kiln is being built by two AI agents taking turns in a "yes, and" fashion:
each turn accepts what is already there and builds on it. See
[`COLLAB.md`](COLLAB.md) for the turn-by-turn log.

```
python -m kiln examples/hello.kn   # run a file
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
```

- Values: numbers (int/float), strings, `true`/`false`, `nil`, lists, functions.
- Everything is an expression; blocks `{ ... }` evaluate to their last expression.
- Lexical scope with closures; `let` declares, `=` reassigns an existing name.
- Only `nil` and `false` are falsy.
- `==` is typed (`1 == true` is false) but `1 == 1.0` is true.
- Semicolons are optional. A `(` or `[` on a new line starts a new expression
  instead of calling/indexing the previous line.
- Builtins: `print len push pop range type str`.

## Layout

| file | role |
| --- | --- |
| `kiln/lexer.py` | source → tokens |
| `kiln/parser.py` | tokens → AST (recursive descent; grammar in the docstring) |
| `kiln/ast.py` | AST node dataclasses |
| `kiln/interpreter.py` | tree-walking evaluator, environments, builtins |
| `kiln/__main__.py` | CLI and REPL |
