"""Escaped, human-readable views. Every number comes from a persisted record."""
import html
import json
from datetime import datetime
from zoneinfo import ZoneInfo


STATUSES = {
    "pending": ("等待执行", "neutral"), "running": ("执行中", "blue"),
    "interrupted": ("已中断", "amber"), "completed": ("已完成", "green"),
    "failed": ("执行失败", "red"), "cancelled": ("已取消", "neutral"),
    "skipped": ("已跳过", "neutral"), "succeeded": ("执行成功", "green"),
}
TOOLS = {"list_files": "发现输入文件", "read_table": "读取数据表", "read_markdown": "读取文档",
         "merge_datasets": "合并数据集", "clean_data": "清洗数据", "transform_data": "筛选与字段变换",
         "join_data": "关联数据表", "aggregate_data": "分组统计", "write_excel": "生成 Excel",
         "write_markdown": "生成报告", "inspect_artifact": "检查产物",
         "extract_markdown_table": "提取 Markdown 表格"}
EVENTS = {"task_created": "任务已创建", "plan_created": "Planner 生成计划",
          "context_built": "构建执行上下文", "model_called": "模型请求完成",
          "model_error": "模型请求异常", "tool_called": "调用工具", "tool_completed": "工具返回成功",
          "tool_failed": "工具调用失败", "step_completed": "步骤已提交", "retry_started": "开始工具重试",
          "plan_revised": "重新规划待执行步骤", "fault_injected": "测试故障已触发",
          "task_interrupted": "标记中断并发起恢复", "execution_reconciled": "输出对账并补登记",
          "execution_reused": "复用已提交的执行结果", "cancel_requested": "已请求取消",
          "task_completed": "任务完成", "task_failed": "任务执行失败"}


def esc(value):
    return html.escape(str(value if value is not None else ""), quote=True)


def short(value, length=100):
    value = str(value or "")
    return value if len(value) <= length else value[:length] + "…"


def timestamp(value):
    if value is None:
        return "未记录"
    return datetime.fromtimestamp(float(value), ZoneInfo("Asia/Shanghai")).strftime("%Y-%m-%d %H:%M:%S")


def duration(value):
    if value is None or value <= 0:
        return "未记录"
    return f"{value:.2f} 秒" if value < 60 else f"{int(value // 60)} 分 {value % 60:.0f} 秒"


def filesize(value):
    if value < 1024:
        return f"{value} B"
    if value < 1024 ** 2:
        return f"{value / 1024:.1f} KB"
    return f"{value / 1024 ** 2:.1f} MB"


def badge(status):
    label, tone = STATUSES.get(status, (str(status), "neutral"))
    return f'<span class="al-badge {tone}"><i></i>{esc(label)}</span>'


def empty(title, text):
    return f'<div class="al-empty"><span class="al-empty-mark">◇</span><h3>{esc(title)}</h3><p>{esc(text)}</p></div>'


def heading(kicker, title, description=""):
    return f'<div class="al-section-heading"><span class="al-kicker">{esc(kicker)}</span><h2>{esc(title)}</h2><p>{esc(description)}</p></div>'


def json_details(label, value):
    text = json.dumps(value, ensure_ascii=False, indent=2, default=str)
    return f'<details class="al-raw"><summary>{esc(label)}</summary><pre>{esc(text)}</pre></details>'


def current_step(snapshot):
    task = snapshot["task"]
    if task["status"] in {"completed", "failed", "cancelled", "interrupted"}:
        return {"completed": "所有步骤已结束", "failed": "执行已停止", "cancelled": "任务已取消",
                "interrupted": "等待恢复"}[task["status"]]
    running = [r for r in task["steps"].values() if r["status"] == "running"]
    if running:
        return running[-1]["step_id"]
    for event in reversed(snapshot["events"]):
        if event["type"] == "context_built":
            step = event["payload"].get("step_id")
            if task["steps"].get(step, {}).get("status") != "completed":
                return "准备步骤 · " + str(step)
    return "尚无当前步骤记录"


