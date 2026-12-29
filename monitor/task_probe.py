"""Read-only Linux probe. Sent on stdin, no remote installation."""
import io, os, re, json, shutil, socket, stat, time, subprocess
from pathlib import Path

def read(p):
    try:
        path = Path(p)
        if not path.is_file():
            return ''
        with path.open(errors='replace') as stream:
            return stream.read(2 * 1024 * 1024)
    except OSError: return ''

def smi(kind, fields):
    try:
        out = subprocess.check_output(['nvidia-smi','--query-'+kind+'='+fields,
            '--format=csv,noheader,nounits'],timeout=5,stderr=subprocess.DEVNULL,text=True)
        return [[a.strip() for a in row.split(',')] for row in out.splitlines()]
    except Exception: return []

def cpu():
    a=list(map(int,read('/proc/stat').splitlines()[0].split()[1:9]))
    return sum(a),a[3]+a[4]

def num(s):
    try: return round(float(s),1)
    except ValueError: return None

from collections import deque
from datetime import datetime
from itertools import islice
from statistics import median
import math

WINDOW = 30 * 60


def due_validation(plan, step):
    freq = plan.get('val_every')
    return bool(freq and step > plan.get('val_after', 0) and step % freq == 0)


def due_save(plan, step):
    """Only standalone costs. Never add a checkpoint included in a validation."""
    if not step:
        return False
    return bool((plan.get('save_every') and step % plan['save_every'] == 0)
                or step in plan.get('save_at', ())
                or (plan.get('save_on_val') and due_validation(plan, step)))


def schedule(script, args, cwd, folder, target):
    """Intervals are in the same units as the log's step and target."""
    plan = dict(unit=1)
    try:
        key = '-opt' if '-opt' in args else '--config'
        raw = read(cwd / args[args.index(key) + 1])
        if key == '-opt':
            def scalar(name, default=0):
                m = re.search(r'(?m)^\s*'+name+r':\s*(\d+)\s*(?:#.*)?$', raw)
                return int(m[1]) if m else default
            unit = max(1, scalar('accum_iter', 1))
            val = scalar('val_freq')
            # EVSSM logs the end of validation after model.save(). The
            # independent recovery snapshot is written after validation.
            plan.update(unit=unit, val_every=val, kind='basic',
                        combined=bool(val and scalar('save_checkpoint_freq') == val))
            if scalar('recovery_every_updates'):
                plan.update(save_every=scalar('recovery_every_updates') * unit,
                            save_at=[scalar('recovery_first_update') * unit],
                            estimate_save=True)
            if val and target:
                source = read(cwd / next(a for a in args if a.endswith('train.py')))
                end = source.partition('End of training.')[2]
                plan['final_val'] = 'model.validation(' in end
            return plan
        cfg = json.loads(raw)
        if script == 'driver.py':
            # Some NAFNet configs keep the schedule in the run's meta.json.
            contract = cfg.get('execution') or {}
            if not contract and folder:
                contract = json.loads(read(folder/'meta.json') or '{}').get('contract', {})
            freq = contract.get('val_interval_updates')
            if not freq and contract.get('accumulation_steps'):
                freq = contract.get('val_interval_micro_iterations', 0) // contract['accumulation_steps']
            plan.update(kind='driver', val_every=freq, combined=True)
        elif script.startswith('train_vin'):
            train = cfg.get('training', cfg)
            save_at = set(train.get('save_at') or [])
            if target:
                save_at.add(target)
            plan.update(kind='json', val_every=train.get('validation_interval'),
                        save_every=train.get('save_every'), save_at=sorted(save_at),
                        save_on_val=True)
            if train.get('epochs_encoder') and train.get('epochs') and target:
                plan.update(val_after=target*train['epochs_encoder']//train['epochs'],
                            estimate_save=True)
    except (ValueError, IndexError, TypeError, KeyError, AttributeError, StopIteration):
        pass
    return plan


