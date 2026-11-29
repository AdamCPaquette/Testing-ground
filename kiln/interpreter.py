"""Tree-walking evaluator for Kiln."""
from . import ast as A
from .parser import parse


class KilnRuntimeError(Exception):
    pass


class _ReturnSignal(Exception):
    def __init__(self, value):
        self.value = value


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


def truthy(v):
    return not (v is None or v is False)


class Interpreter:
    def __init__(self, out=None):
        self.output = [] if out is None else out
        self.globals = Env()
        self._install_builtins()

    def _install_builtins(self):
        def print_(*args):
            line = " ".join(show(a) for a in args)
            self.output.append(line)
            return None

        def len_(x):
            if isinstance(x, (str, list)):
                return len(x)
            raise KilnRuntimeError(f"len() of {type_(x)}")

        def push(lst, x):
            lst.append(x)
            return lst

        def range_(a, b=None):
            return list(range(a)) if b is None else list(range(a, b))

        def type_(x):
            if x is None: return "nil"
            if isinstance(x, bool): return "bool"
            if isinstance(x, (int, float)): return "number"
            if isinstance(x, str): return "string"
            if isinstance(x, list): return "list"
            if isinstance(x, (Function, Builtin)): return "fn"
            return "unknown"

        builtins = {
            "print": print_, "len": len_, "push": push, "range": range_,
            "type": type_, "str": show, "pop": lambda l: l.pop(),
        }
        for name, f in builtins.items():
            self.globals.define(name, Builtin(name, f))

    def run(self, src):
        return self.eval(parse(src), self.globals)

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

    def eval_While(self, n, env):
        result = None
        while truthy(self.eval(n.cond, env)):
            result = self.eval(n.body, env)
        return result

    def eval_FnLit(self, n, env):
        fn = Function(n, env, self)
        return fn

    def eval_Return(self, n, env):
        raise _ReturnSignal(self.eval(n.value, env))

    def eval_Call(self, n, env):
        callee = self.eval(n.callee, env)
        args = [self.eval(a, env) for a in n.args]
        if not callable(callee) or not isinstance(callee, (Function, Builtin)):
            raise KilnRuntimeError(f"line {n.line}: {show(callee)} is not callable")
        try:
            return callee(*args)
        except TypeError as e:
            if isinstance(callee, Builtin):
                raise KilnRuntimeError(f"line {n.line}: {callee.name}(): {e}")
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
