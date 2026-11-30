# V2.0.2 日期契约修订与已见产物重评

**这是对 V2.0.1 已保存产物的事后重评，不是新一轮模型实验，也不是未见测试成绩。** V2.0.1 的原始记录、summary 和三个结果 JSON 完全保留；正式历史成绩仍是 B0 13/24、H 20/24。

## 修正了什么

任务只要求按日期筛选，并未要求日期必须存为文本。旧 Oracle 同时要求字符串单元格和字符串精确比较，错误拒绝 Excel 原生日期。V2.0.2 在公共任务中声明 calendar_date，将日期值比较与明确指定的 text / native_date 存储类型检查分离。所有保留 date 列的 10 题统一使用此规则，没有只针对失败题特判。

有效 ISO 日期文本与等价原生日期可互通；非零时间、时区值、非法日期、裸序列数字和歧义本地格式不被静默归一化。数值类型、缺行、重复行、工作表和其他契约不放宽。显式存储类型若需强制，必须同时写入 task.json；公共要求与隐藏 Oracle 不一致时发布验证拒绝通过。

独立发布包：[tasks.json](../benchmarks/v2_0_2/tasks.json)、[版本与已见材料声明](../benchmarks/v2_0_2/release.json)、[正式 V2 协议](benchmark_protocol_v2.md)。旧输入、独立预期行、recipe、参考计划与拆分均未变。

## 主轮：原始成绩与新版重评分开列出

| 指标 | V2.0.1 B0 | V2.0.1 H | V2.0.2 B0 已见重评 | V2.0.2 H 已见重评 |
|---|---:|---:|---:|---:|
| 普通任务 | 9/10 | 9/10 | 10/10 | 10/10 |
| 上下文任务 | 3/8 | 5/8 | 5/8 | 7/8 |
| 恢复 / 安全任务 | 1/6 | 6/6 | 1/6 | 6/6 |
| 总计 | 13/24 | 20/24 | 16/24 | 23/24 |

两个版本中可继续完成的故障恢复率均为 B0 0/4、H 4/4。新版 H 的 23 个通过包括 1 个输入篡改后的正确拒绝，不等于 23 个业务任务都完成交付。两个版本中同题通过数量差都为 7，不应把契约修正说成 Agent 新增了 3 个任务能力。

## 已看过的诊断案例

ordinary_06、context_03、context_07 在修订前已经用于诊断，B0 / H 六份产物现已全部核对：保留 112 行，日期语义与其他字段值匹配，其余验收条件通过。

| 任务 | 组别 | V2.0.1 | V2.0.2 已见重评 | 原失败项 |
|---|---|---|---|---|
| context_03 | B0 | 失败 | 通过 | cell_types / types / values（日期表示） |
| context_03 | H | 失败 | 通过 | cell_types / types / values（日期表示） |
| context_07 | B0 | 失败 | 通过 | cell_types / types / values（日期表示） |
| context_07 | H | 失败 | 通过 | cell_types / types / values（日期表示） |
| ordinary_06 | B0 | 失败 | 通过 | cell_types / types / values（日期表示） |
| ordinary_06 | H | 失败 | 通过 | cell_types / types / values（日期表示） |

变化仅限这 6 份产物。并非仅重评这三题：主轮 48、重复 16、消融 8，共 72 份全部使用新版规则复核。context_06 两组仍失败，真实业务筛选条件遗漏没有被日期修正规避。其他 B0 失败与故障失败也没有删除。

全部原测试题都已经执行过，因此整个重评集都不再具有未见性质；三个案例是明确诊断过的子集，不意味着其他旧题重新获得盲测资格。

## 重复、消融与费用

- 预选重复子集：B0 仍为 4/8，H 仍为 8/8，与原同题主轮结果无验收翻转。
- Context 消融：完整 H 4/4，no_context 3/4。
- Recovery 消融：完整 H 4/4，no_recovery 0/4，四个故障均实际触发。
- 此次新增模型请求 0 次，新增模型费用 0 元。记录中的 requests / tokens / seconds / cost_rmb 均继承自旧执行，不是第二轮消费或新一轮耗时。

## 可追溯性与复现

[完整新计分、6 条变化和来源 checksum](../benchmarks/rescores/v2.0.2-historical/summary.json)。每份重评记录保留 source_run_id、source_task_id（task_id）、原 / 新 Oracle、原记录和 Trace SHA-256、实际交付物 checksum。没有将新分数写回业务 SQLite，也没有重新生成原产物。

重评前先按原 V2.0.1 Oracle 验证所有实际文件能复现原始结论，再按 V2.0.2 比较；原 verdict 无法复现、文件缺失或损坏会阻止成功报告。原始记录与报告核对见 [V2.0.1 审计](evaluation_audit_v201.json)。

```powershell
python -m benchmarks.audit_results
python benchmarks/validate_dataset.py --catalog benchmarks/v2_0_2/tasks.json
python -m benchmarks.rescore_v202 --output benchmarks/rescores/v2.0.2-reproduced
```

目标重评目录必须不存在，以避免覆盖已发布结果。新机器还需要保存的原始 results 和 workspace；可用 --home 指向迁移后的 .agentloop。没有这些模型产物时，可以运行日期专项单元测试与 offline 模式，但不能据此伪造旧模型成绩。

```powershell
python -m pytest tests/test_oracle_v202.py tests/test_experiment_audit.py -q
agentloop benchmark --catalog benchmarks/v2_0_2/tasks.json --mode offline --suite dev
```

要获取新的未见成绩，必须增加未用于诊断的新任务，先冻结契约后再运行；不能以此次重评或重跑旧题宣称新的未见表现。

## 工程验证

全量回归 119 passed、1 skipped（本机不允许创建符号链接）；日期专项 36 passed；最后的审计 / 缺失产物回归 6 passed，覆盖分数汇总、费用、实际故障证据、模型配置及最终报告被改动时必须拒绝通过。Ruff 检查通过。V2.0.2 的两组 CLI 离线冒烟各通过 1 题，0 次模型请求；这属于工程验证，不是模型成绩。

修改前后核对的 361 个历史数据与运行文件全部保持原 SHA-256；原实现归档的 237 文件与旧冻结清单一致。完整验证、当前源码差异和测试命令见 [验证清单](evaluation_revision_validation.json)。
