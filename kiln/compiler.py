"""Closure compilation: each AST node becomes a Python closure, built once.

The tree-walker used to look at every node again each time it ran it: a
dispatch on the node's class, then field reads, then more dispatches for the
children. Here each node is turned *once* into `run(it, env)`, a closure that
already holds its children's closures and any decisions that don't depend on
runtime values: which operator, whether a `let` is a plain name, whether a
block needs its own scope, and so on.

    code(node)       -> run(it, env), compiled on first use, cached on the node
    body_code(block) -> a block that runs directly in `env` (no new scope)

`it` is the Interpreter, passed at run time rather than captured, because the
prelude's AST (and so its compiled code) is shared by every interpreter.

Semantics and error messages are the tree-walker's, unchanged; the test suite
is the spec. Two things are decided at compile time instead of run time:
- A block with no `let` of its own doesn't allocate an Env. Nothing can be
  defined in it, so its scope would always be empty.
- Binary operators pick their fast numeric path, and their general case, once.
"""
import math
from . import ast as A
from .errors import KilnRuntimeError
from .interpreter import (
    Env, Function, _ReturnSignal, _BreakSignal, _ContinueSignal,
    bind, _eq, _key, _num, show, repr_, _brief, _brief_show, type_name, _NUM_OPS,
)


def code(node):
    try:
        return node._k
    except AttributeError:
        k = node._k = _COMPILERS[node.__class__](node)
        return k


def body_code(block):
    """A block's statements, run in the caller's env (top level, modules, loop bodies)."""
    try:
        return block._kb
    except AttributeError:
        k = block._kb = _sequence([code(s) for s in block.body])
        return k


def _sequence(codes):
    if not codes:
        return lambda it, env: None
    if len(codes) == 1:
        return codes[0]
    if len(codes) == 2:
        a, b = codes
        def run2(it, env):
            a(it, env)
            return b(it, env)
        return run2
    *init, last = codes
    def run(it, env):
        for c in init:
            c(it, env)
        return last(it, env)
    return run


# -- leaves --------------------------------------------------------------------

def _const(n):
    v = n.value
    return lambda it, env: v


def _nil(n):
    return lambda it, env: None


def _var(n):
    name, line = n.name, n.line
    def run(it, env):
        e = env
        while e is not None:
            vs = e.vars
            if name in vs:
                return vs[name]
            e = e.parent
        return env.get(name, line)            # raises, with a suggestion
    return run


def _template(n):
    parts = [p if isinstance(p, str) else code(p) for p in n.parts]
    def run(it, env):
        pieces = [p if p.__class__ is str else it.show(p(it, env)) for p in parts]
        if it.steps_left is not None:
            it.charge(sum(map(len, pieces)), "building a string", n.line)
        return "".join(pieces)
    return run


# -- collections -----------------------------------------------------------------

def _list(n):
    if not any(isinstance(i, A.Spread) for i in n.items):
        codes = [code(i) for i in n.items]
        return lambda it, env: [c(it, env) for c in codes]
    items = [(True, code(i.value), i.line) if isinstance(i, A.Spread) else (False, code(i), None)
             for i in n.items]
    def run(it, env):
        out = []
        for spread, c, line in items:
            if spread:
                v = c(it, env)
                if not isinstance(v, (list, str)):
                    raise KilnRuntimeError.at(line, f"cannot spread {type_name(v)} into a list")
                if it.steps_left is not None:
                    it.charge(len(v), "spreading into a list", line)
                out.extend(v)
            else:
                out.append(c(it, env))
        return out
    return run


def _map(n):
    entries = []
    for key, value in n.entries:
        if key is None:                       # ...spread
            entries.append((None, code(value.value), value.line))
        else:
            entries.append((code(key), code(value), None))
    def run(it, env):
        out = {}
        for k, v, line in entries:
            if k is None:
                m = v(it, env)
                if not isinstance(m, dict):
                    raise KilnRuntimeError.at(line, f"cannot spread {type_name(m)} into a map")
                if it.steps_left is not None:
                    it.charge(len(m), "spreading into a map", line)
                out.update(m)
            else:
                out[_key(k(it, env))] = v(it, env)
        return out
    return run


def _index(n):
    target, index, line = code(n.target), code(n.index), n.line
    def run(it, env):
        t = target(it, env)
        i = index(it, env)
        if t.__class__ is dict:
            return t.get(_key(i, line))       # missing key -> nil
        if t.__class__ is list and i.__class__ is int and -len(t) <= i < len(t):
            return t[i]                       # the common case, checked cheaply
        return _index_slow(t, i, line)
    return run


