"""Recompute the report figures from two complete, verified run directories."""
import argparse
import json
from pathlib import Path
from statistics import median


def records(path, mode):
    summary = json.loads((path / "summary.json").read_bytes())
    cfg = summary["config"]
    start = cfg["start"]
    for seed in range(start, start + cfg["graphs"]):
        yield json.loads((path / f"{seed}-{mode}.json").read_bytes())


def metrics(root, mode):
    counts = []
    for record in records(root / "baseline", mode):
        if record["first_difference"] is not None:
            raise ValueError("Expected a baseline with no disagreements")
        covered = set()
        if not counts:
            counts = [0] * record["config"]["steps"]
        if len(record["trace"]) != len(counts):
            raise ValueError("Incomplete baseline sequence")
        for index, row in enumerate(record["trace"]):
            branch = row["expected"]["branch"]
            if branch is not None:
                covered.add(branch)
            counts[index] += len(covered)
    hits = [r["first_difference"] for r in records(root / "shared", mode)
            if r["first_difference"] is not None]
    positions = [row["index"] + 1 for row in hits]
    missed = sum(all(actual["state"] == row["expected"]["state"]
                     for actual in row["observed"].values()) for row in hits)
    return {"baseline_covered_by_step": counts, "shared_hits": len(hits),
            "first_step_median_among_hits": median(positions) if positions else None,
            "missed_by_state_only": missed}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    print(json.dumps({m: metrics(args.root, m) for m in ("random", "z3")}))
