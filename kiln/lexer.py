"""Turns source text into a flat list of tokens."""
from dataclasses import dataclass
from .errors import KilnSyntaxError, Pos, SOURCES   # re-exported for older imports


@dataclass
class Token:
    kind: str   # NUM, STR, IDENT, KW, OP, EOF
    value: object
    line: Pos   # an int (the line number) that also knows its column and file

    def __repr__(self):
        return f"{self.kind}({self.value!r})@{self.line}"


KEYWORDS = {"let", "fn", "if", "else", "while", "return", "true", "false", "nil", "and", "or", "not",
            "for", "in", "break", "continue", "match"}
TWO_CHAR = {"==", "!=", "<=", ">=", "->", "|>", "%{"}
ONE_CHAR = set("+-*/%<>=(){}[],;:.|")


def tokenize(src: str, file: str = "<input>"):
    SOURCES[file] = src
    tokens, i, line, line_start = [], 0, 1, 0

    def at(k):
        return Pos(line, k - line_start, file)

    while i < len(src):
        c = src[i]
        if c == "\n":
            line += 1
            i += 1
            line_start = i
        elif c.isspace():
            i += 1
        elif c == "#":
            while i < len(src) and src[i] != "\n":
                i += 1
        elif c.isdigit():
            j = i
            while j < len(src) and (src[j].isdigit() or src[j] == "_"):
                j += 1
            if j < len(src) - 1 and src[j] == "." and src[j + 1].isdigit():
                j += 1
                while j < len(src) and src[j].isdigit():
                    j += 1
                tokens.append(Token("NUM", float(src[i:j].replace("_", "")), at(i)))
            else:
                tokens.append(Token("NUM", int(src[i:j].replace("_", "")), at(i)))
            i = j
        elif c.isalpha() or c == "_":
            j = i
            while j < len(src) and (src[j].isalnum() or src[j] == "_"):
                j += 1
            word = src[i:j]
            tokens.append(Token("KW" if word in KEYWORDS else "IDENT", word, at(i)))
            i = j
        elif c == '"':
            start, j, out = at(i), i + 1, []
            escapes = {"n": "\n", "t": "\t", '"': '"', "\\": "\\"}
            while j < len(src) and src[j] != '"':
                if src[j] == "\\" and j + 1 < len(src):
                    out.append(escapes.get(src[j + 1], src[j + 1]))
                    j += 2
                else:
                    if src[j] == "\n":
                        line += 1
                        line_start = j + 1
                    out.append(src[j])
                    j += 1
            if j >= len(src):
                raise KilnSyntaxError.at(start, "unterminated string")
            tokens.append(Token("STR", "".join(out), start))
            i = j + 1
        elif src[i:i + 3] == "...":
            tokens.append(Token("OP", "...", at(i)))
            i += 3
        elif src[i:i + 2] in TWO_CHAR:
            tokens.append(Token("OP", src[i:i + 2], at(i)))
            i += 2
        elif c in ONE_CHAR:
            tokens.append(Token("OP", c, at(i)))
            i += 1
        else:
            raise KilnSyntaxError.at(at(i), f"unexpected character {c!r}")
    tokens.append(Token("EOF", None, at(i)))
    return tokens
