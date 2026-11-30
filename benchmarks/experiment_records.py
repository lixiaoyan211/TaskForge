"""Read-only utilities for auditing historical records and artifact rescoring."""
import json
import math
from collections import defaultdict
from pathlib import Path


RUNS = {"main": "47d611f086974955b02288afd2f09c58",
        "repeat": "554e3078ca3e4013b456dea04cebe416",
        "ablation": "a31bfdc69ec9450b83f655d1e04a4d5a"}


def read(path):
    return json.loads(Path(path).read_text("utf-8"))


def load_run(root, run_id):
    directory = Path(root) / run_id
    rows = [read(p) for p in sorted(directory.glob("*.json")) if not p.name.endswith(".trace.json")]
    rows = [r for r in rows if "oracle" in r and "case_id" in r]
    return directory, read(directory / "configuration.json"), rows


def equivalent(left, right):
    if isinstance(left, dict) and isinstance(right, dict):
        return left.keys() == right.keys() and all(equivalent(left[k], right[k]) for k in left)
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(equivalent(x, y) for x, y in zip(left, right))
    if isinstance(left, bool) or isinstance(right, bool):
        return type(left) is type(right) and left == right
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return math.isclose(left, right, rel_tol=1e-10, abs_tol=1e-9)
    return left == right


def groups(rows):
    result = defaultdict(lambda: dict.fromkeys(
        ["runs", "passed", "fault_triggered", "recovered", "attempts", "requests", "cost_rmb", "seconds", "recovery_eligible"], 0))
    for row in rows:
        group = result[f"{row['variant']}:{row['category']}"]
        group["runs"] += 1
        group["passed"] += int(row["oracle"]["passed"])
        group["fault_triggered"] += int(row["fault_triggered"])
        eligible = row["fault_triggered"] and row.get("recovery_eligible", True)
        group["recovery_eligible"] += int(eligible)
        group["recovered"] += int(eligible and row["task_status"] == "completed" and row["oracle"]["passed"])
        for name in ("attempts", "requests", "seconds", "cost_rmb"):
            group[name] += row[name]
    for group in result.values():
        group["success_rate"] = group["passed"] / group["runs"]
        group["recovery_rate"] = group["recovered"] / group["recovery_eligible"] if group["recovery_eligible"] else None
        for name in ("attempts", "requests", "seconds", "cost_rmb"):
            group[f"mean_{name}"] = group[name] / group["runs"]
    return dict(result)


class TraceStore:
    """Only read trace facts and files. No SQLite, runtime, models, or writes."""
    def __init__(self, trace, home):
        self.trace, self.home = trace, Path(home)

    def get(self, kind, identifier):
        if kind == "task" and identifier == self.trace["task"]["id"]:
            return self.trace["task"]
        for value in self.trace[kind + "s"]:
            if value.get(kind + "_id", value.get("id")) == identifier:
                return value
        raise KeyError(identifier)

    def list(self, kind, task_id=None):
        if task_id is not None and task_id != self.trace["task"]["id"]:
            raise PermissionError("Trace belongs to another task")
        return self.trace[kind + "s"]

    def task_dir(self, task_id):
        if task_id != self.trace["task"]["id"] or len(task_id) != 32 or not task_id.isalnum():
            raise PermissionError("Invalid task ID")
        return self.home / "workspace" / task_id
