"""Turns source text into a flat list of tokens."""
from dataclasses import dataclass


class KilnSyntaxError(Exception):
    pass


@dataclass
class Token:
    kind: str   # NUM, STR, IDENT, KW, OP, EOF
    value: object
    line: int

    def __repr__(self):
        return f"{self.kind}({self.value!r})@{self.line}"


KEYWORDS = {"let", "fn", "if", "else", "while", "return", "true", "false", "nil", "and", "or", "not",
            "for", "in", "break", "continue", "match"}
TWO_CHAR = {"==", "!=", "<=", ">=", "->", "|>", "%{"}
ONE_CHAR = set("+-*/%<>=(){}[],;:.|")


def tokenize(src: str):
    tokens, i, line = [], 0, 1
    while i < len(src):
        c = src[i]
        if c == "\n":
            line += 1
            i += 1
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
                tokens.append(Token("NUM", float(src[i:j].replace("_", "")), line))
            else:
                tokens.append(Token("NUM", int(src[i:j].replace("_", "")), line))
            i = j
        elif c.isalpha() or c == "_":
            j = i
            while j < len(src) and (src[j].isalnum() or src[j] == "_"):
                j += 1
            word = src[i:j]
            tokens.append(Token("KW" if word in KEYWORDS else "IDENT", word, line))
            i = j
        elif c == '"':
            j, out = i + 1, []
            escapes = {"n": "\n", "t": "\t", '"': '"', "\\": "\\"}
            while j < len(src) and src[j] != '"':
                if src[j] == "\\" and j + 1 < len(src):
                    out.append(escapes.get(src[j + 1], src[j + 1]))
                    j += 2
                else:
                    if src[j] == "\n":
                        line += 1
                    out.append(src[j])
                    j += 1
            if j >= len(src):
                raise KilnSyntaxError(f"line {line}: unterminated string")
            tokens.append(Token("STR", "".join(out), line))
            i = j + 1
        elif src[i:i + 3] == "...":
            tokens.append(Token("OP", "...", line))
            i += 3
        elif src[i:i + 2] in TWO_CHAR:
            tokens.append(Token("OP", src[i:i + 2], line))
            i += 2
        elif c in ONE_CHAR:
            tokens.append(Token("OP", c, line))
            i += 1
        else:
            raise KilnSyntaxError(f"line {line}: unexpected character {c!r}")
    tokens.append(Token("EOF", None, line))
    return tokens
