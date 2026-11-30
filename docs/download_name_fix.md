# 下载文件名与交付名一致

复现任务 f4b5e1c4905a4987bb4e6209a311781c 的登记名为 dinner_groups.xlsx，业务产物路径为 artifacts/a50b360ad87c4fc3a1cc5da0ae6e2ba8a.xlsx。后者是防覆盖的不可变物理名称，不能直接改名覆盖。

此前只设置了 Gradio FileData.orig_name，页面可显示交付名，但原生文件路由的 Content-Disposition 从物理路径 basename 生成，浏览器仍可能保存为 UUID。这是下载层遗漏，不是模型改了交付要求。

现在在 Gradio 的临时 UI 缓存中准备以交付名命名的校验副本，原生 File 组件和下载路由继续使用 Gradio 自身实现。缓存按原路径和 checksum 分目录，相同展示名不会混淆不同任务产物；复制前后均校验内容；不修改原文件、业务账本或工具执行记录。也不再依赖对组件实例 postprocess 的猴子补丁。

验证：21 项 UI / 下载缓存测试通过；随后单独复跑“Timer 刷新、无变化刷新、重新打开、两页文件名、HTTP 响应头与 checksum”回归通过。覆盖同名产物隔离、源文件损坏拒绝、缓存损坏重建及展示名路径越界拒绝。

真实任务原生下载返回 HTTP 200，Content-Disposition 为 attachment; filename="dinner_groups.xlsx"，下载内容 checksum 与登记产物一致，原文件和模型请求数未变。详见 [验证记录](download_name_validation.json)。旧下载链接需刷新任务页后更新，本次没有重跑模型任务。
