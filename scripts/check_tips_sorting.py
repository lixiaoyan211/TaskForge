"""Read-only acceptance of a tips.csv task using csv + Decimal, not agent tools."""
import argparse
import csv
import json
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

import pandas as pd

from agentloop.storage import Store, digest, safe_path
from agentloop.tools import input_path, inspect_artifact


COLUMNS = ["day", "消费总额", "小费总额", "用餐记录数量"]


def verify(task_id, home=".agentloop"):
    store = Store(home)
    task = store.get("task", task_id)
    source = input_path(store, task_id, "inputs/tips.csv")
    grouped = defaultdict(lambda: [Decimal(0), Decimal(0), 0])
    with source.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            values = grouped[row["day"]]
            values[0] += Decimal(row["total_bill"])
            values[1] += Decimal(row["tip"])
            values[2] += 1
    expected = [(day, *values) for day, values in sorted(grouped.items(), key=lambda x: x[1][0], reverse=True)]
    artifacts, checks = [], {}
    for identifier in task["deliveries"]:
        artifact = inspect_artifact(store, task_id, identifier)
        path = safe_path(store.task_dir(task_id), artifact.storage_path)
        if path.suffix == ".xlsx":
            records = pd.read_excel(path).to_dict("records")
        else:
            cells = [[c.strip() for c in line.strip("|").split("|")]
                     for line in path.read_text("utf-8").splitlines() if line.startswith("| ")]
            if len(cells) < 2 or any(len(row) != len(cells[0]) for row in cells):
                raise ValueError("Malformed Markdown table")
            records = [dict(zip(cells[0], row)) for row in cells[2:]]
        actual = [(r["day"], Decimal(str(r["消费总额"])).quantize(Decimal(".01")),
                   Decimal(str(r["小费总额"])).quantize(Decimal(".01")), int(r["用餐记录数量"]))
                  for r in records]
        checks[artifact.display_name] = actual == expected
        artifacts.append(artifact.model_dump())
    charges = [c for c in store.costs() if c["task_id"] == task_id]
    final = task.get("final") or {}
    order_checks = {k: v for k, v in final.get("checks", {}).items() if k.startswith(("sort_order:", "requested_sort:"))}
    return {"task_id": task_id, "mode": "fixture" if task["fixture_plan"] else "model",
        "passed": task["status"] == "completed" and len(checks) == 2 and all(checks.values()) and len(order_checks) == 4 and all(order_checks.values()),
        "status": task["status"], "error": task["error"], "requests": task["requests"], "attempts": task["attempts"],
        "repairs": task["repairs"], "replans": task["replans"], "final": final,
        "independent_csv_decimal_checks": checks, "expected_day_order": [r[0] for r in expected],
        "expected_rows": [[str(v) if isinstance(v, Decimal) else v for v in row] for row in expected],
        "estimated_cost_rmb": sum(c["actual"] if c["actual"] is not None else c["reserved"] for c in charges),
        "source_checksum": digest(source), "artifacts": artifacts,
        "original_user_goal": task["goal"], "sort_contracts": task["plan"]["verification"].get("expected_order", {}),
        "note": "Read-only independent csv/Decimal acceptance. This command makes no model calls."}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task_id")
    parser.add_argument("--home", default=".agentloop")
    parser.add_argument("--output")
    args = parser.parse_args()
    report = verify(args.task_id, args.home)
    if args.output:
        Path(args.output).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=True))
    raise SystemExit(0 if report["passed"] else 1)
