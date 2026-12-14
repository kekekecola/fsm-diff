"""Normalize observations without equating return conventions of the libraries."""
from collections.abc import Callable
from dataclasses import asdict, dataclass

from statemachine import State, StateMachine
from statemachine.exceptions import TransitionNotAllowed
from transitions import Machine
from transitions.core import MachineError

from .guards import holds
from .model import Observation, Scenario, Step, reference


def _predicate(text):
    def predicate(self, x, y):
        return holds(text, x, y)
    return predicate


def _marker(index):
    def mark(self):
        self.fired.append(index)
    return mark


class Chart:
    def __init__(self, case: Scenario):
        sources = {r.source for r in case.rules}
        states = [State(f"s{i}", value=i, initial=i == 0, final=i not in sources)
                  for i in range(case.size)]
        attrs = {f"s{i}": s for i, s in enumerate(states)}
        for i, r in enumerate(case.rules):
            guard, marker = f"guard_{i}", f"mark_{i}"
            attrs[guard] = _predicate(r.guard)
            attrs[marker] = _marker(i)
            event = "ev_" + r.event
            options = {"unless" if r.unless else "cond": guard, "on": marker}
            if r.veto is not None:
                veto = guard if r.veto == r.guard else f"veto_{i}"
                if veto != guard:
                    attrs[veto] = _predicate(r.veto)
                options["unless"] = veto
            edge = states[r.source].to(states[r.target], **options)
            attrs[event] = attrs[event] | edge if event in attrs else edge
        self.sm = type("TestChart", (StateMachine,), attrs)()

    def step(self, step: Step) -> Observation:
        sm = self.sm
        sm.fired = []
        event = "ev_" + step.event
        params = dict(x=step.x, y=step.y)
        enabled = event in {e.id for e in sm.enabled_events(**params)}
        try:
            sm.send(event, **params)
        except TransitionNotAllowed:
            if sm.fired:
                raise
        if len(sm.fired) > 1:
            raise RuntimeError("Unexpected multiple transitions")
        return Observation(enabled, sm.fired[0] if sm.fired else None, sm.current_state_value)


class Classic:
    def __init__(self, case: Scenario):
        states = [f"s{i}" for i in range(case.size)]
        self.sm = Machine(states=states, initial="s0", auto_transitions=False, queued=False)
        for i, r in enumerate(case.rules):
            def predicate(x, y, text=r.guard):
                return holds(text, x, y)

            def mark(x, y, index=i):
                self.fired.append(index)

            conditions = {"unless" if r.unless else "conditions": predicate}
            if r.veto is not None:
                def veto(x, y, text=r.veto):
                    return holds(text, x, y)
                conditions["unless"] = predicate if r.guard == r.veto else veto
            self.sm.add_transition("ev_" + r.event, states[r.source], states[r.target],
                                   after=mark, **conditions)

    def step(self, step: Step) -> Observation:
        self.fired = []
        event = "ev_" + step.event
        params = dict(x=step.x, y=step.y)
        enabled = self.sm.may_trigger(event, **params)
        try:
            self.sm.trigger(event, **params)
        except MachineError:
            if self.fired:
                raise
        if len(self.fired) > 1:
            raise RuntimeError("Unexpected multiple transitions")
        return Observation(enabled, self.fired[0] if self.fired else None, int(self.sm.state[1:]))


@dataclass(frozen=True)
class Difference:
    index: int
    source: int
    step: Step
    expected: Observation
    observed: dict[str, Observation]

    def signature(self):
        return tuple((name, field) for name, actual in self.observed.items()
                     for field in ("enabled", "branch", "state")
                     if getattr(actual, field) != getattr(self.expected, field))


def replay(case: Scenario, *, sinks: dict[str, Callable] | None = None, trace=None,
           oracle=reference):
    if sinks is None:
        sinks = {"python-statemachine": Chart(case).step, "transitions": Classic(case).step}
    state = 0
    for i, step in enumerate(case.steps):
        expected = oracle(case, state, step)
        results = {name: run(step) for name, run in sinks.items()}
        row = Difference(i, state, step, expected, results)
        if trace is not None:
            trace.append(asdict(row))
        if any(actual != expected for actual in results.values()):
            return row
        state = expected.state
    return None
