"""Run with python -m fsm_diff."""
import argparse
import json
from pathlib import Path

from .experiment import environment, load_case, record, run, save
from .model import reference
from .reduce import shrink
from .verify import verify


def main(argv=None):
    cli = argparse.ArgumentParser(description="Local functional FSM differential testing")
    cmds = cli.add_subparsers(dest="command", required=True)
    batch = cmds.add_parser("run", help="Compare random and Z3 walks on identical graphs")
    batch.add_argument("--out", type=Path, required=True, help="New directory, never overwritten")
    batch.add_argument("--start", type=int, default=101, help="First seed")
    batch.add_argument("--graphs", type=int, default=10)
    batch.add_argument("--steps", type=int, default=48)
    batch.add_argument("--bound", type=int, default=8)
    batch.add_argument("--shared", action="store_true", help="Share one cond/unless predicate")
    audit = cmds.add_parser("verify", help="Replay saved traces and exhaustively check reachability")
    audit.add_argument("folder", type=Path)
    audit.add_argument("--regenerate", action="store_true",
                       help="Rebuild all inputs from their seeds, including unexecuted steps")
    demo = cmds.add_parser("demo", help="Create an offline player for two recorded batches")
    demo.add_argument("--runs", type=Path, default=Path("runs"))
    demo.add_argument("--out", type=Path, required=True)
    check = cmds.add_parser("replay", help="Replay a scenario or a saved observation")
    check.add_argument("file", type=Path)
    check.add_argument("--trace", type=Path, help="New PySnooper log of the reference decisions")
    minimize = cmds.add_parser("shrink", help="Reduce a reproducible discrepancy")
    minimize.add_argument("file", type=Path)
    minimize.add_argument("--out", type=Path, required=True)
    args = cli.parse_args(argv)
    try:
        if args.command == "demo":
            from .demo import build_demo
            print(build_demo(args.runs, args.out))
            return 0
        if args.command == "verify":
            print(json.dumps(verify(args.folder, regenerate=args.regenerate), indent=2))
            return 0
        if args.command == "run":
            result = run(args.out, start=args.start, graphs=args.graphs, steps=args.steps,
                         bound=args.bound, shared=args.shared)
            print(json.dumps(result, indent=2))
            return int(any(c["disagreements"] for c in result["totals"].values()))
        case = load_case(args.file)
        if args.command == "shrink":
            reduced = shrink(case)
            save(args.out, dict(environment=environment(), **record(reduced)))
            print(f"Saved {len(reduced.steps)} steps and {len(reduced.rules)} rules to {args.out}")
            return 0
        if args.trace:
            import pysnooper
            args.trace.parent.mkdir(parents=True, exist_ok=True)
            with args.trace.open("x", encoding="utf-8") as log:
                wrapped = pysnooper.snoop(output=log, color=False)(reference)
                result = record(case, oracle=wrapped)
        else:
            result = record(case)
        print(json.dumps(result, indent=2))
        return int(result["first_difference"] is not None)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
