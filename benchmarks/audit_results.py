"""Audit all 72 V2.0.1 records against frozen configurations and published tables."""
import argparse
import json
from pathlib import Path

from agentloop.storage import digest
from benchmarks.analyze_main import analyze
from benchmarks.experiment_records import RUNS, equivalent, groups, load_run, read


def prompt_tokens(rows):
    return sum(u["prompt_tokens"] for r in rows for u in r["token_usage"] if u is not None)


def repeat_result(main, repeated):
    pairs = []
    for case in sorted({r["case_id"] for r in repeated}):
        pair = {"case_id": case}
        for variant in ("B0", "H"):
            old = next(r for r in main if (r["case_id"], r["variant"]) == (case, variant))
            new = next(r for r in repeated if (r["case_id"], r["variant"]) == (case, variant))
            pair[variant] = {"main_passed": old["oracle"]["passed"], "repeat_passed": new["oracle"]["passed"],
                             "changed": old["oracle"]["passed"] != new["oracle"]["passed"]}
        pairs.append(pair)
    totals = {}
    for variant in ("B0", "H"):
        rows = [r for r in repeated if r["variant"] == variant]
        totals[variant] = {"cases": len(rows), "repeat_accepted": sum(r["oracle"]["passed"] for r in rows),
            "main_subset_accepted": sum(p[variant]["main_passed"] for p in pairs),
            "acceptance_flips": sum(p[variant]["changed"] for p in pairs),
            "runtime_completed": sum(r["task_status"] == "completed" for r in rows),
            "accepted_safe_rejections": sum(r["oracle"]["passed"] and r["oracle"]["expected_outcome"] == "safe_rejection" for r in rows),
            "requests": sum(r["requests"] for r in rows), "prompt_tokens": prompt_tokens(rows),
            "estimated_cost_rmb": sum(r["cost_rmb"] for r in rows),
            "mean_seconds": sum(r["seconds"] for r in rows) / len(rows)}
    return {"dataset_version": "2.0.1", "main_run": RUNS["main"], "repeat_run": RUNS["repeat"],
            "configuration_matches": True, "pairs": pairs, "totals": totals}


def ablation_result(main, repeated, ablated):
    pairs, comparisons = [], {}
    for row in ablated:
        full = next(r for r in main if r["case_id"] == row["case_id"] and r["variant"] == "H")
        pairs.append({"case_id": row["case_id"], "variant": row["variant"],
            "full_h_accepted": full["oracle"]["passed"], "ablated_accepted": row["oracle"]["passed"],
            "fault_triggered": row["fault_triggered"],
            "failed_checks": sorted(k for k, v in row["oracle"]["checks"].items() if not v)})
    for variant in ("no_context", "no_recovery"):
        rows = [r for r in ablated if r["variant"] == variant]
        full = [r for r in main if r["variant"] == "H" and r["case_id"] in {x["case_id"] for x in rows}]
        comparisons[variant] = {"cases": len(rows), "ablated_accepted": sum(r["oracle"]["passed"] for r in rows),
            "full_h_accepted": sum(r["oracle"]["passed"] for r in full),
            "faults_triggered": sum(r["fault_triggered"] for r in rows),
            "ablated_cost_rmb": sum(r["cost_rmb"] for r in rows), "full_h_cost_rmb": sum(r["cost_rmb"] for r in full),
            "ablated_prompt_tokens": prompt_tokens(rows), "full_h_prompt_tokens": prompt_tokens(full)}
    costs = {name: sum(r["cost_rmb"] for r in rows) for name, rows in
             (("main", main), ("repeat", repeated), ("ablation", ablated))}
    return {"dataset_version": "2.0.1", "configuration_matches": True, "run_ids": RUNS,
            "groups": comparisons, "pairs": pairs, "formal_total_runs": len(main + repeated + ablated),
            "formal_costs_rmb": costs, "formal_total_estimated_cost_rmb": sum(costs.values())}


