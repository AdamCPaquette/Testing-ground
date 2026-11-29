"""`kiln check`: a static pass over the AST that finds mistakes without running.

    python -m kiln check [paths...]     (default: the current directory)

Name resolution follows Kiln's runtime rules. A `let` defines a name from
that point on in its scope, so straight-line code can only see earlier
definitions. A function body runs *later*, so it sees every name its
enclosing scopes ever define, which is what makes mutual recursion work:

    let render = fn(e) -> atom(e)      # fine: atom exists by the time render runs
    let atom = fn(e) -> ...
    print(y)                           # error: y is used before it is defined
    let y = 1

Errors (the program would fail if it reached them):
    undefined name / assignment to an undefined name (with "did you mean")
    name used before its `let`
    calling a function before a name its body needs is defined: in
    `let f = fn() -> b; f(); let b = 1` the body may mention b (it runs
    later), but f() runs it now, and b isn't there yet. Calls are followed
    through other named functions.
    `break` / `continue` outside a loop
    calling a known function with the wrong number of arguments
    `import` of a module that can't be found, or of a name it doesn't export
    (`let %{nope} = import "m"`, `m.nope`), including arity of imported functions
Warnings (legal, but probably not what you meant):
    match arm after an arm that always matches
    the same name twice in one pattern
    unused local variable (prefix it with `_` to silence)
    unreachable code after a `return`/`break`/`continue`/`error()`/`exit()`,
    or after an if/else or match whose every branch does one of those
"""
import difflib
import inspect
import os
from dataclasses import dataclass, field
from . import ast as A
from .errors import KilnError, KilnSyntaxError, Pos
from .parser import parse


class Diagnostic(KilnError):
    def __init__(self, severity, msg, pos=None):
        super().__init__(msg, pos if isinstance(pos, int) and pos else None)
        self.kind = self.severity = severity     # "error" | "warning"


@dataclass(eq=False)
class Decl:
    name: str
    kind: str                 # let | param | for | match | global
    pos: object = None
    arity: tuple = None       # (min, max) when known to be a function
    reassigned: bool = False
    used: bool = False
    exports: dict = None      # for `let m = import "x"`: export name -> arity or None
    fn: "FnInfo" = None       # for `let f = fn(...)`: what calling f needs (turn 33)


@dataclass(eq=False)
class FnInfo:
    """What running a function needs, for the call-too-early check (turn 33).

    `needs` are names its body reads across its own boundary that were still
    pending (declared later) where it was defined: (decl, scope, line).
    `calls` are the named functions its body calls, followed transitively."""
    needs: list = field(default_factory=list)
    calls: list = field(default_factory=list)


@dataclass(eq=False)
class Scope:
    parent: "Scope" = None
    is_fn: bool = False       # a function's parameter scope (a "runs later" boundary)
    top: bool = False         # the program's top level: its names are exports, never "unused"
    names: dict = field(default_factory=dict)     # declared so far
    pending: dict = field(default_factory=dict)   # declared later in this block


def _root_scope():
    """Builtins and the prelude, taken from a real interpreter so they never drift."""
    from .interpreter import Interpreter, Function, Builtin
    root = Scope()
    for name, v in Interpreter().builtins.vars.items():
        arity = None
        if isinstance(v, Function):
            arity = (len(v.node.params),) * 2
        elif isinstance(v, Builtin):
            arity = _py_arity(v.func)
        root.names[name] = Decl(name, "global", arity=arity, used=True)
    return root


def _py_arity(f):
    try:
        params = inspect.signature(f).parameters.values()
    except (TypeError, ValueError):
        return None
    if any(p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD) for p in params):
        return None
    lo = sum(1 for p in params if p.default is p.empty)
    return (lo, len(params))


_ROOT = None


def _pattern_names(p, out):
    """All names a pattern binds, in order, duplicates included."""
    if isinstance(p, str):
        if p != "_":
            out.append(p)
    elif isinstance(p, A.PList):
        for item in p.items:
            _pattern_names(item, out)
        if p.rest is not None:
            _pattern_names(p.rest, out)
    elif isinstance(p, A.PMap):
        for _, sub in p.entries:
            _pattern_names(sub, out)
    return out


def _irrefutable(p):
    return isinstance(p, str)            # a bare name or `_` matches anything


