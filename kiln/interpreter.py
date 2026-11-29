"""The Kiln interpreter: environments, values, builtins, calls and modules.

Evaluation itself is done by closures compiled from the AST (kiln/compiler.py)."""
import difflib
import math
import operator
import os
import sys
from . import ast as A
from .parser import parse
from .errors import KilnError, KilnRuntimeError, KilnSyntaxError, Frame
from .host import Host, KilnExit, builtins as host_builtins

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
    __slots__ = ("vars", "parent")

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
        if env.parent is None:
            # Builtins and the prelude are shared by every scope (and every
            # context); `push = 1` would break `map` for everyone. Shadow instead.
            raise KilnRuntimeError.at(line, f"cannot assign to builtin '{name}' (use let to shadow it)")
        env.vars[name] = value


class Function:
    def __init__(self, node, closure, interp):
        self.node, self.closure, self.interp = node, closure, interp
        self.code = C.tail_code(node.body)    # compiled once per FnLit; tail returns are free
        self.plain = C.plain_params(node)     # the param names, if all are plain (not `_` or patterns)

    @property
    def name(self):
        return self.node.name

    def __call__(self, *args):
        params = self.node.params
        if len(args) != len(params):
            n = len(params)
            raise KilnRuntimeError(f"{self.name}() takes {n} arg{'s' * (n != 1)}, got {len(args)}")
        env = Env(self.closure)
        if self.plain is not None:
            env.vars = dict(zip(self.plain, args))
        else:
            vars_ = env.vars
            for p, a in zip(params, args):
                if p.__class__ is str:
                    if p != "_":
                        vars_[p] = a
                else:
                    bind(p, a, env)
        try:
            return self.code(self.interp, env)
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
    if v.__class__ is int and not -_SMALL_INT < v < _SMALL_INT:
        return _int_str(v)
    return str(v)


# Python refuses int <-> str conversions over 4,300 digits (a guard against
# quadratic-time conversion), which used to crash `print(2 ** 20000)` with a
# raw ValueError. Kiln allows up to MAX_INT_DIGITS and errors beyond that.
MAX_INT_DIGITS = 100_000
_SMALL_INT = 10 ** 4000


def _with_int_digits(f, arg):
    old = sys.get_int_max_str_digits()
    sys.set_int_max_str_digits(0)
    try:
        return f(arg)
    finally:
        sys.set_int_max_str_digits(old)


def _int_str(v):
    digits = int(v.bit_length() * 0.30103) + 1
    if digits > MAX_INT_DIGITS:
        raise KilnRuntimeError(f"integer too large to show (about {digits:,} digits; the limit is {MAX_INT_DIGITS:,})")
    return _with_int_digits(str, v)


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


def _measure(v, limit):
    """How much work showing or comparing `v` takes: 1 per item, plus string
    lengths, counting shared sub-values every time they're reached (that is
    the real cost: [a, a] prints `a` twice). Iterative, and stops as soon as
    the count passes `limit`, so it's cheap even for a 2^40-leaf value."""
    n, stack = 0, [v]
    while stack and n <= limit:
        x = stack.pop()
        if x.__class__ is str:
            n += len(x)
        elif x.__class__ is list:
            n += len(x) + 1
            stack.extend(x)
        elif x.__class__ is dict:
            n += 2 * len(x) + 1
            stack.extend(x)
            stack.extend(x.values())
        else:
            n += 1
    return n


_BIG_SHOW = 1 << 4096
_TOO_DEEP = "nested too deeply to handle: a value or the code has more levels than Python's stack allows"


class _Enough(Exception):
    pass


def _brief(v, limit=1000, top_show=False):
    """repr_(v) for error messages, but bounded: at most ~`limit` characters
    and 30 levels deep, ending in "…" when cut. Identical to repr_ (or show,
    with top_show) for anything that fits, so short messages don't change."""
    out, size = [], [0]

    def emit(text):
        out.append(text)
        size[0] += len(text)
        if size[0] > limit:
            raise _Enough

    def walk(x, depth, top=False):
        if x.__class__ is list:
            if depth > 30:
                return emit("[…]")
            emit("[")
            for i, y in enumerate(x):
                if i:
                    emit(", ")
                walk(y, depth + 1)
            emit("]")
        elif x.__class__ is dict:
            if not x:
                return emit("%{}")
            if depth > 30:
                return emit("%{…}")
            emit("%{")
            for i, (k, y) in enumerate(x.items()):
                if i:
                    emit(", ")
                emit(_show_key(k) + ": ")
                walk(y, depth + 1)
            emit("}")
        else:
            emit(show(x) if top and top_show or x.__class__ is not str else repr_(x))

    try:
        walk(v, 0, top=True)
        return "".join(out)
    except _Enough:
        return "".join(out)[:limit] + "…"