def metrics_markdown(main, repeat, ablation, category_groups):
    b, h = main["totals"]["B0"], main["totals"]["H"]
    rb, rh = repeat["totals"]["B0"], repeat["totals"]["H"]
    c, r = ablation["groups"]["no_context"], ablation["groups"]["no_recovery"]
    categories = "".join(f"| 主轮{label}验收 | {category_groups['B0:'+category]['passed']}/{category_groups['B0:'+category]['runs']} | "
                         f"{category_groups['H:'+category]['passed']}/{category_groups['H:'+category]['runs']} |\n"
                         for category, label in (("ordinary", "普通任务"), ("context", "上下文任务"), ("recovery", "恢复 / 安全任务")))
    return ("<!-- audited-v201:start -->\n"
        "| 经原始记录核对的指标 | B0 / 消融 | H / 完整 H |\n|---|---:|---:|\n"
        f"| V2.0.1 主轮验收 | {b['accepted']}/{b['cases']} | {h['accepted']}/{h['cases']} |\n"
        + categories +
        f"| 可继续完成的故障恢复 | {b['recovered_and_accepted']}/{b['recovery_eligible']} | {h['recovered_and_accepted']}/{h['recovery_eligible']} |\n"
        f"| 主轮模型请求 | {b['requests']} | {h['requests']} |\n"
        f"| 主轮工具尝试 | {b['tool_attempts']} | {h['tool_attempts']} |\n"
        f"| 主轮完整请求输入 tokens | {b['prompt_tokens']:,} | {h['prompt_tokens']:,} |\n"
        f"| 主轮完整请求输出 tokens | {b['completion_tokens']:,} | {h['completion_tokens']:,} |\n"
        f"| 主轮估算费用（元） | {b['estimated_cost_rmb']:.6f} | {h['estimated_cost_rmb']:.6f} |\n"
        f"| 主轮平均端到端耗时（秒） | {b['mean_seconds']:.2f} | {h['mean_seconds']:.2f} |\n"
        f"| 重复子集验收 | {rb['repeat_accepted']}/{rb['cases']} | {rh['repeat_accepted']}/{rh['cases']} |\n"
        f"| 重复估算费用（元） | {rb['estimated_cost_rmb']:.6f} | {rh['estimated_cost_rmb']:.6f} |\n"
        f"| Context 同题消融 | {c['ablated_accepted']}/{c['cases']} | {c['full_h_accepted']}/{c['cases']} |\n"
        f"| Context 完整请求输入 tokens | {c['ablated_prompt_tokens']:,} | {c['full_h_prompt_tokens']:,} |\n"
        f"| Recovery 同题消融 | {r['ablated_accepted']}/{r['cases']} | {r['full_h_accepted']}/{r['cases']} |\n\n"
        f"正式运行合计 {ablation['formal_total_runs']} 次，保守估算费用 {ablation['formal_total_estimated_cost_rmb']:.6f} 元。\n"
        "<!-- audited-v201:end -->")


