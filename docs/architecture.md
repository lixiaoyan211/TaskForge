# 架构与恢复协议

```mermaid
flowchart TD
    A[用户目标与 Manifest] --> B[Planner 生成 DAG]
    B --> C[验证计划]
    C --> D[Runtime 选择步骤并绑定引用]
    D --> E[Registry 参数与权限校验]
    E --> F[可终止的工具子进程]
    F --> G[发布凭据与不可变输出]
    G --> H[Step Evaluator]
    H --> I[Runtime 更新账本]
    I -->|还有步骤| D
    H -->|临时失败| E
    H -->|参数或验证失败| J[Planner 修订未完成部分]
    J --> D
    I -->|全部完成| K[Final Evaluator]
    K -->|通过| L[当前计划交付清单]
    K -->|有限修复| J
```

所有箭头由 LangGraph 条件边实现。Runtime 没有 while 调度循环。Planner 中有限的结构化输出修正属于模型协议校验，不是任务调度。

## 职责

- Planner：DAG 与修订。完成步骤不可删除或修改；验收条件不可弱化。重算使用新的步骤 ID。
- Runtime：选择依赖满足的首个步骤、绑定引用、预算、账本和恢复。
- Registry：Pydantic 参数、工具子进程、异常与发布协议。
- Evaluator：只返回检查结果；Runtime 唯一负责业务状态提交。
- LangGraph：节点及状态跳转，SQLite Checkpoint 保存轻量引用。

模型每个新步骤仅绑定当前工具参数，不能换工具或修改输入数据集 ID。已绑定参数在执行前持久化，重放不再请求模型。输入内容和工具观察明确标记为不可信数据，不具有用户指令权限。

参数绑定使用动态配置 schema，显式排除 dataset_id、dataset_ids、artifact_id、left_id、right_id；模型只填写筛选、格式、文件名等配置，程序保留 Runtime 已解析的引用。只有引用、没有配置的工具步骤不请求模型复述 ID。Runtime 仍保留引用一致性检查，不允许其他执行实现越权换源。

任务保存 completion_order 列表和步骤完成时间。上下文按实际完成顺序取近期记录，不依赖会被 JSON 序列化排序的字典键。恢复旧任务时可从 step_completed 事件重建顺序；重复节点提交不会重复追加完成项。

最终验收区分约束类型：report_contains 仅用于 Markdown 文本；expected_columns 按文件名约束有序列；expected_sheets 约束 Excel 工作表。计划若给 Excel-only 任务设置 Markdown 文本验收，会在执行前被拒绝并进入有限计划修正，而不是执行后无限重规划。

## 数据存储

业务 SQLite 使用 `records(kind,id,task_id,payload,updated)` 存储类型化对象，`events` 存储可追踪事件，`charges` 管理共享预算。采用通用 JSON 记录表简化首版迁移；TaskPlan、工具输入、数据集和产物由 Pydantic 校验。未来可按查询压力拆为独立表。

每任务目录有 inputs、datasets、temp、artifacts。DatasetRef 指向 Parquet 及 JSON 元信息，各自有 SHA-256。元信息记录 Arrow schema、null counts、行数、父数据集和创建执行。完整数据不进入 Checkpoint 或模型上下文。

## 发布与崩溃一致性

执行记录预先分配稳定执行 ID、数据集／产物 ID 和路径。子进程只生成暂存内容；主进程写 receipt，receipt 列出所有源路径、目标路径、checksum、数据集／产物记录和 ToolResult。

输出使用同卷硬链接原子发布；目标已存在时必须校验一致，不能覆盖。输入和暂存目录不向用户暴露修改工具。此实现需要工作目录所在文件系统支持同卷硬链接；不支持时明确失败，不降级为覆盖式写入。

发布后业务 SQLite 单事务登记数据集／产物和执行成功。步骤验证与步骤提交在后续节点完成；即使此时崩溃，重放也通过执行幂等键复用结果。

| 崩溃位置 | 恢复行为 |
|---|---|
| receipt 之前 | 丢弃该执行私有暂存目录，重新执行 |
| receipt 之后、发布之前 | 校验暂存文件，完成发布和登记 |
| 部分文件已发布 | 校验已有文件，补发其余文件 |
| 已发布、未登记 | 校验 receipt，补登记 |
| 已登记、未 Checkpoint | 复用执行结果，不重复工具副作用 |
| 步骤已提交、未 Checkpoint | 从账本确认完成状态，后续步骤继续 |
| 已登记文件丢失或损坏 | 一致性错误终止，不静默重算 |

保留 receipt 作为对账依据。正式产物以 ID 命名不可变；当前交付清单对展示名采用最后一个逻辑写入者，旧产物保留用于审计。不能以此声称任意外部副作用的 exactly-once 或突然断电下所有硬件缓存的持久性保证。

## 限制与并发

FileLock 防止同时执行和重复恢复；控制表单独记录取消，避免模型请求后的状态保存覆盖取消意图。工具超时直接终止子进程。任务时限累计节点活跃时间，当前节点还受工具／模型时限约束；不是精确的硬实时截止。进程突然终止前未提交的节点耗时可能少记。

参考：[LangGraph SQLite Checkpointer](https://reference.langchain.com/python/langgraph.checkpoint.sqlite/SqliteSaver)、[LangGraph 副作用与重试](https://github.com/langchain-ai/docs/blob/main/src/oss/langgraph/fault-tolerance.mdx)、[DeepSeek JSON 模式](https://api-docs.deepseek.com/guides/json_mode/)。
