"""Re-evaluate saved artifacts under V2.0.2, explicitly as post-hoc seen-data evidence."""
import argparse
import json
from pathlib import Path
from types import SimpleNamespace

from agentloop.benchmark_dataset import validate_dataset
from agentloop.benchmark_oracle import evaluate
from agentloop.storage import digest
from benchmarks.experiment_records import RUNS, TraceStore, equivalent, groups, load_run, read


def rescore(results="benchmarks/results", catalog="benchmarks/v2_0_2/tasks.json",
            legacy_catalog="benchmarks/v2/tasks.json", output="benchmarks/rescores/v2.0.2-historical", home=None):
    catalog, legacy_catalog, output = Path(catalog).resolve(), Path(legacy_catalog).resolve(), Path(output).resolve()
    if output.exists():
        raise ValueError("Rescore output already exists; preserve it and choose another output directory")
    if Path(results).resolve() == output or Path(results).resolve() in output.parents:
        raise ValueError("Rescores must be stored outside historical run directories")
    validate_dataset(catalog)
    entries = {e["id"]: e for e in read(catalog)["tasks"]}
    previous = {e["id"]: e for e in read(legacy_catalog)["tasks"]}
    sources = {p.as_posix(): digest(p) for run_id in RUNS.values()
               for p in (Path(results) / run_id).rglob("*") if p.is_file()}
    all_records, stages, changes = [], {}, []
    # Evaluate everything before creating output; never emit a partial success report.
    for suite, run_id in RUNS.items():
        directory, configuration, rows = load_run(results, run_id)
        revised = []
        for row in rows:
            trace_path = directory / f"{row['case_id']}_{row['variant']}.trace.json"
            trace = read(trace_path)
            app = SimpleNamespace(store=TraceStore(trace, home or configuration["home"]))
            old_oracle = read(legacy_catalog.parent / previous[row["case_id"]]["oracle"])
            new_oracle_path = catalog.parent / entries[row["case_id"]]["oracle"]
            new_oracle = read(new_oracle_path)
            original_verdict = evaluate(app, row["task_id"], old_oracle, row["diagnostics"])
            verdict = evaluate(app, row["task_id"], new_oracle, row["diagnostics"])
            for item in (original_verdict, verdict):
                if row["fault_expected"]:
                    item["checks"]["fault_triggered"] = row["fault_triggered"]
                    item["passed"] = all(item["checks"].values())
            if not equivalent(original_verdict, row["oracle"]):
                raise ValueError(f"Historical verdict cannot be reproduced from current artifacts: {suite}/{row['case_id']}/{row['variant']}")
            artifact_checksums = {a["artifact_id"]: a["checksum"] for a in trace["artifacts"]
                                  if a["artifact_id"] in trace["task"]["deliveries"]}
            record = row | {"mode": "artifact_rescore", "source_mode": row["mode"],
                "source_dataset_version": row["dataset_version"], "dataset_version": "2.0.2",
                "source_run_id": run_id, "evidence_type": "post_hoc_seen_artifacts_not_unseen_test",
                "original_oracle": row["oracle"], "oracle": verdict,
                "source_record_sha256": digest(directory / f"{row['case_id']}_{row['variant']}.json"),
                "source_trace_sha256": digest(trace_path), "oracle_sha256": digest(new_oracle_path),
                "delivered_artifact_checksums": artifact_checksums,
                "resource_metrics_scope": "original execution only; not new calls, tokens, seconds or cost"}
            revised.append(record)
            if verdict["passed"] != row["oracle"]["passed"]:
                changes.append({"suite": suite, "case_id": row["case_id"], "variant": row["variant"],
                    "source_task_id": row["task_id"], "before": row["oracle"]["passed"], "after": verdict["passed"],
                    "previous_failures": [k for k, v in row["oracle"]["checks"].items() if not v],
                    "remaining_failures": [k for k, v in verdict["checks"].items() if not v]})
        stages[suite] = {"source_run_id": run_id, "records": len(revised), "groups": groups(revised)}
        all_records.extend(revised)
    if not all(digest(Path(p)) == sha for p, sha in sources.items()):
        raise ValueError("Historical source files changed during rescoring")
    output.mkdir(parents=True)
    for record in all_records:
        target = output / record["suite"] / f"{record['case_id']}_{record['variant']}.json"
        target.parent.mkdir(exist_ok=True)
        target.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    summary = {"dataset_version": "2.0.2", "source_dataset_version": "2.0.1",
        "evidence_type": "post_hoc_seen_artifacts_not_unseen_test", "new_model_calls": 0, "new_model_cost_rmb": 0,
        "previously_diagnosed_cases": read(catalog.parent / "release.json")["previously_diagnosed_cases"],
        "all_source_cases_previously_executed": True, "stages": stages, "changed_verdicts": changes,
        "records": len(all_records), "catalog_sha256": digest(catalog),
        "evaluator_source_sha256": {p.name: digest(p) for p in Path("agentloop").glob("benchmark*.py")},
        "source_file_sha256": sources,
        "note": "Original V2.0.1 results retained. Revised scores re-evaluate all 72 saved executions; no new model experiment or unseen-test claim."}
    (output / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    manifest = {p.relative_to(output).as_posix(): digest(p) for p in output.rglob("*.json")}
    (output / "manifest.json").write_text(json.dumps({"files": manifest}, indent=2) + "\n", encoding="utf-8")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", default="benchmarks/results")
    parser.add_argument("--catalog", default="benchmarks/v2_0_2/tasks.json")
    parser.add_argument("--output", default="benchmarks/rescores/v2.0.2-historical")
    parser.add_argument("--home", help="Read saved workspace artifacts from a relocated home")
    args = parser.parse_args()
    report = rescore(args.results, args.catalog, output=args.output, home=args.home)
    print(json.dumps({"records": report["records"], "changes": report["changed_verdicts"], "output": args.output}))
