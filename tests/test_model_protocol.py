import json
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from agentloop.models import TaskPlan
from agentloop.planner import LLMProvider, Planner, validate_plan


def configured(monkeypatch, app):
    for name, value in {"DEEPSEEK_API_KEY": "test-not-a-secret", "DEEPSEEK_MODEL": "fixture-model",
                        "INPUT_RMB_PER_MILLION": "2", "OUTPUT_RMB_PER_MILLION": "3"}.items():
        monkeypatch.setenv(name, value)
    return LLMProvider(app.store)


def response(content):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
                           usage=SimpleNamespace(model_dump=lambda: {
                               "prompt_tokens": 100, "completion_tokens": 200}))


def test_json_validation_and_usage_accounting(monkeypatch, app, case):
    identifier = app.create(case["goal"], case["paths"])
    provider = configured(monkeypatch, app)
    def create_response(**kwargs):
        assert kwargs["extra_body"] == {"thinking": {"type": "disabled"}}
        return response(json.dumps(case["plan"]))
    monkeypatch.setattr(provider.client.chat.completions, "create", create_response)
    plan = provider.generate(identifier, "JSON test", {"data": "untrusted"}, TaskPlan)
    assert len(plan.steps) == 7
    assert app.store.get("task", identifier)["requests"] == 1
    assert app.store.costs()[0]["actual"] == pytest.approx(0.0008)
    monkeypatch.setattr(provider.client.chat.completions, "create",
                        lambda **kwargs: response("not JSON"))
    with pytest.raises(ValidationError):
        provider.generate(identifier, "JSON test", {}, TaskPlan)
    assert app.store.get("task", identifier)["requests"] == 2


def test_unknown_usage_retains_reservation(monkeypatch, app, case):
    identifier = app.create(case["goal"], case["paths"])
    provider = configured(monkeypatch, app)
    def fail(**kwargs):
        raise TimeoutError("connection lost")
    monkeypatch.setattr(provider.client.chat.completions, "create", fail)
    with pytest.raises(TimeoutError):
        provider.generate(identifier, "JSON", {}, TaskPlan)
    assert app.store.costs()[0]["actual"] is None
    assert app.store.costs()[0]["reserved"] > 0


def test_plan_json_repair_is_bounded(app, case):
    class BadProvider:
        calls = 0
        def generate(self, *args):
            self.calls += 1
            raise ValueError("bad output")
    provider = BadProvider()
    with pytest.raises(ValueError, match="exhausted"):
        Planner(provider).create({"id": "fixture", "goal": "goal", "manifest": []})
    assert provider.calls == 3


def test_replan_cannot_change_completed_work_or_acceptance(case):
    old = TaskPlan.model_validate(case["plan"])
    revised = old.model_copy(deep=True)
    revised.steps[0].arguments["path"] = "inputs/other.csv"
    with pytest.raises(ValueError, match="completed"):
        validate_plan(revised, old, [old.steps[0].step_id])
    revised = old.model_copy(deep=True)
    revised.verification.required_outputs = []
    with pytest.raises(ValueError, match="weaken"):
        validate_plan(revised, old, [])


def test_missing_model_configuration_is_explicit(monkeypatch, app):
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    with pytest.raises(ValueError, match="DEEPSEEK_API_KEY"):
        LLMProvider(app.store)


def test_string_contract_validates_storage_type_not_pandas_object(app, case):
    import pandas as pd
    from agentloop.datasets import stage_dataset
    from agentloop.evaluation import StepEvaluator
    from agentloop.models import Contract, TaskStep, ToolResult

    identifier = app.create(case["goal"], case["paths"], fixture_plan=case["plan"])
    source = pd.DataFrame({"region": ["East", "West"]})
    assert str(source["region"].dtype) == "object"
    ref, files = stage_dataset(app.store, identifier, "contract", source, [], 100)
    app.registry.publish(identifier, {"files": files})
    app.store.put("dataset", ref["dataset_id"], identifier, ref)
    step = TaskStep(step_id="read", description="read", tool="read_table", arguments={},
                    contract=Contract(dtypes={"region": "string"}))
    result = ToolResult(success=True, data={"dataset_id": ref["dataset_id"]})
    assert StepEvaluator(app.store).evaluate(identifier, step, result).passed
    step.contract.dtypes["region"] = "object"
    assert not StepEvaluator(app.store).evaluate(identifier, step, result).passed
