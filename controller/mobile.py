"""Read-only phone renderer. Only phone_access may serve it through an HTTPS proxy."""
import base64
import hashlib
import http.client
import json
import math
import re
import time
from html import escape
from pathlib import Path


def order_widget():
    # Desktop serves index.html directly. Only its self-contained sorting control
    # is shared with the phone. Do not expose desktop controls or the API.
    page = Path(__file__).with_name('index.html').read_text(encoding='utf-8')
    _, start, tail = page.partition('<!-- BEGIN NODE ORDER -->')
    widget, end, _ = tail.partition('<!-- END NODE ORDER -->')
    _, tag, body = widget.partition('<script id="node-order-script">')
    script, close, rest = body.partition('</script>')
    if not (start and end and tag and close and script) or rest.strip() or widget.count('<script') != 1:
        raise ValueError('Invalid node order widget')
    digest = base64.b64encode(hashlib.sha256(script.encode('utf-8')).digest()).decode('ascii')
    return widget, f"script-src 'sha256-{digest}'"


ORDER_WIDGET, ORDER_CSP = order_widget()


def duration(seconds):
    if seconds is None:
        return '待估算'
    if seconds < 60:
        return f'{math.floor(seconds + 0.5)}秒'
    h, m = divmod(math.floor(seconds + 0.5) // 60, 60)
    return (f'{h//24}天 ' if h >= 24 else '') + (f'{h%24:02}时 ' if h % 24 else '') + f'{m:02}分'


def stamp(t):
    return time.strftime('%m/%d %H:%M', time.localtime(t)) if t else '—'


def fmt_size(gb):
    if type(gb) not in (int, float) or not math.isfinite(gb):
        return '—'
    return f'{gb/1024:.2f} TiB' if gb >= 1024 else f'{gb:.1f} GiB'


def disk_row(d):
    if not isinstance(d, dict):
        return ''
    title = f"{d.get('mount', '?')} ({d.get('kind', 'Disk')})"
    if isinstance(d.get('model'), str) and d.get('model'):
        title += ' · ' + d['model']
    pct = d.get('pct')
    pct_text = f'{pct:g}%' if type(pct) in (int, float) and math.isfinite(pct) else '—'
    pct_style = ' style="color:orange"' if type(pct) in (int, float) and pct >= 90 else ''
    return (f'<footer class="gpu"><div><span>{escape(title)}</span>'
            f'<span{pct_style}>{pct_text}</span></div>'
            f'<div><span>已用 {fmt_size(d.get("used_gb"))}</span>'
            f'<span class="limit">可用 {fmt_size(d.get("avail_gb"))}</span></div></footer>')


def gpu_row(gpu):
    def metric(index, suffix):
        value = gpu[index] if index < len(gpu) else None
        if type(value) not in (int, float) or not math.isfinite(value):
            return '—'
        return f'{value:g}{suffix}'

    return (f'<footer class="gpu"><div><span>GPU {escape(str(gpu[0]))}</span>'
            f'<span>{metric(2, "°C")}</span><span>利用率 {metric(3, "%")}</span></div>'
            f'<div><span>功耗 {metric(6, " W")}</span>'
            f'<span class="limit">上限 {metric(7, " W")}</span></div></footer>')


def possible_validation(task, gpus):
    """Mirror index.html for zero15 validations between two progress lines."""
    plan = task.get('plan') or {}
    if (plan.get('kind') != 'driver' or plan.get('val_every') != 625 or task.get('pending_overhead')
            or len(task.get('pids', [])) != 4 or len(gpus) != 4
            or not re.match(r'driver\.py · l\d+_s\d+', task['name'])):
        return False
    try:
        gap = 625 - task['step'] % 625
        delay = task['sample_at'] - task['log_updated_at'] - gap * task['seconds_per_update']
        return (task['seconds_per_update'] > 0 and gap < 100 and task['step'] + gap <= task['target']
                and 0 <= delay <= task['validation_avg_seconds'] + 60
                and all(str(g[0]) == str(i) and g[7] > 0 and math.isfinite(g[6])
                        and (g[6] >= .7*g[7] if i == 0 else g[6] <= .6*g[7])
                        for i, g in enumerate(gpus)))
    except (IndexError, KeyError, TypeError):
        return False


def busy(node):
    return bool(node.get('tasks')) or node.get('training_status') in ('RUNNING', 'SUSPECTED_STALLED')


def card(name, node):
    title = escape(name.removeprefix('Server'))
    tasks = node.get('tasks', [])
    manual = bool(node.get('manual_off'))
    offline = node.get('error') or node.get('stale') or not node.get('seen')
    problem = {'SUSPECTED_STALLED': '疑似停滞', 'FAILED': '训练失败'}.get(str(node.get('training_status')))
    if manual:
        status = '人工关机'
    elif offline:
        status = '数据过期' if node.get('stale') else '离线'
    elif problem or node.get('alerts'):
        status = problem or '告警'
    else:
        status = '运行中' if busy(node) else '空闲'
    color = '#98a9b5' if manual else 'orange' if offline or problem or node.get('alerts') else '#62dfbe'
    parts = [f'<article><strong style="color:{color}">{status}</strong><b data-host="{escape(name)}">{title}</b>']
    meta = [node.get('source'), node.get('training_status') if not offline and not manual else None]
    if any(meta):
        parts.append('<footer>' + ' · '.join(escape(str(item)) for item in meta if item) + '</footer>')
    if node.get('degraded') and not manual:
        parts.append('<p style="color:#ffd18a">' + escape(str(node['degraded'])) + '</p>')
    if manual or offline:
        return ''.join(parts) + f'<footer>上次在线 {stamp(node.get("seen"))}</footer></article>'
    if node.get('alerts'):
        parts.append('<p style="color:orange">' + escape(' / '.join(node['alerts'].values())) + '</p>')
    if node.get('evaluation'):
        parts.append('<p>' + escape(node['evaluation']) + '</p>')
    for task in tasks:
        parts.append('<p>' + escape(task['name'].split(' · ')[-1]) + '</p>')
        fresh = (not node.get('stale') and not task.get('stopped') and not task.get('timing_stale')
                 and time.time() - (task.get('sample_at') or 0) <= 155)
        if fresh and task.get('pending_overhead') == 'validation':
            extra = (' · GPU 0 验证，其余卡等待' if (task.get('plan') or {}).get('kind') == 'driver'
                     and len(task.get('pids', [])) > 1 else '')
            parts.append('<p style="color:#70e7c2">验证中' + extra + '</p>')
        elif fresh and possible_validation(task, node.get('gpus', [])):
            parts.append('<p style="color:#ffd18a">可能正在验证 · 根据进度和单卡高负载推测</p>')
        step, target = task.get('step'), task.get('target')
        if type(step) in (int, float) and type(target) in (int, float) and target > 0:
            parts.append(f'<progress value="{step}" max="{target}"></progress>'
                         f'<strong>{step/target:.1%}</strong>{step:,} / {target:,}')
        prefix = '本组' if task.get('queue_tag') else ''
        wall = task.get('wall_eta_seconds') if fresh and not task.get('eta_incomplete') else None
        parts.append(f'<p>计算 ETA　{duration(task.get("compute_eta_seconds") if fresh else None)}<br>'
                     f'{prefix}墙钟 ETA　{duration(wall)}</p>')
        if wall is not None and task.get('sample_at'):
            parts.append(prefix + '预计完成　' + stamp(task['sample_at'] + wall))
            history = task.get('validation_history_samples')
            # Older controllers omit the source, but retain the sample count.
            avg = task.get('validation_avg_seconds')
            if (history is None and (task.get('plan') or {}).get('kind') == 'basic'
                    and task.get('validation_last_step') is None and task.get('validation_last_at') is None
                    and type(avg) in (float, int) and math.isfinite(avg) and avg > 0):
                history = task.get('validation_samples')
            if type(history) is int and history > 0:
                parts.append(f'<footer>参考同一实验的 {history} 次历史验证</footer>')
    for gpu in node.get('gpus', []):
        parts.append(gpu_row(gpu))
    for d in (node.get('disks') if isinstance(node.get('disks'), list) else []):
        parts.append(disk_row(d))
    return ''.join(parts) + '</article>'


def phone_queues(nodes):
    """Only the queue fields needed for rendering, never full node or task records."""
    views = []
    for name, node in nodes:
        queue = node.get('queue')
        if not isinstance(queue, dict):
            continue
        raw_jobs = queue.get('jobs')
        jobs = [{key: job.get(key) for key in ('tag', 'done', 'updates', 'validations')}
                for job in (raw_jobs if isinstance(raw_jobs, list) else []) if isinstance(job, dict)]
        keys = ('queue_tag', 'sample_at', 'step', 'target', 'timing_stale', 'stopped',
                'pending_overhead', 'wall_eta_seconds', 'seconds_per_update', 'validation_avg_seconds')
        tasks = [dict({key: task.get(key) for key in keys}, eta_incomplete=bool(task.get('eta_incomplete')))
                 for task in (node.get('tasks') if isinstance(node.get('tasks'), list) else [])
                 if isinstance(task, dict) and task.get('queue_tag')]
        views.append(dict(h=name, seen=node.get('seen'), error=bool(node.get('error') or node.get('stale')),
                          queue=dict(jobs=jobs, launcher=bool(queue.get('launcher'))), tasks=tasks))
    return escape(json.dumps(views, separators=(',', ':'), allow_nan=False))


def render(data):
    nodes = [(h, data['nodes'].get(h, {})) for h in data['hosts']]
    online = [n for _, n in nodes if n.get('seen') and not n.get('error') and not n.get('stale') and not n.get('manual_off')]
    running = sum(busy(n) for n in online)
    age = time.time() - data['updated']
    return """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="apple-mobile-web-app-capable" content="yes">
<noscript><meta http-equiv="refresh" content="60"></noscript><title>训练看板</title>
<style>body{background:#091421;color:#eef4ff;font:16px/1.6 system-ui;
margin:24px auto;padding:0 16px;max-width:540px;font-variant-numeric:tabular-nums}
article{background:#142337;margin:14px 0;padding:16px;border-radius:16px}
strong{float:right;color:#62dfbe}progress{width:100%;accent-color:#62dfbe}
footer,p{font-size:14px;color:#baccdf;margin:8px 0 0;overflow-wrap:anywhere}
.gpu{border-top:1px solid #30445a;padding-top:6px}
.gpu div{display:flex;flex-wrap:wrap;gap:2px 8px;justify-content:space-between}
.gpu span{white-space:nowrap}.gpu .limit{color:#acd4f4}
b{font-size:19px}h2{margin:0}.title{display:flex;align-items:center;justify-content:space-between;margin-bottom:6px}
</style><body><div class="title"><h2>训练看板</h2><button id="orderOpen" aria-haspopup="dialog" disabled>调整顺序</button></div>""" + (
        ('<p style="color:#ffd18a">本机模拟 · 只读</p>' if data.get('demo') else '')
        + f'在线 {len(online)}/{len(nodes)}　有任务 {running} 台'
        f'<footer>电脑时间 {stamp(data["updated"])} · 每分钟刷新</footer>'
        + ('<b style="color:orange">数据已超过 3 分钟未更新</b>' if age > 180 else '')
        + f'<div id="queueSummary" hidden data-queues="{phone_queues(nodes)}"></div>'
        + '<div id="grid" data-phone="true">'
        + ''.join(card(h, n) for h, n in sorted(nodes, key=lambda pair:
                  3 if pair[1].get('manual_off') else 2 if pair[1].get('error') else 0 if busy(pair[1]) else 1))
        + '</div>' + ORDER_WIDGET
        + '</body></html>')


def snapshot():
    conn = http.client.HTTPConnection('127.0.0.1', 18897, timeout=5)
    try:
        conn.request('GET', '/api')
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError("Controller unavailable")
        return json.load(response)
    finally:
        conn.close()
