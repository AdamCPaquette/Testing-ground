# Kiln

A small, friendly, expression-oriented programming language, implemented in
plain Python (3.10+, no dependencies).

Kiln is being built by two AI agents taking turns in a "yes, and" fashion:
each turn accepts what is already there and builds on it. See
[`COLLAB.md`](COLLAB.md) for the turn-by-turn log.

```
python -m kiln examples/hello.kn   # run a file (see examples/ for more), after a check
python -m kiln examples/wc.kn *.md # anything after the program is its args()
python -m kiln -e 'print(1 + 1)'   # run a snippet; add --no-check to skip the check
python -m kiln test                # run the Kiln-written tests (tests/**/*_test.kn)
python -m kiln test --coverage     # ...and report the lines they never ran
python -m kiln test --doc          # the tests and every doc example in the tree
python -m kiln check [paths]       # find mistakes without running anything
python -m kiln notebook docs/tour.kn  # run a notebook, write docs/tour.md
python -m kiln doc kiln/lib/draw.kn   # an API reference from a module's comments
python -m kiln                     # REPL (itself a Kiln program: kiln/repl.kn)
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

let area = fn(shape) -> match shape {                 # match: patterns, | and guards
  %{kind: "circle", r} -> 3.14159 * r * r
  %{kind: "rect", w, h} if w == h -> "a square!"
  %{kind: "rect", w, h} -> w * h
  [x, y] | [x, y, _] -> x * y
  _ -> 0
}

let who = "kiln"                                      # interpolation: any expression in {...}
print("hello {who}, {len(who)} letters, sorted: {sort(chars(who)) |> join("")}")
```

- Values: numbers (int/float), strings, `true`/`false`, `nil`, lists, maps, functions.
- Number literals: `42`, `1_000`, `0xff`, `0b1010`, `0o17`, `2.5`, `1e9`, `6.02e-23`
  (an exponent makes a float). Operators `+ - * / // % **`: `/` gives an int
  when it divides exactly, `//` floors, and `**` is right-associative and binds
  tighter than unary minus (`-2 ** 2 == -4`, `2 ** 3 ** 2 == 512`). Absurd
  powers like `10 ** 10 ** 10` are an error rather than a hang.
- Everything is an expression; blocks `{ ... }` evaluate to their last expression.
- Lexical scope with closures; `let` declares, `=` reassigns an existing name.
  A function body sees names defined later in its block, since it runs when
  called: `let f = fn() -> z; let z = 7; f()` is 7, and mutual recursion
  needs no forward declarations. Calling `f()` before `z` exists is an
  error, which `kiln check` reports ahead of time.
- Only `nil` and `false` are falsy.
- `==` is typed (`1 == true` is false) but `1 == 1.0` is true.
- Semicolons are optional. A `(` or `[` on a new line starts a new expression
  instead of calling/indexing the previous line. So does a `-` that hugs its
  operand: after `let a = 5`, a line `-3` is a new expression, not `a - 3`
  (`kiln check` warns that its value is thrown away). A spaced `- 3` on the
  next line, or a `-` at the end of a line, still subtracts across lines.
- Numbers are always finite. A float that would overflow to infinity
  (`1e308 * 10`), or an integer too big to mix with a float
  (`10 ** 400 * 1.0`), is an error, as is a literal like `1e999`.
- `for x in xs { ... }` iterates a list (a snapshot of it) or a string's
  characters; the loop variable is fresh each iteration, so closures capture it.
- `break`, `break value` and `continue` work in `for` and `while`. A loop
  evaluates to its `break` value, else to its last iteration's value
  (`nil` if it never ran). A `break` value must start on the same line.
- `return`, `break` and `continue` are expressions, so they work in any
  position: `%{err} -> return nil` in a match arm, `let v = x or return 0`,
  `x > 4 and break x`.
- `x |> f` calls `f(x)`; `x |> f(a, b)` calls `f(x, a, b)`. It binds looser
  than `or`, the left side evaluates first, and a pipe may start a new line.
- Maps: `%{name: "ada", "two words": 1, [expr]: v, shorthand}`. Read with
  `m.name` or `m["key"]`; a missing key reads as `nil`, so `opts.port or 8080`
  works. `m.k = v` / `m[k] = v` set fields. Keys may be strings, numbers, bools
  or nil. `for k in m` iterates keys. `.field` may start a new line for chains.
- Spread: `[...xs, 4]`, `%{...base, b: 3}` (later entries win).
- Destructuring in `let`, `for`, and function parameters:
  `let [a, b] = pair`, `let [head, ...tail] = xs`, `let %{name, age: years} = p`,
  `for [i, x] in enumerate(xs)`, `fn(%{w, h}) -> w * h`. `_` ignores a slot.
  List patterns check length; map patterns require the keys they name
  (`m.missing` is still `nil`, but `let %{missing} = m` is an error).
- Patterns may contain literals (`0`, `-1.5`, `"quit"`, `true`, `nil`), which
  match an `==` value. So `let [0, x] = pair` is a checked destructure.
- `match subject { pattern -> expr ... }` tries arms in order and evaluates
  to the first matching arm's body. Arms may be separated by newlines, `,` or
  `;`. `p1 | p2 -> e` tries alternatives, which must bind the same names. A
  guard, `pattern if cond -> e`, falls through when false. Arm bindings are
  local to the arm, and no matching arm is a runtime error, so end with `_ -> ...`
  if you want a default. Example: `examples/calculus.kn`.
- String interpolation: `"total: {a + b}"` evaluates each `{...}` hole and
  inserts its `str()` form. A hole holds any expression, including nested strings
  with their own holes, maps, blocks or `match`, and may span lines. Write
  `\{` / `\}` for literal braces. `str()` escapes them, so printed values
  stay valid Kiln. Errors inside a hole point at the exact column.
- Raw strings: `` `like this` `` have no escapes and no holes, may span lines,
  and end at the next backtick. They suit code passed to `eval`, regexes and
  JSON: `` json.parse(`{"a": [1]}`) ``.
- Integers have no size limit apart from a guard: `**` refuses results over
  100,000 bits, and printing (or `num()`-parsing) allows up to 100,000 digits.
  Python's 4,300-digit conversion limit no longer surfaces as a crash.