def _rows(lines):
    """Stream timestamped events. Do not send training logs over SSH."""
    for line in lines:
        try:
            if line.startswith('{'):
                row = json.loads(line)
                if not isinstance(row, dict) or not row.get('time'):
                    continue
                stamp = row['time']
                if stamp.endswith('Z'):
                    stamp = stamp[:-1] + '+00:00'
                elif stamp[-5:-4] in ('+', '-') and stamp[-4:].isdigit():
                    stamp = stamp[:-2]+':'+stamp[-2:]
                at = datetime.fromisoformat(stamp).timestamp()
                if row.get('ready'):
                    yield 'reset', at, row.get('start', 0), {}
                    continue
                step = int(row['update'])
                if 'val_l1' in row or 'val_normalized_l1' in row:
                    yield 'val', at, step, row
                elif 'saved' in row:
                    yield 'save', at, step, row
                elif isinstance(row.get('loss'), (float, int)) and math.isfinite(row['loss']):
                    yield 'train', at, step, row
                continue
            if not line.startswith('20'):
                continue
            at = datetime.fromisoformat(line[:23].strip().replace(',', '.')).timestamp()
            if 'resumed mode=' in line or 'Start training from' in line:
                yield 'reset', at, 0, {}
                continue
            if 'validation' in line.lower():
                m = re.search(r'\bupdate=(\d+)', line)
                if m or 'Validation ' in line:
                    yield 'val', at, int(m[1]) if m else None, {}
                continue
            m = (re.search(r'iter:\s*([\d,]+),.*l_pix:\s*([\d.eE+-]+)',line)
                 or re.search(r'\bupdate=(\d+).*?\bloss=([\d.eE+-]+)',line))
            if m and math.isfinite(float(m[2])):
                yield 'train', at, int(m[1].replace(',', '')), dict(loss=float(m[2]))
        except (KeyError, TypeError, ValueError, OverflowError, OSError):
            continue


def log_timing(rows, plan, now):
    """Keep only a rolling training window, plus per-run overhead observations."""
    recent, normal = deque(), deque(maxlen=30)
    vals, saves = [], []
    result = dict(step=None, loss=None, log_updated_at=None)
    prev = last = stage = None
    crossed = False
    for kind, at, step, row in rows:
        if kind == 'reset' or (kind == 'train' and prev and step < prev[1]):
            recent.clear()
            normal.clear()
            vals.clear()
            saves.clear()
            prev = last = stage = None
            crossed = False
            result = dict(step=None, loss=None, log_updated_at=None)
            if kind == 'reset':
                continue
        if kind == 'train':
            if row.get('stage') != stage:
                stage = row.get('stage')
                recent.clear()
                normal.clear()
            if prev and step > prev[1] and at >= prev[0]:
                delta = step - prev[1]
                elapsed = at - prev[0]
                # For JSON training records, the step timer ends before
                # validation and checkpointing. For sparse text logs use
                # only intervals entirely free of either event.
                measured = row.get('seconds')
                scheduled = due_save(plan, prev[1])
                base = sum(normal)/len(normal) if normal else None
                if scheduled and plan.get('estimate_save') and last is not None:
                    expected = measured or (base * delta if base else None)
                    if expected and at-last < expected+60:
                        # Average signed residuals before clipping. JSON
                        # timestamps have only one-second resolution.
                        saves.append((at, at-last-expected, prev[1], True))
                seconds = measured
                if seconds is None and not crossed and not scheduled:
                    seconds = elapsed
                if seconds and math.isfinite(seconds) and seconds > 0:
                    rate = seconds/delta
                    if not base or rate <= 3*base:
                        normal.append(rate)
                        recent.append((prev[0], at, delta, seconds))
                while recent and recent[0][0] < at-WINDOW:
                    recent.popleft()
            prev = (at, step)
            last = at
            crossed = False
            result.update(step=step, loss=row['loss'], log_updated_at=at)
            if stage is not None:
                result['stage'] = stage
        elif prev and at >= last:
            if step is None:
                step = prev[1]
            if kind == 'val':
                # NAFNet logs every 100 updates but validates every 625.
                # Interpolate only the part before validation.
                missing = step-prev[1]
                if missing < 0 or (missing and not normal):
                    continue
                duration = row.get('seconds_val')
                if duration is None:
                    duration = at-last-(missing*median(normal) if missing else 0)
                if duration > 0 and math.isfinite(duration):
                    vals.append((at, duration, step, bool(missing)))
                result.update(step=step, log_updated_at=at)
            elif kind == 'save' and step == prev[1]:
                saves.append((at, at-last, step, False))
            crossed = True
            last = at

    if prev is None:
        return result
    # The start/end stamps are used for polling accounting only. ETA uses
    # durations, never the interval between two dashboard refreshes.
    def summarize(events, prefix):
        if events:
            result[prefix+'_avg_seconds'] = round(max(0, sum(e[1] for e in events)/len(events)), 5)
            result[prefix+'_last_step'] = events[-1][2]
            result[prefix+'_last_at'] = events[-1][0]
            result[prefix+'_last_seconds'] = round(max(0, events[-1][1]), 3)
            result[prefix+'_samples'] = len(events)
            result[prefix+'_events'] = [[end, max(0, sec), approx]
                                        for end, sec, _, approx in events if end >= now-WINDOW]
    summarize(vals, 'validation')
    summarize(saves, 'save')
    result['validation_at_step'] = sum(1 for v in vals if v[2] == result['step'])
    if recent:
        result['rolling'] = dict(start=recent[0][0], end=recent[-1][1],
                                 units=sum(x[2] for x in recent),
                                 seconds=sum(x[3] for x in recent))
    return result


