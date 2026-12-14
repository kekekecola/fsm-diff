"""Solve local decision regions, then follow actual paths from the initial state."""
from collections import defaultdict
from dataclasses import dataclass

import z3

from .guards import X, Y, formula
from .model import Scenario, Step, reference


@dataclass(frozen=True)
class Goal:
    source: int
    step: Step
    branch: int | None
    kind: str


def witness(condition: z3.BoolRef, bound: int) -> tuple[int, int] | None:
    """Choose a unique small witness even when Z3 sees several valid models."""
    if type(bound) is not int or bound < 0:
        raise ValueError("Expected a nonnegative integer bound")
    solver = z3.Optimize()
    solver.set(timeout=3000)
    solver.add(-bound <= X, X <= bound, -bound <= Y, Y <= bound, condition)
    solver.minimize(z3.Abs(X) + z3.Abs(Y))
    solver.minimize(X)
    solver.minimize(Y)
    status = solver.check()
    if status == z3.unsat:
        return None
    if status != z3.sat:
        raise RuntimeError(f"Z3 could not decide: {solver.reason_unknown()}")
    result = solver.model()
    return result[X].as_long(), result[Y].as_long()


def plan(case: Scenario, bound: int) -> tuple[Goal, ...]:
    groups = defaultdict(list)
    for i, rule in enumerate(case.rules):
        expr = formula(rule.guard)
        if rule.veto is not None:
            expr = z3.And(expr, z3.Not(formula(rule.veto)))
        groups[rule.source, rule.event].append((i, z3.Not(expr) if rule.unless else expr))

    candidates = []
    for (state, event), rules in groups.items():
        conditions = []
        earlier = []
        for i, expr in rules:
            # A rule is selectable only if no earlier guard accepts the input.
            conditions.append(("branch", i, z3.And(expr, *earlier)))
            rule = case.rules[i]
            if rule.veto is not None:
                # Exercise a true positive predicate suppressed by a true veto.
                conditions.append(("veto", i, z3.And(
                    formula(rule.guard), formula(rule.veto), *earlier)))
            earlier.append(z3.Not(expr))
        conditions.append(("reject", None, z3.And(*earlier)))
        if len(rules) >= 2:
            conditions.append(("overlap", None, z3.AtLeast(*(e for _, e in rules), 2)))
        for kind, index, condition in conditions:
            solution = witness(condition, bound)
            if solution is None:
                continue
            step = Step(event, *solution)
            actual = reference(case, state, step).branch
            if kind == "overlap":
                hits = sum(case.rules[j].accepts(*solution) for j, _ in rules)
                if hits < 2:
                    raise AssertionError("Invalid overlap witness")
            elif kind == "veto":
                if actual is not None and actual <= index:
                    raise AssertionError("Veto did not suppress the intended branch")
            elif index != actual:
                raise AssertionError("Symbolic and concrete guards disagree")
            candidates.append(Goal(state, step, actual, kind))

    # Variables are fresh per event. A feasible path needs no persistent data.
    reachable = {0}
    while True:
        nxt = reachable | {case.rules[g.branch].target for g in candidates
                           if g.source in reachable and g.branch is not None}
        if reachable == nxt:
            return tuple(g for g in candidates if g.source in reachable)
        reachable = nxt
