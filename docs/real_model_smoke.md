# 真实模型开发任务验证

模型：`deepseek-flash`；思考模式：`disabled`。任务为开发集 `ordinary_00`：读取三个批次、合并去重、按地区求销售额总和，指标名保持 `value`，生成 Excel 和带指定审计标记的 Markdown。

未向 Planner 提供 fixture 计划或预期答案。独立 oracle 仅在运行后读取预期答案，检查实际产物。

| 运行 | task_id | 模型请求 | 工具尝试 | 独立验收 | 保守估算费用（元） |
|---|---|---:|---:|---|---:|
| 首次 | `1daa84d8955447df83d133fd1764b34d` | 6 | 3 | 失败 | 0.045360 |
| 修复后 | `873a84fe8e4246a5999be55f829e0610` | 9 | 8 | 通过 | 0.032376 |

首次失败：模型用 Pandas `object` 声明字符串列契约，而实际存储为 Arrow `string`。验证器正确拒绝不匹配，但修复提示只有失败项名称，导致模型重复生成错误契约并耗尽修复次数。该运行保留在账本中。

修复内容：明确 Contract.dtypes 的 Arrow 类型命名与 clean_data.cast 的 Pandas 类型命名；修复反馈补充预期契约、实际 schema 和行数；提示保留用户明确要求的指标名。新增测试验证 Pandas object 字符串列写入 Parquet 后，应通过 string 契约、拒绝 object 契约。

成功运行验证了：任务完成、两个必要交付物、Excel 数值、报告标记、报告表格数值，以及无重复产物。共 7 项检查全部通过。token 用量和逐次费用保存在本地 `.agentloop/smoke_reports/` 与 SQLite 账本中。

费用按所有输入 2 元／百万 tokens、输出 8 元／百万 tokens 估算，没有扣除缓存命中与空闲时段折扣，不能等同于平台实际扣款。两次合计估算 0.077736 元。

这是单个开发任务的连通与工程验证，提示经过开发集修正，不属于锁定测试集成绩，也不能推导模型整体成功率。正式 B0/H、重复和消融实验尚未运行。

复现（会调用真实 API，新增预算预留最多 1 元，仍受全局上限限制）：

```powershell
.\.venv\Scripts\python.exe scripts/smoke_model.py
```

检查已完成的任务不会产生模型调用：

```powershell
.\.venv\Scripts\agentloop.exe inspect 873a84fe8e4246a5999be55f829e0610
```
