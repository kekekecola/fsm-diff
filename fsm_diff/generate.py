"""Small connected state graphs, paired random walks and constraint-guided walks."""
from collections import deque
from dataclasses import replace
from random import Random

import libcst as cst

from .guidance import Goal
from .model import Rule, Scenario, Step, reference


class _FlipBoundary(cst.CSTTransformer):
    """Mutate only comparison operators. Leave whitespace and grouping intact."""

    def leave_ComparisonTarget(self, original_node, updated_node):
        op = updated_node.operator
        opposite = {cst.LessThan: cst.LessThanEqual, cst.LessThanEqual: cst.LessThan,
                    cst.GreaterThan: cst.GreaterThanEqual, cst.GreaterThanEqual: cst.GreaterThan}
        kind = opposite.get(type(op))
        if not kind:
            return updated_node
        return updated_node.with_changes(
            operator=kind(whitespace_before=op.whitespace_before, whitespace_after=op.whitespace_after)
        )


def flip(text: str) -> str:
    return cst.parse_module(text).visit(_FlipBoundary()).code


def _expr(rng: Random, bound: int) -> str:
    a, b = sorted((rng.randint(-bound, bound), rng.randint(-bound, bound)))
    return rng.choice((
        f"x >= {b}", f"y <= {a}", f"x - y == {a}", f"x + y != {b}",
        f"{a} < x <= {b}", f"not (x < {a} or y > {b})",
        f"y > {a} and x <= {b}", f"x == {a} or y < {b}", f"-x > {a}",
    ))


def graph(seed: int, bound: int, *, shared: bool = False) -> Scenario:
    rng = Random(seed)
    n = rng.randint(2, 5)
    rules = []
    for state in range(n):
        # A ring provides legal return paths even if all guarded edges reject.
        rules.append(Rule(state, "advance", (state + 1) % n, "True"))
        base = _expr(rng, bound)
        pair = [Rule(state, "choose", rng.randrange(n), base),
                Rule(state, "choose", state, flip(base), rng.choice((False, True)))]
        rng.shuffle(pair)
        rules.extend(pair)
        rules.append(Rule(state, "choose", rng.randrange(n), _expr(rng, bound)))
        if state == 0 or rng.random() < 0.6:
            positive = _expr(rng, bound)
            negative = _expr(rng, bound)
            if shared and state == 0:
                negative = positive
            elif negative == positive:
                # Keep the baseline and deliberate reuse stress set separate.
                negative = f"({negative})"
            rules.append(Rule(state, "review", rng.randrange(n), positive, veto=negative))
    return Scenario(n, tuple(rules), ())


def _route(case: Scenario, start: int, pending: list[Goal], goals: tuple[Goal, ...]):
    """Find the shortest feasible prefix to a state with untested decisions."""
    todo = deque([(start, ())])
    seen = {start}
    while todo:
        state, prefix = todo.popleft()
        for target in pending:
            if target.source == state:
                pending.remove(target)
                return prefix + (target.step,)
        for g in goals:
            if g.source == state and g.kind == "branch":
                dest = case.rules[g.branch].target
                if dest not in seen:
                    seen.add(dest)
                    todo.append((dest, prefix + (g.step,)))
    return ()


def walk(case: Scenario, seed: int, bound: int, budget: int,
         goals: tuple[Goal, ...] = ()) -> Scenario:
    rng = Random(seed)
    events = sorted({r.event for r in case.rules})
    pending = list(goals)
    rng.shuffle(pending)
    steps = []
    state = 0
    while len(steps) < budget:
        prefix = _route(case, state, pending, goals) if pending else ()
        if not prefix:
            prefix = (Step(rng.choice(events), rng.randint(-bound, bound),
                           rng.randint(-bound, bound)),)
        for step in prefix[:budget - len(steps)]:
            steps.append(step)
            state = reference(case, state, step).state
    return replace(case, steps=tuple(steps))
