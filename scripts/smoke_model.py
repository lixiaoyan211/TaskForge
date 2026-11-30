"""One real-model development task, with independent post-run verification."""
import argparse
import json
import os
from pathlib import Path

from dotenv import load_dotenv

from agentloop.benchmark import oracle
from agentloop.models import Limits, RunOptions
from agentloop.runtime import AgentLoop
from agentloop.storage import atomic_json, dumps


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--case", default="benchmarks/cases/ordinary_00")
    parser.add_argument("--budget-rmb", type=float, default=1.0)
    args = parser.parse_args()
    if not 0 < args.budget_rmb <= 1:
        parser.error("Smoke-test allowance must be positive and at most 1 RMB")
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    app = AgentLoop(os.getenv("AGENTLOOP_HOME", ".agentloop"))
    existing = sum(c["actual"] if c["actual"] is not None else c["reserved"]
                   for c in app.store.costs())
    original = min(100, float(os.getenv("AGENTLOOP_BUDGET_RMB", "100")))
    os.environ["AGENTLOOP_BUDGET_RMB"] = str(min(original, existing + args.budget_rmb))
    directory = Path(args.case)
    case = json.loads((directory / "case.json").read_text("utf-8"))
    task_id = app.create(case["goal"], [directory / "inputs" / n for n in case["inputs"]],
                         RunOptions(limits=Limits(max_requests=12, max_attempts=20)))
    print(dumps({"task_id": task_id, "mode": "real_model", "allowance_rmb": args.budget_rmb}),
          flush=True)
    error = None
    try:
        app.run(task_id)
    except Exception as exc:
        error = type(exc).__name__
    task = app.store.get("task", task_id)
    verdict = oracle(app, task_id, case["expected"])
    charges = [c for c in app.store.costs() if c["task_id"] == task_id]
    report = {"task_id": task_id, "model": os.getenv("DEEPSEEK_MODEL"),
              "thinking": os.getenv("DEEPSEEK_THINKING", "disabled"),
              "status": task["status"], "requests": task["requests"],
              "tool_attempts": task["attempts"], "oracle": verdict,
              "estimated_cost_rmb": sum(c["actual"] if c["actual"] is not None else c["reserved"]
                                        for c in charges),
              "usage": [json.loads(c["usage"]) if c["usage"] else None for c in charges],
              "error_type": error, "deliveries": app.delivery_paths(task_id)}
    path = app.store.home / "smoke_reports" / f"{task_id}.json"
    atomic_json(path, report)
    print(dumps(report | {"report_path": str(path)}))
    return 0 if verdict["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
