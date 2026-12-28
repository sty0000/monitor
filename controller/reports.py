import re
from datetime import datetime,timedelta

FILTERS={'all':'全部','busy':'有任务','idle':'空闲','offline':'失联','alert':'异常','temp':'GPU 高温','low':'有任务且全卡低负载','disk':'磁盘使用率高','ram':'内存使用率高','online':'在线'}
def plan(raw,hosts):
    mode=raw['mode']
    cond=raw['cond']
    names=raw['hosts']
    at=raw['at']
    every=int(raw['every'])
    limit=int(raw['limit'])
    if not (mode in ('daily','interval','edge') and cond in FILTERS and
            isinstance(names,list) and names and set(names)<=set(hosts) and
            re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d',at) and 5<=every<=1440 and 1<=limit<=100):
        raise ValueError('计划参数无效')
    return dict(mode=mode,cond=cond,hosts=[h for h in hosts if h in names],at=at,every=every,limit=limit,enabled=raw.get('enabled') is True)

def next_time(p,ts):
    if p['mode']=='edge': return 0
    now=datetime.fromtimestamp(ts)
    if p['mode']=='daily':
        h,m=map(int,p['at'].split(':'))
        due=now.replace(hour=h,minute=m,second=0,microsecond=0)
        if due<=now: due+=timedelta(days=1)
    else:
        period=p['every']
        due=now.replace(second=0,microsecond=0)+timedelta(minutes=period-(now.hour*60+now.minute)%period) if 1440%period==0 else now+timedelta(minutes=period)
    return int(due.timestamp())

def matches(p,v):
    c=p['cond']
    if c=='all': return True
    if v.get('manual_off'): return False
    if c=='alert': return bool(v.get('alerts'))
    if c=='offline': return bool(v.get('error'))
    if v.get('error') or not v.get('seen'): return False
    g=v['gpus']
    n=p['limit']
    if c=='temp': return any(a[2]!=None and a[2]>=n for a in g)
    if c=='low': return bool(v['tasks'] and g and all(a[3]!=None and a[3]<n for a in g))
    if c in ('disk','ram'): return v.get(c) is not None and v[c]>=n
    if c=='online': return True
    return bool(v['tasks'] or v.get('training_status') == 'RUNNING')==(c=='busy')

def row(h,v):
    name=h.replace('Server5090DV2-ECC-','ECC-').removeprefix('Server')
    if v.get('manual_off'): return name+' · 人工关机'
    if v.get('error') or not v.get('seen'): return name+' · '+v.get('error','未采样')
    def val(x): return '—' if x is None else str(round(x,1))
    gpu=' / '.join(val(g[3])+'% '+val(g[2])+'°C' for g in v['gpus']) or 'GPU 未报告'
    status=v.get('training_status')
    if v.get('degraded') or v.get('tasks_unavailable'):
        task=status or '无任务信息'
    elif status in ('RUNNING','SUSPECTED_STALLED','FAILED','COMPLETED'):
        task=status
    else:
        task='空闲'
    if v['tasks']:
        t=v['tasks'][0]
        task=t['name'].split(' · ')[-1][:30]
        if t.get('step') is not None:
            task+=f" #{t['step']}"
            if t.get('target'): task+=f"/{t['target']}"
            if t.get('loss') is not None: task+=f" loss {t['loss']:.4g}"
        if len(v['tasks'])>1: task+=f" 等{len(v['tasks'])}项"
    a=' ⚠' if v.get('alerts') else ''
    return f"{name}{a} · {task}\nGPU {gpu} | CPU {val(v.get('cpu'))}% 内存 {val(v.get('ram'))}% 盘余 {val(v.get('free'))}G"

def report(p,nodes,ts,selected=None):
    selected=selected if selected is not None else [h for h in p['hosts'] if matches(p,nodes.get(h,{}))]
    if not selected: return []
    title=datetime.fromtimestamp(ts).strftime('%m-%d %H:%M')+' '+FILTERS[p['cond']]+f' · {len(selected)}/{len(p["hosts"])} 台'
    pages=[title]
    for h in selected:
        part='\n'+row(h,nodes.get(h,{}))
        if len((pages[-1]+part).encode())>1900: pages.append(title+'（续）')
        pages[-1]+=part
    return pages

def schedule(p,nodes,ts):
    if not p['enabled']: return []
    if p['mode']=='edge':
        current=[h for h in p['hosts'] if matches(p,nodes.get(h,{}))]
        new=[h for h in current if h not in p.get('active',[])]
        p['active']=current
        return report(p,nodes,ts,new)
    if ts<p['due']: return []
    p['due']=next_time(p,ts)
    return report(p,nodes,ts)
