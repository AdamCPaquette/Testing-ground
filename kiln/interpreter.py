"""Tree-walking evaluator for Kiln."""
import difflib
import math
import operator
import os
import sys
from . import ast as A
from .parser import parse
from .errors import KilnError, KilnRuntimeError, KilnSyntaxError, Frame

# Each Kiln call costs a handful of Python frames. Give programs real headroom,
# and turn the eventual RecursionError into a Kiln "stack overflow".
MAX_DEPTH = 2_000
sys.setrecursionlimit(max(sys.getrecursionlimit(), 30_000))

_PRELUDE_PATH = os.path.join(os.path.dirname(__file__), "prelude.kn")
LIB_DIR = os.path.join(os.path.dirname(__file__), "lib")     # standard modules, e.g. import "json"


def resolve_module(path, importer_file):
    """Find a module file: relative to the importing file, then in kiln/lib.

    Returns an absolute path, or None. ".kn" is added when there's no extension.
    """
    if not os.path.splitext(path)[1]:
        path += ".kn"
    base = os.path.dirname(importer_file) if importer_file and not importer_file.startswith("<") else os.getcwd()
    for candidate in (os.path.join(base, path), os.path.join(LIB_DIR, path)):
        if os.path.isfile(candidate):
            return os.path.realpath(candidate)
    return None


def module_exports(env):
    """A module's exports: its top-level names, minus `_private` ones."""
    return {k: v for k, v in env.vars.items() if not k.startswith("_")}
_prelude_ast = None


def _prelude():
    """Parse prelude.kn once per process and reuse the AST."""
    global _prelude_ast
    if _prelude_ast is None:
        with open(_PRELUDE_PATH) as f:
            _prelude_ast = parse(f.read(), "<prelude>")
    return _prelude_ast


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
    return KilnRuntimeError.at(sig.line, f"'{word}' outside of a loop")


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
            raise KilnRuntimeError.at(line, f"undefined name '{name}'{self._suggest(name)}")
        return env.vars[name]

    def _suggest(self, name):
        names, env = set(), self
        while env is not None:
            names.update(env.vars)
            env = env.parent
        close = difflib.get_close_matches(name, sorted(names), n=1, cutoff=0.7)
        return f" (did you mean '{close[0]}'?)" if close else ""

    def set(self, name, value, line=0):
        env = self.find(name)
        if env is None:
            raise KilnRuntimeError.at(line, f"cannot assign to undefined '{name}' (use let)")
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
        vars_ = env.vars
        for p, a in zip(params, args):
            if p.__class__ is str:
                if p != "_":
                    vars_[p] = a
            else:
                bind(p, a, env)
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
    if isinstance(v, dict):
        if not v:
            return "%{}"
        return "%{" + ", ".join(f"{_show_key(k)}: {repr_(x)}" for k, x in v.items()) + "}"
    return str(v)


def _show_key(k):
    if isinstance(k, str) and (k.isidentifier()):
        return k
    return f"[{repr_(k)}]"


_REPR_ESCAPES = {"\\": "\\\\", '"': '\\"', "\n": "\\n", "\t": "\\t", "\r": "\\r", "\0": "\\0", "{": "\\{", "}": "\\}"}


def repr_(v):
    """A string as Kiln source (so `{` is escaped, never read as a hole)."""
    if isinstance(v, str):
        return '"' + "".join(_REPR_ESCAPES.get(c, c) for c in v) + '"'
    return show(v)


def type_name(x):
    if x is None: return "nil"
    if isinstance(x, bool): return "bool"
    if isinstance(x, (int, float)): return "number"
    if isinstance(x, str): return "string"
    if isinstance(x, list): return "list"
    if isinstance(x, dict): return "map"
    if isinstance(x, (Function, Builtin)): return "fn"
    return "unknown"


def truthy(v):
    return not (v is None or v is False)


def _key(k, line=0):
    """Map keys must be immutable Kiln values."""
    if k is None or isinstance(k, (str, int, float, bool)):
        return k
    raise KilnRuntimeError.at(line, f"a {type_name(k)} can't be a map key")


