# TaskForge

**面向复杂办公任务的可靠执行 Agent Harness**

TaskForge 面向复杂办公任务，提供结构化 DAG、受控工具、Parquet 数据集、不可变产物、幂等执行、崩溃恢复及独立验收。Python 包名与 CLI 命令仍为 `agentloop`。

本项目展示 **受控工具范围内的幂等执行与崩溃恢复**。LangGraph 负责节点循环，Runtime 准备当前动作，Planner 生成／修订 DAG。


## 安装（Python 3.11）

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.lock
python -m pip install --no-deps -e .
```


## 示例

复制 `.env.example` 为 `.env`，填写 API Key、账户可用模型、当前输入／输出 token 人民币单价。

```powershell
agentloop run --goal "合并三个批次，按 region 对 sales 求和，输出 summary.xlsx 和 report.md" --inputs benchmarks/cases/ordinary_02/inputs
agentloop costs
agentloop ui
```

不指定 `--plan` 就使用真实模型。缺少 Key、模型或价格时明确失败，不自动降级伪装成模型执行。API Key 不写入数据库或日志。请求前预留预算；网络错误或未知 usage 保留预留额，避免低估支出。

`DEEPSEEK_THINKING` 默认 `disabled`，可设为 `enabled`。

UI 在 `127.0.0.1` 启动，采用三页工作台：**任务工作台 / 执行监控 / 历史任务**。执行监控包含 Overview、Harness Trace、Results，展示真实计划、工具调用、上下文、恢复对账、幂等账本及验收；原始 JSON 默认折叠。验收通过但存在未验证要求时明确标黄。支持自动刷新、取消、中断恢复、原始文件名下载；URL / 浏览器保存所选任务，重载后重新读取账本。

## 排序与结果验收

排序工具支持升序、降序、多列混合方向及空值位置。明确排序写入 expected_order，由最终验收检查实际 Excel / Markdown 行序，并核对原始目标；真实 tips.csv 修复验证与复核命令见 [排序能力与验收](docs/sorting_fix.md)。

## 进程崩溃演示

```powershell
agentloop run --goal "演示写出后崩溃" --inputs benchmarks/cases/ordinary_02/inputs --plan benchmarks/cases/ordinary_02/case-plan.json --fault-step excel --fault-phase after_publish
# 进程以 86 退出；使用命令首先输出的 ID：
agentloop inspect TASK_ID
agentloop resume TASK_ID
```

故障仅触发一次。恢复先校验输入 Manifest，再校验已完成输出并补登记已发布文件，随后从 Checkpoint 续跑。`before_publish`、`after_publish`、`after_commit`、`after_step` 和 `transient` 可用于其他窗口。



## 已知边界

- 本地单用户、单运行任务；不提供操作系统级沙箱。工具白名单和路径隔离不等同于运行不可信代码的安全环境。
- 支持 CSV、默认首个 Excel sheet 和 Markdown；模型可显式指定 Excel sheet，但上传摘要与总行数检查仅覆盖首个 sheet，其他 sheet 读取仍受单数据集行数限制。
- 合并要求列顺序一致；sum/mean 要求数值列，混合类型不能安全写入 Arrow 时返回错误。
- Final Evaluator 能验证受支持的统计血缘、表格交付和指定报告词；开放式语义要求显示在 `unverified`。模型漏提用户约束仍可能造成运行时验收遗漏，Benchmark 的隐藏 oracle 用于独立揭示这类问题。
