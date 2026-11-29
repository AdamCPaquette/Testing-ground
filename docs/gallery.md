A gallery of text graphics, drawn by Kiln. Like the tour, this file is a
notebook: `python -m kiln notebook docs/gallery.kn` runs it and writes
docs/gallery.md, and a test re-runs it with `--check`. Every picture below is
a string built by `kiln/lib/draw.kn`, which is itself written in Kiln.
Braille characters give each text cell 2x4 pixels.

## Sparklines

One block character per number. Here are the first Fibonacci numbers, and a
day of made-up temperatures.

```kiln
let draw = import "draw"
let fib = fn(n) -> if n < 2 { n } else { fib(n - 1) + fib(n - 2) }
print(draw.spark(map(range(16), fib)))
print(draw.spark([11, 10, 9, 9, 10, 13, 16, 19, 21, 22, 22, 20, 17, 14, 12]))
```

```text
▁▁▁▁▁▁▁▁▁▁▂▂▃▄▅█
▂▂▁▁▂▃▅▆▇██▇▅▄▃
```

## Bar charts

Letter frequencies in a pangram, the five most common, drawn with eighth-block
characters so bar ends are smooth.

```kiln
let text = "sphinx of black quartz judge my vow and the quick brown fox jumps over the lazy dog"
let counts = tally(filter(chars(text), fn(ch) -> ch != " "))
let top = take(sort_by(entries(counts), fn([ch, n]) -> [-n, ch]), 5)
print(draw.bars(top, 30))
```

```text
o │██████████████████████████████ 6
a │████████████████████ 4
e │████████████████████ 4
u │████████████████████ 4
d │███████████████ 3
```

## A histogram

The sum of three dice, rolled 2000 times with a seeded generator: the bell
curve appears on its own.

```kiln
let random = import "random"
let r = random.rng(2026)
let rolls = map(range(2000), fn(_i) -> random.int(r, 1, 6) + random.int(r, 1, 6) + random.int(r, 1, 6))
print(draw.bars(map(range(3, 19), fn(s) -> [s, count(rolls, fn(x) -> x == s)]), 36))
```

```text
3  │█▍ 11
4  │███▋ 29
5  │█████▉ 47
6  │██████████▋ 86
7  │█████████████████▊ 143
8  │██████████████████████▍ 180
9  │█████████████████████████▊ 207
10 │████████████████████████████████████ 290
11 │███████████████████████████████▋ 255
12 │█████████████████████████████▏ 235
13 │██████████████████████▌ 181
14 │████████████████▉ 136
15 │█████████████▊ 111
16 │██████▋ 53
17 │███▍ 27
18 │█▏ 9
```

## Plotting functions

`plot` samples each function once per pixel column and picks a y range that
fits. `sin`, `cos`, `pi` and `tau` arrived with the draw module.

```kiln
print(draw.plot([sin, cos], 0, tau, 60, 10))
```

```text
 1.0 ┤⠉⠉⠑⠒⠤⣀⠀⠀⠀⢀⡠⠔⠒⠉⠉⠉⠉⠑⠒⠤⣀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⣀⠤⠒⠊⠉⠉
     ┤⠀⠀⠀⠀⠀⠀⢉⠦⣊⠁⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠑⠢⡀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⣀⠔⠉⠀⠀⠀⠀⠀⠀
     ┤⠀⠀⠀⠀⢀⠔⠁⠀⠀⠑⢄⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠈⠑⢄⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⡠⠊⠀⠀⠀⠀⠀⠀⠀⠀⠀
     ┤⠀⠀⡠⠊⠁⠀⠀⠀⠀⠀⠀⠑⢄⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠑⢄⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⡠⠊⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀
     ┤⢠⠊⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠑⢄⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠑⢄⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⡠⠊⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀
     ┤⠁⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠑⢄⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠑⢄⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⡠⠊⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⡠⠊
     ┤⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠑⢄⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠑⢄⠀⠀⠀⠀⠀⠀⠀⡠⠊⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⢀⡠⠊⠀⠀
     ┤⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠑⠤⡀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠑⢄⡀⠀⢀⠤⠊⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⢀⠔⠁⠀⠀⠀⠀
     ┤⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠈⠢⢄⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⡨⠶⢅⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⢀⡠⠒⠁⠀⠀⠀⠀⠀⠀
-1.0 ┤⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠉⠒⠢⠤⣀⣀⣀⣀⠤⠔⠒⠉⠀⠀⠀⠉⠒⠤⢄⣀⣀⣀⣀⠤⠔⠊⠁⠀⠀⠀⠀⠀⠀⠀⠀⠀
     └────────────────────────────────────────────────────────────
      0                                                       6.28
```

