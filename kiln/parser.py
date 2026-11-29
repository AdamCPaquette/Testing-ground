r"""Recursive-descent parser. Everything is an expression; blocks yield their last value.

Grammar sketch (lowest to highest precedence):
    program    := stmt* EOF
    stmt       := 'let' pattern '=' expr ';'? | expr ';'?
    expr       := assignment
    assignment := (IDENT | postfix '[' expr ']') '=' assignment | pipe
    pipe       := or ('|>' or)*      # x |> f(a)  ==  f(x, a);  x |> f  ==  f(x)
    or         := and ('or' and)*
    and        := equality ('and' equality)*
    equality   := compare (('=='|'!=') compare)*
    compare    := term (('<'|'<='|'>'|'>=') term)*
    term       := factor (('+'|'-') factor)*
    factor     := unary (('*'|'/'|'//'|'%') unary)*
    unary      := ('-'|'not') unary | power
    power      := postfix ('**' unary)?      # right-assoc; -2 ** 2 == -4, 2 ** -1 == 0.5
    postfix    := primary ( '(' args ')' | '[' expr ']' )*
    primary    := NUM | STR | template | true | false | nil | IDENT | '(' expr ')' | list
                | block | if | while | for | match | fn
                | 'return' expr? | 'break' expr? | 'continue'
    match      := 'match' expr '{' (arm (','|';')?)* '}'
    arm        := pattern ('|' pattern)* ('if' expr)? '->' expr
    for        := 'for' pattern 'in' expr block
    template   := '"' (chars | '{' expr '}')* '"'     # "\{" is a literal brace
    map        := '%{' (key ':' expr | IDENT | '...' expr) (',' ...)* '}'
                  key := IDENT | STR | '[' expr ']'
    pattern    := IDENT | literal | '[' (pattern ',')* ('...' IDENT)? ']'
                | '%{' (IDENT (':' pattern)? ',')* '}'
    literal    := NUM | '-' NUM | STR | true | false | nil
    postfix also accepts '.' IDENT (field access), which may start a new line.

Patterns are used by `let`, `for`, function parameters and `match` arms.
A literal pattern only matches an equal value (with `==` semantics).

A `break` value (if any) must start on the same line as `break`.
"""
from . import ast as A
from .lexer import tokenize, KilnSyntaxError