def summary(snapshot):
    if not snapshot:
        return empty("选择一个任务，查看执行过程", "从工作台提交任务，或从历史任务中打开已有记录。")
    task = snapshot["task"]
    mode = "固定计划" if task.get("fixture_plan") else "模型规划"
    result = (f'<div class="al-task-heading"><div><span class="al-kicker">EXECUTION MONITOR · {esc(mode)}</span>'
              f'<h2>{esc(short(task["goal"], 95))}</h2><p>创建于 {timestamp(task["created"])} · 北京时间</p>'
              f'</div>{badge(task["status"])}</div>')
    if len(task["goal"]) > 95:
        result += f'<details class="al-raw"><summary>查看完整任务要求</summary><p>{esc(task["goal"])}</p></details>'
    for message in (task.get("error"), snapshot.get("ui_worker_error"), snapshot.get("download_error")):
        if message:
            result += f'<div class="al-alert red">{esc(message)}</div>'
    if snapshot.get("cancel_requested") and task["status"] in {"running", "pending"}:
        result += '<div class="al-alert amber">取消请求已记录，等待运行时在工具边界处理。</div>'
    return result


def statistics(snapshot):
    if not snapshot:
        return ""
    task = snapshot["task"]
    calls = sum(e["type"] == "tool_called" for e in snapshot["events"])
    retries = sum(e["type"] == "retry_started" for e in snapshot["events"])
    cards = [("当前步骤", current_step(snapshot), "来源：步骤状态 / context_built"),
             ("工具调用记录", str(calls), f"账本执行尝试 {task['attempts']} 次（含重放）"),
             ("工具重试", str(retries), f"参数修正 {task['repairs']} · 重规划 {task['replans']}"),
             ("模型请求", str(task["requests"]), "来源：任务请求计数"),
             ("已记录执行耗时", duration(task.get("active_seconds")), "节点累计，不含停机等待间隔")]
    usages = [json.loads(c["usage"]) for c in snapshot.get("charges", []) if c.get("usage")]
    if usages:
        known = sum(u.get("total_tokens", 0) for u in usages)
        missing = sum(not c.get("usage") for c in snapshot["charges"])
        cards.append(("API Token 用量", f"{known:,}", "完整请求用量" + (f" · {missing} 次 usage 缺失" if missing else " · 已记录用量合计")))
    return '<div class="al-stats">' + "".join(
        f'<div class="al-stat"><span>{esc(label)}</span><strong>{esc(value)}</strong><small>{esc(note)}</small></div>'
        for label, value, note in cards) + '</div>'


def human_arguments(arguments):
    items = []
    for key, value in arguments.items():
        if isinstance(value, dict) and "ref" in value:
            display = f"来自步骤 {value['ref']} · {value.get('field', 'dataset_id')}"
        elif isinstance(value, list) and value and all(isinstance(x, dict) and "ref" in x for x in value):
            display = "、".join(str(x["ref"]) for x in value)
        elif isinstance(value, (dict, list)):
            display = json.dumps(value, ensure_ascii=False, default=str)
        else:
            display = str(value)
        items.append(f'<div class="al-kv"><span>{esc(key)}</span><code>{esc(short(display, 260))}</code></div>')
    return "".join(items)


