import shutil
from pathlib import Path

import pandas as pd
import pytest

from agentloop.benchmark_dataset import public_task, read_json, validate_dataset
from agentloop.benchmark_oracle import evaluate
from agentloop.storage import atomic_json, digest
from benchmarks.generators.suite import generate


@pytest.fixture(scope="module")
def dataset(tmp_path_factory):
    return generate(tmp_path_factory.mktemp("dataset") / "v2")


def test_v2_diversity_splits_sizes_and_independent_input_crosscheck(dataset):
    result = validate_dataset(dataset / "tasks.json")
    assert (result["cases"], result["dev"], result["test"]) == (30, 6, 24)
    assert result["repeat"] == result["ablation"] == 8
    assert len(result["domains"]) == 5
    assert all(result["sizes"].values())
    catalog = read_json(dataset / "tasks.json")
    ordinary = [e for e in catalog["tasks"] if e["category"] == "ordinary"]
    signatures = {tuple(s["tool"] for s in read_json(dataset / e["reference_plan"])["steps"])
                  for e in ordinary}
    assert len(signatures) >= 9
    # Hand-checked anchors independent of the recipe interpreter.
    assert read_json(dataset / "cases/ordinary_00/oracle.json")["outputs"][0]["row_count"] == 24
    employee = read_json(dataset / "cases/ordinary_04/oracle.json")["outputs"][0]
    assert employee["row_count"] == 24
    assert employee["rows"][0]["salary"] == 0
    assert employee["rows"][0]["department"] == "Unknown"
    assert read_json(dataset / "cases/ordinary_08/oracle.json")["outputs"][0]["row_count"] == 24
    assert read_json(dataset / "cases/ordinary_10/oracle.json")["outputs"][0]["row_count"] == 6
    assert read_json(dataset / "cases/context_02/oracle.json")["outputs"][0]["row_count"] == 16


def test_byte_deterministic_excel_and_no_overwrite(dataset, tmp_path):
    second = generate(tmp_path / "second")
    assert read_json(dataset / "manifest.json") == read_json(second / "manifest.json")
    assert generate(second) == second.resolve()
    source = second / "cases/ordinary_00/inputs/batch0.csv"
    source.write_text("modified\n", encoding="utf-8")
    with pytest.raises(ValueError, match="modified"):
        generate(second)


def test_public_loader_never_reads_or_copies_private_assets(dataset, monkeypatch):
    entry = read_json(dataset / "tasks.json")["tasks"][0]
    original = Path.read_text
    observed = []
    def audited(path, *args, **kwargs):
        observed.append(path.name)
        assert path.name not in {"oracle.json", "reference_plan.json", "fault_config.json"}
        return original(path, *args, **kwargs)
    monkeypatch.setattr(Path, "read_text", audited)
    public = public_task(dataset, entry)
    assert observed == ["task.json"]
    assert set(public) == {"goal", "inputs", "task"}
    assert all(p.parent.name == "inputs" for p in public["inputs"])
    assert all(p.suffix in {".xlsx", ".csv", ".md"} for p in public["inputs"])


def test_corruption_and_stale_file_detection(dataset, tmp_path):
    root = tmp_path / "copy"
    shutil.copytree(dataset, root)
    (root / "cases/ordinary_00/inputs/unexpected.csv").write_text("x\n1\n", encoding="utf-8")
    with pytest.raises(ValueError, match="file set"):
        validate_dataset(root / "tasks.json")
    (root / "cases/ordinary_00/inputs/unexpected.csv").unlink()
    (root / "cases/ordinary_00/inputs/batch0.csv").write_text("x\n2\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Checksum"):
        validate_dataset(root / "tasks.json")


def test_input_crosscheck_rejects_wrong_answer_even_with_updated_checksums(dataset, tmp_path):
    root = tmp_path / "wrong-answer"
    shutil.copytree(dataset, root)
    case_root = root / "cases/ordinary_00"
    oracle = read_json(case_root / "oracle.json")
    oracle["outputs"][0]["rows"][0]["sales"] = 999999
    atomic_json(case_root / "oracle.json", oracle)
    for directory in (case_root, root):
        manifest = read_json(directory / "manifest.json")
        manifest["files"] = {str(p.relative_to(directory)).replace("\\", "/"): digest(p)
                             for p in directory.rglob("*") if p.is_file() and p != directory / "manifest.json"}
        atomic_json(directory / "manifest.json", manifest)
    with pytest.raises(ValueError, match="reread input"):
        validate_dataset(root / "tasks.json")


