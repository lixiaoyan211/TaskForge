CSS = """
:root { color-scheme: light !important; }
body, .gradio-container { background: #f5f7fb !important; }
.gradio-container { max-width: 1500px !important; margin: auto !important; padding: 30px 36px !important;
  font-family: 'Segoe UI', 'Microsoft YaHei', system-ui, sans-serif !important; color: #18243a !important; }
#al-header { margin-bottom: 22px; }
.al-header { display:flex; align-items:center; justify-content:space-between; gap:20px; }
.al-brand { display:flex; align-items:center; gap:13px; }
.al-logo { width:42px; height:42px; border-radius:12px; background:#2563eb; color:white; display:grid;
  place-items:center; font-size:25px; font-weight:750; box-shadow:0 4px 12px #2563eb22; }
.al-brand strong { display:block; font-size:23px; letter-spacing:-.7px; }
.al-brand small { color:#718096; font-size:12px; display:block; margin-top:3px; }
.al-local { border:1px solid #dfe5ef; border-radius:30px; padding:7px 13px; font-size:12px; color:#66748c; background:white; }
.al-local:before { content:''; display:inline-block; width:6px; height:6px; background:#26a67b; border-radius:50%; margin-right:7px; }
#al-pages > .tab-nav { border-bottom:1px solid #e1e6ef !important; margin-bottom:26px; gap:22px; background:transparent; }
#al-pages > .tab-nav button { padding:12px 2px !important; border:0 !important; border-radius:0 !important;
  color:#6c7890 !important; background:transparent !important; font-size:14px !important; }
#al-pages > .tab-nav button.selected { color:#1d5de2 !important; box-shadow:0 2px #2563eb !important; font-weight:650; }
.al-section-heading { padding:4px 0 20px; }
.al-kicker { display:block; font-size:10px; font-weight:700; letter-spacing:1.7px; color:#8792a6; text-transform:uppercase; }
.al-section-heading h2 { margin:8px 0 !important; font-size:27px !important; font-weight:700 !important; letter-spacing:-.6px; }
.al-section-heading p { font-size:14px; color:#77849a; margin:0; line-height:1.8; }
.al-surface { background:white !important; border:1px solid #e3e8f0 !important; border-radius:14px !important;
  padding:23px !important; box-shadow:0 3px 12px #24355104; }
.al-sidebar { background:#eef3fd !important; border:1px solid #dce6f8 !important; border-radius:14px !important; padding:23px !important; }
.al-sidebar h3 { font-size:16px; margin:0 0 16px; }
.al-sidebar p, .al-sidebar li { color:#67758b; font-size:13px; line-height:1.9; }
.al-sidebar ol { padding-left:20px; }
.al-form-title { font-size:15px; font-weight:650; margin:0 0 12px; color:#263750; }
.al-note { font-size:12px; color:#8290a5; line-height:1.8; margin:9px 0; }
.al-footnote { text-align:center; color:#95a0b2; font-size:11px; padding:25px 0 3px; }
.al-task-heading { display:flex; justify-content:space-between; align-items:flex-start; gap:20px; padding:4px 0 18px; }
.al-task-heading h2 { font-size:22px; line-height:1.6; margin:7px 0 !important; color:#192840; max-width:1060px; }
.al-task-heading p { color:#8590a1; font-size:12px; }
.al-badge, .al-pill { display:inline-flex; align-items:center; gap:6px; border-radius:6px; padding:5px 9px; font-size:11px; white-space:nowrap; font-weight:600; }
.al-badge i { width:5px; height:5px; border-radius:50%; background:currentColor; }
.green { color:#16835c; background:#eaf8f0; }
.red { color:#c3444c; background:#fff0f0; }
.amber { color:#a66d14; background:#fff7e5; }
.blue { color:#2463d4; background:#edf3ff; }
.neutral { color:#7b879a; background:#f0f3f8; }
.al-stats { display:grid; grid-template-columns:repeat(6,minmax(0,1fr)); gap:11px; margin:0 0 19px; }
.al-stat { background:white; border:1px solid #e3e8f0; border-radius:11px; padding:17px 15px; min-height:108px; }
.al-stat > span { font-size:11px; color:#7b879c; display:block; }
.al-stat strong { display:block; color:#20314d; font-size:22px; line-height:1.4; margin:8px 0; overflow-wrap:anywhere; }
.al-stat:first-child strong { font-size:13px; }
.al-stat small { font-size:10px; color:#98a2b3; display:block; line-height:1.5; }
.al-empty { text-align:center; border:1px dashed #dfe6f0; background:#fafbfd; padding:35px 18px; border-radius:12px; }
.al-empty-mark { font-size:31px; color:#b1c2dc; }
.al-empty h3 { font-size:14px; color:#52627a; margin:9px 0; }
.al-empty p { font-size:12px; color:#94a0b1; line-height:1.8; }
.al-progress-meta { display:flex; justify-content:space-between; font-size:13px; color:#5d6c83; margin-bottom:12px; }
.al-progress { height:5px; border-radius:5px; background:#edf1f8; overflow:hidden; }
.al-progress > span { height:100%; display:block; background:#4c83ef; border-radius:5px; }
.al-plan { margin-top:18px; }
.al-step, .al-tool { background:white; border:1px solid #e5eaf2; border-radius:10px; margin-bottom:9px; overflow:hidden; }
.al-step summary, .al-tool summary { display:flex; align-items:center; gap:12px; cursor:pointer; padding:15px; list-style:none; }
.al-step summary::-webkit-details-marker, .al-tool summary::-webkit-details-marker { display:none; }
.al-step-number { height:27px; width:27px; border-radius:50%; display:grid; place-items:center; font-size:11px; background:#f0f3f9; color:#8b98ac; flex-shrink:0; }
.al-step.completed .al-step-number { background:#edf8f1; color:#209367; }
.al-step.running { border-color:#8fb5ff; }
.al-step.running .al-step-number { background:#eaf1ff; color:#2a68df; }
.al-step-main { min-width:0; flex:1; }
.al-step-main strong { display:block; font-size:12px; line-height:1.65; color:#33445d; }
.al-step-main > span { display:block; font-size:10px; color:#96a0b2; margin-top:3px; }
.al-step-time { color:#97a2b3; font-size:10px; white-space:nowrap; }
.al-step-body, .al-tool-body { padding:6px 19px 18px 53px; border-top:1px solid #f0f3f7; }
.al-kv { display:flex; gap:15px; font-size:12px; line-height:1.8; padding:7px 0; align-items:flex-start; }
.al-kv > span:first-child { min-width:98px; color:#8b96a9; flex-shrink:0; }
.al-kv code { color:#4c607b; font-size:11px; overflow-wrap:anywhere; white-space:pre-wrap; }
.al-verification { border:1px solid transparent; padding:16px 18px; border-radius:10px; margin-bottom:15px; }
.al-verification-title { font-size:14px; font-weight:650; }
.al-verification p { font-size:12px; margin:8px 0; }
.al-verification small { font-size:10px; opacity:.8; line-height:1.7; }
.al-check { display:flex; gap:12px; align-items:flex-start; padding:13px 0; border-bottom:1px solid #eff2f7; }
.al-check-icon { width:22px; height:22px; border-radius:50%; text-align:center; line-height:22px; font-size:11px; flex-shrink:0; }
.al-check > div { flex:1; min-width:0; }
.al-check strong { font-size:12px; font-weight:550; display:block; overflow-wrap:anywhere; }
.al-check small { display:block; color:#95a0b0; font-size:10px; margin-top:5px; line-height:1.7; }
.al-check > span:last-child { font-size:10px; color:#8d99ab; white-space:nowrap; }
.al-unverified { border:1px solid #f4e4bc; background:#fffcf4; border-radius:9px; padding:13px 16px; font-size:11px; color:#987123; line-height:1.9; overflow-wrap:anywhere; }
.al-unverified ul { padding-left:17px; margin:8px 0 0; }
.al-alert { border:1px solid currentColor; border-radius:9px; padding:12px 15px; margin:10px 0; font-size:12px; line-height:1.8; overflow-wrap:anywhere; }
.al-raw { margin:12px 0; font-size:11px; color:#7d8ba1; }
.al-raw summary { cursor:pointer; padding:8px 0; }
.al-raw pre { white-space:pre-wrap; overflow-wrap:anywhere; background:#f6f8fc; padding:16px; max-height:360px; overflow:auto; border:1px solid #e8edf5; border-radius:8px; color:#61718c; font-size:10px; line-height:1.8; }
.al-tool summary > div { flex:1; }
.al-tool summary strong { color:#344762; font-size:12px; display:block; }
.al-tool summary small { font-size:10px; color:#9aa4b6; display:block; margin-top:5px; }
.al-event-dot { width:8px; height:8px; background:currentColor; border-radius:50%; flex-shrink:0; }
.al-call-result { color:#8b98aa; font-size:10px; max-width:150px; text-overflow:ellipsis; overflow:hidden; white-space:nowrap; }
.al-upload-list > div { display:flex; align-items:center; gap:11px; border-bottom:1px solid #eef1f6; padding:10px 0; }
.al-upload-list strong { font-size:12px; flex:1; overflow-wrap:anywhere; color:#56667d; }
.al-upload-list small { color:#98a4b5; font-size:11px; white-space:nowrap; }
.al-file-icon { display:inline-grid; place-items:center; padding:8px 7px; min-width:38px; border-radius:7px; background:#edf4ff; color:#4579c4; font-size:10px; font-weight:650; }
.al-file-heading { display:flex; align-items:center; gap:12px; margin-bottom:5px; }
.al-file-heading strong { display:block; font-size:13px; color:#324760; overflow-wrap:anywhere; }
.al-file-heading small { display:block; color:#91a0b4; font-size:11px; margin-top:5px; }
.al-artifact-card { background:#fff !important; border:1px solid #e5eaf2 !important; border-radius:10px !important; padding:16px !important; margin-bottom:10px; }
.al-trace { border-left:1px solid #dfe7f3; margin:10px 0 10px 8px; padding-left:22px; }
.al-trace-event { position:relative; padding:0 0 20px 0; }
.al-trace-event:before { content:''; position:absolute; width:7px; height:7px; border:3px solid #f7f9fd; background:#7ba5e8; border-radius:50%; left:-29px; top:5px; }
.al-trace-event summary { cursor:pointer; list-style:none; }
.al-trace-event strong { font-size:12px; color:#425775; font-weight:600; }
.al-trace-event time { font-size:10px; color:#9ba7b8; margin-left:12px; }
.al-trace-event p { font-size:11px; line-height:1.8; color:#8491a6; margin:6px 0; overflow-wrap:anywhere; }
.al-ref { padding:10px 0; border-bottom:1px solid #eef2f7; }
.al-ref strong { color:#65758c; font-size:11px; display:block; }
.al-ref code { display:block; color:#8b98ad; font-size:10px; overflow-wrap:anywhere; line-height:1.8; }
.al-constraints { font-size:12px; color:#5a6e8a; line-height:1.9; padding-left:18px; }
#al-details .tab-nav button { font-size:12px !important; }
#al-task-id { flex:1; }
.al-task-controls button { white-space:nowrap !important; }
#al-notice { min-height:22px; color:#657792; font-size:12px; }
.gradio-container input, .gradio-container textarea { color:#22334e !important; background:#fff !important; }
.gradio-container button.primary { background:#2563eb !important; border-color:#2563eb !important; color:white !important; border-radius:8px !important; }
.gradio-container button.secondary { background:white !important; border:1px solid #dfe5ef !important; color:#566983 !important; border-radius:8px !important; }
.gradio-container button:disabled { opacity:.45 !important; }
@media(max-width:1100px) { .gradio-container { padding:20px !important; } .al-stats { grid-template-columns:repeat(3,minmax(0,1fr)); } .al-step-time { display:none; } }
@media(max-width:700px) { .gradio-container { padding:14px !important; } .al-local { display:none; } .al-stats { grid-template-columns:repeat(2,minmax(0,1fr)); } .al-task-heading { flex-direction:column; } .al-step summary { gap:8px; padding:11px; } .al-step-main strong { font-size:11px; } .al-step-body,.al-tool-body { padding:10px; } .al-kv { flex-direction:column; gap:2px; } .al-call-result { display:none; } }
"""

LIGHT_JS = """() => {
  document.documentElement.classList.remove('dark');
  document.body.classList.remove('dark');
  document.querySelectorAll('.dark').forEach(el => el.classList.remove('dark'));
}"""

TASK_URL_JS = """(id) => {
  const url = new URL(window.location.href);
  if (id) url.searchParams.set('task', id); else url.searchParams.delete('task');
  window.history.replaceState({}, '', url);
}"""
