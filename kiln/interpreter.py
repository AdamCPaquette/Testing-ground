"""Tree-walking evaluator for Kiln."""
import os
from . import ast as A
from .parser import parse

_PRELUDE_PATH = os.path.join(os.path.dirname(__file__), "prelude.kn")
_prelude_ast = None


def _prelude():
    """Parse prelude.kn once per process and reuse the AST."""
    global _prelude_ast
    if _prelude_ast is None:
        with open(_PRELUDE_PATH) as f:
            _prelude_ast = parse(f.read())
    return _prelude_ast


class KilnRuntimeError(Exception):
    pass


class _ReturnSignal(Exception):
    def __init__(self, value):
        self.value = value


class _BreakSignal(Exception):
    def __init__(self, value, line):
        self.value, self.line = value, line


class _ContinueSignal(Exception):
    def __init__(self, line):
        self.line = line


def _stray(sig):
    word = "break" if isinstance(sig, _BreakSignal) else "continue"
    return KilnRuntimeError(f"line {sig.line}: '{word}' outside of a loop")


class Env:
    def __init__(self, parent=None):
        self.vars, self.parent = {}, parent

    def define(self, name, value):
        self.vars[name] = value

    def find(self, name):
        env = self
        while env is not None:
            if name in env.vars:
                return env
            env = env.parent
        return None

    def get(self, name, line=0):
        env = self.find(name)
        if env is None:
            raise KilnRuntimeError(f"line {line}: undefined name '{name}'")
        return env.vars[name]

    def set(self, name, value, line=0):
        env = self.find(name)
        if env is None:
            raise KilnRuntimeError(f"line {line}: cannot assign to undefined '{name}' (use let)")
        env.vars[name] = value


class Function:
    def __init__(self, node, closure, interp):
        self.node, self.closure, self.interp = node, closure, interp

    @property
    def name(self):
        return self.node.name

    def __call__(self, *args):
        params = self.node.params
        if len(args) != len(params):
            raise KilnRuntimeError(f"{self.name}() takes {len(params)} args, got {len(args)}")
        env = Env(self.closure)
        for p, a in zip(params, args):
            env.define(p, a)
        try:
            return self.interp.eval(self.node.body, env)
        except _ReturnSignal as r:
            return r.value
        except (_BreakSignal, _ContinueSignal) as sig:
            raise _stray(sig) from None

    def __repr__(self):
        return f"<fn {self.name}>"


class Builtin:
    def __init__(self, name, func):
        self.name, self.func = name, func

    def __call__(self, *args):
        return self.func(*args)

    def __repr__(self):
        return f"<builtin {self.name}>"


def show(v):
    """Kiln's canonical string form of a value."""
    if v is None:
        return "nil"
    if v is True:
        return "true"
    if v is False:
        return "false"
    if isinstance(v, float) and v.is_integer() and abs(v) < 1e16:
        return f"{v:.1f}"
    if isinstance(v, list):
        return "[" + ", ".join(repr_(x) for x in v) + "]"
    return str(v)


def repr_(v):
    return '"' + v.replace('"', '\\"') + '"' if isinstance(v, str) else show(v)


def type_name(x):
    if x is None: return "nil"
    if isinstance(x, bool): return "bool"
    if isinstance(x, (int, float)): return "number"
    if isinstance(x, str): return "string"
    if isinstance(x, list): return "list"
    if isinstance(x, (Function, Builtin)): return "fn"
    return "unknown"


def truthy(v):
    return not (v is None or v is False)