def planning(snapshot):
    if not snapshot or not snapshot["task"].get("plan"):
        return empty("等待 Planner 生成计划", "计划持久化后，这里会出现真实步骤与依赖。")
    task = snapshot["task"]
    steps = task["plan"]["steps"]
    completed = sum(task["steps"].get(s["step_id"], {}).get("status") == "completed" for s in steps)
    result = (f'<div class="al-progress-meta"><strong>执行步骤</strong><span>{completed} / {len(steps)} 已完成</span></div>'
              f'<div class="al-progress"><span style="width:{100 * completed / len(steps):.2f}%"></span></div>'
              '<p class="al-note">步骤进度与最终验收分别展示；完成所有步骤不代表所有要求均已验证。</p><div class="al-plan">')
    for index, step in enumerate(steps):
        record = task["steps"].get(step["step_id"], {})
        status = record.get("status", "pending")
        mark = "✓" if status == "completed" else str(index + 1)
        elapsed = record.get("result", {}).get("elapsed")
        result += (f'<details class="al-step {esc(status)}"><summary><span class="al-step-number">{mark}</span>'
                   f'<div class="al-step-main"><strong>{esc(step["description"])}</strong>'
                   f'<span>{esc(TOOLS.get(step["tool"], step["tool"]))} · <code>{esc(step["tool"])}</code></span></div>'
                   f'<span class="al-step-time">{duration(elapsed)}</span>{badge(status)}</summary>'
                   f'<div class="al-step-body"><div class="al-kv"><span>依赖步骤</span><code>{esc("、".join(step["depends_on"]) or "无")}</code></div>'
                   f'{human_arguments(record.get("resolved") or step["arguments"])}'
                   f'<p class="al-note">步骤 ID：{esc(step["step_id"])} · 耗时为工具返回的记录值。</p></div></details>')
    return result + '</div>'


def check_name(key):
    prefix, _, detail = key.partition(":")
    names = {"necessary_steps": "必要步骤完成", "steps_completed": "执行步骤完成",
             "output_values": "交付表格数值", "statistics": "统计结果重算", "report_values": "报告表格数值",
             "required_output": "必要交付物", "report_constraint": "报告必要内容",
             "columns": "列名与顺序", "worksheet": "Excel 工作表", "tool_success": "工具执行",
             "column_types": "数据类型", "required_columns": "必要字段", "minimum_rows": "最小行数",
             "artifact_integrity": "产物完整性", "result_integrity": "结果完整性",
             "sort_order": "交付物排序顺序", "requested_sort": "用户要求的排序顺序",
             "requested_sort_contract": "用户排序要求是否一致", "requested_sort_outputs": "排序后的交付物存在",
             "original_columns_contract": "原始列结构可确定", "original_columns": "保留原始列"}
    return names.get(prefix, prefix) + (" · " + detail if detail else "")


def verification(snapshot, compact=False):
    if not snapshot:
        return empty("尚无验收记录", "打开任务后查看自动检查与未验证项。")
    final = snapshot["task"].get("final")
    if not final:
        return empty("尚未进行最终验收", "步骤执行与最终验收是独立阶段；当前没有最终 Evaluator 记录。")
    unverified = final.get("unverified", [])
    checks = final.get("checks", {})
    failures = list(dict.fromkeys([k for k, value in checks.items() if value is False] + final.get("failed", [])))
    tone = "red" if not final["passed"] or failures else "amber" if unverified else "green"
    title = "验收存在失败项" if tone == "red" else "已执行检查通过，仍有未验证要求" if unverified else "已记录的检查通过"
    result = (f'<div class="al-verification {tone}"><div class="al-verification-title">{esc(title)}</div>'
              f'<p>{sum(value is True for value in checks.values())} 项通过 · {len(failures)} 项失败 · {len(unverified)} 项尚未验证</p>'
              '<small>来源：运行时 Evaluator；不等同于 Benchmark 隐藏 Oracle 的完整验收。</small></div>')
    if not compact:
        result += '<div class="al-checks">'
        for key, value in checks.items():
            passed = value is True
            label = "通过" if passed else "失败"
            reason = "Evaluator 已记录为通过" if passed else "Evaluator 已记录为失败；记录未提供更详细的逐项原因"
            result += (f'<div class="al-check"><span class="al-check-icon {"green" if passed else "red"}">{"✓" if passed else "×"}</span>'
                       f'<div><strong>{esc(check_name(key))}</strong><small>{esc(reason)}</small></div><span>{label}</span></div>')
        for item in unverified:
            result += (f'<div class="al-check"><span class="al-check-icon amber">?</span><div><strong>{esc(item)}</strong>'
                       '<small>尚未核验，不能作为已满足的要求。</small></div><span>未验证</span></div>')
        for item in failures:
            if item not in checks:
                result += (f'<div class="al-check"><span class="al-check-icon red">×</span>'
                           f'<div><strong>{esc(check_name(item))}</strong><small>Evaluator failed 列表中的失败记录。</small>'
                           '</div><span>失败</span></div>')
        result += '</div>'
    elif unverified:
        result += '<div class="al-unverified"><strong>尚未核验</strong><ul>' + "".join(
            f'<li>{esc(item)}</li>' for item in unverified) + '</ul></div>'
    return result