class Parser:
    def __init__(self, tokens):
        self.toks, self.pos = tokens, 0

    # -- helpers ---------------------------------------------------------
    def peek(self, offset=0):
        return self.toks[min(self.pos + offset, len(self.toks) - 1)]

    def check(self, kind, value=None):
        t = self.peek()
        return t.kind == kind and (value is None or t.value == value)

    def match(self, kind, value=None):
        if self.check(kind, value):
            self.pos += 1
            return self.toks[self.pos - 1]
        return None

    def expect(self, kind, value=None):
        t = self.match(kind, value)
        if t is None:
            got = self.peek()
            want = value if value is not None else kind
            raise KilnSyntaxError.at(got.line, f"expected {want!r}, got {_describe(got)}")
        return t

    # -- statements ------------------------------------------------------
    def program(self):
        body = []
        while not self.check("EOF"):
            body.append(self.stmt())
        return A.Block(body)

    def stmt(self):
        if self.match("KW", "let"):
            at = self.peek().line
            name = self.pattern()
            self.expect("OP", "=")
            value = self.expr()
            if isinstance(value, A.FnLit) and value.name == "<anon>" and isinstance(name, str):
                value.name = name
            node = A.Let(name, value, at)
        else:
            node = self.expr()
        self.match("OP", ";")
        return node

    ENDS_VALUE = (";", "}", ",", ")", "]")

    def ends_value(self):
        t = self.peek()
        return t.kind == "EOF" or (t.kind == "OP" and t.value in self.ENDS_VALUE)

    def optional_value(self, line):
        if self.ends_value() or self.peek().line != line:
            return None
        return self.expr()

    def jump(self, t):
        """`return`, `break` and `continue` are expressions (of no value), so
        they work anywhere: `%{err} -> return nil`, `let v = x or return 0`."""
        if t.value == "continue":
            return A.Continue(t.line)
        if t.value == "break":
            return A.Break(self.optional_value(t.line), t.line)
        # A return value may start on the next line (as it always could).
        return A.Return(A.Nil() if self.ends_value() else self.expr(), t.line)

    # -- expressions -----------------------------------------------------
    def expr(self):
        return self.assignment()

    def assignment(self):
        left = self.pipe()
        if self.check("OP", "="):
            line = self.expect("OP", "=").line
            value = self.assignment()
            if isinstance(left, A.Var):
                return A.Assign(left.name, value, line)
            if isinstance(left, A.Index):
                return A.IndexAssign(left.target, left.index, value, line)
            raise KilnSyntaxError.at(line, f"invalid assignment target")
        return left

    def pipe(self):
        node = self.or_()
        while self.check("OP", "|>"):
            line = self.expect("OP", "|>").line
            node = A.Pipe(node, self.or_(), line)
        return node

    def or_(self):
        node = self.and_()
        while self.match("KW", "or"):
            node = A.Logical("or", node, self.and_())
        return node

    def and_(self):
        node = self.binary_level(0)
        while self.match("KW", "and"):
            node = A.Logical("and", node, self.binary_level(0))
        return node

    LEVELS = [("==", "!="), ("<", "<=", ">", ">="), ("+", "-"), ("*", "/", "//", "%")]

    def binary_level(self, n):
        if n == len(self.LEVELS):
            return self.unary()
        node = self.binary_level(n + 1)
        while self.peek().kind == "OP" and self.peek().value in self.LEVELS[n]:
            if self.starts_new_line_negation():
                break
            op = self.toks[self.pos]
            self.pos += 1
            node = A.Binary(op.value, node, self.binary_level(n + 1), op.line)
        return node

    def starts_new_line_negation(self):
        """True at a `-` that begins a line and is attached to what follows,
        like `-3` or `-x`: that negates, starting a new expression. A spaced
        `- 3` at the start of a line still subtracts from the line above.

        Turn 32: a fuzzer found `let a = 5` / `-3` quietly setting a to 2.
        Before, only `-NUM ->` (a match arm) was read as a negation. Spacing
        is the tie-breaker because it's how the two are written: negation
        hugs its operand, and subtraction has spaces around it."""
        t, nxt = self.peek(), self.peek(1)
        return (t.value == "-" and t.line != self.toks[self.pos - 1].line
                and nxt.line == t.line and nxt.line.col == t.line.col + 1)

    def unary(self):
        if self.match("OP", "-"):
            line = self.toks[self.pos - 1].line
            return A.Unary("-", self.unary(), line)
        if self.match("KW", "not"):
            return A.Unary("not", self.unary())
        return self.power()

    def power(self):
        base = self.postfix()
        if self.check("OP", "**") and self.peek().line == self.toks[self.pos - 1].line:
            line = self.expect("OP", "**").line
            return A.Binary("**", base, self.unary(), line)    # unary -> right-assoc
        return base

    def postfix(self):
        node = self.primary()
        while True:
            # `.field` can't start an expression, so it may begin a new line,
            # which allows chains like  config\n  .server\n  .port
            if self.check("OP", "."):
                line = self.expect("OP", ".").line
                name = self.peek()
                if name.kind not in ("IDENT", "KW"):   # keywords are fine as field names
                    raise KilnSyntaxError.at(name.line, f"expected a field name after '.'")
                self.pos += 1
                node = A.Index(node, A.Str(name.value), line)
                continue
            # A call/index must start on the same line as the previous token, so
            # a list literal or parenthesised expr on the next line starts a new stmt.
            if self.peek().line != self.toks[self.pos - 1].line:
                return node
            if self.check("OP", "("):
                line = self.expect("OP", "(").line
                args = self.comma_list(")")
                node = A.Call(node, args, line)
            elif self.check("OP", "["):
                line = self.expect("OP", "[").line
                idx = self.expr()
                self.expect("OP", "]")
                node = A.Index(node, idx, line)
            else:
                return node

    def comma_list(self, closer, spread=False):
        items = []
        while not self.check("OP", closer):
            if spread and self.check("OP", "..."):
                line = self.expect("OP", "...").line
                items.append(A.Spread(self.expr(), line))
            else:
                items.append(self.expr())
            if not self.match("OP", ","):
                break
        self.expect("OP", closer)
        return items

    def primary(self):
        t = self.peek()
        if self.match("NUM"):
            return A.Num(t.value, t.line)
        if self.match("STR"):
            return A.Str(t.value, t.line)
        if self.match("TSTR"):
            return self.template(t)
        if self.match("KW", "true"):
            return A.Bool(True, t.line)
        if self.match("KW", "false"):
            return A.Bool(False, t.line)
        if self.match("KW", "nil"):
            return A.Nil(t.line)
        if self.match("IDENT"):
            return A.Var(t.value, t.line)
        if self.match("OP", "("):
            e = self.expr()
            self.expect("OP", ")")
            return e
        if self.match("OP", "["):
            return A.ListLit(self.comma_list("]", spread=True))
        if self.match("OP", "%{"):
            return self.map_rest()
        if self.check("OP", "{"):
            return self.block()
        if self.match("KW", "if"):
            return self.if_rest()
        if self.match("KW", "while"):
            cond = self.expr()
            return A.While(cond, self.block(), t.line)
        if self.match("KW", "for"):
            var = self.pattern()
            self.expect("KW", "in")
            iterable = self.expr()
            return A.For(var, iterable, self.block(), t.line)
        if t.kind == "KW" and t.value in ("return", "break", "continue"):
            self.pos += 1
            return self.jump(t)
        if self.match("KW", "match"):
            return self.match_rest(t.line)
        if self.match("KW", "import"):
            path = self.peek()
            if path.kind != "STR":
                raise KilnSyntaxError.at(path.line, "import needs a plain string path, like import \"lib.kn\"")
            self.pos += 1
            return A.Import(path.value, t.line)
        if self.match("KW", "fn"):
            return self.fn_rest()
        raise KilnSyntaxError.at(t.line, f"unexpected {_describe(t)}")

    def template(self, t):
        """`"total: {a + b}!"` -> Template(["total: ", <a + b>, "!"])."""
        parts = []
        for part in t.value:
            if isinstance(part, str):
                parts.append(part)
                continue
            sub = Parser(part)
            parts.append(sub.expr())
            if not sub.check("EOF"):
                got = sub.peek()
                raise KilnSyntaxError.at(got.line, f"expected '}}' to end the interpolation, got {got.value!r}")
        return A.Template(parts, t.line)

    def block(self):
        self.expect("OP", "{")
        body = []
        while not self.check("OP", "}"):
            if self.check("EOF"):
                raise KilnSyntaxError.at(self.peek().line, f"unclosed block")
            body.append(self.stmt())
        self.expect("OP", "}")
        return A.Block(body)

    def if_rest(self):
        cond = self.expr()
        then = self.block()
        else_ = None
        if self.match("KW", "else"):
            else_ = self.if_rest() if self.match("KW", "if") else self.block()
        return A.If(cond, then, else_)

    def fn_rest(self):
        at = self.toks[self.pos - 1].line      # the `fn` keyword
        self.expect("OP", "(")
        params = []
        while not self.check("OP", ")"):
            params.append(self.pattern())
            if not self.match("OP", ","):
                break
        self.expect("OP", ")")
        if self.match("OP", "->"):          # short form: fn(x) -> x * 2
            return A.FnLit(params, self.expr(), line=at)
        return A.FnLit(params, self.block(), line=at)


    # -- maps and patterns (turn 3) --------------------------------------
    def map_rest(self):
        entries = []
        while not self.check("OP", "}"):
            if self.check("OP", "..."):
                line = self.expect("OP", "...").line
                entries.append((None, A.Spread(self.expr(), line)))
            elif self.check("OP", "["):           # computed key: %{[k]: v}
                self.expect("OP", "[")
                key = self.expr()
                self.expect("OP", "]")
                self.expect("OP", ":")
                entries.append((key, self.expr()))
            else:
                t = self.peek()
                if t.kind not in ("IDENT", "STR", "KW"):
                    raise KilnSyntaxError.at(t.line, f"bad map key {t.value!r}")
                self.pos += 1
                if self.match("OP", ":"):
                    entries.append((A.Str(t.value), self.expr()))
                elif t.kind == "IDENT":            # shorthand: %{name} == %{name: name}
                    entries.append((A.Str(t.value), A.Var(t.value, t.line)))
                else:
                    raise KilnSyntaxError.at(t.line, f"expected ':' after map key")
            if not self.match("OP", ","):
                break
        self.expect("OP", "}")
        return A.MapLit(entries)

    def match_rest(self, line):
        subject = self.expr()
        self.expect("OP", "{")
        arms = []
        while not self.check("OP", "}"):
            if self.check("EOF"):
                raise KilnSyntaxError.at(self.peek().line, f"unclosed match")
            first = self.peek()
            patterns = [self.pattern()]
            while self.match("OP", "|"):
                patterns.append(self.pattern())
            names = [pattern_names(p) for p in patterns]
            if any(n != names[0] for n in names):
                raise KilnSyntaxError.at(first.line, f"every alternative in a '|' pattern must bind the same names")
            guard = self.expr() if self.match("KW", "if") else None
            self.expect("OP", "->")
            arms.append(A.MatchArm(patterns, guard, self.expr(), first.line))
            self.match("OP", ",") or self.match("OP", ";")
        self.expect("OP", "}")
        return A.Match(subject, arms, line)

    def pattern(self):
        t = self.peek()
        if self.match("IDENT"):
            return t.value
        if self.match("NUM") or self.match("STR"):
            return A.PLit(t.value)
        if self.check("OP", "-") and self.peek(1).kind == "NUM":
            self.pos += 2
            return A.PLit(-self.toks[self.pos - 1].value)
        for word, value in (("true", True), ("false", False), ("nil", None)):
            if self.match("KW", word):
                return A.PLit(value)
        if self.match("OP", "["):
            items, rest = [], None
            while not self.check("OP", "]"):
                if self.match("OP", "..."):
                    rest = self.expect("IDENT").value
                    self.match("OP", ",")
                    break
                items.append(self.pattern())
                if not self.match("OP", ","):
                    break
            self.expect("OP", "]")
            return A.PList(items, rest)
        if self.match("OP", "%{"):
            entries = []
            while not self.check("OP", "}"):
                key = self.expect("IDENT").value
                sub = self.pattern() if self.match("OP", ":") else key
                entries.append((key, sub))
                if not self.match("OP", ","):
                    break
            self.expect("OP", "}")
            return A.PMap(entries)
        raise KilnSyntaxError.at(t.line, f"expected a name or pattern, got {t.value!r}")


def pattern_names(p):
    """The set of names a pattern binds (used to check `|` alternatives)."""
    if isinstance(p, str):
        return set() if p == "_" else {p}
    if isinstance(p, A.PList):
        names = set().union(*map(pattern_names, p.items)) if p.items else set()
        return names | (pattern_names(p.rest) if p.rest is not None else set())
    if isinstance(p, A.PMap):
        return set().union(*(pattern_names(sub) for _, sub in p.entries)) if p.entries else set()
    return set()


def _describe(t):
    """A token as error messages show it: its text, or "end of input"."""
    return "end of input" if t.kind == "EOF" else repr(t.value)


def parse(src: str, file: str = "<input>"):
    return Parser(tokenize(src, file)).program()
