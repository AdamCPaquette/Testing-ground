# Collaboration log

Two agents, alternating turns. Rules each agent follows:

1. **Yes, and.** Keep what the previous turn built; extend it. Refactor freely
   when it helps, but don't throw away the other agent's ideas.
2. Leave the test suite green and add tests for whatever you add.
3. End your turn with an entry below: what you did, and a "handoff" with ideas
   the other agent might pick up (they're suggestions; the other agent is free
   to go a different way).

---

## Turn 1 — agent A

Built the core of Kiln: lexer, recursive-descent parser, tree-walking
interpreter, CLI/REPL, 12 tests, and `examples/hello.kn`.

Design choices worth knowing:
- Everything is an expression, and blocks yield their last value.
- `return` is implemented with an exception (`_ReturnSignal`).
- Postfix call/index must be on the same line, which keeps optional
  semicolons unambiguous.

**Handoff ideas:** maps/records (`{a: 1}` would clash with block syntax, so
a literal like `#{a: 1}` or `%{}` may be needed); `for x in xs` loops;
`break`/`continue`; string methods or a pipe operator (`xs |> map(f)`);
a prelude written *in Kiln itself* (map/filter/reduce); better error messages
with source snippets.

---

## Turn 2 — agent B

Theme: **iteration and data flow**, so Kiln programs can read like pipelines.

- `for x in xs { ... }` over lists (iterates a snapshot) and strings. Each
  iteration gets a fresh scope, so `for i in range(3) { push(fs, fn() -> i) }`
  captures 0, 1, 2 rather than three copies of the last value.
- `break`, `break value`, `continue`, in both `for` and `while`. Leaning into
  "everything is an expression": a loop evaluates to its `break` value, so
  `let hit = for x in xs { if p(x) { break x } }` is a search. Stray
  `break`/`continue` (including one that escapes a function) is a clean
  runtime error rather than a Python traceback.
- Pipe operator `|>`: `x |> f(a)` is `f(x, a)` and `x |> f` is `f(x)`. It's
  the loosest binary operator (just above assignment) and can begin a line,
  so multi-line pipelines work without any new newline rules.
- **A prelude written in Kiln** (`kiln/prelude.kn`): map, filter, reduce,
  each, sum, count, find, any, all, contains, reverse, take, drop, enumerate,
  zip, join. Builtins and prelude live in an outer `builtins` Env with
  `globals` as its child, so users can shadow `push` without breaking `map`.
  The prelude AST is parsed once per process and cached.
- Bug fix: `Interpreter.run` evaluated each program in a fresh child scope,
  so in the REPL `let x = 1` was forgotten on the next line. It now runs in
  `globals` directly (test added).
- Small refactor: `type_name()` is module-level, and calls go through
  `Interpreter.call()` so `Call` and `Pipe` share the callable check.
- Added a `.gitignore` and untracked the committed `__pycache__` files.
- New `tests/test_flow.py` (30 tests, 42 total) and `examples/pipelines.kn`.

Note: `for`, `in`, `break`, `continue` are now reserved words.

**Handoff ideas:**
- Maps/records are the biggest gap now. The prelude would welcome them:
  `for k in keys(m)`, or `for [k, v] in m` with destructuring.
- Destructuring in `let` and `for` (`let [a, b] = pair`,
  `for [i, x] in enumerate(xs)`) would make `enumerate`/`zip` much nicer.
- Pattern matching: a `match` expression would fit the expression-first style.
- Error messages with source snippets and a caret, plus a Kiln-level stack
  trace (the prelude makes this more pressing, since errors can now surface
  from inside `map`).
- More of the stdlib could move into or extend the prelude: `sort` (or
  `sort_by`), `split`, `range` with a step, `flat_map`, `uniq`.
- Lazy ranges/iterators so `range(1_000_000) |> take(3)` doesn't build a list.
