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
TWO_CHAR = {"==", "!=", "<=", ">=", "->", "|>", "%{", "//", "**"}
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
                value, self.i = self.number(i, end)
                tokens.append(Token("NUM", value, self.at(i)))
            elif c.isalpha() or c == "_":
                j = i
                while j < end and (src[j].isalnum() or src[j] == "_"):
                    j += 1
                word = src[i:j]
                tokens.append(Token("KW" if word in KEYWORDS else "IDENT", word, self.at(i)))
                self.i = j
            elif c == '"':
                tokens.append(self.string(end))
            elif c == "`":
                tokens.append(self.raw_string(end))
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

    def number(self, i, end):
        """Number literal at i -> (value, index after it).

        Integers: 42, 1_000, 0xff, 0b1010, 0o17. Floats: 2.5, 1e9, 6.02e-23,
        1_000.5E+3 (an exponent makes a float, as in Python). Underscores
        separate digits. A letter or digit glued to the end is an error, so
        `0x` and `12abc` don't lex as two tokens.
        """
        src = self.src
        prefix = src[i:i + 2].lower()
        if prefix in ("0x", "0b", "0o"):
            base = {"0x": 16, "0b": 2, "0o": 8}[prefix]
            digits = "0123456789abcdef"[:base]
            j = i + 2
            while j < end and (src[j].lower() in digits or src[j] == "_"):
                j += 1
            text = src[i + 2:j].replace("_", "")
            if not text:
                raise KilnSyntaxError.at(self.at(i), f"'{src[i:i + 2]}' needs digits after it")
            return self._no_suffix(int(text, base), i, j, end)
        j = i
        while j < end and (src[j].isdigit() or src[j] == "_"):
            j += 1
        is_float = False
        if j < end - 1 and src[j] == "." and src[j + 1].isdigit():
            is_float, j = True, j + 1
            while j < end and (src[j].isdigit() or src[j] == "_"):
                j += 1
        if j < end and src[j] in "eE":
            k = j + 1
            if k < end and src[k] in "+-":
                k += 1
            if k < end and src[k].isdigit():
                is_float, j = True, k
                while j < end and (src[j].isdigit() or src[j] == "_"):
                    j += 1
        text = src[i:j].replace("_", "")
        if is_float:
            value = float(text)
            if value == float("inf"):         # turn 32: Kiln numbers are finite
                raise KilnSyntaxError.at(self.at(i), f"number {text} is too large for a float")
        else:
            try:
                value = int(text)
            except ValueError:                # Python refuses over 4,300 digits
                raise KilnSyntaxError.at(self.at(i), f"integer literal of {len(text):,} digits is too long") from None
        return self._no_suffix(value, i, j, end)

    def _no_suffix(self, value, i, j, end):
        if j < end and (self.src[j].isalnum() or self.src[j] == "_"):
            raise KilnSyntaxError.at(self.at(i), f"bad number literal '{self.src[i:j + 1]}...'")
        return value, j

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

    def raw_string(self, end):
        """`...`: a raw string (turn 19). No escapes, no {holes}, may span
        lines; it ends at the next backtick, so it can't contain one. Made for
        code handed to eval() and for text full of braces or backslashes."""
        src, start, begin = self.src, self.at(self.i), self.i + 1
        j = begin
        while j < end and src[j] != "`":
            if src[j] == "\n":
                self.newline_at(j)
            j += 1
        if j >= end:
            raise KilnSyntaxError.at(start, "unterminated raw string (it ends at the next `)")
        self.i = j + 1
        return Token("STR", src[begin:j], start)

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
            elif c == "`":                          # a raw string inside a hole: skip it whole
                k += 1
                while k < end and src[k] != "`":
                    k += 1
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
