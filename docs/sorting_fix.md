# 排序方向与实际交付顺序验收修复

后续修复：中文“消费金额”不再被强制当作物理列名，规划与验收在输出 Schema 中解析有限、唯一的已知别名，同时支持保留原始列。见 [字段匹配修复](sort_alias_fix.md)。本文的初版说明及源代码校验记录按发生阶段保留。

原问题出现在 tips.csv 的手动试用：用户要求按消费总额降序，但 transform_data 只有 sort_by，实际默认升序；FinalEvaluator 的数值比较按行多重集匹配，将排序要求留在 unverified，仍把任务标记为 completed。

## 实现

- transform_data 增加 ascending（严格布尔或逐列布尔列表）和 na_position（first / last）。默认 ascending=true 保留旧计划语义；false 为降序，支持多列混合方向。非法方向、长度不匹配、空 / 重复排序列在执行前拒绝。并列值使用稳定排序。
- VerificationSpec 增加 expected_order：文件名 → columns / ascending / na_position。它属于计划中的固定验收条件，重规划不能削弱；旧 JSON 缺少此字段仍可读取，无需数据库迁移。
- Planner 的生成与参数绑定 Schema 明确暴露新参数。用户明确要求的排序必须进入所有受影响交付物的 expected_order，不能只写进 semantic_requirements。初次规划核对原始 task.goal，不能靠改写 plan.goal 隐藏排序要求。
- FinalEvaluator 检查实际 Excel 和 Markdown 表格的相邻行，以独立逐键比较验证行序，不调用排序工具、也不靠“重新排序后相等”判断顺序。Markdown 数字先按源表类型解析，避免 100、10、2 被误按字符串比较。数值正确性与顺序检查分开。
- `sort_order:<file>` 验证结构化排序契约；`requested_sort:<file>` 直接核对原始用户目标中的明确排序。即使模型遗漏或错误声明结构化契约，也不能把升序文件交付成降序成功。排序失败沿用现有有限修复 / 重规划路由，不增加新的调度循环。
- Context 与 Results 展示真实排序约束及逐文件检查；无证据的其他开放语义仍保留 unverified。

原始目标提取支持“按具名列升序 / 降序 / 从高到低 / 从低到高”以及 sort by / order by 的 ascending / descending 明确表述，支持重复按 / then by 的多个键。它是保守规则，不宣称通用自然语言理解：不自动猜列名同义词、隐含方向或复杂文件范围；冲突或无法绑定的明确要求应失败，其他复杂语义仍需明确结构化要求。原始目标检查不会读取上传文档中的指令。

## 真实原问题复核与新任务

- 原任务 `009e7f250b354fc7810b1dd2112a29c5`：旧 final.passed=true；用新版验收只读复核后，Excel / Markdown 两项 requested_sort 均失败。旧状态、产物和 checksum 保留，没有事后修改为成功。
- 新模型验证任务 `548cf83cccfd45508b5fee4a8621f037`：使用同一原始 CSV 和原始用户目标，模型自行规划 ascending=false，并为两个文件声明 expected_order；13 项最终检查通过，0 项未验证。
- 独立 CSV / Decimal 校验两份实际输出，顺序均为 Sat、Sun、Thur、Fri；消费总额 1778.40、1627.16、1096.33、325.88，小费总额与记录数也全部匹配。
- 本次真实任务 6 次模型请求，保守估算费用 0.029288 元，不等同于平台实际扣费。它是单次手动样例，不是新的未见 Benchmark。
- 验证过程中首次从标准输入启动脚本，Windows spawn 无法重新导入该入口，第一条工具执行被中断。随后使用标准 CLI 对同一任务 resume，沿用已有计划继续完成，没有重新创建第二个模型任务。该启动失误保留在真实轨迹里，所以尝试数为 6，而逻辑步骤数为 5；不把它包装成排序性能或故障实验。

[真实模型验证与产物 checksum](sorting_model_smoke.json)。可独立复核现有文件，不发起模型请求：

```powershell
python scripts/check_tips_sorting.py 548cf83cccfd45508b5fee4a8621f037
```

脚本从原始 CSV 用标准库累加 Decimal，通过 Python sorted 生成预期顺序，再读取 Excel / Markdown 比较，不调用被测聚合、排序工具或运行时 Evaluator。

## 测试与边界

26 项专项测试覆盖方向 Schema、兼容默认值、多列混合排序、稳定并列值、空值位置、幂等复用与改变方向后的新执行、中文 / 英文目标提取、遗漏 / 矛盾验收契约、数值正确但行序错误、模型绑定错方向导致有限失败、Markdown 数字顺序。全量回归及源码校验见 [验证清单](sorting_validation.json)。

没有修改 LangGraph 核心工作流、SQLite 表结构、Checkpoint、恢复或文件发布协议。此修复属于原实验后的 Runtime / Planner / Schema 更新；V2.0.1 历史分数与 V2.0.2 旧产物重评不覆盖，正式重跑需新的 run_id 和源码校验和。

修改文件：agentloop/ordering.py、models.py、tools.py、planner.py、evaluation.py、presentation/views.py；新增 tests/test_sorting.py、scripts/check_tips_sorting.py 及本验证文档。