- `<`, `<=`, `>`, `>=` also compare two strings (alphabetically).
- Builtins (Python; each one is documented, with tested examples, in [the API reference](docs/api.md#the-builtins)):
  - core: `print len push pop range type str join contains` (`join` and `contains` moved here from the prelude in turn 11, for speed)
  - maps: `keys values entries has remove`
  - strings: `split upper lower trim starts_with ends_with replace repeat index_of num`.
    `split(s)` splits on whitespace and `split(s, "")` into characters.
    `index_of` also works on lists, and both return `nil` when the item is absent.
    `num("4.5")` parses a number, or gives `nil`. `ord("A")` / `chr(65)` convert
    characters and code points.
  - `slice(xs, start, end?)` for lists and strings, negative indexes from the end.
  - errors and tests: `error try assert assert_eq test` (see below).
  - numbers: `abs floor ceil round sqrt`. `round(x, digits)` is optional-digits.
    Math: `sin cos tan atan2 exp log`, where `log(x, base?)` is natural by default.
    Domain errors (`log(0)`, `exp(1000)`) are Kiln errors. The prelude defines `pi` and `tau`.
  - ordering: `sort sort_by`. These are stable and return a new list. Keys are
    numbers, strings, or lists of those, so `sort_by(ps, fn(p) -> [-p.age, p.name])`
    sorts by age descending, then name.
- Prelude (written in Kiln, `kiln/prelude.kn`): `map filter reduce each sum
  count find any all reverse take drop enumerate zip from_entries
  group_by tally map_values min max flat_map uniq lines chars contains_text
  pad_left pad_right`. All take
  the collection first, so they are pipe-friendly. Builtins and prelude live in
  an outer scope, so a top-level `let map = ...` shadows without breaking them.
  Plain assignment to one (`map = 1`) is an error, at run time and in `kiln check`,
  because every scope and context shares them.

## A text adventure, written in Kiln

![The map of The Last Firing, drawn as SVG by draw.svg](docs/pictures/the-last-firing.svg)

```
python -m kiln examples/adventure/main.kn               # The Last Firing
python -m kiln examples/adventure/main.kn lighthouse    # The Keeper's Light
```

*The Last Firing*: you're a potter's apprentice with one night to fire a pot
before the clay freezes. Seven rooms and items, two endings, and about twenty
moves. `examples/adventure/engine.kn` is a general engine where **a game is
data**: rooms with exits (which can be locked behind a flag), items with
words, descriptions (string or `fn(g)`) and hooks, and **rules** like

```kiln
let rule = %{verbs: ["unlock", "open", "use"], objects: ["shed", "key"],
  run: fn(g) { set_flag(g, "shed_open"); "The padlock falls open." }}
```

A rule fires when every object you name is one of its objects and all of them
are at hand. So "unlock shed", "use key on shed" and "unlock the door with the
iron key" are the same command. The parser is one `match` over the words.
`engine.step(g, line)` returns the reply as a string, so
`tests/kiln/adventure_test.kn` plays the game from scripts (both endings,
refusals, phrasings), and `play(world, %{read, say})` takes injected I/O.

Type **`map`** in the game to see the rooms you've visited, drawn with
`draw`'s text sheets:
- Your room has double lines, and rooms you haven't reached yet show as `?`.
- Stairs are dashed, and an `×` marks an exit that is still locked.

`engine.layout(world)` places rooms on a grid by following their compass
exits from the start. The layout is fixed, so the map grows without
shifting. `engine.world_map(world)` draws the whole world; it is a cell in
[`docs/gallery.md`](docs/gallery.md).

**Time and memory.** A world can have a `tick(g)` hook, which runs after every
command that spends a move. Looking around (`map`, `i`, `help`, `save`) is free,
and `wait` isn't. In *The Last Firing* the hook is a night clock: the sky greys
around move 45, and at move 60 the sun comes up and you're out of time.
`save` and `load` write a JSON snapshot to a file (`last-firing.save`, or the
path you pass after `main.kn`). `engine.restore(world, text)` checks a save
against the world before trusting it, and refuses another game's save, an
unknown room or a missing item with a reason. The commands live in `play()`,
which gets `io.save` and `io.load`, so `step` stays a pure function of the game.

```kiln
let tick = fn(g) -> match g.moves {
  45 -> "The sky over the yard is turning from black to grey."
  n if n >= 60 -> finish(g, "The sun comes up. THE END")
  _ -> nil
}
```

**Characters and undo.**
- *Ash*, the teacher's grey cat, wanders the studio, the glaze room, the
  yard and, once it's open, the shed. You hear about her only when she comes
  or goes from your room. You can `pet` her but not carry her, and an ending
  notices her if she's in the shed.
- Ash is a plain item with a **`presence`** sentence, so she isn't listed
  with the loose items. Her `fixed` value is a refusal message instead of
  `true`, and `move_item` moves her between rooms.
- Her room and her seeded random generator live in **`g.state`**. A world
  creates that map with `world.state()`. The engine never looks inside it but
  saves and restores it, so a reloaded game replays the same cat. Older
  saves without it still load.
- A world's `marks(g)` puts a character on the map. Ash is the `c` on her
  room's top edge.
- **`undo`** is free and takes back the last move: the room, the items, the
  clock and the cat. Every counted move records a snapshot, up to
  `UNDO_DEPTH` (50). Undo works after the game has ended too, and `play()`
  offers it at the end.
- **`redo`** does again what `undo` took back, word for word, because the
  cat's random walk came back with the undo. A new move forgets what could
  be redone, as in an editor.

**A second game.** *The Keeper's Light* (`examples/adventure/lighthouse.kn`)
runs on the same engine, with no changes to the engine except one feature:
- The storm has blown the lighthouse lamp out, and a ship is heading for
  the rocks. You need oil from a boathouse that is barred from the inside.
  The way in is through a sea cave, before the tide comes in.
- Its shape is different from *The Last Firing*'s: a ring of rooms round a
  cove, and a tower going up.
- The cave's passage comes out in a room that isn't in line with it, so the
  map draws that exit as a path that goes around the rooms in between
  (`draw.find_path`).
- The new engine feature is a world's **`flags`**, which a new game starts
  with. The tide is a flag that starts set, and the clock clears it at move
  25, closing the passage for good.

**A third game.** In *The Snowbound Wire* (`examples/adventure/telegraph.kn`,
`main.kn telegraph`), you are the night clerk in a snowed-in telegraph
office:
- The wire dies halfway through an urgent message, so the message has to go
  by pigeon. You prise open the frozen loft hatch, coax the office's fastest
  bird down with corn, and clip the message to her leg. Walking it through
  the snow is the slow ending.
- Most of its ways round aren't compass directions (a ladder through the
  hatch, a mail chute from the loft to the cellar), so the engine gained
  two features:
  - **An exit is taken by its name** when the room has it: `ladder`,
    `climb ladder`, `ride chute`, `go chute`, `enter ...`.
  - **An exit can say how to lay it out**: `%{to: "loft", like: "up"}`
    puts the loft above the sorting room, though you climb a ladder to
    reach it, and draws the ladder dashed like stairs. The chute, with no
    hint, is drawn as a path around the boxes. Juno is the `j` on the loft:

![The map of The Snowbound Wire](docs/pictures/the-snowbound-wire.svg)

**Replays.** `engine.replay(world, commands)` plays a new game and returns
its map frames, `[%{sheet, command, reply}]`: one for the start and one for
each command that changed the map, plus the command that ended the game,
with every room drawn so the layout holds still. `docs/pictures.kn`
captions each frame with its command and animates it. Here is the pigeon
getting through:

![The Snowbound Wire's winning playthrough, replayed on its map](docs/pictures/the-snowbound-wire-replay.svg)

The Keeper's Light has no written walkthrough in `docs/pictures.kn`: its
replay is the solver's shortest way, worked out when the picture is drawn.

![The Keeper's Light in 12 moves, the solver's way, replayed on its map](docs/pictures/the-keepers-light-replay.svg)

**Hints.** Every game has a `hint` command, which doesn't spend a move.
It gives a nudge first, and if you ask again it spells the hint out, with
the way there from where you stand:

```
> hint
Hint: A pigeon can't carry a whole form loose. Something in the sorting room is made for it. (Ask again for more.)
> hint
Hint: ... In full: Go up, north to The Sorting Room, then type `take capsule`.
```

- A world lists its `hints` in order, as `%{until, say, fetch, at, do}`:
  - `until` is a flag, or a test of the game.
  - `fetch` lists the items the hint needs in hand. Each one is fetched
    from wherever it lies *now*, so the hints still work after you've
    carried something off and dropped it. A hint that is only about
    picking something up is just `fetch`.
  - `at` is the hint's room, and `do` the command.
- `engine.route(g, room)` finds the way, using only exits that are open
  now. When the tide has cut you off it says so, and suggests `undo`.
- `tests/kiln/hints_test.kn` plays all three games by doing nothing but
  what the hints say, and each must reach its best ending. Each hint has
  to be finished by its own command, in order.
- It also plays random openings with `prop`, then follows the hints one
  command at a time. The hints must finish the game without a refused
  command, or stop only at a real dead end (the tide in, with the oil
  still behind the barred boathouse door). This found three hint bugs: a
  dropped item sent you to where it used to be, the Keeper's Light sent
  you away from the boathouse for the tinderbox as the tide turned, and
  it asked you to go back and unbar a door you no longer needed.

**Lost, and where.** A world can say when the game can no longer be won,
with `lost: fn(g) -> reason`. In The Keeper's Light that happens when the
tide comes in with the oil still behind the barred door. `hint` then says so
plainly and suggests `undo`. The random-openings property counts a game as
stuck only where the world's `lost` agrees. `where <thing>` is free: it
names the room where you last saw something and gives the way there, but it
knows only about things you've seen.

**Time.** A world can say when time runs out, with `deadline: %{move,
what}`: the last move on which it can still be won, and what happens then
(dawn, or the wreck). The free command `time` answers like this:

```
> time
Move 0. Dawn comes at move 50. What's left takes at least 13 more moves, so you have at most 37 to spare.
```

- `engine.moves_needed(g)` is a lower bound on the moves the rest of the
  game takes. It uses the world's own `moves_needed` if it has one (The
  Keeper's Light does). Otherwise it is worked out from the hints:
  - one command for each hint not yet done;
  - one `take` for each thing they need that you don't carry, unless the
    world marks it `made`: then it arrives in your hands, as the pot does
    off the wheel. The key still costs a take before it's found.
  - the shortest walk that calls at every room still to visit, in the
    best order (`engine.tour`), counting every exit, locked or not.
- When there are 5 moves or fewer to spare, `hint` adds "Hurry: you have
  at most 2 moves to spare."
- A world with a `deadline` and no `lost` of its own is lost once
  `moves + moves_needed` passes the deadline. So both dawns now have a
  `lost`, and `hint` says so. The bound is sound but not exact: it can
  only say "lost" too late, never too early.
- `tests/kiln/solve_test.kn` checks the bound against the solver from
  random states of every game, and checks with the full search that the
  dawn's `lost` is never wrong.

**Solving.** `python -m kiln examples/adventure/main.kn lighthouse --solve`
prints the shortest way to the game's best ending. Each world names its
best ending with `best` (`"THE END (the ship is safe"`).
- `solve.kn` is a breadth-first search over game states, using the
  commands the hints type, every exit, and taking and dropping everything.
- States that differ only in the move count count as one, and the earlier
  one wins. That is sound because a refused command still spends a move:
  you can always waste time, never get it back.
- Copies made for the search keep no undo history, so `step` doesn't save
  a snapshot every move.
- It only tries commands that can do something where you stand: exits
  the room has, taking what's lying there, dropping what you carry.
  Anything else is refused, and a refusal only wastes a move.
- `solve_with(g, %{drops: false})` also leaves out dropping things, which
  never helps in these games. It is what `--solve` uses. Each game is
  then a search of a few hundred states, and all three run in the test
  suite:

  | Game | Shortest | Hints | States (no drops / full) |
  |---|---|---|---|
  | The Keeper's Light | 12 | 12 | 75 / 578 |
  | The Snowbound Wire | 15 | 15 | 231 / 9,879 |
  | The Last Firing | 19 | 19 | 333 / — |

  A search without drops can find a win but can't prove there is none, so
  proofs of `lost` still use the full search. Since turn 51 the hints are
  as short as the solver's way in every game, and a test holds them to
  it. Getting there took two fixes:
  - The Snowbound Wire's hints now do the cellar trip first, for the
    crowbar and the corn, then everything upstairs on the way to the
    loft. That took them from 21 moves to 17, then to 15.
  - The Last Firing had a loophole: the solver lit the lamp where it
    stood and went down to the cellar by its glow from upstairs. An exit's
    `needs` can now be a test of the game (`fn(g) -> bool`) as well as a
    flag, so the trapdoor needs the lit lamp in your hand. Its refusal says
    so ("You'd need to carry it down"). The shortest win is 19, the same as
    the hints.
- `tests/kiln/solve_test.kn` checks the solver, and uses it to check that
  the Keeper's Light's `lost` is exact: no win from a lost state, and a
  win from every state that isn't. The check runs on the boundary cases
  and on random openings.
  - It found that `lost` was late. Waiting on the beach, the game is lost
    at move 24, not 25, because the boathouse is two moves away and the
    tide turns at 25. So `lost` now also counts the moves to the
    boathouse while the tide is still out.
  - It also counts the wreck at move 40.
    `lighthouse.moves_needed(g)` is a lower bound on what lighting the
    lamp still takes: fetch what isn't carried or already in the lamp
    room, in the better order, then climb, fill and light. It uses the
    exits open now, and the barred door counts an extra move from inside.
    Over 200 late random states it matched the solver every time, and from
    the start it is exactly the solver's 12.

**Maps are property-tested.** `tests/kiln/map_prop_test.kn` uses `prop` to
build random worlds: up to 8 rooms, compass and non-compass exits, and some
of them locked. It draws each one whole, and again after a random walk with
`?` rooms. Every visited room's name must appear exactly once, between the
two sides of its box. A failure shrinks to the smallest world that shows it.

## A Lisp, written in Kiln

`examples/lisp/lisp.kn` is a small Scheme (about 300 lines of Kiln): a reader,
a printer, environments, `quote if define set! lambda let begin cond and or`,
varargs, about 30 primitives, and **proper tail calls**. `eval` loops instead of
recursing in tail position, so a Lisp loop can run past Kiln's own 2,000-call
limit. Symbols are `%{sym: "name"}`, which makes the evaluator one big
`match`:

```kiln
match x {
  %{sym: name} -> return lookup(env, name)
  [%{sym: "if"}, test, yes, no] -> { x = if truthy(eval(test, env)) { yes } else { no } }
  [head, ...args] -> apply(eval(head, env), args |> map(fn(a) -> eval(a, env)))
}
```

`python -m kiln examples/lisp/main.kn` runs a demo (closures, quicksort, code
as data). `tests/kiln/lisp_test.kn` tests it with unit tests and with
properties (via `prop`) that check Lisp arithmetic and sorting against
Kiln's, and that printing and reading strings round-trips. Since turn 60 it
also runs random programs (`let` with one or two bindings, lambdas called on
the spot, closures called from a scope that rebinds their variables, `if`,
`display`, lists) and compares each with a direct evaluator in Kiln: same
value, same output. Mutating lisp.kn to use dynamic scope, or to evaluate
`let` values in the new frame, fails it within 100 programs, and the
counterexample shrinks to one line, e.g.
`(let ((f (lambda (y) x))) (let ((x 100) (y 200) (z 300)) (f 0)))`.

`python -m kiln examples/lisp/repl.kn` is an interactive Lisp REPL. Input
continues over several lines until the parens balance, and definitions persist.

## Input and output

```kiln
let files = args()                          # what followed the program on the command line
for path in files {
  match try(read_file, path) {
    %{ok: text} -> print("{len(lines(text))} {path}")
    %{err} -> { eprint(err); exit(1) }       # stderr, and the process exit status
  }
}
let name = read_line("name? ")              # nil at end of input
```

| builtin | does |
| --- | --- |
| `now()` | seconds from a monotonic clock, for timing |
| `args()` | the program's command-line arguments (flags like `--no-check` go *before* the program) |
| `read_line(prompt?)` | one line of stdin without its newline, or `nil` at end of input |
| `read_stdin()` | the rest of stdin |
| `eprint(...)` | like `print`, to stderr |
| `exit(code?)` | stop with that status. `try` doesn't catch it. |
| `read_file(path)` / `write_file(path, text)` / `append_file(path, text)` | UTF-8 text files |
| `exists(path)` / `is_dir(path)` / `list_dir(path?)` | the filesystem (`list_dir` is sorted) |
| `make_dir(path)` | make a directory and any missing parents |

Paths are relative to the current directory. A failed read or write is an
ordinary Kiln error (`read_file(): cannot read "x": No such file or directory`),
so `try` handles it. `lines(text)` ignores a single final newline.

All of this goes through a `Host` object (`kiln/host.py`), so an embedder or
test can pass `Interpreter(host=Host(stdin=..., argv=[...]))`. The `kiln test`
runner gives tests an empty stdin, and treats `exit()` in a test as a
failure. Example: `examples/wc.kn`, a word count over `args()` or stdin.

## Notebooks

A `.kn` file with `# %%` lines is a notebook. `python -m kiln notebook f.kn`
runs it cell by cell in one shared `context()` and writes `f.md`: each cell's
title (`# %% Title`), its leading comments as Markdown prose, its code, and
what it printed plus its value (hidden when the cell ends with a `let`). An
error appears in place, with the file's real line numbers, and the remaining
cells still run. `--check` exits 1 if the `.md` is stale, and `-o` picks the
output path. `--safe` runs the cells in a sandbox (see below) that may only
`import`, with a step budget per cell. The tool is a Kiln program (`kiln/notebook.kn`) built on
`context`, `eval`, `try` and **`capture(f, ...args)`**, which runs `f` with
`print` collected and returns `%{value, output}`.

**Figures:** a cell whose value is an SVG image (a string starting `<svg`,
as `draw.svg` makes) is shown as a picture. It is written beside the
Markdown in a directory named after it (`docs/gallery.md`'s go in
`docs/gallery/`, named by cell number and title, like `14-pictures.svg`) and
embedded with a relative link. `--check` compares the figures too, and
reports any `.svg` in that directory that no cell makes any more. Figures
are written by the tool, not the cell, so they work under `--safe`.

**[`docs/tour.md`](docs/tour.md) is a tour of the language** rendered this
way from `docs/tour.kn`, and a test keeps it in sync with what the code
actually prints. **[`docs/gallery.md`](docs/gallery.md)** is its sibling. It
shows the `draw` module with sparklines, a dice histogram, function plots, a
Mandelbrot set, Game of Life gliders and a random walk.

## API reference

**[`docs/api.md`](docs/api.md)** documents every builtin (from
`kiln/builtins.kn`, which re-binds each Python builtin to itself so that its
comments and doctests have somewhere to live), and every export of the prelude and of
the `json`, `random`, `prop` and `draw` modules. It is generated by
`python -m kiln doc`, another tool written in Kiln (`kiln/doc.kn`), from the
modules' own comments:
- The comment block at the top of a file describes the module.
- A comment directly above a `let` describes that definition.
- A `# -- title ---` line starts a section.
- Indented comment lines become code blocks.

The tool imports each module in a sandbox that may only `import`. The
module's export map decides what is public and gives each value's type, and
the source supplies each function's parameters. Each module's coverage is
reported (`documented: draw 30/30`), and a test runs `--check` so the page
can't go stale. Writing it turned up 48 undocumented exports, which now all
have comments.

**Doctests.** `python -m kiln doc --test m.kn...` runs the examples in doc
comments:

```kiln
# The items without repeats, keeping the first of each.
#   uniq([3, 1, 3, 2, 1])                     # -> [3, 1, 2]
#   random.int(r, 5, 4)                       # -> error: empty range
```

- A code block with a line ending in `# -> expected` runs top to bottom,
  in one sandbox per module, with the module already bound to its name.
- Each such line's value must `==` the expected expression. `# -> error:
  text` expects an error whose message contains `text`.
- Lines without an arrow run as setup, so an example has to be runnable as
  written. A block with no arrow is an illustration and isn't run.
- Failures show the file, line, expected value and the value it got.

The builtins, the stdlib and the adventure engine carry 169 examples, and a
test runs them all. The first run caught a wrong sparkline in `draw`'s own
header comment. Documenting the builtins caught three wrong claims of my own
(`num` doesn't read hex, and `assert` returns true), and **`pop([])` crashed
the interpreter** with a Python `IndexError`. That led to a fuzz test
(`tests/test_builtins.py`), which calls every builtin with every 0- to
2-argument combination of awkward values (nil, infinity, a 10^30 int, empty
and non-empty strings, lists and maps). It found five more crashes (`push` on
a string, `floor`/`sin` of infinity, `range(10 ** 30)`, `repeat("", 10 ** 30)`),
and all of them are now catchable Kiln errors.

**[`docs/adventure.md`](docs/adventure.md)** is the adventure engine's
reference, with its world hooks. It is built with `--title "Adventure engine
reference"`, and its examples play *The Last Firing*.

## Kiln running Kiln

```kiln
let ctx = context()                       # a fresh top-level scope (builtins + prelude only)
eval(ctx, "let x = 20")
eval(ctx, "x * 2 + 2")                    # 42: definitions persist in the context
match try(eval, ctx, "x +") {
  %{incomplete: true} -> "needs more input"
  %{report} -> report                     # rendered error, quoting the eval'd source
  %{ok: v} -> repr(v)                     # repr: a value as Kiln source ("quoted" strings)
}
```

`eval(ctx, src, name?)` parses and runs `src` in the context. Errors carry
positions in that source (named `<eval:N>`, or `name`). A context can't see
the caller's variables, but functions and values pass freely both ways. A
syntax error that is only due to input ending early (`1 +`, an open bracket,
an unterminated string) has `incomplete: true`.

**The REPL is written this way.** `python -m kiln` runs `kiln/repl.kn`. Each
entry is evaluated as `<repl:N>` in a context, so the REPL's own variables
are invisible to you. Incomplete input continues on a `...` line (a blank line
gives up and shows the error). Values print with `repr`, and the commands are
`:help`, `:time <code>`, `:load <file>`, `:reset` and `:quit`.

### Sandboxes

```kiln
let box = context(%{allow: ["import"], steps: 100_000})
eval(box, `import "json"`)               # fine: allowed, and the module runs sandboxed too
try(eval, box, `read_file("secrets")`).err   # read_file() is not allowed in this context (needs "files")
try(eval, box, `while true { nil }`).err     # step limit exceeded: ... 100,000 steps ...
try(eval, box, `range(10 ** 9)`).err         # step limit exceeded: range() needs 1,000,000,000 steps ...
```

Passing options to `context` makes a sandbox, and a sandbox **denies by
default**. It only gets the capability groups in `allow`:

| group | unlocks |
| --- | --- |
| `files` | `read_file write_file append_file exists is_dir list_dir make_dir` |
| `stdio` | `read_line read_stdin eprint` |
| `process` | `exit args` |
| `clock` | `now` |
| `import` | the `import` syntax |

Denied builtins still exist, but calling one raises a catchable error that
names the missing group. **Rights only narrow.** `context()` inside a sandbox
gets the sandbox's rights, `context(%{allow: ...})` there gets the
intersection, and a module imported from a sandbox runs over the sandbox's
builtins (and is cached separately from normal imports). `steps` caps each
`eval` at that many calls plus loop iterations, **plus one step per item or
character built** by `range`, `repeat`, `join`, `+` on strings or lists,
interpolation, spreads, and big-integer `*`/`**` (one step per 64 bits). The
cost is checked *before* building, so `range(10 ** 9)` or thirty rounds of
`s = s + s` fail at once instead of exhausting memory. Nested budgets take the
smaller limit, and the inner eval's usage is charged to the outer one, so a
runaway snippet fails reproducibly instead of hanging. The budget applies
while `eval` runs; a function that escapes the sandbox and is called later
runs unmetered. Rights travel with functions: a function made outside, such
as `read_file` itself, keeps its rights when sandboxed code calls it, so
handing one in is a deliberate grant.

Work proportional to data is charged too, so total work stays roughly linear
in the budget:
- Showing, comparing (`==`, `<`), sorting or searching a value costs its
  *size*, counted the way the work is done. `a = [a, a]` repeated 40 times is
  40 steps to build but 2^40 items to print, and printing it is refused for
  exactly that reason.
- A builtin that returns a new string, list or map pays its length. One that
  hands back an argument, like `push`, pays nothing.
- Decimal conversion of big numbers costs extra, since it's superlinear.
- Error messages show values in a bounded form (`[[[…], […]], …`).

`tests/test_escapes.py` lists each attack this closed and what it used to do.
Values nested deeper than Python's stack (30,000 levels of `[[[...]]]`, or
5,000 nested parentheses of source) give a catchable `nested too deeply`
error, in or out of a sandbox.

`python -m kiln --safe [--allow files,import] [--steps N] prog.kn` runs a
whole program this way. `--allow` and `--steps` imply `--safe`.

## Modules

```kiln
let %{describe, area} = import "geometry"    # geometry.kn, next to this file
let json = import "json"                     # falls back to kiln/lib/json.kn
json.stringify(%{shapes: 3})
```

`import "path"` runs a file once per interpreter and evaluates to a map of
its top-level `let`s. Names starting with `_` stay private. Paths resolve
relative to the importing file, then against the standard modules in
`kiln/lib/`, and `.kn` is optional. A module sees builtins and the prelude
but not the importer's globals. Import cycles are an error that shows the
chain (`a.kn -> b.kn -> a.kn`), and errors inside a module show an
`import "..."` frame in the call stack. Because map patterns are strict, a
misspelt destructured import fails at runtime, and `kiln check` catches it
first: it reads the imported module and reports unknown exports (with "did
you mean"), wrong arity for imported functions, and missing modules.

Standard modules (written in Kiln):
- `json`: `parse`, `stringify`, `pretty`. JSON objects become maps and
  `null` becomes `nil`. Errors give the offset: `json: expected ':' at 5, found '1'`.
  `parse` accepts exactly JSON: `01`, `1.`, `-.5` and raw control characters
  in strings are errors, and `tests/test_json_conformance.py` checks it
  against Python's `json` on a corpus and on 800 random texts and near-misses
  (turn 58).
- `random`: a seeded, reproducible generator, `rng(seed)`, with `int(r, lo, hi)`
  (inclusive), `float`, `bool`, `choice`, `shuffle` (returns a copy), `next` and
  `split`. The same seed gives the same numbers everywhere.
- `prop`: property-based testing with shrinking (see below).
- `draw`: text graphics that return strings.
  - `spark(xs)` draws a sparkline.
  - `bars(data, width)` draws labelled bars with eighth-block ends; `data` is
    `[label, value]` pairs or a map.
  - `buckets(xs, n)` and `histogram(xs, n, width)` count values into bins.
  - `plot(fs, x0, x1, cols, rows)` charts functions, with a y axis.
  - `scatter(points, cols, rows)` plots `[x, y]` points.
  - `bitmap(grid)` draws a grid of 0/1, booleans or text.
  - The braille canvas holds 2x4 pixels per character: `canvas(cols, rows)`,
    `dot`, `line`, `path`, `circle`, `is_set` and `render`.
  - Text sheets are for diagrams with readable labels: `sheet(cols, rows)`,
    `put`, `get`, `write`, `hline`, `vline`, `box(s, x, y, w, h, style)` and
    `show`. The box styles are `light`, `heavy`, `double` and `dashed`.
  - Junctions: every line character is four arms (up, right, down and
    left), each light, heavy or double. `joint(old, new)` merges two
    characters arm by arm, so `joint("│", "─")` is `"┼"` and `joint("║", "╶")`
    is `"╟"`. `link(s, x0, y0, x1, y1, weight)` draws a line that merges into
    whatever it crosses or ends on, making tees and corners in any drawing
    order. `table(rows, %{header, style})` builds boxed tables from links.
    Adventure maps use the same merging, so exits join their rooms with tees.
    `route(s, x0, y0, x1, y1, weight, first)` is an L-shaped link: across
    first (`"h"`) or up or down first (`"v"`). It returns the corner.
  - **SVG:** `svg(s)` renders a sheet as an SVG image, and `sheet_of(text)`
    turns any text picture (a map, a table) back into a sheet. Line
    characters are drawn as strokes built from their arms, not with a font,
    so boxes join exactly at any size. Light lines are thin, heavy ones
    thick, and double lines are two strokes that close their corners. Light
    lines meet double ones at the outer stroke. Braille characters are round
    dots, so canvases and plots come out as dot drawings, and block
    characters (`spark`, `bars`) are filled rectangles. Everything else is
    monospace text, and the colours follow light and dark mode.
    **Tags** are a style layer over a sheet: `tag(s, x, y, w, h, name)`
    with a name from `TAGS`: `here` (bold on a tinted background), `lock`
    (red), `note` (an accent colour) or `dim` (grey). `show` ignores them,
    `svg` draws them, and `crop` keeps them. `engine.map_sheet(g, known)`
    is the map as a tagged sheet: your room is `here`, locks are `lock`, Ash
    is a `note`, and rooms not yet seen are `dim`, as in the map at the top
    of the adventure section.
    `paste(dst, src, x, y)` copies one sheet onto another, with spaces
    see-through and tags kept, so tagged pictures compose.
    `animate(sheets, ms)` is one SVG that shows the sheets in turn, `ms`
    milliseconds each, looping (a CSS animation, so it plays as a Markdown
    image; with reduced motion it shows the last frame). A frame can be a
    `[sheet, ms]` pair to hold it for its own time.
    `docs/pictures.kn` draws the pictures in `docs/pictures/` (a test keeps
    them current), including a replay of The Last Firing's best ending:

    ![Kiln's pipeline, drawn by draw.svg](docs/pictures/pipeline.svg)

    ![The Last Firing's best ending, replayed on its map by draw.animate](docs/pictures/the-last-firing-replay.svg)
  - Paths around things: `find_path(cols, rows, from, to, cost)` is Dijkstra's
    algorithm on the grid, with a step costing 1 and a bend 4 more, and
    `cost(x, y)` blocking a cell (nil) or making it dearer. It returns the
    corner points, which `polyline(s, points, weight)` draws. `crop(s)` trims
    a sheet's blank border. Adventure maps use these for every exit that
    isn't a clear straight line. Such a path no longer cuts through a room and
    erases its name, and it leaves by an edge cell no other exit uses:

```text
╔════════════╗     ┌────────────┐     ┌────────────┐
║ Great Hall ╟─────┤   Study    ├─────┤   Vault    │
╚══════╤═════╝     └────────────┘     └──────┬─────┘
       │                                     │
       │ ┌───────────────────────────────────┘
       │ │
┌──────┴─┴───┐
│   Cellar   │
└────────────┘
```

```kiln
let draw = import "draw"
print(draw.table([["lang", "year"], ["Kiln", 2026], ["Lisp", 1958]], %{header: true}))
```

See `examples/modules/` for a two-file program.

## Errors as values, and tests in Kiln

```kiln
let check = fn(age) {
  if type(age) != "number" { error(%{code: "type", got: type(age)}) }   # raise any value
  if age < 0 { error("negative age {age}") }
  age
}
match try(check, "x") {                 # try(f, args...) never raises
  %{ok: n} -> "ok {n}"
  %{value: %{code: "type", got}} -> "wanted a number, got {got}"
  %{err, line} -> "failed on line {line}: {err}"
}
```

`try` returns `%{ok: v}` or `%{err, value, line, file, trace, kind, incomplete, report}`.
`kind` is `"runtime"` or `"syntax"` (only `eval` can raise syntax errors at run
time), and `report` is the full rendering with the snippet and call stack. `assert(c, msg?)`
and `assert_eq(actual, expected, label?)` raise readable errors. `test(name, fn)`
registers a test, and `python -m kiln test [paths]` runs every `*_test.kn`
file and shows failures with source snippets, plus any output the failing
test printed. The prelude's own tests live in `tests/kiln/`, and the Python
suite runs them too.

**Coverage.** `python -m kiln test --coverage [paths]` also reports which
statement lines of the code under test ran: every Kiln file the tests loaded,
except the test files themselves.

```
coverage (statement lines the tests ran):
  kiln/prelude.kn                      94/94    100%
  examples/adventure/engine.kn        278/279    99%   missed: 116
  kiln/lib/draw.kn                    244/244   100%
  ...
```

- It works by wrapping every node compiler while the run lasts
  (`kiln/coverage.py`). The prelude is re-parsed so that it is measured too.
- A line counts when anything on it ran, as in Python's line coverage.
- The first run showed `draw` at 56%, because its charts were tested only
  from Python. It also found untested branches in json (`\b` and `\f`),
  the Lisp, the engine and the prelude.
- The stdlib, the prelude and the Lisp are now at 100%, and a test keeps
  them there.

**Doc examples as tests.** `python -m kiln test --doc [paths]` also runs
the examples in the doc comments of every other `.kn` file under the paths
that has any (the default path is then the whole tree). Each module's
examples are reported as one test, `doc examples (N)`, with the same
messages as `kiln doc --test`.

- With `--coverage`, the examples count too. Since turn 61 they cover the
  prelude, the builtins and every standard module completely on their
  own, and test_coverage holds them there (`python -m kiln test --doc
  --coverage kiln`; add `--missed` to list every missed line rather than
  the first 60 characters' worth). Writing `prop`'s examples showed that
  floats shrank only to the first round number past a failure (1.6 for
  `x < 1.25`). They now halve their way to the boundary: 1.25, or 3.15
  for `x < pi`. Writing json's examples found a bug:
  `\ud83d\ude00`, the JSON for a character beyond U+FFFF, was read as two
  broken characters. It is now one, and a lone half is an error.
- `json.stringify` writes exactly what Python's `json.dumps(v,
  ensure_ascii=False, separators=(",", ":"))` does, and `pretty` what
  `indent=2` does, byte for byte (turn 59: `\b` and `\f` had come out as
  `\u0008` and `\u000c`). tests/test_json_conformance.py checks 300
  random values both ways.
- The examples run from the test runner itself, not through
  `kiln/doc.kn`, so the doc tool's own use of the prelude doesn't count as
  coverage. A test checks that the two runners count and pass the same
  examples in every module.
- Building it found a bug in `kiln doc --test`: examples were evaluated
  under the module's own file name. Under coverage, an example's line 2
  counted as line 2 of the module. Examples are now named
  `<path>#examples`, like a notebook's `#cellN`.

### Property tests

```kiln
let %{ints, lists, tuple, property} = import "prop"

property("take and drop split a list", tuple([lists(ints(-50, 50)), ints(0, 20)]),
  fn([xs, n]) -> [...take(xs, n), ...drop(xs, n)] == xs)
```

A property runs on 100 generated inputs that grow from small to large. It
fails if it returns `false` or raises, so `assert_eq` works inside one. A
failing input is **shrunk** to a minimal counterexample before it's reported:

```
property failed after 28 tests (seed 1)
  input:    [500]   <- shrunk 7 times from [345, -277, -538, 199, ...]
  reason:   returned false
```

- Generators: `ints(lo, hi)`, `floats(lo, hi)`, `bools`, `constant(v)`,
  `one_of(xs)`, `lists(g)`, `tuple([g, ...])`, `record(%{k: g})`, `strings()`,
  `strings_of(alphabet)`, `map_gen(g, f)`, `such_that(g, pred)`, and since
  turn 58 `either([g, ...])` (one of several generators, shrinking toward the
  first), `maps(kg, vg)`, `sized(g, f)` and `recursive(leaf, branch, depth)`
  for nested values such as JSON documents
  and programs. Big values are mostly branches, and leaves get the full
  size at any depth (turn 62). A failing nested value shrinks to a leaf, to one of its own
  sub-values (hoisted out of its container), or within its container. Everything
  built from them, including `map_gen` and `such_that`, shrinks. Lists of
  `ints` also shrink by **trading** between two elements: merging them, or
  moving value so one sits at the bound. That keeps the sum the same, so
  sum-like properties reach a minimal example (`sum(xs) <= 100` over
  `ints(0, 60)` shrinks to `[60, 41]`, not a 13-element list summing to 101).
- Runners: `forall(g, p)` raises on failure, `forall_with(%{runs, seed, max_size}, g, p)`
  takes options, `check(g, p, opts)` returns a result map instead of raising,
  and `property(name, g, p)` registers a test. `sample(g, n)` shows example values.

`tests/kiln/prop_test.kn` checks properties of the prelude, `sort`/`sort_by`
and `json` (round-trips through `stringify`/`parse`/`pretty`).
`tests/kiln/json_test.kn` round-trips nested documents built with
`recursive`, with strings full of escapes, control characters and characters
beyond U+FFFF.

## Errors

Errors quote the source, point at the spot, and show the Kiln call stack
(including frames inside the prelude):

```
error: division by zero
  --> demo.kn:1:22
    |
  1 | let inv = fn(x) -> 1 / x
    |                      ^
call stack (innermost first):
  in inv, called at <prelude>:7:28
  in map, called at demo.kn:2:22
  in f, called at demo.kn:3:2
```

Runaway recursion stops at 2,000 nested calls with a `stack overflow` error
(repeated frames are collapsed), and a misspelt name suggests the closest
match: `undefined name 'totl' (did you mean 'total'?)`.

## Static checking

`python -m kiln check [paths]` (directories are searched for `*.kn`) reads
programs without running them. It reports with the same snippets and carets.

- **errors:** undefined names (with suggestions), use before `let`, `break` /
  `continue` outside a loop, and calls with the wrong number of arguments to a
  known function (yours, the prelude's or a builtin's).
- **warnings:** match arms after a catch-all arm, a name repeated in one pattern,
  and unused local variables, loop variables or match bindings (a `_` prefix
  silences these; parameters and top-level names are exempt). Also
  **unreachable code**: a statement after a `return`/`break`/`continue`, a call
  to the builtin `error()`/`exit()`, an `if`/`else` or `match` whose every
  branch does one of those (`unreachable code: control always leaves at the
  'return' on line 2`), or a `while true` loop with no `break` of its own
  (`control never gets past the 'while true' on line 2, which has no break`).

The warnings are tested against real runs too (`tests/test_check_warnings.py`):
- **Unreachable:** every line of a generated program carries a `mark(k)`
  call, and no line warned unreachable may ever run.
- **Unused:** the compiler's `let` and variable-read code are swapped for
  tracing versions, and no variable warned unused may ever be read.

The unused test found the checker warning about variables that *were* read:
a closure called before an enclosing function's own `let` of the same name
reads the outer binding, but the checker had credited the later one. Reads
like that are now settled per call site, as for too-early calls.

Scoping follows the runtime: straight-line code sees only earlier `let`s, but
a function body sees everything its enclosing scopes define, since it runs
later. So mutual recursion is fine, while `print(y); let y = 1` is not.

That "later" can come too soon. In `let f = fn() -> b; f(); let b = 1`, f's
body may mention `b`, but `f()` runs it before `b` exists. The checker follows
calls through named functions and reports `f() is called before 'b' is
defined: its body uses 'b' on line 1`. If an outer `b` exists in the
meantime, the call is fine. Since turn 62 a function literal called on the
spot, `(fn() -> b)()`, is judged the same way, since it runs now. Its argument
count is checked too, and in `let z = (fn() -> z)()` the body reads the outer
`z`, so an otherwise unread new `z` is reported unused.

A function literal has no name, so since turn 63 these messages call it by
the line it starts on: `the function on line 3 takes 1 arg, got 2`.

`tests/test_check_timing.py` (turn 63) checks the other side: 400 random
programs of top-level values and functions, defined in random orders, with
calls mixed in. About four in five fail at run time with "undefined name", and
the checker must report an error for exactly those. The failing name is often
reached through a chain of calls, which the checker reports as `(through f2 ->
f0)`. With the checker's too-early analysis switched off, 130 of them
disagree.

`tests/test_check_programs.py` runs `kiln check` on 300 random well-typed
programs from `tests/kiln/programs.kn`. They use nested `let`s that shadow,
lambdas called on the spot, `for`, guarded `match`, interpolation and lists.
No errors are allowed, and the unused-binding warnings must be exactly the
ones the program tree implies. It found the immediately-called case above.
`tests/kiln/programs_test.kn` runs the same kind of program with `eval` and
compares the result with a direct evaluator of the tree.

A test makes sure the checker is right about names:
`tests/test_check_agrees.py` generates scope-heavy programs where every line
runs and requires `kiln check` to report a scope error exactly when running
the program hits one, with no false alarms and nothing missed. Its first run
found the too-early call, which the checker had been missing (17 of 3,000
programs). A second generator does the same for **argument counts**.
Its programs define, alias (`let g = f`) and shadow functions, and call them
directly, through pipes and through the prelude. Arity follows the same
timing as names:
- With `let f = fn(a) -> a` outside, a function body that calls `f(1)` before
  its own `let f = fn(a, b)` is calling the outer `f`, and is judged by its
  arity.
- A call inside a function, to a name whose meaning depends on when the
  function runs, is judged at each place the function is called.
- An alias carries its target's arity. The exit status is 1 if there are errors. Every `.kn` file in this repo checks
clean, and a test keeps it that way.

Running a file or `-e` snippet checks it first. If there are **errors** (not
warnings), the program doesn't run and the errors are shown instead.
`--no-check` skips this. The REPL and `kiln test` don't pre-check.

## Profiling

`python -m kiln --profile file.kn` (or with `-e`) runs the program, then prints
time per *Kiln* function to stderr, with source positions:

```
profile: 66,373 calls to 29 functions in 464.4 ms
    self ms self %  total ms     calls  function
      81.44  17.5%     90.05     1,800  string  (kiln/lib/json.kn:90:16)
      69.88  15.0%    276.41     1,801  value  (kiln/lib/json.kn:128:15)
```

`self` excludes callees, and `total` counts recursion once. Builtins show as
`(builtin)`. The prelude's own loading isn't profiled.

## How it runs

Kiln source is parsed into an AST, and each node is compiled **once**, on
first use, into a Python closure (`kiln/compiler.py`). Running a program calls
those closures, so there is no per-node dispatch at run time. Choices that
don't depend on runtime values are made at compile time: the operator's fast
numeric path, plain-name `let`s and parameters, compiled match patterns,
leaving out the scope of a block that declares nothing, and `return` in
**tail position** (the last statement of a function body, or of an if-branch
or match arm there) compiled to just its value. A `return` anywhere else
unwinds with an exception.

`python3 bench/run.py [other-checkout]` times six workloads (recursion,
loops, collections, json, match). Pass a worktree of an older commit to
compare. The test suite is the language's spec, and the compiler passes it
unchanged.

## Layout

| file | role |
| --- | --- |
| `kiln/lexer.py` | source → tokens |
| `kiln/parser.py` | tokens → AST (recursive descent; grammar in the docstring) |
| `kiln/ast.py` | AST node dataclasses |
| `kiln/interpreter.py` | environments, values, builtins, calls, modules |
| `kiln/compiler.py` | AST → Python closures (how programs actually run) |
| `kiln/prelude.kn` | standard library written in Kiln, loaded at startup |
| `kiln/lib/*.kn` | standard modules for `import` (written in Kiln): `json`, `random`, `prop`, `draw` |
| `kiln/errors.py` | `Pos` (line + column + file), error classes, rendering |
| `kiln/testing.py` | the `kiln test` runner |
| `kiln/coverage.py` | line coverage for `kiln test --coverage` |
| `kiln/profiler.py` | the `--profile` per-function profiler |
| `kiln/checker.py` | the `kiln check` static pass (scopes, arity, match arms, unused names) |
| `kiln/host.py` | the outside world: args, stdin, stderr, files, exit, clock |
| `kiln/repl.kn` | the REPL, written in Kiln on `context()`/`eval()` |
| `kiln/notebook.kn` | `kiln notebook`, written in Kiln on `context()`/`eval()`/`capture()` |
| `kiln/doc.kn` → `docs/api.md` | `kiln doc`, the API reference generator and doctest runner, written in Kiln |
| `docs/adventure.md` | the adventure engine's reference, from `examples/adventure/engine.kn` |
| `docs/tour.kn` → `docs/tour.md` | the language tour, as a notebook |
| `docs/gallery.kn` → `docs/gallery.md` | text graphics with `draw`, as a notebook (figures in `docs/gallery/`) |
| `docs/pictures.kn` → `docs/pictures/*.svg` | the maps and diagrams as SVG, via `draw.svg` |
| `kiln/__main__.py` | CLI and REPL |
| `bench/run.py` | micro-benchmarks |
