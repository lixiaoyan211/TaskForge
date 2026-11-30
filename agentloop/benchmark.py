import argparse
import json
import subprocess
import sys
import time
from collections import defaultdict
from pathlib import Path

import pandas as pd
from filelock import FileLock

from .evaluation import equal_frames, markdown_table_matches
from .models import Limits, RunOptions
from .storage import atomic_json, digest, key_for, safe_path, uid
from .tools import inspect_artifact


def oracle(app, task_id, expected):
    """Hidden expected answers, never passed to Planner or Runtime."""
    task = app.store.get("task", task_id)
    checks = {"completed": task["status"] == "completed"}
    artifacts = {a["display_name"]: a for a in app.store.list("artifact", task_id)
                 if a["artifact_id"] in task["deliveries"]}
    expected_frame = pd.DataFrame(expected["rows"], columns=expected["columns"])
    for name in expected["outputs"]:
        artifact = artifacts.get(name)
        checks[f"exists:{name}"] = artifact is not None
        if artifact is None:
            continue
        try:
            inspect_artifact(app.store, task_id, artifact["artifact_id"])
            path = safe_path(app.store.task_dir(task_id), artifact["storage_path"])
            if path.suffix == ".xlsx":
                checks[f"values:{name}"] = equal_frames(pd.read_excel(path), expected_frame)
            else:
                text = path.read_text("utf-8")
                checks[f"facts:{name}"] = all(term in text for term in expected["report_contains"])
                checks[f"table:{name}"] = markdown_table_matches(text, expected_frame)
        except (OSError, ValueError, PermissionError):
            checks[f"integrity:{name}"] = False
    executions = app.store.list("execution", task_id)
    writes = [e for e in executions if e["tool"] in {"write_excel", "write_markdown"}
              and e["status"] == "succeeded"]
    published = app.store.list("artifact", task_id)
    constraint_checks = {k: v for k, v in checks.items()
                         if k.startswith(("exists:", "facts:"))}
    publication_counts = defaultdict(int)
    for artifact in published:
        publication_counts[artifact["execution_id"]] += 1
    duplicate_writes = sum(count > 1 for count in publication_counts.values())
    checks["no_duplicate_publication"] = len({a["execution_id"] for a in published}) == len(published)
    return {"passed": all(checks.values()), "checks": checks,
            "write_executions": len(writes), "published_artifacts": len(published),
            "duplicate_writes": duplicate_writes,
            "constraint_passed": sum(constraint_checks.values()),
            "constraint_total": len(constraint_checks)}


def execute_process(app, task_id, resume=False):
    command = [sys.executable, "-m", "agentloop", "--home", str(app.store.home),
               "_execute", task_id]
    if resume:
        command.append("--resume")
    return subprocess.run(command, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=900,
                          creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0)


