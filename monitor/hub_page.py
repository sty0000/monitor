from __future__ import annotations


def render_hub_page() -> str:
    return """
<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Monitor Hub</title>
<style>
:root{color-scheme:dark}body{font-family:system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;margin:24px;background:#0f172a;color:#e2e8f0}.muted{color:#94a3b8}.toolbar{display:flex;flex-wrap:wrap;gap:8px;margin:16px 0}.pill,.node-tab{border:1px solid #334155;background:#111827;color:#e2e8f0;border-radius:999px;padding:6px 10px;cursor:pointer}.pill.active,.node-tab.active{border-color:#38bdf8;background:#0c4a6e}.summary{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:12px;margin:16px 0}.card,.detail{border:1px solid #334155;background:#111827;border-radius:12px;padding:14px}.metric{font-size:24px;font-weight:700}.ok{color:#22c55e}.bad{color:#ef4444}.warn{color:#f59e0b}.layout{display:grid;grid-template-columns:minmax(260px,360px) 1fr;gap:16px}.nodes{display:flex;flex-direction:column;gap:8px}.node-tab{text-align:left;border-radius:12px}.node-title{display:flex;justify-content:space-between;gap:8px}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:10px}.field{border:1px solid #1f2937;border-radius:10px;padding:10px;background:#0b1220}.label{display:block;color:#94a3b8;font-size:12px;margin-bottom:4px}pre{white-space:pre-wrap;word-break:break-word;background:#020617;border:1px solid #1f2937;border-radius:10px;padding:10px;max-height:220px;overflow:auto}table{border-collapse:collapse;width:100%;margin-top:16px}td,th{border:1px solid #334155;padding:8px;vertical-align:top}@media(max-width:820px){body{margin:12px}.layout{grid-template-columns:1fr}table{font-size:12px;display:block;overflow-x:auto;white-space:nowrap}}
</style>
</head>
<body>
<h1>Monitor Hub</h1>
<p class="muted">Lightweight read-only aggregation. It does not execute remote commands or edit remote config.</p>
<section class="summary" aria-label="Hub summary">
  <div class="card"><span class="label">Total Nodes</span><div id="totalNodes" class="metric">0</div></div>
  <div class="card"><span class="label">OK Nodes</span><div id="okNodes" class="metric ok">0</div></div>
  <div class="card"><span class="label">Alerting Nodes</span><div id="alertNodes" class="metric warn">0</div></div>
  <div class="card"><span class="label">Error Nodes</span><div id="errorNodes" class="metric bad">0</div></div>
</section>
<div class="toolbar" aria-label="Hub auth">
  <label class="muted" for="hubToken">Hub token</label>
  <input id="hubToken" type="password" autocomplete="off" placeholder="Bearer token for protected APIs">
  <button class="pill" id="saveToken">Save token locally</button>
</div>
<div class="toolbar" aria-label="Node filters">
  <button class="pill active" data-filter="all">All</button>
  <button class="pill" data-filter="ok">OK</button>
  <button class="pill" data-filter="alerting">Alerting</button>
  <button class="pill" data-filter="error">Error</button>
</div>
<main class="layout">
  <section>
    <h2>Nodes</h2>
    <div id="nodes" class="nodes"></div>
  </section>
  <section class="detail">
    <h2 id="detailTitle">Node Detail</h2>
    <p id="detailSubtitle" class="muted">Select a node to view details.</p>
    <div id="detailGrid" class="grid"></div>
    <h3>Health</h3><pre id="healthJson">{}</pre>
    <h3>Platform Summary</h3><pre id="platformJson">{}</pre>
  </section>
</main>
<section class="detail" aria-label="Recent Events">
  <h2>Recent Events</h2>
  <p class="muted">Mirrored events are append-only observations from instances. They do not execute actions.</p>
  <table aria-label="Recent mirrored events"><thead><tr><th>Time</th><th>Node</th><th>Type</th><th>Severity</th><th>Message</th><th>Event ID</th></tr></thead><tbody id="eventsBody"></tbody></table>
</section>
<table aria-label="Hub node summary table"><thead><tr><th>Node</th><th>URL</th><th>OK</th><th>Version</th><th>State</th><th>Last Sample</th><th>GPUs</th><th>Alert</th><th>Collector Errors</th><th>Notifier</th><th>Error</th></tr></thead><tbody id="body"></tbody></table>
<script>
let latestNodes = [];
let latestEvents = [];
let selectedNode = '';
let currentFilter = 'all';
function text(value){return value === null || value === undefined || value === '' ? '-' : String(value)}
function keys(o){return Object.keys(o||{}).join(', ') || '-'}
function pretty(o){return JSON.stringify(o || {}, null, 2)}
function setText(id, value){document.getElementById(id).textContent = text(value)}
function matchesFilter(node){
  if(currentFilter === 'ok') return !!node.ok && !node.active_alert;
  if(currentFilter === 'alerting') return !!node.active_alert;
  if(currentFilter === 'error') return !node.ok || !!node.error;
  return true;
}
function filteredNodes(){return latestNodes.filter(matchesFilter)}
function chooseNode(name){selectedNode = name; render();}
function renderSummary(){
  setText('totalNodes', latestNodes.length);
  setText('okNodes', latestNodes.filter(n => n.ok).length);
  setText('alertNodes', latestNodes.filter(n => n.active_alert).length);
  setText('errorNodes', latestNodes.filter(n => !n.ok || n.error).length);
}
function addField(parent, label, value, className){
  const box = document.createElement('div'); box.className = 'field';
  const labelEl = document.createElement('span'); labelEl.className = 'label'; labelEl.textContent = label;
  const valueEl = document.createElement('div'); if(className) valueEl.className = className; valueEl.textContent = text(value);
  box.appendChild(labelEl); box.appendChild(valueEl); parent.appendChild(box);
}
function renderNodes(){
  const container = document.getElementById('nodes'); container.replaceChildren();
  const nodes = filteredNodes();
  if(!nodes.find(n => n.name === selectedNode)) selectedNode = nodes[0]?.name || '';
  nodes.forEach(node => {
    const btn = document.createElement('button'); btn.className = 'node-tab' + (node.name === selectedNode ? ' active' : ''); btn.onclick = () => chooseNode(node.name);
    const title = document.createElement('div'); title.className = 'node-title';
    const name = document.createElement('strong'); name.textContent = text(node.name);
    const state = document.createElement('span'); state.className = node.ok ? 'ok' : 'bad'; state.textContent = node.ok ? 'OK' : 'ERROR';
    title.appendChild(name); title.appendChild(state);
    const meta = document.createElement('div'); meta.className = 'muted'; meta.textContent = text(node.monitor_state) + ' · GPUs ' + text((node.gpu_ids || []).join(','));
    btn.appendChild(title); btn.appendChild(meta); container.appendChild(btn);
  });
  if(nodes.length === 0){const empty = document.createElement('p'); empty.className = 'muted'; empty.textContent = 'No nodes match this filter.'; container.appendChild(empty);}
}
function renderDetail(){
  const node = latestNodes.find(n => n.name === selectedNode);
  document.getElementById('detailGrid').replaceChildren();
  if(!node){setText('detailTitle','Node Detail'); setText('detailSubtitle','Select a node to view details.'); setText('healthJson','{}'); setText('platformJson','{}'); return;}
  setText('detailTitle', node.name);
  setText('detailSubtitle', node.base_url);
  const grid = document.getElementById('detailGrid');
  addField(grid, 'OK', node.ok ? 'true' : 'false', node.ok ? 'ok' : 'bad');
  addField(grid, 'State', node.monitor_state);
  addField(grid, 'Version', node.version);
  addField(grid, 'Last Sample', node.last_sample_timestamp);
  addField(grid, 'GPU Count', node.gpu_count);
  addField(grid, 'GPU IDs', (node.gpu_ids || []).join(','));
  addField(grid, 'Active Alert', node.active_alert || 'none', node.active_alert ? 'warn' : 'ok');
  addField(grid, 'Collector Errors', keys(node.collector_errors));
  addField(grid, 'Notifier', keys(node.notifier_health));
  addField(grid, 'Error', node.error || 'none', node.error ? 'bad' : 'ok');
  setText('healthJson', pretty(node.health));
  setText('platformJson', pretty(node.platform_summary));
}
function renderTable(){
  const tbody = document.getElementById('body'); tbody.replaceChildren();
  filteredNodes().forEach(node => {
    const row = document.createElement('tr');
    [node.name,node.base_url,node.ok,node.version,node.monitor_state,node.last_sample_timestamp,(node.gpu_ids||[]).join(','),node.active_alert||'',keys(node.collector_errors),keys(node.notifier_health),node.error||''].forEach(value => {const cell = document.createElement('td'); cell.textContent = text(value); row.appendChild(cell);});
    tbody.appendChild(row);
  });
}
function renderEvents(){
  const tbody = document.getElementById('eventsBody'); tbody.replaceChildren();
  latestEvents.forEach(event => {
    const row = document.createElement('tr');
    [event.created_at || event.timestamp || '', event.node_id || event.node_name || event.instance || '', event.event_type, event.severity || '', event.message || event.subject || '', event.event_id].forEach(value => {const cell = document.createElement('td'); cell.textContent = text(value); row.appendChild(cell);});
    tbody.appendChild(row);
  });
}
function render(){renderSummary(); renderNodes(); renderDetail(); renderTable(); renderEvents();}
function hubHeaders(){const token = localStorage.getItem('monitorHubToken') || ''; return token ? {'Authorization': 'Bearer ' + token} : {}}
function refreshEvents(){fetch('/api/hub/events?limit=20', {headers: hubHeaders()}).then(r=>r.json()).then(data=>{latestEvents = data.events || []; renderEvents();}).catch(()=>{latestEvents = []; renderEvents();});}
function refresh(){fetch('/api/summary', {headers: hubHeaders()}).then(r=>r.json()).then(data=>{latestNodes = data.nodes || []; render();}).catch(err=>{latestNodes = [{name:'hub', ok:false, error:String(err)}]; render();}); refreshEvents();}
document.getElementById('hubToken').value = localStorage.getItem('monitorHubToken') || '';
document.getElementById('saveToken').addEventListener('click', () => {localStorage.setItem('monitorHubToken', document.getElementById('hubToken').value.trim()); refresh();});
document.querySelectorAll('.pill').forEach(btn => btn.addEventListener('click', () => {if(!btn.dataset.filter) return; document.querySelectorAll('.pill[data-filter]').forEach(b => b.classList.remove('active')); btn.classList.add('active'); currentFilter = btn.dataset.filter; render();}));
refresh();setInterval(refresh,5000)
</script>
</body>
</html>
"""