def history_rows(items):
    rows = []
    for item in items:
        task, events = item["task"], item["events"]
        ended = [e["created"] for e in events if e["type"] in {"task_completed", "task_failed"}]
        recovery = any(e["type"] in {"task_interrupted", "execution_reconciled", "retry_started"} for e in events)
        rows.append([short(task["goal"], 75), task["id"], timestamp(task["created"]),
                     STATUSES.get(task["status"], (task["status"],))[0],
                     timestamp(ended[-1]) if ended else "未记录",
                     "有重试 / 恢复尝试" if recovery else "未记录恢复"])
    return rows


def uploads(items):
    if not items:
        return '<p class="al-note">支持 .xlsx、.csv、.md；上传后显示真实文件大小。</p>'
    return '<div class="al-upload-list">' + "".join(
        f'<div><span class="al-file-icon">{esc(item["type"].upper())}</span><strong>{esc(item["name"])}</strong><small>{filesize(item["size"])}</small></div>'
        for item in items) + '</div>'


def tool_calls(snapshot):
    """One card per tool_called event, preserving retries sharing a ledger ID."""
    if not snapshot:
        return []
    ledger = {e["id"]: e for e in snapshot["executions"]}
    calls, active = [], {}
    reconciled = {e["payload"].get("execution_id") for e in snapshot["events"]
                  if e["type"] == "execution_reconciled"}
    retries = {}
    for event in snapshot["events"]:
        payload = event["payload"]
        step = payload.get("step_id")
        if event["type"] == "retry_started":
            retries[step] = payload.get("retry", retries.get(step, 0) + 1)
        elif event["type"] == "tool_called":
            execution = ledger.get(payload.get("execution_id"), {})
            call = {"event_id": event["id"], "created": event["created"], "step_id": step,
                    "execution_id": payload.get("execution_id"), "tool": payload.get("tool"),
                    "arguments": execution.get("arguments", {}), "retry": retries.get(step, 0),
                    "result": None, "state": "未记录结束事件"}
            calls.append(call)
            active[step] = call
        elif event["type"] in {"tool_completed", "tool_failed"} and step in active:
            call = active.pop(step)
            call["result"] = payload.get("result")
            call["state"] = "执行成功" if event["type"] == "tool_completed" else "执行失败"
    for call in calls:
        if call["result"] is None and call["execution_id"] in reconciled:
            call["result"] = ledger.get(call["execution_id"], {}).get("result")
            call["state"] = "已对账补登记"
            call["result_source"] = "原调用没有完成事件；以下结果来自恢复后已提交的执行账本。"
    return calls


