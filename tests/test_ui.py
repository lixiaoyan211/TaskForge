import copy
import threading
from types import SimpleNamespace

import pytest

from agentloop.models import RunOptions
from agentloop.planner import FixturePlanner
from agentloop.presentation import views
from agentloop.presentation.controller import UIService, checkpoint_metadata, uploaded_files
from agentloop.ui import build_ui
from agentloop.benchmark import execute_process
from filelock import FileLock


def finished_task(app, case, semantic=False):
    plan = copy.deepcopy(case["plan"])
    if semantic:
        plan["verification"]["semantic_requirements"] = ["报告自由文本事实尚未核验"]
    identifier = app.create(case["goal"], case["paths"], fixture_plan=plan)
    app.run(identifier)
    return identifier


def test_build_ui_has_separate_pages_and_closed_raw_details(app):
    ui = build_ui(app)
    components = ui.config["components"]
    labels = [c["props"].get("label") for c in components]
    assert {"任务工作台", "执行监控", "历史任务", "Harness Trace", "交付与验收 · Results"}.issubset(labels)
    accordions = [c for c in components if c["type"] == "accordion"]
    assert accordions and all(not c["props"]["open"] for c in accordions)
    ui._agentloop_service.close()


def test_existing_task_renders_human_steps_verification_and_named_deliveries(app, case):
    identifier = finished_task(app, case, semantic=True)
    service = UIService(app)
    snapshot = service.snapshot(identifier)
    assert [a["name"] for a in snapshot["deliveries"]] == ["summary.xlsx", "report.md"]
    assert all(a["size"] > 0 for a in snapshot["deliveries"])
    plan = views.planning(snapshot)
    assert "7 / 7" in plan and "读取数据表" in plan
    verification = views.verification(snapshot)
    assert "仍有未验证要求" in verification and "报告自由文本事实尚未核验" in verification
    assert 'class="al-verification amber"' in verification
    assert app.store.get("task", identifier)["requests"] == 0
    service.close()


def test_duplicate_submit_is_blocked_and_cancel_uses_real_runtime(app, case, monkeypatch):
    monkeypatch.setattr(app, "planner", lambda task: FixturePlanner(case["plan"]))
    gate = threading.Event()
    original = app.run
    def delayed(identifier, resume=False):
        assert gate.wait(8)
        return original(identifier, resume)
    monkeypatch.setattr(app, "run", delayed)
    service = UIService(app)
    try:
        identifier = service.start(case["goal"], case["paths"])
        with pytest.raises(ValueError, match="已有任务"):
            service.start(case["goal"], case["paths"])
        assert len(app.store.list("task")) == 1
        service.cancel(identifier)
        assert app.store.get("control", identifier)["cancel"]
        gate.set()
        service.future.result(timeout=30)
        assert app.store.get("task", identifier)["status"] == "cancelled"
        assert not app.store.list("execution", identifier)
    finally:
        gate.set()
        service.close()


def test_history_search_uses_real_created_and_terminal_events(app, case):
    completed = finished_task(app, case)
    pending = app.create("尚未执行的任务", case["paths"], fixture_plan=case["plan"])
    service = UIService(app)
    rows = views.history_rows(service.history(completed))
    assert len(rows) == 1 and rows[0][1] == completed and rows[0][4] != "未记录"
    waiting = views.history_rows(service.history(pending))[0]
    assert waiting[3] == "等待执行" and waiting[4] == "未记录"
    assert len(service.history(status="completed")) == 1
    service.close()


def test_load_restores_selected_task_from_url_or_browser_state(app, case):
    identifier = finished_task(app, case)
    ui = build_ui(app)
    try:
        callbacks = ui._agentloop_callbacks
        first = callbacks["load"]("", SimpleNamespace(query_params={"task": identifier}))
        second = callbacks["load"](identifier, SimpleNamespace(query_params={}))
        assert first[0] == first[1] == first[2] == identifier
        assert second[0] == identifier
        assert first[3]["selected"] == "monitor"
        previous = callbacks["refresh"](identifier, "")
        unchanged = callbacks["refresh"](identifier, previous[callbacks["fingerprint_index"]])
        assert unchanged[0] == {"__type__": "update"}
    finally:
        ui._agentloop_service.close()


