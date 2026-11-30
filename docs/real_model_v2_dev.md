# V2 真实模型开发集试跑

数据版本 2.0.1；run_id `205c485d3d9a4e2787f15fceec5a2035`。这是两道开发题的单次 B0/H 试跑，不是锁定测试集成绩。

| 任务 | 组别 | 验收 | 请求/工具尝试 | 输入 tokens | 输出 tokens | 保守估算费用（元） |
|---|---|---|---|---:|---:|---:|
| ordinary_00 | B0 | 通过 | 7/6 | 18124 | 983 | 0.044112 |
| ordinary_00 | H | 通过 | 7/6 | 11260 | 987 | 0.030416 |
| ordinary_08 | B0 | 通过 | 6/5 | 13597 | 890 | 0.034314 |
| ordinary_08 | H | 通过 | 6/5 | 8884 | 876 | 0.024776 |

四次运行均 completed，独立验收没有失败项，参数修复和重规划次数均为 0。普通任务无需故障恢复，两组都成功符合预期。两题只交付 Excel，因此质量评分为 null，不视为质量不合格。

输入 tokens 来自实际 API usage，覆盖整个请求，不是 Context 子串的精确长度。H 在本轮合计输入较少，与结构化上下文更短一致；两个任务、每组各一次，不能据此推导普遍成本收益或统计显著性。

本轮费用合计估算 0.133618 元，按项目配置的固定保守单价计算，没有扣除缓存或时段折扣，不等同于平台实际账单。

原始记录位于 `benchmarks/results/205c485d3d9a4e2787f15fceec5a2035/`。下一步运行完整 6 道开发题（12 次），覆盖普通、上下文与恢复，再决定是否冻结代码进入正式测试。

## 完整开发集首轮：发现工程问题

run_id：`8ba56321eb244827859139ffac29ef45`，12 次真实模型运行，总保守估算费用 0.514446 元。

| 类别 | B0 通过/运行 | H 通过/运行 |
|---|---:|---:|
| ordinary | 2/2 | 2/2 |
| context | 0/2 | 0/2 |
| recovery | 0/2 | 1/2 |

这些是开发失败记录，不能作为冻结版本的 Harness 收益结论。

### 上下文题

context_01 和 context_04 的两组运行都在参数绑定阶段触发 Model changed an immutable input reference。读取和清洗步骤成功，后续步骤准备时模型重新输出了不同的引用，被安全检查终止。原始模型的失败绑定响应未完整保存，不能还原每个错误 ID 的具体选择过程。

另发现上下文取近期记录使用 steps 字典顺序，而 SQLite JSON 序列化会按键排序；clean_sales 等新结果可能排在 read_sales 之前，近期观察不等于实际近期。该问题与引用回填风险共同修复，不将原结果归因为模型上下文窗口不足。

### 恢复题

recovery_00：H 经一次参数修正完成，B0 按预期停止。

recovery_03 的 H 任务 `5f610980c412474ab25475390dae88c8` 已记录 fault_injected、task_interrupted、execution_reconciled 和 execution_reused；最终统计与 Excel 数值检查均通过。但是模型给只要求 merged.xlsx 的任务设置了 report_contains=[region, product_id, total_sales]，Evaluator 在不存在 Markdown 的情况下判为失败，重规划又禁止修改既定验收条件，最终耗尽次数。因此本轮整任务失败成立，不能把它描述为 Checkpoint 未能恢复。

### 修复与后续验证

1. 动态绑定 schema 排除数据集与产物引用，Runtime 保留路由；模型只能填写工具配置。
2. 持久化 completion_order，以实际完成顺序构建两组历史；旧任务可根据事件重建。
3. 增加 Excel expected_columns/expected_sheets，并实际验证；report_contains 限定 Markdown，无报告的错误计划在执行前拒绝。
4. 新增 15 项专项测试，包含长文档＋清洗后的引用、两个 variant、越权响应拒绝、历史排序、结构验收及计划修正，全部通过。

本次修复没有更改数据集、隐藏 Oracle、原始运行记录或历史分数。后续应以新 run_id 重跑同一开发集，固定后再开展 24 题正式测试。本轮修改后的模型成绩尚未验证，不能预先记为成功。

修复后完整回归：**69 passed，1 skipped**（Windows 符号链接创建权限）；Ruff 和 V2 完整性/答案重算检查通过。此轮只运行本地测试，没有新增付费模型调用。

## 修复后的完整开发集：通过冻结门槛

run_id：`d9179eaecd0f46bbbfc52709173ebb11`，数据版本 2.0.1。

| 类别 | B0 通过/运行 | H 通过/运行 |
|---|---:|---:|
| ordinary | 2/2 | 2/2 |
| context | 1/2 | 2/2 |
| recovery | 0/2 | 2/2 |
| 合计 | 3/6 | 6/6 |

H 的 context 两题没有修复或重规划；recovery_00 有一次参数修正；recovery_03 记录了文件对账与执行复用，最终验收通过。

B0 的 context_01 在配置绑定时返回带多余结束符的 JSON，Pydantic 报 trailing characters。它是结构化输出失败，不能作为约束丢失或上下文压缩收益的直接证据。B0 两个故障题失败符合预设机制开关。

保守估算费用：B0 0.270562 元，H 0.227562 元，合计 0.498124 元。仍是开发集单轮结果，不是正式效果估计。

当前 17 个运行模块的 SHA-256 与该轮配置记录一致。已保存冻结清单 `benchmarks/freezes/v2.0.1-dev-d9179eae.json`，覆盖 237 个源码、依赖与数据文件，并记录模型、思考模式、价格配置、Python 与预算限制，不含 API Key。

后续正式测试顺序：

```powershell
python scripts/check_freeze.py
agentloop benchmark --mode model --suite main
python scripts/check_freeze.py
```

冻结检查不会调用模型；可检测文件内容、源码集合或模型配置的变化。正式测试期间保持代码、提示词、数据和模型设置不变。若发现必须修复的工程缺陷，保留当前批次并创建新冻结版本，不将修改前后结果拼成一轮。