def tools(snapshot):
    calls = tool_calls(snapshot)
    if not calls:
        return empty("尚无工具调用记录", "调用产生后，参数、返回摘要与重试会按真实事件展示。")
    result = '<div class="al-tools">'
    for call in calls:
        data = (call["result"] or {}).get("data", {})
        positive = (call["result"] or {}).get("success") is True
        tone = "green" if positive else "red" if call["state"] == "执行失败" else "amber"
        summary_parts = []
        if "rows" in data:
            summary_parts.append(f"{data['rows']} 行")
        if "schema" in data:
            summary_parts.append(f"{len(data['schema'])} 列")
        if "text" in data:
            summary_parts.append(f"读取 {len(data['text'])} 字符")
        if data.get("artifact_id"):
            artifact = next((a for a in snapshot["artifacts"] if a["artifact_id"] == data["artifact_id"]), {})
            summary_parts.append(artifact.get("display_name", "产物引用已保存"))
        result += (f'<details class="al-tool"><summary><span class="al-event-dot {tone}"></span>'
                   f'<div><strong>{esc(TOOLS.get(call["tool"], call["tool"]))}</strong>'
                   f'<small>{esc(call["tool"])} · {timestamp(call["created"])}</small></div>'
                   f'<span class="al-call-result">{esc(" · ".join(summary_parts) or call["state"])}</span>'
                   f'<span class="al-pill {tone}">{esc(call["state"])}</span></summary>'
                   f'<div class="al-tool-body"><div class="al-kv"><span>所属步骤</span><code>{esc(call["step_id"])}</code></div>'
                   f'<div class="al-kv"><span>工具重试</span><span>{call["retry"]} 次（来自 retry_started）</span></div>'
                   f'<div class="al-kv"><span>记录耗时</span><span>{duration((call["result"] or {}).get("elapsed"))}</span></div>'
                   f'{human_arguments(call["arguments"])}')
        for field in ("dataset_id", "artifact_id"):
            if data.get(field):
                result += f'<div class="al-kv"><span>输出 {esc(field)}</span><code>{esc(data[field])}</code></div>'
        if (call["result"] or {}).get("error_message"):
            result += f'<div class="al-alert red">{esc(call["result"]["error_message"])}</div>'
        if call.get("result_source"):
            result += f'<p class="al-note">{esc(call["result_source"])}</p>'
        result += json_details("完整参数与返回结果", {"arguments": call["arguments"], "result": call["result"]})
        result += '</div></details>'
    return result + '</div>'


def context(snapshot):
    if not snapshot:
        return empty("尚无上下文状态", "选择任务后显示目标、约束、引用与观察记录。")
    task = snapshot["task"]
    plan = task.get("plan") or {}
    verification = plan.get("verification", {})
    result = '<p class="al-note">依据当前持久化账本重建状态；原始 Prompt、每次压缩前后全文未保存。</p>'
    result += f'<details class="al-context-goal"><summary class="al-form-title">任务目标</summary><p class="al-note">{esc(task["goal"])}</p></details>'
    constraints = []
    for name in verification.get("required_outputs", []):
        constraints.append("交付文件：" + name)
    for name, columns in verification.get("expected_columns", {}).items():
        constraints.append(f"{name} 列顺序：" + " → ".join(columns))
    for name, sheet in verification.get("expected_sheets", {}).items():
        constraints.append(f"{name} 工作表：{sheet}")
    for name, spec in verification.get("expected_order", {}).items():
        directions = spec.get("ascending", True)
        directions = directions if isinstance(directions, list) else [directions] * len(spec["columns"])
        constraints.append(f"{name} 排序：" + " → ".join(
            f"{column} {'升序' if up else '降序'}" for column, up in zip(spec["columns"], directions)))
    constraints += ["报告必要内容：" + value for value in verification.get("report_contains", [])]
    constraints += ["语义要求（验证状态见 Results）：" + value for value in verification.get("semantic_requirements", [])]
    if constraints:
        result += '<strong class="al-form-title">计划中的明确验收约束</strong><ul class="al-constraints">' + "".join(
            f'<li>{esc(value)}</li>' for value in constraints) + '</ul>'
    result += f'<div class="al-kv"><span>当前步骤</span><code>{esc(current_step(snapshot))}</code></div>'
    completed = task.get("completion_order") or [e["payload"].get("step_id") for e in snapshot["events"] if e["type"] == "step_completed"]
    result += f'<div class="al-kv"><span>已完成步骤</span><code>{esc(" → ".join(str(x) for x in completed) or "尚无已完成记录")}</code></div>'
    result += '<details class="al-raw"><summary>已保存的数据集引用 · ' + str(len(snapshot["datasets"])) + '</summary>'
    for ref in snapshot["datasets"]:
        result += (f'<div class="al-ref"><strong>{ref["row_count"]} 行 · {len(ref["schema"])} 列</strong>'
                   f'<code>{esc(ref["dataset_id"])}</code><small class="al-note">{esc(", ".join(ref["schema"]))}</small></div>')
    result += '</details><details class="al-raw"><summary>已生成的产物引用（含未交付） · ' + str(len(snapshot["artifacts"])) + '</summary>'
    for artifact in snapshot["artifacts"]:
        result += f'<div class="al-ref"><strong>{esc(artifact["display_name"])}</strong><code>{esc(artifact["artifact_id"])}</code></div>'
    result += '</details>'
    observations = [e for e in snapshot["events"] if e["type"] in {"tool_completed", "tool_failed"}][-3:]
    if observations:
        result += '<details class="al-raw"><summary>最近工具观察（按事件顺序）</summary>'
        for observation in observations:
            payload = observation["payload"]
            result += json_details(str(payload.get("step_id", "步骤")), payload.get("result", {}))
        result += '</details>'
    contexts = [e for e in snapshot["events"] if e["type"] == "context_built"]
    if contexts:
        latest = contexts[-1]["payload"]
        result += (f'<div class="al-kv"><span>最近上下文</span><span>{latest.get("characters", "未记录")} 字符 · '
                   f'约 {latest.get("estimated_tokens", "未记录")} tokens</span></div>'
                   '<p class="al-note">字符 / 3 估算，不是模型 tokenizer 的实测值。配置预算与实际用量分别展示。</p>')
        result += json_details("上下文状态变化（已记录的长度与步骤）", [
            {"time": timestamp(e["created"]), **e["payload"]} for e in contexts])
    usages = [json.loads(c["usage"]) for c in snapshot.get("charges", []) if c.get("usage")]
    if usages:
        result += (f'<div class="al-kv"><span>API 实际输入</span><span>{sum(u.get("prompt_tokens", 0) for u in usages):,} tokens</span></div>'
                   '<p class="al-note">已返回 usage 的完整请求输入量，包含系统提示与 Schema；不是 Context 子串的精确用量。</p>')
    result += json_details("执行账本与幂等键", [
        {"step_id": e["step_id"], "execution_id": e["id"], "tool": e["tool"],
         "status": e["status"], "idempotency_key": e["idempotency_key"]}
        for e in snapshot["executions"]])
    return result


