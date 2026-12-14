"""Embed recorded runs into a standalone, read-only HTML player."""
import json
from pathlib import Path

from .guards import holds
from .model import Scenario
from .verify import verify


def _pack(item):
    case = Scenario.decode(item["case"])
    rules = [[r.source, r.event, r.target, r.guard, r.unless, r.veto] for r in case.rules]
    frames = []
    for row in item["trace"]:
        step = row["step"]
        x, y = step["x"], step["y"]
        candidates = []
        for i, r in enumerate(case.rules):
            if (r.source, r.event) == (row["source"], step["event"]):
                candidates.append([i, holds(r.guard, x, y),
                                   None if r.veto is None else holds(r.veto, x, y),
                                   r.accepts(x, y)])
        outcomes = [row["expected"], row["observed"]["python-statemachine"],
                    row["observed"]["transitions"]]
        frames.append([row["source"], step["event"], x, y, candidates,
                       [[v["enabled"], v["branch"], v["state"]] for v in outcomes]])
    diff = item["first_difference"]
    return dict(rules=rules, frames=frames, first=None if diff is None else diff["index"],
                seed=item["seed"], strategy=item["strategy"], size=case.size)


def build_demo(runs: Path, out: Path):
    payload = {}
    for group in ("baseline", "shared"):
        folder = runs / group
        verify(folder)
        info = json.loads((folder / "summary.json").read_text(encoding="utf-8"))
        cfg = info["config"]
        if cfg["shared"] != (group == "shared"):
            raise ValueError("Batch type does not match directory name")
        cases = {}
        for seed in range(cfg["start"], cfg["start"] + cfg["graphs"]):
            for mode in ("random", "z3"):
                key = f"{seed}-{mode}"
                item = json.loads((folder / f"{key}.json").read_text(encoding="utf-8"))
                cases[key] = _pack(item)
        payload[group] = dict(config=cfg, totals=info["totals"], cases=cases,
                              packages=info["environment"]["packages"])
        if group == "shared":
            reduced = {}
            for mode in info["samples"]:
                file = folder / f"reduced-{mode}.json"
                reduced[mode] = _pack(json.loads(file.read_text(encoding="utf-8")))
            payload["reduced"] = reduced
    template = Path(__file__).with_name("view.html").read_text(encoding="utf-8")
    encoded = json.dumps(payload, separators=(",", ":"), ensure_ascii=True).replace("<", r"\u003c")
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("x", encoding="utf-8") as handle:
        handle.write(template.replace("__RUN_DATA__", encoded))
    return out
