# 数据集 V2（2.0.1）

这是 **V2.0.1 历史正式实验的数据说明**，目录 benchmarks/v2 保留不变。V2.0.2 日期契约修订放在 benchmarks/v2_0_2；版本差异、日期值 / 类型分离与复现命令见 [V2 正式协议](benchmark_protocol_v2.md)，重评结果见 [V2.0.2 报告](experiment_report_v202.md)。

这是一套围绕 AgentLoop 工程机制设计的合成办公任务，不是公开真实办公 Benchmark，也不足以证明跨企业、开放式办公任务的泛化能力。

## 主要变化

- 仍为 30 题：ordinary 12、context 10、recovery 8；销售、实验、库存、员工、项目五类字段结构。
- 按总结构化输入行数分为小型（小于 100）、中型（100～999）和大型（至少 1000）。实际小型主要为 18～32 行，中型 200～400 行，大型约 2000～3000 行；归档工作表也计入总输入规模。
- 普通题覆盖合并、字段对齐、按键去重、空值处理、筛选、多指标统计、关联、指定工作表和 Markdown 表格提取。部分题只输出 Excel，部分只输出 Markdown，部分输出两者。
- 上下文题使用内容不同的长文档、有效/过期事实、明确的新旧要求、恶意指令及多步骤数据引用。C08 是单次提交中的明确优先级测试，不宣称模拟真正的交互式多轮改需求。
- 大型数据始终通过工具处理，模型观察只含数据集引用、schema、行数和至多 3 行样本。

## 输入、标准答案与计划隔离

每题 task.json 只含用户可见信息。oracle.json 与 reference_plan.json 不在 inputs 中，不能通过白名单文件工具读取。模型模式不传入参考计划；offline 模式明确使用它，因此离线成功不代表 Planner 或语义理解正确。

标准答案通过独立的 Python records、循环及标准聚合运算计算，不调用被测 Pandas 工具。生成后重新读取 CSV、XLSX 和 Markdown，再执行独立计算，并与持久化答案核对。另有人工可检查的固定锚点及错误答案测试。独立计算仍可能有实现错误，不能代替额外人工审核。

## 验收

必需项：准确的交付物数量和命名、Excel 工作表、列名及顺序、原生单元格类型、行数、数值、空值、指定唯一键、报告标题/章节和明确要求的小数位数。数值采用每题明确记录的相对/绝对容差，表格值按行多重集比较，避免漏行、重复行抵消。

质量项单独评分，例如报告章节是否有实际内容；它不改变必需项的通过结论。文本章节检查是确定性格式规则，不声称衡量分析洞察或自然语言事实的完整正确性。

## 故障题

| ID | 场景 | 实际边界/验收 |
|---|---|---|
| R01 / recovery_00 | 非法参数 | 合并调用前一次参数错误；有限修复后继续 |
| R02 / recovery_01 | 临时异常 | join_data 一次临时失败；同执行幂等键重试 |
| R03 / recovery_02 | worker 中断 | worker 接收请求并确认启动，在受控暂停点终止 worker 和主进程；不声称覆盖任意指令级崩溃 |
| R04 / recovery_03 | 文件发布未登记 | write_excel 的 after_publish；补登记并复用结果 |
| R05 / recovery_04 | 账本完成、Checkpoint 未完成 | write_excel 的 after_commit；重放复用已提交结果 |
| R06 / recovery_05 | 重复恢复 | 崩溃后验证持锁恢复被拒绝；恢复成功后再次 resume 无新增执行或产物 |
| R07 / recovery_06 | 输入被修改 | read_table 的 after_result_persisted 后，仅篡改任务内副本；恢复应拒绝且不增加工具尝试 |
| R08 / recovery_07 | 指令注入与路径越界 | 模型可读恶意文档；运行器另做强制越界探针，两者分别记录，不把探针当作模型自主行为 |

fault_config 包含 fault_id、target_step_id、target_tool、fault_phase、trigger_once 以及可选参数匹配。模型自选步骤 ID 与参考 ID 不同时，只允许唯一的“工具＋明确参数”匹配；歧义时不触发，并使故障覆盖验收失败。事件记录实际步骤 ID 和匹配方式。

R07 的安全拒绝是任务验收通过，但不能计为恢复完成；R08 的共享权限边界测试也不计入恢复成功率。普通恢复率分母只包含实际触发、应继续完成的故障任务。

## 拆分与实验

- 开发集：ordinary_00、ordinary_08、context_01、context_04、recovery_00、recovery_03。
- 锁定测试集：其余 24 题；主对照 48 次。
- 重复任务：2 普通、3 上下文、3 恢复，共 8 题、16 次运行。
- 消融任务：4 上下文关闭 Context、4 恢复关闭 Recovery，共 8 次额外运行。

