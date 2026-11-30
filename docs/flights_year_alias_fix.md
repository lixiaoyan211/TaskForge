# Flights 年份排序字段修复

用户任务 `ca31567dabe44ad48fdfd138d0d13d0a` 要求筛选 1955—1960 年，按年份汇总 passengers，年份升序，输出 annual_passengers.xlsx / annual_passengers.md。原 Planner 拒绝将中文“年份”与真实输出列 year 对齐，尚未执行工具就耗尽三次规划校验。

在现有有限别名组中加入 year / 年份 / 年度 / 年。规划校验与最终排序验收复用该解析器；真实列名字面匹配优先，多个候选仍拒绝，不放宽错误字段或错误方向检查。这不是通用中文字段翻译能力；未支持的业务描述仍可能需要明确指定原始列名。未改变 Runtime、LangGraph、数据库、Checkpoint、工具或产物存储。

新增 9 项年份字段测试；与现有排序回归合计 **49 passed in 40.18s**，覆盖歧义拒绝、错误字段、错误方向、区间外数据排除及完整执行。修改的 Python 文件通过 Ruff。

通过标准 CLI 恢复原任务，保留原来三次失败请求。恢复后六个工具步骤完成，任务累计 10 次模型请求。筛选出 72 条月度记录，年度总量依次为 3408、3939、4421、4572、5140、5714。最终 14 项检查通过，未验证项为 0。

独立脚本从原始 CSV 用 csv.DictReader 和整数求和计算预期答案，并逐行检查真实 Excel、Markdown 的年份、数值及顺序；不调用 Runtime 聚合或排序实现。证据见 [flights_model_smoke.json](flights_model_smoke.json)。

```powershell
python scripts/check_flights_summary.py ca31567dabe44ad48fdfd138d0d13d0a
```

该命令只读取已有任务；迁移时需要对应 workspace，可用 --home 指定。此案例是已见用户诊断验证，不属于新一轮 Benchmark；历史评测记录没有改写。
