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
