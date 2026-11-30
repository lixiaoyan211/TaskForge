"""Gradio workbench; execution, schemas, storage and tools remain unchanged."""
import functools
import hashlib

import gradio as gr

from .presentation import views
from .presentation.controller import UIService, safe_task_id, snapshot_fingerprint, uploaded_files
from .presentation.downloads import named_download_path
from .presentation.styles import CSS, LIGHT_JS, TASK_URL_JS
from .runtime import AgentLoop


HEADER = '<div class="al-header"><div class="al-brand"><span class="al-logo">A</span><div><strong>AgentLoop</strong><small>可靠执行 · 可观察 · 可验证</small></div></div><span class="al-local">本地 Harness 工作台</span></div>'


def build_ui(app: AgentLoop):
    service = UIService(app)
    theme = gr.themes.Soft(primary_hue="blue", neutral_hue="slate", font=["Segoe UI", "Microsoft YaHei", "sans-serif"])
    legacy = int(gr.__version__.split(".")[0]) < 6
    options = {"theme": theme, "css": CSS, "js": LIGHT_JS} if legacy else {}
    with gr.Blocks(title="AgentLoop · Harness 工作台", analytics_enabled=False, fill_width=True, **options) as ui:
        selected_id = gr.State("")
        fingerprint = gr.State("")
        history_state = gr.State([])
        storage_key = hashlib.sha256(str(app.store.home).encode()).hexdigest()[:16]
        saved_id = gr.BrowserState("", storage_key="agentloop-task-" + storage_key,
                                  secret="agentloop-local-ui-" + storage_key)
        gr.HTML(HEADER, elem_id="al-header")
        with gr.Tabs(selected="workspace", elem_id="al-pages") as pages:
            with gr.Tab("任务工作台", id="workspace"):
                gr.HTML(views.heading("WORKSPACE", "把任务交给 Agent，把过程留在记录里。", "上传办公文件，用自然语言描述目标。执行计划、工具反馈与交付结果都可追溯。"))
                with gr.Row(equal_height=False):
                    with gr.Column(scale=7, min_width=360, elem_classes="al-surface"):
                        gr.HTML('<div class="al-form-title">01　添加输入文件</div>')
                        files = gr.File(label="拖入或选择 Excel、CSV、Markdown", file_count="multiple",
                                        file_types=[".xlsx", ".csv", ".md"], type="filepath", height=175)
                        file_info = gr.HTML(views.uploads([]))
                        gr.HTML('<div class="al-form-title">02　描述你需要的结果</div>')
                        goal = gr.Textbox(label="任务要求", show_label=False, lines=5,
                            placeholder="例如：关联商品表与库存表，保留各仓库明细，生成 inventory.xlsx。")
                        with gr.Row():
                            example1 = gr.Button("合并与统计", size="sm")
                            example2 = gr.Button("关联库存", size="sm")
                            example3 = gr.Button("整理文档", size="sm")
                        start = gr.Button("开始执行 →", variant="primary", size="lg")
                        gr.HTML('<p class="al-note">开始后创建新任务并调用已配置的模型。输入文件保持只读，结果以独立产物交付。</p>')
                    with gr.Column(scale=3, min_width=250, elem_classes="al-sidebar"):
                        gr.HTML('<h3>一次任务，完整可追溯</h3><ol><li><strong>生成计划</strong><br>查看实际步骤、工具及依赖。</li><li><strong>受控执行</strong><br>每次调用与返回都有记录。</li><li><strong>验证交付</strong><br>分清检查通过、失败与未验证。</li></ol><p>查看已有任务无需重新执行。前往「历史任务」打开记录，或在执行监控中粘贴任务 ID。</p>')
            with gr.Tab("执行监控", id="monitor"):
                with gr.Row(elem_classes="al-task-controls"):
                    task_id_input = gr.Textbox(label="任务 ID", placeholder="粘贴任务 ID，或从历史任务选择", scale=6, min_width=260, elem_id="al-task-id", buttons=["copy"])
                    open_button = gr.Button("打开任务", scale=1, min_width=95)
                    refresh_button = gr.Button("刷新", scale=1, min_width=75)
                    resume_button = gr.Button("恢复执行", interactive=False, scale=1, min_width=95)
                    cancel_button = gr.Button("取消任务", interactive=False, scale=1, min_width=95)
                summary = gr.HTML(views.summary(None))
                stats = gr.HTML("")
                with gr.Tabs(elem_id="al-details"):
                    with gr.Tab("执行概览 · Overview"):
                        with gr.Row(equal_height=False):
                            with gr.Column(scale=7, min_width=360, elem_classes="al-surface"):
                                gr.HTML('<div class="al-form-title">Task Planning　执行步骤</div>')
                                plan = gr.HTML(views.planning(None))
                            with gr.Column(scale=4, min_width=280, elem_classes="al-surface"):
                                gr.HTML('<div class="al-form-title">Verification　验收概况</div>')
                                verdict_small = gr.HTML(views.verification(None, True))
                                gr.HTML('<div class="al-form-title">Artifacts　最终交付物</div>')
                                overview_artifact_note = gr.HTML(artifact_message([]))
                                overview_files = artifact_downloads()
                    with gr.Tab("Harness Trace"):
                        with gr.Row(equal_height=False):
                            with gr.Column(scale=7, min_width=360, elem_classes="al-surface"):
                                gr.HTML('<div class="al-form-title">Tool Execution　工具调用链路</div>')
                                tool_cards = gr.HTML(views.tools(None))
                            with gr.Column(scale=5, min_width=300, elem_classes="al-surface"):
                                gr.HTML('<div class="al-form-title">Context Management　上下文状态</div>')
                                context_panel = gr.HTML(views.context(None))
                        with gr.Row(equal_height=False):
                            with gr.Column(scale=7, min_width=360, elem_classes="al-surface"):
                                gr.HTML('<div class="al-form-title">Harness Timeline　完整执行轨迹</div>')
                                timeline = gr.HTML(views.timeline(None))
                            with gr.Column(scale=5, min_width=300, elem_classes="al-surface"):
                                gr.HTML('<div class="al-form-title">Recovery　异常与恢复</div>')
                                recovery_panel = gr.HTML(views.recovery(None))
                                gr.HTML('<div class="al-form-title">Checkpoint　持久化信息</div>')
                                checkpoint_panel = gr.HTML(views.checkpoint(None))
                        with gr.Accordion("高级详情 · 原始计划与执行记录", open=False):
                            raw_plan = gr.JSON(label="Planner 原始计划")
                            raw_snapshot = gr.JSON(label="任务、调用、事件、数据集、产物与评估记录")
                    with gr.Tab("交付与验收 · Results"):
                        with gr.Row(equal_height=False):
                            with gr.Column(scale=4, min_width=280, elem_classes="al-surface"):
                                gr.HTML('<div class="al-form-title">Artifacts　最终交付物</div>')
                                result_artifact_note = gr.HTML(artifact_message([]))
                                result_files = artifact_downloads()
                            with gr.Column(scale=7, min_width=360, elem_classes="al-surface"):
                                gr.HTML('<div class="al-form-title">Verification　逐项验证</div>')
                                verdict = gr.HTML(views.verification(None))
                                with gr.Accordion("Evaluator 原始 JSON", open=False):
                                    raw_verdict = gr.JSON(label="最终验收原始记录")
            with gr.Tab("历史任务", id="history") as history_tab:
                gr.HTML(views.heading("TASK HISTORY", "每一次执行，都有据可查。", "按任务 ID 或要求摘要搜索。选择记录即可查看执行详情和历史交付物。"))
                with gr.Row():
                    search = gr.Textbox(label="搜索任务", placeholder="任务 ID / 关键词", scale=5)
                    status_filter = gr.Dropdown(label="状态", choices=[("全部", "全部"), *[(v[0], k) for k, v in views.STATUSES.items() if k in {"pending", "running", "interrupted", "completed", "failed", "cancelled"}]], value="全部", scale=2)
                    history_refresh = gr.Button("查询记录", scale=1)
                history_count = gr.HTML("")
                table = gr.Dataframe(headers=["任务要求", "任务 ID", "创建时间（北京时间）", "当前状态", "结束时间（有事件记录）", "重试 / 恢复"], value=[], interactive=False, datatype="str", type="array", wrap=True, max_height=520, column_widths=[340, 245, 165, 85, 165, 140], label="点击任意任务行打开详情")
                with gr.Row():
                    history_picker = gr.Dropdown(label="选择任务", choices=[], scale=6, filterable=True)
                    history_open = gr.Button("查看执行详情 →", scale=1)
        notice = gr.Markdown("", elem_id="al-notice")
        gr.HTML('<div class="al-footnote">AgentLoop · 本地执行与持久化记录 · 未记录的数据不会补造 · 时间显示为北京时间</div>')
        timer = gr.Timer(2)

        panels = [summary, stats, plan, verdict_small, verdict, tool_cards, context_panel,
                  recovery_panel, timeline, checkpoint_panel, overview_files, raw_plan, raw_verdict, raw_snapshot,
                  result_files, overview_artifact_note, result_artifact_note]
        refresh_outputs = [*panels, fingerprint, start, resume_button, cancel_button]
        open_outputs = [selected_id, saved_id, task_id_input, pages, *refresh_outputs, notice]

        def render_values(snapshot):
            items = snapshot["deliveries"]
            paths = [named_download_path(item["path"], item["name"], item["checksum"], overview_files.GRADIO_CACHE)
                     for item in items]
            # Direct outputs work for queue=False Timer callbacks, without a second
            # gr.render / State.change event that may leave stale empty file panels.
            downloads = paths or None
            return [views.summary(snapshot), views.statistics(snapshot), views.planning(snapshot),
                    views.verification(snapshot, True), views.verification(snapshot), views.tools(snapshot),
                    views.context(snapshot), views.recovery(snapshot), views.timeline(snapshot), views.checkpoint(snapshot),
                    downloads, snapshot["task"]["plan"], snapshot["task"]["final"],
                    {k: v for k, v in snapshot.items() if k != "deliveries"}, list(paths) or None,
                    artifact_message(items), artifact_message(items)]

        def refresh(identifier, previous):
            if not identifier:
                return [gr.skip()] * (len(panels) + 1) + [gr.update(interactive=not service.busy()), gr.update(interactive=False), gr.update(interactive=False)]
            try:
                snapshot = service.snapshot(safe_task_id(identifier))
                stamp = snapshot_fingerprint(snapshot)
                values = [gr.skip()] * len(panels) if stamp == previous else render_values(snapshot)
                task = snapshot["task"]
                resumable = task["status"] == "interrupted" and task["options"]["variant"] not in {"B0", "no_recovery"} and not service.busy()
                cancellable = task["status"] in {"running", "pending"} and not snapshot["cancel_requested"]
                return [*values, stamp, gr.update(interactive=not service.busy()),
                        gr.update(interactive=resumable), gr.update(interactive=cancellable)]
            except (KeyError, ValueError, OSError) as exc:
                raise gr.Error("无法读取任务：" + str(exc)) from exc

        def open_task(identifier):
            identifier = safe_task_id(identifier)
            return [identifier, identifier, identifier, gr.update(selected="monitor"),
                    *refresh(identifier, ""), "正在查看已有记录；刷新与下载不会重新调用模型。"]

        def launch(goal, files):
            try:
                return open_task(service.start(goal, files))
            except (ValueError, OSError) as exc:
                raise gr.Error(str(exc)) from exc

        def resume(identifier):
            try:
                return service.resume(safe_task_id(identifier)), ""
            except (ValueError, KeyError) as exc:
                raise gr.Error(str(exc)) from exc

        def cancel(identifier):
            try:
                return service.cancel(safe_task_id(identifier)), ""
            except (ValueError, KeyError) as exc:
                raise gr.Error(str(exc)) from exc

        def load(stored_id, request: gr.Request):
            identifier = request.query_params.get("task") or stored_id
            if not identifier:
                return [gr.skip()] * len(open_outputs)
            try:
                return open_task(identifier)
            except (ValueError, KeyError, gr.Error):
                return [gr.skip()] * (len(open_outputs) - 1) + ["上次选择的任务不可用，请从历史任务重新选择。"]

        def history(query, status):
            rows = views.history_rows(service.history(query, status))
            choices = [(f"{row[3]} · {views.short(row[0], 45)} · {row[1][:8]}", row[1]) for row in rows]
            return rows, rows, gr.update(choices=choices, value=None), f'<p class="al-note">共 {len(rows)} 条匹配记录 · 完成时间缺失时标为未记录。</p>'

        def select_history(rows, evt: gr.SelectData):
            row = evt.row_value if evt.row_value is not None else rows[evt.index[0]]
            return open_task(row[1])

        def persist(event):
            # gr.State is server-side; the visible ID is available to client JS.
            event.then(fn=None, inputs=task_id_input, outputs=None, js=TASK_URL_JS)

        persist(start.click(launch, [goal, files], open_outputs, trigger_mode="once", concurrency_limit=1, concurrency_id="ui-actions", api_name="submit_task"))
        persist(open_button.click(open_task, task_id_input, open_outputs, api_name="open_task"))
        persist(task_id_input.submit(open_task, task_id_input, open_outputs, api_name=False))
        persist(history_open.click(open_task, history_picker, open_outputs, api_name=False))
        persist(table.select(select_history, history_state, open_outputs, api_name=False))
        persist(ui.load(load, saved_id, open_outputs, api_name=False))
        refresh_button.click(refresh, [selected_id, fingerprint], refresh_outputs, show_progress="hidden", api_name="refresh_task")
        timer.tick(refresh, [selected_id, fingerprint], refresh_outputs, show_progress="hidden", queue=False, api_name=False)
        resume_button.click(resume, selected_id, [notice, fingerprint], concurrency_id="ui-actions", api_name="resume_task")
        cancel_button.click(cancel, selected_id, [notice, fingerprint], queue=False, api_name="cancel_task")
        files.change(lambda values: views.uploads(uploaded_files(values)), files, file_info, api_name=False)
        examples = ["合并上传的销售表，按 region 汇总 sales，生成汇总 Excel 和分析报告。", "根据 product_id 关联商品表与库存表，保留各仓库明细，输出 inventory.xlsx。", "提取 Markdown 中的项目表格，筛选进行中的项目并生成 Markdown 报告。"]
        for button, value in zip([example1, example2, example3], examples):
            button.click(lambda text=value: text, outputs=goal, api_name=False)
        for trigger in (history_refresh.click, search.submit, status_filter.change, history_tab.select):
            trigger(history, [search, status_filter], [table, history_state, history_picker, history_count], show_progress="hidden", api_name=False)

    if not legacy:
        ui.launch = functools.partial(ui.launch, theme=theme, css=CSS, js=LIGHT_JS, footer_links=[])
    ui._agentloop_service = service
    ui._agentloop_callbacks = {"refresh": refresh, "open_task": open_task, "launch": launch,
                              "history": history, "load": load, "resume": resume, "cancel": cancel,
                              "fingerprint_index": len(panels)}
    return ui


def artifact_message(items):
    if not items:
        return views.empty("尚无最终交付物", "任务完成并通过对应校验后，可在此下载。")
    return f'<p class="al-note">{len(items)} 个交付文件 · 后端路径与 checksum 已校验 · 点击文件名下载</p>'


def artifact_downloads():
    return gr.File(label="最终交付物", file_count="multiple", interactive=False,
                   show_label=False, elem_classes="al-artifact-card")
