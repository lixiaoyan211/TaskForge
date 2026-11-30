# Benchmark 运行记录

以下指标仅来自指定目录的原始运行记录。
offline 是确定性 fixture 工程验证，不能代表真实模型能力或收益。

| 数据版本 | 模式 | 实验 | 组别 | 类型 | 验收通过/运行 | 恢复成功/适用故障 | 平均工具尝试 | 费用（元） |
|---|---|---|---|---|---:|---:|---:|---:|
| 2.0.1 | offline | dev | B0 | context | 2/2 | 0/0 | 9.00 | 0.000000 |
| 2.0.1 | offline | dev | B0 | ordinary | 2/2 | 0/0 | 5.50 | 0.000000 |
| 2.0.1 | offline | dev | B0 | recovery | 0/2 | 0/2 | 5.00 | 0.000000 |
| 2.0.1 | offline | dev | H | context | 2/2 | 0/0 | 9.00 | 0.000000 |
| 2.0.1 | offline | dev | H | ordinary | 2/2 | 0/0 | 5.50 | 0.000000 |
| 2.0.1 | offline | dev | H | recovery | 2/2 | 2/2 | 7.00 | 0.000000 |
| 2.0.1 | offline | main | B0 | context | 8/8 | 0/0 | 8.38 | 0.000000 |
| 2.0.1 | offline | main | B0 | ordinary | 10/10 | 0/0 | 4.80 | 0.000000 |
| 2.0.1 | offline | main | B0 | recovery | 1/6 | 0/4 | 3.50 | 0.000000 |
| 2.0.1 | offline | main | H | context | 8/8 | 0/0 | 8.38 | 0.000000 |
| 2.0.1 | offline | main | H | ordinary | 10/10 | 0/0 | 4.80 | 0.000000 |
| 2.0.1 | offline | main | H | recovery | 6/6 | 4/4 | 4.83 | 0.000000 |

## 失败记录

- recovery_00 / B0 / dev: Injected invalid parameter: expected a string dataset ID; completed, exact_deliveries, exists:merged.xlsx
- recovery_03 / B0 / dev: 进程退出 86; completed, exact_deliveries, exists:merged.xlsx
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
- `benchmarks/v2-results/206e4196e4cd48b4a0d42125b32f7d31`
- `benchmarks/v2-results/31aaec3322964d2eb215aa94185907cc`

## 本次验证结论

- 数据版本 2.0.1，全部 30 题分别运行 B0/H，共 60 次离线 fixture 运行。
- H：29 个任务完成；1 个输入篡改场景按要求安全拒绝；30 个用例验收全部通过。
- B0：23 个任务完成并通过；7 个恢复/输入变更场景失败，均为关闭恢复机制后的预期结果。
- 可恢复场景合计 H 6/6，B0 0/6；输入篡改与权限探针不计入恢复率分母。
- 模型请求数与模型费用均为 0；这些结果不是正式真实模型成绩。
- 全量回归 52 passed、1 skipped（Windows symlink 创建权限）；追加的数据集专项 17 passed；Ruff、依赖及完整性/答案交叉检查通过。
- V2 的真实模型开发集、主对照、重复与消融尚未运行。V1 真实模型结果不能继承为 V2 成绩。