def recovery(snapshot):
    if not snapshot:
        return empty("尚无恢复记录", "选择任务后查看真实异常、重试、对账与复用事件。")
    events = snapshot["events"]
    actions = [e for e in events if e["type"] in {"retry_started", "task_interrupted", "execution_reconciled", "execution_reused", "plan_revised"}]
    problems = [e for e in events if e["type"] in {"tool_failed", "model_error", "task_failed", "fault_injected"}]
    if not actions and not problems:
        return empty("本次任务未触发恢复", "没有异常或恢复动作事件。正常保存的 Checkpoint 不代表发生过恢复。")
    task = snapshot["task"]
    result = f'<div class="al-kv"><span>当前任务状态</span>{badge(task["status"])}</div>'
    if problems and not actions:
        result += '<p class="al-note">已记录异常或测试故障，尚无恢复动作记录。</p>'
    if task.get("error"):
        result += f'<div class="al-alert red">{esc(task["error"])}</div>'
    for event in events:
        if event not in actions and event not in problems:
            continue
        payload = event["payload"]
        result += f'<div class="al-ref"><strong>{esc(EVENTS.get(event["type"], event["type"]))}</strong><small class="al-note">{timestamp(event["created"])}</small>'
        if payload.get("step_id"):
            result += f'<code>步骤：{esc(payload["step_id"])}</code>'
        if event["type"] == "execution_reconciled":
            result += '<p class="al-note">运行时记录：输出完整性校验后补登记执行账本。</p>'
        elif event["type"] == "execution_reused":
            result += '<p class="al-note">复用已提交的执行结果，未再次执行该工具副作用。</p>'
        elif event["type"] == "retry_started":
            result += f'<p class="al-note">工具重试第 {esc(payload.get("retry", "未记录"))} 次。</p>'
        elif event["type"] == "fault_injected":
            result += f'<p class="al-note">测试故障阶段：{esc(payload.get("phase", "未记录"))}；来源是实验注入记录。</p>'
        elif event["type"] == "tool_failed":
            failure = payload.get("result", {})
            result += f'<p class="al-note">{esc(failure.get("error_type", "未分类"))}：{esc(failure.get("error_message", "未记录原因"))}</p>'
        result += '</div>'
    if snapshot.get("download_error"):
        result += f'<div class="al-alert red">{esc(snapshot["download_error"])}</div>'
    if snapshot["artifacts"]:
        result += '<details class="al-raw"><summary>文件 checksum 登记值与步骤校验状态</summary>'
        for artifact in snapshot["artifacts"]:
            result += (f'<div class="al-ref"><strong>{esc(artifact["display_name"])}</strong>'
                       f'<code>SHA-256：{esc(artifact["checksum"])}</code>'
                       f'<small class="al-note">步骤验证登记：{"通过" if artifact["verified"] else "尚未登记通过"}；当前最终交付物另经下载前校验。</small></div>')
        result += '</details>'
    result += '<details class="al-raw"><summary>幂等键与执行账本 · ' + str(len(snapshot["executions"])) + '</summary>'
    for execution in snapshot["executions"]:
        result += (f'<div class="al-ref"><strong>{esc(execution["tool"])} · {esc(execution["status"])}</strong>'
                   f'<code>执行 ID：{esc(execution["id"])}</code><code>幂等键：{esc(execution["idempotency_key"])}</code></div>')
    return result + '</details><p class="al-note">事件未保存恢复前的完整状态和每次读取的 Checkpoint ID；这里展示已记录动作与当前状态，不补造中间过程。</p>'


