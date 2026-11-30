"""Read-only independent CSV oracle for the 1955-1960 flights summary."""
import argparse
import csv
import json
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

import pandas as pd

from agentloop.storage import Store, digest, safe_path
from agentloop.tools import input_path, inspect_artifact


def verify(task_id, home=".agentloop"):
    store = Store(home)
    task = store.get("task", task_id)
    source = input_path(store, task_id, "inputs/flights.csv")
    totals = defaultdict(int)
    selected = 0
    with source.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            year = int(row["year"])
            if 1955 <= year <= 1960:
                totals[year] += int(row["passengers"])
                selected += 1
    expected = sorted(totals.items())
    wanted = {"annual_passengers.xlsx", "annual_passengers.md"}
    checks = {"completed": task["status"] == "completed", "two_deliveries": len(task["deliveries"]) == 2}
    artifacts = []
    names = []
    for identifier in task["deliveries"]:
        artifact = inspect_artifact(store, task_id, identifier)
        path = safe_path(store.task_dir(task_id), artifact.storage_path)
        name = artifact.display_name
        names.append(name)
        if path.suffix == ".xlsx":
            frame = pd.read_excel(path)
            headers = list(frame.columns)
            rows = list(frame.itertuples(index=False, name=None))
        elif path.suffix == ".md":
            table = [[cell.strip() for cell in line.strip().strip("|").split("|")]
                     for line in path.read_text("utf-8").splitlines() if line.strip().startswith("|")]
            headers = table[0]
            rows = [row for row in table[1:] if not all(set(cell) <= set("-: ") for cell in row)]
        else:
            checks["supported_format:" + name] = False
            continue
        years = [i for i, column in enumerate(headers) if column in {"year", "年份", "年度", "年"}]
        checks["two_columns:" + name] = len(headers) == 2 and len(years) == 1
        if checks["two_columns:" + name]:
            index = years[0]
            actual = [(Decimal(str(row[index])), Decimal(str(row[1-index]))) for row in rows]
            checks["annual_totals_and_order:" + name] = actual == expected
        artifacts.append(artifact.model_dump())
    checks["requested_filenames"] = set(names) == wanted
    charges = [c for c in store.costs() if c["task_id"] == task_id]
    return {"task_id": task_id, "passed": all(checks.values()), "independent_checks": checks,
            "source_sha256": digest(source), "selected_input_rows": selected, "expected_rows": expected,
            "requests_total": task["requests"], "attempts": task["attempts"], "final": task["final"],
            "estimated_cost_rmb_total": sum(c["actual"] if c["actual"] is not None else c["reserved"] for c in charges),
            "artifacts": artifacts,
            "note": "Independent csv.DictReader and integer sums; checks both published files without invoking runtime aggregation or sorting; seen user diagnostic, not benchmark evidence."}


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
