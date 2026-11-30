# 演示与面试准备

## 3～5 分钟录制脚本

1. 0:00～0:40：说明问题：工具返回成功不代表任务正确，Checkpoint 不等于副作用幂等。
2. 0:40～1:40：运行三表任务，展示 DAG、工具事件、Excel 和报告。
3. 1:40～2:20：展示 parseable wrong-values 测试，解释独立计算如何识别错误。
4. 2:20～3:30：使用 README 中 after_publish 演示，进程退出后 resume，查看 execution_reconciled 与 execution_reused。
5. 3:30～4:30：说明实验拆分，展示真实存在的结果，明确 offline fixture 与模型实验的区别。

仓库提供脚本与可执行命令；录制的视频文件需另行生成，不以此文档冒充视频。

## 推荐的当前演示素材

真实模型任务 ID：`6639def0f43f4fe9a48bfd00474a8ea3`，对应冻结主对照 ordinary_11，独立验收通过。保留原始 checksum 的 [Excel](../examples/outputs/regional_report.xlsx) 和 [Markdown](../examples/outputs/regional_report.md) 已导出；[来源记录](../examples/outputs/provenance.json) 标注实验及任务 ID。

```powershell
.\.venv\Scripts\agentloop.exe ui
```

打开终端显示的本地地址，在任务 ID 框粘贴上面的 ID，点击刷新，展示计划、工具事件、最终验证及下载。查看已完成任务不会触发模型请求。新上传并提交任务会调用 API。

崩溃恢复录制使用 README 的固定计划命令，明确说明它用于稳定重现指定崩溃窗口；真实模型恢复证据展示主对照 recovery 任务的对账与复用事件。录制中不打开 .env。

实验页使用 [最终报告](experiment_report_v2.md) 的主对照、重复与消融三张表；说明日期表示的验收限制和小样本性质。

## 面试问题

- 三个调度组件如何分工？Planner 定义 DAG；Runtime 准备当前动作；LangGraph 控制循环。
- 为什么 Checkpoint 不够？文件系统副作用可能已发生，但图状态尚未持久化。
- 如何恢复？Manifest 验证、receipt 对账、不可变输出、业务事务登记，再续跑图。
- 为什么用 Parquet？保留 Arrow 类型与 null，并且数据引用可跨进程加载。
- 如何判断真完成？步骤契约、输入血缘独立计算、隐藏 Benchmark oracle 三个不同层次。
- 如何控制成本？共享 SQLite 预留预算、实际 usage 结算、未知 usage 保守保留、请求与步骤上限。
- 有什么局限？合成任务范围窄、无 OS 沙箱、报告自由文本语义未完全验证、非通用 exactly-once。

## 简历模板

构建面向办公任务的 Agent Harness，基于 LangGraph 实现 DAG 执行、上下文管理、Parquet 数据引用和受控工具范围内的幂等执行与崩溃恢复；建立 30 个合成任务及独立验收，完成 72 次冻结主对照、重复与消融。24 题主轮验收通过 20/24，基础组 13/24；4 个可恢复故障用例全部恢复，关闭恢复后同题 0/4。

限定条件与面试讲解见 [求职材料](job_application.md)，不要把合成小样本验收改写为公开 Benchmark、生产成功率或通用能力。
