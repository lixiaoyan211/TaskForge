import copy
from datetime import date, datetime, timezone
from pathlib import Path

import pandas as pd
import pytest

from agentloop.benchmark_dataset import public_task, read_json, validate_dataset, validate_date_contract
from agentloop.benchmark_dates import calendar_date
from agentloop.benchmark_oracle import evaluate
from agentloop.models import Artifact
from agentloop.storage import digest
from benchmarks.experiment_records import equivalent, groups
from benchmarks.release_v202 import release


ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "benchmarks/v2_0_2/tasks.json"


@pytest.mark.parametrize("value", ["2026-01-01", date(2026, 1, 1), datetime(2026, 1, 1),
    pd.Timestamp("2026-01-01"), "2026-01-01T00:00:00", "2026-01-01 00:00:00.000"])
def test_calendar_date_equivalent_representations(value):
    assert calendar_date(value) == "2026-01-01"


@pytest.mark.parametrize("value", ["2026-02-29", "01/02/2026", "20260101", 46023, True,
    None, pd.NaT, float("nan"), "2026-01-01T01:00:00", datetime(2026, 1, 1, 1),
    datetime(2026, 1, 1, tzinfo=timezone.utc), "2026-01-01T00:00:00Z"])
def test_calendar_date_rejects_guessing_or_lossy_normalization(value):
    with pytest.raises((ValueError, TypeError)):
        calendar_date(value)


def publish(app, task, expected, frame):
    identifier = app.create(task["goal"], task["inputs"])
    path = app.store.task_dir(identifier) / "artifacts/result.xlsx"
    frame.to_excel(path, index=False, sheet_name=expected["sheet"])
    artifact = Artifact(artifact_id="result", task_id=identifier, storage_path="artifacts/result.xlsx",
        display_name=expected["name"], checksum=digest(path), execution_id="writer", verified=True)
    app.store.put("artifact", "result", identifier, artifact.model_dump())
    record = app.store.get("task", identifier)
    record.update(status="completed", deliveries=["result"])
    app.save(record)
    return identifier


@pytest.mark.parametrize("case_id", ["ordinary_06", "context_03", "context_07"])
@pytest.mark.parametrize("native", [False, True])
def test_date_contract_fix_is_versioned_and_does_not_rescore_v201(app, case_id, native):
    entry = next(e for e in read_json(CATALOG)["tasks"] if e["id"] == case_id)
    task = public_task(CATALOG.parent, entry)
    oracle = read_json(CATALOG.parent / entry["oracle"])
    expected = oracle["outputs"][0]
    frame = pd.DataFrame(expected["rows"], columns=expected["columns"])
    if native:
        frame["date"] = pd.to_datetime(frame["date"])
    identifier = publish(app, task, expected, frame)
    legacy = read_json(ROOT / "benchmarks/v2" / entry["oracle"])
    assert evaluate(app, identifier, legacy)["passed"] is (not native)
    verdict = evaluate(app, identifier, oracle)
    assert verdict["passed"] and verdict["evaluation_version"] == "2.0.2"
    assert verdict["checks"][f"date_values:{expected['name']}:date"]
    assert not any(k.startswith("date_type:") for k in verdict["checks"])


@pytest.mark.parametrize("defect", ["wrong_date", "wrong_value", "missing_row", "duplicate_row", "numeric_text", "nonmidnight"])
def test_date_semantics_does_not_hide_business_or_storage_errors(app, defect):
    entry = next(e for e in read_json(CATALOG)["tasks"] if e["id"] == "ordinary_06")
    oracle = read_json(CATALOG.parent / entry["oracle"])
    expected = oracle["outputs"][0]
    frame = pd.DataFrame(expected["rows"], columns=expected["columns"])
    frame["date"] = pd.to_datetime(frame["date"])
    if defect == "wrong_date":
        frame.loc[0, "date"] = pd.Timestamp("2026-04-01")
    elif defect == "nonmidnight":
        frame.loc[0, "date"] = pd.Timestamp("2026-01-01 12:00:00")
    elif defect == "wrong_value":
        frame.loc[0, "sales"] = 999999
    elif defect == "missing_row":
        frame = frame.iloc[:-1]
    elif defect == "duplicate_row":
        frame.iloc[1] = frame.iloc[0]
    elif defect == "numeric_text":
        frame["sales"] = frame["sales"].map(str)
    identifier = publish(app, public_task(CATALOG.parent, entry), expected, frame)
    assert not evaluate(app, identifier, oracle)["passed"]