_LOG_BYTES = 8 * 1024 * 1024
_HISTORY_BYTES = 16 * 1024 * 1024
_HEADER_BYTES = 64 * 1024
_Session = tuple[str, float, int]
_Resume = tuple[Path, os.stat_result, _Session]


def _basic_session(raw: bytes) -> _Session | None:
    """Identify a BasicSR log by its printed experiment options, before DDP settings."""
    header = raw[:_HEADER_BYTES].decode('utf-8', errors='replace')
    start = re.search(r'(?m)^(20[\d-]+ [\d:,\.]+).*Start training from .*?iter:\s*([\d,]+)', header)
    if not start:
        return None
    options = re.search(r'(?ms)^  name: .+?(?=^  dist_params:)', header[:start.start()])
    if not options or not all(key in options[0] for key in
                              ('  datasets:', '  train:', '  val:', '    val_freq:', '    total_iter:')):
        return None
    return (options[0], datetime.fromisoformat(start[1].replace(',', '.')).timestamp(),
            int(start[2].replace(',', '')))


class _LogRows:
    """Check launch boundaries in the same pass that supplies timing events."""
    def __init__(self, raw: bytes, session: _Session | None, until: float = math.inf):
        self.raw = raw
        self.session = session
        self.until = until
        self.complete = False

    def __iter__(self):
        with io.TextIOWrapper(io.BytesIO(self.raw), encoding='utf-8', errors='replace') as stream:
            if self.session is None:
                yield from _rows(stream)
                return
            started, last_step = self.session[1:]
            seen_start = False
            valid = True
            for line in stream:
                partial = not line.endswith('\n')
                if partial and valid:
                    # A terminated process can leave an unfinished progress bar.
                    # Never infer completed validation from a fragment. Even a
                    # partial restart or a rollback invalidates this session.
                    match = re.search(r'(?:\biter:\s*|\bupdate=)(\d[\d,]*)', line)
                    if ('Start training from' in line or 'resumed mode=' in line
                            or (match and int(match[1].replace(',', '')) < last_step)):
                        valid = False
                for item in _rows((line,)):
                    kind, at, step, _ = item
                    if valid:
                        if kind == 'reset':
                            valid = not seen_start and at == started
                            seen_start = True
                        elif not seen_start or at < started or at >= self.until:
                            valid = False
                        elif kind == 'train':
                            valid = step >= last_step
                            last_step = step
                    # The live display can still use a parseable last step.
                    if not partial or (self.until == math.inf and kind != 'val'):
                        yield item
        self.complete = valid and seen_start


def _completed_validations(rows: _LogRows, plan: dict, first: int, cutoff: int) -> dict | None:
    costs = {}
    last_step, prev = first, None
    for kind, at, step, _ in rows:
        if kind == 'train':
            last_step, prev = step, at
        elif kind == 'val' and prev is not None:
            if (step in (None, last_step) and first < last_step <= cutoff and
                    due_validation(plan, last_step) and at > prev):
                costs.setdefault(last_step, at - prev)
            prev = None
    return costs if rows.complete else None


def _unchanged(before: os.stat_result, after: os.stat_result) -> bool:
    return (os.path.samestat(before, after) and before.st_uid == after.st_uid
            and before.st_size == after.st_size and before.st_mtime_ns == after.st_mtime_ns)


