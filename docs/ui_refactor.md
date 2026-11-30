# Harness 可观测性工作台

后续真实任务发现并修复了“任务完成但文件列表仍为空”的刷新问题。当前下载区改为稳定的原生 File 输出，由 Timer 直接更新，详见 [交付物刷新修复](ui_delivery_fix.md)。下文关于 gr.DownloadButton 和手动动态 render 的描述属于初版实现记录。

本页及 ui_validation.json 记录 UI 重构阶段的验证快照。此后新增的 V2.0.2 日期验收修订属于独立评测变更，见 [V2 协议](benchmark_protocol_v2.md) 与 [修订报告](experiment_report_v202.md)；下文“只有 ui.py 哈希改变”是 UI 阶段的历史核对结果，不代表后续当前源码仍只有这一处差异。

本次只调整 Gradio 展示与事件绑定，新增展示层辅助模块。Runtime、LangGraph、Pydantic 模型、SQLite 表结构、工具、Checkpoint、恢复和产物物理路径均未修改；没有新增依赖。

## 改造前检查与接口映射

原 `agentloop/ui.py` 是一个三列 Blocks：左列上传、任务要求和操作；中右列直接显示任务、计划与事件 JSON，下方下载文件。提交和恢复通过单线程池调用 Runtime，Timer 每两秒查询，历史任务依赖手动粘贴 ID。

| 界面操作 / 展示 | 原有后端与真实数据来源 |
| --- | --- |
| 上传与新建 | 原生 `gr.File` → `AgentLoop.create(goal, paths)`；保持复制输入及 Manifest 校验 |
| 开始执行 | 单线程 UIService → 原 `AgentLoop.run(id)` |
| 打开 / 刷新 | 原 `AgentLoop.inspect(id)` → task、events、executions、datasets、artifacts |
| 恢复 | 原 `AgentLoop.run(id, resume=True)`；只向已中断、允许恢复的任务开放 |
| 取消 | 原 `AgentLoop.cancel(id)`；显示已请求，直到真实状态改变 |
| 历史查询 | 既有 `Store.list('task')`、`Store.events(id)`；不新增表 |
| 计划与进度 | `task.plan.steps`、`task.steps`，完成数不等同于最终验收成功 |
| 工具调用 | 每次 `tool_called` 与 `tool_completed/failed` 事件；账本提供解析后的参数和执行 ID |
| Context | goal、verification、completion_order、引用、最近工具观察、context_built 长度记录 |
| Recovery / 幂等 | 中断、故障、重试、复用、对账事件，以及既有 execution.idempotency_key |
| Checkpoint | 对既有 checkpoints.db 只读查询最后一条根快照元信息；不反序列化或改写快照 |
| 模型 Token | 既有 charges.usage；没有 usage 不补零伪装实测 |
| 结果验收 | task.final 的 checks / failed / unverified；高级详情保留 evaluation 记录 |
| 下载 | 原 `AgentLoop.delivery_paths(id)` 校验后的路径 → 原生 `gr.DownloadButton` |

## 页面结构

1. **任务工作台**：多文件拖拽、真实文件名 / 格式 / 大小、原生移除按钮、自然语言输入、示例与提交。任务创建后跳转执行监控。界面按钮及服务层检查防止重复提交，并沿用后端 runner.lock 检测其他进程占用。
2. **执行监控**：打开 ID、刷新、恢复、取消；顶部统计只读取真实记录，每两秒刷新，记录不变时跳过面板更新以保留展开状态。
   - **执行概览**：动态步骤列表，展开查看工具、依赖与输入引用；验收概况；原始文件名交付卡片。
   - **Harness Trace**：逐次工具调用卡片、Context 状态、完整事件时间线、异常 / 恢复、Checkpoint；幂等键在上下文和恢复详情中。原始计划和完整快照默认折叠。
   - **交付与验收**：文件下载、逐项检查、未验证要求；原始 Evaluator JSON 默认折叠。
3. **历史任务**：ID / 要求关键词搜索、状态过滤、创建和有记录的结束时间、恢复标记；点击任务行或选择任务进入监控。终止时间没有事件依据时显示“未记录”。

URL 的 `?task=<id>` 与 BrowserState 保存所选任务；页面刷新后重新读取持久化状态。尚未提交的文件和任务草稿不作为恢复对象。

所有外部文本在自定义 HTML 中转义；没有将文件、单元格或日志里的内容当成前端指令执行。浅色主题、白卡片、蓝色主色，宽屏双列、较窄屏幕自动换行。Gradio 6 的主题与样式通过 launch 注入，CLI 仍使用原来的 build_ui / launch 入口。

## 展示边界与尚缺少的数据

