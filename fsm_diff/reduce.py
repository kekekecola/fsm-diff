"""Deletion-based shrinking that preserves the observed type of disagreement."""
from dataclasses import replace

from .adapters import replay
from .model import Scenario


def difference_key(diff):
    if diff is None:
        return None
    return (diff.step.event, diff.signature(), diff.expected.enabled,
            tuple((k, v.enabled, v.branch is None) for k, v in diff.observed.items()))


def _trim(case, rules):
    # Remove states left unused by the proposed rule deletion, keeping state 0.
    ids = {0} | {r.source for r in rules} | {r.target for r in rules}
    mapping = {old: new for new, old in enumerate(sorted(ids))}
    rules = tuple(replace(r, source=mapping[r.source], target=mapping[r.target]) for r in rules)
    return Scenario(len(ids), rules, case.steps)


def shrink(case: Scenario, run=replay) -> Scenario:
    first = run(case)
    if first is None:
        raise ValueError("Cannot shrink a passing case")
    wanted = difference_key(first)
    case = replace(case, steps=case.steps[:first.index + 1])

    def matches(candidate):
        return difference_key(run(candidate)) == wanted

    # Dropping a block can remove a whole detour or jointly connected states.
    for axis in ("steps", "rules"):
        width = max(1, len(getattr(case, axis)) // 2)
        while width:
            start = 0
            while start + width <= len(getattr(case, axis)):
                original = getattr(case, axis)
                kept = original[:start] + original[start + width:]
                try:
                    candidate = replace(case, steps=kept) if axis == "steps" else _trim(case, kept)
                except ValueError:
                    start += 1
                    continue
                if matches(candidate):
                    case = candidate
                    start = 0
                else:
                    start += 1
            width //= 2

    for i in range(len(case.steps)):
        for param in ("x", "y"):
            step = case.steps[i]
            value = getattr(step, param)
            for simpler in (0, 1, -1, value // 2):
                if abs(simpler) >= abs(value):
                    continue
                changed = replace(step, **{param: simpler})
                candidate = replace(case, steps=case.steps[:i] + (changed,) + case.steps[i+1:])
                if matches(candidate):
                    case = candidate
                    break
    if not matches(case):
        raise RuntimeError("Could not reproduce difference after shrinking")
    return case