class Interpreter:
    def __init__(self, out=None):
        self.output = [] if out is None else out
        # Builtins and the Kiln-written prelude live in an outer scope, so a
        # user's top-level `let map = ...` shadows rather than clobbers them.
        self.builtins = Env()
        self._install_builtins()
        self.eval_Block(_prelude(), self.builtins, new_scope=False)
        self.globals = Env(self.builtins)

    def _install_builtins(self):
        def print_(*args):
            line = " ".join(show(a) for a in args)
            self.output.append(line)
            return None

        def len_(x):
            if isinstance(x, (str, list)):
                return len(x)
            raise KilnRuntimeError(f"len() of {type_name(x)}")

        def push(lst, x):
            lst.append(x)
            return lst

        def range_(a, b=None):
            return list(range(a)) if b is None else list(range(a, b))

        builtins = {
            "print": print_, "len": len_, "push": push, "range": range_,
            "type": type_name, "str": show, "pop": lambda l: l.pop(),
        }
        for name, f in builtins.items():
            self.builtins.define(name, Builtin(name, f))

    def run(self, src):
        try:
            return self.eval_Block(parse(src), self.globals, new_scope=False)
        except (_BreakSignal, _ContinueSignal) as sig:
            raise _stray(sig) from None
        except _ReturnSignal as r:   # top-level return ends the program
            return r.value

    # -- evaluation ------------------------------------------------------
    def eval(self, node, env):
        method = getattr(self, "eval_" + type(node).__name__)
        return method(node, env)

    def eval_Num(self, n, env): return n.value
    def eval_Str(self, n, env): return n.value
    def eval_Bool(self, n, env): return n.value
    def eval_Nil(self, n, env): return None
    def eval_Var(self, n, env): return env.get(n.name, n.line)
    def eval_ListLit(self, n, env): return [self.eval(i, env) for i in n.items]

    def eval_Block(self, n, env, new_scope=True):
        scope = Env(env) if new_scope else env
        result = None
        for stmt in n.body:
            result = self.eval(stmt, scope)
        return result

    def eval_Let(self, n, env):
        value = self.eval(n.value, env)
        env.define(n.name, value)
        return value

    def eval_Assign(self, n, env):
        value = self.eval(n.value, env)
        env.set(n.name, value, n.line)
        return value

    def eval_IndexAssign(self, n, env):
        target = self.eval(n.target, env)
        idx = self.eval(n.index, env)
        value = self.eval(n.value, env)
        try:
            target[idx] = value
        except (IndexError, TypeError) as e:
            raise KilnRuntimeError(f"line {n.line}: bad index assignment: {e}")
        return value

    def eval_Index(self, n, env):
        target = self.eval(n.target, env)
        idx = self.eval(n.index, env)
        try:
            return target[idx]
        except (IndexError, TypeError, KeyError) as e:
            raise KilnRuntimeError(f"line {n.line}: bad index {show(idx)}: {e}")

    def eval_Unary(self, n, env):
        v = self.eval(n.operand, env)
        if n.op == "-":
            if not isinstance(v, (int, float)) or isinstance(v, bool):
                raise KilnRuntimeError(f"cannot negate {show(v)}")
            return -v
        return not truthy(v)

    def eval_Logical(self, n, env):
        left = self.eval(n.left, env)
        if n.op == "or":
            return left if truthy(left) else self.eval(n.right, env)
        return self.eval(n.right, env) if truthy(left) else left

    def eval_Binary(self, n, env):
        a, b = self.eval(n.left, env), self.eval(n.right, env)
        op = n.op
        if op == "==": return _eq(a, b)
        if op == "!=": return not _eq(a, b)
        if op == "+" and isinstance(a, str) and isinstance(b, str): return a + b
        if op == "+" and isinstance(a, list) and isinstance(b, list): return a + b
        if not (_num(a) and _num(b)):
            raise KilnRuntimeError(f"line {n.line}: cannot apply '{op}' to {show(a)} and {show(b)}")
        if op == "+": return a + b
        if op == "-": return a - b
        if op == "*": return a * b
        if op == "/":
            if b == 0:
                raise KilnRuntimeError(f"line {n.line}: division by zero")
            q = a / b
            return int(q) if isinstance(a, int) and isinstance(b, int) and a % b == 0 else q
        if op == "%":
            if b == 0:
                raise KilnRuntimeError(f"line {n.line}: modulo by zero")
            return a % b
        if op == "<": return a < b
        if op == "<=": return a <= b
        if op == ">": return a > b
        if op == ">=": return a >= b
        raise KilnRuntimeError(f"unknown operator {op}")

    def eval_If(self, n, env):
        if truthy(self.eval(n.cond, env)):
            return self.eval(n.then, env)
        return self.eval(n.else_, env) if n.else_ is not None else None

    # Loops evaluate to the value of their last completed iteration, or to the
    # value given to `break` (nil for a bare `break`).
    def eval_While(self, n, env):
        result = None
        while truthy(self.eval(n.cond, env)):
            try:
                result = self.eval(n.body, env)
            except _BreakSignal as b:
                return b.value
            except _ContinueSignal:
                pass
        return result

    def eval_For(self, n, env):
        it = self.eval(n.iterable, env)
        if isinstance(it, str):
            items = list(it)
        elif isinstance(it, list):
            items = list(it)        # snapshot: pushing inside the loop is safe
        else:
            raise KilnRuntimeError(f"line {n.line}: cannot iterate over {type_name(it)} {show(it)}")
        result = None
        for item in items:
            scope = Env(env)        # fresh binding per iteration, so closures capture it
            scope.define(n.var, item)
            try:
                result = self.eval_Block(n.body, scope, new_scope=False)
            except _BreakSignal as b:
                return b.value
            except _ContinueSignal:
                pass
        return result

    def eval_Break(self, n, env):
        raise _BreakSignal(None if n.value is None else self.eval(n.value, env), n.line)

    def eval_Continue(self, n, env):
        raise _ContinueSignal(n.line)

    def eval_Pipe(self, n, env):
        value = self.eval(n.value, env)          # left side runs first
        if isinstance(n.target, A.Call):
            callee = self.eval(n.target.callee, env)
            args = [value] + [self.eval(a, env) for a in n.target.args]
        else:
            callee, args = self.eval(n.target, env), [value]
        return self.call(callee, args, n.line)

    def eval_FnLit(self, n, env):
        fn = Function(n, env, self)
        return fn

    def eval_Return(self, n, env):
        raise _ReturnSignal(self.eval(n.value, env))

    def eval_Call(self, n, env):
        callee = self.eval(n.callee, env)
        args = [self.eval(a, env) for a in n.args]
        return self.call(callee, args, n.line)

    def call(self, callee, args, line):
        if not isinstance(callee, (Function, Builtin)):
            raise KilnRuntimeError(f"line {line}: {show(callee)} is not callable")
        try:
            return callee(*args)
        except TypeError as e:
            if isinstance(callee, Builtin):
                raise KilnRuntimeError(f"line {line}: {callee.name}(): {e}")
            raise


def _eq(a, b):
    if _num(a) and _num(b):
        return a == b
    return type(a) is type(b) and a == b


def _num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def run(src):
    """Run source, return (last_value, printed_lines)."""
    interp = Interpreter()
    value = interp.run(src)
    return value, interp.output
