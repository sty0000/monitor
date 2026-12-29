import json, time, os, re, threading, math, http.client, logging
from urllib.parse import urlsplit, parse_qs
from pathlib import Path
from http.server import BaseHTTPRequestHandler
from concurrent.futures import Future
from . import reports, sources, mobile
from monitor.task_probe import due_save, due_validation, WINDOW as ROLLING_WINDOW_SECONDS

HOSTS = []
TARGETS = {}
DEMO = False
ADDR = '127.0.0.1:18897'
ROOT = Path(__file__).resolve().parent
DATA = Path(os.environ.get('LOCALAPPDATA', Path.home()/'.local'/'state'))/'MonitorController'
KEY = DATA/'wecom.dpapi'
STATE = DATA/'state.json'
lock=threading.RLock()
wake=threading.Event()
stop=threading.Event()
force_hosts: set[str] = set()
state=dict(nodes={},events=[],pending=[],updated=0,delivery='',delivery_log=[],manual_off={},error='',plans=[],outbox=[],reportStatus='')
OUTAGE_REMIND_SECONDS=3600
PENDING_LIMIT=80
OUTBOX_LIMIT=36
WECOM_PREFIX='集群监控\n'
WECOM_BODY_BYTES=1980-len(WECOM_PREFIX.encode('utf-8'))
phone_status = dict(message='本机只读预览，未自动发布', link='')


def phone_report(message, link=''):
    with lock:
        phone_status.update(message=message, link=link)


def enabled():
    return not DEMO and KEY.exists()


def atomic(path,data):
    tmp=path.with_suffix('.new')
    tmp.write_bytes(data)
    tmp.replace(path)

def save():
    atomic(STATE,json.dumps(state,ensure_ascii=False,allow_nan=False).encode())

def sample(h, manual_off=False):
    return sources.sample(TARGETS[h], manual_off=manual_off) if manual_off else sources.sample(TARGETS[h])


def event(msg, *, deliver=True):
    stamp=time.strftime('%m-%d %H:%M ')
    line=stamp+msg
    with lock:
        if deliver and enabled():
            if len(state['pending'])>=PENDING_LIMIT:
                # Never evict the head while an earlier page is awaiting an ACK.
                err='告警队列已满，本条未入队'
                logging.warning(err)
                state['delivery']=err
                record_delivery('alert',1,line,err)
                line=stamp+err+' · '+msg
            else:
                state['pending'].append(line)
        state['events']=[line]+state['events'][:149]


def controller_owns(node, key):
    # Keep connectivity and host resource events local to the Controller.
    shared = key.startswith(('hot', 'agent:')) or (key == 'idle' and node.get('agent_low_usage', True))
    return not shared or not node.get('agent_notifies')