def test_changed_artifact_is_not_presented_as_a_download(app, case):
    identifier = finished_task(app, case)
    artifact = app.store.list("artifact", identifier)[0]
    (app.store.task_dir(identifier) / artifact["storage_path"]).write_bytes(b"corrupt")
    service = UIService(app)
    snapshot = service.snapshot(identifier)
    assert snapshot["download_error"] and not snapshot["deliveries"]
    assert snapshot["task"]["final"]["passed"]  # Do not rewrite historical validation.
    assert "校验未通过" in views.summary(snapshot)
    service.close()


def test_html_escapes_untrusted_goals_and_step_descriptions(app, case):
    attack = '<script>alert("x")</script>'
    plan = copy.deepcopy(case["plan"])
    plan["steps"][0]["description"] = attack
    identifier = app.create(attack, case["paths"], fixture_plan=plan)
    app.run(identifier)
    service = UIService(app)
    snapshot = service.snapshot(identifier)
    for rendered in (views.summary(snapshot), views.planning(snapshot), views.json_details("raw", {"data": attack})):
        assert "<script>" not in rendered and "&lt;script&gt;" in rendered
    service.close()


def test_tools_preserve_attempt_events_when_retry_shares_one_ledger_id(app, case):
    identifier = app.create(case["goal"], case["paths"], RunOptions(fault={"step": "merge", "phase": "transient"}), case["plan"])
    app.run(identifier)
    service = UIService(app)
    snapshot = service.snapshot(identifier)
    calls = views.tool_calls(snapshot)
    merge = [c for c in calls if c["tool"] == "merge_datasets"]
    assert len(merge) == 2 and len(snapshot["executions"]) == 7
    assert merge[0]["execution_id"] == merge[1]["execution_id"]
    assert merge[0]["state"] == "执行失败" and merge[1]["state"] == "执行成功"
    assert merge[1]["retry"] == 1
    service.close()


def test_checkpoint_reader_is_read_only_and_upload_sizes_are_actual(app, case):
    assert checkpoint_metadata(app.store.home, "missing") is None
    assert not (app.store.home / "checkpoints.db").exists()
    metadata = uploaded_files(case["paths"])
    assert metadata[0]["name"] == case["paths"][0].name
    assert metadata[0]["size"] == case["paths"][0].stat().st_size


def test_ui_resume_after_real_process_crash_preserves_single_delivery(app, case):
    identifier = app.create(case["goal"], case["paths"],
        RunOptions(fault={"step": "excel", "phase": "after_publish"}), case["plan"])
    crashed = execute_process(app, identifier)
    assert crashed.returncode == 86, crashed.stderr
    service = UIService(app)
    try:
        interrupted = service.snapshot(identifier)
        assert interrupted["task"]["status"] == "interrupted"
        service.resume(identifier)
        service.future.result(timeout=60)
        snapshot = service.snapshot(identifier)
        assert snapshot["task"]["status"] == "completed"
        assert len(snapshot["deliveries"]) == len(snapshot["artifacts"]) == 2
        assert len(snapshot["executions"]) == 7
        assert snapshot["checkpoint"]["checkpoint_id"]
        assert "输出对账并补登记" in views.recovery(snapshot)
        assert "幂等键" in views.recovery(snapshot)
        excel = next(c for c in views.tool_calls(snapshot) if c["tool"] == "write_excel")
        assert excel["state"] == "已对账补登记"
        assert excel["result"]["success"]
        with pytest.raises(ValueError, match="只有已中断"):
            service.resume(identifier)
        assert len(app.store.list("artifact", identifier)) == 2
    finally:
        service.close()


