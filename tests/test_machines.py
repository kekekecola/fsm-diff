from dataclasses import replace
from pathlib import Path

from hypothesis import given, settings, strategies as st
import pytest

from fsm_diff.adapters import replay
from fsm_diff.experiment import load_case, record
from fsm_diff.generate import flip, graph, walk
from fsm_diff.guidance import plan
from fsm_diff.model import Observation, Rule, Scenario, Step, reference
from fsm_diff.reduce import shrink

REVIEW = Path(__file__).resolve().parents[1] / "examples" / "review.json"


def test_review_and_absent_event():
    case = load_case(REVIEW)
    trace = []
    assert replay(case, trace=trace) is None
    assert [row["expected"]["branch"] for row in trace] == [None, None, 1, 3, 1, 3, 0, 2, 0]
    assert [row["expected"]["state"] for row in trace] == [0, 0, 2, 0, 2, 0, 1, 0, 1]


def test_order_and_same_state_actions():
    rules = (Rule(0, "go", 0, "x > 2"), Rule(0, "go", 1, "y < 5"),
             Rule(1, "reset", 0, "x == 0", unless=True))
    case = Scenario(2, rules, (Step("go", 3, 1), Step("go", 0, 1),
                               Step("reset", 0, 1), Step("reset", 1, 1)))
    assert replay(case) is None
    rows = record(case)["trace"]
    assert [r["expected"]["branch"] for r in rows] == [0, 1, None, 2]
    reverse = replace(case, rules=(rules[1], rules[0], rules[2]))
    assert replay(reverse) is None
    assert record(reverse)["trace"][0]["expected"]["state"] == 1


def test_late_fallback_when_vetoed():
    case = Scenario(2, (Rule(0, "go", 1, "x > 0", veto="y == 0"),
                        Rule(0, "go", 0, "True")),
                    (Step("go", 1, 0), Step("go", 1, 1)))
    assert replay(case) is None
    assert [row["expected"]["branch"] for row in record(case)["trace"]] == [1, 0]
    assert any(g.kind == "veto" and g.branch == 1 for g in plan(case, 1))


@settings(max_examples=20, derandomize=True, deadline=None)
@given(seed=st.integers(0, 9999), bound=st.integers(1, 8))
def test_random_and_guided_walks(seed, bound):
    base = graph(seed, bound)
    goals = plan(base, bound)
    for targets in ((), goals):
        case = walk(base, seed, bound, 64, targets)
        assert replay(case) is None
        assert len(case.steps) == 64
        assert all(max(abs(s.x), abs(s.y)) <= bound for s in case.steps)
        assert case == Scenario.decode(case.encode())


def test_mutation_and_seed():
    assert flip("x  <  0 or (y>=1)") == "x  <=  0 or (y>1)"
    assert flip("x != 3") == "x != 3"
    base = graph(42, 5)
    case = walk(base, 42, 5, 100, plan(base, 5))
    assert walk(graph(42, 5), 42, 5, 100, plan(base, 5)) == case


def test_injected_last_match_is_caught_and_shrunk():
    # This local mutant is never included in library experiment statistics.
    def run_mutant(case):
        state = 0

        def choose_last(step):
            nonlocal state
            for i in reversed(range(len(case.rules))):
                r = case.rules[i]
                if r.source == state and r.event == step.event and r.accepts(step.x, step.y):
                    state = r.target
                    return Observation(True, i, state)
            return Observation(False, None, state)
        return replay(case, sinks={"artificial-last-match": choose_last})

    case = load_case(REVIEW)
    diff = run_mutant(case)
    assert diff.index == 6
    assert diff.signature() == (("artificial-last-match", "branch"),
                                ("artificial-last-match", "state"))
    reduced = shrink(case, run_mutant)
    assert len(reduced.steps) == 1
    assert run_mutant(reduced).signature() == diff.signature()
    with pytest.raises(ValueError):
        shrink(case)


def test_bad_graph_validation():
    for args in (
        (0, (), ()),
        (1, (Rule(0, "ev", 1, "True"),), ()),
        (1, (Rule(0, "ev!", 0, "True"),), ()),
        (1, (Rule(0, "ev", 0, "True", True, "False"),), ()),
        (2, (Rule(0, "ev", 0, "True"),), ()),
        (3, (Rule(0, "ev", 1, "True"), Rule(0, "ev", 2, "False"),
             Rule(1, "ev", 1, "True")), ()),
        (1, (Rule(0, "ev", 0, "True"),), (Step("ev", True, 0),)),
    ):
        with pytest.raises(ValueError):
            Scenario(*args)


def test_equivalent_distinct_predicates():
    case = Scenario(2, (Rule(0, "review", 1, "x >= 60", veto="x > 59"),),
                    (Step("review", 59, 0), Step("review", 60, 0)))
    assert replay(case) is None
    assert not any(g.kind == "branch" for g in plan(case, 61))


def test_shared_predicate_reference():
    case = Scenario(2, (Rule(0, "review", 1, "x >= 60", veto="x >= 60"),),
                    (Step("review", 59, 0), Step("review", 60, 0)))
    assert reference(case, 0, case.steps[1]) == Observation(False, None, 0)
    assert {g.kind for g in plan(case, 61)} == {"veto", "reject"}
    assert record(case)["trace"][-1]["observed"]["transitions"] == {
        "enabled": False, "branch": None, "state": 0,
    }


@pytest.mark.xfail(strict=True, raises=AssertionError,
                   reason="python-statemachine 3.2.2 reuses a guard with opposite expectations")
def test_upstream_shared_predicate_contract():
    case = Scenario(2, (Rule(0, "review", 1, "x >= 60", veto="x >= 60"),),
                    (Step("review", 60, 0),))
    result = record(case)["trace"][0]
    assert result["observed"]["python-statemachine"] == result["expected"]
