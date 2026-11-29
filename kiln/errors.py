"""Error types, source positions, and pretty error rendering.

Every token carries a `Pos`, which *is* its line number (an int subclass, so
older code comparing or printing lines keeps working) plus a column and the
name of the source it came from. Errors carry the Pos where they happened and
a Kiln-level call stack collected as they propagate through function calls.

`str(err)` stays compact ("line 3: division by zero"); `err.render()` gives
the full report with a source snippet, a caret, and the call stack.
"""

# Source text by name, so errors can quote the offending line. Registered by
# the lexer; names look like "<input>", "<prelude>", "<repl:3>" or a path.
SOURCES = {}


class Pos(int):
    def __new__(cls, line, col=0, file="<input>"):
        p = super().__new__(cls, line)
        p.col, p.file = col, file
        return p

    @property
    def line(self):
        return int(self)

    def where(self):
        return f"{self.file}:{int(self)}:{self.col + 1}"

    # Print as a plain line number in messages; repr shows the full position.
    __str__ = int.__repr__
    __format__ = int.__format__

    def __repr__(self):
        return f"Pos({self.where()})"


class Frame:
    """One call on the Kiln call stack: `name` was called at `pos`."""
    def __init__(self, name, pos):
        self.name, self.pos = name, pos


class KilnError(Exception):
    kind = "error"

    def __init__(self, msg, pos=None):
        super().__init__(msg)
        self.msg, self.pos, self.trace = msg, pos, []

    @classmethod
    def at(cls, pos, msg):
        return cls(msg, pos if isinstance(pos, int) and pos else None)

    def __str__(self):
        return f"line {int(self.pos)}: {self.msg}" if self.pos else self.msg

    def render(self, max_frames=12):
        out = [f"{self.kind}: {self.msg}"]
        if self.pos:
            out += _snippet(self.pos)
        frames = _collapse(self.trace)
        if frames:
            out.append("call stack (innermost first):")
            shown = frames[:max_frames]
            for name, pos, repeat in shown:
                times = f"  (x{repeat})" if repeat > 1 else ""
                site = f"called at {_where(pos)}" if pos else "called by a builtin"
                out.append(f"  in {name}, {site}{times}")
            if len(frames) > max_frames:
                out.append(f"  ... {len(frames) - max_frames} more")
        return "\n".join(out)


class KilnSyntaxError(KilnError):
    kind = "syntax error"


class KilnRuntimeError(KilnError):
    kind = "error"


def _where(pos):
    return pos.where() if isinstance(pos, Pos) else f"line {pos}"


def _snippet(pos):
    out = [f"  --> {_where(pos)}"]
    src = SOURCES.get(getattr(pos, "file", None))
    if src is None:
        return out
    lines = src.split("\n")
    n = int(pos)
    if not 1 <= n <= len(lines):
        return out
    text = lines[n - 1].replace("\t", " ")
    gutter = " " * len(str(n))
    col = getattr(pos, "col", 0)
    out += [f"  {gutter} |", f"  {n} | {text}", f"  {gutter} | {' ' * col}^"]
    return out


def _collapse(trace):
    """Merge runs of identical frames, so deep recursion stays readable."""
    frames = []
    for f in trace:
        key = (f.name, getattr(f.pos, "file", None), int(f.pos or 0), getattr(f.pos, "col", 0))
        if frames and frames[-1][3] == key:
            frames[-1][2] += 1
        else:
            frames.append([f.name, f.pos, 1, key])
    return [(name, pos, n) for name, pos, n, _ in frames]
