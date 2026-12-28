from __future__ import annotations


def render_dashboard_page() -> str:
    return """
<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>GPU Monitor Dashboard</title>
  <style>
    :root {
      color-scheme: dark;
      --bg: #070b10;
      --panel: #0d131b;
      --panel-2: #101925;
      --line: #203040;
      --line-soft: rgba(148, 163, 184, 0.18);
      --text: #e8edf2;
      --muted: #7f8d9c;
      --ok: #33d17a;
      --warn: #f6c177;
      --bad: #ff6b6b;
      --accent: #67e8f9;
      --accent-2: #a7f3d0;
      --input-bg: #070b10;
      --button-bg: #121d29;
      --button-hover: #162536;
      --head-bg: #111b27;
      --chart-bg: #05080d;
      --bg-radial: rgba(103, 232, 249, 0.10);
      --grid-a: rgba(255, 255, 255, 0.025);
      --grid-b: rgba(255, 255, 255, 0.018);
      --shadow: 0 18px 60px rgba(0, 0, 0, 0.32);
    }
    body[data-theme="light"] {
      color-scheme: light;
      --bg: #f5f8fb;
      --panel: #ffffff;
      --panel-2: #eef5f8;
      --line: #c8d6df;
      --line-soft: rgba(72, 92, 108, 0.18);
      --text: #14202b;
      --muted: #657686;
      --ok: #12834a;
      --warn: #a76400;
      --bad: #c93636;
      --accent: #0891b2;
      --accent-2: #047857;
      --input-bg: #ffffff;
      --button-bg: #eaf3f7;
      --button-hover: #dcecf2;
      --head-bg: #edf5f8;
      --chart-bg: #ffffff;
      --bg-radial: rgba(8, 145, 178, 0.13);
      --grid-a: rgba(20, 32, 43, 0.035);
      --grid-b: rgba(20, 32, 43, 0.022);
      --shadow: 0 16px 42px rgba(33, 54, 72, 0.12);
    }
    * { box-sizing: border-box; }
    html, body { min-height: 100%; }
    body {
      margin: 0;
      background:
        radial-gradient(circle at 12% 8%, var(--bg-radial), transparent 28%),
        linear-gradient(135deg, var(--grid-a) 0 25%, transparent 25% 50%, var(--grid-b) 50% 75%, transparent 75%),
        var(--bg);
      background-size: auto, 18px 18px, auto;
      color: var(--text);
      font-family: "Aptos Narrow", "Bahnschrift", "Segoe UI", sans-serif;
      letter-spacing: 0.01em;
      overflow: hidden;
    }
    .shell { height: 100vh; padding: 14px; display: grid; grid-template-rows: auto 1fr; gap: 12px; }
    .topbar {
      display: grid;
      grid-template-columns: minmax(260px, 1fr) auto minmax(260px, 420px);
      gap: 12px;
      align-items: center;
      min-height: 72px;
    }
    .brand {
      background: linear-gradient(135deg, color-mix(in srgb, var(--panel) 92%, transparent), color-mix(in srgb, var(--panel-2) 74%, transparent));
      border: 1px solid var(--line);
      border-radius: 18px;
      padding: 12px 16px;
      box-shadow: var(--shadow);
    }
    h1 { margin: 0; font-size: clamp(22px, 2.1vw, 34px); line-height: 1; font-weight: 800; letter-spacing: -0.04em; }
    .meta-line { display: flex; gap: 14px; flex-wrap: wrap; margin-top: 8px; color: var(--muted); font-size: 13px; }
    .token-box {
      display: flex;
      gap: 8px;
      align-items: center;
      justify-content: flex-end;
      background: color-mix(in srgb, var(--panel) 72%, transparent);
      border: 1px solid var(--line-soft);
      border-radius: 16px;
      padding: 10px;
    }
    input, select {
      min-width: 0;
      border: 1px solid var(--line);
      border-radius: 10px;
      background: var(--input-bg);
      color: var(--text);
      padding: 8px 10px;
      outline: none;
    }
    input:focus, select:focus { border-color: var(--accent); box-shadow: 0 0 0 3px rgba(103, 232, 249, 0.12); }
    button {
      border: 1px solid var(--line);
      border-radius: 999px;
      background: var(--button-bg);
      color: var(--text);
      padding: 7px 11px;
      font: inherit;
      font-weight: 700;
      cursor: pointer;
      transition: transform 120ms ease, border-color 120ms ease, background 120ms ease;
    }
    button:hover { transform: translateY(-1px); border-color: var(--accent); background: var(--button-hover); }
    button:disabled { cursor: not-allowed; opacity: 0.48; transform: none; }
    .main-grid { min-height: 0; display: grid; grid-template-columns: minmax(520px, 1.4fr) minmax(430px, 0.9fr); grid-template-rows: 170px minmax(0, 1fr); gap: 12px; }
    .row { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; }
    .card {
      min-width: 0;
      background: linear-gradient(180deg, color-mix(in srgb, var(--panel-2) 94%, transparent), color-mix(in srgb, var(--panel) 94%, transparent));
      border: 1px solid var(--line);
      border-radius: 18px;
      padding: 12px;
      box-shadow: var(--shadow);
    }
    .status-card { position: relative; overflow: hidden; }
    .status-card::before { content: ""; position: absolute; inset: 0 0 auto 0; height: 3px; background: linear-gradient(90deg, var(--accent), transparent); opacity: 0.65; }
    .status-card h3, .card h3 { margin: 0 0 8px; color: var(--muted); font-size: 12px; font-weight: 800; text-transform: uppercase; letter-spacing: 0.13em; }
    .metric-value { font-size: clamp(18px, 2vw, 30px); font-weight: 850; letter-spacing: -0.04em; }
    .wide-card { width: 100%; }
    .left-stack, .right-stack { min-height: 0; display: grid; gap: 12px; }
    .left-stack { grid-template-rows: minmax(0, 1fr) minmax(150px, 0.58fr) minmax(0, 0.82fr); }
    .right-stack { grid-row: 1 / span 2; grid-column: 2; grid-template-rows: auto minmax(0, 0.9fr) minmax(0, 0.75fr) minmax(0, 1fr); }
    .panel-head { display: flex; justify-content: space-between; align-items: center; gap: 10px; margin-bottom: 8px; }
    .toolbar { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; color: var(--muted); font-size: 12px; }
    .table-wrap { overflow: auto; max-height: 100%; border: 1px solid var(--line-soft); border-radius: 12px; }
    table { border-collapse: collapse; width: 100%; font-size: 13px; }
    th, td { border-bottom: 1px solid var(--line-soft); padding: 7px 8px; text-align: left; vertical-align: top; }
    th { position: sticky; top: 0; z-index: 1; background: var(--head-bg); color: var(--muted); font-size: 11px; text-transform: uppercase; letter-spacing: 0.09em; }
    tr:last-child td { border-bottom: 0; }
    pre { white-space: pre-wrap; word-break: break-word; margin: 0; font-family: "Cascadia Mono", "Consolas", monospace; font-size: 12px; line-height: 1.35; }
    .ok { color: var(--ok); }
    .warn { color: var(--warn); }
    .bad { color: var(--bad); }
    .muted { color: var(--muted); }
    .chart-scroll { overflow: hidden; padding-bottom: 0; height: calc(100% - 48px); }
    .chart { width: 100%; height: 100%; max-width: none; background: var(--chart-bg); border: 1px solid var(--line-soft); border-radius: 14px; display: block; }
    .chart-toolbar { margin: 0; }
    .chart-tooltip { min-height: 80px; background: #020617; border: 1px solid #334155; border-radius: 8px; padding: 8px; }
    .advanced-shell { min-height: 0; display: grid; grid-template-rows: auto minmax(0, 1fr); gap: 10px; }
    details.advanced { min-height: 0; display: contents; }
    details.advanced > summary { list-style: none; color: var(--muted); cursor: default; font-size: 12px; font-weight: 800; text-transform: uppercase; letter-spacing: 0.13em; }
    details.advanced > summary::-webkit-details-marker { display: none; }
    .action-bar { display: flex; gap: 7px; flex-wrap: wrap; margin: 0; }
    .compact-grid { min-height: 0; display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
    .mini-card { min-height: 0; max-height: 170px; overflow: auto; }
    .config-card { min-height: 0; overflow: auto; }
    #configEditorFields { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
    #configEditorFields > div { border: 1px solid var(--line-soft); border-radius: 12px; padding: 8px; background: color-mix(in srgb, var(--bg) 45%, transparent); }
    #configEditorFields input:not([type="checkbox"]), #configEditorFields select { width: 100%; margin-top: 5px; }
    .log-tabs { min-height: 0; display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
    .theme-toggle { display: flex; gap: 6px; padding: 4px; border: 1px solid var(--line-soft); border-radius: 999px; background: color-mix(in srgb, var(--bg) 55%, transparent); }
    .theme-toggle button { margin: 0; padding: 6px 10px; border-color: transparent; background: transparent; color: var(--muted); }
    .theme-toggle button.active { background: var(--button-bg); border-color: var(--line); color: var(--text); }
    @media (max-width: 1100px) {
      body { overflow: auto; }
      .shell { min-height: 100vh; height: auto; }
      .topbar, .main-grid { grid-template-columns: 1fr; grid-template-rows: none; }
      .right-stack { grid-row: auto; grid-column: auto; }
      .row, .compact-grid, .log-tabs, #configEditorFields { grid-template-columns: 1fr 1fr; }
      .chart-scroll { overflow-x: auto; height: 260px; }
      .chart { width: 960px; height: 240px; }
    }
    @media (max-width: 720px) {
      .shell { padding: 10px; }
      .row, .compact-grid, .log-tabs, #configEditorFields { grid-template-columns: 1fr; }
      .token-box { justify-content: stretch; flex-direction: column; align-items: stretch; }
      table { white-space: nowrap; }
      button { width: 100%; }
    }
  </style>
</head>
<body>
<div class="shell">
  <header class="topbar">
    <div class="brand">
      <h1 id="pageTitle">GPU Monitor Dashboard</h1>
      <div class="meta-line"><span>设备名：<strong id="instanceName">-</strong></span><span>版本：<strong id="versionText">-</strong></span></div>
    </div>
    <div class="card"><h3>轻量单页控制台</h3><div class="muted">首屏聚焦 GPU、进程、趋势与必要控制；深度诊断在右侧原位展开。</div></div>
    <div class="token-box">
      <div class="theme-toggle" aria-label="Theme mode">
        <button id="themeLight" type="button">Bright</button>
        <button id="themeDark" type="button">Dark</button>
      </div>
      <input id="token" type="password" placeholder="Bearer Token（启用鉴权时填写）" />
      <button id="saveToken">应用 Token</button>
    </div>
  </header>

  <main class="main-grid">
    <div class="row" id="overviewRow">
      <div class="card status-card"><h3>Monitor State</h3><div class="metric-value" id="monitorState">-</div></div>
      <div class="card status-card"><h3>Active Alert</h3><div class="metric-value" id="activeAlertState">-</div></div>
      <div class="card status-card"><h3>GPU Workload</h3><div id="gpuOverviewState">-</div></div>
      <div class="card status-card"><h3>Training Status</h3><div class="metric-value" id="trainingState">-</div></div>
      <div class="card status-card"><h3>System / Unified Memory</h3><div id="memoryBody">-</div></div>
    </div>

    <section class="left-stack">
      <div class="card wide-card">
        <div class="panel-head"><h3>GPU Snapshot</h3><span class="muted">实时采样</span></div>
        <div class="table-wrap">
          <table>
            <thead><tr><th>GPU</th><th>Util %</th><th id="gpuMemHeader">Mem MB</th><th>Power W</th><th>Temp C</th><th>PIDs</th><th>Device Error</th><th>GPU Error Alert</th></tr></thead>
            <tbody id="gpuBody"></tbody>
          </table>
        </div>
      </div>

      <div class="card wide-card">
        <div class="panel-head">
          <h3>Top Processes</h3>
          <div class="toolbar">
            <button id="sortCpu">Sort by CPU</button>
            <button id="sortMem">Sort by Memory</button>
            <span id="processSortState">CPU</span>
          </div>
        </div>
        <div class="table-wrap">
          <table>
            <thead><tr><th>PID</th><th>User</th><th>CPU %</th><th>Mem %</th><th>RSS MB</th><th>Command</th><th>Args</th></tr></thead>
            <tbody id="processBody"></tbody>
          </table>
        </div>
      </div>

      <div class="card config-card" id="configEditorCard">
        <div class="panel-head"><h3>Config Editor</h3><div><button id="btnConfigPreview">Preview Config Change</button><button id="btnConfigApply" disabled>Apply Previewed Change</button></div></div>
        <div class="muted">Only whitelisted low-risk fields are shown. token, host, port, notifier secrets, logging paths and systemd paths are not editable.</div>
        <div id="configEditorFields">Loading editable fields...</div>
        <div class="muted" id="configApplyHint">Preview must pass before apply. Apply creates a backup and reloads config.</div>
        <pre id="configPreviewBody">-</pre>
      </div>
    </section>

    <aside class="right-stack">
      <div class="card wide-card">
        <div class="panel-head">
          <h3>History Trend</h3>
          <div class="toolbar chart-toolbar"><label for="historyGpuSelect">GPU:</label><select id="historyGpuSelect"><option value="all">All</option></select></div>
        </div>
        <div class="muted" id="historyWindowLabel">最近样本：GPU Util % / Temp C，告警见事件轴。</div>
        <div class="chart-scroll"><canvas id="historyChart" class="chart" width="960" height="240"></canvas></div>
      </div>

      <section class="advanced-shell">
        <details class="advanced" open>
          <summary>Advanced controls and diagnostics</summary>
          <div class="action-bar">
            <button id="btnEnable">Enable Notify</button><button id="btnDisable">Disable Notify</button>
            <button id="btnLowUsageEnable">Enable Low Usage Notify</button><button id="btnLowUsageDisable">Disable Low Usage Notify</button>
            <button id="btnTest">Send Test</button><button id="btnReload">Reload Config</button>
            <button id="btnAckAlert" title="Acknowledge current alert: stop repeating this active alert until it clears or is reset.">Acknowledge Current Alert</button>
            <button id="btnSilenceAlert" title="Silence current alert for one hour.">Silence Current Alert 1h</button>
            <button id="btnSilenceToday" title="Silence current alert until local end of day.">Silence Today</button>
            <button id="btnSilencePermanent" title="Silence current alert until cleared manually.">Silence Permanent</button>
            <button id="btnClearSilence" title="Clear acknowledge and silence state for current alert.">Clear Ack/Silence</button>
          </div>
          <div class="compact-grid">
            <div class="card mini-card"><h3>Notify</h3><div id="notifyState">-</div><div id="lowUsageNotifyState">-</div></div>
            <div class="card mini-card"><h3>Intervals</h3><div id="intervalState">-</div><h3>Channels</h3><div id="routeState">-</div></div>
            <div class="card mini-card"><h3>Alert Silence</h3><pre id="silenceState">-</pre></div>
            <div class="card mini-card"><h3>Platform</h3><pre id="platformBody">-</pre></div>
            <div class="card mini-card"><h3>Control Result</h3><pre id="controlResult">No action yet.</pre></div>
            <div class="card mini-card"><h3>Alert Timeline</h3><pre id="timelineBody">-</pre></div>
          </div>
        </details>
      </section>

      <div class="log-tabs">
        <div class="card"><h3>Notifier Health</h3><pre id="notifierHealthBody">-</pre></div>
        <div class="card"><h3>Health</h3><pre id="healthBody">-</pre></div>
      </div>
    </aside>

    <div class="card"><h3>Recent Events</h3><pre id="events">-</pre></div>
  </main>
</div>

<script>
var bearerToken = '';
var processSortKey = 'cpu';
var editableConfigFields = [];
var lastConfigPreviewOk = false;
var themeMode = 'light';

function applyTheme(mode) {
  themeMode = mode === 'dark' ? 'dark' : 'light';
  document.body.setAttribute('data-theme', themeMode);
  var light = document.getElementById('themeLight');
  var dark = document.getElementById('themeDark');
  if (light && dark) {
    light.className = themeMode === 'light' ? 'active' : '';
    dark.className = themeMode === 'dark' ? 'active' : '';
  }
  try { window.localStorage.setItem('gpu-monitor-theme', themeMode); } catch (err) {}
}

function loadTheme() {
  var saved = '';
  try { saved = window.localStorage.getItem('gpu-monitor-theme') || ''; } catch (err) {}
  if (!saved && window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches) {
    saved = 'dark';
  }
  applyTheme(saved || 'light');
}

function buildHeaders() {
  var headers = { 'Content-Type': 'application/json' };
  if (bearerToken) {
    headers.Authorization = 'Bearer ' + bearerToken;
  }
  return headers;
}


function setControlResult(message, payload) {
  var detail = payload === undefined ? '' : '\\n' + JSON.stringify(payload, null, 2);
  document.getElementById('controlResult').textContent = message + detail;
}

function runAction(label, url, body) {
  setControlResult(label + ' ...');
  return api(url, 'POST', body || {}).then(function (payload) {
    var ok = payload && payload.ok !== false;
    setControlResult(label + (ok ? ' succeeded' : ' returned an error'), payload);
    return refresh();
  }).catch(function (err) {
    setControlResult(label + ' failed: ' + err.message);
  });
}

function api(url, method, body) {
  if (!method) {
    method = 'GET';
  }
  return fetch(url, {
    method: method,
    headers: buildHeaders(),
    body: body ? JSON.stringify(body) : null,
  }).then(function (resp) {
    if (!resp.ok) {
      return resp.text().catch(function () { return ''; }).then(function (text) {
        throw new Error('HTTP ' + resp.status + ': ' + text);
      });
    }
    var type = resp.headers.get('content-type') || '';
    if (type.indexOf('application/json') >= 0) {
      return resp.json();
    }
    return resp.text();
  });
}

function fmtEvents(events) {
  return events.map(function (event) {
    var extra = event.extra ? '\\n' + JSON.stringify(event.extra, null, 2) : '';
    return '[' + event.ts + '] ' + event.kind + ': ' + event.message + extra;
  }).join('\\n\\n');
}


var historyGpuSelection = 'all';
var latestHistory = { points: [], events: [] };
var historyPointPositions = [];

function formatTimeLabel(timestamp) {
  if (!timestamp) { return '-'; }
  var date = new Date(timestamp);
  if (isNaN(date.getTime())) { return String(timestamp); }
  return date.toLocaleTimeString();
}

function collectHistoryGpuIds(points) {
  var seen = {};
  var ids = [];
  points.forEach(function (point) {
    (point.gpus || []).forEach(function (gpu) {
      if (gpu.index === undefined || gpu.index === null) { return; }
      var key = String(gpu.index);
      if (!seen[key]) {
        seen[key] = true;
        ids.push(gpu.index);
      }
    });
  });
  return ids.sort(function (a, b) { return Number(a) - Number(b); });
}

function syncHistoryGpuSelect(points) {
  var select = document.getElementById('historyGpuSelect');
  if (!select) { return; }
  var gpuIds = collectHistoryGpuIds(points);
  var previous = historyGpuSelection || select.value || 'all';
  var options = ['<option value="all">All</option>'].concat(gpuIds.map(function (gpuId) {
    return '<option value="' + gpuId + '">GPU' + gpuId + '</option>';
  }));
  select.innerHTML = options.join('');
  var values = ['all'].concat(gpuIds.map(String));
  historyGpuSelection = values.indexOf(String(previous)) >= 0 ? String(previous) : 'all';
  select.value = historyGpuSelection;
}

function gpuAtPoint(point, gpuIndex) {
  return ((point.gpus || []).filter(function (item) { return String(item.index) === String(gpuIndex); })[0]) || null;
}

function drawSeries(ctx, data, color) {
  ctx.strokeStyle = color;
  ctx.fillStyle = color;
  ctx.lineWidth = 2;
  ctx.beginPath();
  var started = false;
  data.forEach(function (point) {
    if (!point) { return; }
    if (!started) { ctx.moveTo(point.x, point.y); started = true; }
    else { ctx.lineTo(point.x, point.y); }
  });
  if (started) { ctx.stroke(); }
  data.forEach(function (point) {
    if (!point) { return; }
    ctx.beginPath();
    ctx.arc(point.x, point.y, 2.5, 0, Math.PI * 2);
    ctx.fill();
  });
}

function drawLegend(ctx, items, width) {
  var x = width - 12;
  var y = 18;
  ctx.font = '12px sans-serif';
  ctx.textAlign = 'right';
  ctx.textBaseline = 'middle';
  items.forEach(function (item) {
    var textWidth = ctx.measureText(item.label).width;
    var boxX = x - textWidth - 22;
    ctx.fillStyle = item.color;
    ctx.fillRect(boxX, y - 5, 10, 10);
    ctx.fillStyle = getComputedStyle(document.body).getPropertyValue('--text').trim() || '#e2e8f0';
    ctx.fillText(item.label, x, y);
    y += 18;
  });
  ctx.textAlign = 'left';
  ctx.textBaseline = 'alphabetic';
}

function historyScale(value, top, bottom) {
  return bottom - Math.max(0, Math.min(100, Number(value))) / 100 * (bottom - top);
}

function drawHistory(history) {
  latestHistory = history || { points: [], events: [] };
  var canvas = document.getElementById('historyChart');
  if (!canvas) { return; }
  var ctx = canvas.getContext('2d');
  var width = canvas.width;
  var height = canvas.height;
  var left = 48;
  var right = width - 16;
  var top = 22;
  var bottom = height - 34;
  ctx.clearRect(0, 0, width, height);
  ctx.fillStyle = getComputedStyle(document.body).getPropertyValue('--chart-bg').trim() || '#05080d';
  ctx.fillRect(0, 0, width, height);
  var points = (history && history.points) || [];
  syncHistoryGpuSelect(points);
  historyPointPositions = [];
  var windowLabel = document.getElementById('historyWindowLabel');
  if (windowLabel) {
    windowLabel.textContent = points.length ? ('Showing last ' + points.length + ' samples, ' + formatTimeLabel(points[0].timestamp) + ' - ' + formatTimeLabel(points[points.length - 1].timestamp)) : 'No history samples yet.';
  }
  if (!points.length) {
    ctx.fillStyle = '#94a3b8';
    ctx.fillText('No history yet', left, 42);
    return;
  }

  ctx.strokeStyle = getComputedStyle(document.body).getPropertyValue('--line').trim() || '#334155';
  ctx.fillStyle = getComputedStyle(document.body).getPropertyValue('--muted').trim() || '#94a3b8';
  ctx.lineWidth = 1;
  [0, 25, 50, 75, 100].forEach(function (tick) {
    var y = historyScale(tick, top, bottom);
    ctx.beginPath();
    ctx.moveTo(left, y);
    ctx.lineTo(right, y);
    ctx.stroke();
    ctx.fillText(String(tick), 12, y + 4);
  });
  [0, 0.5, 1].forEach(function (ratio) {
    var x = left + ratio * (right - left);
    var index = Math.round(ratio * (points.length - 1));
    ctx.fillText(formatTimeLabel(points[index].timestamp), Math.max(left, x - 34), height - 10);
  });

  function xForIndex(i) {
    return points.length === 1 ? left : left + (i / (points.length - 1)) * (right - left);
  }
  historyPointPositions = points.map(function (point, i) { return { x: xForIndex(i), point: point, index: i }; });
  var gpuIds = collectHistoryGpuIds(points);
  var colors = ['#38bdf8', '#a78bfa', '#22c55e', '#f59e0b', '#ec4899', '#14b8a6', '#f97316', '#eab308'];
  var selection = historyGpuSelection || 'all';
  if (selection === 'all') {
    gpuIds.forEach(function (gpuId, colorIndex) {
      var data = points.map(function (point, i) {
        var gpu = gpuAtPoint(point, gpuId);
        var value = gpu && gpu.utilization_gpu;
        if (value === null || value === undefined) { return null; }
        return { x: xForIndex(i), y: historyScale(value, top, bottom) };
      });
      drawSeries(ctx, data, colors[colorIndex % colors.length]);
    });
    drawLegend(ctx, gpuIds.map(function (gpuId, colorIndex) {
      return { color: colors[colorIndex % colors.length], label: 'GPU' + gpuId + ' util' };
    }), width);
  } else {
    var singleGpuSeries = [
      { key: 'utilization_gpu', color: '#38bdf8', label: 'GPU' + selection + ' Util %' },
      { key: 'temperature_c', color: '#f97316', label: 'GPU' + selection + ' Temp C' },
      { key: 'power_draw_w', color: '#22c55e', label: 'GPU' + selection + ' Power W' },
    ];
    singleGpuSeries.forEach(function (spec) {
      var data = points.map(function (point, i) {
        var gpu = gpuAtPoint(point, selection);
        var value = gpu && gpu[spec.key];
        if (value === null || value === undefined) { return null; }
        return { x: xForIndex(i), y: historyScale(value, top, bottom) };
      });
      drawSeries(ctx, data, spec.color);
    });
    drawLegend(ctx, singleGpuSeries, width);
  }

}

function renderTimeline(history) {
  var events = ((history && history.events) || []).filter(function (event) {
    return event.kind === 'notify_sent' || event.kind === 'error' || event.kind === 'system';
  }).slice(0, 20);
  document.getElementById('timelineBody').textContent = events.map(function (event) {
    return '[' + event.ts + '] ' + event.kind + ': ' + event.message;
  }).join('\\n') || '-';
}

function parseConfigValue(raw, typeName) {
  if (typeName === 'boolean') {
    return raw === true || raw === 'true';
  }
  if (typeName === 'integer') {
    return parseInt(raw, 10);
  }
  if (typeName === 'integer|null') {
    return raw === '' || raw === 'null' ? null : parseInt(raw, 10);
  }
  if (typeName === 'number') {
    return Number(raw);
  }
  if (typeName === 'list[string]') {
    return raw.split(',').map(function (item) { return item.trim(); }).filter(Boolean);
  }
  return raw;
}

function controlForField(field) {
  var id = 'configField_' + field.path.replace(/[^a-zA-Z0-9]/g, '_');
  var label = '<label for="' + id + '"><strong>' + field.path + '</strong><br><span class="muted">' + field.description + '</span></label>';
  if (field.type === 'boolean') {
    return '<div><input id="' + id + '" data-config-path="' + field.path + '" data-config-type="' + field.type + '" type="checkbox" /> ' + label + '</div>';
  }
  if (field.type === 'enum') {
    return '<div>' + label + '<br><select id="' + id + '" data-config-path="' + field.path + '" data-config-type="' + field.type + '"><option value="any">any</option><option value="all">all</option><option value="majority">majority</option><option value="selected_primary">selected_primary</option></select></div>';
  }
  var inputType = field.type === 'number' || field.type === 'integer' || field.type === 'integer|null' ? 'number' : 'text';
  var placeholder = field.type === 'list[string]' ? 'wecom,telegram' : field.type;
  return '<div>' + label + '<br><input id="' + id + '" data-config-path="' + field.path + '" data-config-type="' + field.type + '" type="' + inputType + '" placeholder="' + placeholder + '" /></div>';
}

function loadConfigEditor() {
  api('/api/config/editable').then(function (payload) {
    editableConfigFields = payload.fields || [];
    document.getElementById('configEditorFields').innerHTML = editableConfigFields.map(controlForField).join('') || 'No editable fields';
  }).catch(function (err) {
    document.getElementById('configEditorFields').textContent = 'Load editable fields failed: ' + err.message;
  });
}

function collectConfigUpdates() {
  var updates = {};
  Array.prototype.forEach.call(document.querySelectorAll('[data-config-path]'), function (input) {
    var path = input.getAttribute('data-config-path');
    var typeName = input.getAttribute('data-config-type');
    var raw = input.type === 'checkbox' ? input.checked : input.value;
    if (input.type !== 'checkbox' && String(raw).trim() === '') { return; }
    updates[path] = parseConfigValue(raw, typeName);
  });
  return updates;
}

function previewConfigChange() {
  lastConfigPreviewOk = false;
  document.getElementById('btnConfigApply').disabled = true;
  var updates = collectConfigUpdates();
  api('/api/config/preview', 'POST', { updates: updates }).then(function (payload) {
    lastConfigPreviewOk = !!payload.ok;
    document.getElementById('btnConfigApply').disabled = !lastConfigPreviewOk;
    document.getElementById('configPreviewBody').textContent = JSON.stringify(payload.changes || [], null, 2) + '\\n\\nvalidation:\\n' + JSON.stringify(payload.validation || {}, null, 2) + '\\n\\ndiff:\\n' + (payload.diff || '');
  }).catch(function (err) {
    document.getElementById('configPreviewBody').textContent = 'Preview failed; apply is disabled.\\n' + err.message;
  });
}

function applyConfigChange() {
  if (!lastConfigPreviewOk) {
    document.getElementById('configPreviewBody').textContent = 'Preview must pass before apply.';
    return;
  }
  if (!window.confirm('Apply previewed config change? A backup will be created before reload.')) {
    return;
  }
  api('/api/config/apply', 'POST', { updates: collectConfigUpdates() }).then(function (payload) {
    lastConfigPreviewOk = false;
    document.getElementById('btnConfigApply').disabled = true;
    document.getElementById('configPreviewBody').textContent = 'Apply result:\\n' + JSON.stringify(payload, null, 2) + '\\n\\nbackup_path: ' + (payload.backup_path || '-');
    return refresh();
  }).catch(function (err) {
    lastConfigPreviewOk = false;
    document.getElementById('btnConfigApply').disabled = true;
    document.getElementById('configPreviewBody').textContent = 'Apply failed. If reload failed, backend reports rolled_back=true.\\n' + err.message;
  });
}

function render(status, health, history) {
  var instanceName = ((status.config_summary || {}).monitor || {}).instance_name || '-';
  document.getElementById('instanceName').textContent = instanceName;
  document.getElementById('pageTitle').textContent = 'GPU Monitor Dashboard - ' + instanceName;
  document.getElementById('versionText').textContent = status.version || '-';
  document.title = 'GPU Monitor Dashboard - ' + instanceName;
  var state = status.monitor_state || '-';
  var cls = state === 'ACTIVE' ? 'ok' : ((state.indexOf('ALERT') >= 0 || state === 'ERROR') ? 'bad' : 'warn');
  document.getElementById('monitorState').innerHTML = '<span class="' + cls + '">' + state + '</span><div>' + (status.reason || '') + '</div>';
  var activeAlert = status.active_alert || (state.indexOf('ALERT') >= 0 ? state : 'None');
  var activeAlertClass = activeAlert === 'None' ? 'ok' : 'bad';
  document.getElementById('activeAlertState').innerHTML = '<span class="' + activeAlertClass + '">' + activeAlert + '</span>';
  document.getElementById('notifyState').innerHTML = status.notify_enabled ? '<span class="ok">ON</span>' : '<span class="warn">OFF</span>';
  document.getElementById('lowUsageNotifyState').innerHTML = 'Low usage: ' + (status.low_usage_notify_enabled ? '<span class="ok">ON</span>' : '<span class="warn">OFF</span>');
  document.getElementById('intervalState').textContent = status.interval_seconds + 's / cooldown ' + status.cooldown_minutes + 'm / global ' + status.min_interval_minutes + 'm';
  document.getElementById('routeState').textContent = (status.notifier_order_active || []).join(' -> ') || '(none)';
  document.getElementById('silenceState').textContent = 'Ack: ' + JSON.stringify(status.acknowledged_alerts || []) + '\\nTemp: ' + JSON.stringify(status.silenced_alerts_until || {}) + '\\nPermanent: ' + JSON.stringify(status.silenced_alerts_permanent || []);

  var platformSummary = ((status.sample || {}).platform_summary) || status.platform_summary || {};
  var systemMemory = (status.sample && status.sample.system_memory) || {};
  var training = (status.sample && status.sample.training) || status.training || {};
  document.getElementById('trainingState').textContent = (training.status || 'UNKNOWN') + ' · ' + (training.source || 'unknown');
  var isUnifiedMemoryPlatform = platformSummary.profile === 'dgx_spark';
  var memoryLabel = isUnifiedMemoryPlatform ? 'GPU/Unified Mem MB' : 'Mem MB';
  document.getElementById('gpuMemHeader').textContent = memoryLabel;
  document.getElementById('platformBody').textContent = JSON.stringify(platformSummary, null, 2);
  document.getElementById('memoryBody').innerHTML = systemMemory.ok ? ('used ' + systemMemory.used_mb + 'MB / total ' + systemMemory.total_mb + 'MB (' + systemMemory.used_percent + '%), available ' + systemMemory.available_mb + 'MB') : (systemMemory.error || 'N/A');

  var mutedGpuIds = status.muted_gpu_error_ids || [];
  var gpus = (status.sample && status.sample.gpus) || [];
  function fmtValue(value) {
    return value === null || value === undefined ? 'N/A' : value;
  }
  function formatGpuMemory(gpu) {
    if (gpu.memory_used_mb !== null && gpu.memory_used_mb !== undefined) {
      return fmtValue(gpu.memory_used_mb);
    }
    if (isUnifiedMemoryPlatform && systemMemory.ok) {
      return systemMemory.used_mb + ' / ' + systemMemory.total_mb + ' unified';
    }
    return 'N/A';
  }
  var rows = gpus.map(function (gpu) {
    var muted = mutedGpuIds.indexOf(gpu.index) >= 0;
    var errorText = gpu.device_error || '';
    var buttonText = muted ? 'Enable GPU error alert' : 'Mute GPU error alert';
    var button = '<button data-gpu-id="' + gpu.index + '" data-muted="' + muted + '" class="gpuMuteBtn">' + buttonText + '</button>';
    return '<tr><td>' + gpu.index + '</td><td>' + fmtValue(gpu.utilization_gpu) + '</td><td>' + formatGpuMemory(gpu) + '</td><td>' + fmtValue(gpu.power_draw_w) + '</td><td>' + fmtValue(gpu.temperature_c) + '</td><td>' + ((gpu.compute_pids || []).join(',')) + '</td><td class="' + (errorText ? 'bad' : 'ok') + '">' + (errorText || 'OK') + '</td><td>' + button + '</td></tr>';
  }).join('');
  document.getElementById('gpuBody').innerHTML = rows || '<tr><td colspan="8">No data</td></tr>';
  var busyCount = gpus.filter(function (gpu) { return Number(gpu.utilization_gpu || 0) > 0; }).length;
  var hotCount = gpus.filter(function (gpu) { return Number(gpu.temperature_c || 0) >= 80; }).length;
  var processCount = gpus.reduce(function (total, gpu) { return total + ((gpu.compute_pids || []).length); }, 0);
  document.getElementById('gpuOverviewState').innerHTML = gpus.length
    ? (busyCount + '/' + gpus.length + ' busy, ' + hotCount + ' hot, ' + processCount + ' GPU process pid(s)')
    : 'No GPU data';
  Array.prototype.forEach.call(document.getElementsByClassName('gpuMuteBtn'), function (button) {
    button.onclick = function () {
      var gpuId = Number(button.getAttribute('data-gpu-id'));
      var currentlyMuted = button.getAttribute('data-muted') === 'true';
      api('/api/gpu-error-mute', 'POST', { gpu_id: gpuId, muted: !currentlyMuted }).then(refresh);
    };
  });
  var processUsage = (status.sample && status.sample.process_usage) || {};
  var processRows = (processSortKey === 'memory' ? processUsage.top_memory : processUsage.top_cpu) || [];
  document.getElementById('processSortState').textContent = processSortKey === 'memory' ? 'Memory' : 'CPU';
  document.getElementById('processBody').innerHTML = processRows.map(function (proc) {
    return '<tr><td>' + proc.pid + '</td><td>' + proc.user + '</td><td>' + fmtValue(proc.cpu_percent) + '</td><td>' + fmtValue(proc.memory_percent) + '</td><td>' + fmtValue(proc.rss_mb) + '</td><td>' + proc.command + '</td><td>' + proc.args + '</td></tr>';
  }).join('') || '<tr><td colspan="7">' + (processUsage.error || 'No data') + '</td></tr>';

  document.getElementById('notifierHealthBody').textContent = JSON.stringify(status.notifier_health || {}, null, 2);
  document.getElementById('healthBody').textContent = JSON.stringify(health, null, 2);
  document.getElementById('events').textContent = fmtEvents(status.events || []);
  drawHistory(history);
  renderTimeline(history);
}

function refresh() {
  return Promise.all([api('/api/status'), api('/api/health'), api('/api/history?limit=240')])
    .then(function (results) {
      render(results[0], results[1], results[2]);
    })
    .catch(function (err) {
      document.getElementById('events').textContent = '拉取状态失败: ' + err.message;
    });
}

document.getElementById('saveToken').onclick = function () {
  bearerToken = document.getElementById('token').value.trim();
  refresh();
};
document.getElementById('themeLight').onclick = function () { applyTheme('light'); drawHistory(latestHistory); };
document.getElementById('themeDark').onclick = function () { applyTheme('dark'); drawHistory(latestHistory); };
document.getElementById('btnEnable').onclick = function () { runAction('Enable notify', '/api/notify', { enabled: true }); };
document.getElementById('btnDisable').onclick = function () { runAction('Disable notify', '/api/notify', { enabled: false }); };
document.getElementById('btnLowUsageEnable').onclick = function () { runAction('Enable low usage notify', '/api/low-usage-notify', { enabled: true }); };
document.getElementById('btnLowUsageDisable').onclick = function () { runAction('Disable low usage notify', '/api/low-usage-notify', { enabled: false }); };
document.getElementById('btnTest').onclick = function () { runAction('Send test notification', '/api/test-notify', {}); };
document.getElementById('btnReload').onclick = function () { runAction('Reload config', '/api/reload-config', {}); };
document.getElementById('btnAckAlert').onclick = function () { runAction('Acknowledge current alert', '/api/acknowledge-alert', {}); };
document.getElementById('btnSilenceAlert').onclick = function () { runAction('Silence current alert for 1h', '/api/alert-silence', { mode: '1h' }); };
document.getElementById('btnSilenceToday').onclick = function () { runAction('Silence current alert for today', '/api/alert-silence', { mode: 'today' }); };
document.getElementById('btnSilencePermanent').onclick = function () { runAction('Silence current alert permanently', '/api/alert-silence', { mode: 'permanent' }); };
document.getElementById('btnClearSilence').onclick = function () { runAction('Clear acknowledge/silence', '/api/alert-silence', { mode: 'clear' }); };
document.getElementById('sortCpu').onclick = function () { processSortKey = 'cpu'; refresh(); };
document.getElementById('sortMem').onclick = function () { processSortKey = 'memory'; refresh(); };
document.getElementById('historyGpuSelect').onchange = function () { historyGpuSelection = this.value; drawHistory(latestHistory); };
document.getElementById('btnConfigPreview').onclick = previewConfigChange;
document.getElementById('btnConfigApply').onclick = applyConfigChange;

loadTheme();
loadConfigEditor();
refresh();
setInterval(refresh, 5000);
</script>
</body>
</html>
"""
