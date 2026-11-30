# AgentLoop Benchmark

当前默认版本为 **2.0.1**，目录 `v2/`。历史 V1 的 `tasks.json`、`cases/`、结果与开发记录均保留；V1/V2 的分数不能直接比较或合并。

- [数据集说明与完整题目清单](../docs/dataset_v2.md)
- [V2 任务索引](v2/tasks.json)
- [V2 离线验证报告](../docs/dataset_v2_validation.md)

```powershell
# 重复生成时验证字节一致；已有文件被修改时拒绝覆盖
python benchmarks/generate.py
# 验证版本、文件集合、checksum、拆分、故障配置及重新读取输入计算答案
python benchmarks/validate_dataset.py
# 零 API 费用的开发集对照
agentloop benchmark --mode offline --suite dev
# 显式复用历史 V1 输入（仍运行当前代码，不能当作历史版本复现）
agentloop benchmark --catalog benchmarks/tasks.json --mode offline --suite dev
```

## 每题目录

```text
cases/ordinary_00/
  inputs/                # 唯一会复制进 Agent 工作空间的文件
  task.json              # 用户指令、输入名、公开约束
  oracle.json            # 独立答案、容差、必需/质量规则，仅评测器使用
  reference_plan.json    # 仅 offline fixture 模式使用，模型模式永不传入
  fault_config.json      # 故障题才有；仅运行器使用
  manifest.json          # 所有该题文件的 checksum
```

数据隔离由输入复制白名单和工具权限边界实施，不是不同 OS 用户的文件 ACL。运行器的预检可以访问私有文件，但不会将其内容放进 Planner/Context。验收答案在执行后交给独立 oracle。

修改既有版本的输入、Oracle、配置或清单，会使预检失败。生成器在临时目录构建后校验再发布，不合并旧文件；修改任务定义时应同时更新版本并使用新的输出目录，再明确切换默认索引。`generate_v1.py` 仅用于历史来源查看，不应覆盖旧评测输入。