def _destructure(pattern, value, out):
    """Match `value` against `pattern`, collecting bindings into the dict `out`.

    Returns None on success, or a message saying why it didn't match. This is
    the single pattern walker: `bind` raises on a mismatch, `try_bind` doesn't.
    Patterns: a name (str), A.PLit, A.PList([..], rest), or A.PMap([(key, pat)]).
    `_` binds nothing. Keys named in a map pattern must be present.
    """
    if isinstance(pattern, str):
        if pattern != "_":
            out[pattern] = value
        return None
    if isinstance(pattern, A.PLit):
        if _eq(pattern.value, value):
            return None
        return f"expected {repr_(pattern.value)}, got {repr_(value)}"
    if isinstance(pattern, A.PList):
        if not isinstance(value, list):
            return f"cannot destructure {type_name(value)} {repr_(value)} as a list"
        n = len(pattern.items)
        if len(value) < n or (pattern.rest is None and len(value) != n):
            want = f"at least {n}" if pattern.rest is not None else str(n)
            return f"expected {want} items to destructure, got {len(value)}"
        for p, v in zip(pattern.items, value):
            err = _destructure(p, v, out)
            if err:
                return err
        if pattern.rest is not None:
            return _destructure(pattern.rest, value[n:], out)
        return None
    if isinstance(pattern, A.PMap):
        if not isinstance(value, dict):
            return f"cannot destructure {type_name(value)} {repr_(value)} as a map"
        for key, p in pattern.entries:
            # A key named in a pattern must be present (turn 7). Otherwise
            # %{ok: v} would match every map and `match` couldn't tell maps apart.
            if key not in value:
                return f"map has no key {repr_(key)}"
            err = _destructure(p, value[key], out)
            if err:
                return err
        return None
    raise KilnRuntimeError(f"bad pattern {pattern!r}")


def try_bind(pattern, value, env):
    """Bind if `value` matches `pattern` and return True; else bind nothing."""
    out = {}
    if _destructure(pattern, value, out) is not None:
        return False
    for name, v in out.items():
        env.define(name, v)
    return True


def bind(pattern, value, env, line=0):
    """Destructure `value` against `pattern`, defining names in `env` or raising."""
    out = {}
    err = _destructure(pattern, value, out)
    if err is not None:
        raise KilnRuntimeError.at(line, f"{err}")
    for name, v in out.items():
        env.define(name, v)