def module_interface(path):
    """Export name -> arity (or None) for a module file, read statically. Cached."""
    path = os.path.realpath(path)
    if path not in _MODULES:
        _MODULES[path] = None                    # placeholder breaks import cycles
        try:
            with open(path) as f:
                tree = parse(f.read(), os.path.relpath(path))
        except (OSError, KilnSyntaxError):
            return {}
        out = {}
        for stmt in tree.body:
            if isinstance(stmt, A.Let):
                fn = stmt.value if isinstance(stmt.name, str) and isinstance(stmt.value, A.FnLit) else None
                for name in _pattern_names(stmt.name, []):
                    if not name.startswith("_"):
                        out[name] = (len(fn.params),) * 2 if fn else None
        _MODULES[path] = out
    return _MODULES[path] or {}


_MODULES = {}


class Checker:
    def __init__(self, file="<input>"):
        self.file = file
        global _ROOT
        if _ROOT is None:
            _ROOT = _root_scope()
        self.diags = []
        self.calls = []                  # (decl, argc, pos), checked once reassignments are known
        self.locals = []                 # decls that may be reported as unused
        self.loop_depth = 0
        self.fn_stack = []               # FnInfo of each function body being visited
        self.early = set()               # (call pos, decl) already reported

    def report(self, severity, msg, pos):
        self.diags.append(Diagnostic(severity, msg, pos))

    # -- scopes ----------------------------------------------------------
    def check_duplicates(self, pattern, pos):
        names, seen = _pattern_names(pattern, []), set()
        for n in names:
            if n in seen:
                self.report("warning", f"'{n}' appears twice in one pattern; the last one wins", pos)
            seen.add(n)
        return names

    def declare(self, scope, pattern, kind, pos, value=None):
        for n in dict.fromkeys(self.check_duplicates(pattern, pos)):
            decl = scope.pending.pop(n, None) or Decl(n, kind)
            decl.kind, decl.pos = kind, pos
            if isinstance(pattern, str) and isinstance(value, A.FnLit):
                decl.arity = (len(value.params),) * 2
            scope.names[n] = decl
            if not scope.top and kind != "param" and not n.startswith("_"):
                self.locals.append(decl)

    def lookup(self, scope, name, pos, verb="use"):
        s, later, too_early = scope, False, False
        while s is not None:
            if name in s.names:
                return s.names[name]
            if name in s.pending:
                if later:
                    if self.fn_stack:           # ...unless the function is called too soon
                        self.fn_stack[-1].needs.append((s.pending[name], s, pos))
                    return s.pending[name]      # defined by the time this code runs
                too_early = True
            if s.is_fn:
                later = True
            s = s.parent
        if name in _ROOT.names:
            return _ROOT.names[name]
        if too_early:
            self.report("error", f"'{name}' is used before it is defined", pos)
        elif verb == "assign":
            self.report("error", f"cannot assign to undefined '{name}' (use let){self.suggest(scope, name)}", pos)
        else:
            self.report("error", f"undefined name '{name}'{self.suggest(scope, name)}", pos)
        return None

    def suggest(self, scope, name):
        names, s = set(_ROOT.names), scope
        while s is not None:
            names.update(s.names)
            names.update(s.pending)
            s = s.parent
        close = difflib.get_close_matches(name, sorted(names), n=1, cutoff=0.7)
        return f" (did you mean '{close[0]}'?)" if close else ""

    def prescan(self, block, scope):
        for stmt in block.body:
            if isinstance(stmt, A.Let):
                for n in _pattern_names(stmt.name, []):
                    scope.pending.setdefault(n, Decl(n, "let"))

    # -- walking ---------------------------------------------------------
    def program(self, block):
        scope = Scope(parent=None, top=True)
        self.prescan(block, scope)
        self.statements(block.body, scope)
        self.finish()

    # -- reachability (turn 15) -------------------------------------------
    def statements(self, stmts, scope):
        """Visit a block's statements, warning once about code after one that never finishes."""
        warned = False
        for i, stmt in enumerate(stmts):
            self.visit(stmt, scope)
            if i < len(stmts) - 1 and isinstance(stmt, A.Unary) and stmt.op == "-":
                # Turn 32: a line starting with `-` negates; it doesn't subtract.
                self.report("warning", "this negation's value is thrown away: a line starting with "
                            "'-x' begins a new expression (to subtract, write '- x' with a space, "
                            "or end the line above with '-')", _first_pos(stmt))
            if warned or i == len(stmts) - 1:
                continue
            why = self.diverges(stmt, scope)
            if why:
                self.report("warning", f"unreachable code: control always leaves at the {why}",
                            _first_pos(stmts[i + 1]) or _first_pos(stmt))
                warned = True

    def diverges(self, n, scope):
        """Why `n` never completes normally ("'return' on line 3"), or None."""
        cls = n.__class__
        if cls in (A.Return, A.Break, A.Continue):
            word = cls.__name__.lower()
            return f"'{word}' on line {int(n.line)}" if n.line else f"'{word}'"
        if cls is A.Call and isinstance(n.callee, A.Var) and n.callee.name in ("error", "exit"):
            if self._quiet_lookup(scope, n.callee.name) is _ROOT.names.get(n.callee.name):
                return f"{n.callee.name}() call on line {int(n.line)}"
        if cls is A.Block:
            for stmt in n.body:
                why = self.diverges(stmt, scope)
                if why:
                    return why
        if cls is A.If and n.else_ is not None:
            a, b = self.diverges(n.then, scope), self.diverges(n.else_, scope)
            if a and b:
                return f"if/else on line {int(_first_pos(n) or 0)}"
        if cls is A.Match and n.arms and all(self.diverges(arm.body, scope) for arm in n.arms):
            return f"match on line {int(n.line)}"
        return None

    def finish(self):
        for decl, argc, pos in self.calls:
            if decl.reassigned or decl.arity is None:
                continue
            lo, hi = decl.arity
            if not lo <= argc <= hi:
                want = str(lo) if lo == hi else f"{lo} to {hi}"
                s = "" if want == "1" else "s"
                self.report("error", f"{decl.name}() takes {want} arg{s}, got {argc}", pos)
        for decl in self.locals:
            if not decl.used:
                what = {"for": "loop variable", "match": "match binding"}.get(decl.kind, "variable")
                self.report("warning", f"unused {what} '{decl.name}' (name it _{decl.name} to silence this)", decl.pos)
        self.diags.sort(key=lambda d: (int(d.pos or 0), getattr(d.pos, "col", 0)))

    def visit(self, n, scope):
        method = getattr(self, "visit_" + type(n).__name__, None)
        if method is None:
            raise TypeError(f"checker: no visitor for {type(n).__name__}")
        method(n, scope)

    def visit_all(self, nodes, scope):
        for n in nodes:
            self.visit(n, scope)

    def visit_Num(self, n, scope): pass
    visit_Str = visit_Bool = visit_Nil = visit_Num

    def visit_Var(self, n, scope):
        decl = self.lookup(scope, n.name, n.line)
        if decl:
            decl.used = True

    def visit_Assign(self, n, scope):
        self.visit(n.value, scope)
        decl = self.lookup(scope, n.name, n.line, verb="assign")
        if decl and decl.kind == "global":
            self.report("error", f"cannot assign to builtin '{n.name}' (use let to shadow it)", n.line)
        elif decl:
            decl.reassigned = True

    def visit_Let(self, n, scope):
        self.visit(n.value, scope)
        self.declare(scope, n.name, "let", n.line, n.value)
        if isinstance(n.name, str) and isinstance(n.value, A.FnLit):
            scope.names[n.name].fn = self.last_fn
        if isinstance(n.value, A.Import):
            self.bind_import(scope, n.name, n.value)

    # -- modules (turn 9) -------------------------------------------------
    def visit_Import(self, n, scope):
        if self.interface(n) is None:
            self.report("error", f"cannot find module \"{n.path}\"", n.line)

    def interface(self, n):
        from .interpreter import resolve_module
        path = resolve_module(n.path, getattr(n.line, "file", self.file))
        if path is None:
            return None                          # visit_Import reports it
        return module_interface(path)

    def bind_import(self, scope, pattern, n):
        exports = self.interface(n)
        if exports is None:
            return
        if isinstance(pattern, str):
            if pattern in scope.names:
                scope.names[pattern].exports = exports
        elif isinstance(pattern, A.PMap):
            for key, sub in pattern.entries:
                if key not in exports:
                    self.report("error", f"module \"{n.path}\" has no export '{key}'"
                                         f"{_close(key, exports)}", n.line)
                elif isinstance(sub, str) and sub in scope.names:
                    scope.names[sub].arity = exports[key]

    def member(self, n, scope):
        """For `m.name` where m is an imported module: the export's arity, after checking it exists."""
        if not (isinstance(n, A.Index) and isinstance(n.target, A.Var) and isinstance(n.index, A.Str)):
            return False, None
        decl = self._quiet_lookup(scope, n.target.name)
        if decl is None or decl.exports is None or decl.reassigned:
            return False, None
        name = n.index.value
        if name not in decl.exports:
            self.report("error", f"module '{n.target.name}' has no export '{name}'"
                                 f"{_close(name, decl.exports)}", n.line)
            return False, None
        return True, decl.exports[name]

    def visit_Block(self, n, scope):
        inner = Scope(parent=scope)
        self.prescan(n, inner)
        self.statements(n.body, inner)

    def visit_ListLit(self, n, scope): self.visit_all(n.items, scope)
    def visit_Spread(self, n, scope): self.visit(n.value, scope)
    def visit_Template(self, n, scope):
        self.visit_all([p for p in n.parts if not isinstance(p, str)], scope)

    def visit_MapLit(self, n, scope):
        for key, value in n.entries:
            if key is not None:
                self.visit(key, scope)
            self.visit(value, scope)

    def visit_Unary(self, n, scope): self.visit(n.operand, scope)
    def visit_Binary(self, n, scope): self.visit_all([n.left, n.right], scope)
    visit_Logical = visit_Binary
    def visit_Index(self, n, scope):
        self.visit_all([n.target, n.index], scope)
        self.member(n, scope)
    def visit_IndexAssign(self, n, scope): self.visit_all([n.target, n.index, n.value], scope)

    def visit_If(self, n, scope):
        self.visit_all([n.cond, n.then], scope)
        if n.else_ is not None:
            self.visit(n.else_, scope)

    def visit_While(self, n, scope):
        self.visit(n.cond, scope)
        self.loop_depth += 1
        self.visit(n.body, scope)
        self.loop_depth -= 1

    def visit_For(self, n, scope):
        self.visit(n.iterable, scope)
        inner = Scope(parent=scope)          # loop var and body share one scope
        self.declare(inner, n.var, "for", n.line)
        self.prescan(n.body, inner)
        self.loop_depth += 1
        self.statements(n.body.body, inner)
        self.loop_depth -= 1

    def visit_Break(self, n, scope):
        if n.value is not None:
            self.visit(n.value, scope)
        if self.loop_depth == 0:
            self.report("error", "'break' outside of a loop", n.line)

    def visit_Continue(self, n, scope):
        if self.loop_depth == 0:
            self.report("error", "'continue' outside of a loop", n.line)

    def visit_Return(self, n, scope): self.visit(n.value, scope)

    def visit_FnLit(self, n, scope):
        inner = Scope(parent=scope, is_fn=True)
        for p in n.params:
            self.declare(inner, p, "param", n.line)
        saved, self.loop_depth = self.loop_depth, 0     # loops don't reach into functions
        info = FnInfo()
        self.fn_stack.append(info)
        self.visit(n.body, inner)
        self.fn_stack.pop()
        self.last_fn = info
        self.loop_depth = saved

    def visit_Match(self, n, scope):
        self.visit(n.subject, scope)
        caught_all = None
        for arm in n.arms:
            if caught_all is not None:
                self.report("warning", f"unreachable match arm: the arm on line {int(caught_all)} always matches", arm.line)
            inner = Scope(parent=scope)
            self.declare(inner, arm.patterns[0], "match", arm.line)
            for alt in arm.patterns[1:]:      # alternatives bind the same names (parser-checked)
                self.check_duplicates(alt, arm.line)
            if arm.guard is not None:
                self.visit(arm.guard, inner)
            self.visit(arm.body, inner)
            if caught_all is None and arm.guard is None and any(map(_irrefutable, arm.patterns)):
                caught_all = arm.line

    def visit_Call(self, n, scope):
        self.visit(n.callee, scope)
        self.visit_all(n.args, scope)
        self.note_call(n.callee, len(n.args), n.line, scope)

    def visit_Pipe(self, n, scope):
        self.visit(n.value, scope)
        if isinstance(n.target, A.Call):
            self.visit(n.target.callee, scope)
            self.visit_all(n.target.args, scope)
            self.note_call(n.target.callee, len(n.target.args) + 1, n.target.line or n.line, scope)
        else:
            self.visit(n.target, scope)
            self.note_call(n.target, 1, n.line, scope)

    def note_call(self, callee, argc, pos, scope):
        if isinstance(callee, A.Index):           # m.f(...) on an imported module
            decl = self._quiet_lookup(scope, callee.target.name) if isinstance(callee.target, A.Var) else None
            if decl is not None and decl.exports is not None and not decl.reassigned:
                arity = decl.exports.get(callee.index.value) if isinstance(callee.index, A.Str) else None
                if arity is not None:
                    self.calls.append((Decl(f"{callee.target.name}.{callee.index.value}", "global",
                                            arity=arity), argc, callee.line or pos))
            return
        if isinstance(callee, A.Var):
            decl = self._quiet_lookup(scope, callee.name)
            if decl is not None:
                self.calls.append((decl, argc, callee.line or pos))
                if self.fn_stack:
                    self.fn_stack[-1].calls.append(decl)
                self.too_early(decl, scope, callee.line or pos)

    def too_early(self, decl, scope, pos):
        """Report a call that runs a function body before a name it needs exists."""
        def runs_now(target):         # is `target` this call's activation, not a later one?
            s = scope
            while s is not None:
                if s is target:
                    return True
                if s.is_fn:
                    return False
                s = s.parent
            return False
        todo, seen, path = [(decl, [decl.name])], set(), {}
        while todo:
            d, via = todo.pop()
            if id(d) in seen or d.fn is None or d.reassigned:
                continue
            seen.add(id(d))
            for need, where, use in d.fn.needs:
                if where.pending.get(need.name) is not need or not runs_now(where):
                    continue
                # Not defined here yet, but an outer definition may answer the
                # lookup in the meantime. One beyond a function boundary may or
                # may not exist yet, so the enclosing function inherits the need
                # and its own callers decide.
                found = self._outer(where.parent, need.name)
                if found == "defined":
                    continue
                if found is not None:
                    if self.fn_stack:
                        self.fn_stack[-1].needs.append((found[0], found[1], use))
                    continue
                if (pos, id(need)) not in self.early:
                    self.early.add((pos, id(need)))
                    chain = " -> ".join(via)
                    through = f" (through {chain})" if len(via) > 1 else ""
                    self.report("error", f"{decl.name}() is called before '{need.name}' is defined: "
                                f"its body uses '{need.name}' on line {int(use)}{through}", pos)
            todo.extend((c, via + [c.name]) for c in d.fn.calls)

    def _outer(self, scope, name):
        """How `name` resolves from `scope` outward, for too_early: "defined",
        (decl, scope) for a definition still pending beyond a function boundary,
        or None if nothing defines it in time."""
        s, crossed = scope, False
        while s is not None:
            if name in s.names:
                return "defined"
            if name in s.pending and crossed:
                return (s.pending[name], s)
            if s.is_fn:
                crossed = True
            s = s.parent
        return "defined" if name in _ROOT.names else None

    def _quiet_lookup(self, scope, name):
        s = scope
        while s is not None:
            if name in s.names:
                return s.names[name]
            if name in s.pending:
                return s.pending[name]
            s = s.parent
        return _ROOT.names.get(name)


