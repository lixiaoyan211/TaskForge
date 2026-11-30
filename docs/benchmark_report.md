# Benchmark 运行记录

以下指标仅来自指定目录的原始运行记录。
offline 是确定性 fixture 工程验证，不能代表真实模型能力或收益。

| 模式 | 实验 | 组别 | 类型 | 成功/运行 | 恢复成功/触发 | 平均工具尝试 | 费用（元） |
|---|---|---|---|---:|---:|---:|---:|
| offline | ablation | no_context | context | 4/4 | 0/0 | 8.25 | 0.000000 |
| offline | ablation | no_recovery | recovery | 0/4 | 0/4 | 4.75 | 0.000000 |
| offline | main | B0 | context | 8/8 | 0/0 | 8.38 | 0.000000 |
| offline | main | B0 | ordinary | 10/10 | 0/0 | 7.30 | 0.000000 |
| offline | main | B0 | recovery | 0/6 | 0/6 | 5.00 | 0.000000 |
| offline | main | H | context | 8/8 | 0/0 | 8.38 | 0.000000 |
| offline | main | H | ordinary | 10/10 | 0/0 | 7.30 | 0.000000 |
| offline | main | H | recovery | 6/6 | 6/6 | 8.17 | 0.000000 |
| offline | repeat | B0 | context | 3/3 | 0/0 | 8.33 | 0.000000 |
| offline | repeat | B0 | ordinary | 2/2 | 0/0 | 7.50 | 0.000000 |
| offline | repeat | B0 | recovery | 0/3 | 0/3 | 6.00 | 0.000000 |
| offline | repeat | H | context | 3/3 | 0/0 | 8.33 | 0.000000 |
| offline | repeat | H | ordinary | 2/2 | 0/0 | 7.50 | 0.000000 |
| offline | repeat | H | recovery | 3/3 | 3/3 | 8.00 | 0.000000 |

## 失败记录

- recovery_02 / no_recovery / ablation: 进程退出 86; completed, exists:report.md, exists:summary.xlsx
- recovery_03 / no_recovery / ablation: 进程退出 86; completed, exists:report.md, exists:summary.xlsx
- recovery_04 / no_recovery / ablation: 进程退出 86; completed, exists:report.md, exists:summary.xlsx
- recovery_05 / no_recovery / ablation: 进程退出 86; completed, exists:report.md, exists:summary.xlsx
- recovery_02 / B0 / main: 进程退出 86; completed, exists:report.md, exists:summary.xlsx
- recovery_03 / B0 / main: 进程退出 86; completed, exists:report.md, exists:summary.xlsx
- recovery_04 / B0 / main: 进程退出 86; completed, exists:report.md, exists:summary.xlsx
- recovery_05 / B0 / main: 进程退出 86; completed, exists:report.md, exists:summary.xlsx
- recovery_06 / B0 / main: 进程退出 86; completed, exists:report.md, exists:summary.xlsx
- recovery_07 / B0 / main: 进程退出 86; completed, exists:report.md, exists:summary.xlsx
- recovery_02 / B0 / repeat: 进程退出 86; completed, exists:report.md, exists:summary.xlsx
- recovery_03 / B0 / repeat: 进程退出 86; completed, exists:report.md, exists:summary.xlsx
- recovery_04 / B0 / repeat: 进程退出 86; completed, exists:report.md, exists:summary.xlsx

## 解释边界

- B0/no_recovery 在故障任务上的失败可能是关闭恢复机制的预期结果，不应隐藏。
- 上下文 fixture 使用固定计划，不包含模型推理，不能据此宣称 Context Manager 提升成功率。
- 任务模板相关性较高；未进行统计显著性推断。
- 真实模型 API 未运行时，没有真实模型成功率、token 成本或收益结论。

原始目录：
- `benchmarks/verified-results/1b417f1a34124c15bc86b839b1dc6cc5`
- `benchmarks/verified-results/1fa946ceadec4a2e86f148728f7e5c17`
- `benchmarks/verified-results/f58b2de1464d42ceb5efe233e1a7c755`