class Interpreter:
    def __init__(self, out=None, profiler=None):
        self.depth = 0
        self.profiler = None   # set after the prelude loads, so it isn't profiled
        self.tests = []      # (name, fn) registered by test(); see kiln.testing
        self.modules = {}    # realpath -> exports map (each module runs once)
        self.loading = []    # realpaths currently being imported, for cycle errors
        self.output = [] if out is None else out
        # Builtins and the Kiln-written prelude live in an outer scope, so a
        # user's top-level `let map = ...` shadows rather than clobbers them.
        self.builtins = Env()
        self._install_builtins()
        self.eval_Block(_prelude(), self.builtins, new_scope=False)
        self.globals = Env(self.builtins)
        self.profiler = profiler

    def _install_builtins(self):
        def print_(*args):
            line = " ".join(show(a) for a in args)
            self.output.append(line)
            return None

        def len_(x):
            if isinstance(x, (str, list, dict)):
                return len(x)
            raise KilnRuntimeError(f"len() of {type_name(x)}")

        def push(lst, x):
            lst.append(x)
            return lst

        def range_(a, b=None):
            return list(range(a)) if b is None else list(range(a, b))

        def need_map(name, m):
            if not isinstance(m, dict):
                raise KilnRuntimeError(f"{name}() expects a map, got {type_name(m)}")
            return m

        def remove(m, k):
            return need_map("remove", m).pop(_key(k), None)

        def need(kind, name, *vals):
            check = {"string": lambda v: isinstance(v, str), "number": _num,
                     "list": lambda v: isinstance(v, list)}[kind]
            for v in vals:
                if not check(v):
                    raise KilnRuntimeError(f"{name}() expects a {kind}, got {type_name(v)} {repr_(v)}")
            return vals[0]

        def split(s, sep=None):
            need("string", "split", s)
            if sep is None:
                return s.split()                 # on runs of whitespace
            if need("string", "split", sep) == "":
                return list(s)
            return s.split(sep)

        # Moved from the prelude in turn 11, guided by `kiln --profile`.
        def join(xs, sep):
            need("string", "join", sep)
            return sep.join(show(x) for x in _iterable("join", xs))

        def contains(xs, target):
            return any(_eq(x, target) for x in _iterable("contains", xs))

        def slice_(xs, start, end=None):
            """xs[start:end] for lists and strings; negative indexes count from the end."""
            if not isinstance(xs, (list, str)):
                raise KilnRuntimeError(f"slice() expects a list or string, got {type_name(xs)}")
            for v in (start, end):
                if v is not None and (isinstance(v, bool) or not isinstance(v, int)):
                    raise KilnRuntimeError(f"slice() indexes must be integers, got {repr_(v)}")
            return xs[start:end]

        def ord_(c):
            if not (isinstance(c, str) and len(c) == 1):
                raise KilnRuntimeError(f"ord() expects one character, got {repr_(c)}")
            return ord(c)

        def chr_(n):
            if isinstance(n, bool) or not isinstance(n, int) or not 0 <= n < 0x110000:
                raise KilnRuntimeError(f"chr() expects a code point, got {repr_(n)}")
            return chr(n)

        def num(s):
            """Parse a number from a string; nil if it isn't one."""
            if _num(s):
                return s
            need("string", "num", s)
            try:
                return int(s.replace("_", ""))
            except ValueError:
                try:
                    f = float(s)
                    return f if f == f and abs(f) != float("inf") else None
                except ValueError:
                    return None

        def round_(x, digits=0):
            need("number", "round", x, digits)
            r = round(x, int(digits))            # banker's rounding, like Python
            return int(r) if digits == 0 else r

        def sqrt(x):
            if need("number", "sqrt", x) < 0:
                raise KilnRuntimeError(f"sqrt() of negative number {show(x)}")
            r = x ** 0.5
            return int(r) if isinstance(x, int) and int(r) ** 2 == x else r

        def sort_by(xs, key):
            need("list", "sort_by", xs)
            decorated = [(_sort_key(self.call(key, [x], None), "sort_by"), i, x)
                         for i, x in enumerate(xs)]
            try:
                decorated.sort(key=lambda t: (t[0], t[1]))   # stable
            except TypeError:
                raise KilnRuntimeError("sort_by(): keys must all be numbers, all strings, or lists of those") from None
            return [x for _, _, x in decorated]

        def sort(xs):
            need("list", "sort", xs)
            keys = [_sort_key(x, "sort") for x in xs]
            try:
                order = sorted(range(len(xs)), key=lambda i: keys[i])
            except TypeError:
                raise KilnRuntimeError("sort(): can't order a mix of numbers and strings") from None
            return [xs[i] for i in order]

        def index_of(xs, x):
            """Position of a substring in a string, or of an item in a list; nil if absent."""
            if isinstance(xs, str):
                i = xs.find(need("string", "index_of", x))
                return i if i >= 0 else None
            for i, item in enumerate(need("list", "index_of", xs)):
                if _eq(item, x):
                    return i
            return None

        def text(name, f):
            return lambda s, *a: f(need("string", name, s, *a), *a)

        # -- errors as values, and tests (turn 7) ----------------------------
        def error(value):
            msg = value if isinstance(value, str) else repr_(value)
            e = KilnRuntimeError(msg)
            e.value = value              # any Kiln value can be raised
            raise e

        def try_(f, *args):
            try:
                return {"ok": self.call(f, list(args), None)}
            except KilnRuntimeError as e:
                return error_value(e)

        def assert_(cond, msg="assertion failed"):
            if not truthy(cond):
                error(msg)
            return True

        def assert_eq(actual, expected, label=None):
            if not _eq(actual, expected):
                what = f"{label}: " if label is not None else ""
                error(f"{what}expected {repr_(expected)}, got {repr_(actual)}")
            return True

        def test(name, f):
            if not isinstance(f, (Function, Builtin)):
                raise KilnRuntimeError(f"test(): expected a function, got {type_name(f)}")
            self.tests.append((show(name), f))
            return None

        builtins = {
            "error": error, "try": try_, "assert": assert_, "assert_eq": assert_eq,
            "test": test,
            # strings
            "split": split, "num": num,
            "ord": ord_, "chr": chr_, "slice": slice_,
            "join": join, "contains": contains,
            "upper": text("upper", str.upper), "lower": text("lower", str.lower),
            "trim": text("trim", str.strip),
            "starts_with": text("starts_with", str.startswith),
            "ends_with": text("ends_with", str.endswith),
            "replace": text("replace", str.replace),
            "repeat": lambda s, n: need("string", "repeat", s) * int(need("number", "repeat", n)),
            "index_of": index_of,
            # numbers
            "abs": lambda x: abs(need("number", "abs", x)),
            "floor": lambda x: math.floor(need("number", "floor", x)),
            "ceil": lambda x: math.ceil(need("number", "ceil", x)),
            "round": round_, "sqrt": sqrt,
            # ordering
            "sort": sort, "sort_by": sort_by,
            "keys": lambda m: list(need_map("keys", m).keys()),
            "values": lambda m: list(need_map("values", m).values()),
            "entries": lambda m: [[k, v] for k, v in need_map("entries", m).items()],
            "has": lambda m, k: _key(k) in need_map("has", m),
            "remove": remove,
            "print": print_, "len": len_, "push": push, "range": range_,
            "type": type_name, "str": show, "pop": lambda l: l.pop(),
        }
        for name, f in builtins.items():
            self.builtins.define(name, Builtin(name, f))

    def run(self, src, file="<input>"):
        self.depth = 0
        # A script that is a real file counts as "being imported", so a module
        # importing it back reports a cycle instead of running it twice.
        me = os.path.realpath(file) if os.path.isfile(file) else None
        if me:
            self.loading.append(me)
        try:
            return self.eval_Block(parse(src, file), self.globals, new_scope=False)
        except (_BreakSignal, _ContinueSignal) as sig:
            raise _stray(sig) from None
        except _ReturnSignal as r:   # top-level return ends the program
            return r.value
        finally:
            if me:
                self.loading.remove(me)

    # -- evaluation ------------------------------------------------------
    def eval(self, node, env):
        # Table dispatch on the node's class (built once, see _dispatch_table).
        # This used to be getattr(self, "eval_" + name), ~30% of all run time.
        # Hot paths inside the interpreter call _DISPATCH[...] directly rather
        # than self.eval, which saves a Python frame per node.
        return _DISPATCH[node.__class__](self, node, env)

    def eval_Num(self, n, env): return n.value
    def eval_Str(self, n, env): return n.value
    def eval_Bool(self, n, env): return n.value
    def eval_Template(self, n, env):
        return "".join(p if isinstance(p, str) else show(_DISPATCH[p.__class__](self, p, env)) for p in n.parts)
    def eval_Nil(self, n, env): return None
    def eval_Var(self, n, env):
        name, e = n.name, env
        while e is not None:                  # Env.find, inlined: the hottest path
            if name in e.vars:
                return e.vars[name]
            e = e.parent
        return env.get(name, n.line)          # raises, with a suggestion
    def eval_ListLit(self, n, env):
        out = []
        for item in n.items:
            if isinstance(item, A.Spread):
                v = _DISPATCH[item.value.__class__](self, item.value, env)
                if not isinstance(v, (list, str)):
                    raise KilnRuntimeError.at(item.line, f"cannot spread {type_name(v)} into a list")
                out.extend(v)
            else:
                out.append(_DISPATCH[item.__class__](self, item, env))
        return out

    def eval_MapLit(self, n, env):
        out = {}
        for key, value in n.entries:
            if key is None:                      # ...spread
                v = _DISPATCH[value.value.__class__](self, value.value, env)
                if not isinstance(v, dict):
                    raise KilnRuntimeError.at(value.line, f"cannot spread {type_name(v)} into a map")
                out.update(v)
            else:
                out[_key(_DISPATCH[key.__class__](self, key, env))] = _DISPATCH[value.__class__](self, value, env)
        return out

    def eval_Block(self, n, env, new_scope=True):
        scope = Env(env) if new_scope else env
        result = None
        for stmt in n.body:
            result = _DISPATCH[stmt.__class__](self, stmt, scope)
        return result

    def eval_Let(self, n, env):
        value = _DISPATCH[n.value.__class__](self, n.value, env)
        if n.name.__class__ is str:           # plain `let x = ...`: skip pattern machinery
            if n.name != "_":
                env.vars[n.name] = value
        else:
            bind(n.name, value, env)
        return value

    def eval_Assign(self, n, env):
        value = _DISPATCH[n.value.__class__](self, n.value, env)
        env.set(n.name, value, n.line)
        return value

    def eval_IndexAssign(self, n, env):
        target = _DISPATCH[n.target.__class__](self, n.target, env)
        idx = _DISPATCH[n.index.__class__](self, n.index, env)
        value = _DISPATCH[n.value.__class__](self, n.value, env)
        if isinstance(target, dict):
            target[_key(idx, n.line)] = value
            return value
        if isinstance(target, str):
            raise KilnRuntimeError.at(n.line, f"strings are immutable")
        if not isinstance(target, list):
            raise KilnRuntimeError.at(n.line, f"cannot set index {repr_(idx)} on {type_name(target)} {repr_(target)}")
        if isinstance(idx, bool) or not isinstance(idx, int):
            raise KilnRuntimeError.at(n.line, f"list index must be an integer, got {repr_(idx)}")
        if not -len(target) <= idx < len(target):
            raise KilnRuntimeError.at(n.line, f"index {idx} out of range for list of length {len(target)}")
        target[idx] = value
        return value

    def eval_Index(self, n, env):
        target = _DISPATCH[n.target.__class__](self, n.target, env)
        idx = _DISPATCH[n.index.__class__](self, n.index, env)
        if isinstance(target, dict):
            return target.get(_key(idx, n.line))      # missing key -> nil
        if isinstance(idx, bool) or (isinstance(target, (list, str)) and not isinstance(idx, int)):
            raise KilnRuntimeError.at(n.line, f"{type_name(target)} index must be an integer, got {show(idx)}")
        if not isinstance(target, (list, str)):
            raise KilnRuntimeError.at(n.line, f"cannot index {type_name(target)} {repr_(target)} with {repr_(idx)}")
        if not -len(target) <= idx < len(target):
            raise KilnRuntimeError.at(n.line, f"index {idx} out of range for {type_name(target)} of length {len(target)}")
        return target[idx]

    def eval_Unary(self, n, env):
        v = _DISPATCH[n.operand.__class__](self, n.operand, env)
        if n.op == "-":
            if not isinstance(v, (int, float)) or isinstance(v, bool):
                raise KilnRuntimeError.at(n.line, f"cannot negate {show(v)}")
            return -v
        return not truthy(v)

    def eval_Logical(self, n, env):
        left = _DISPATCH[n.left.__class__](self, n.left, env)
        if n.op == "or":
            return left if truthy(left) else _DISPATCH[n.right.__class__](self, n.right, env)
        return _DISPATCH[n.right.__class__](self, n.right, env) if truthy(left) else left

    def eval_Binary(self, n, env):
        a, b = _DISPATCH[n.left.__class__](self, n.left, env), _DISPATCH[n.right.__class__](self, n.right, env)
        op = n.op
        # Fast path: two plain numbers (bools are excluded since type(True) is bool).
        ta, tb = a.__class__, b.__class__
        if (ta is int or ta is float) and (tb is int or tb is float):
            f = _NUM_OPS.get(op)
            if f is not None:
                return f(a, b)
        if op == "==": return _eq(a, b)
        if op == "!=": return not _eq(a, b)
        if op == "+" and isinstance(a, str) and isinstance(b, str): return a + b
        if op == "+" and isinstance(a, list) and isinstance(b, list): return a + b
        if op in ("<", "<=", ">", ">=") and isinstance(a, str) and isinstance(b, str):
            return {"<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b}[op]
        if not (_num(a) and _num(b)):
            raise KilnRuntimeError.at(n.line, f"cannot apply '{op}' to {type_name(a)} {repr_(a)} and {type_name(b)} {repr_(b)}")
        if op == "+": return a + b
        if op == "-": return a - b
        if op == "*": return a * b
        if op == "/":
            if b == 0:
                raise KilnRuntimeError.at(n.line, f"division by zero")
            q = a / b
            return int(q) if isinstance(a, int) and isinstance(b, int) and a % b == 0 else q
        if op == "%":
            if b == 0:
                raise KilnRuntimeError.at(n.line, f"modulo by zero")
            return a % b
        if op == "<": return a < b
        if op == "<=": return a <= b
        if op == ">": return a > b
        if op == ">=": return a >= b
        raise KilnRuntimeError(f"unknown operator {op}")

    def eval_If(self, n, env):
        if truthy(_DISPATCH[n.cond.__class__](self, n.cond, env)):
            return _DISPATCH[n.then.__class__](self, n.then, env)
        return _DISPATCH[n.else_.__class__](self, n.else_, env) if n.else_ is not None else None

    # Loops evaluate to the value of their last completed iteration, or to the
    # value given to `break` (nil for a bare `break`).
    def eval_While(self, n, env):
        result = None
        while truthy(_DISPATCH[n.cond.__class__](self, n.cond, env)):
            try:
                result = _DISPATCH[n.body.__class__](self, n.body, env)
            except _BreakSignal as b:
                return b.value
            except _ContinueSignal:
                pass
        return result

    def eval_For(self, n, env):
        it = _DISPATCH[n.iterable.__class__](self, n.iterable, env)
        if isinstance(it, str):
            items = list(it)
        elif isinstance(it, list):
            items = list(it)        # snapshot: pushing inside the loop is safe
        elif isinstance(it, dict):
            items = list(it)        # iterating a map yields its keys
        else:
            raise KilnRuntimeError.at(n.line, f"cannot iterate over {type_name(it)} {show(it)}")
        result = None
        for item in items:
            scope = Env(env)        # fresh binding per iteration, so closures capture it
            bind(n.var, item, scope, n.line)
            try:
                result = self.eval_Block(n.body, scope, new_scope=False)
            except _BreakSignal as b:
                return b.value
            except _ContinueSignal:
                pass
        return result

    def eval_Match(self, n, env):
        subject = _DISPATCH[n.subject.__class__](self, n.subject, env)
        for arm in n.arms:
            for pattern in arm.patterns:
                scope = Env(env)            # arm bindings are local to the arm
                if not try_bind(pattern, subject, scope):
                    continue
                if arm.guard is None or truthy(_DISPATCH[arm.guard.__class__](self, arm.guard, scope)):
                    return _DISPATCH[arm.body.__class__](self, arm.body, scope)
        raise KilnRuntimeError.at(n.line, f"no match arm fits {repr_(subject)}")

    def eval_Break(self, n, env):
        raise _BreakSignal(None if n.value is None else _DISPATCH[n.value.__class__](self, n.value, env), n.line)

    def eval_Continue(self, n, env):
        raise _ContinueSignal(n.line)

    def eval_Pipe(self, n, env):
        value = _DISPATCH[n.value.__class__](self, n.value, env)          # left side runs first
        if isinstance(n.target, A.Call):
            callee = _DISPATCH[n.target.callee.__class__](self, n.target.callee, env)
            args = [value] + [_DISPATCH[a.__class__](self, a, env) for a in n.target.args]
        else:
            callee, args = _DISPATCH[n.target.__class__](self, n.target, env), [value]
        return self.call(callee, args, n.line)

    def eval_Import(self, n, env):
        importer = getattr(n.line, "file", None)
        path = resolve_module(n.path, importer)
        if path is None:
            raise KilnRuntimeError.at(n.line, f"cannot find module \"{n.path}\"")
        if path in self.modules:
            return self.modules[path]
        if path in self.loading:
            cycle = self.loading[self.loading.index(path):] + [path]
            names = " -> ".join(os.path.relpath(p) for p in cycle)
            raise KilnRuntimeError.at(n.line, f"import cycle: {names}")
        with open(path) as f:
            src = f.read()
        module_env = Env(self.builtins)       # a module sees builtins + prelude, not our globals
        self.loading.append(path)
        try:
            self.eval_Block(parse(src, os.path.relpath(path)), module_env, new_scope=False)
        except _ReturnSignal:
            pass                              # a top-level return just ends the module early
        except KilnError as e:
            e.trace.append(Frame(f"import \"{n.path}\"", n.line))
            raise
        finally:
            self.loading.pop()
        self.modules[path] = exports = module_exports(module_env)
        return exports

    def eval_FnLit(self, n, env):
        fn = Function(n, env, self)
        return fn

    def eval_Return(self, n, env):
        raise _ReturnSignal(_DISPATCH[n.value.__class__](self, n.value, env))

    def eval_Call(self, n, env):
        callee = _DISPATCH[n.callee.__class__](self, n.callee, env)
        args = [_DISPATCH[a.__class__](self, a, env) for a in n.args]
        return self.call(callee, args, n.line)

    def call(self, callee, args, line):
        if not isinstance(callee, (Function, Builtin)):
            raise KilnRuntimeError.at(line, f"{show(callee)} is not callable")
        if self.depth >= MAX_DEPTH:
            raise KilnRuntimeError.at(line, f"stack overflow: more than {MAX_DEPTH} nested calls"
                                            f" (runaway recursion in {callee.name}?)")
        self.depth += 1
        prof = self.profiler
        if prof is not None:
            prof.enter(callee)
        try:
            return callee(*args)
        except KilnError as e:
            # Errors raised without a position (arity, builtins) point at the
            # call site; every user function the error passes through adds a frame.
            if e.pos is None:
                e.pos = line
            if isinstance(callee, Function):
                e.trace.append(Frame(callee.name, line))
            raise
        except TypeError as e:
            if isinstance(callee, Builtin):
                raise KilnRuntimeError.at(line, _builtin_type_error(callee, args, e)) from None
            raise
        finally:
            self.depth -= 1
            if prof is not None:
                prof.leave()


def _iterable(who, xs):
    """What `for x in xs` would visit: list items, string characters, map keys."""
    if isinstance(xs, (list, str, dict)):
        return xs
    raise KilnRuntimeError(f"{who}() expects a list, string or map, got {type_name(xs)}")


_NUM_OPS = {
    "+": operator.add, "-": operator.sub, "*": operator.mul,
    "<": operator.lt, "<=": operator.le, ">": operator.gt, ">=": operator.ge,
    "==": operator.eq, "!=": operator.ne,
}   # "/" and "%" need zero checks and int-preserving division, so they take the slow path


def _dispatch_table():
    table = {}
    for name in dir(A):
        cls = getattr(A, name)
        method = getattr(Interpreter, "eval_" + name, None)
        if isinstance(cls, type) and method is not None:
            table[cls] = method
    return table


def _builtin_type_error(b, args, e):
    """Turn Python's TypeError into Kiln wording; arity mismatches get a clean message."""
    import inspect
    try:
        inspect.signature(b.func).bind(*args)
    except TypeError:
        try:
            ps = inspect.signature(b.func).parameters.values()
            lo = sum(1 for p in ps if p.default is p.empty)
            want = str(lo) if lo == len(ps) else f"{lo} to {len(ps)}"
            return f"{b.name}() takes {want} arg{'s' * (want != '1')}, got {len(args)}"
        except (TypeError, ValueError):
            pass
    return f"{b.name}(): {e}"


def error_value(e):
    """A caught KilnRuntimeError as a Kiln map, for try() and the test runner."""
    pos = e.pos
    return {
        "err": e.msg,
        "value": getattr(e, "value", e.msg),
        "line": int(pos) if pos else None,
        "file": getattr(pos, "file", None),
        "trace": [f.name for f in e.trace],
    }


def _sort_key(v, who):
    """Numbers, strings and lists of them are orderable; bools/nil/maps aren't."""
    if _num(v) or isinstance(v, str):
        return v
    if isinstance(v, list):
        return tuple(_sort_key(x, who) for x in v)
    raise KilnRuntimeError(f"{who}(): can't order {type_name(v)} {repr_(v)}")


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


_DISPATCH = _dispatch_table()