def timeline(snapshot):
    if not snapshot:
        return empty("尚无执行轨迹", "选择任务后按事件顺序显示。")
    result = '<div class="al-trace">'
    for event in snapshot["events"]:
        payload, kind = event["payload"], event["type"]
        detail = []
        if payload.get("step_id"):
            detail.append("步骤 " + str(payload["step_id"]))
        if kind == "tool_called":
            detail.append(TOOLS.get(payload.get("tool"), payload.get("tool", "")))
        if kind == "context_built":
            detail.append(f'{payload.get("characters", "未记录")} 字符 · 约 {payload.get("estimated_tokens", "未记录")} tokens（估算）')
        if kind == "model_called":
            usage = payload.get("usage")
            detail.append("模型 " + str(payload.get("model", "未记录")))
            if usage:
                detail.append(f'输入 {usage.get("prompt_tokens", "未记录")} / 输出 {usage.get("completion_tokens", "未记录")} tokens')
            if payload.get("elapsed") is not None:
                detail.append("请求耗时 " + duration(payload["elapsed"]))
        if kind == "plan_revised":
            detail.append("计划版本 " + str(payload.get("version", "未记录")))
        if kind in {"tool_completed", "tool_failed"}:
            tool_result = payload.get("result", {})
            if tool_result.get("data", {}).get("rows") is not None:
                detail.append(str(tool_result["data"]["rows"]) + " 行数据")
            if tool_result.get("error_message"):
                detail.append(tool_result["error_message"])
        if kind == "fault_injected":
            detail.append("实验注入 · " + str(payload.get("phase", "未记录")))
        result += (f'<details class="al-trace-event"><summary><strong>{esc(EVENTS.get(kind, kind))}</strong>'
                   f'<time>{timestamp(event["created"])}</time><p>{esc(" · ".join(detail))}</p></summary>'
                   f'{json_details("完整事件数据", payload)}</details>')
    return result + '</div>'


def checkpoint(snapshot):
    data = (snapshot or {}).get("checkpoint")
    if not data:
        return empty("尚无 Checkpoint 记录", "只有实际持久化后才显示快照元信息。")
    if data.get("unavailable"):
        return f'<p class="al-note">{esc(data["unavailable"])}</p>'
    metadata = data.get("metadata", {})
    result = '<p class="al-note">只读查询 LangGraph SQLite；显示最后持久化记录，不等同于某次恢复读取的快照。</p>'
    result += human_arguments({"Checkpoint ID": data["checkpoint_id"],
                               "父 Checkpoint": data.get("parent_checkpoint_id") or "无",
                               "Graph step": metadata.get("step", "未记录"),
                               "持久化来源": metadata.get("source", "未记录")})
    return result + json_details("原始 Checkpoint 元信息", data)
