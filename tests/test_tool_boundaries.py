import os

import pandas as pd
import pytest

from agentloop.datasets import stage_dataset
from agentloop.models import Limits, RunOptions
from agentloop.storage import safe_path


def seed(app, case):
    identifier = app.create(case["goal"], case["paths"], fixture_plan=case["plan"])
    ref, files = stage_dataset(app.store, identifier, "seed", pd.DataFrame({"x": [1, 2]}), [], 100)
    app.registry.publish(identifier, {"files": files})
    app.store.put("dataset", ref["dataset_id"], identifier, ref)
    return identifier, ref["dataset_id"]


def test_changed_arguments_do_not_overwrite_same_display_name(app, case):
    identifier, dataset_id = seed(app, case)
    args = {"dataset_id": dataset_id, "name": "report.md", "title": "First"}
    first = app.registry.execute(identifier, "write", "write_markdown", args, Limits())
    reused = app.registry.execute(identifier, "write", "write_markdown", args, Limits())
    changed = app.registry.execute(identifier, "write", "write_markdown",
                                   args | {"title": "Second"}, Limits())
    assert first.success and changed.success
    assert first.data["artifact_id"] == reused.data["artifact_id"]
    assert first.data["artifact_id"] != changed.data["artifact_id"]
    artifacts = app.store.list("artifact", identifier)
    assert len(artifacts) == 2
    texts = [safe_path(app.store.task_dir(identifier), a["storage_path"]).read_text("utf-8")
             for a in artifacts]
    assert texts[0].startswith("# First") and texts[1].startswith("# Second")


def test_permission_errors_are_not_transient(app, case):
    identifier, dataset_id = seed(app, case)
    result = app.registry.execute(identifier, "unsafe", "write_excel",
                                  {"dataset_id": dataset_id, "name": "../bad.xlsx"}, Limits())
    assert not result.success
    assert result.error_type == "permission"


def test_cross_task_dataset_is_denied(app, case):
    first, dataset_id = seed(app, case)
    second = app.create(case["goal"], case["paths"], fixture_plan=case["plan"])
    result = app.registry.execute(second, "foreign", "write_excel",
                                  {"dataset_id": dataset_id}, Limits())
    assert not result.success and result.error_type == "permission"
    assert first != second


def test_timeout_terminates_real_worker(app, case):
    identifier, dataset_id = seed(app, case)
    result = app.registry.execute(identifier, "deadline", "write_excel",
                                  {"dataset_id": dataset_id}, Limits(tool_seconds=0))
    assert not result.success and result.error_type == "transient"
    assert app.registry._process is None


def test_input_row_limit_and_symbolic_link_boundary(app, case, tmp_path):
    with pytest.raises(ValueError, match="rows"):
        app.create(case["goal"], case["paths"], RunOptions(limits=Limits(max_rows=1)))
    identifier = app.create(case["goal"], case["paths"], fixture_plan=case["plan"])
    root = app.store.task_dir(identifier)
    outside = tmp_path / "outside"
    outside.mkdir()
    try:
        os.symlink(outside, root / "temp/link", target_is_directory=True)
    except OSError:
        pytest.skip("Host does not grant symlink creation privilege")
    with pytest.raises(PermissionError):
        safe_path(root, "temp/link/secret.txt")


def test_missing_and_malformed_arguments_are_structured(app, case):
    identifier, _ = seed(app, case)
    result = app.registry.execute(identifier, "bad", "read_table", {}, Limits())
    assert result.error_type == "parameter"
    result = app.registry.execute(identifier, "bad2", "read_table",
                                  {"path": "inputs/missing.csv"}, Limits())
    assert result.error_type == "permission"
