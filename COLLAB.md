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