def _brief_show(v):
    return _brief(v, top_show=True)


def type_name(x):
    if x is None: return "nil"
    if isinstance(x, bool): return "bool"
    if isinstance(x, (int, float)): return "number"
    if isinstance(x, str): return "string"
    if isinstance(x, list): return "list"
    if isinstance(x, dict): return "map"
    if isinstance(x, (Function, Builtin)): return "fn"
    if isinstance(x, Context): return "context"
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
        return f"expected {_brief(pattern.value)}, got {_brief(value)}"
    if isinstance(pattern, A.PList):
        if not isinstance(value, list):
            return f"cannot destructure {type_name(value)} {_brief(value)} as a list"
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
            return f"cannot destructure {type_name(value)} {_brief(value)} as a map"
        for key, p in pattern.entries:
            # A key named in a pattern must be present (turn 7). Otherwise
            # %{ok: v} would match every map and `match` couldn't tell maps apart.
            if key not in value:
                return f"map has no key {_brief(key)}"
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
    def __init__(self, out=None, profiler=None, host=None):
        self.depth = 0
        self.steps_left = self.steps_limit = None   # set only while a step-limited eval() runs
        self.host = Host() if host is None else host   # stdin, stderr, files, args: see kiln/host.py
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
            line = " ".join(self.show(a) for a in args)
            if self.steps_left is not None:
                self.charge(len(line), "print()")
            self.output.append(line)
            return None

        def len_(x):
            if isinstance(x, (str, list, dict)):
                return len(x)
            raise KilnRuntimeError(f"len() of {type_name(x)}")

        def push(lst, x):
            need("list", "push", lst).append(x)
            return lst

        def pop(lst):
            if not need("list", "pop", lst):
                raise KilnRuntimeError("pop() of an empty list")
            return lst.pop()

        def repeat(s, n):
            need("string", "repeat", s)
            n = int(need("number", "repeat", n))
            if self.steps_left is not None:
                self.charge(len(s) * n, "repeat()")
            return s * n

        def range_(a, b=None):
            r = range(a) if b is None else range(a, b)
            if self.steps_left is not None:
                self.charge(len(r), "range()")
            return list(r)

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
                    raise KilnRuntimeError(f"{name}() expects a {kind}, got {type_name(v)} {_brief(v)}")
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
            if self.steps_left is not None:
                self.charge_value(xs, "join()")
            parts = [show(x) for x in _iterable("join", xs)]
            if self.steps_left is not None:
                self.charge(sum(map(len, parts)) + len(sep) * max(len(parts) - 1, 0), "join()")
            return sep.join(parts)

        def contains(xs, target):
            if self.steps_left is not None:
                self.charge_value([xs, target], "contains()")
            return any(_eq(x, target) for x in _iterable("contains", xs))

        def replace(s, old, new):
            need("string", "replace", s, old, new)
            if self.steps_left is not None:           # replace("aaa", "a", s) can grow s quadratically
                hits = len(s) + 1 if old == "" else s.count(old)
                self.charge(len(s) + hits * max(len(new) - len(old), 0), "replace()")
            return s.replace(old, new)

        def slice_(xs, start, end=None):
            """xs[start:end] for lists and strings; negative indexes count from the end."""
            if not isinstance(xs, (list, str)):
                raise KilnRuntimeError(f"slice() expects a list or string, got {type_name(xs)}")
            for v in (start, end):
                if v is not None and (isinstance(v, bool) or not isinstance(v, int)):
                    raise KilnRuntimeError(f"slice() indexes must be integers, got {_brief(v)}")
            return xs[start:end]

        def ord_(c):
            if not (isinstance(c, str) and len(c) == 1):
                raise KilnRuntimeError(f"ord() expects one character, got {_brief(c)}")
            return ord(c)

        def chr_(n):
            if isinstance(n, bool) or not isinstance(n, int) or not 0 <= n < 0x110000:
                raise KilnRuntimeError(f"chr() expects a code point, got {_brief(n)}")
            return chr(n)

        def num(s):
            """Parse a number from a string; nil if it isn't one."""
            if _num(s):
                return s
            need("string", "num", s)
            try:
                text = s.replace("_", "")
                if self.steps_left is not None and len(text) > 64:    # decimal parsing is superlinear
                    self.charge(len(text) * (1 + len(text) // 4000), "num()")
                if len(text) > 4000 and len(text) <= MAX_INT_DIGITS + 1 and text.lstrip("+-").isdigit():
                    return _with_int_digits(int, text)     # long digit strings (see _int_str)
                return int(text)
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

        def exp(x):
            try:
                return math.exp(need("number", "exp", x))
            except OverflowError:
                raise KilnRuntimeError(f"exp({_brief_show(x)}) overflows a float") from None

        def log(x, base=None):
            """Natural log, or log to `base`."""
            need("number", "log", x)
            if x <= 0:
                raise KilnRuntimeError(f"log() of non-positive number {_brief_show(x)}")
            if base is None:
                return math.log(x)
            if need("number", "log", base) <= 0 or base == 1:
                raise KilnRuntimeError(f"log() base must be positive and not 1, got {_brief_show(base)}")
            return math.log(x, base)

        def sqrt(x):
            if need("number", "sqrt", x) < 0:
                raise KilnRuntimeError(f"sqrt() of negative number {_brief_show(x)}")
            r = x ** 0.5
            return int(r) if isinstance(x, int) and int(r) ** 2 == x else r

        def sort_by(xs, key):
            need("list", "sort_by", xs)
            keys = [self.call(key, [x], None) for x in xs]
            if self.steps_left is not None:
                self.charge_value(keys, "sort_by()", None, sorting=True)
            decorated = [(_sort_key(k, "sort_by"), i, x) for i, (k, x) in enumerate(zip(keys, xs))]
            try:
                decorated.sort(key=lambda t: (t[0], t[1]))   # stable
            except TypeError:
                raise KilnRuntimeError("sort_by(): keys must all be numbers, all strings, or lists of those") from None
            return [x for _, _, x in decorated]

        def sort(xs):
            need("list", "sort", xs)
            if self.steps_left is not None:
                self.charge_value(xs, "sort()", None, sorting=True)
            keys = [_sort_key(x, "sort") for x in xs]
            try:
                order = sorted(range(len(xs)), key=lambda i: keys[i])
            except TypeError:
                raise KilnRuntimeError("sort(): can't order a mix of numbers and strings") from None
            return [xs[i] for i in order]

        def index_of(xs, x):
            """Position of a substring in a string, or of an item in a list; nil if absent."""
            if isinstance(xs, str):
                if self.steps_left is not None:
                    self.charge(len(xs), "index_of()")
                i = xs.find(need("string", "index_of", x))
                return i if i >= 0 else None
            if self.steps_left is not None:
                self.charge_value([xs, x], "index_of()")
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
            except KilnError as e:          # runtime errors, and syntax errors from eval()
                return error_value(e)

        def assert_(cond, msg="assertion failed"):
            if not truthy(cond):
                error(msg)
            return True

        def assert_eq(actual, expected, label=None):
            if self.steps_left is not None:
                self.charge_value([actual, expected], "assert_eq()")
            if not _eq(actual, expected):
                what = f"{label}: " if label is not None else ""
                error(f"{what}expected {_brief(expected)}, got {_brief(actual)}")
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
            "replace": replace,
            "repeat": repeat,
            "index_of": index_of,
            # numbers
            "abs": lambda x: abs(need("number", "abs", x)),
            "floor": lambda x: math.floor(need("number", "floor", x)),
            "ceil": lambda x: math.ceil(need("number", "ceil", x)),
            "round": round_, "sqrt": sqrt,
            "sin": lambda x: math.sin(need("number", "sin", x)),
            "cos": lambda x: math.cos(need("number", "cos", x)),
            "tan": lambda x: math.tan(need("number", "tan", x)),
            "atan2": lambda y, x: math.atan2(need("number", "atan2", y), need("number", "atan2", x)),
            "exp": exp, "log": log,
            # ordering
            "sort": sort, "sort_by": sort_by,
            "keys": lambda m: list(need_map("keys", m).keys()),
            "values": lambda m: list(need_map("values", m).values()),
            "entries": lambda m: [[k, v] for k, v in need_map("entries", m).items()],
            "has": lambda m, k: _key(k) in need_map("has", m),
            "remove": remove,
            "print": print_, "len": len_, "push": push, "range": range_,
            "type": type_name, "str": self.show, "pop": pop,
        }
        builtins.update(host_builtins(self.host, need, self.show, KilnRuntimeError, self.charge))
        builtins.update(self._eval_builtins(need))
        for name, f in builtins.items():
            self.builtins.define(name, Builtin(name, f))

    def _eval_builtins(self, need):
        """context() / eval(ctx, src, name?): run Kiln source from Kiln."""
        count = [0]

        # Sandbox roots: id(root) -> (root, capabilities). The interpreter's own
        # builtins have every capability and aren't listed.
        self._sandboxes = {}

        def context_builtin(root, caps, limit):
            def context(opts=None):
                if opts is None:                      # same rights as the caller's context
                    return Context(Env(root), root, limit)
                allow, steps = _sandbox_options(opts)
                new_caps = caps & allow
                new_limit = steps if limit is None else (limit if steps is None else min(limit, steps))
                box = Env()
                box.vars = dict(root.vars)
                for group, names in CAPABILITIES.items():
                    if group not in new_caps:
                        for name in names:
                            box.vars[name] = _denied(name, group)
                box.vars["context"] = context_builtin(box, new_caps, new_limit)
                self._sandboxes[id(box)] = (box, new_caps)
                return Context(Env(box), box, new_limit)
            return Builtin("context", context)

        def eval_(ctx, src, name=None):
            if not isinstance(ctx, Context):
                raise KilnRuntimeError(f"eval() expects a context (from context()), got {type_name(ctx)}")
            need("string", "eval", src)
            if name is None:
                count[0] += 1
                name = f"<eval:{count[0]}>"
            need("string", "eval", name)
            try:
                tree = parse(src, name)
            except KilnSyntaxError as e:
                e.incomplete = _incomplete(e, src)
                raise
            saved = self.steps_left
            budget = ctx.steps if saved is None else (saved if ctx.steps is None else min(saved, ctx.steps))
            self.steps_left, self.steps_limit = budget, (ctx.steps or self.steps_limit)
            try:
                return self.eval_Block(tree, ctx.env, new_scope=False)
            except _ReturnSignal as r:            # a top-level return ends just this source
                return r.value
            except (_BreakSignal, _ContinueSignal) as sig:
                raise _stray(sig) from None
            except RecursionError:
                raise KilnRuntimeError(_TOO_DEEP) from None
            finally:                              # an outer budget pays for what this eval used
                used = 0 if budget is None else budget - self.steps_left
                self.steps_left = None if saved is None else saved - used

        def repr_metered(v):
            if self.steps_left is not None:
                self.charge_value(v, "repr()")
            return repr_(v)

        def capture(f, *args):
            """Call f(...args) with print() collected instead of shown (turn 17).

            Returns %{value, output}. An error still propagates (after the
            output is restored), so use capture(fn() -> try(...)) to keep both.
            """
            saved, self.output = self.output, []
            try:
                value = self.call(f, list(args), None)
                return {"value": value, "output": self.output}
            finally:
                self.output = saved

        return {"context": context_builtin(self.builtins, frozenset(CAPABILITIES), None).func,
                "eval": eval_, "repr": repr_metered, "capture": capture}

    # Builtins that charge for their output themselves, up front (turn 19).
    _PRECHARGED = frozenset({"range", "repeat", "join", "replace", "str", "repr", "print", "eprint"})

    def _charge_output(self, builtin, args, result, line):
        """A builtin that builds a new string/list/map pays its length (turn 20).

        Its input was paid for when it was built, but a loop can redo a linear
        builtin on it (split(s, "") 40,000 times) for quadratic total work. A
        builtin handing back one of its arguments (push, a no-op slice) pays
        nothing, so a push loop stays linear."""
        if result.__class__ in (str, list, dict) and builtin.name not in self._PRECHARGED:
            if not any(result is a for a in args):
                self.charge(len(result), f"{builtin.name}()", line)

    def charge_value(self, v, what, line=None, sorting=False):
        """Charge for the work of showing or comparing `v` (see _measure).
        Sorting compares each item about log2(n) times, so it costs that much more."""
        if self.steps_left is not None:
            left = max(self.steps_left, 0)
            factor = max(1, len(v).bit_length()) if sorting else 1
            self.charge(_measure(v, left // factor + 1) * factor, what, line)

    def show(self, v):
        """show(v), charged in a step-limited eval (shared sub-values can make
        a value of a few steps print as gigabytes; big integers convert to
        decimal in superlinear time)."""
        if self.steps_left is not None:
            if v.__class__ in (list, dict):
                self.charge_value(v, "showing a value")
            elif v.__class__ is int and not -_BIG_SHOW < v < _BIG_SHOW:
                bits = v.bit_length()
                self.charge(bits // 64 * (1 + bits // 16_384), "showing a big integer")
        return show(v)

    def charge(self, n, what, line=None):
        """Allocation in a step-limited eval(): building n items costs n steps.

        Called *before* the value is built, so a sandbox can't allocate its way
        past the budget in a single step (range(10 ** 9), s = s + s, ...).
        """
        left = self.steps_left
        if left is None or n <= 0:
            return
        if n > left:
            self.steps_left = -1
            raise KilnRuntimeError.at(line, f"step limit exceeded: {what} needs {n:,} steps but only "
                                            f"{max(left, 0):,} are left (this context allows "
                                            f"{self.steps_limit:,} per eval; building n items costs n steps)")
        self.steps_left = left - n

    def tick(self, line):
        """One step of a step-limited eval(): a call or a loop iteration."""
        self.steps_left -= 1
        if self.steps_left < 0:
            raise KilnRuntimeError.at(line, f"step limit exceeded: this context allows {self.steps_limit:,} steps "
                                            "(calls, loop iterations and items built) per eval")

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
        except RecursionError:
            raise KilnRuntimeError(_TOO_DEEP) from None
        finally:
            if me:
                self.loading.remove(me)

    # -- evaluation ------------------------------------------------------
    # Nodes are compiled to Python closures on first use (see kiln/compiler.py);
    # these two methods are the way in from outside.
    def eval(self, node, env):
        return C.code(node)(self, env)

    def eval_Block(self, n, env, new_scope=True):
        return (C.code(n) if new_scope else C.body_code(n))(self, env)

    def import_module(self, n, env):
        importer = getattr(n.line, "file", None)
        path = resolve_module(n.path, importer)
        if path is None:
            raise KilnRuntimeError.at(n.line, f"cannot find module \"{n.path}\"")
        # Inside a sandbox, `import` needs the "import" capability, and the
        # module runs over the sandbox's (restricted) builtins, cached apart.
        root = env
        while root.parent is not None:
            root = root.parent
        key = path
        if root is not self.builtins:
            box = self._sandboxes.get(id(root))
            if box is not None and "import" not in box[1]:
                raise KilnRuntimeError.at(n.line, 'import is not allowed in this context (needs "import")')
            key = (id(root), path)
        if key in self.modules:
            return self.modules[key]
        if path in self.loading:
            cycle = self.loading[self.loading.index(path):] + [path]
            names = " -> ".join(os.path.relpath(p) for p in cycle)
            raise KilnRuntimeError.at(n.line, f"import cycle: {names}")
        with open(path) as f:
            src = f.read()
        module_env = Env(root if key != path else self.builtins)   # builtins + prelude, not our globals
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
        self.modules[key] = exports = module_exports(module_env)
        return exports

    def call(self, callee, args, line):
        if not isinstance(callee, (Function, Builtin)):
            raise KilnRuntimeError.at(line, f"{_brief_show(callee)} is not callable")
        if self.depth >= MAX_DEPTH:
            raise KilnRuntimeError.at(line, f"stack overflow: more than {MAX_DEPTH} nested calls"
                                            f" (runaway recursion in {callee.name}?)")
        if self.steps_left is not None:
            self.tick(line)
        self.depth += 1
        prof = self.profiler
        if prof is not None:
            prof.enter(callee)
        try:
            result = callee(*args)
            if self.steps_left is not None and callee.__class__ is Builtin:
                self._charge_output(callee, args, result, line)
            return result
        except KilnError as e:
            # Errors raised without a position (arity, builtins) point at the
            # call site; every user function the error passes through adds a frame.
            if e.pos is None:
                e.pos = line
            if isinstance(callee, Function):
                e.trace.append(Frame(callee.name, line))
            raise
        except RecursionError:
            # Deeply nested data (30,000 levels of [[[...]]]) exhausts Python's
            # stack in show/==/sort; Kiln recursion is stopped earlier by
            # MAX_DEPTH. Either way it becomes a Kiln error that `try` can catch.
            raise KilnRuntimeError.at(line, _TOO_DEEP) from None
        except TypeError as e:
            if isinstance(callee, Builtin):
                raise KilnRuntimeError.at(line, _builtin_type_error(callee, args, e)) from None
            raise
        except (OverflowError, ValueError) as e:
            # Arithmetic a builtin can't do: floor(inf), sin(inf), range(10 ** 30).
            # Found by fuzzing every builtin (tests/test_builtins.py).
            if isinstance(callee, Builtin):
                raise KilnRuntimeError.at(line, f"{callee.name}(): {_arith_reason(e)}") from None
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


def _arith_reason(e):
    msg = str(e)
    if "infinity" in msg or "NaN" in msg or "math domain" in msg:
        return "argument out of range (infinite or not a number?)"
    if "too large" in msg or "index-sized" in msg or "C ssize_t" in msg:
        return "number too large"
    return msg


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
    """A caught KilnError as a Kiln map, for try() and the test runner.

    `report` is the full rendering (snippet, caret, call stack). `incomplete`
    is true for a syntax error caused by input ending too soon, which is how
    a REPL knows to ask for another line."""
    pos = e.pos
    return {
        "err": e.msg,
        "value": getattr(e, "value", e.msg),
        "line": int(pos) if pos else None,
        "file": getattr(pos, "file", None),
        "trace": [f.name for f in e.trace],
        "kind": "syntax" if isinstance(e, KilnSyntaxError) else "runtime",
        "incomplete": getattr(e, "incomplete", False),
        "report": e.render(),
    }


def _sandbox_options(opts):
    if not isinstance(opts, dict):
        raise KilnRuntimeError(f"context() options must be a map like %{{allow: [\"files\"], steps: 10000}}, got {_brief(opts)}")
    unknown = set(opts) - {"allow", "steps"}
    if unknown:
        raise KilnRuntimeError(f"context(): unknown option {_brief(sorted(map(str, unknown))[0])} (use allow, steps)")
    allow = opts.get("allow", [])
    if not isinstance(allow, list) or any(g not in CAPABILITIES for g in allow):
        groups = ", ".join(CAPABILITIES)
        raise KilnRuntimeError(f"context(): allow must list capabilities from: {groups}; got {_brief(allow)}")
    steps = opts.get("steps")
    if steps is not None and (isinstance(steps, bool) or not isinstance(steps, int) or steps < 1):
        raise KilnRuntimeError(f"context(): steps must be a positive integer, got {_brief(steps)}")
    return frozenset(allow), steps


def _denied(name, group):
    def stub(*_args):
        raise KilnRuntimeError(f'{name}() is not allowed in this context (needs "{group}")')
    return Builtin(name, stub)


def _incomplete(e, src):
    """Did parsing fail only because the source stopped too early?"""
    if e.msg.startswith(("unterminated string", "unclosed '{' in string")):
        return True
    pos = e.pos
    if not pos:
        return False
    lines = src.split("\n")
    return int(pos) == len(lines) and getattr(pos, "col", -1) == len(lines[-1])


# What a sandboxed context can be granted (turn 18). Each group names the
# builtins it unlocks; "import" is the `import` syntax.
CAPABILITIES = {
    "files": ("read_file", "write_file", "append_file", "exists", "is_dir", "list_dir", "make_dir"),
    "stdio": ("read_line", "read_stdin", "eprint"),
    "process": ("exit", "args"),
    "clock": ("now",),
    "import": (),
}


class Context:
    """A separate top-level scope for eval(): its own globals over a root of
    builtins. `root` is the interpreter's builtins, or a sandbox's restricted
    copy of them; `steps` caps the work one eval() may do (None: no cap)."""
    __slots__ = ("env", "root", "steps")

    def __init__(self, env, root, steps=None):
        self.env, self.root, self.steps = env, root, steps

    def __repr__(self):
        return "<context>"
    __str__ = __repr__


def _sort_key(v, who):
    """Numbers, strings and lists of them are orderable; bools/nil/maps aren't."""
    if _num(v) or isinstance(v, str):
        return v
    if isinstance(v, list):
        return tuple(_sort_key(x, who) for x in v)
    raise KilnRuntimeError(f"{who}(): can't order {type_name(v)} {_brief(v)}")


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


from . import compiler as C    # imported last: it builds on the definitions above
