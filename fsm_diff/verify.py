"""Audit a recorded batch without using Z3 to compute the coverage denominator."""
from collections import Counter, defaultdict
from dataclasses import asdict
from itertools import product
import json
from math import isfinite
from pathlib import Path

from .adapters import replay
from .experiment import measure
from .generate import graph, walk
from .guidance import plan
from .model import Scenario, Step, reference
from .reduce import difference_key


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


def _read(path):
    obj = json.loads(path.read_text(encoding="utf-8-sig"))
    _require(isinstance(obj, dict), path)
    return obj


def _check_trace(case, data, file):
    trace = []
    diff = replay(case, trace=trace)
    _require(trace == data["trace"], f"{file}: trace")
    _require((asdict(diff) if diff else None) == data["first_difference"],
             f"{file}: first difference")
    return trace, diff


def _check_counts(saved, actual, file):
    # Early pilot files used a sparse Counter and omitted self_loops at zero.
    _require(isinstance(saved, dict), file)
    for key, count in actual.items():
        default = 0 if key == "self_loops" else None
        _require(saved.get(key, default) == count, f"{file}: {key}")


def _check_sample(folder, info, mode, seed, original, diff):
    name = f"reduced-{mode}.json"
    path = folder / name
    data = _read(path)
    reduced = Scenario.decode(data["case"])
    source = f"{seed}-{mode}.json"
    _require(data["original"] == source and data["seed"] == seed and
             data["strategy"] == mode and data["environment"] == info["environment"], path)
    sizes = {"original": source, "reduced": name,
             "steps_before": len(original.steps), "steps_after": len(reduced.steps),
             "rules_before": len(original.rules), "rules_after": len(reduced.rules)}
    _require(info["samples"].get(mode) == sizes, f"{path}: summary")
    _require(len(reduced.steps) <= len(original.steps) and
             len(reduced.rules) <= len(original.rules), f"{path}: size")
    _, reduced_diff = _check_trace(reduced, data, path)
    _require(difference_key(diff) == difference_key(reduced_diff), f"{path}: different outcome")


def verify(folder: Path, *, regenerate: bool = False):
    info = _read(folder / "summary.json")
    settings = _read(folder / "settings.json")
    cfg = info["config"]
    _require(settings == {"config": cfg, "environment": info["environment"]},
             folder / "settings.json")
    _require(isinstance(info["samples"], dict), "summary samples")
    _require(cfg["graphs"] > 0 and cfg["steps"] > 0, "empty batch")
    if not 0 <= cfg["bound"] <= 32:
        raise ValueError("Exhaustive audit is limited to integer bounds 0..32")
    totals = {mode: Counter() for mode in ("random", "z3")}
    checked_samples = set()
    inputs_checked = 0
    for seed in range(cfg["start"], cfg["start"] + cfg["graphs"]):
        if regenerate:
            generated = graph(seed, cfg["bound"], shared=cfg["shared"])
        for mode in totals:
            file = folder / f"{seed}-{mode}.json"
            data = _read(file)
            case = Scenario.decode(data["case"])
            _require(data["seed"] == seed and data["strategy"] == mode and
                     data["config"] == cfg and data["environment"] == info["environment"], file)
            _require(len(case.steps) == cfg["steps"] and all(
                max(abs(s.x), abs(s.y)) <= cfg["bound"] for s in case.steps), file)
            if regenerate:
                # A trace ends on the first difference. Compare even its unused input suffix.
                targets = plan(generated, cfg["bound"]) if mode == "z3" else ()
                rebuilt = walk(generated, seed, cfg["bound"], cfg["steps"], targets)
                _require(case == rebuilt, f"{file}: regenerated input")
                inputs_checked += 1
            if mode == "random":
                base = case
                feasible = enumerate_edges(case, cfg["bound"])
            else:
                _require((case.size, case.rules) == (base.size, base.rules), file)
            _require(sorted(feasible) == data["feasible"], f"{file}: reachable edges")
            trace, diff = _check_trace(case, data, file)
            if diff is not None and mode not in checked_samples:
                _check_sample(folder, info, mode, seed, case, diff)
                checked_samples.add(mode)
            counts = measure(case, trace, feasible)
            counts.update(cases=1, disagreements=int(diff is not None))
            _check_counts(data["metrics"], counts, file)
            elapsed = data["metrics"]["elapsed_ms"]
            _require(isfinite(elapsed) and elapsed >= 0, f"{file}: elapsed_ms")
            counts["elapsed_ms"] = elapsed
            totals[mode].update(counts)
    _require(checked_samples == set(info["samples"]), "summary samples")
    for mode, counts in totals.items():
        counts["elapsed_ms"] = round(counts["elapsed_ms"], 3)
        _check_counts(info["totals"][mode], counts, mode)
        _require(round(counts["covered"] / counts["feasible"], 5) ==
                 info["totals"][mode]["confirmed_branch_fraction"], mode)
    return {"graphs_checked_exhaustively": cfg["graphs"],
            "inputs_regenerated": inputs_checked,
            "reduced_cases_checked": len(checked_samples),
            "sequences_replayed": sum(c["cases"] for c in totals.values()),
            "steps_replayed": sum(c["steps"] for c in totals.values()),
            "differences_reproduced": sum(c["disagreements"] for c in totals.values())}
