import argparse
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from .models import RunOptions
from .runtime import AgentLoop
from .storage import dumps


def main():
    load_dotenv()
    parser = argparse.ArgumentParser(description="AgentLoop local office-task harness")
    parser.add_argument("--home", default=os.getenv("AGENTLOOP_HOME", ".agentloop"))
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="Create and execute a task")
    run.add_argument("--goal", required=True)
    run.add_argument("--inputs", nargs="+", required=True)
    run.add_argument("--plan", help="Explicit deterministic fixture plan; makes no model calls")
    run.add_argument("--variant", choices=["B0", "H", "no_context", "no_recovery"], default="H")
    run.add_argument("--fault-step")
    run.add_argument("--fault-phase", choices=["transient", "before_publish", "after_publish",
                                              "after_commit", "after_step"])
    for command in ("resume", "inspect", "cancel", "_execute"):
        p = sub.add_parser(command)
        p.add_argument("task_id")
        if command == "_execute":
            p.add_argument("--resume", action="store_true")
    bench = sub.add_parser("benchmark")
    bench.add_argument("--mode", choices=["offline", "model"], default="offline")
    bench.add_argument("--suite", choices=["dev", "main", "repeat", "ablation"], default="dev")
    bench.add_argument("--catalog", default="benchmarks/v2/tasks.json")
    bench.add_argument("--limit", type=int)
    bench.add_argument("--output", default="benchmarks/results")
    sub.add_parser("ui")
    sub.add_parser("costs")
    args = parser.parse_args()
    try:
        app = AgentLoop(args.home)
        if args.command == "run":
            paths = []
            for name in args.inputs:
                path = Path(name)
                paths.extend(sorted(p for p in path.iterdir() if p.is_file())
                             if path.is_dir() else [path])
            plan = json.loads(Path(args.plan).read_text("utf-8")) if args.plan else None
            fault = {"step": args.fault_step, "phase": args.fault_phase} if args.fault_step else {}
            identifier = app.create(args.goal, paths, RunOptions(variant=args.variant, fault=fault), plan)
            print(dumps({"task_id": identifier}), flush=True)
            result = app.run(identifier)
            print(dumps(result))
            return 0 if result["status"] == "completed" else 1
        if args.command in {"resume", "_execute"}:
            result = app.run(args.task_id, resume=args.command == "resume" or args.resume)
            print(dumps(result))
            return 0 if result["status"] == "completed" else 1
        if args.command == "inspect":
            print(dumps(app.inspect(args.task_id)))
        elif args.command == "cancel":
            app.cancel(args.task_id)
            print("Cancellation requested")
        elif args.command == "costs":
            print(dumps(app.store.costs()))
        elif args.command == "benchmark":
            from .benchmark import run_suite
            print(dumps(run_suite(app, args)))
        elif args.command == "ui":
            from .ui import build_ui
            build_ui(app).launch(server_name="127.0.0.1", share=False)
        return 0
    except Exception as exc:
        print(f"{type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
