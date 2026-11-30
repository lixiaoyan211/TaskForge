# Benchmark 运行记录

以下指标仅来自指定目录的原始运行记录。
offline 是确定性 fixture 工程验证，不能代表真实模型能力或收益。

| 数据版本 | 模式 | 实验 | 组别 | 类型 | 验收通过/运行 | 恢复成功/适用故障 | 平均工具尝试 | 费用（元） |
|---|---|---|---|---|---:|---:|---:|---:|
| 2.0.1 | model | main | B0 | context | 3/8 | 0/0 | 7.12 | 0.426058 |
| 2.0.1 | model | main | B0 | ordinary | 9/10 | 0/0 | 5.30 | 0.436462 |
| 2.0.1 | model | main | B0 | recovery | 1/6 | 0/4 | 3.50 | 0.176186 |
| 2.0.1 | model | main | H | context | 5/8 | 0/0 | 7.12 | 0.316018 |
| 2.0.1 | model | main | H | ordinary | 9/10 | 0/0 | 5.50 | 0.302628 |
| 2.0.1 | model | main | H | recovery | 6/6 | 4/4 | 5.00 | 0.156074 |

## 失败记录

- context_00 / B0 / main: 进程退出 0; rows:q1_sales.xlsx, types:q1_sales.xlsx, values:q1_sales.xlsx
- context_03 / B0 / main: 进程退出 0; cell_types:q1_sales.xlsx, types:q1_sales.xlsx, values:q1_sales.xlsx
- context_03 / H / main: 进程退出 0; cell_types:q1_sales.xlsx, types:q1_sales.xlsx, values:q1_sales.xlsx
- context_06 / B0 / main: 进程退出 0; precision:regional_report.md:sales_total, rows:regional_report.md, rows:regional_report.xlsx, values:regional_report.md, values:regional_report.xlsx
- context_06 / H / main: 进程退出 0; rows:regional_report.md, rows:regional_report.xlsx, values:regional_report.md, values:regional_report.xlsx
- context_07 / B0 / main: 进程退出 0; cell_types:q1_sales.xlsx, types:q1_sales.xlsx, values:q1_sales.xlsx
- context_07 / H / main: 进程退出 0; cell_types:q1_sales.xlsx, types:q1_sales.xlsx, values:q1_sales.xlsx
- context_08 / B0 / main: Unknown rename column; completed, exact_deliveries, exists:merged.xlsx
- ordinary_06 / B0 / main: 进程退出 0; cell_types:q1_sales.xlsx, types:q1_sales.xlsx, values:q1_sales.xlsx
- ordinary_06 / H / main: 进程退出 0; cell_types:q1_sales.xlsx, types:q1_sales.xlsx, values:q1_sales.xlsx
- recovery_01 / B0 / main: Injected transient tool failure; completed, exact_deliveries, exists:inventory.xlsx
- recovery_02 / B0 / main: 进程退出 86; completed, exact_deliveries, exists:employees_clean.xlsx
- recovery_04 / B0 / main: 进程退出 86; completed, exact_deliveries, exists:metrics.md, exists:metrics.xlsx
- recovery_05 / B0 / main: 进程退出 86; completed, completed_resume_is_noop, exact_deliveries, exists:inventory.xlsx
- recovery_06 / B0 / main: 进程退出 86; safe_rejection

## 解释边界

- B0/no_recovery 在故障任务上的失败可能是关闭恢复机制的预期结果，不应隐藏。
- 上下文 fixture 使用固定计划，不包含模型推理，不能据此宣称 Context Manager 提升成功率。
- 任务模板相关性较高；未进行统计显著性推断。
- 真实模型 API 未运行时，没有真实模型成功率、token 成本或收益结论。

原始目录：
- `benchmarks/results/47d611f086974955b02288afd2f09c58`
