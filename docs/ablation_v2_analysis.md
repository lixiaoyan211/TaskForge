# V2 模块消融

本页保留 V2.0.1 原始计分；V2.0.2 已见产物重评见 [独立报告](experiment_report_v202.md)。本轮 8 份消融结果在日期修订后没有验收翻转，不与新版主轮重评混合加权。

消融 run_id：`a31bfdc69ec9450b83f655d1e04a4d5a`。8 次运行恰好覆盖冻结索引中预选的 8 题，配置、源码和 catalog checksum 与主对照一致；运行后 237 个冻结文件及模型设置检查通过。

## 同题比较

完整 H 取自主对照 `47d611f086974955b02288afd2f09c58`，仅比较相同题目，不使用 H 全集成功率作为消融基线。

| 题目 | 完整 H | 消融组 | 消融验收 |
|---|---|---|---|
| context_00 | 通过 | no_context | 失败 |
| context_05 | 通过 | no_context | 通过 |
| context_08 | 通过 | no_context | 通过 |
| context_09 | 通过 | no_context | 通过 |
| recovery_01 | 通过 | no_recovery | 失败 |
| recovery_02 | 通过 | no_recovery | 失败 |
| recovery_04 | 通过 | no_recovery | 失败 |
| recovery_05 | 通过 | no_recovery | 失败 |

## Context Manager

四题完整 H 为 4/4，no_context 为 3/4。no_context 保留重试、恢复及最终验证，仅把结构化上下文改为相同预算的历史尾部截断。

失败的 context_00 产生了 transform_data(filters=[])，没有应用日期与地区限制；Runtime 标记 completed，但独立 Oracle 拒绝其行数与数值。这与原目标/文档事实未进入正确执行参数一致，不能据单个样本推导所有上下文任务都会获得相同收益。

同题四次完整 H 合计输入 59,440 tokens，no_context 为 87,799 tokens；均来自完整请求的 API usage，而非 Context 子串 tokenizer。输入差约 32.3%，保守估算费用分别为 0.162264 与 0.217990 元。计划/输出有随机差异，样本也很小，因此只作为本轮观察。

## Retry 与 Recovery

四题完整 H 为 4/4，no_recovery 为 0/4。四个故障均已确认触发：临时异常、worker 在途终止、账本提交后未 Checkpoint、文件发布后未登记。没有用未触发故障的任务冒充恢复成功。

no_recovery 仍保留结构化上下文和基础权限/参数校验，关闭分类恢复、有限修复与跨进程续跑。结果证明实现的受控恢复机制在指定故障下有效；这些故障是专门设计的机制测试，不能等同于真实生产故障分布或通用 exactly-once。

## 汇总

本轮 8 次保守估算费用为 0.308376 元；主对照、重复及消融合计 72 次、估算 2.822366 元，不含早期调试，也不等于平台实际扣款。[机器可读汇总](ablation_v2_results.json) 保留配对、费用与失败项。

消融实验执行时数据、工具和提示词未根据结果修改；主对照与重复不重新合并计分。这里的 V2.0.1 原始分数不被覆盖。后续日期契约在 V2.0.2 独立修订并另行报告已见产物重评；本消融子集分数未变化。
