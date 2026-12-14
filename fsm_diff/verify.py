"""Audit a recorded batch without using Z3 to compute the coverage denominator."""
from collections import Counter, defaultdict
from itertools import product
import json
from pathlib import Path

from .adapters import replay
from .experiment import measure
from .model import Scenario, Step, reference


def enumerate_edges(case: Scenario, bound: int) -> set[int]:
    by_state = defaultdict(set)
    for rule in case.rules:
        by_state[rule.source].add(rule.event)
    unseen = [0]
    visited = {0}
    edges = set()
    inputs = range(-bound, bound + 1)
    while unseen:
        state = unseen.pop()
        for name, x, y in product(by_state[state], inputs, inputs):
            obs = reference(case, state, Step(name, x, y))
            if obs.branch is not None:
                edges.add(obs.branch)
                if obs.state not in visited:
                    visited.add(obs.state)
                    unseen.append(obs.state)
    return edges


def _require(ok, where):
    if not ok:
        raise ValueError(f"Audit mismatch: {where}")


def verify(folder: Path):
    info = json.loads((folder / "summary.json").read_text(encoding="utf-8"))
    cfg = info["config"]
    if not 0 <= cfg["bound"] <= 32:
        raise ValueError("Exhaustive audit is limited to integer bounds 0..32")
    totals = {mode: Counter() for mode in ("random", "z3")}
    for seed in range(cfg["start"], cfg["start"] + cfg["graphs"]):
        for mode in totals:
            file = folder / f"{seed}-{mode}.json"
            data = json.loads(file.read_text(encoding="utf-8"))
            case = Scenario.decode(data["case"])
            _require(data["seed"] == seed and data["strategy"] == mode and
                     data["config"] == cfg and data["environment"] == info["environment"], file)
            _require(len(case.steps) == cfg["steps"] and all(
                max(abs(s.x), abs(s.y)) <= cfg["bound"] for s in case.steps), file)
            if mode == "random":
                base = case
                feasible = enumerate_edges(case, cfg["bound"])
            else:
                _require((case.size, case.rules) == (base.size, base.rules), file)
            _require(sorted(feasible) == data["feasible"], f"{file}: reachable edges")
            trace = []
            diff = replay(case, trace=trace)
            _require(trace == data["trace"], f"{file}: trace")
            _require((None if diff is None else trace[-1]) == data["first_difference"], file)
            counts = measure(case, trace, feasible)
            counts.update(cases=1, disagreements=int(diff is not None))
            _require(all(data["metrics"][k] == v for k, v in counts.items()), file)
            totals[mode].update(counts)
    for mode, counts in totals.items():
        _require(all(info["totals"][mode][k] == v for k, v in counts.items()), mode)
        _require(round(counts["covered"] / counts["feasible"], 5) ==
                 info["totals"][mode]["confirmed_branch_fraction"], mode)
    return {"graphs_checked_exhaustively": cfg["graphs"],
            "sequences_replayed": sum(c["cases"] for c in totals.values()),
            "steps_replayed": sum(c["steps"] for c in totals.values()),
            "differences_reproduced": sum(c["disagreements"] for c in totals.values())}
