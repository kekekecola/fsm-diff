# A transition runs when the same predicate is listed in both cond and unless

A synchronous `StateMachine` enables and takes a transition when the same named condition appears in both `cond` and `unless` and evaluates to true. I noticed this while comparing small generated state machines in a local course project. The standalone example below uses only python-statemachine.

## Environment

- CPython 3.11.4 on Windows, AMD64, OS build 10.0.26300
- Reproduced with the PyPI release 3.2.2 and with [main at ec5d817](https://github.com/fgmacedo/python-statemachine/commit/ec5d8173f740b37941818df13727db9d64ef498d)

## Steps to reproduce

Install `python-statemachine==3.2.2`, save this as `shared_guard.py` and run `python shared_guard.py`.

```python
"""Standalone reproducer. Only python-statemachine is required."""
from statemachine import State, StateMachine
from statemachine.exceptions import TransitionNotAllowed


class Review(StateMachine):
    pending = State(initial=True)
    approved = State(final=True)
    submit = pending.to(approved, cond="eligible", unless="eligible")

    def eligible(self, score):
        return score >= 60


def observe(score):
    machine = Review()
    enabled = "submit" in {event.id for event in machine.enabled_events(score=score)}
    try:
        machine.submit(score=score)
    except TransitionNotAllowed:
        pass
    return enabled, machine.current_state_value


if __name__ == "__main__":
    values = [observe(score) for score in (59, 60)]
    print("score 59, 60:", values)
    assert values == [(False, "pending")] * 2, "eligible and not eligible cannot both hold"
```

## Expected behavior

The [guard documentation](https://python-statemachine.readthedocs.io/en/latest/guards.html) requires every `cond` predicate to be true and every `unless` predicate to be false. No score can satisfy both requirements for the same pure predicate. For both scores I expected the event to be absent from `enabled_events()` and the state to remain `pending`.

## Observed behavior

| Score | Event enabled | State after submit |
| --- | --- | --- |
| 59 | False | pending |
| 60 | True | approved |

As a control, I changed the `unless` callback to a second method with a different name and the same comparison. Both scores then stayed in `pending`, with the event disabled.

## Possible cause

[Transition registration](https://github.com/fgmacedo/python-statemachine/blob/ec5d8173f740b37941818df13727db9d64ef498d/statemachine/transition.py#L94-L98) assigns the two predicates to the same callback group with opposite expected values. [CallbackSpec equality](https://github.com/fgmacedo/python-statemachine/blob/ec5d8173f740b37941818df13727db9d64ef498d/statemachine/callbacks.py#L126-L127) checks the function and group. This appears to let [duplicate filtering](https://github.com/fgmacedo/python-statemachine/blob/ec5d8173f740b37941818df13727db9d64ef498d/statemachine/callbacks.py#L210-L219) discard the second condition.

Would you prefer to keep both expectations during registration or reject contradictory declarations when building the machine?