def _index_slow(target, idx, line):
    if isinstance(target, dict):
        return target.get(_key(idx, line))
    if isinstance(idx, bool) or (isinstance(target, (list, str)) and not isinstance(idx, int)):
        raise KilnRuntimeError.at(line, f"{type_name(target)} index must be an integer, got {_brief_show(idx)}")
    if not isinstance(target, (list, str)):
        raise KilnRuntimeError.at(line, f"cannot index {type_name(target)} {_brief(target)} with {_brief(idx)}")
    if not -len(target) <= idx < len(target):
        raise KilnRuntimeError.at(line, f"index {idx} out of range for {type_name(target)} of length {len(target)}")
    return target[idx]


def _index_assign(n):
    target, index, value, line = code(n.target), code(n.index), code(n.value), n.line
    def run(it, env):
        t = target(it, env)
        idx = index(it, env)
        v = value(it, env)
        if isinstance(t, dict):
            t[_key(idx, line)] = v
            return v
        if isinstance(t, str):
            raise KilnRuntimeError.at(line, "strings are immutable")
        if not isinstance(t, list):
            raise KilnRuntimeError.at(line, f"cannot set index {_brief(idx)} on {type_name(t)} {_brief(t)}")
        if isinstance(idx, bool) or not isinstance(idx, int):
            raise KilnRuntimeError.at(line, f"list index must be an integer, got {_brief(idx)}")
        if not -len(t) <= idx < len(t):
            raise KilnRuntimeError.at(line, f"index {idx} out of range for list of length {len(t)}")
        t[idx] = v
        return v
    return run


# -- operators ---------------------------------------------------------------------

def _unary(n):
    operand, line = code(n.operand), n.line
    if n.op == "-":
        def neg(it, env):
            v = operand(it, env)
            if not isinstance(v, (int, float)) or isinstance(v, bool):
                raise KilnRuntimeError.at(line, f"cannot negate {_brief_show(v)}")
            return -v
        return neg
    def not_(it, env):
        v = operand(it, env)
        return v is None or v is False
    return not_


def _logical(n):
    left, right = code(n.left), code(n.right)
    if n.op == "or":
        def or_(it, env):
            v = left(it, env)
            return right(it, env) if v is None or v is False else v
        return or_
    def and_(it, env):
        v = left(it, env)
        return v if v is None or v is False else right(it, env)
    return and_


def _too_big(op, a, b, line):
    """Turn 32: Kiln numbers are always finite. A float result that overflows
    to inf (or becomes nan), or an int too big to mix with a float, is an
    error, as `**` overflow already was, instead of a Python crash or `inf`."""
    def brief(x):
        return f"a {len(str(abs(x)))}-digit integer" if x.__class__ is int and not -10**20 < x < 10**20 else _brief_show(x)
    return KilnRuntimeError.at(line, f"{brief(a)} {op} {brief(b)} is too large for a float")