def audit(root="benchmarks/results", docs="docs", catalog="benchmarks/v2/tasks.json", check_report=True):
    docs, catalog = Path(docs), Path(catalog)
    index = read(catalog)
    freeze = read("benchmarks/freezes/v2.0.1-dev-d9179eae.json")
    errors, stages, configs, all_rows = [], {}, {}, {}
    def check(condition, message):
        if not condition:
            errors.append(message)
    for suite, count in (("main", 48), ("repeat", 16), ("ablation", 8)):
        directory, config, rows = load_run(root, RUNS[suite])
        configs[suite], all_rows[suite] = config, rows
        check(config["mode"] == "model" and config["suite"] == suite and config["dataset_version"] == "2.0.1", f"{suite}: configuration metadata")
        environment = freeze["model_environment"]
        check(config["model_configuration"] == {"model": environment["DEEPSEEK_MODEL"],
            "thinking": environment["DEEPSEEK_THINKING"], "temperature": freeze["model_parameters"]["temperature"],
            "input_rmb_per_million": environment["INPUT_RMB_PER_MILLION"],
            "output_rmb_per_million": environment["OUTPUT_RMB_PER_MILLION"]}, f"{suite}: frozen model parameters")
        check(len(rows) == count, f"{suite}: record count")
        check(all(r["mode"] == "model" and r["suite"] == suite and r["dataset_version"] == "2.0.1" for r in rows), f"{suite}: mode/version/suite")
        cases = [e for e in index["tasks"] if e["split"] == "test"] if suite == "main" else [e for e in index["tasks"] if e[suite if suite == "ablation" else "repeat"]]
        expected_pairs = {(e["id"], v) for e in cases for v in
            (["no_context" if e["category"] == "context" else "no_recovery"] if suite == "ablation" else ["B0", "H"])}
        check(len({(r["case_id"], r["variant"]) for r in rows}) == len(rows) and
              {(r["case_id"], r["variant"]) for r in rows} == expected_pairs, f"{suite}: preselected case/variant coverage")
        check(config["catalog_checksum"] == digest(catalog) == freeze["files"][catalog.as_posix()], f"{suite}: catalog checksum")
        check(config["cases"] == [{"id": e["id"], "checksum": digest(catalog.parent / e["case"])} for e in cases], f"{suite}: input task selection/checksums")
        check(config["source_checksums"] == {p.removeprefix("agentloop/"): sha for p, sha in freeze["files"].items() if p.startswith("agentloop/")}, f"{suite}: frozen execution source checksums")
        check(equivalent(groups(rows), read(directory / "summary.json")["groups"]), f"{suite}: raw summary groups")
        for row in rows:
            trace = read(directory / f"{row['case_id']}_{row['variant']}.trace.json")
            entry = next(e for e in cases if e["id"] == row["case_id"])
            check(trace["task"]["options"]["variant"] == row["variant"] and
                trace["task"]["options"]["limits"]["context_tokens"] == entry["context_tokens"], f"{suite}/{row['case_id']}: variant/context budget")
            expected_fault = bool(entry.get("fault_config"))
            check(row["fault_expected"] == expected_fault, f"{suite}/{row['case_id']}: declared fault coverage")
            if expected_fault:
                fault = read(catalog.parent / entry["fault_config"])
                evidence = (row["diagnostics"].get("permission_denied") and row["diagnostics"].get("no_probe_artifacts")) \
                    if fault.get("runner_action") == "permission_probe" else any(e["type"] == "fault_injected" for e in trace["events"])
                check(bool(evidence) == row["fault_triggered"], f"{suite}/{row['case_id']}: actual fault evidence")
            check(trace["task"]["id"] == row["task_id"] and all(trace["task"][key] == row[field]
                for key, field in (("status", "task_status"), ("attempts", "attempts"), ("requests", "requests"))), f"{suite}/{row['case_id']}/{row['variant']}: trace facts")
            check(row["oracle"]["passed"] == all(row["oracle"]["checks"].values()), f"{suite}: verdict/check consistency")
            check(not row["fault_expected"] or row["fault_triggered"], f"{suite}/{row['case_id']}: expected fault not triggered")
            usage = row["token_usage"]
            if all(u is not None for u in usage):
                rates = config["model_configuration"]
                cost = sum((u["prompt_tokens"] * rates["input_rmb_per_million"] + u["completion_tokens"] * rates["output_rmb_per_million"]) / 1e6 for u in usage)
                check(equivalent(cost, row["cost_rmb"]), f"{suite}/{row['case_id']}: token/cost accounting")
        stages[suite] = {"records": len(rows), "expected_faults": sum(r["fault_expected"] for r in rows),
            "triggered_faults": sum(r["fault_triggered"] for r in rows), "groups": groups(rows)}
    for config in configs.values():
        for field in ("model_configuration", "source_checksums", "catalog_checksum", "dataset_version"):
            check(config[field] == configs["main"][field], "Cross-stage configuration mismatch: " + field)
    main = analyze(Path(root) / RUNS["main"])
    repeated = repeat_result(all_rows["main"], all_rows["repeat"])
    ablated = ablation_result(all_rows["main"], all_rows["repeat"], all_rows["ablation"])
    for name, actual in (("main", main), ("repeat", repeated), ("ablation", ablated)):
        check(equivalent(actual, read(docs / f"{name}_v2_results.json")), f"Published {name} JSON differs from raw records")
    block = metrics_markdown(main, repeated, ablated, groups(all_rows["main"]))
    if check_report:
        check(block in (docs / "experiment_report_v2.md").read_text("utf-8"), "Canonical report audited metrics table differs")
    protected = {p.as_posix(): digest(p) for suite in RUNS for p in sorted((Path(root) / RUNS[suite]).rglob("*")) if p.is_file()}
    return {"passed": not errors, "errors": errors, "dataset_version": "2.0.1", "run_ids": RUNS,
        "stages": stages, "model_configuration": configs["main"]["model_configuration"],
        "main": main, "repeat": repeated, "ablation": ablated, "report_metrics_markdown": block,
        "raw_file_sha256": protected,
        "scope": "Raw records, traces, preselection, summaries, published JSON, canonical metrics table, fault coverage, token-derived costs. No rescoring."}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", default="benchmarks/results")
    parser.add_argument("--docs", default="docs")
    parser.add_argument("--output", default="docs/evaluation_audit_v201.json")
    args = parser.parse_args()
    report = audit(args.results, args.docs)
    Path(args.output).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"passed": report["passed"], "errors": report["errors"], "output": args.output}))
    raise SystemExit(0 if report["passed"] else 1)
