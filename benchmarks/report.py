"""Rebuild a human-readable report from existing raw records; never creates scores."""
import argparse
import json
from collections import defaultdict
from pathlib import Path


def report(paths):
    rows = []
    for path in paths:
        for file in Path(path).glob("*.json"):
            value = json.loads(file.read_text("utf-8"))
            if "oracle" in value and "case_id" in value:
                rows.append(value)
    lines = ["# Benchmark 运行记录", "", "以下指标仅来自指定目录的原始运行记录。",
             "offline 是确定性 fixture 工程验证，不能代表真实模型能力或收益。", "",
             "| 数据版本 | 模式 | 实验 | 组别 | 类型 | 验收通过/运行 | 恢复成功/适用故障 | 平均工具尝试 | 费用（元） |",
             "|---|---|---|---|---|---:|---:|---:|---:|"]
    groups = defaultdict(list)
    for row in rows:
        groups[(str(row.get("dataset_version", "1")), row["mode"], row["suite"], row["variant"], row["category"])].append(row)
    for key, records in sorted(groups.items()):
        passed = sum(r["oracle"]["passed"] for r in records)
        eligible = [r for r in records if r["fault_triggered"] and r.get("recovery_eligible", True)]
        fired = len(eligible)
        recovered = sum(r["oracle"]["passed"] and r.get("task_status", "completed") == "completed" for r in eligible)
        attempts = sum(r["attempts"] for r in records) / len(records)
        cost = sum(r["cost_rmb"] for r in records)
        lines.append("| " + " | ".join(key) +
                     f" | {passed}/{len(records)} | {recovered}/{fired} | {attempts:.2f} | {cost:.6f} |")
    lines += ["", "## 失败记录", ""]
    failures = [r for r in rows if not r["oracle"]["passed"]]
    for row in failures:
        failed = [k for k, value in row["oracle"]["checks"].items() if not value]
        lines.append(f"- {row['case_id']} / {row['variant']} / {row['suite']}: "
                     f"{row['error'] or ('进程退出 ' + str(row['returncode']))}; {', '.join(failed)}")
    if not failures:
        lines.append("无失败记录。")
    lines += ["", "## 解释边界", "",
              "- B0/no_recovery 在故障任务上的失败可能是关闭恢复机制的预期结果，不应隐藏。",
              "- 上下文 fixture 使用固定计划，不包含模型推理，不能据此宣称 Context Manager 提升成功率。",
              "- 任务模板相关性较高；未进行统计显著性推断。",
              "- 真实模型 API 未运行时，没有真实模型成功率、token 成本或收益结论。", "",
              "原始目录：", *[f"- `{Path(p).as_posix()}`" for p in paths], ""]
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("paths", nargs="+")
    parser.add_argument("--output", default="docs/benchmark_report.md")
    args = parser.parse_args()
    Path(args.output).write_text(report(args.paths), encoding="utf-8")
    print(args.output)
