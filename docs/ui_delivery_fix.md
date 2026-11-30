# 执行完成后交付物列表未更新

后续下载命名修复：当前不再仅修改 orig_name，而是在独立 UI 缓存中提供交付名 basename，以保证浏览器实际保存的文件名正确，见 [下载名修复](download_name_fix.md)。原不可变业务产物仍保留 ID 物理名。

后续状态：本文发现的独立排序缺陷已修复，见 [排序方向与验收修复](sorting_fix.md)。本文保留原任务的历史错误诊断；正确结果在新的验证任务中生成，未修改旧文件。

真实复现任务：`009e7f250b354fc7810b1dd2112a29c5`，输入 tips.csv。任务已 completed，账本 deliveries 包含 daily_summary.xlsx 和 daily_summary.md；原文件存在、checksum 有效。旧 Results 页面却仍显示“尚无最终交付物”。

问题在展示链路：下载区域依赖 `gr.State` 再触发 `gr.render`，没有与 Timer 刷新中的其他面板同步更新。之前测试手动调用 render，证明了文件能下载，却未覆盖执行结束后无需额外 render 的真实更新链路。

修复：Overview 和 Results 使用稳定的原生 `gr.File` 输出，Timer / 打开任务 / 手动刷新直接返回已校验的文件路径。展示辅助函数仅将原生 FileData.orig_name 设置为登记的 display_name；原存储路径、checksum、Gradio 缓存和下载路由保留。没有重新执行用户任务或修改旧产物。

新增回归以真实 Runtime 的固定计划执行：先打开尚未执行的任务，确认文件为空；执行结束后只调用 queue=False 的 Timer 回调，两页同时收到文件、原展示名与可用原生路由，再检查 HTTP 内容 SHA-256。不再手动触发 render 来代替真实刷新。

浏览器中已重新打开原任务，确认两个文件均出现。截图：[修复后的 Results](ui/tips-deliveries.png)。原任务模型请求数仍为 6，没有为展示修复新增模型生成。

另一个独立缺陷：该任务要求消费总额降序，实际 transform_data 只带 sort_by，当前工具实现默认升序。最终 Evaluator 将排序要求列入 unverified，没有拒绝任务。本次修复范围是文件显示；这份历史产物的降序要求仍未满足，不能将其描述成完整业务验收通过。排序方向支持与用户要求验证仍需修复。
