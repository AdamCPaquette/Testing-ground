"""AST node definitions. Plain dataclasses, one per construct."""
from dataclasses import dataclass, field


# Literals carry a position too since turn 36 (for coverage: a statement that
# is just `"fail"` still has a line). It's left out of ==, so AST comparisons
# and constant patterns are unchanged.
@dataclass
class Num: value: object; line: int = field(default=0, compare=False)
@dataclass
class Str: value: str; line: int = field(default=0, compare=False)
@dataclass
class Bool: value: bool; line: int = field(default=0, compare=False)
@dataclass
class Nil: line: int = field(default=0, compare=False)
@dataclass
class Var: name: str; line: int = 0
@dataclass
class ListLit: items: list
@dataclass
class Unary: op: str; operand: object; line: int = 0
@dataclass
class Binary: op: str; left: object; right: object; line: int = 0
@dataclass
class Logical: op: str; left: object; right: object
@dataclass
class Call: callee: object; args: list; line: int = 0
@dataclass
class Index: target: object; index: object; line: int = 0
@dataclass
class Let: name: str; value: object; line: int = 0
@dataclass
class Assign: name: str; value: object; line: int = 0
@dataclass
class IndexAssign: target: object; index: object; value: object; line: int = 0
@dataclass
class Block: body: list = field(default_factory=list)
@dataclass
class If: cond: object; then: object; else_: object = None
@dataclass
class While: cond: object; body: object; line: int = 0
@dataclass
class FnLit: params: list; body: object; name: str = "<anon>"; line: int = 0
@dataclass
class Return: value: object; line: int = 0
@dataclass
class For: var: str; iterable: object; body: object; line: int = 0
@dataclass
class Break: value: object; line: int = 0
@dataclass
class Continue: line: int = 0
@dataclass
class Pipe: value: object; target: object; line: int = 0

# -- turn 3: maps, spread, destructuring ------------------------------------
@dataclass
class MapLit: entries: list            # [(key_node, value_node)] or (None, Spread)
@dataclass
class Spread: value: object; line: int = 0


# Patterns, used by let, for, and function parameters. A plain string is
# also accepted anywhere a pattern is, meaning "bind this name".
@dataclass
class PName: name: str                # `_` binds nothing
@dataclass
class PList: items: list; rest: object = None   # [a, b, ...rest]
@dataclass
class PMap: entries: list             # [(key_str, pattern)]   %{name, age: a}


# -- turn 4: match -----------------------------------------------------------
@dataclass
class PLit: value: object             # literal pattern: 0, -1.5, "quit", true, nil
@dataclass
class MatchArm: patterns: list; guard: object; body: object; line: int = 0   # p1 | p2 if guard -> body
@dataclass
class Match: subject: object; arms: list; line: int = 0


# -- turn 6: string interpolation -------------------------------------------
@dataclass
class Template: parts: list; line: int = 0   # [str | expr node], joined with str()
@dataclass
class Import: path: str; line: int = 0      # import "lib.kn" -> map of the module's exports