class _LogScan:
    """One sampling round. Read active logs before considering any sibling history."""
    def __init__(self):
        self.active = {}
        self.history = {}
        self.remaining = _HISTORY_BYTES

    def current(self, path: Path, plan: dict, now: float) -> tuple[dict, _Resume | None]:
        empty = dict(step=None, loss=None, log_updated_at=None)
        try:
            if not path.is_file():
                return empty, None
            with path.open('rb', buffering=0) as stream:
                meta = os.fstat(stream.fileno())
                key = meta.st_dev, meta.st_ino
                if key in self.active:
                    saved_plan, result, resume = self.active[key]
                    return (result.copy(), resume) if saved_plan == plan else (empty, None)
                self.active[key] = plan, empty, None
                offset = max(0, meta.st_size - _LOG_BYTES)
                stream.seek(offset)
                raw = stream.read(meta.st_size - offset)
                stable = len(raw) == meta.st_size and _unchanged(meta, os.fstat(stream.fileno()))
            if offset:
                raw = raw.partition(b'\n')[2]
            session = None
            if (stable and plan.get('kind') == 'basic' and plan.get('val_every')
                    and path.match('resume-*.log') and not path.is_symlink()):
                try:
                    session = _basic_session(raw)
                except (OSError, ValueError, OverflowError):
                    pass  # A broken header must not hide current training progress.
            rows = _LogRows(raw, session)
            result = log_timing(rows, plan, now)
            resume = None
            if (session and session[2] and rows.complete and result.get('step') is not None
                    and 'validation_avg_seconds' not in result):
                resume = path, meta, session
            self.active[key] = plan, result, resume
            return result.copy(), resume
        except (OSError, ValueError, TypeError, OverflowError):
            return empty, None

    def _archive(self, path: Path, meta: os.stat_result, *, header: bool) -> bytes:
        """Reuse the header. Charge every byte, including unrelated log headers."""
        key = meta.st_dev, meta.st_ino
        previous, raw = self.history.get(key, (meta, b''))
        if raw is None:
            raise ValueError('previous history read failed')
        size = min(meta.st_size, _HEADER_BYTES) if header else meta.st_size
        count = size - len(raw)
        if not _unchanged(previous, meta) or size > _LOG_BYTES or count > self.remaining:
            raise ValueError('incomplete history')
        if count > 0:
            with path.open('rb', buffering=0) as stream:
                if not _unchanged(meta, os.fstat(stream.fileno())):
                    raise ValueError('history changed before reading')
                stream.seek(len(raw))
                self.remaining -= count
                # Do not retry a failed read through another task or hard link.
                self.history[key] = meta, None
                raw += stream.read(count)
                if len(raw) != size or not _unchanged(meta, os.fstat(stream.fileno())):
                    raise ValueError('history changed during reading')
            self.history[key] = meta, raw
        if not _unchanged(meta, path.stat(follow_symlinks=False)):
            raise ValueError('history replaced')
        return raw[:size]

    def _costs(self, resume: _Resume, plan: dict) -> dict:
        path, meta, (options, since, cutoff) = resume
        candidates = []
        seen = set(self.active)
        with os.scandir(path.parent) as entries:
            for entry in islice(entries, 256):
                if entry.name != 'run.log' and not re.fullmatch(r'resume-[\w.-]+\.log', entry.name):
                    continue
                other = Path(entry.path)
                info = other.stat(follow_symlinks=False)
                key = info.st_dev, info.st_ino
                if key in seen or not stat.S_ISREG(info.st_mode) or info.st_uid != meta.st_uid:
                    continue
                seen.add(key)
                session = _basic_session(self._archive(other, info, header=True))
                if session and session[0] == options and session[1] < since:
                    candidates.append((session[1], other, info, session))
        costs = {}
        for started, other, info, session in sorted(candidates, reverse=True)[:8]:
            if not cutoff:
                break
            # Rollback invalidates all validation steps beyond the new checkpoint.
            raw = self._archive(other, info, header=False)
            rows = _LogRows(raw, session, since)
            segment = _completed_validations(rows, plan, session[2], cutoff)
            if segment is None:
                break
            costs.update(segment)
            cutoff, since = min(cutoff, session[2]), started
        return costs if _unchanged(meta, path.stat(follow_symlinks=False)) else {}

    def inherit(self, result: dict, plan: dict, resume: _Resume | None) -> None:
        if not resume:
            return
        try:
            costs = self._costs(resume, plan)
        except (OSError, ValueError, OverflowError):
            return
        if costs:
            result.update(validation_avg_seconds=round(sum(costs.values()) / len(costs), 5),
                          validation_samples=len(costs), validation_history_samples=len(costs))


def latest(p, plan=None, now=None):
    scan = _LogScan()
    result, resume = scan.current(p, plan or {}, time.time() if now is None else now)
    scan.inherit(result, plan or {}, resume)
    return result

def process_started_at(proc):
    try:
        fields = read(proc / 'stat').split()
        start_ticks = int(fields[21])
        btime = next(int(x.split()[1]) for x in read('/proc/stat').splitlines() if x.startswith('btime '))
        return btime + start_ticks / os.sysconf(os.sysconf_names['SC_CLK_TCK'])
    except (IndexError, StopIteration, TypeError, ValueError, OSError):
        return None

