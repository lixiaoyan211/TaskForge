"""Independent read-only check of the tips.csv Dinner / size>=3 request."""
import argparse
import csv
import json
from collections import Counter
from decimal import Decimal
from pathlib import Path

import pandas as pd

from agentloop.storage import Store, digest, safe_path
from agentloop.tools import input_path, inspect_artifact


def verify(task_id, home=".agentloop"):
    store = Store(home)
    task = store.get("task", task_id)
    source = input_path(store, task_id, "inputs/tips.csv")
    with source.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        headers = reader.fieldnames
        wanted = [row for row in reader if row["time"] == "Dinner" and int(row["size"]) >= 3]
    def normalized(row):
        return tuple(Decimal(str(row[c])) if c in {"total_bill", "tip"} else
                     int(row[c]) if c == "size" else str(row[c]) for c in headers)
    checks = {"completed": task["status"] == "completed", "single_delivery": len(task["deliveries"]) == 1}
    artifacts = []
    for identifier in task["deliveries"]:
        artifact = inspect_artifact(store, task_id, identifier)
        path = safe_path(store.task_dir(task_id), artifact.storage_path)
        frame = pd.read_excel(path)
        checks["filename"] = artifact.display_name == "dinner_groups.xlsx"
        checks["original_columns"] = len(frame.columns) == len(headers) and set(frame.columns) == set(headers)
        checks["row_count"] = len(frame) == len(wanted)
        if checks["original_columns"]:
            records = frame.to_dict("records")
            checks["all_original_row_values"] = Counter(map(normalized, records)) == Counter(map(normalized, wanted))
            bills = [Decimal(str(row["total_bill"])) for row in records]
            checks["total_bill_descending"] = bills == sorted([Decimal(row["total_bill"]) for row in wanted], reverse=True)
            checks["Dinner_and_size_at_least_3"] = all(row["time"] == "Dinner" and int(row["size"]) >= 3 for row in records)
        artifacts.append(artifact.model_dump())
    charges = [c for c in store.costs() if c["task_id"] == task_id]
    return {"task_id": task_id, "passed": all(checks.values()), "independent_checks": checks,
        "mode": "fixture" if task["fixture_plan"] else "model",
        "original_user_goal": task["goal"], "sort_contracts": task["plan"]["verification"].get("expected_order", {}),
        "expected_rows": len(wanted), "original_headers": headers, "source_sha256": digest(source),
        "requests_total": task["requests"], "attempts": task["attempts"], "final": task["final"],
        "estimated_cost_rmb_total": sum(c["actual"] if c["actual"] is not None else c["reserved"] for c in charges),
        "artifacts": artifacts, "note": "CSV + Decimal + row Counter; independent of runtime filtering/sorting/evaluation; no model calls."}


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
