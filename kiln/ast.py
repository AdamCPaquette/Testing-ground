"""AST node definitions. Plain dataclasses, one per construct."""
from dataclasses import dataclass, field


@dataclass
class Num: value: object
@dataclass
class Str: value: str
@dataclass
class Bool: value: bool
@dataclass
class Nil: pass
@dataclass
class Var: name: str; line: int = 0
@dataclass
class ListLit: items: list
@dataclass
class Unary: op: str; operand: object
@dataclass
class Binary: op: str; left: object; right: object; line: int = 0
@dataclass
class Logical: op: str; left: object; right: object
@dataclass
class Call: callee: object; args: list; line: int = 0
@dataclass
class Index: target: object; index: object; line: int = 0
@dataclass
class Let: name: str; value: object
@dataclass
class Assign: name: str; value: object; line: int = 0
@dataclass
class IndexAssign: target: object; index: object; value: object; line: int = 0
@dataclass
class Block: body: list = field(default_factory=list)
@dataclass
class If: cond: object; then: object; else_: object = None
@dataclass
class While: cond: object; body: object
@dataclass
class FnLit: params: list; body: object; name: str = "<anon>"
@dataclass
class Return: value: object
@dataclass
class For: var: str; iterable: object; body: object; line: int = 0
@dataclass
class Break: value: object; line: int = 0
@dataclass
class Continue: line: int = 0
@dataclass
class Pipe: value: object; target: object; line: int = 0
