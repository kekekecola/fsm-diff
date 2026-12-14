from itertools import product

import pytest
import z3
from hypothesis import given, settings, strategies as st

from fsm_diff.guards import X, Y, formula, holds, parse
from fsm_diff.guidance import plan, witness
from fsm_diff.model import Rule, Scenario, Step, reference


@pytest.mark.parametrize("expr", [
    "x", "x + 1", "abs(x) > 0", "x.real == 1", "x == 3.5", "z > 2",
    "x and True", "True < 2", "x * y == 2", "x = 1", "not 1", "", "x" * 257,
])
def test_invalid(expr):
    with pytest.raises(ValueError):
        parse(expr)


@pytest.mark.parametrize("expr, expected", [
    ("x < 1 or y > 0 and x == 2", lambda x, y: x < 1 or (y > 0 and x == 2)),
    ("-2 <= x - y < 3", lambda x, y: -2 <= x-y < 3),
    ("not (x + y >= 0) or x != -y", lambda x, y: not (x+y >= 0) or x != -y),
    ("False or (True and -x == y)", lambda x, y: -x == y),
    ("x < y and x >= y", lambda x, y: False),
])
def test_exhaustive(expr, expected):
    symbolic = formula(expr)
    for x, y in product(range(-5, 6), repeat=2):
        result = z3.simplify(z3.substitute(symbolic, (X, z3.IntVal(x)), (Y, z3.IntVal(y))))
        assert z3.is_true(result) or z3.is_false(result)
        assert holds(expr, x, y) is expected(x, y) is z3.is_true(result)


@settings(max_examples=25, derandomize=True, deadline=None)
@given(st.integers(-4, 4), st.integers(-4, 4), st.booleans())
def test_selectable_matches_brute_force(a, b, invert):
    rules = (Rule(0, "go", 0, f"x >= {a}"), Rule(0, "go", 0, f"y < {b}", invert),
             Rule(0, "go", 0, "x == y"))
    case = Scenario(1, rules, ())
    possible = {reference(case, 0, Step("go", x, y)).branch
                for x, y in product(range(-2, 3), repeat=2)}
    assert {g.branch for g in plan(case, 2)} == possible


def test_shadowed_and_infeasible_states():
    case = Scenario(2, (Rule(0, "go", 0, "True"), Rule(0, "go", 1, "x >= 1"),
                        Rule(1, "go", 0, "True")), ())
    assert [(g.kind, g.branch) for g in plan(case, 1)] == [("branch", 0), ("overlap", 0)]
    assert witness(formula("x > 3"), 2) is None
    assert witness(formula("True"), 0) == (0, 0)
    with pytest.raises(ValueError):
        witness(formula("True"), -1)
