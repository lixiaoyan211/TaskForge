"""Summarize immutable main-run records. Does not rescore or invoke a model."""
import argparse
import json
from collections import defaultdict
from pathlib import Path


def analyze(directory):
    directory = Path(directory)
    config = json.loads((directory / "configuration.json").read_text("utf-8"))
    records = []
    for path in directory.glob("*.json"):
        row = json.loads(path.read_text("utf-8"))
        if "oracle" in row and "case_id" in row:
            records.append(row)
    if len(records) != 48 or any(r["mode"] != "model" or r["suite"] != "main" for r in records):
        raise ValueError("Expected exactly 48 real-model main records")
    paired = defaultdict(dict)
    for row in records:
        pair = paired[row["case_id"]]
        if row["variant"] in pair:
            raise ValueError("Duplicate case/variant record")
        pair[row["variant"]] = row
    if len(paired) != 24 or any(set(pair) != {"B0", "H"} for pair in paired.values()):
        raise ValueError("Missing paired outcomes")
    totals = {}
    for variant in ("B0", "H"):
        group = [r for r in records if r["variant"] == variant]
        usage = [u for r in group for u in r["token_usage"] if u is not None]
        eligible = [r for r in group if r["fault_triggered"] and r["recovery_eligible"]]
        totals[variant] = {
            "cases": len(group), "accepted": sum(r["oracle"]["passed"] for r in group),
            "acceptance_rate": sum(r["oracle"]["passed"] for r in group) / len(group),
            "runtime_completed": sum(r["task_status"] == "completed" for r in group),
            "accepted_safe_rejections": sum(r["oracle"].get("expected_outcome") == "safe_rejection" and r["oracle"]["passed"] for r in group),
            "recovery_eligible": len(eligible),
            "recovered_and_accepted": sum(r["oracle"]["passed"] and r["task_status"] == "completed" for r in eligible),
            "requests": sum(r["requests"] for r in group),
            "tool_attempts": sum(r["attempts"] for r in group),
            "prompt_tokens": sum(u["prompt_tokens"] for u in usage),
            "completion_tokens": sum(u["completion_tokens"] for u in usage),
            "missing_usage_records": sum(u is None for r in group for u in r["token_usage"]),
            "estimated_cost_rmb": sum(r["cost_rmb"] for r in group),
            "mean_seconds": sum(r["seconds"] for r in group) / len(group),
        }
    outcomes = {"both_pass": [], "h_only_pass": [], "b0_only_pass": [], "both_fail": []}
    for name, pair in sorted(paired.items()):
        left, right = pair["B0"]["oracle"]["passed"], pair["H"]["oracle"]["passed"]
        key = "both_pass" if left and right else "h_only_pass" if right else "b0_only_pass" if left else "both_fail"
        outcomes[key].append(name)
    return {"run_id": directory.name, "dataset_version": config["dataset_version"],
            "model": config["model_configuration"], "totals": totals,
            "paired_outcomes": outcomes,
            "h_minus_b0_percentage_points": 100 * (totals["H"]["acceptance_rate"] - totals["B0"]["acceptance_rate"]),
            "relative_estimated_cost_reduction": 1 - totals["H"]["estimated_cost_rmb"] / totals["B0"]["estimated_cost_rmb"],
            "note": "Raw frozen-protocol acceptance only; no diagnostic normalization or rescoring."}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("directory")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    summary = analyze(args.directory)
    Path(args.output).write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False))
