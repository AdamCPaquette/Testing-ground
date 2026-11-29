A tour of Kiln, as a notebook. This file is the source: `python -m kiln
notebook docs/tour.kn` runs it and writes docs/tour.md, with every output
below produced by actually running the code. A test re-runs it with
`--check`, so the tour can't go stale.

## Values and expressions

Everything is an expression. Blocks evaluate to their last expression, and so
do `if` and `match`.

```kiln
let size = 7
let label = if size > 5 { "big" } else { "small" }
[label, 0xff, 2 ** 10, 7 // 2, 7 / 2, 1e3]
```

```text
=> ["big", 255, 1024, 3, 3.5, 1000.0]
```

## Functions and closures

```kiln
let make_counter = fn() {
  let n = 0
  fn() { n = n + 1; n }
}
let tick = make_counter()
tick(); tick()
tick()
```

```text
=> 3
```

## Closures see later definitions

A function's body runs when it's called, so it sees names defined after it
in the same block. That makes mutual recursion work with no forward
declarations. Calling it before the name exists is an error, and `kiln
check` reports it before the program runs.

```kiln
let is_even = fn(n) -> n == 0 or is_odd(n - 1)
let is_odd = fn(n) -> n != 0 and is_even(n - 1)
let shout = fn() -> upper(word)
let word = "later"
[is_even(10), is_odd(7), shout()]
```

```text
=> [true, true, "LATER"]
```

## Strings

Interpolation takes any expression, and errors inside `{...}` point at the
exact column.

```kiln
let name = "kiln"
"{upper(name)} has {len(name)} letters: {join(chars(name), "-")}"
```

```text
=> "KILN has 4 letters: k-i-l-n"
```

## Pipelines

The prelude is written in Kiln, collection first, so it pipes.

```kiln
range(1, 11)
  |> filter(fn(n) -> n % 2 == 0)
  |> map(fn(n) -> n * n)
  |> sum
```

```text
=> 220
```

## Maps and destructuring

```kiln
let people = [
  %{name: "Ada", born: 1815, langs: ["analytical engine"]},
  %{name: "Grace", born: 1906, langs: ["COBOL", "FLOW-MATIC"]},
]
for %{name, born, langs: [first, ...rest]} in people {
  print("{name} ({born}): {first}, plus {len(rest)} more")
}
let oldest = people |> sort_by(fn(p) -> p.born)
oldest[0].name
```

```text
Ada (1815): analytical engine, plus 0 more
Grace (1906): COBOL, plus 1 more
=> "Ada"
```

## Pattern matching

Literal patterns, alternatives and guards. A map pattern only matches if the
keys it names are present.

```kiln
let describe = fn(shape) -> match shape {
  %{kind: "circle", r} -> "circle, area {round(3.14159 * r ** 2, 2)}"
  %{kind: "rect", w, h} if w == h -> "square {w}x{w}"
  %{kind: "rect", w, h} -> "rect {w}x{h}"
  [] | nil -> "nothing"
  _ -> "unknown"
}
[describe(%{kind: "circle", r: 2}), describe(%{kind: "rect", w: 3, h: 3}), describe([])]
```

```text
=> ["circle, area 12.57", "square 3x3", "nothing"]
```

## Errors are values

`try` turns an error into a map you can `match` on, and `error` raises any
value. The `report` is the same rendering you get on the command line.

```kiln
let parse_age = fn(s) {
  let n = num(s) or error(%{bad: s})
  if n < 0 { error("negative age {n}") }
  n
}
for input in ["42", "-1", "old"] {
  print(match try(parse_age, input) {
    %{ok: n} -> "ok: {n}"
    %{value: %{bad}} -> "not a number: {repr(bad)}"
    %{err} -> "error: {err}"
  })
}
print(try(fn() -> [1, 2, 3][10]).report)
```

```text
ok: 42
error: negative age -1
not a number: "old"
error: index 10 out of range for list of length 3
  --> docs/tour.kn#cell9:84:28
     |
  84 | print(try(fn() -> [1, 2, 3][10]).report)
     |                            ^
call stack (innermost first):
  in <anon>, called by a builtin
```

## Modules

A module is a file. Its exports come back as a map, and `json` is a standard
module written in Kiln.

```kiln
let json = import "json"
let data = json.parse(`{"tools": ["check", "test", "notebook"], "fast": true}`)
print(json.pretty(data))
data.tools |> map(upper)
```

```text
{
  "tools": [
    "check",
    "test",
    "notebook"
  ],
  "fast": true
}
=> ["CHECK", "TEST", "NOTEBOOK"]
```

## Kiln running Kiln

`context()` and `eval` run source at run time, and `capture` collects what it
prints. This notebook is built from exactly those three pieces. Backtick
strings are raw (no escapes, no `{holes}`), which suits code passed to eval.

```kiln
let ctx = context()
eval(ctx, `let secret = 6 * 7`)
capture(fn() -> eval(ctx, `print("the answer is {secret}"); secret + 1`))
```

```text
=> %{value: 43, output: ["the answer is 42"]}
```

## Sandboxes

Give `context` options and it becomes a sandbox: it gets only the capability
groups you `allow` (files, stdio, process, clock, import), and each `eval`
gets a budget of `steps`: calls, loop iterations, and one step per item or
character it builds, so neither a runaway loop nor `range(10 ** 9)` gets far.

```kiln
let box = context(%{steps: 10_000})
let attempts = [`sum(range(10))`, `write_file("x.txt", "hi")`, `while true { nil }`, `len(range(10 ** 9))`]
for src in attempts {
  match try(eval, box, src) {
    %{ok: v} -> print("ok:     {v}")
    %{err} -> print("denied: {err}")
  }
}
```

```text
ok:     45
denied: write_file() is not allowed in this context (needs "files")
denied: step limit exceeded: this context allows 10,000 steps (calls, loop iterations and items built) per eval
denied: step limit exceeded: range() needs 1,000,000,000 steps but only 9,999 are left (this context allows 10,000 per eval; building n items costs n steps)
```

## Property testing

The `prop` module generates inputs and shrinks failures to a minimal case.
Here are two deliberately false claims: every list is already sorted, and no
list of numbers up to 60 sums past 100. The second needs shrink steps that
move value between elements, which is how it gets down to two numbers.

```kiln
let prop = import "prop"
let sorted = prop.check(prop.lists(prop.ints(0, 100)), fn(xs) -> xs == sort(xs), %{})
let small_sum = prop.check(prop.lists(prop.ints(0, 60)), fn(xs) -> sum(xs) <= 100, %{})
print(prop.report(sorted))
print(prop.report(small_sum))
```

```text
property failed after 2 tests (seed 1)
  input:    [1, 0]   <- shrunk 2 times from [2, 1]
  reason:   returned false
property failed after 16 tests (seed 1)
  input:    [60, 41]   <- shrunk 14 times from [11, 10, 6, 8, 6, 10, 1, 10, 12, 10, 4, 7, 10, 1, 16]
  reason:   returned false
```