## A damped spring

```kiln
print(draw.plot([fn(t) -> exp(-t / 3) * cos(3 * t)], 0, 10, 60, 8))
```

```text
  1.0 ┤⠑⡄⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀
      ┤⠀⢱⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀
      ┤⠀⠀⢇⠀⠀⠀⠀⠀⠀⠀⠀⡠⠒⢄⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀
      ┤⠀⠀⠸⡀⠀⠀⠀⠀⠀⠀⡰⠁⠀⠀⠱⡀⠀⠀⠀⠀⠀⠀⠀⡠⠤⠤⣀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀
      ┤⠀⠀⠀⢇⠀⠀⠀⠀⠀⡰⠁⠀⠀⠀⠀⠱⡀⠀⠀⠀⠀⢀⠜⠀⠀⠀⠀⠑⢄⠀⠀⠀⠀⢀⠤⠒⠉⠉⠉⠒⠤⣀⡀⠀⢀⣀⡠⠤⠒⠒⠒⠒⠤⠤⣀⣀⣀⣀⡠⠤
      ┤⠀⠀⠀⠸⡀⠀⠀⠀⢠⠃⠀⠀⠀⠀⠀⠀⠑⡄⠀⠀⡠⠃⠀⠀⠀⠀⠀⠀⠀⠉⠒⠒⠊⠁⠀⠀⠀⠀⠀⠀⠀⠀⠈⠉⠁⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀
      ┤⠀⠀⠀⠀⢣⠀⠀⢀⠎⠀⠀⠀⠀⠀⠀⠀⠀⠈⠑⠉⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀
-0.71 ┤⠀⠀⠀⠀⠀⢣⣀⠎⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀
      └────────────────────────────────────────────────────────────
       0                                                         10
```

## Lines and circles

Free drawing on a canvas, in pixel coordinates: a star of lines inside a
circle.

```kiln
let c = draw.canvas(30, 12)
let [cx, cy, radius] = [30, 24, 22]
draw.circle(c, cx, cy, radius)
let corners = map(range(5), fn(i) -> {
  let a = tau * i / 5 - pi / 2
  [cx + radius * cos(a), cy + radius * sin(a)]
})
draw.path(c, map([0, 2, 4, 1, 3, 0], fn(i) -> corners[i]))
print(draw.render(c))
```

```text
⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⢀⣀⠤⠤⡤⠤⢄⣀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀
⠀⠀⠀⠀⠀⠀⠀⠀⣠⠒⠉⠁⠀⠀⡸⠸⡀⠀⠀⠉⠑⢢⡀⠀⠀⠀⠀⠀⠀⠀
⠀⠀⠀⠀⠀⠀⡠⠊⠀⠀⠀⠀⠀⢠⠃⠀⢣⠀⠀⠀⠀⠀⠈⠢⡀⠀⠀⠀⠀⠀
⠀⠀⠀⠀⠀⡔⠁⠀⠀⠀⠀⠀⠀⡎⠀⠀⠈⡆⠀⠀⠀⠀⠀⠀⠑⡄⠀⠀⠀⠀
⠀⠀⠀⠀⢸⠶⡒⠒⠒⠒⠒⠒⡺⠒⠒⠒⠒⠺⡒⠒⠒⠒⠒⠒⡲⢾⠀⠀⠀⠀
⠀⠀⠀⠀⡇⠀⠈⠒⢄⠀⠀⢀⠇⠀⠀⠀⠀⠀⢣⠀⠀⢀⠔⠊⠀⠀⡇⠀⠀⠀
⠀⠀⠀⠀⡇⠀⠀⠀⠀⠉⠢⣜⠀⠀⠀⠀⠀⠀⢘⡤⠊⠁⠀⠀⠀⠀⡇⠀⠀⠀
⠀⠀⠀⠀⢱⠀⠀⠀⠀⠀⢰⠁⠑⠢⡀⠀⡠⠔⠁⢱⠀⠀⠀⠀⠀⢰⠁⠀⠀⠀
⠀⠀⠀⠀⠈⢆⠀⠀⠀⢀⠇⠀⠀⣀⠜⠙⢄⡀⠀⠀⢇⠀⠀⠀⢀⠎⠀⠀⠀⠀
⠀⠀⠀⠀⠀⠀⠣⡀⠀⡜⢀⠤⠊⠀⠀⠀⠀⠈⠢⢄⠘⡄⠀⡠⠃⠀⠀⠀⠀⠀
⠀⠀⠀⠀⠀⠀⠀⠈⠲⣓⠁⠀⠀⠀⠀⠀⠀⠀⠀⠀⢑⡳⠊⠀⠀⠀⠀⠀⠀⠀
⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠉⠑⠒⠤⠤⠤⠤⠔⠒⠉⠁⠀⠀⠀⠀⠀⠀⠀⠀⠀
```