def task_target(script, args, cwd=None):
    """Read the configured update budget without importing the training code."""
    try:
        config_key = next((key for key in ('--config', '-opt') if key in args), None)
        if config_key is None:
            return None
        cfg = Path(args[args.index(config_key) + 1])
        if not cfg.is_absolute():
            cfg = ((cwd or Path.cwd()) / cfg).resolve()
        raw = read(cfg)
        try:
            obj = json.loads(raw)
        except json.JSONDecodeError:
            obj = {}
        if isinstance(obj, dict):
            # Training configs use several equivalent nesting conventions.
            # AirNet's matched baseline stores the contract at
            # training.optimizer_updates.
            containers = [obj]
            for section in ('training', 'execution', 'train'):
                value = obj.get(section, {})
                if isinstance(value, dict):
                    containers.append(value)
            for container in containers:
                for key in ('updates', 'optimizer_updates', 'total_updates', 'total_iter'):
                    if isinstance(container.get(key), int):
                        return container[key]
        # BasicSR-style YAML configs are intentionally parsed with a narrow
        # scalar regex so the probe stays dependency-free.
        for key in ('total_iter', 'total_updates', 'updates'):
            match = re.search(rf'(?m)^\s*{re.escape(key)}\s*:\s*(\d+)\s*$', raw)
            if match:
                return int(match[1])
    except (ValueError, IndexError, OSError):
        pass
    # The NAFNet driver keeps its update contract in the script rather than
    # in each run JSON. Reading the literal avoids importing the training code.
    if script == 'driver.py':
        try:
            driver = next(Path(x) for x in args if x.endswith('/driver.py') or x.endswith('\\driver.py'))
            raw = read(driver)
            match = re.search(r'(?m)["\']updates["\']\s*:\s*(\d+)', raw)
            if match:
                return int(match[1])
        except (StopIteration, OSError):
            pass
    return None

def lap15_progress(root, now):
    # worker.py commits each completed shard by atomic rename. Ignore .part.
    times=[]
    done=0
    for weight in ('0000','0400','0425','0450','0600'):
        for seed in (42,48,73):
            folder=root/'out'/'nih'/f'l{weight}_s{seed}'
            stamps=[p.stat().st_mtime for p in folder.glob('*.jsonl')
                    if re.fullmatch(r'[0-9]{5}',p.stem) and int(p.stem)<25596
                    and int(p.stem)%256==0 and p.stat().st_size]
            done+=int(len(stamps)==100)
            times.extend(stamps)
    recent=sorted(t for t in times if now-WINDOW<=t<=now)
    info=dict(step=len(times),target=1500,plan=dict(kind='lap15',unit=1),
              completed_groups=done,log_updated_at=max(times,default=0))
    if len(recent)>1 and recent[-1]-recent[0]>=900:
        info['rolling']=dict(start=recent[0],end=recent[-1],units=len(recent)-1,
                             seconds=recent[-1]-recent[0])
    return info


def lap15_activity(proc, args, script, root):
    # Reports and ledgers survive completion. Only live processes belong on a node card.
    if script not in ('finish.py','launch.py','worker.py','report.py','combine.py'):
        return None
    if 'smoke' in args or not Path(args[0]).name.startswith('python'):
        return None
    if (proc/'cwd').readlink() != root:
        return None
    idx=next((i for i,arg in enumerate(args) if arg.endswith('.py')),None)
    if idx is None or root/args[idx] != root/script:
        return None
    if script=='combine.py':
        return 'nih','汇总中'
    if len(args)<=idx+1 or args[idx+1] not in ('vin','nih'):
        return None
    return args[idx+1],{'finish.py':'准备中','launch.py':'推理中',
                        'worker.py':'推理中','report.py':'汇总中'}[script]


def evaluation_status(active):
    parts=[]
    for dataset,label in (('vin','Vin'),('nih','NIH')):
        for phase in ('汇总中','推理中','准备中'):
            if (dataset,phase) in active:
                parts.append(f'{label} {phase}')
                break
    return ' · '.join(parts)


