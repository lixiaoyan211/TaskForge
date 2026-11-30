import copy

import pandas as pd
import pytest
from pydantic import ValidationError

from agentloop.datasets import load_dataset, stage_dataset
from agentloop.evaluation import FinalEvaluator, markdown_table_frame
from agentloop.models import Limits, SortOrder, TaskPlan
from agentloop.ordering import ordered_rows, requested_order
from agentloop.planner import FixturePlanner, Planner, validate_plan
from agentloop.storage import digest, safe_path
from agentloop.tools import TransformArgs, tool_definitions


GOAL = "请按星期汇总消费总额、小费总额和用餐记录数量，按消费总额降序排列，生成 daily_summary.xlsx，并生成 Markdown 汇总报告。"
COLUMNS = ["day", "消费总额", "小费总额", "用餐记录数量"]


@pytest.fixture
def restaurant(tmp_path):
    source = tmp_path / "tips.csv"
    pd.DataFrame({"day": ["Fri", "Sat", "Sun", "Sat", "Thur"],
                  "total_bill": [10, 20, 30, 30, 20], "tip": [1, 2, 3, 4, 2]}).to_csv(source, index=False)
    def ref(step):
        return {"ref": step, "field": "dataset_id"}
    plan = {"goal": GOAL, "steps": [
        {"step_id": "read", "description": "读取", "tool": "read_table", "arguments": {"path": "inputs/tips.csv"}},
        {"step_id": "aggregate", "description": "汇总", "tool": "aggregate_data", "depends_on": ["read"],
         "arguments": {"dataset_id": ref("read"), "group_by": ["day"], "metrics": [
             {"column": "total_bill", "operation": "sum", "output": "消费总额"},
             {"column": "tip", "operation": "sum", "output": "小费总额"},
             {"column": "total_bill", "operation": "count", "output": "用餐记录数量"}]}},
        {"step_id": "sort", "description": "降序排列", "tool": "transform_data", "depends_on": ["aggregate"],
         "arguments": {"dataset_id": ref("aggregate"), "sort_by": ["消费总额"], "ascending": False}},
        {"step_id": "excel", "description": "生成Excel", "tool": "write_excel", "depends_on": ["sort"],
         "arguments": {"dataset_id": ref("sort"), "name": "daily_summary.xlsx"}},
        {"step_id": "report", "description": "生成报告", "tool": "write_markdown", "depends_on": ["sort"],
         "arguments": {"dataset_id": ref("sort"), "name": "daily_summary.md", "decimal_places": {"消费总额": 2, "小费总额": 2}}},
    ], "verification": {"required_outputs": ["daily_summary.xlsx", "daily_summary.md"],
        "expected_order": {name: {"columns": ["消费总额"], "ascending": False}
                           for name in ["daily_summary.xlsx", "daily_summary.md"]},
        "semantic_requirements": ["结果按消费总额降序排列", "报告自由文本分析是否合理"]}}
    return source, plan


@pytest.mark.parametrize("goal,expected", [
    (GOAL, [("消费总额", False)]),
    ("按 `sales` 从高到低排序", [("sales", False)]),
    ("按销售额从低到高排列", [("销售额", True)]),
    ("按金额降序，再按日期升序", [("金额", False), ("日期", True)]),
    ("Sort by total_bill descending, then by day ascending.", [("total_bill", False), ("day", True)]),
    ('Sort by "total sales" in descending order.', [("total sales", False)]),
    ("按地区汇总销售额", []), ("Keep rows sorted by order_id.", []),
])
def test_explicit_user_sort_extraction(goal, expected):
    assert requested_order(goal) == expected


def test_conflicting_user_directions_are_not_guessed():
    with pytest.raises(ValueError, match="Conflicting"):
        requested_order("按金额升序，然后按金额降序")


@pytest.mark.parametrize("arguments", [
    {"sort_by": ["a", "b"], "ascending": [False]},
    {"sort_by": ["a"], "ascending": "false"},
    {"sort_by": ["a"], "ascending": [0]},
    {"sort_by": ["a", "a"]}, {"sort_by": [""]}, {"ascending": False},
])
def test_invalid_sort_configuration_is_rejected_before_execution(arguments):
    with pytest.raises(ValidationError):
        TransformArgs.model_validate({"dataset_id": "data", **arguments})


