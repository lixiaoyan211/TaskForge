import json
import shutil
from pathlib import Path

import pytest

from benchmarks.audit_results import audit
from benchmarks.experiment_records import RUNS
from benchmarks.rescore_v202 import rescore


ROOT = Path(__file__).resolve().parents[1]
HAS_RECORDS = (ROOT / "benchmarks/results" / RUNS["main"] / "summary.json").is_file()
pytestmark = pytest.mark.skipif(not HAS_RECORDS, reason="Historical experiment records are optional local assets")


@pytest.mark.parametrize("defect", ["summary", "cost", "fault_evidence", "model", "report"])
def test_audit_detects_raw_record_configuration_or_summary_mismatch(tmp_path, defect):
    results, docs = tmp_path / "results", tmp_path / "docs"
    docs.mkdir()
    for run in RUNS.values():
        shutil.copytree(ROOT / "benchmarks/results" / run, results / run)
    for name in ("main_v2_results.json", "repeat_v2_results.json", "ablation_v2_results.json", "experiment_report_v2.md"):
        shutil.copyfile(ROOT / "docs" / name, docs / name)
    if defect == "report":
        path = docs / "experiment_report_v2.md"
        text = path.read_text("utf-8")
        path.write_text(text.replace("| V2.0.1 主轮验收 | 13/24 | 20/24 |",
                                     "| V2.0.1 主轮验收 | 24/24 | 24/24 |"), encoding="utf-8")
        report = audit(results, docs)
        assert not report["passed"] and "Canonical report audited metrics table differs" in report["errors"]
        return
    if defect == "summary":
        path = results / RUNS["main"] / "summary.json"
        value = json.loads(path.read_text("utf-8"))
        value["groups"]["H:ordinary"]["passed"] = 999
    elif defect == "cost":
        path = results / RUNS["main"] / "ordinary_06_H.json"
        value = json.loads(path.read_text("utf-8"))
        value["cost_rmb"] += 1
    elif defect == "fault_evidence":
        path = results / RUNS["main"] / "recovery_01_H.trace.json"
        value = json.loads(path.read_text("utf-8"))
        value["events"] = [e for e in value["events"] if e["type"] != "fault_injected"]
    else:
        path = results / RUNS["main"] / "configuration.json"
        value = json.loads(path.read_text("utf-8"))
        value["model_configuration"]["model"] = "unrecorded-model"
    path.write_text(json.dumps(value), encoding="utf-8")
    report = audit(results, docs)
    assert not report["passed"] and report["errors"]


def test_rescore_refuses_missing_historical_artifacts_and_preserves_source(tmp_path):
    target = tmp_path / "no-report"
    with pytest.raises(ValueError, match="Historical verdict cannot be reproduced"):
        rescore(output=target, home=tmp_path / "missing-home")
    assert not target.exists()
