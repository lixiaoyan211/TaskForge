import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from agentloop.context import ContextManager
from agentloop.evaluation import FinalEvaluator
from agentloop.models import TaskPlan, TaskStep
from agentloop.planner import Planner, validate_plan


class ConfigurationProvider:
    def __init__(self, answer):
        self.answer = answer
        self.calls = []

    def generate(self, task_id, system, payload, response_model):
        self.calls.append(payload)
        return response_model.model_validate({"arguments": self.answer})


@pytest.mark.parametrize("tool,arguments,answer", [
    ("clean_data", {"dataset_id": "new_clean_input"}, {"cast": {"sales": "Float64"}}),
    ("aggregate_data", {"dataset_id": "new_clean_input", "group_by": ["region"],
                        "metrics": [{"column": "sales", "operation": "sum", "output": "total"}]},
     {"group_by": ["region"], "metrics": [{"column": "sales", "operation": "sum", "output": "total"}]}),
    ("join_data", {"left_id": "clean_left", "right_id": "clean_right", "on": ["product_id"]},
     {"on": ["product_id"], "validate": "one_to_one"}),
    ("write_excel", {"dataset_id": "new_clean_input", "name": "inventory.xlsx", "sheet_name": "Stock"}, {}),
])
def test_model_binds_configuration_without_repeating_runtime_references(tool, arguments, answer):
    provider = ConfigurationProvider(answer)
    step = TaskStep(step_id="current", description="current", tool=tool, arguments=arguments)
    bound = Planner(provider).bind({"id": "task"}, step, arguments,
                                   "Old observations mention stale_input; current routes are runtime-owned.")
    for key in {"dataset_id", "dataset_ids", "artifact_id", "left_id", "right_id"}:
        if key in arguments:
            assert bound[key] == arguments[key]
            assert key not in provider.calls[0]["proposed_arguments"]
    if tool == "write_excel":
        assert bound["name"] == "inventory.xlsx" and bound["sheet_name"] == "Stock"
    if tool == "join_data":
        assert bound["validate"] == "one_to_one"


def test_model_cannot_override_reference_via_configuration():
    provider = ConfigurationProvider({"dataset_id": "foreign_or_stale_id"})
    step = TaskStep(step_id="current", description="current", tool="write_excel",
                    arguments={"dataset_id": "pinned"})
    with pytest.raises(ValidationError):
        Planner(provider).bind({"id": "task"}, step, step.arguments, "untrusted context")


def test_reference_only_tool_does_not_ask_model_to_echo_ids():
    provider = ConfigurationProvider({})
    step = TaskStep(step_id="merge", description="merge", tool="merge_datasets",
                    arguments={"dataset_ids": ["first", "second"]})
    assert Planner(provider).bind({"id": "task"}, step, step.arguments, "") == step.arguments
    assert not provider.calls


def test_recent_history_survives_sqlite_json_key_sorting(app, case):
    names = ["z_first", "z_second", "z_third", "a_latest"]
    plan = {"goal": "read four inputs", "steps": [
        {"step_id": name, "description": name, "tool": "read_table",
         "arguments": {"path": "inputs/batch0.csv"}} for name in names]}
    identifier = app.create(plan["goal"], case["paths"], fixture_plan=plan)
    app.run(identifier)
    stored = app.store.get("task", identifier)
    assert list(stored["steps"])[0] == "a_latest"  # SQLite JSON serialization sorts keys.
    assert stored["completion_order"] == names
    manager = ContextManager()
    parsed = json.loads(manager.build(stored, TaskPlan.model_validate(stored["plan"])))
    assert [r["step_id"] for r in parsed["facts"]] == names[-3:]
    baseline = json.loads(manager.build(stored, TaskPlan.model_validate(stored["plan"]), False))
    assert [r["step_id"] for r in baseline["history"]] == names


def spreadsheet_plan(case):
    plan = TaskPlan.model_validate(case["plan"])
    plan.steps = [s for s in plan.steps if s.tool != "write_markdown"]
    plan.verification.required_outputs = ["summary.xlsx"]
    plan.verification.report_contains = []
    plan.verification.expected_columns = {"summary.xlsx": ["region", "value"]}
    plan.verification.expected_sheets = {"summary.xlsx": "Sheet1"}
    return plan


def test_planner_repairs_inapplicable_markdown_verification_before_execution(case):
    good = spreadsheet_plan(case)
    bad = good.model_copy(deep=True)
    bad.verification.report_contains = ["region", "value"]
    with pytest.raises(ValueError, match="Markdown output"):
        validate_plan(bad)
    class Provider:
        calls = 0
        def generate(self, task_id, system, payload, response_model):
            self.calls += 1
            if self.calls == 2:
                assert "report_contains" in payload["previous_validation_error"]
            return bad if self.calls == 1 else good
    provider = Provider()
    assert Planner(provider).create({"id": "task", "goal": good.goal, "manifest": []}) == good
    assert provider.calls == 2