def zero15_queue(root, hostname, launcher, follower=False):
    """Read only formal queue metadata. The launcher writes success after checking both checkpoints."""
    if not (root/'queue.json').is_file():
        return None
    try:
        info = json.loads(read(root/'queue.json'))
        tags = info['jobs']
        # A transferred single job has an explicit manifest, unlike the original queues.
        single = info.get('transfer') == 'ServerPro4000-2' and hostname.lower() == 'pro4000'
        count = 1 if single else 3
        if (info['hostname'] != hostname.lower() or info['guidance'] != 'zero'
                or not isinstance(tags, list) or len(tags) != count or len(set(tags)) != count
                or any(not re.fullmatch(r'l[0-9]{4}_s[0-9]{1,6}', tag) for tag in tags)):
            return {'error': True}
        # The original launchers read the three-item manifest only at startup.
        # A reservation removes the unstarted transfer from the source, never a success.
        extra = None
        if not single and hostname.lower() in ('pro4000', 'pro4500'):
            source = hostname.lower() == 'pro4000'
            marker = root/'train'/tags[-1]/'assigned.json' if source else root/'assigned_0425.json'
            if marker.is_file():
                transfer = json.loads(read(marker))
                tag = transfer['tag']
                if (transfer.get('from') != 'pro4000' or transfer.get('to') != 'pro4500'
                        or not re.fullmatch(r'l[0-9]{4}_s[0-9]{1,6}', tag)):
                    return {'error': True}
                if source:
                    if (tags[-1] != tag or (marker.parent/'success').exists()
                            or (marker.parent/'stdout.log').exists()):
                        return {'error': True}
                    tags = tags[:-1]
                else:
                    if tag in tags:
                        return {'error': True}
                    extra = tag
                    tags = tags + [tag]
        jobs = []
        for tag in tags:
            folder = root/'train'/tag
            done = ((folder/'success').is_file() or any(
                marker.is_file() for marker in folder.glob('recovery_*/success')))
            job = dict(tag=tag, done=done)
            jobs.append(job)
            if done:
                continue
            cfg = json.loads(read(root/'configs'/(tag+'.json')))
            ex = cfg['execution']
            updates, acc = ex['updates'], ex['accumulation_steps']
            interval = ex['val_interval_micro_iterations']
            if (cfg['run_name'] != 'zero_'+tag or cfg['guidance'] != 'zero'
                    or not all(type(v) is int and v > 0 for v in (updates, acc, interval))
                    or interval % acc or updates * acc != ex['micro_iterations']):
                return {'error': True}
            job.update(updates=updates, validations=updates*acc//interval)
        if extra and not jobs[-1]['done']:
            launcher = follower and (launcher or all(j['done'] for j in jobs[:-1]))
        return dict(jobs=jobs, launcher=launcher)
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        # A missing/malformed manifest must not invalidate the rest of the node.
        return {'error': True}


def fan_services():
    """Detect expected GPU fan services (enabled systemd units + transient ECC fan scripts)."""
    ignored = {'ubuntu-fan.service', 'fancontrol.service'}
    states = {}
    expected = set()
    try:
        out = subprocess.check_output(
            ['systemctl', 'list-units', '--type=service', '--all', '--no-pager', '--no-legend', '*fan*'],
            timeout=4, stderr=subprocess.DEVNULL, text=True)
        for line in out.splitlines():
            parts = line.lstrip('● ').split()
            if len(parts) >= 3 and parts[0].endswith('.service') and parts[0] not in ignored:
                states[parts[0]] = parts[2]
    except Exception:
        pass
    try:
        out = subprocess.check_output(
            ['systemctl', 'list-unit-files', '--type=service', '--no-pager', '--no-legend', '*fan*'],
            timeout=4, stderr=subprocess.DEVNULL, text=True)
        for line in out.splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[0].endswith('.service') and parts[0] not in ignored and parts[1] == 'enabled':
                expected.add(parts[0])
    except Exception:
        pass
    try:
        for script in (Path.home() / '.agent_tmp').glob('ecc*-fan60-*/all6.py'):
            m = re.match(r'^ecc(\d+)-fan60-', script.parent.name)
            if m:
                expected.add(f'ecc{m[1]}-fans-all60.service')
    except OSError:
        pass
    units = sorted(expected | {u for u, s in states.items() if s == 'active'})
    return [dict(unit=u, state=states.get(u, 'inactive'), expected=u in expected) for u in units]


def disk_details():
    """Collect mounted real filesystems with parent physical disk type/model and GiB usage."""
    parents = {}
    try:
        out = subprocess.check_output(
            ['lsblk', '-d', '-e', '7', '-no', 'NAME,TRAN,ROTA,MODEL'],
            timeout=4, stderr=subprocess.DEVNULL, text=True)
        for line in out.splitlines():
            parts = line.split(None, 3)
            if not parts:
                continue
            name = parts[0]
            tran = (parts[1] if len(parts) > 1 else '').lower()
            rota = parts[2] if len(parts) > 2 else ''
            model = (parts[3] if len(parts) > 3 else '').strip()
            if tran == 'nvme' or name.startswith('nvme'):
                kind = 'NVMe'
            elif tran == 'usb':
                kind = 'USB'
            elif rota == '1':
                kind = 'HDD'
            elif rota == '0':
                kind = 'SSD'
            else:
                kind = tran.upper() if tran else 'Disk'
            parents[name] = (kind, model[:36])
    except Exception:
        pass

    skip_fs = {'tmpfs', 'devtmpfs', 'squashfs', 'efivarfs', 'overlay', 'proc', 'sysfs', 'ramfs', 'autofs', 'nsfs'}
    skip_prefix = ('/boot', '/snap', '/run', '/sys', '/proc', '/dev')
    seen_dev = {}
    try:
        env = dict(os.environ, LC_ALL='C')
        out = subprocess.check_output(
            ['df', '-PT', '-B1', '-x', 'tmpfs', '-x', 'devtmpfs', '-x', 'squashfs', '-x', 'efivarfs', '-x', 'overlay'],
            timeout=4, stderr=subprocess.DEVNULL, text=True, env=env)
        for line in out.splitlines()[1:]:
            parts = line.split(None, 6)
            if len(parts) < 7:
                continue
            src, fstype, total_s, used_s, avail_s, _, mount = parts
            if fstype in skip_fs or any(mount == p or mount.startswith(p + '/') for p in skip_prefix):
                continue
            try:
                total, used, avail = int(total_s), int(used_s), int(avail_s)
            except ValueError:
                continue
            if total <= 0:
                continue
            if src in seen_dev and len(seen_dev[src]['mount']) <= len(mount):
                continue
            dev = Path(src).name if src.startswith('/dev/') else src
            kind, model = (fstype.upper(), '')
            if fstype in ('nfs', 'nfs4', 'cifs', 'smb3', 'fuse.sshfs'):
                kind = 'NAS'
            elif src.startswith('/dev/'):
                m = re.match(r'^(nvme\d+n\d+)p\d+$', dev) or re.match(r'^([a-z]+)\d+$', dev)
                base = m[1] if m else dev
                if base in parents:
                    kind, model = parents[base]
            used_gb = round(used / 2**30, 1)
            avail_gb = round(avail / 2**30, 1)
            total_gb = round(total / 2**30, 1)
            pct = round(100 * used / max(1, used + avail), 1)
            seen_dev[src] = dict(mount=mount, dev=dev, kind=kind, model=model, fstype=fstype,
                                 used_gb=used_gb, avail_gb=avail_gb, total_gb=total_gb, pct=pct)
    except Exception:
        pass
    return sorted(seen_dev.values(), key=lambda d: (0 if d['mount'] == '/' else 1, d['mount']))


def _collect_tasks_and_queue(apps: dict[str, str], *, selected_only: bool = False) -> tuple[list[dict], str, bool, bool]:
    """Share the Linux task/log reader between Agent and the standalone SSH probe."""
    if not Path('/proc/self').exists():
        raise OSError("task inspection requires Linux /proc")
    tasks={}
    scan = _LogScan()
    resumes = {}
    active_evaluations=set()
    lap_root=Path.home()/'lap15_1225'
    queue_root=Path.home()/'nafnet_zero15_20261225'
    launcher=False
    follower=False
    for proc in Path('/proc').glob('[0-9]*'):
        if selected_only and proc.name not in apps:
            continue
        try:
            pid=proc.name
            args=read(proc/'cmdline').strip('\0').split('\0')
            scripts=[Path(x).name for x in args if x.endswith('.py')]
            if not scripts and '-m' in args and args.index('-m')+1<len(args):
                scripts=[args[args.index('-m')+1]]
            script=scripts[-1] if scripts else Path(apps.get(pid,'GPU')).name
            if (script=='follow_0425.py' and Path(args[0]).name.startswith('python')
                    and (proc/'cwd').readlink()==queue_root):
                follower=True
            if (script in ('run_single.py','run_queue.py','run_now.py','run_queue_recovery.py','recover_ecc3.py')
                    and ('train' in args or script=='recover_ecc3.py')
                    and Path(args[0]).name.startswith('python')
                    and (proc/'cwd').readlink()==queue_root):
                launcher=True
            activity=lap15_activity(proc,args,script,lap_root)
            if activity:
                active_evaluations.add(activity)
            if pid not in apps and not any(re.search('train|finetune|driver.py|inference|evaluate',s,re.I) for s in scripts): continue
            name=re.sub('[^a-zA-Z0-9_.-]','_',script)[:65]
            lap15=(script=='worker.py' and activity==('nih','推理中'))
            if lap15:
                name='NAFNet1024 + DDBE · NIH 15 组推理（分片，不含汇总）'
            folder=log=None
            queue_tag=None
            def path(key):
                v=Path(args[args.index(key)+1])
                return v if v.is_absolute() else (proc/'cwd').readlink() / v
            if script in ('train.py', 'train_vin_ddp.py', 'train_vin_ddp_resilient.py'):
                cwd=(proc/'cwd').readlink()
                name+=' · '+cwd.name[:60] if script=='train.py' else ''
                try:
                    out=(proc/'fd/1').readlink()
                    if out.suffix=='.log' and out.is_file(): log=out
                except OSError: pass
            if script=='driver.py' and '--config' in args:
                cfg=path('--config')
                if (cfg.parent==queue_root/'configs' and '--preflight' not in args
                        and re.fullmatch(r'l[0-9]{4}_s[0-9]{1,6}',cfg.stem)):
                    queue_tag=cfg.stem
                label=cfg.stem.removeprefix('config_')
                if label=='config': label=cfg.parent.name
                if '--resume' in args: folder=path('--resume').parent.parent
                elif cfg.is_relative_to(Path.home()):
                    info=json.loads(read(cfg))
                    folder=Path(info['output_root'])/info.get('run_name',label)
                name+=' · '+label[:75]
            elif script.startswith('train_vin') and '--output' in args:
                folder=path('--output')
                name+=' · '+folder.name
            if name not in tasks or (log and tasks[name]['step'] is None):
                cwd=(proc/'cwd').readlink()
                target=task_target(script,args,cwd)
                plan=schedule(script,args,cwd,folder,target)
                info=dict(step=None,loss=None)
                if not log and folder and (folder.resolve().is_relative_to(Path.home()) or folder.resolve().is_relative_to('/data/nafnet_ddbe_lap_multiseed_20261218/experiments')):
                    log=folder/('run.log' if script=='driver.py' else 'updates.jsonl')
                if log:
                    info, resumes[name] = scan.current(log, plan, time.time())
                tasks[name]=dict(name=name,pids=tasks.get(name,{}).get('pids',[]),
                                 target=target,plan=plan,**info)
            if queue_tag:
                tasks[name]['queue_tag']=queue_tag
            if lap15 and 'completed_groups' not in tasks[name]:
                tasks[name].update(lap15_progress(cwd,time.time()))
            if pid in apps:
                tasks[name]['pids'].append(pid)
                started=process_started_at(proc)
                if started is not None:
                    tasks[name].setdefault('_stopped', []).append(read(proc/'stat').rsplit(')',1)[-1].strip()[:1] in ('T','t'))
                    tasks[name].setdefault('_process_starts', []).append(started)
        except Exception:
            if proc.name in apps: tasks.setdefault('GPU',dict(name='GPU',pids=[],step=None,loss=None))['pids'].append(proc.name)
    for task in tasks.values():
        scan.inherit(task, task.get('plan', {}), resumes.get(task['name']))
        stopped=task.pop('_stopped', [])
        task['stopped']=bool(stopped and all(stopped))
        starts=task.pop('_process_starts', [])
        if starts:
            task['process_started_at']=min(starts)
        task['pids']=sorted(set(task.get('pids', [])))
    return list(tasks.values())[:25], evaluation_status(active_evaluations), launcher, follower


def collect_tasks(apps: dict[str, str], *, selected_only: bool = False) -> tuple[list[dict], str]:
    tasks, evaluation, _, _ = _collect_tasks_and_queue(apps, selected_only=selected_only)
    return tasks, evaluation


def collect_queue() -> dict | None:
    """Detect active queue launcher/follower processes and read formal queue metadata."""
    if not Path('/proc/self').exists():
        return None
    queue_root = Path.home() / 'nafnet_zero15_20261225'
    if not (queue_root / 'queue.json').is_file():
        return None
    launcher = False
    follower = False
    for proc in Path('/proc').glob('[0-9]*'):
        try:
            args = read(proc / 'cmdline').strip('\0').split('\0')
            if not args or not Path(args[0]).name.startswith('python'):
                continue
            scripts = [Path(x).name for x in args if x.endswith('.py')]
            if not scripts:
                continue
            script = scripts[-1]
            if (script == 'follow_0425.py' and (proc / 'cwd').readlink() == queue_root):
                follower = True
            if (script in ('run_single.py', 'run_queue.py', 'run_now.py', 'run_queue_recovery.py', 'recover_ecc3.py')
                    and ('train' in args or script == 'recover_ecc3.py')
                    and (proc / 'cwd').readlink() == queue_root):
                launcher = True
        except Exception:
            continue
    return zero15_queue(queue_root, socket.gethostname(), launcher, follower)


def collect():
    start=cpu()
    gpus=[]
    for row in smi('gpu','index,name,temperature.gpu,utilization.gpu,memory.used,memory.total,power.draw,power.limit,fan.speed'):
        if len(row)==9: gpus.append([row[0],row[1]]+list(map(num,row[2:])))
    apps={r[0]:r[1] for r in smi('compute-apps','pid,process_name') if len(r)==2 and r[0].isdigit()}
    tasks,evaluation,launcher,follower=_collect_tasks_and_queue(apps)
    queue_root=Path.home()/'nafnet_zero15_20261225'
    time.sleep(.3)
    end=cpu()
    memory={x.split(':')[0]:int(x.split()[1]) for x in read('/proc/meminfo').splitlines()}
    disk=shutil.disk_usage(Path.home())
    print(json.dumps(dict(host=socket.gethostname(),boot=read('/proc/sys/kernel/random/boot_id').strip(),
        uptime=int(float(read('/proc/uptime').split()[0])),cpu=round(100*(1-(end[1]-start[1])/max(1,end[0]-start[0])),1),
        ram=round(100*(1-memory['MemAvailable']/memory['MemTotal']),1),free=round(disk.free/2**30,1),
        disk=round(100*disk.used/disk.total,1),disks=disk_details(),gpus=gpus,tasks=tasks,
        fan_services=fan_services(),
        queue=zero15_queue(queue_root,socket.gethostname(),launcher,follower),
        evaluation=evaluation)))


if __name__ == '__main__':
    collect()