def _binary(n):
    left, right, op, line = code(n.left), code(n.right), n.op, n.line
    fast = _NUM_OPS.get(op)
    if fast is None:                          # / and %: zero checks, int-preserving division
        def run(it, env):
            return _binary_slow(op, left(it, env), right(it, env), line, it)
        return run
    if op == "*":                             # like the general fast path, plus big-int charging
        def mul(it, env):
            a = left(it, env)
            b = right(it, env)
            ta, tb = a.__class__, b.__class__
            if (ta is int or ta is float) and (tb is int or tb is float):
                try:
                    r = a * b
                except OverflowError:
                    raise _too_big(op, a, b, line) from None
                if r.__class__ is int:
                    if it.steps_left is not None and not -_BIG < r < _BIG:
                        it.charge(r.bit_length() // 64, "a big integer", line)
                elif r - r != 0:                  # inf or nan
                    raise _too_big(op, a, b, line)
                return r
            return _binary_slow(op, a, b, line, it)
        return mul
    def run(it, env):
        a = left(it, env)
        b = right(it, env)
        ta, tb = a.__class__, b.__class__     # bools are excluded: type(True) is bool
        if (ta is int or ta is float) and (tb is int or tb is float):
            try:
                r = fast(a, b)
            except OverflowError:
                raise _too_big(op, a, b, line) from None
            if r.__class__ is float and r - r != 0:   # inf or nan
                raise _too_big(op, a, b, line)
            return r
        return _binary_slow(op, a, b, line, it)
    return run


# Refuse powers whose result would need more than this many bits, so a typo
# like 10 ** 10 ** 10 is an error instead of a hung process.
MAX_POWER_BITS = 100_000


# In a step-limited context, allocation is work too (turn 19): building a
# value of n items/characters costs n steps, charged *before* it is built.
# Integers are charged one step per 64 bits once they pass _BIG.
_BIG = 1 << 256


def _power(a, b, line, it=None):
    expr = f"({a}) ** {b}" if a < 0 else f"{a} ** {b}"
    if a == 0 and b < 0:
        raise KilnRuntimeError.at(line, "zero to a negative power")
    if isinstance(a, int) and isinstance(b, int) and b > 0 and abs(a) > 1:
        bits = b * math.log2(abs(a))
        if bits > MAX_POWER_BITS:
            raise KilnRuntimeError.at(line, f"{expr} is too large (over {MAX_POWER_BITS:,} bits)")
        if it is not None and it.steps_left is not None and bits > 256:
            it.charge(int(bits) // 64, "a big integer", line)
    try:
        r = a ** b
    except OverflowError:
        raise KilnRuntimeError.at(line, f"{expr} overflows a float") from None
    if isinstance(r, complex):
        raise KilnRuntimeError.at(line, f"{expr} is not a real number")
    return r


def _binary_slow(op, a, b, line, it=None):
    if op == "==" or op == "!=":
        if it is not None and it.steps_left is not None:
            if a.__class__ in (list, dict) or b.__class__ in (list, dict):
                it.charge_value([a, b], f"comparing with '{op}'", line)   # structural: can be huge for shared values
            elif a.__class__ is str and b.__class__ is str and a is not b:
                it.charge(min(len(a), len(b)), f"comparing with '{op}'", line)
        return _eq(a, b) if op == "==" else not _eq(a, b)
    if op == "+" and (isinstance(a, str) and isinstance(b, str) or isinstance(a, list) and isinstance(b, list)):
        if it is not None and it.steps_left is not None:
            it.charge(len(a) + len(b), "joining with '+'", line)     # s = s + s doubles each step
        return a + b
    if op in ("<", "<=", ">", ">=") and isinstance(a, str) and isinstance(b, str):
        if it is not None and it.steps_left is not None:
            it.charge(min(len(a), len(b)), f"comparing with '{op}'", line)
        return {"<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b}[op]
    if not (_num(a) and _num(b)):
        raise KilnRuntimeError.at(line, f"cannot apply '{op}' to {type_name(a)} {_brief(a)} and {type_name(b)} {_brief(b)}")
    if op == "/":
        if b == 0:
            raise KilnRuntimeError.at(line, "division by zero")
        if isinstance(a, int) and isinstance(b, int) and a % b == 0:
            return a // b                     # exact, even for ints too big for a float
        try:
            q = a / b
        except OverflowError:
            raise _too_big(op, a, b, line) from None
        if q - q != 0:
            raise _too_big(op, a, b, line)
        return q
    if op == "%":
        if b == 0:
            raise KilnRuntimeError.at(line, "modulo by zero")
        try:
            return a % b
        except OverflowError:
            raise _too_big(op, a, b, line) from None
    if op == "//":                            # floor division; int for ints (turn 13)
        if b == 0:
            raise KilnRuntimeError.at(line, "division by zero")
        try:
            q = a // b
        except OverflowError:
            raise _too_big(op, a, b, line) from None
        if q.__class__ is float and q - q != 0:
            raise _too_big(op, a, b, line)
        return int(q) if isinstance(q, float) and q.is_integer() and isinstance(a, int) and isinstance(b, int) else q
    if op == "**":
        return _power(a, b, line, it)
    f = _NUM_OPS.get(op)
    if f is not None:
        try:
            r = f(a, b)
        except OverflowError:
            raise _too_big(op, a, b, line) from None
        if r.__class__ is float and r - r != 0:
            raise _too_big(op, a, b, line)
        return r
    raise KilnRuntimeError(f"unknown operator {op}")


# -- patterns ----------------------------------------------------------------------
# A pattern compiles to `m(value, vars) -> bool`, which writes its bindings
# straight into the dict `vars`. Callers give it a fresh scope that they throw
# away on failure, so partial bindings never leak. Error *messages* still come
# from interpreter._destructure, run only on the failure path.

def pattern_code(p):
    if p.__class__ is str:
        if p == "_":
            return lambda v, d: True
        def name(v, d):
            d[p] = v
            return True
        return name
    try:
        return p._m
    except AttributeError:
        pass
    if isinstance(p, A.PLit):
        lit = p.value
        m = lambda v, d: _eq(lit, v)
    elif isinstance(p, A.PList):
        items, n = [pattern_code(i) for i in p.items], len(p.items)
        rest = None if p.rest is None else pattern_code(p.rest)
        def m(v, d):
            if v.__class__ is not list or len(v) < n or (rest is None and len(v) != n):
                return False
            for item, x in zip(items, v):
                if not item(x, d):
                    return False
            return rest is None or rest(v[n:], d)
    elif isinstance(p, A.PMap):
        entries = [(k, pattern_code(sub)) for k, sub in p.entries]
        def m(v, d):
            if v.__class__ is not dict:
                return False
            for k, sub in entries:
                if k not in v or not sub(v[k], d):
                    return False
            return True
    else:
        raise KilnRuntimeError(f"bad pattern {p!r}")
    p._m = m
    return m


def _binds_nothing(p):
    from .parser import pattern_names
    return not pattern_names(p)


# -- bindings and scopes -----------------------------------------------------------

def _let(n):
    value, name = code(n.value), n.name
    if name.__class__ is str:                 # plain `let x = ...`: no pattern machinery
        if name == "_":
            return value
        def let_name(it, env):
            v = env.vars[name] = value(it, env)
            return v
        return let_name
    m = pattern_code(name)
    def let_pattern(it, env):
        v = value(it, env)
        out = {}
        if not m(v, out):
            bind(name, v, env)                # mismatch: raises with the precise message
        env.vars.update(out)
        return v
    return let_pattern


def _assign(n):
    value, name, line = code(n.value), n.name, n.line
    def run(it, env):
        v = value(it, env)
        e = env
        while e is not None:
            if name in e.vars:
                if e.parent is None:          # a builtin (or a sandbox's copy): shared, so read-only
                    env.set(name, v, line)    # raises, with the message
                e.vars[name] = v
                return v
            e = e.parent
        env.set(name, v, line)                # raises "cannot assign to undefined"
    return run


def _block(n, tail=False):
    body = _sequence([code(s) for s in n.body[:-1]] + [tail_code(n.body[-1])]) if tail and n.body \
        else body_code(n)
    if not any(isinstance(s, A.Let) for s in n.body):
        return body                           # nothing is ever defined here: no Env needed
    def run(it, env):
        return body(it, Env(env))
    return run


# -- tail position (turn 13) -------------------------------------------------------
# `return e` raises _ReturnSignal, which costs ~0.5us per call. When the return
# is in *tail position* of a function body (the body's last statement, or the
# last statement of an if-branch or match arm that is itself in tail position),
# returning is the same as just evaluating `e`, so it compiles to that.
# Loops are not tail positions: a `return` inside `while` still has to unwind it.

def tail_code(node):
    """Compile `node` as the value of a function body (tail position)."""
    try:
        return node._kt
    except AttributeError:
        pass
    cls = node.__class__
    if cls is A.Return:
        k = code(node.value)
    elif cls is A.Block:
        k = _block(node, tail=True)
    elif cls is A.If:
        k = _if(node, tail=True)
    elif cls is A.Match:
        k = _match(node, tail=True)
    else:
        k = code(node)
    node._kt = k
    return k


# -- control flow ------------------------------------------------------------------

def _if(n, tail=False):
    sub = tail_code if tail else code
    cond, then = code(n.cond), sub(n.then)
    if n.else_ is None:
        def if_(it, env):
            c = cond(it, env)
            return None if c is None or c is False else then(it, env)
        return if_
    else_ = sub(n.else_)
    def if_else(it, env):
        c = cond(it, env)
        return else_(it, env) if c is None or c is False else then(it, env)
    return if_else


# Loops evaluate to the value of their last completed iteration, or to the
# value given to `break` (nil for a bare `break`).
def _while(n):
    cond, body, line = code(n.cond), code(n.body), n.line
    def run(it, env):
        result = None
        while True:
            c = cond(it, env)
            if c is None or c is False:
                return result
            if it.steps_left is not None:
                it.tick(line)
            try:
                result = body(it, env)
            except _BreakSignal as b:
                return b.value
            except _ContinueSignal:
                pass
    return run


def _for(n):
    iterable, body, var, line = code(n.iterable), body_code(n.body), n.var, n.line
    plain = var.__class__ is str
    m = None if plain else pattern_code(var)
    def run(it, env):
        xs = iterable(it, env)
        if not isinstance(xs, (list, str, dict)):
            raise KilnRuntimeError.at(line, f"cannot iterate over {type_name(xs)} {_brief_show(xs)}")
        result = None
        for item in list(xs):                 # snapshot: pushing inside the loop is safe
            if it.steps_left is not None:
                it.tick(line)
            scope = Env(env)                  # fresh binding per iteration, so closures capture it
            if plain:
                if var != "_":
                    scope.vars[var] = item
            elif not m(item, scope.vars):
                bind(var, item, Env(env), line)   # mismatch: raises with the precise message
            try:
                result = body(it, scope)
            except _BreakSignal as b:
                return b.value
            except _ContinueSignal:
                pass
        return result
    return run


def _match(n, tail=False):
    sub = tail_code if tail else code
    subject, line = code(n.subject), n.line
    # (matcher, needs_scope) per alternative; an arm that binds nothing
    # (`0 ->`, `"quit" ->`, `_ ->`) runs in env itself, with no Env to allocate.
    arms = [([(pattern_code(p), not _binds_nothing(p)) for p in arm.patterns],
             None if arm.guard is None else code(arm.guard), sub(arm.body))
            for arm in n.arms]
    def run(it, env):
        v = subject(it, env)
        for alternatives, guard, body in arms:
            for m, needs_scope in alternatives:
                scope = Env(env) if needs_scope else env   # arm bindings are local to the arm
                if not m(v, scope.vars if needs_scope else None):
                    continue
                if guard is None:
                    return body(it, scope)
                g = guard(it, scope)
                if g is not None and g is not False:
                    return body(it, scope)
        raise KilnRuntimeError.at(line, f"no match arm fits {_brief(v)}")
    return run


def _break(n):
    value, line = (None if n.value is None else code(n.value)), n.line
    def run(it, env):
        raise _BreakSignal(None if value is None else value(it, env), line)
    return run


def _continue(n):
    line = n.line
    def run(it, env):
        raise _ContinueSignal(line)
    return run


def _return(n):
    value = code(n.value)
    def run(it, env):
        raise _ReturnSignal(value(it, env))
    return run


# -- functions and calls -----------------------------------------------------------

def plain_params(n):
    """A FnLit's parameter names when every one is a plain name, else None."""
    try:
        return n._plain
    except AttributeError:
        ps = n.params
        n._plain = tuple(ps) if all(p.__class__ is str and p != "_" for p in ps) else None
        return n._plain


def _fn(n):
    return lambda it, env: Function(n, env, it)


def _call(n):
    callee, line = code(n.callee), n.line
    args = [code(a) for a in n.args]
    if len(args) == 1:
        a0, = args
        return lambda it, env: it.call(callee(it, env), [a0(it, env)], line)
    if len(args) == 2:
        a0, a1 = args
        return lambda it, env: it.call(callee(it, env), [a0(it, env), a1(it, env)], line)
    return lambda it, env: it.call(callee(it, env), [a(it, env) for a in args], line)


def _pipe(n):
    value, line = code(n.value), n.line
    if isinstance(n.target, A.Call):
        callee = code(n.target.callee)
        args = [code(a) for a in n.target.args]
        def run(it, env):
            v = value(it, env)                # left side runs first
            f = callee(it, env)
            return it.call(f, [v] + [a(it, env) for a in args], line)
        return run
    target = code(n.target)
    def run(it, env):
        v = value(it, env)
        return it.call(target(it, env), [v], line)
    return run


def _import(n):
    return lambda it, env: it.import_module(n, env)


_COMPILERS = {
    A.Num: _const, A.Str: _const, A.Bool: _const, A.Nil: _nil, A.Var: _var,
    A.Template: _template, A.ListLit: _list, A.MapLit: _map,
    A.Index: _index, A.IndexAssign: _index_assign,
    A.Unary: _unary, A.Logical: _logical, A.Binary: _binary,
    A.Let: _let, A.Assign: _assign, A.Block: _block,
    A.If: _if, A.While: _while, A.For: _for, A.Match: _match,
    A.Break: _break, A.Continue: _continue, A.Return: _return,
    A.FnLit: _fn, A.Call: _call, A.Pipe: _pipe, A.Import: _import,
}