## The Mandelbrot set

Plain characters this time, shaded by how fast each point escapes.

```kiln
let shades = " .:-=+*#%@"
let escape = fn(x0, y0) {
  let [x, y, i] = [0, 0, 0]
  while i < 30 and x * x + y * y <= 4 {
    let t = x * x - y * y + x0
    y = 2 * x * y + y0
    x = t
    i = i + 1
  }
  i
}
for row in range(16) {
  let y = -1.2 + (row + 0.5) * 2.4 / 16
  print(join(map(range(64), fn(col) -> {
    let i = escape(-2.1 + col * 2.7 / 63, y)
    if i == 30 { "@" } else { shades[floor(i / 30 * 9)] }
  }), ""))
}
```

```text
                                       .....:.......            
                                 ...........::===:.......       
                            .............::-@@@@+#:........     
                        ..........:--=::+--=*@@@*=--=::::::..   
                   ..............::-=@@@@@@@@@@@@@@@@@@@@+:.... 
           ........:-::::=::::::-+@@@@@@@@@@@@@@@@@@@@@@@@*=:...
     ............:::-=@@@@@@@@--@@@@@@@@@@@@@@@@@@@@@@@@@@@@....
   ..........:::-@**@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@:.....
   ..........:::-@**@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@:.....
     ............:::-=@@@@@@@@--@@@@@@@@@@@@@@@@@@@@@@@@@@@@....
           ........:-::::=::::::-+@@@@@@@@@@@@@@@@@@@@@@@@*=:...
                   ..............::-=@@@@@@@@@@@@@@@@@@@@+:.... 
                        ..........:--=::+--=*@@@*=--=::::::..   
                            .............::-@@@@+#:........     
                                 ...........::===:.......       
                                       .....:.......            
```

## The Game of Life

A glider on a small wrapping board, drawn with `bitmap`, which turns a grid
into braille. Every four generations it moves one cell down and right; here
are generations 0, 4, 8, ... 24.

```kiln
let size = 12
let board = map(range(size), fn(y) -> map(range(size), fn(x) -> contains([[1, 0], [2, 1], [0, 2], [1, 2], [2, 2]], [x, y])))
let neighbours = fn(b, x, y) -> count(
  [[-1, -1], [0, -1], [1, -1], [-1, 0], [1, 0], [-1, 1], [0, 1], [1, 1]],
  fn([dx, dy]) -> b[(y + dy + size) % size][(x + dx + size) % size])
let step = fn(b) -> map(range(size), fn(y) -> map(range(size), fn(x) -> {
  let n = neighbours(b, x, y)
  n == 3 or (n == 2 and b[y][x])
}))
let frames = [board]
for _i in range(24) { push(frames, step(frames[len(frames) - 1])) }
let pictures = map(range(0, 25) |> filter(fn(g) -> g % 4 == 0), fn(g) -> lines(draw.bitmap(frames[g])))
for r in range(len(pictures[0])) {
  print(join(map(pictures, fn(p) -> p[r]), "  "))
}
```

```text
⠬⠆⠀⠀⠀⠀  ⢀⣢⠀⠀⠀⠀  ⠀⠠⡀⠀⠀⠀  ⠀⠀⡀⠀⠀⠀  ⠀⠀⠀⠀⠀⠀  ⠀⠀⠀⠀⠀⠀  ⠀⠀⠀⠀⠀⠀
⠀⠀⠀⠀⠀⠀  ⠀⠀⠀⠀⠀⠀  ⠀⠉⠁⠀⠀⠀  ⠀⠐⠚⠀⠀⠀  ⠀⠀⠬⠆⠀⠀  ⠀⠀⢀⣢⠀⠀  ⠀⠀⠀⠠⡀⠀
⠀⠀⠀⠀⠀⠀  ⠀⠀⠀⠀⠀⠀  ⠀⠀⠀⠀⠀⠀  ⠀⠀⠀⠀⠀⠀  ⠀⠀⠀⠀⠀⠀  ⠀⠀⠀⠀⠀⠀  ⠀⠀⠀⠉⠁⠀
```