@pytest.mark.parametrize("required,native,passes", [("text", False, True), ("text", True, False),
    ("native_date", False, False), ("native_date", True, True)])
def test_explicit_date_storage_is_separate_from_correct_date_values(app, required, native, passes):
    entry = next(e for e in read_json(CATALOG)["tasks"] if e["id"] == "ordinary_06")
    task = public_task(CATALOG.parent, entry)
    oracle = read_json(CATALOG.parent / entry["oracle"])
    expected = oracle["outputs"][0]
    expected["date_storage_types"] = {"date": required}
    # A hidden type requirement is rejected until the public task explicitly agrees.
    with pytest.raises(ValueError, match="Public date"):
        validate_date_contract(task["task"], oracle)
    task["task"]["constraints"]["date_columns"][expected["name"]]["date"]["storage_type"] = required
    validate_date_contract(task["task"], oracle)
    frame = pd.DataFrame(expected["rows"], columns=expected["columns"])
    if native:
        frame["date"] = pd.to_datetime(frame["date"])
    identifier = publish(app, task, expected, frame)
    verdict = evaluate(app, identifier, oracle)
    assert verdict["checks"][f"date_values:{expected['name']}:date"]
    assert verdict["checks"][f"values:{expected['name']}"]
    assert verdict["checks"][f"date_type:{expected['name']}:date"] is passes
    assert verdict["passed"] is passes


def test_v202_release_is_reproducible_and_keeps_inputs_recipes_answers_and_old_files(tmp_path):
    source = ROOT / "benchmarks/v2"
    before = {p.relative_to(source): digest(p) for p in source.rglob("*") if p.is_file()}
    target = release(source, tmp_path / "v202")
    assert read_json(target / "manifest.json") == read_json(CATALOG.parent / "manifest.json")
    assert release(source, target) == target.resolve()
    assert validate_dataset(target / "tasks.json")["dataset_version"] == "2.0.2"
    for entry in read_json(CATALOG)["tasks"]:
        old, new = read_json(source / entry["oracle"]), read_json(target / entry["oracle"])
        assert old["recipe"] == new["recipe"]
        assert [x["rows"] for x in old["outputs"]] == [x["rows"] for x in new["outputs"]]
        assert digest(source / entry["reference_plan"]) == digest(target / entry["reference_plan"])
    for path, checksum in before.items():
        assert digest(source / path) == checksum
        if "inputs" in path.parts:
            assert digest(target / path) == checksum
    with pytest.raises(ValueError, match="outside"):
        release(source, source)


def test_summary_recomputation_counts_recovery_with_correct_denominator():
    row = {"variant": "H", "category": "recovery", "oracle": {"passed": True},
        "task_status": "failed", "fault_triggered": True, "recovery_eligible": False,
        "attempts": 2, "requests": 1, "cost_rmb": 0.02, "seconds": 3}
    rows = [row, row | {"task_status": "completed", "recovery_eligible": True}]
    summary = groups(rows)["H:recovery"]
    assert summary["passed"] == 2 and summary["recovered"] == summary["recovery_eligible"] == 1
    assert summary["recovery_rate"] == 1
    changed = copy.deepcopy(summary)
    changed["recovery_eligible"] = 2
    assert not equivalent(summary, changed)