def scheduled_counts(t):
    """Return counts including any work still due at the current step."""
    plan=t.get('plan', {})
    step, target=t['step'], t['target']
    val, save=plan.get('val_every'), plan.get('save_every')
    after=max(step, plan.get('val_after', 0))
    def multiples(interval, lower):
        return max(0, target//interval - lower//interval) if interval else 0
    validations = multiples(val, after)
    extra = int(bool(plan.get('final_val')))
    done = t.get('validation_at_step', 0)
    current_val = max(0, int(due_validation(plan, step)) +
                      (extra if step == target else 0) - done)
    validations += current_val + (extra if step < target else 0)

    # A save_due OR validation_due condition emits just one checkpoint.
    saves = multiples(save, step)
    if plan.get('save_on_val') and val:
        saves += multiples(val, after)
        if save:
            saves -= multiples(math.lcm(val, save), after)
    for k in set(plan.get('save_at', ())):
        if step < k <= target and not (save and k % save == 0) and not (
                plan.get('save_on_val') and due_validation(plan, k)):
            saves += 1
    current_save = int(due_save(plan, step) and t.get('save_last_step') != step)
    return validations, saves + current_save, current_val, current_save


def forecast(t, now, seconds_per_unit):
    plan = t.get('plan', {})
    unit = plan.get('unit', 1)
    step = t['step']
    if seconds_per_unit:
        rate = round(1/seconds_per_unit, 6)
        t.update(speed=rate, compute_speed=rate,
                 seconds_per_update=round(seconds_per_unit*unit, 5))
    if not t.get('target'):
        return
    remaining = max(0, t['target']-step)
    t.update(remaining=remaining, remaining_updates=remaining/unit)
    nv, ns, current_val, current_save = scheduled_counts(t)
    t.update(remaining_validations=nv, remaining_saves=ns)
    if remaining and not seconds_per_unit:
        return
    compute = round(remaining * (seconds_per_unit or 0))
    t['compute_eta_seconds'] = compute
    v, s = t.get('validation_avg_seconds'), t.get('save_avg_seconds')
    missing = []
    if nv and v is None:
        missing.append('validation')
    if ns and s is None:
        missing.append('save')
    if remaining and not plan.get('kind'):
        missing.append('schedule')
    if plan.get('val_after', 0) > step:
        missing.append('stage')
    # Consume time only against an event already in progress. Do not turn a
    # long pause or a delayed poll into a discount on future validations.
    age = max(0, now-(t.get('log_updated_at') or now))
    validation = (v or 0)*nv
    saving = (s or 0)*ns
    if current_val:
        validation -= min(age, v or 0)
        t['pending_overhead'] = 'validation'
    elif current_save:
        saving -= min(age, s or 0)
        t['pending_overhead'] = 'save'
    if missing:
        t['eta_incomplete'] = missing
    t['validation_eta_seconds'] = round(validation) if v is not None or not nv else None
    t['save_eta_seconds'] = round(saving) if s is not None or not ns else None
    wall = None if missing else compute + round(validation) + round(saving)
    t.update(wall_eta_seconds=wall, eta_seconds=wall)


def track(t, stat, now, boot):
    step=t.get('step')
    start=t.get('process_started_at')
    stage=t.get('stage',stat.get('stage'))
    old=stat.get('last_step')
    if (stat.get('boot')!=boot or (step is not None and old is not None and step<old)
            or (start and stat.get('process_start') and abs(start-stat['process_start'])>2)):
        stat=dict(boot=boot,started_at=int(start or now),observed_at=now,
                  active=0,paused=0,validation=0,unknown=0,samples=[],last_val=0)
    if start:
        stat.update(process_start=start,started_at=int(start))
    points=t.pop('log_points',[])
    events=t.pop('validation_events',[])
    if 'last_seen_at' not in stat:
        # Seed the rolling series from this process's own timestamped log.
        recent=[(a,i) for a,i in points if max(now-ROLLING_WINDOW_SECONDS,stat['started_at'])<=a<now]
        if recent and now-recent[-1][0]<180:
            origin=recent[0][0]
            stat.update(observed_at=origin,last_seen_at=now,active=now-origin)
            for at,i in recent:
                val_time=sum(min(sec,end-origin) for end,sec,_ in events if origin<end<=at)
                stat['samples'].append([at,i,max(0,at-origin-val_time)])
    saves=t.pop('save_events', [])
    elapsed=max(0,now-stat.get('last_seen_at',now))
    paused=not stat.get('present',True) or stat.get('stopped',False)
    unknown=elapsed>155 and not paused
    if unknown or stage!=stat.get('stage'):
        stat['samples']=[]
    val=0
    for end,seconds,estimated in events:
        if int(end)>int(stat['last_val']) and end>=stat['observed_at']:
            val+=min(seconds,end-stat['observed_at'])
            stat['last_val']=end
            stat['estimated']=estimated or stat.get('estimated',False)
    saving=0
    for end,seconds,_ in saves:
        if end>stat.get('last_save',0) and end>=stat['observed_at']:
            saving+=min(seconds,end-stat['observed_at'])
            stat['last_save']=end
    if paused:
        stat['paused']+=elapsed
    elif unknown:
        stat['unknown']+=elapsed
    else:
        stat['active']+=elapsed
        # Move time already credited during validation out of active time.
        val=min(val,stat['active'])
        stat['active']-=val
        stat['validation']+=val
        saving=min(saving,stat['active'])
        stat['active']-=saving
        stat['saving']=stat.get('saving',0)+saving
    stat.update(last_seen_at=now,present=True,stopped=t.get('stopped',False),stage=stage)
    t.update(started_at=stat['started_at'],observed_at=stat['observed_at'],
             active_seconds=stat['active'],paused_seconds=stat['paused'],
             saving_seconds=stat.get('saving',0),
             validation_seconds=stat['validation'] if stat['last_val'] else None,
             validation_estimated=stat.get('estimated',False),unknown_seconds=stat['unknown'])
    if step is None:
        return stat
    stat['last_step']=step
    samples=stat['samples']
    samples.append([now,step,stat['active']])
    samples[:]=[x for x in samples if now-x[0]<=ROLLING_WINDOW_SECONDS]
    first,base,active=samples[0]
    span,delta,compute=now-first,step-base,stat['active']-active
    # Prefer timestamped, overhead-free log intervals to poll deltas. Keep
    # the poll series for legacy tasks without per-interval timing records.
    roll=t.pop('rolling',None)
    if roll:
        span=round(roll['end']-roll['start'])
        delta,compute=roll['units'],roll['seconds']
    t.update(rolling_window_seconds=span,sample_at=now)
    if stat['stopped']:
        return stat
    # A validation estimate only buys time at an unfinished validation.
    # A stale log must not regain an ETA via the fallback poll series.
    updated=sources.number(t.get('log_updated_at'))
    if updated is None and roll:
        updated=roll['end']
    if updated is not None and now-updated>180:
        pending=t.get('target') and step<=t['target'] and scheduled_counts(t)[2]
        grace=sources.number(t.get('validation_avg_seconds')) if pending else None
        if not grace or now-updated>180+grace:
            t['timing_stale']=True
            return stat
    rate=compute/delta if span>=900 and delta>0 and compute>0 else None
    forecast(t,now,rate)
    return stat

def format_gap(seconds):
    mins=max(1,round(seconds/60))
    h,m=divmod(mins,60)
    return (f'{h}时{m:02d}分' if h else f'{m}分')


def record_delivery(kind,count,body,err):
    first=next((x.strip() for x in body.splitlines() if x.strip()),'')
    entry=dict(at=int(time.time()),kind=kind,count=count,ok=not err,
               status=err or '成功',preview=first[:100])
    log=state.setdefault('delivery_log',[])
    log.insert(0,entry)
    del log[50:]


def update(h,v):
    prev=state['nodes'].get(h,{})
    old=prev.get('alerts',{})
    counts=prev.get('counts',{})
    flags={}
    cool={}
    recovered={}
    now=v.get('seen') or int(time.time())
    task_stats=dict(prev.get('task_stats',{}))
    confirmed=set()
    manual_map=state.setdefault('manual_off',{})
    manual=manual_map.get(h)
    if 'error' in v:
        if manual:
            v={**prev,**v,'manual_off':True,'error':'人工关机'}
            old={k:a for k,a in old.items() if k!='offline'}
        else:
            v={**prev,**v,'manual_off':False}
            flags['offline']='监控连接中断，请检查映射或主机'
        flags.update({k:a for k,a in old.items() if k!='offline'})
    else:
        v['manual_off']=False
        if manual:
            manual_map.pop(h,None)
            event(h+' 已重新上线（自动解除人工关机）')
        if v.get('source') == 'SSH 回退':
            v['agent_notifies'] = prev.get('agent_notifies', False)
            v['agent_low_usage'] = prev.get('agent_low_usage', True)
        if prev.get('boot') and v.get('boot') and prev['boot']!=v['boot']: event(h+' 检测到重启')
        if not v['gpus']: flags['smi']='GPU 数据缺失'
        temps={'hot'+g[0]:sources.number(g[2]) for g in v['gpus']}
        for key,temp in temps.items():
            if temp is not None and temp>=85:
                flags[key]=f'GPU {key[3:]} 高温 {temp}°C'
        continuous=(h=='Server5090DV2' and not prev.get('error') and prev.get('boot')==v.get('boot')
                    and 0<now-(prev.get('seen') or 0)<=120)
        for key in old:
            if not key.startswith('hot') or key in flags: continue
            temp=temps.get(key)
            label='GPU '+key[3:]
            if temp is None:
                flags[key]=label+' 高温未解除，温度暂不可用'
            elif h=='Server5090DV2':
                if temp<=82:
                    cool[key]=1+(prev.get('cool',{}).get(key,0) if continuous else 0)
                if cool.get(key,0)>=3:
                    recovered[key]=f'{label} 已降至 {temp}°C，连续 3 次 ≤82°C'
                else:
                    flags[key]=f'{label} 高温未解除，当前 {temp}°C，恢复计数 {cool.get(key,0)}/3'
            else:
                recovered[key]=f'{label} 已降至 {temp}°C'
        for fs in v.get('fan_services') or []:
            if fs.get('expected') and fs.get('state')!='active':
                flags['fan:'+fs['unit']]=f"风扇服务失效（{fs['unit']}: {fs.get('state','unknown')}）"
        remote = v.get('agent_alert')
        if v.get('disk') is not None and v['disk']>=95: flags['disk']='主目录磁盘使用率 ≥95%'
        if v.get('ram') is not None and v['ram']>=95: flags['ram']='内存使用率 ≥95%'
        tasks={t['name']:t for t in v['tasks']}
        prior={t['name']:t for t in prev.get('tasks',[])}
        missing={}
        for k in (set(prior)|set(prev.get('missing',{})))-set(tasks):
            n=prev.get('missing',{}).get(k,0)+1
            if n>=2: event(h+' 任务进程消失（完成或中断） '+k, deliver=not v.get('tasks_unavailable'))
            else: missing[k]=n
        v['missing']=missing
        for k,t in tasks.items():
            if prev.get('seen') and k not in prior and k not in prev.get('missing',{}): event(h+' 任务出现 '+k)
            before=prior.get(k,{})
            task_stats[k]=track(t,dict(task_stats.get(k,{})),now,v.get('boot') or h)
            t['since']=before.get('since',now) if before.get('step')==t.get('step') and not prev.get('error') else now
            if not t.get('stopped') and not t.get('pending_overhead') and t['step'] is not None and now-t['since']>=1200: flags['step'+k]=k+' 日志步数 20 分钟未更新'
        if tasks and not all(t.get('stopped') for t in tasks.values()) and v['gpus'] and all(g[3] is not None and g[3]<10 for g in v['gpus']):
            flags['idle']='任务存在但 GPU 持续低负载'
        if remote == 'HIGH_TEMPERATURE_ALERT' and any(k.startswith('hot') for k in flags):
            remote=None
        if remote == 'LOW_USAGE_ALERT':
            flags['idle'] = 'Monitor · LOW_USAGE_ALERT'
            confirmed.add('idle')
            remote=None
        if remote == 'TRAINING_STALLED_ALERT':
            flags={k:a for k,a in flags.items() if not k.startswith('step')}
        if remote:
            flags['agent:'+remote] = 'Monitor · '+remote
        if v.get('source') == 'SSH 回退':
            flags.update({k:a for k,a in old.items() if k.startswith('agent:')})
        if 'offline' in old:
            since=prev.get('outage_since') or prev.get('seen')
            if since and now>since:
                s0=time.strftime('%m-%d %H:%M',time.localtime(since))
                s1=time.strftime('%H:%M',time.localtime(now))
                recovered['offline']=f'监控连接中断（缺测约 {format_gap(now-since)}，{s0}–{s1}）'
    count={k:counts.get(k,0)+1 for k in flags}
    active={k:a for k,a in flags.items() if k in old or k in confirmed or count[k]>=(1 if k.startswith(('hot', 'agent:')) else 10 if k=='idle' else 2)}
    for k in active.keys()-old.keys():
        event(h+' '+active[k], deliver=controller_owns(v,k))
    for k in old.keys()-active.keys():
        event(h+' 已解除 · '+recovered.get(k,old[k]), deliver=controller_owns(prev,k))
    outage_since=prev.get('outage_since')
    outage_reminded=prev.get('outage_reminded_at')
    if 'offline' in active:
        if not outage_since:
            outage_since=prev.get('seen') or now
        if 'offline' not in old or not outage_reminded:
            outage_reminded=now
        elif now-outage_reminded>=OUTAGE_REMIND_SECONDS:
            event(f'{h} 监控持续断联（已中断 {format_gap(now-outage_since)}）')
            outage_reminded=now
    else:
        outage_since=None
        outage_reminded=None
    history=prev.get('history',[])
    if not v.get('error'):
        peaks = [max((g[i] for g in v['gpus'] if g[i] is not None), default=None) for i in (2,3)]
        history=(history+[[now,*peaks]])[-120:]
    for k,stat in task_stats.items():
        if not v.get("error") and k not in tasks and stat.get('present'):
            stat['present']=False
            stat['last_seen_at']=now
    task_stats={k:s for k,s in task_stats.items() if s.get('present') or now-s.get('last_seen_at',0)<=86400}
    state['nodes'][h]=dict(v,alerts=active,counts=count,history=history,task_stats=task_stats,cool=cool,
                           outage_since=outage_since,outage_reminded_at=outage_reminded)

def keytext(raw):
    raw=raw.strip()
    if raw.startswith('https://'):
        u=urlsplit(raw)
        if u.netloc!='qyapi.weixin.qq.com' or u.path!='/cgi-bin/webhook/send': raise ValueError()
        raw=parse_qs(u.query).get('key',[''])[0]
    if not re.fullmatch('[a-zA-Z0-9_-]{16,128}',raw): raise ValueError()
    return raw

def push(key,body):
    if len(body.encode('utf-8'))>WECOM_BODY_BYTES:
        return '企业微信消息过长，未发送'
    conn=http.client.HTTPSConnection('qyapi.weixin.qq.com',timeout=9)
    try:
        data=json.dumps(dict(msgtype='text',text=dict(content=WECOM_PREFIX+body))).encode()
        conn.request('POST','/cgi-bin/webhook/send?key='+key,data,{'Content-Type':'application/json'})
        r=conn.getresponse()
        code=int(json.loads(r.read(8192))['errcode'])
        return '' if r.status==200 and code==0 else f'企业微信返回错误 {code}'
    except Exception: return '发送失败，请检查网络和机器人'
    finally: conn.close()

def append_eta_history(nodes, updated):
    """One snapshot per fresh training observation, local monthly JSONL."""
    fields = ('name process_started_at stage step target remaining_updates '
              'log_updated_at rolling_window_seconds seconds_per_update '
              'remaining_validations validation_avg_seconds validation_samples validation_history_samples '
              'remaining_saves save_avg_seconds save_samples active_seconds '
              'paused_seconds unknown_seconds validation_seconds saving_seconds '
              'compute_eta_seconds validation_eta_seconds save_eta_seconds '
              'wall_eta_seconds eta_incomplete timing_stale stopped').split()
    def stamp(ts):
        return time.strftime('%Y-%m-%dT%H:%M:%S%z', time.localtime(ts))
    try:
        lines = []
        for host, node in nodes.items():
            if node.get('error'):
                continue  # Failed polls retain cached tasks.
            for task in node.get('tasks', []):
                if not task.get('target'):
                    continue
                at = task.get('sample_at') or node.get('seen') or updated
                row = {key: task.get(key) for key in fields}
                row.update(host=host, sample_at=at, sampled_local=stamp(at),
                           unit=task.get('plan', {}).get('unit', 1))
                for kind in ('compute', 'wall'):
                    eta = row[kind+'_eta_seconds']
                    row[kind+'_finish_local'] = stamp(at+eta) if eta is not None else None
                lines.append(json.dumps(row, ensure_ascii=False, allow_nan=False,
                                        separators=(',', ':'))+'\n')
        if lines:
            path = DATA / time.strftime('eta-%Y-%m.jsonl', time.localtime(updated))
            with path.open('a', encoding='utf-8') as log:
                log.writelines(lines)
    except Exception:
        logging.exception('ETA history append failed')

def snapshot_nodes(nodes, now):
    out={}
    for h,n in nodes.items():
        if n.get('manual_off'):
            out[h]=dict(n,manual_off=True,stale=False,error='人工关机')
        elif n.get('seen') and now-n['seen']>180:
            out[h]=dict(n,error='数据过期',stale=True)
        else:
            out[h]=n
    return out

def dispatch(host, manual_off=False):
    result=Future()
    def probe():
        try: result.set_result(sample(host, manual_off=manual_off) if manual_off else sample(host))
        except Exception: result.set_result(dict(error='采样异常'))
    threading.Thread(target=probe,daemon=True,name='ssh-'+host).start()
    return result

class Sampler:
    def __init__(self,hosts,max_running=2,is_manual_off=None,run_timeout=30):
        self.due=dict.fromkeys(hosts,0)
        self.running={}
        self.failures=dict.fromkeys(hosts,0)
        self.last={}
        self.next_start=0
        self.max_running=max_running
        self.is_manual_off=is_manual_off or (lambda h: False)
        self.run_timeout=run_timeout

    def tick(self,now,refresh=False,urgent=()):
        results={}
        for h in urgent:
            if h in self.due:
                self.due[h]=min(now,self.due[h])
        for h,(started,f) in list(self.running.items()):
            timeout=15 if self.is_manual_off(h) else self.run_timeout
            if not f.done() and now-started<timeout: continue
            del self.running[h]
            result=f.result() if f.done() else dict(error='采集超时')
            results[h]=result
            self.failures[h]=self.failures[h]+1 if result.get('error') else 0
            if self.is_manual_off(h) and result.get('error'):
                delay=300
            else:
                delay=(60,60,120,180)[min(3,self.failures[h])]
            self.due[h]=started+delay
        for h in self.due:
            if h in self.running: continue
            age=now-self.last.get(h,now)
            limit=300 if self.is_manual_off(h) else 180
            if age>=limit or (refresh and age>=20):
                self.due[h]=min(now,self.due[h])
        ready=[h for h,due in self.due.items() if due<=now and h not in self.running]
        if ready and now>=self.next_start and len(self.running)<self.max_running:
            h=min(ready,key=lambda x:(1 if self.is_manual_off(x) else 0, self.due[x]))
            manual=self.is_manual_off(h)
            self.running[h]=(now,dispatch(h,manual) if manual else dispatch(h))
            self.last[h]=now
            self.next_start=now+1
        return results

def collect_loop(cancel, heartbeat):
    def is_manual(h):
        with lock:
            return h in state.get('manual_off',{})
    sampler=Sampler(HOSTS,max_running=3,is_manual_off=is_manual,run_timeout=52)
    while not stop.is_set() and not cancel.is_set():
        now=time.monotonic()
        fresh={}
        with lock:
            urgent=tuple(force_hosts)
            force_hosts.clear()
        results=sampler.tick(now,wake.is_set(),urgent=urgent)
        wake.clear()
        with lock:
            if cancel.is_set(): return
            for host,v in results.items():
                try:
                    prev=state['nodes'].get(host,{})
                    if v.get('seen') and v['seen']==prev.get('seen') and not prev.get('error'):
                        continue
                    update(host,v)
                    fresh[host]=state['nodes'][host]
                except Exception:
                    logging.exception('update %s',host)
                    state['nodes'][host]=dict(state['nodes'].get(host,{}),error='采样解析异常')
                state['updated']=int(time.time())
        if results:
            append_eta_history(fresh,state['updated'])
            heartbeat[0]=time.monotonic()
        cancel.wait(.5)

def watchdog():
    while not stop.is_set():
        cancel=threading.Event()
        heartbeat=[time.monotonic()]
        thread=threading.Thread(target=collect_loop,args=(cancel,heartbeat),daemon=True)
        thread.start()
        while not stop.wait(5):
            if not thread.is_alive() or time.monotonic()-heartbeat[0]>=180:
                logging.warning('restarting stalled collector')
                break
        cancel.set()

def _is_link_alert(line):
    return ('监控连接中断' in line) or ('监控持续断联（' in line)

def compact_alerts(lines):
    other=[]
    groups={}
    for line in lines:
        if '已解除 · 监控连接中断' in line:
            groups.setdefault('恢复',[]).append(line)
        elif line.endswith('监控连接中断，请检查映射或主机'):
            groups.setdefault('中断',[]).append(line)
        elif '监控持续断联（' in line:
            groups.setdefault('持续断联',[]).append(line)
        else: other.append(line)
    for kind,items in groups.items():
        if len(items)<2: other.extend(items)
        else:
            hosts='、'.join(dict.fromkeys(x.split()[2] for x in items))
            if kind=='持续断联':
                tail=items[-1].partition('监控持续断联')[2]
                other.append(f'监控持续断联 · {hosts}{tail}')
            elif kind=='恢复':
                tail=items[-1].partition('监控连接中断')[2]
                other.append(f'监控连接恢复 · {hosts}{tail if tail.startswith("（") else ""}')
            else:
                other.append('监控连接'+kind+' · '+hosts)
    return '\n'.join(other)

def _shorten_message(body):
    """Keep the source and the conclusion when one item exceeds the wire limit."""
    raw=body.encode('utf-8')
    if len(raw)<=WECOM_BODY_BYTES: return body
    marker='…（正文过长，已省略中段）…'
    half=(WECOM_BODY_BYTES-len(marker.encode('utf-8')))//2
    return raw[:half].decode(errors='ignore')+marker+raw[-half:].decode(errors='ignore')

def _alert_pages(batch):
    """Yield the exact queue prefix represented by each compacted message."""
    lines=[]
    for line in batch:
        if lines and len(compact_alerts(lines+[line]).encode('utf-8'))>WECOM_BODY_BYTES:
            yield lines,_shorten_message(compact_alerts(lines))
            lines=[]
        lines.append(line)
    if lines:
        yield lines,_shorten_message(compact_alerts(lines))

def _deliver_pages(key,encrypted,queue_name,queue,pages):
    is_alert=queue_name=='pending'
    def current(lines):
        return (state[queue_name] is queue and queue[:len(lines)]==lines
                and enabled() and KEY.read_bytes()==encrypted)

    for lines,body in pages:
        with lock:
            if not current(lines): break
        err=push(key,body)
        with lock:
            if not current(lines): break
            if is_alert:
                state['delivery']=err or '最近推送成功 '+time.strftime('%H:%M')
            else:
                state['reportStatus']=time.strftime('%m-%d %H:%M ')+(err or '状态报告已发送')
            record_delivery('alert' if is_alert else 'report',len(lines),body,err)
            if not err: del queue[:len(lines)]
            save()
        if err: break

def poll():
    threading.Thread(target=watchdog,daemon=True).start()
    if not stop.wait(20):
        while not stop.is_set():
            start=time.monotonic()
            try:
                with lock:
                    state['error']=''
                    outbox=state['outbox']
                    if enabled():
                        for p in state['plans']:
                            outbox.extend(reports.schedule(p,snapshot_nodes(state['nodes'],time.time()),state['updated']))
                        if len(outbox)>OUTBOX_LIMIT:
                            dropped=len(outbox)-OUTBOX_LIMIT
                            err=f'报告队列已满，最早 {dropped} 页未发送'
                            logging.warning(err)
                            event(err,deliver=False)
                            record_delivery('report',dropped,outbox[0],err)
                            del outbox[:dropped]
                    save()
                    pending=state['pending']
                    batch=pending[:5]
                    if batch and all(_is_link_alert(x) for x in batch):
                        for line in pending[5:24]:
                            if not _is_link_alert(line): break
                            batch.append(line)
                    pages=outbox[:6]
                    encrypted=KEY.read_bytes() if (batch or pages) and enabled() else None
                if encrypted:
                    import win32crypt
                    key=win32crypt.CryptUnprotectData(encrypted,None,None,None,1)[1].decode()
                    _deliver_pages(key,encrypted,'pending',pending,_alert_pages(batch))
                    _deliver_pages(key,encrypted,'outbox',outbox,
                                   (([page],_shorten_message(page)) for page in pages))
            except Exception:
                logging.exception('poll')
                state['error']='采集或本地存储异常，请检查后台日志'
            stop.wait(max(2,60-time.monotonic()+start))

class Web(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def reply(self,obj,html=False,script_csp=None):
        data=obj if html else json.dumps(obj).encode()
        self.send_response(200)
        self.send_header('Content-Type',('text/html' if html else 'application/json')+'; charset=utf-8')
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Security-Policy',"default-src 'self'; " + (script_csp or "script-src 'unsafe-inline'") + "; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'")
        self.send_header('Content-Length',str(len(data)))
        self.end_headers()
        self.wfile.write(data)
    def do_GET(self):
        if self.headers.get('Host')!=ADDR: return self.send_error(403)
        if self.path=='/': return self.reply((ROOT/'index.html').read_bytes(),True)
        if self.path not in ('/api','/mobile'): return self.send_error(404)
        with lock:
            payload={k:state.get(k) for k in ('nodes','updated','events','delivery','delivery_log','manual_off','error','plans','reportStatus')}
            data=json.loads(json.dumps(payload))
            data['nodes']=snapshot_nodes(data['nodes'],time.time())
            data['phone']=phone_status.copy()
        data.update(enabled=enabled(), hosts=HOSTS, demo=DEMO)
        if self.path == '/mobile':
            return self.reply(mobile.render(data).encode(), True, mobile.ORDER_CSP)
        self.reply(data)
    def do_POST(self):
        if DEMO: return self.send_error(403)
        if self.headers.get('Host')!=ADDR or self.headers.get('Origin')!='http://'+ADDR or self.headers.get('X-Cluster')!='watch': return self.send_error(403)
        try:
            n=int(self.headers.get('Content-Length',0))
            if not 0<n<=16384: raise ValueError()
            obj=json.loads(self.rfile.read(n))
            if self.path in ('/plans','/preview','/send'):
                try:
                    items=obj['items']
                    if not isinstance(items,list) or len(items)>12: raise ValueError()
                    parsed=[reports.plan(p,HOSTS) for p in items]
                except (KeyError,ValueError,TypeError):
                    return self.reply(dict(msg='请至少选择一台机器，检查时间与阈值，最多 12 个计划'))
                with lock:
                    if self.path=='/plans':
                        old=state['plans'].copy()
                        for i,p in enumerate(parsed):
                            for prev in old:
                                if all(prev.get(k)==v for k,v in p.items()):
                                    parsed[i]=prev
                                    old.remove(prev)
                                    break
                            else: p['due']=reports.next_time(p,time.time())
                        state.update(plans=parsed,outbox=[])
                        save()
                        wake.set()
                        return self.reply(dict(msg='已保存',ok=True))
                    if len(parsed)!=1: return self.reply(dict(msg='请选择一个计划'))
                    pages=reports.report(parsed[0],snapshot_nodes(state['nodes'],time.time()),state['updated'])
                    if not pages: return self.reply(dict(msg='没有匹配的机器，跳过推送'))
                    if self.path=='/preview': return self.reply(dict(msg='\n\n'.join(pages)))
                    if not enabled(): return self.reply(dict(msg='请先绑定企业微信'))
                    if time.time()-state['updated']>155: return self.reply(dict(msg='数据过期，请先刷新'))
                    state['outbox'].extend(pages)
                    save()
                    wake.set()
                    return self.reply(dict(msg='已加入发送队列'))
            if self.path=='/bot':
                if os.name != 'nt': return self.reply(dict(msg='绑定需要 Windows DPAPI'))
                try:
                    import win32crypt
                    import send2trash
                except ImportError:
                    return self.reply(dict(msg='请安装 Controller 可选依赖'))
                key=keytext(obj['key'])
                secret=win32crypt.CryptProtectData(key.encode(),'MonitorController',None,None,None,1)
                err=push(key,f'测试成功，本地看板已配置 {len(HOSTS)} 台机器。')
                if err: return self.reply(dict(msg=err+'，未变更配置'))
                with lock:
                    atomic(KEY,secret)
                    state.update(delivery='测试成功',pending=[],outbox=[],reportStatus='')
                    for h,v in state['nodes'].items():
                        for k,a in v.get('alerts',{}).items():
                            event(h+' 当前告警 '+a, deliver=controller_owns(v,k))
                    save()
                wake.set()
                return self.reply(dict(msg='测试成功，已加密保存'))
            if self.path=='/off':
                with lock:
                    if enabled():
                        import send2trash
                        send2trash.send2trash(str(KEY))
                    state.update(delivery='',pending=[],outbox=[],reportStatus='')
                    save()
                return self.reply(dict(msg='已解除绑定'))
            if self.path=='/manual_off':
                host=obj.get('host')
                if host not in HOSTS: return self.reply(dict(msg='无效主机'))
                off=bool(obj.get('off'))
                reason=str(obj.get('reason') or '').strip()[:80]
                with lock:
                    manual_map=state.setdefault('manual_off',{})
                    node=state['nodes'].get(host)
                    if off:
                        manual_map[host]=dict(at=int(time.time()),reason=reason or '人工关机')
                        if node is None:
                            node=dict(alerts={},counts={},history=[],tasks=[],gpus=[],task_stats={})
                            state['nodes'][host]=node
                        node['manual_off']=True
                        node.get('alerts',{}).pop('offline',None)
                        node.get('counts',{}).pop('offline',None)
                        node['outage_since']=None
                        node['outage_reminded_at']=None
                        if node.get('error') or not node.get('seen'):
                            node['error']='人工关机'
                        line=time.strftime('%m-%d %H:%M ')+host+' 已标记人工关机'+(f'（{reason}）' if reason else '')
                    else:
                        manual_map.pop(host,None)
                        if node:
                            node['manual_off']=False
                            if node.get('error')=='人工关机':
                                node.pop('error',None)
                        force_hosts.add(host)
                        line=time.strftime('%m-%d %H:%M ')+host+' 已取消人工关机标记'
                    state['events']=[line]+state['events'][:149]
                    save()
                wake.set()
                return self.reply(dict(msg='已更新',ok=True))
            if self.path=='/refresh': wake.set()
            elif self.path=='/stop': stop.set(); wake.set(); threading.Thread(target=self.server.shutdown).start()
            else: return self.send_error(404)
            self.reply(dict(msg='已收到'))
        except ValueError: self.reply(dict(msg='请检查企业微信 Webhook 或 key 格式'))
        except Exception: self.reply(dict(msg='配置失败，请检查本地环境'))