## Mapping an adventure

The text-adventure engine in `examples/adventure/` lays rooms out on a grid
by following their compass exits, then draws them on a text `sheet` with
boxes and lines, and exits join their rooms with tees (`draw.join_at`).
This is the whole of *The Last Firing*. Dashed lines are
stairs, × marks an exit that is still locked, and the `c` on
the Glaze Room is Ash, the cat who wanders the game. In the game, the `map`
command draws only the rooms you've visited, with `?` for the ones beyond.

```kiln
let engine = import "../examples/adventure/engine"
let %{world} = import "../examples/adventure/game"
print(engine.world_map(world))
```

```text
┌────────────────┐
│ The Kiln Shed  │
└────────┬───────┘
         │
         ×
         │
┌────────┴───────┐
│    The Yard    │
└────────┬───────┘
         │
         │
         │
╔════════╧═══════╗     ┌──────────────c─┐
║   The Studio   ╟─────┤ The Glaze Room │
╚════════╤═══════╝     └────────────────┘
         ╎
         ×
         ╎
┌────────┴───────┐
│   The Cellar   │
└────────────────┘
```

## Tables and junctions

Every box-drawing character is four arms (up, right, down, left), each
light, heavy or double. `draw.joint` merges two characters arm by arm, and
`draw.link` draws lines that merge into whatever they cross, so `table` is
just text plus links. Here is a table of joints, made with a table: each
cell is the row's line drawn over the column's.

```kiln
let across = ["─", "━", "═", "╶", "┬"]
let down = ["│", "┃", "║", "╵", "┤"]
let rows = [["over", ...down]]
for h in across { push(rows, [h, ...map(down, fn(v) -> draw.joint(v, h))]) }
print(draw.table(rows, %{header: true}))
# The same links make diagrams. Kiln's pipeline, with the checker off to one side:
let s = draw.sheet(52, 7)
let label = fn(x, y, w, text) -> draw.write(s, x + (w - len(text)) // 2, y + 1, text)
for [x, text] in [[0, "source"], [13, "tokens"], [26, "AST"], [39, "closures"]] {
  draw.box(s, x, 0, 12, 3, if text == "closures" { "double" } else { "light" })
  label(x, 0, 12, text)
}
for x in [11, 24, 37] { draw.link(s, x, 1, x + 2, 1, "light") }
draw.box(s, 24, 4, 16, 3, "heavy")
label(24, 4, 16, "kiln check")
draw.link(s, 31, 2, 31, 4, "heavy")
print(draw.show(s))
```

```text
┌──────┬───┬───┬───┬───┬───┐
│ over │ │ │ ┃ │ ║ │ ╵ │ ┤ │
╞══════╪═══╪═══╪═══╪═══╪═══╡
│ ─    │ ┼ │ ╂ │ ╫ │ ┴ │ ┼ │
│ ━    │ ┿ │ ╋ │ ╋ │ ┷ │ ┿ │
│ ═    │ ╪ │ ╬ │ ╬ │ ╧ │ ╪ │
│ ╶    │ ├ │ ┠ │ ╟ │ └ │ ┼ │
│ ┬    │ ┼ │ ╀ │ ┼ │ ┼ │ ┼ │
└──────┴───┴───┴───┴───┴───┘
┌──────────┐ ┌──────────┐ ┌──────────┐ ╔══════════╗
│  source  ├─┤  tokens  ├─┤   AST    ├─╢ closures ║
└──────────┘ └──────────┘ └────┰─────┘ ╚══════════╝
                               ┃
                        ┏━━━━━━┻━━━━━━━┓
                        ┃  kiln check  ┃
                        ┗━━━━━━━━━━━━━━┛
```

## A second map

*The Keeper's Light*, the engine's second game, is a ring of rooms round a
cove with a tower going up. Its sea cave has a passage that comes out in
the boathouse, which isn't in line with it, so the map draws that exit as
an L-shaped `draw.route` with a tee at each end.

```kiln
let lighthouse = import "../examples/adventure/lighthouse"
print(engine.world_map(lighthouse.world))
```