def test_schema_exposes_direction_and_legacy_default_remains_ascending():
    assert TransformArgs(dataset_id="d", sort_by=["score"]).ascending is True
    assert "ascending" in tool_definitions()["transform_data"]["properties"]
    with pytest.raises(ValidationError):
        SortOrder(columns=["a", "b"], ascending=[False])


@pytest.mark.parametrize("nulls", ["first", "last"])
def test_multi_key_mixed_directions_stable_ties_and_nulls_in_real_worker(app, case, nulls):
    identifier = app.create(case["goal"], case["paths"], fixture_plan=case["plan"])
    frame = pd.DataFrame({"group": ["a", "a", "b", "a", "a"], "score": [2, 1, 5, 2, None], "id": [1, 2, 3, 4, 5]})
    ref, files = stage_dataset(app.store, identifier, "seed", frame, [], 100)
    app.registry.publish(identifier, {"files": files})
    app.store.put("dataset", ref["dataset_id"], identifier, ref)
    args = {"dataset_id": ref["dataset_id"], "sort_by": ["group", "score"],
            "ascending": [True, False], "na_position": nulls}
    first = app.registry.execute(identifier, "sort", "transform_data", args, Limits())
    assert first.success, first.error_message
    actual = load_dataset(app.store, identifier, first.data["dataset_id"])
    assert actual["id"].tolist() == ([5, 1, 4, 2, 3] if nulls == "first" else [1, 4, 2, 5, 3])
    assert ordered_rows(actual, ["group", "score"], [True, False], nulls)
    again = app.registry.execute(identifier, "sort", "transform_data", args, Limits())
    assert again.data["dataset_id"] == first.data["dataset_id"]
    changed = app.registry.execute(identifier, "sort", "transform_data", args | {"ascending": [True, True]}, Limits())
    assert changed.success and changed.data["dataset_id"] != first.data["dataset_id"]
    assert load_dataset(app.store, identifier, first.data["dataset_id"])["id"].tolist() == actual["id"].tolist()


def test_independent_order_checker_checks_secondary_keys_and_numeric_values():
    assert ordered_rows(pd.DataFrame({"a": ["x", "x", "y"], "b": [10, 2, 100]}), ["a", "b"], [True, False])
    assert not ordered_rows(pd.DataFrame({"a": ["x", "x", "y"], "b": [2, 10, 100]}), ["a", "b"], [True, False])
    assert not ordered_rows(pd.DataFrame({"a": [2, 10, 100]}), ["a"], False)
    assert ordered_rows(pd.DataFrame({"a": [100, 10, 2]}), ["a"], False)
    assert not ordered_rows(pd.DataFrame({"a": [1]}), ["missing"], False)
    assert not ordered_rows(pd.DataFrame({"a": [1, None, 2]}), ["a"], True, "last")


def test_planner_rejects_missing_or_contradictory_user_sort_contract(restaurant):
    _, plan = restaurant
    validate_plan(TaskPlan.model_validate(plan))
    for change in ("missing", "wrong_direction"):
        bad = copy.deepcopy(plan)
        if change == "missing":
            bad["verification"].pop("expected_order")
        else:
            bad["verification"]["expected_order"]["daily_summary.xlsx"]["ascending"] = True
        with pytest.raises(ValueError, match="expected_order"):
            validate_plan(TaskPlan.model_validate(bad))


def test_planner_cannot_hide_sort_request_by_paraphrasing_goal(restaurant):
    _, plan = restaurant
    bad = copy.deepcopy(plan)
    bad["goal"] = "Generate a summary"
    bad["verification"].pop("expected_order")
    class Provider:
        calls = 0
        def generate(self, task_id, system, payload, response_model):
            self.calls += 1
            return TaskPlan.model_validate(bad if self.calls == 1 else plan)
    provider = Provider()
    result = Planner(provider).create({"id": "task", "goal": GOAL, "manifest": []})
    assert result.verification.expected_order and provider.calls == 2