def test_excel_structure_checks_do_not_require_an_unrequested_report(app, case):
    plan = spreadsheet_plan(case)
    identifier = app.create(plan.goal, case["paths"], fixture_plan=plan.model_dump())
    task = app.run(identifier)
    assert task["status"] == "completed"
    assert task["final"]["checks"]["columns:summary.xlsx"]
    assert task["final"]["checks"]["worksheet:summary.xlsx"]
    changed = TaskPlan.model_validate(task["plan"])
    changed.verification.expected_columns["summary.xlsx"] = ["wrong"]
    assert not FinalEvaluator(app.store).evaluate(task, changed).passed
    changed.verification.expected_columns = plan.verification.expected_columns
    changed.verification.expected_sheets["summary.xlsx"] = "Wrong"
    assert not FinalEvaluator(app.store).evaluate(task, changed).passed


@pytest.mark.parametrize("variant", ["B0", "H"])
def test_real_planner_binding_in_runtime_uses_the_owned_routes(app, case, variant):
    from agentloop.models import RunOptions
    class Provider:
        client = SimpleNamespace(close=lambda: None)
        def generate(self, task_id, system, payload, response_model):
            if response_model is TaskPlan:
                return TaskPlan.model_validate(case["plan"])
            assert not {"dataset_id", "dataset_ids", "artifact_id", "left_id", "right_id"}.intersection(
                payload["proposed_arguments"])
            return response_model.model_validate({"arguments": payload["proposed_arguments"]})
    identifier = app.create(case["goal"], case["paths"], RunOptions(variant=variant))
    app._planner = Planner(Provider())
    task = app.run(identifier)
    assert task["status"] == "completed"
    assert not task["repairs"]


@pytest.mark.parametrize("case_id", ["context_01", "context_04"])
@pytest.mark.parametrize("variant", ["B0", "H"])
def test_cleaned_references_across_long_documents_and_typed_outputs(app, case_id, variant):
    from agentloop.models import RunOptions
    directory = Path(__file__).resolve().parents[1] / "benchmarks/v2/cases" / case_id
    task_input = json.loads((directory / "task.json").read_text("utf-8"))
    plan = TaskPlan.model_validate_json((directory / "reference_plan.json").read_text("utf-8"))
    if case_id == "context_01":
        join = next(s for s in plan.steps if s.tool == "join_data")
        clean_sales = TaskStep(step_id="clean_sales", description="normalize sales",
            tool="clean_data", arguments={"dataset_id": {"ref": "read_sales", "field": "dataset_id"},
            "cast": {"date": "datetime64[ns]", "region": "string", "sales": "Float64"}},
            depends_on=["read_sales"])
        clean_products = TaskStep(step_id="clean_products", description="normalize products",
            tool="clean_data", arguments={"dataset_id": {"ref": "read_products", "field": "dataset_id"},
            "cast": {"product_id": "string", "category": "string"}}, depends_on=["read_products"])
        position = plan.steps.index(join)
        plan.steps[position:position] = [clean_sales, clean_products]
        join.arguments["left_id"] = {"ref": "clean_sales", "field": "dataset_id"}
        join.arguments["right_id"] = {"ref": "clean_products", "field": "dataset_id"}
        join.depends_on = ["clean_sales", "clean_products"]
        columns = ["region", "category", "sales_total", "orders"]
        plan.verification.expected_columns = {"regional_report.xlsx": columns, "regional_report.md": columns}
        plan.verification.expected_sheets = {"regional_report.xlsx": "Q1"}
    else:
        aggregate = next(s for s in plan.steps if s.tool == "aggregate_data")
        cleaned = TaskStep(step_id="clean_sales", description="normalize sales",
            tool="clean_data", arguments={"dataset_id": {"ref": "read", "field": "dataset_id"},
            "cast": {"region": "string", "sales": "Float64", "quantity": "Int64"}}, depends_on=["read"])
        plan.steps.insert(plan.steps.index(aggregate), cleaned)
        aggregate.arguments["dataset_id"] = {"ref": "clean_sales", "field": "dataset_id"}
        aggregate.depends_on = ["clean_sales"]
        columns = ["region", "sales_total", "orders", "sales_mean", "units"]
        plan.verification.expected_columns = {"metrics.xlsx": columns, "metrics.md": columns}
        plan.verification.expected_sheets = {"metrics.xlsx": "Summary"}
    class Provider:
        client = SimpleNamespace(close=lambda: None)
        def generate(self, task_id, system, payload, response_model):
            if response_model is TaskPlan:
                return plan
            return response_model.model_validate({"arguments": payload["proposed_arguments"]})
    identifier = app.create(task_input["instruction"], [directory / "inputs" / name for name in task_input["input_files"]],
                            RunOptions(variant=variant))
    app._planner = Planner(Provider())
    result = app.run(identifier)
    assert result["status"] == "completed", result["error"]
    assert result["repairs"] == result["replans"] == 0
    from agentloop.benchmark_oracle import evaluate
    oracle = json.loads((directory / "oracle.json").read_text("utf-8"))
    assert evaluate(app, identifier, oracle)["passed"]