- **没有原始 Prompt / 每次压缩前后全文快照**：Context 页面明确说明是基于持久化账本重建，展示已有长度与步骤事件，不冒充完整 Prompt 追踪。
- **没有每次恢复精确读取的 Checkpoint ID、恢复前后完整状态快照**：显示最后持久化的 ID、父 ID、graph step / source 和已记录恢复动作；不能把这些拼成未记录的恢复过程。
- **没有逐文件逐次对账的详细子事件**：显示运行时已记录的补登记 / 复用事件、登记 checksum、步骤验证标记；最终交付物经过原下载前完整性校验。历史校验通过与当前文件完整性错误分开展示。
- **最终验收通常只有布尔检查结果**：原因标为“Evaluator 已记录为通过 / 失败”；记录未提供详细原因时明确说明。`passed=true` 且有 unverified 时使用黄色警示，仍列出所有未核验内容。
- **Context Token 是字符 / 3 的估算**；API usage 是完整模型请求的实测，两者分开标注。请求没有 usage 则不显示假 Token；累计耗时沿用 active_seconds，排除停机等待，不能当作墙钟总时间。
- **没有 Benchmark Oracle 的任务内绑定展示**：Results 显示运行时 Evaluator，明确不同于隐藏 Oracle；正式实验仍从原报告查看。
- **执行中的工具缺少结束事件时没有准确最终耗时**：显示未记录；对账补登记的结果注明来自恢复后账本。
- **P2 按要求暂缓**：DAG 编辑器、多任务并行、实时 Token 曲线、多 Agent 展示。

## 修改文件清单

| 文件 | 作用 |
| --- | --- |
| agentloop/ui.py | 三页面 Blocks、事件绑定、任务选择持久化、原生下载组件 |
| agentloop/presentation/__init__.py | 展示层包入口 |
| agentloop/presentation/controller.py | UI 线程池、原后端委托、只读快照和历史格式化 |
| agentloop/presentation/views.py | 计划、调用、Context、Recovery、时间线、验收 HTML |
| agentloop/presentation/styles.py | 浅色主题 CSS、响应式布局、URL 选择辅助 JS |
| scripts/preview_ui.py | 独立端口预览，避免替换用户原有服务 |
| tests/test_ui.py | 展示层、操作及真实恢复回归 |
| README.md / docs/implementation_status.md / docs/ui_refactor.md / docs/ui_validation.json | 新界面使用、当前状态、交付说明与验证结果 |
| docs/ui/*.png | 实际浏览器验收截图 |

## 验证

分阶段执行：P0 的 9 项界面测试通过后实现 P1；P1 的 13 项测试全部通过，再执行全量回归：82 passed、1 skipped。随后新增原生动态下载组件 / HTTP 路由的回归测试，通过；最后再次运行全部 UI 测试。具体最终结果见 `docs/ui_validation.json`。

UI 测试使用受控 FixturePlanner 驱动真实 Runtime、文件和 SQLite，不发生模型费用，不能据此声称模型性能提高。覆盖：

- 新任务提交、重复提交拦截、其他进程锁占用；真实执行中的进度、取消请求与取消状态。
- ID / 关键词 / 状态历史查询、真实结束事件时间；URL / BrowserState 选择恢复和未变化刷新。
- 两份原始命名交付物、真实大小；损坏产物禁止下载且保留历史验收事实。
- 同幂等键多次工具尝试分开展示；无异常任务没有虚构恢复；Context 引用和 Checkpoint 读取。
- **真实子进程 after_publish 崩溃**后通过 UIService 恢复、对账补登记，完成后仍只有 7 个执行记录和 2 个产物；已完成任务禁止再次恢复。
- 用户文本与 JSON 的 HTML 转义。

浏览器验证使用已有真实模型任务，不重新调用模型：浅色工作台、概览、Trace、Results、未验证警示、历史精确搜索及点击跳转、页面重载恢复同一任务、1440 / 780 px 响应式布局，以及真实 after_publish 对账事件和最后 Checkpoint 信息。原生动态下载组件的两个文件通过 HTTP 路由 / checksum 测试；运行中的真实模型任务 Excel（5019 B）和 Markdown（543 B）下载路由均为 HTTP 200，SHA-256 与后端登记一致。浏览器下载事件自动化曾超时，没有把它当作已在浏览器成功保存文件的证据。

## 启动

常规启动：

```powershell
.\.venv\Scripts\agentloop.exe ui
```

若 7860 仍运行旧版进程，需要先在那个终端 Ctrl+C，再运行上述命令。也可保留旧服务，启动新版独立预览：

```powershell
.\.venv\Scripts\python.exe scripts/preview_ui.py --port 7861
```

在执行监控输入已有任务 ID，或打开 `http://127.0.0.1:7861/?task=<id>`。查看历史无需 API Key；提交新的自然语言任务会使用原配置和预算。

## 与冻结实验的关系

原冻结清单包含 ui.py，因此 UI 重构后原 `scripts/check_freeze.py` 会如实报告 UI 哈希变化；未改写旧冻结描述符或实验结果。改造前保留完整冻结文件归档 `.agentloop/releases/v2.0.1-experiment-frozen.zip`，不包含 .env / API Key。

`docs/ui_validation.json` 列出冻结文件差异；预期只有 agentloop/ui.py。新 UI 是实验完成后的展示更新，不能宣称整份新源码与原实验冻结哈希完全一致。需要重跑正式冻结实验时应在独立目录使用原归档版本及原冻结校验。