def check(src, file="<input>"):
    """Return a sorted list of Diagnostics for `src` (a syntax error is one diagnostic)."""
    try:
        tree = parse(src, file)
        c = Checker(file)
        c.program(tree)
    except KilnSyntaxError as e:
        d = Diagnostic("error", e.msg, e.pos)
        d.kind = "syntax error"
        return [d]
    except RecursionError:                    # e.g. 5,000 nested parentheses (turn 20)
        from .interpreter import _TOO_DEEP
        return [Diagnostic("error", _TOO_DEEP)]
    return c.diags


def _first_pos(node):
    """The first source position found in `node` or its children (depth-first)."""
    pos = getattr(node, "line", None)
    if isinstance(pos, Pos) and pos:
        return pos
    fields = getattr(node, "__dataclass_fields__", None)
    if not fields:
        return None
    for name in fields:
        v = getattr(node, name)
        for child in (v if isinstance(v, list) else [v]):
            if isinstance(child, tuple):
                child = child[-1]
            if hasattr(child, "__dataclass_fields__"):
                p = _first_pos(child)
                if p:
                    return p
    return None


def _close(name, names):
    close = difflib.get_close_matches(name, sorted(names), n=1, cutoff=0.6)
    return f" (did you mean '{close[0]}'?)" if close else ""


def find_kiln_files(paths):
    files = []
    for p in paths:
        if os.path.isfile(p):
            files.append(p)
        for root, dirs, names in os.walk(p):
            dirs[:] = sorted(d for d in dirs if not d.startswith((".", "__")))
            files += [os.path.join(root, n) for n in sorted(names) if n.endswith(".kn")]
    return files


def main(paths, out=print):
    files = find_kiln_files(paths or ["."])
    if not files:
        out("no .kn files found")
        return 1
    errors = warnings = 0
    for path in files:
        with open(path) as f:
            diags = check(f.read(), path)
        for d in diags:
            out(d.render())
            out("")
        errors += sum(d.severity == "error" for d in diags)
        warnings += sum(d.severity == "warning" for d in diags)
    out(f"checked {len(files)} file{'s' * (len(files) != 1)}: "
        f"{errors} error{'s' * (errors != 1)}, {warnings} warning{'s' * (warnings != 1)}")
    return 1 if errors else 0
