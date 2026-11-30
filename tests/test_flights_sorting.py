import copy

import pandas as pd
import pytest

from agentloop.models import TaskPlan
from agentloop.ordering import resolve_order_columns
from agentloop.planner import validate_plan
from agentloop.storage import safe_path


GOAL = "请筛选 1955 年至 1960 年的数据，按年份汇总乘客数量，按年份升序排列，生成 annual_passengers.xlsx 和 annual_passengers.md。"


@pytest.mark.parametrize("description", ["year", "年份", "年度", "年", "年份（year）"])
def test_year_descriptions_resolve_to_native_header(description):
    assert resolve_order_columns([description], ["year", "passengers"]) == ["year"]


def test_ambiguous_year_description_does_not_choose_an_arbitrary_header():
    assert resolve_order_columns(["年份"], ["year", "年度", "passengers"]) is None
    assert resolve_order_columns(["年份"], ["month", "passengers"]) is None
    assert resolve_order_columns(["年份"], ["year", "年份"]) == ["年份"]


@pytest.fixture
def flights(tmp_path):
    source = tmp_path / "flights.csv"
    pd.DataFrame({"year": [1961, 1956, 1954, 1955, 1960, 1955],
                  "month": ["Jan", "Jan", "Jan", "Feb", "Jan", "Jan"],
                  "passengers": [999, 20, 888, 12, 30, 10]}).to_csv(source, index=False)
    def ref(step):
        return {"ref": step, "field": "dataset_id"}
    plan = {"goal": GOAL, "steps": [
        {"step_id": "read", "description": "read", "tool": "read_table", "arguments": {"path": "inputs/flights.csv"}},
        {"step_id": "filter", "description": "filter", "tool": "transform_data", "depends_on": ["read"],
         "arguments": {"dataset_id": ref("read"), "filters": [
             {"column": "year", "op": "ge", "value": 1955}, {"column": "year", "op": "le", "value": 1960}]}},
        {"step_id": "aggregate", "description": "sum", "tool": "aggregate_data", "depends_on": ["filter"],
         "arguments": {"dataset_id": ref("filter"), "group_by": ["year"],
                       "metrics": [{"column": "passengers", "operation": "sum", "output": "passengers"}]}},
        {"step_id": "sort", "description": "ascending", "tool": "transform_data", "depends_on": ["aggregate"],
         "arguments": {"dataset_id": ref("aggregate"), "sort_by": ["year"], "ascending": True}},
        {"step_id": "excel", "description": "excel", "tool": "write_excel", "depends_on": ["sort"],
         "arguments": {"dataset_id": ref("sort"), "name": "annual_passengers.xlsx"}},
        {"step_id": "report", "description": "report", "tool": "write_markdown", "depends_on": ["sort"],
         "arguments": {"dataset_id": ref("sort"), "name": "annual_passengers.md"}},
    ], "verification": {"required_outputs": ["annual_passengers.xlsx", "annual_passengers.md"],
        "expected_order": {name: {"columns": ["year"], "ascending": True}
                           for name in ["annual_passengers.xlsx", "annual_passengers.md"]}}}
    return source, plan


def test_flights_filter_aggregate_and_native_year_sort_end_to_end(app, flights):
    source, plan = flights
    identifier = app.create(GOAL, [source], fixture_plan=plan)
    task = app.run(identifier)
    assert task["status"] == "completed", task["error"]
    assert task["requests"] == 0
    for name in plan["verification"]["required_outputs"]:
        assert task["final"]["checks"]["sort_order:" + name]
        assert task["final"]["checks"]["requested_sort:" + name]
    artifact = next(a for a in app.store.list("artifact", identifier) if a["display_name"].endswith("xlsx"))
    frame = pd.read_excel(safe_path(app.store.task_dir(identifier), artifact["storage_path"]))
    assert list(frame.itertuples(index=False, name=None)) == [(1955, 22), (1956, 20), (1960, 30)]


@pytest.mark.parametrize("defect", ["wrong_direction", "wrong_field"])
def test_year_alias_does_not_weaken_sort_contract(flights, defect):
    _, raw = flights
    plan = copy.deepcopy(raw)
    spec = plan["verification"]["expected_order"]["annual_passengers.xlsx"]
    if defect == "wrong_direction":
        spec["ascending"] = False
    else:
        spec["columns"] = ["passengers"]
    with pytest.raises(ValueError, match="contradicts"):
        validate_plan(TaskPlan.model_validate(plan))
