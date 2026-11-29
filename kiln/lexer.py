"""Turns source text into a flat list of tokens."""
from dataclasses import dataclass
from .errors import KilnSyntaxError, Pos, SOURCES   # re-exported for older imports


@dataclass
class Token:
    kind: str   # NUM, STR, TSTR (interpolated string), IDENT, KW, OP, EOF
    value: object
    line: Pos   # an int (the line number) that also knows its column and file

    def __repr__(self):
        return f"{self.kind}({self.value!r})@{self.line}"


KEYWORDS = {"let", "fn", "if", "else", "while", "return", "true", "false", "nil", "and", "or", "not",
            "for", "in", "break", "continue", "match", "import"}
TWO_CHAR = {"==", "!=", "<=", ">=", "->", "|>", "%{"}
ONE_CHAR = set("+-*/%<>=(){}[],;:.|")


def tokenize(src: str, file: str = "<input>"):
    SOURCES[file] = src
    return _Scanner(src, file).scan(len(src))


class _Scanner:
    """Walks one source buffer. String interpolation re-enters `scan` on a
    sub-range of the *same* buffer, so tokens inside `"{...}"` get exact
    lines and columns for free."""

    ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "0": "\0", '"': '"', "\\": "\\", "{": "{", "}": "}"}

    def __init__(self, src, file):
        self.src, self.file = src, file
        self.i, self.line, self.line_start = 0, 1, 0

    def at(self, k):
        return Pos(self.line, k - self.line_start, self.file)

    def newline_at(self, k):
        self.line += 1
        self.line_start = k + 1

    def scan(self, end):
        src, tokens = self.src, []
        while self.i < end:
            i, c = self.i, src[self.i]
            if c == "\n":
                self.newline_at(i)
                self.i += 1
            elif c.isspace():
                self.i += 1
            elif c == "#":
                while self.i < end and src[self.i] != "\n":
                    self.i += 1
            elif c.isdigit():
                j = i
                while j < end and (src[j].isdigit() or src[j] == "_"):
                    j += 1
                if j < end - 1 and src[j] == "." and src[j + 1].isdigit():
                    j += 1
                    while j < end and src[j].isdigit():
                        j += 1
                    tokens.append(Token("NUM", float(src[i:j].replace("_", "")), self.at(i)))
                else:
                    tokens.append(Token("NUM", int(src[i:j].replace("_", "")), self.at(i)))
                self.i = j
            elif c.isalpha() or c == "_":
                j = i
                while j < end and (src[j].isalnum() or src[j] == "_"):
                    j += 1
                word = src[i:j]
                tokens.append(Token("KW" if word in KEYWORDS else "IDENT", word, self.at(i)))
                self.i = j
            elif c == '"':
                tokens.append(self.string(end))
            elif src[i:i + 3] == "...":
                tokens.append(Token("OP", "...", self.at(i)))
                self.i += 3
            elif src[i:i + 2] in TWO_CHAR and i + 2 <= end:
                tokens.append(Token("OP", src[i:i + 2], self.at(i)))
                self.i += 2
            elif c in ONE_CHAR:
                tokens.append(Token("OP", c, self.at(i)))
                self.i += 1
            else:
                raise KilnSyntaxError.at(self.at(i), f"unexpected character {c!r}")
        tokens.append(Token("EOF", None, self.at(self.i)))
        return tokens

    def string(self, end):
        """A string literal. Without `{...}` holes it is a STR token; with
        holes it is a TSTR whose value is a list of str and token lists."""
        src, start = self.src, self.at(self.i)
        j, parts, buf = self.i + 1, [], []
        while j < end and src[j] != '"':
            if src[j] == "\\" and j + 1 < end:
                if src[j + 1] not in self.ESCAPES:
                    # Unknown escapes used to pass through silently, which turned
                    # "\r" into "r" (turn 9). Now they're an error.
                    raise KilnSyntaxError.at(self.at(j), f"unknown escape '\\{src[j + 1]}' (known: \\n \\t \\r \\0 \\\" \\\\ \\{{ \\}})")
                buf.append(self.ESCAPES[src[j + 1]])
                j += 2
            elif src[j] == "{":
                close = self.closing_brace(j, end)
                if buf:
                    parts.append("".join(buf))
                    buf = []
                self.i = j + 1
                inner = self.scan(close)
                if len(inner) == 1:
                    raise KilnSyntaxError.at(self.at(j), "empty {} in string (write \\{ for a literal brace)")
                parts.append(inner)
                j = close + 1
            else:
                if src[j] == "\n":
                    self.newline_at(j)
                buf.append(src[j])
                j += 1
        if j >= end:
            raise KilnSyntaxError.at(start, "unterminated string")
        self.i = j + 1
        if not parts:
            return Token("STR", "".join(buf), start)
        if buf:
            parts.append("".join(buf))
        return Token("TSTR", parts, start)

    def closing_brace(self, j, end):
        """Index of the `}` closing the hole that opens at src[j], skipping
        nested braces and nested string literals (which may hold holes too)."""
        src, depth, k = self.src, 0, j
        while k < end:
            c = src[k]
            if c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    return k
            elif c == '"' and k != j:
                k += 1
                while k < end and src[k] != '"':
                    if src[k] == "\\":
                        k += 1
                    elif src[k] == "{":          # a hole inside a nested string
                        k = self.closing_brace(k, end)
                    k += 1
            elif c == "#":                          # comment inside a hole
                while k < end and src[k] != "\n":
                    k += 1
                continue
            k += 1
        raise KilnSyntaxError.at(self.at(j), "unclosed '{' in string")