def test_model_runner_never_supplies_reference_plan(dataset, app, tmp_path, monkeypatch):
    from argparse import Namespace
    from types import SimpleNamespace
    from agentloop.benchmark import run_suite
    captured = []
    original = app.create
    def checked_create(goal, inputs, options=None, fixture_plan=None):
        assert fixture_plan is None
        assert all(path.parent.name == "inputs" for path in inputs)
        captured.append(goal)
        return original(goal, inputs, options, fixture_plan)
    def fake_execution(instance, identifier, resume=False):
        task = instance.store.get("task", identifier)
        task.update(status="failed", error="Test double; no model calls")
        instance.save(task)
        return SimpleNamespace(returncode=1, stderr="")
    monkeypatch.setattr(app, "create", checked_create)
    monkeypatch.setattr("agentloop.benchmark.execute_process", fake_execution)
    monkeypatch.setattr("agentloop.planner.LLMProvider", lambda store: SimpleNamespace(
        model="test", thinking="disabled", input_rate=2, output_rate=8,
        client=SimpleNamespace(close=lambda: None)))
    result = run_suite(app, Namespace(mode="model", suite="dev", limit=1,
        catalog=str(dataset / "tasks.json"), output=str(tmp_path / "results")))
    assert result["runs"] == len(captured) == 2
    assert not app.store.costs()


def test_fault_selector_does_not_hit_the_first_of_three_readers(app, case):
    from agentloop.models import RunOptions
    fault = {"fault_id": "precise", "target_step_id": "read1", "target_tool": "read_table",
             "fault_phase": "transient", "trigger_once": True,
             "argument_match": {"path": "inputs/batch1.xlsx"}}
    tid = app.create(case["goal"], case["paths"], RunOptions(fault=fault), case["plan"])
    task = app.store.get("task", tid)
    task["plan"] = case["plan"]
    app.save(task)
    app.registry._fault(tid, "read0", "transient")
    assert not app.store.list("fault", tid)
    with pytest.raises(TimeoutError):
        app.registry._fault(tid, "read1", "transient")
    app.registry._fault(tid, "read1", "transient")
    assert len(app.store.list("fault", tid)) == 1


@pytest.mark.parametrize("defect", [None, "wrong_value", "wrong_sheet", "wrong_order", "missing_row", "duplicate_row", "numeric_text"])
def test_oracle_rejects_parseable_wrong_excel(dataset, app, defect):
    from agentloop.models import Artifact
    entry = read_json(dataset / "tasks.json")["tasks"][0]
    public = public_task(dataset, entry)
    tid = app.create(public["goal"], public["inputs"])
    oracle = read_json(dataset / entry["oracle"])
    output = oracle["outputs"][0]
    frame = pd.DataFrame(output["rows"], columns=output["columns"])
    if defect == "wrong_value":
        frame.loc[0, "sales"] = 999999
    elif defect == "wrong_order":
        frame = frame[list(reversed(frame.columns))]
    elif defect == "missing_row":
        frame = frame.iloc[:-1]
    elif defect == "duplicate_row":
        frame.iloc[1] = frame.iloc[0]
    elif defect == "numeric_text":
        frame["sales"] = frame["sales"].map(str)
    path = app.store.task_dir(tid) / "artifacts/result.xlsx"
    frame.to_excel(path, index=False, sheet_name="Wrong" if defect == "wrong_sheet" else output["sheet"])
    artifact = Artifact(artifact_id="result", task_id=tid, storage_path="artifacts/result.xlsx",
                        display_name=output["name"], checksum=digest(path), execution_id="writer", verified=True)
    app.store.put("artifact", "result", tid, artifact.model_dump())
    task = app.store.get("task", tid)
    task.update(status="completed", deliveries=["result"])
    app.save(task)
    verdict = evaluate(app, tid, oracle)
    assert verdict["passed"] == (defect is None)


def test_validation_rejects_oracle_in_public_task(dataset, tmp_path):
    root = tmp_path / "public"
    root.mkdir()
    atomic_json(root / "task.json", {"task_id": "x", "dataset_version": "2", "instruction": "go",
                                     "input_files": [], "constraints": {"expected": "SECRET"}})
    with pytest.raises(ValueError, match="Private"):
        public_task(root, {"id": "x", "case": "task.json"})


@pytest.mark.parametrize("variant", ["B0", "H"])
def test_equivalent_bound_references_work_for_both_variants(app, case, monkeypatch, variant):
    from agentloop.models import RunOptions
    from agentloop.planner import FixturePlanner
    def symbolic_binding(self, task, step, arguments, context):
        return step.arguments if step.tool == "merge_datasets" else arguments
    monkeypatch.setattr(FixturePlanner, "bind", symbolic_binding)
    tid = app.create(case["goal"], case["paths"], RunOptions(variant=variant), case["plan"])
    task = app.run(tid)
    assert task["status"] == "completed"
    assert task["repairs"] == 0
    assert task["attempts"] == 7