def test_context_and_trace_are_backed_by_records_without_mock_tokens(app, case):
    identifier = finished_task(app, case)
    service = UIService(app)
    try:
        snapshot = service.snapshot(identifier)
        rendered = views.context(snapshot)
        assert snapshot["datasets"][0]["dataset_id"] in rendered
        assert snapshot["executions"][0]["idempotency_key"] in rendered
        assert "估算" in rendered and "原始 Prompt、每次压缩前后全文未保存" in rendered
        assert "API Token 用量" not in views.statistics(snapshot)
        assert "本次任务未触发恢复" in views.recovery(snapshot)
        assert "Planner 生成计划" in views.timeline(snapshot)
        assert snapshot["checkpoint"]["checkpoint_id"] in views.checkpoint(snapshot)
    finally:
        service.close()


def test_existing_runner_lock_blocks_new_ui_task(app, case):
    service = UIService(app)
    try:
        with FileLock(str(app.store.home / "runner.lock")):
            with pytest.raises(ValueError, match="已有任务"):
                service.start(case["goal"], case["paths"])
        assert not app.store.list("task")
    finally:
        service.close()


def test_live_progress_reads_events_and_cancel_control(app, case, monkeypatch):
    gate = threading.Event()
    original = app.registry.execute
    def delayed(*args, **kwargs):
        assert gate.wait(20)
        return original(*args, **kwargs)
    monkeypatch.setattr(app.registry, "execute", delayed)
    monkeypatch.setattr(app, "planner", lambda task: FixturePlanner(case["plan"]))
    service = UIService(app)
    try:
        identifier = service.start(case["goal"], case["paths"])
        # Wait on a real backend event rather than setting UI-only progress.
        import time
        deadline = time.monotonic() + 15
        while not any(e["type"] == "context_built" for e in app.store.events(identifier)):
            assert time.monotonic() < deadline
            time.sleep(0.02)
        snapshot = service.snapshot(identifier)
        assert snapshot["task"]["status"] == "running"
        assert "准备步骤" in views.current_step(snapshot)
        assert "0 / 7" in views.planning(snapshot)
        service.cancel(identifier)
        assert service.snapshot(identifier)["cancel_requested"]
        gate.set()
        service.future.result(timeout=30)
        assert service.snapshot(identifier)["task"]["status"] == "cancelled"
    finally:
        gate.set()
        service.close()


def test_timer_refresh_delivers_new_files_directly_with_names_and_valid_routes(app, case):
    import asyncio
    import hashlib
    from fastapi.testclient import TestClient
    from gradio.state_holder import SessionState
    identifier = app.create(case["goal"], case["paths"], fixture_plan=case["plan"])
    ui = build_ui(app)
    state = SessionState(ui)
    async def render():
        opener = next(f for f in ui.fns.values() if f.name == "open_task")
        before = await ui.process_api(opener, [identifier], state=state, session_hash="download-qa")
        assert before["data"][14] is None  # Empty before execution.
        app.run(identifier)
        timer = next(f for f in ui.fns.values() if f.name == "refresh" and f.queue is False)
        result = await ui.process_api(timer, [None, None], state=state, session_hash="download-qa")
        # Both pages receive final file values in the Timer response itself.
        overview = result["data"][10]
        results = result["data"][14]
        assert overview and results
        assert overview == results
        assert "render_config" not in result or result["render_config"] is None
        # A no-change refresh may reconstruct Gradio components; naming must
        # still work when opening records again, without instance monkeypatches.
        await ui.process_api(timer, [None, None], state=state, session_hash="download-qa")
        reopened = await ui.process_api(opener, [identifier], state=state, session_hash="download-qa")
        assert reopened["data"][14] == reopened["data"][18]
        assert [d["orig_name"] for d in reopened["data"][14]] == ["summary.xlsx", "report.md"]
        return reopened["data"][14]
    try:
        downloads = asyncio.run(render())
        assert [d["orig_name"] for d in downloads] == ["summary.xlsx", "report.md"]
        artifacts = {a["display_name"]: a for a in app.store.list("artifact", identifier)}
        with TestClient(ui.app) as client:
            for download in downloads:
                response = client.get(download["url"])
                assert response.status_code == 200
                assert download["orig_name"] in response.headers["content-disposition"]
                assert hashlib.sha256(response.content).hexdigest() == artifacts[download["orig_name"]]["checksum"]
    finally:
        ui._agentloop_service.close()
