"""Run paired experiments. Each generated graph is one statistical unit."""
from collections import Counter
from dataclasses import asdict
from importlib.metadata import version
import json
from pathlib import Path
import platform
from time import perf_counter

from .adapters import replay
from .generate import graph, walk
from .guidance import plan
from .model import Scenario, reference
from .reduce import shrink


def environment():
    packages = ("python-statemachine", "transitions", "z3-solver", "libcst",
                "hypothesis", "pytest", "PySnooper", "coverage")
    return {"python": platform.python_version(), "platform": platform.system(),
            "os_release": platform.release(), "arch": platform.machine(),
            "packages": {name: version(name) for name in packages}}


def save(path: Path, obj, *, compact=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=None if compact else 2)
        f.write("\n")


def load_case(path: Path):
    obj = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(obj, dict):
        raise ValueError(f"Expected a JSON object in {path}")
    return Scenario.decode(obj.get("case", obj))


def record(case: Scenario, *, oracle=reference):
    trace = []
    diff = replay(case, trace=trace, oracle=oracle)
    return {"case": case.encode(), "trace": trace,
            "first_difference": asdict(diff) if diff else None}


def measure(case: Scenario, trace: list, feasible: set[int]):
    correct = set()
    counts = Counter(self_loops=0)
    for row in trace:
        args = row["step"]
        source = row["source"]
        matches = [r for r in case.rules
                   if r.source == source and r.event == args["event"]]
        n = sum(r.accepts(args["x"], args["y"]) for r in matches)
        counts["overlap_steps"] += int(n > 1)
        counts["guard_rejections"] += int(bool(matches) and not n)
        counts["no_edge"] += int(not matches)
        label = row["expected"]["branch"]
        if label is not None and all(result == row["expected"] for result in row["observed"].values()):
            correct.add(label)
            counts["self_loops"] += int(source == row["expected"]["state"])
    if not correct <= feasible:
        raise AssertionError("Executed an edge missing from Z3's reachable set")
    counts.update(steps=len(trace), covered=len(correct), feasible=len(feasible))
    return counts


def run(out: Path, *, start: int, graphs: int, steps: int, bound: int, shared: bool):
    if graphs < 1 or steps < 1 or bound < 0:
        raise ValueError("Require graphs and steps >= 1, bound >= 0")
    out.mkdir(parents=True, exist_ok=False)
    config = dict(start=start, graphs=graphs, steps=steps, bound=bound, shared=shared)
    meta = environment()
    save(out / "settings.json", {"config": config, "environment": meta})
    totals = {name: Counter() for name in ("random", "z3")}
    samples = {}
    for seed in range(start, start + graphs):
        base = graph(seed, bound, shared=shared)
        before = perf_counter()
        goals = plan(base, bound)
        planning = perf_counter() - before
        feasible = {g.branch for g in goals if g.kind == "branch"}
        # Alternate execution order. Timing excludes file writes and reduction.
        modes = ("random", "z3") if seed % 2 else ("z3", "random")
        for mode in modes:
            before = perf_counter()
            case = walk(base, seed, bound, steps, goals if mode == "z3" else ())
            item = record(case)
            elapsed = perf_counter() - before + (planning if mode == "z3" else 0)
            counts = measure(case, item["trace"], feasible)
            differs = item["first_difference"] is not None
            counts.update(cases=1, disagreements=int(differs), elapsed_ms=round(1000 * elapsed, 3))
            totals[mode].update(counts)
            name = f"{seed}-{mode}.json"
            save(out / name, dict(seed=seed, strategy=mode, environment=meta,
                                  config=config, feasible=sorted(feasible), metrics=dict(counts),
                                  **item), compact=True)
            if differs and mode not in samples:
                reduced = shrink(case)
                samples[mode] = {"original": name, "reduced": f"reduced-{mode}.json",
                                 "steps_before": len(case.steps), "steps_after": len(reduced.steps),
                                 "rules_before": len(case.rules), "rules_after": len(reduced.rules)}
                save(out / samples[mode]["reduced"], dict(
                    original=name, seed=seed, strategy=mode, environment=meta, **record(reduced)))

    for counts in totals.values():
        counts["elapsed_ms"] = round(counts["elapsed_ms"], 3)
        counts["confirmed_branch_fraction"] = round(counts["covered"] / counts["feasible"], 5)
    summary = {"config": config, "environment": meta, "totals": totals, "samples": samples}
    save(out / "summary.json", summary)
    return summary
