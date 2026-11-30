import copy

import pandas as pd
import pytest

from agentloop.evaluation import FinalEvaluator
from agentloop.models import TaskPlan
from agentloop.ordering import plan_output_columns, requested_columns, resolve_order_columns
from agentloop.planner import validate_plan
from agentloop.storage import safe_path


GOAL = "请筛选晚餐且用餐人数不少于 3 人的记录，保留原始列，按消费金额从高到低排序，输出 dinner_groups.xlsx"
HEADERS = ["total_bill", "tip", "sex", "smoker", "day", "time", "size"]


@pytest.fixture
def dinner(tmp_path):
    source = tmp_path / "tips.csv"
    pd.DataFrame([
        [20, 5, "Male", "No", "Sun", "Dinner", 3],
        [40, 1, "Female", "Yes", "Sat", "Dinner", 4],
        [60, 2, "Male", "No", "Sat", "Dinner", 2],
        [80, 3, "Female", "No", "Thur", "Lunch", 4],
        [10, 2, "Female", "No", "Fri", "Dinner", 3],
    ], columns=HEADERS).to_csv(source, index=False)
    plan = {"goal": GOAL, "steps": [
        {"step_id": "read", "tool": "read_table", "description": "read", "arguments": {"path": "inputs/tips.csv"}},
        {"step_id": "select", "tool": "transform_data", "description": "filter and sort", "depends_on": ["read"],
         "arguments": {"dataset_id": {"ref": "read", "field": "dataset_id"},
                       "filters": [{"column": "time", "op": "eq", "value": "Dinner"}, {"column": "size", "op": "ge", "value": 3}],
                       "sort_by": ["total_bill"], "ascending": False}},
        {"step_id": "excel", "tool": "write_excel", "description": "export", "depends_on": ["select"],
         "arguments": {"dataset_id": {"ref": "select", "field": "dataset_id"}, "name": "dinner_groups.xlsx"}},
    ], "verification": {"required_outputs": ["dinner_groups.xlsx"],
        "expected_order": {"dinner_groups.xlsx": {"columns": ["total_bill"], "ascending": False}}}}
    manifest = [{"path": "inputs/tips.csv", "columns": HEADERS}]
    return source, plan, manifest


@pytest.mark.parametrize("description,header", [("消费金额", "total_bill"), ("消费总额", "total_bill"),
    ("total_bill", "total_bill"), ("小费总额", "tip"), ("用餐人数", "size"),
    ("消费金额（total_bill）", "total_bill"), ("total_bill (消费金额)", "total_bill")])
def test_known_business_descriptions_bind_actual_headers(description, header):
    assert resolve_order_columns([description], HEADERS) == [header]
    assert requested_columns(pd.DataFrame(columns=HEADERS), [(description, False)]) == [header]


def test_literal_headers_take_priority_and_ambiguous_or_unknown_descriptions_fail():
    assert resolve_order_columns(["消费金额"], ["total_bill", "消费金额"]) == ["消费金额"]
    assert resolve_order_columns(["消费金额"], ["total_bill", "消费总额"]) is None
    assert resolve_order_columns(["营业额"], HEADERS) is None
    assert resolve_order_columns(["消费金额"], ["tip", "size"]) is None


def test_schema_inference_follows_native_column_preserving_lineage(dinner):
    _, raw, manifest = dinner
    plan = TaskPlan.model_validate(raw)
    assert plan_output_columns(plan, manifest)["dinner_groups.xlsx"] == HEADERS
    validate_plan(plan, input_manifest=manifest)


@pytest.mark.parametrize("defect", ["wrong_field", "wrong_direction", "rename_original"])
def test_aliases_do_not_weaken_field_direction_or_original_columns(dinner, defect):
    _, raw, manifest = dinner
    plan = copy.deepcopy(raw)
    spec = plan["verification"]["expected_order"]["dinner_groups.xlsx"]
    if defect == "wrong_field":
        spec["columns"] = ["tip"]
    elif defect == "wrong_direction":
        spec["ascending"] = True
    else:
        plan["steps"][1]["arguments"]["rename"] = {"total_bill": "消费金额"}
        plan["steps"][1]["arguments"]["sort_by"] = ["消费金额"]
        spec["columns"] = ["消费金额"]
    with pytest.raises(ValueError):
        validate_plan(TaskPlan.model_validate(plan), input_manifest=manifest)


def test_filter_original_columns_and_chinese_sort_description_end_to_end(app, dinner):
    source, plan, _ = dinner
    identifier = app.create(GOAL, [source], fixture_plan=plan)
    task = app.run(identifier)
    assert task["status"] == "completed", task["error"]
    assert task["requests"] == 0
    checks = task["final"]["checks"]
    assert checks["requested_sort:dinner_groups.xlsx"]
    assert checks["sort_order:dinner_groups.xlsx"]
    assert checks["original_columns:dinner_groups.xlsx"]
    artifact = app.store.get("artifact", task["deliveries"][0])
    frame = pd.read_excel(safe_path(app.store.task_dir(identifier), artifact["storage_path"]))
    assert list(frame.columns) == HEADERS
    assert frame["total_bill"].tolist() == [40, 20, 10]
    assert (frame["time"] == "Dinner").all() and (frame["size"] >= 3).all()


def test_sort_description_cannot_be_satisfied_by_sorting_tips_instead(app, dinner, monkeypatch):
    source, plan, _ = dinner
    from agentloop.planner import FixturePlanner
    original = FixturePlanner.bind
    def wrong(self, task, step, arguments, context):
        return arguments | {"sort_by": ["tip"]} if step.tool == "transform_data" else original(self, task, step, arguments, context)
    monkeypatch.setattr(FixturePlanner, "bind", wrong)
    identifier = app.create(GOAL, [source], fixture_plan=plan)
    task = app.run(identifier)
    assert task["status"] == "failed" and not task["deliveries"]
    assert not task["final"]["checks"]["requested_sort:dinner_groups.xlsx"]
    assert not FinalEvaluator(app.store).evaluate(task, TaskPlan.model_validate(task["plan"])).passed