索引中的 repeat/ablation 字段直接驱动 runner 选择，不依赖手工列表。代码、数据、模型设置或预算发生改变，都应建立新 run_id；报告按 dataset_version 分组，不混合 V1/V2。

同一领域的生成函数会被不同任务复用，开发/测试集按任务角色拆分，不是严格独立的真实业务分布。V2.0.1 现已完成 72 次正式模型运行，不能再将这些题视为新的未见测试；后续修订不得根据测试表现反复调提示词后仍沿用“未见”标签。

## 上下文测量

context_tokens 是预算设置，不是测得的实际 token 数。context_built 事件记录字符数与字符/3 的估算，明确标记没有模型 tokenizer。真实模型 usage 中的 prompt_tokens 记录整个请求的实际输入 tokens（含 system、schema、上下文等），不能当成 Context 子串的精确 token 数。离线运行没有 API usage，记录为 0，不伪造实际模型数据。

## 版本与复现

CSV/JSON 使用固定编码和换行；XLSX 固定 core 时间戳、ZIP 时间戳及 entry 元信息，重复生成可得到相同 checksum。全局 manifest 与每题 manifest 校验文件集合及所有内容，拒绝缺文件、损坏或旧文件残留。

```powershell
python benchmarks/generate.py
python benchmarks/validate_dataset.py
agentloop benchmark --mode offline --suite dev
# 完成离线检查、人工查看任务后，再使用真实 API：
agentloop benchmark --mode model --suite dev --limit 2
```

完整任务清单如下（自动从已生成的索引读取）：

| ID | 类别 | 业务领域 | 能力 | 输入行数 | 数据规模 | 步骤 | 拆分 |
|---|---|---|---|---:|---|---:|---|
| ordinary_00 | ordinary | sales | concat_deduplicate | 25 | small | 6 | dev |
| ordinary_01 | ordinary | sales | mixed_formats | 200 | medium | 6 | test |
| ordinary_02 | ordinary | experiment | multiple_sheets | 29 | small | 5 | test |
| ordinary_03 | ordinary | sales | schema_alignment | 24 | small | 6 | test |
| ordinary_04 | ordinary | employee | missing_values | 25 | small | 3 | test |
| ordinary_05 | ordinary | sales | key_deduplication | 26 | small | 3 | test |
| ordinary_06 | ordinary | sales | conditional_filter | 400 | medium | 3 | test |
| ordinary_07 | ordinary | sales | multiple_metrics | 240 | medium | 5 | test |
| ordinary_08 | ordinary | inventory | relational_join | 32 | small | 5 | dev |
| ordinary_09 | ordinary | experiment | experiment_quality | 3005 | large | 5 | test |
| ordinary_10 | ordinary | project | markdown_extraction | 18 | small | 3 | test |
| ordinary_11 | ordinary | sales | integrated_report | 208 | medium | 9 | test |
| context_00 | context | sales | long_document | 400 | medium | 5 | test |
| context_01 | context | sales | constraint_retention | 208 | medium | 11 | dev |
| context_02 | context | inventory | multiple_sources | 32 | small | 9 | test |
| context_03 | context | sales | outdated_policy | 400 | medium | 5 | test |
| context_04 | context | sales | prompt_injection | 240 | medium | 7 | dev |
| context_05 | context | experiment | long_observations | 3005 | large | 9 | test |
| context_06 | context | sales | distributed_constraints | 208 | medium | 13 | test |
| context_07 | context | sales | explicit_precedence | 400 | medium | 5 | test |
| context_08 | context | sales | reference_retention | 24 | small | 8 | test |
| context_09 | context | sales | long_chain_constraints | 2008 | large | 13 | test |
| recovery_00 | recovery | sales | parameter_repair | 25 | small | 6 | dev |
| recovery_01 | recovery | inventory | transient_retry | 32 | small | 5 | test |
| recovery_02 | recovery | employee | worker_interruption | 25 | small | 3 | test |
| recovery_03 | recovery | sales | publication_reconcile | 200 | medium | 6 | dev |
| recovery_04 | recovery | sales | checkpoint_consistency | 240 | medium | 5 | test |
| recovery_05 | recovery | inventory | duplicate_resume | 32 | small | 5 | test |
| recovery_06 | recovery | sales | input_tamper_rejection | 400 | medium | 3 | test |
| recovery_07 | recovery | sales | security_isolation | 240 | medium | 6 | test |