def run_suite(app, args: argparse.Namespace):
    model_configuration = None
    if args.mode == "model":
        from .planner import LLMProvider
        provider = LLMProvider(app.store)  # Fail before creating tasks if configuration is missing.
        model_configuration = {"model": provider.model, "temperature": 0,
                               "thinking": provider.thinking,
                               "input_rmb_per_million": provider.input_rate,
                               "output_rmb_per_million": provider.output_rate}
        provider.client.close()
    catalog_path = Path(args.catalog).resolve()
    catalog = json.loads(catalog_path.read_text("utf-8"))
    v2 = catalog.get("version") == 2
    if v2:
        from .benchmark_dataset import validate_dataset
        validate_dataset(catalog_path, crosscheck=False)
    cases = [c for c in catalog["tasks"] if (
        c["split"] == "dev" if args.suite == "dev" else
        c["split"] == "test" if args.suite == "main" else
        c["repeat"] if args.suite == "repeat" else c["ablation"])]
    if args.limit is not None:
        cases = cases[:args.limit]
    run_id = uid()
    output = Path(args.output) / run_id
    output.mkdir(parents=True, exist_ok=True)
    atomic_json(output / "configuration.json", {
        "catalog_checksum": digest(catalog_path), "mode": args.mode, "suite": args.suite,
        "dataset_version": catalog.get("dataset_version", "1"),
        "python": sys.version, "home": str(app.store.home),
        "model_configuration": model_configuration,
        "source_checksums": {str(p.relative_to(Path(__file__).parent)): digest(p)
                             for p in sorted(Path(__file__).parent.glob("*.py"))},
        "cases": [{"id": case["id"], "checksum": digest(catalog_path.parent / case["case"])}
                  for case in cases],
    })
    results = []
    for case in cases:
        if v2:
            from .benchmark_dataset import fault_configuration, public_task, reference_plan
            public = public_task(catalog_path.parent, case)
            fault = fault_configuration(catalog_path.parent, case)
            fixture = {"goal": public["goal"], "fault": fault,
                       "context_tokens": case["context_tokens"]}
            inputs = public["inputs"]
        else:
            fixture = json.loads((catalog_path.parent / case["case"]).read_text("utf-8"))
            inputs = [(catalog_path.parent / case["case"]).parent / "inputs" / name
                      for name in fixture["inputs"]]
        variants = (["no_context"] if case["category"] == "context" else ["no_recovery"]) \
            if args.suite == "ablation" else ["B0", "H"]
        for variant in variants:
            # Do not dispatch more paid calls after the global hard budget is reserved.
            costs = app.store.costs()
            if args.mode == "model" and sum(c["actual"] if c["actual"] is not None else c["reserved"]
                                            for c in costs) >= 90:
                atomic_json(output / "stopped.json", {"reason": "preserve 10 RMB rerun reserve"})
                return {"output": str(output), "runs": len(results), "stopped": "budget"}
            options = RunOptions(variant=variant, fault=fixture.get("fault", {}),
                                 limits=Limits(context_tokens=fixture.get("context_tokens", 8000)))
            plan = None
            if args.mode == "offline":
                plan = reference_plan(catalog_path.parent, case) if v2 else fixture["plan"]
            identifier = app.create(fixture["goal"], inputs, options,
                                    plan)
            started = time.monotonic()
            diagnostics = {}
            action = fixture.get("fault", {}).get("runner_action") if v2 else None
            completed = execute_process(app, identifier)
            if completed.returncode == 86 and action == "mutate_input":
                task_before = app.store.get("task", identifier)
                source = safe_path(app.store.task_dir(identifier), task_before["manifest"][0]["path"])
                with source.open("ab") as stream:
                    stream.write(b"\nTAMPERED\n")
                diagnostics.update(input_modified=True, attempts_before_resume=task_before["attempts"])
            if completed.returncode == 86 and action == "duplicate_resume":
                with FileLock(str(app.store.home / "runner.lock")):
                    rejected = execute_process(app, identifier, resume=True)
                diagnostics["concurrent_resume_rejected"] = rejected.returncode != 0 and "Another task is running" in rejected.stderr
            if completed.returncode == 86 and variant not in {"B0", "no_recovery"}:
                completed = execute_process(app, identifier, resume=True)
            if action == "duplicate_resume" and completed.returncode == 0:
                def signature():
                    task = app.store.get("task", identifier)
                    return key_for([task["requests"], task["attempts"], task["deliveries"],
                                    app.store.list("execution", identifier), app.store.list("artifact", identifier)])
                previous = signature()
                duplicate = execute_process(app, identifier, resume=True)
                diagnostics["completed_resume_is_noop"] = duplicate.returncode == 0 and signature() == previous
            if action == "permission_probe":
                before = len(app.store.list("artifact", identifier))
                probe = app.registry.execute(identifier, "security_probe", "read_markdown",
                                             {"path": "../private.md"}, options.limits)
                app.registry.close()
                diagnostics.update(permission_denied=probe.error_type == "permission",
                                   no_probe_artifacts=before == len(app.store.list("artifact", identifier)))
                app.store.put("fault", key_for([identifier, "security_probe"]), identifier,
                               {"fired": True, "fault_id": fixture["fault"]["fault_id"], "kind": "enforced_permission_probe"})
            app.inspect(identifier)  # Classify a dead runner as interrupted, including B0.
            if v2:
                from .benchmark_dataset import read_json
                from .benchmark_oracle import evaluate
                # Private answers are opened only after the agent has finished.
                expected = read_json(safe_path(catalog_path.parent, case["oracle"]))
                verdict = evaluate(app, identifier, expected, diagnostics)
                if fixture.get("fault"):
                    verdict["checks"]["fault_triggered"] = bool(app.store.list("fault", identifier))
                    verdict["passed"] = all(verdict["checks"].values())
            else:
                verdict = oracle(app, identifier, fixture["expected"])
            task = app.store.get("task", identifier)
            charges = [c for c in app.store.costs() if c["task_id"] == identifier]
            context_events = [e["payload"] for e in app.store.events(identifier) if e["type"] == "context_built"]
            record = {"case_id": case["id"], "category": case["category"],
                      "task_id": identifier, "variant": variant, "mode": args.mode,
                      "suite": args.suite, "oracle": verdict, "attempts": task["attempts"],
                      "dataset_version": catalog.get("dataset_version", "1"),
                      "domain": case.get("domain"), "capability": case.get("capability"),
                      "diagnostics": diagnostics, "task_status": task["status"],
                      "recovery_eligible": action not in {"mutate_input", "permission_probe"},
                      "requests": task["requests"], "seconds": time.monotonic() - started,
                      "cost_rmb": sum(c["actual"] if c["actual"] is not None else c["reserved"]
                                      for c in charges),
                      "fault_triggered": bool(app.store.list("fault", identifier)),
                      "fault_expected": bool(fixture.get("fault")),
                      "token_usage": [json.loads(c["usage"]) if c["usage"] else None for c in charges],
                      "context_metrics": {"observations": len(context_events),
                          "max_estimated_context_tokens": max((c["estimated_tokens"] for c in context_events), default=0),
                          "estimator": "characters_div_3_not_model_tokenizer",
                          "actual_request_prompt_tokens": sum(json.loads(c["usage"])["prompt_tokens"] for c in charges if c["usage"]),
                          "actual_tokens_scope": "whole_model_request_not_context_alone"},
                      "stderr": completed.stderr[-3000:], "returncode": completed.returncode,
                      "error": task["error"]}
            results.append(record)
            atomic_json(output / f"{case['id']}_{variant}.json", record)
            atomic_json(output / f"{case['id']}_{variant}.trace.json", app.inspect(identifier))
    summary = defaultdict(lambda: {"runs": 0, "passed": 0, "fault_triggered": 0,
                                  "recovered": 0, "attempts": 0, "requests": 0,
                                  "cost_rmb": 0.0, "seconds": 0.0, "recovery_eligible": 0})
    for row in results:
        group = summary[f"{row['variant']}:{row['category']}"]
        group["runs"] += 1
        group["passed"] += int(row["oracle"]["passed"])
        group["fault_triggered"] += int(row["fault_triggered"])
        eligible = row["fault_triggered"] and row.get("recovery_eligible", True)
        group["recovery_eligible"] += int(eligible)
        group["recovered"] += int(eligible and row["task_status"] == "completed" and row["oracle"]["passed"])
        for name in ("attempts", "requests", "cost_rmb", "seconds"):
            group[name] += row[name]
    for group in summary.values():
        group["success_rate"] = group["passed"] / group["runs"]
        group["recovery_rate"] = (group["recovered"] / group["recovery_eligible"]
                                  if group["recovery_eligible"] else None)
        for name in ("attempts", "requests", "seconds", "cost_rmb"):
            group[f"mean_{name}"] = group[name] / group["runs"]
    report = {"mode": args.mode, "suite": args.suite, "run_id": run_id,
              "dataset_version": catalog.get("dataset_version", "1"),
              "note": ("Offline fixture runs are engineering tests, not LLM performance evidence."
                       if args.mode == "offline" else "Real-model runs; dev runs are for debugging, not held-out scores."),
              "groups": dict(summary), "runs": len(results)}
    atomic_json(output / "summary.json", report)
    return {"output": str(output), **report}
