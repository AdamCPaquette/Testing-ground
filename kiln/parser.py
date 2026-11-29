"""Recursive-descent parser. Everything is an expression; blocks yield their last value.

Grammar sketch (lowest to highest precedence):
    program    := stmt* EOF
    stmt       := 'let' IDENT '=' expr ';'? | 'return' expr? ';'?
                | 'break' expr? ';'? | 'continue' ';'? | expr ';'?
    expr       := assignment
    assignment := (IDENT | postfix '[' expr ']') '=' assignment | pipe
    pipe       := or ('|>' or)*      # x |> f(a)  ==  f(x, a);  x |> f  ==  f(x)
    or         := and ('or' and)*
    and        := equality ('and' equality)*
    equality   := compare (('=='|'!=') compare)*
    compare    := term (('<'|'<='|'>'|'>=') term)*
    term       := factor (('+'|'-') factor)*
    factor     := unary (('*'|'/'|'%') unary)*
    unary      := ('-'|'not') unary | postfix
    postfix    := primary ( '(' args ')' | '[' expr ']' )*
    primary    := NUM | STR | true | false | nil | IDENT | '(' expr ')' | list
                | block | if | while | for | fn
    for        := 'for' IDENT 'in' expr block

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
            raise KilnSyntaxError(f"line {got.line}: expected {want!r}, got {got.value!r}")
        return t

    # -- statements ------------------------------------------------------
    def program(self):
        body = []
        while not self.check("EOF"):
            body.append(self.stmt())
        return A.Block(body)

    def stmt(self):
        if self.match("KW", "let"):
            name = self.expect("IDENT").value
            self.expect("OP", "=")
            value = self.expr()
            if isinstance(value, A.FnLit) and value.name == "<anon>":
                value.name = name
            node = A.Let(name, value)
        elif self.check("KW", "break"):
            line = self.expect("KW", "break").line
            node = A.Break(self.optional_value(line), line)
        elif self.check("KW", "continue"):
            node = A.Continue(self.expect("KW", "continue").line)
        elif self.match("KW", "return"):
            value = A.Nil() if self.check("OP", ";") or self.check("OP", "}") else self.expr()
            node = A.Return(value)
        else:
            node = self.expr()
        self.match("OP", ";")
        return node

    def optional_value(self, line):
        t = self.peek()
        if t.kind == "EOF" or t.line != line or (t.kind == "OP" and t.value in (";", "}")):
            return None
        return self.expr()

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
            raise KilnSyntaxError(f"line {line}: invalid assignment target")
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

    LEVELS = [("==", "!="), ("<", "<=", ">", ">="), ("+", "-"), ("*", "/", "%")]

    def binary_level(self, n):
        if n == len(self.LEVELS):
            return self.unary()
        node = self.binary_level(n + 1)
        while self.peek().kind == "OP" and self.peek().value in self.LEVELS[n]:
            op = self.toks[self.pos]
            self.pos += 1
            node = A.Binary(op.value, node, self.binary_level(n + 1), op.line)
        return node

    def unary(self):
        if self.match("OP", "-"):
            return A.Unary("-", self.unary())
        if self.match("KW", "not"):
            return A.Unary("not", self.unary())
        return self.postfix()

    def postfix(self):
        node = self.primary()
        while True:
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

    def comma_list(self, closer):
        items = []
        while not self.check("OP", closer):
            items.append(self.expr())
            if not self.match("OP", ","):
                break
        self.expect("OP", closer)
        return items

    def primary(self):
        t = self.peek()
        if self.match("NUM"):
            return A.Num(t.value)
        if self.match("STR"):
            return A.Str(t.value)
        if self.match("KW", "true"):
            return A.Bool(True)
        if self.match("KW", "false"):
            return A.Bool(False)
        if self.match("KW", "nil"):
            return A.Nil()
        if self.match("IDENT"):
            return A.Var(t.value, t.line)
        if self.match("OP", "("):
            e = self.expr()
            self.expect("OP", ")")
            return e
        if self.match("OP", "["):
            return A.ListLit(self.comma_list("]"))
        if self.check("OP", "{"):
            return self.block()
        if self.match("KW", "if"):
            return self.if_rest()
        if self.match("KW", "while"):
            cond = self.expr()
            return A.While(cond, self.block())
        if self.match("KW", "for"):
            var = self.expect("IDENT").value
            self.expect("KW", "in")
            iterable = self.expr()
            return A.For(var, iterable, self.block(), t.line)
        if self.match("KW", "fn"):
            return self.fn_rest()
        raise KilnSyntaxError(f"line {t.line}: unexpected {t.value!r}")

    def block(self):
        self.expect("OP", "{")
        body = []
        while not self.check("OP", "}"):
            if self.check("EOF"):
                raise KilnSyntaxError(f"line {self.peek().line}: unclosed block")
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
        self.expect("OP", "(")
        params = []
        while not self.check("OP", ")"):
            params.append(self.expect("IDENT").value)
            if not self.match("OP", ","):
                break
        self.expect("OP", ")")
        if self.match("OP", "->"):          # short form: fn(x) -> x * 2
            return A.FnLit(params, self.expr())
        return A.FnLit(params, self.block())


def parse(src: str):
    return Parser(tokenize(src)).program()