def test_restaurant_excel_and_markdown_deliver_descending_with_explicit_checks(app, restaurant):
    source, plan = restaurant
    identifier = app.create(GOAL, [source], fixture_plan=plan)
    result = app.run(identifier)
    assert result["status"] == "completed", result["error"]
    assert result["requests"] == 0
    assert result["final"]["unverified"] == ["报告自由文本分析是否合理"]
    for name in plan["verification"]["required_outputs"]:
        assert result["final"]["checks"]["sort_order:" + name]
        assert result["final"]["checks"]["requested_sort:" + name]
    artifacts = app.store.list("artifact", identifier)
    excel = next(a for a in artifacts if a["display_name"].endswith(".xlsx"))
    frame = pd.read_excel(safe_path(app.store.task_dir(identifier), excel["storage_path"]))
    assert list(frame.itertuples(index=False, name=None)) == [("Sat", 50, 6, 2), ("Sun", 30, 3, 1), ("Thur", 20, 2, 1), ("Fri", 10, 1, 1)]


@pytest.mark.parametrize("kind", ["excel", "report"])
def test_wrong_row_order_fails_even_when_values_and_checksum_are_valid(app, restaurant, kind):
    source, plan = restaurant
    identifier = app.create(GOAL, [source], fixture_plan=plan)
    task = app.run(identifier)
    artifact = app.store.get("artifact", task["steps"][kind]["result"]["data"]["artifact_id"])
    path = safe_path(app.store.task_dir(identifier), artifact["storage_path"])
    if kind == "excel":
        pd.read_excel(path).iloc[::-1].to_excel(path, index=False)
    else:
        text = path.read_text("utf-8")
        lines = text.splitlines()
        indexes = [i for i, line in enumerate(lines) if line.startswith("| ")][2:]
        rows = [lines[i] for i in indexes][::-1]
        for index, row in zip(indexes, rows):
            lines[index] = row
        path.write_text("\n".join(lines), encoding="utf-8")
    artifact["checksum"] = digest(path)  # Simulate a buggy writer registering wrong row order.
    app.store.put("artifact", artifact["artifact_id"], identifier, artifact)
    verdict = FinalEvaluator(app.store).evaluate(task, TaskPlan.model_validate(task["plan"]))
    assert not verdict.passed
    assert verdict.checks[("output_values:" if kind == "excel" else "report_values:") + kind]
    assert not verdict.checks["sort_order:" + artifact["display_name"]]
    assert not verdict.checks["requested_sort:" + artifact["display_name"]]
    # Even removing/misdeclaring the Planner's contract cannot hide the original request.
    omitted = TaskPlan.model_validate(task["plan"])
    omitted.verification.expected_order = {}
    assert not FinalEvaluator(app.store).evaluate(task, omitted).passed
    omitted.verification.expected_order = {artifact["display_name"]: SortOrder(columns=["消费总额"], ascending=True)}
    assert not FinalEvaluator(app.store).evaluate(task, omitted).passed


def test_bad_binding_cannot_deliver_ascending_as_success(app, restaurant, monkeypatch):
    source, plan = restaurant
    original = FixturePlanner.bind
    def wrong_direction(self, task, step, arguments, context):
        return arguments | {"ascending": True} if step.tool == "transform_data" else original(self, task, step, arguments, context)
    monkeypatch.setattr(FixturePlanner, "bind", wrong_direction)
    identifier = app.create(GOAL, [source], fixture_plan=plan)
    task = app.run(identifier)
    assert task["status"] == "failed" and task["deliveries"] == []
    assert task["replans"] == 2
    assert not task["final"]["checks"]["requested_sort:daily_summary.xlsx"]


def test_markdown_order_is_numeric_not_lexicographic():
    frame = markdown_table_frame("| value |\n| --- |\n| 100.00 |\n| 10.00 |\n| 2.00 |", pd.DataFrame({"value": [100, 10, 2]}))
    assert ordered_rows(frame, ["value"], False)