```text
┌────────────────┐
│ The Lamp Room  │
└────────┬───────┘
         ╎
         ╎
         ╎
┌────────┴───────┐
│ The Lighthouse │
└────────┬───────┘
         │
         │
         │
┌────────┴───────┐     ┌────────────────┐
│ The Cliff Path ├─────┤  The Cottage   │
└────────┬───────┘     └────────┬───────┘
         │                      │
         │                      │
         │                      │
╔════════╧═══════╗     ┌────────┴───────┐     ┌────────────────┐
║   The Beach    ╟─────┤   The Jetty    ├──×──┤ The Boathouse  │
╚════════╤═══════╝     └────────────────┘     └────────┬───────┘
         ╎                                             │
         ╎                                             │
         ╎                                             │
┌────────┴───────┐                                     │
│  The Sea Cave  ├─────────────────────────────────────┘
└────────────────┘
```

## A random walk

A thousand steps with a seeded generator, as a sparkline of every 20th
position and as a scatter plot of the whole path.

```kiln
let walker = random.rng(7)
let pos = [0]
for _i in range(1000) { push(pos, pos[len(pos) - 1] + random.choice(walker, [-1, 1])) }
print(draw.spark(map(filter(range(1001), fn(i) -> i % 20 == 0), fn(i) -> pos[i])))
print(draw.scatter(map(enumerate(pos), fn([i, p]) -> [i, p]), 50, 6))
```

```text
▁▁▁▁▃▄▄▅▄▅▅▆▇▆▆▆▆▇▆▅▆▆▇▇▇██████▇▆▆▆▆▇▇▇▆▅▅▆▅▅▆▇▇▇▆▆
⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⢀⣀⠀⣠⣷⢿⣄⢦⢶⡀⠀⠀⠀⠀⠀⣀⠀⠀⠀⠀⠀⠀⠀⠀⠀⢠⡄⠀⠀
⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⢠⣠⢶⠟⡆⣠⣶⢶⣦⢀⣠⡾⠙⠛⠋⠀⠀⠙⠀⠀⠓⠳⣦⣀⣶⣼⠛⣴⢦⠀⠀⣀⠀⠀⢠⠞⠋⠻⠶⣆
⠀⠀⠀⠀⠀⠀⢀⣀⢀⣠⠏⠉⠀⠀⠙⠋⠀⠀⠘⠛⠉⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠈⠉⠀⠁⠀⠀⠘⢳⠾⠋⣧⣶⠞⠀⠀⠀⠀⠈
⠀⠀⠀⠀⢀⣦⠏⠛⠏⠙⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠉⠀⠀⠀⠀⠀⠀⠀
⣀⢀⠀⢠⠞⠈⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀
⠿⡾⢦⠟⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀
```

## Pictures

`draw.svg` turns a text sheet into an SVG image: line characters become
strokes that join exactly, braille becomes round dots, block characters
become filled bars, and everything else stays text. A notebook cell whose
value is an SVG is shown as a picture, saved beside this file in
`docs/gallery/`. Here are the random walk's sparkline and plot, and the
Keeper's Light map, composed on one sheet with `draw.paste`. The map is
`engine.map_sheet`, so it keeps its tags: the tinted room is where a new
game starts, and the × is the barred boathouse door.

```kiln
let walk = draw.sheet_of(join([
  draw.spark(map(filter(range(1001), fn(i) -> i % 20 == 0), fn(i) -> pos[i])),
  draw.scatter(map(enumerate(pos), fn([i, p]) -> [i, p]), 50, 6),
], "\n"))
let lighthouse_map = engine.map_sheet(engine.new_game(lighthouse.world), keys(lighthouse.world.rooms))
let page = draw.sheet(max([walk.cols, lighthouse_map.cols]), walk.rows + 1 + lighthouse_map.rows)
draw.paste(page, walk, 0, 0)
draw.paste(page, lighthouse_map, 0, walk.rows + 1)
draw.svg(page)
```

![Pictures](gallery/14-pictures.svg)

## Life, animated

`draw.animate` makes one SVG from several sheets and shows them in turn:
here every generation of the glider from the Game of Life cell, 0.2 s
each, looping. A live cell is `██`, which `svg` draws as a filled square,
inside a box, and the generation number is written along the bottom.

```kiln
let life_frame = fn(gen) {
  let s = draw.box(draw.sheet(2 * size + 2, size + 2), 0, 0, 2 * size + 2, size + 2, "light")
  for y in range(size) {
    for x in range(size) {
      if frames[gen][y][x] { draw.write(s, 1 + 2 * x, 1 + y, "██") }
    }
  }
  draw.write(s, 2, size + 1, " generation {gen} ")
}
draw.animate(map(range(len(frames)), life_frame), 200)
```

![Life, animated](gallery/15-life-animated.svg)
