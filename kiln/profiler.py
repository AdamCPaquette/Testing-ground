"""A Kiln-level profiler: where does a *Kiln* program spend its time?

    python -m kiln --profile file.kn
    python -m kiln --profile -e 'code'

Python's cProfile shows interpreter internals (eval_Binary, Env.find...). This
shows Kiln functions instead, with their source position. The Interpreter
calls `enter`/`leave` around every call when a profiler is attached, and costs
one `is None` check per call when it isn't.

  calls   number of times the function was called
  self    time spent in the function's own body, not counting callees
  total   time from entry to exit, counted once per outermost activation,
          so recursion isn't double-counted
"""
import time


class Stat:
    __slots__ = ("name", "where", "calls", "self_time", "total", "active")

    def __init__(self, name, where):
        self.name, self.where = name, where
        self.calls, self.self_time, self.total, self.active = 0, 0.0, 0.0, 0


class Profiler:
    def __init__(self, clock=time.perf_counter):
        self.clock = clock
        self.stats = {}          # key -> Stat
        self.stack = []          # [stat, start, child_time]
        self.started = clock()

    def _stat(self, callee):
        from .interpreter import Function
        if isinstance(callee, Function):
            pos = getattr(callee.node, "line", None)
            where = pos.where() if hasattr(pos, "where") else "?"
            key = (callee.name, where)
        else:
            where = "builtin"
            key = (callee.name, where)
        st = self.stats.get(key)
        if st is None:
            st = self.stats[key] = Stat(callee.name, where)
        return st

    def enter(self, callee):
        st = self._stat(callee)
        st.calls += 1
        st.active += 1
        self.stack.append([st, self.clock(), 0.0])

    def leave(self):
        st, start, child = self.stack.pop()
        elapsed = self.clock() - start
        st.self_time += elapsed - child
        st.active -= 1
        if st.active == 0:
            st.total += elapsed
        if self.stack:
            self.stack[-1][2] += elapsed

    def rows(self):
        return sorted(self.stats.values(), key=lambda s: (-s.self_time, -s.calls, s.name))

    def report(self, limit=15):
        wall = self.clock() - self.started
        rows = self.rows()
        calls = sum(s.calls for s in rows)
        out = [f"profile: {calls:,} calls to {len(rows)} functions in {wall * 1000:.1f} ms",
               f"  {'self ms':>9} {'self %':>6} {'total ms':>9} {'calls':>9}  function"]
        for s in rows[:limit]:
            pct = 100 * s.self_time / wall if wall else 0
            out.append(f"  {s.self_time * 1000:9.2f} {pct:5.1f}% {s.total * 1000:9.2f} {s.calls:9,}"
                       f"  {s.name}  ({s.where})")
        if len(rows) > limit:
            out.append(f"  ... {len(rows) - limit} more")
        return "\n".join(out)
