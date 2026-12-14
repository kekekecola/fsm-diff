"""Shared, serializable model. State 0 is the initial state."""
from dataclasses import asdict, dataclass

from .guards import holds, parse


@dataclass(frozen=True)
class Rule:
    source: int
    event: str
    target: int
    guard: str
    unless: bool = False

    def accepts(self, x: int, y: int) -> bool:
        return holds(self.guard, x, y) != self.unless


@dataclass(frozen=True)
class Step:
    event: str
    x: int
    y: int


@dataclass(frozen=True)
class Scenario:
    size: int
    rules: tuple[Rule, ...]
    steps: tuple[Step, ...]

    def __post_init__(self):
        if type(self.size) is not int or not 1 <= self.size <= 12:
            raise ValueError("Invalid state count")
        for r in self.rules:
            if not all(type(s) is int and 0 <= s < self.size for s in (r.source, r.target)):
                raise ValueError("State outside machine")
            if not r.event.isascii() or not r.event.isalpha() or type(r.unless) is not bool:
                raise ValueError("Invalid rule")
            parse(r.guard)
        events = {r.event for r in self.rules}
        if not events or any(s.event not in events or type(s.x) is not int
                             or type(s.y) is not int for s in self.steps):
            raise ValueError("Invalid event or arguments")
        # The upstream library requires a structurally connected state chart.
        seen = {0}
        while True:
            expanded = seen | {r.target for r in self.rules if r.source in seen}
            if expanded == seen:
                break
            seen = expanded
        if len(seen) != self.size or {r.source for r in self.rules} != seen:
            raise ValueError("Disconnected state or missing outgoing edge")

    def encode(self):
        return asdict(self)

    @classmethod
    def decode(cls, data):
        return cls(data["size"], tuple(Rule(**r) for r in data["rules"]),
                   tuple(Step(**s) for s in data["steps"]))


@dataclass(frozen=True)
class Observation:
    enabled: bool
    branch: int | None
    state: int


def reference(case: Scenario, state: int, step: Step) -> Observation:
    for i, r in enumerate(case.rules):
        if r.source == state and r.event == step.event and r.accepts(step.x, step.y):
            return Observation(True, i, r.target)
    return Observation(False, None, state)
