import json
from pathlib import Path
import shutil
import subprocess
import time
import unittest

from controller import mobile


ROWS = [
    ["0", "NVIDIA Test", 72.5, 98, 20480, 24576, 431.5, 450.0, 100],
    ["1", "NVIDIA Test", 36, 0, 123, 24576, 0, 200, 32],
    ["2", "NVIDIA Test", 51, 50, 123, 24576, None, None, None],
    ["3", "NVIDIA Test", 40, 50, 123, 24576, 22.5],
]


class GPUDisplay(unittest.TestCase):
    def check_rows(self, rows):
        expected = [('431.5 W', '450 W'), ('0 W', '200 W'), ('—', '—'), ('22.5 W', '—')]
        self.assertEqual(len(rows), len(expected))
        for html, (power, cap) in zip(rows, expected):
            self.assertIn(f'功耗 {power}</span>', html)
            self.assertIn(f'上限 {cap}</span>', html)
        self.assertIn('72.5°C', rows[0])
        self.assertIn('98%', rows[0])

    def test_phone(self):
        self.check_rows([mobile.gpu_row(row) for row in ROWS])
        offline = dict(seen=123, error='SSH', gpus=ROWS)
        self.assertIn('离线', mobile.card('ServerA', offline))
        self.assertIn('数据过期', mobile.card('ServerA', dict(offline, stale=True)))
        self.assertNotIn('450 W', mobile.card('ServerA', offline))

    def test_mobile_status_and_untrusted_text(self):
        node = dict(seen=time.time(), training_status='SUSPECTED_STALLED', source='Monitor',
                    degraded='<img src=x>', gpus=[['0', None, None, None]], tasks=[])
        html = mobile.render(dict(hosts=['server'], nodes={'server': node}, demo=True, updated=time.time()))
        self.assertIn('本机模拟 · 只读', html)
        self.assertIn('Monitor · SUSPECTED_STALLED', html)
        self.assertIn('有任务 1 台', html)
        self.assertIn('&lt;img src=x&gt;', html)
        self.assertNotIn('0°C', html)

    def test_stale_task_hides_eta(self):
        task = dict(name='task', sample_at=123, compute_eta_seconds=600, wall_eta_seconds=700)
        html = mobile.card('server', dict(seen=time.time(), tasks=[task]))
        self.assertNotIn('预计完成', html)
        self.assertIn('计算 ETA　待估算', html)

    def eta_tasks(self):
        task = dict(name='training', plan=dict(kind='basic'), sample_at=time.time(), compute_eta_seconds=600,
                    wall_eta_seconds=720, remaining_validations=2, validation_avg_seconds=60,
                    validation_eta_seconds=120)
        legacy = dict(task, validation_samples=5)
        resumed = dict(task, validation_history_samples=5)
        return [resumed, legacy, dict(task, validation_samples=1, validation_last_step=100),
                dict(legacy, validation_last_at=time.time()), dict(legacy, plan=dict(kind='driver')),
                dict(legacy, validation_avg_seconds=None), dict(legacy, validation_samples=0),
                dict(resumed, timing_stale=True), dict(resumed, eta_incomplete=['save']),
                dict(task, validation_history_samples='<img>')]

    def check_eta_source(self, cards):
        for card in cards[:2]:
            self.assertIn('参考同一实验的 5 次历史验证', card)
        for card in cards[:3]:
            self.assertIn('12分', card)
            self.assertIn('预计完成', card)
        for card in cards[2:]:
            self.assertNotIn('历史验证', card)
            self.assertNotIn('<img>', card)

    def test_phone_eta_source(self):
        self.check_eta_source([mobile.card('server', dict(seen=time.time(), tasks=[task]))
                               for task in self.eta_tasks()])

    @unittest.skipUnless(shutil.which('node'), 'Node.js unavailable')
    def test_desktop_eta_source(self):
        script = Path(__file__).with_name('index.html').read_text(encoding='utf-8').split('<script>')[1]
        js = (script[script.index('const $='):script.index('let mode=')] +
              script[script.index('const duration=s=>'):script.index('function plot(')] +
              'const data={updated:Date.now()/1000}; const tasks=' + json.dumps(self.eta_tasks()) +
              '; console.log(JSON.stringify(tasks.map(t=>taskHtml(t,false,[]))))')
        self.check_eta_source(json.loads(subprocess.check_output(['node', '-'], input=js.encode())))

    def test_validation_hint(self):
        now = time.time()
        task = dict(name='driver.py · l0000_s42', pids=list(range(4)), step=3700, target=100000,
                    plan=dict(kind='driver', val_every=625), sample_at=now, log_updated_at=now-90,
                    validation_avg_seconds=230, seconds_per_update=1.35)
        gpus = [[i, 'GPU', 70, 100, 20, 24, w, 145] for i,w in enumerate([144, 49, 56, 51])]
        def render(**changes):
            return mobile.card('ServerPro4000', dict(seen=now, tasks=[dict(task, **changes)], gpus=gpus))
        self.assertIn('可能正在验证', render())
        self.assertIn('GPU 0 验证', render(step=5000, pending_overhead='validation'))
        for change in [dict(step=3600), dict(log_updated_at=now-40), dict(stopped=True),
                       dict(timing_stale=True), dict(sample_at=now-200), dict(name='other'),
                       dict(step=3750, validation_at_step=1), dict(seconds_per_update=None)]:
            self.assertNotIn('可能正在验证', render(**change))
        for w in (145, None):
            gpus[1][6] = w
            self.assertNotIn('可能正在验证', render())

    @unittest.skipUnless(shutil.which('node'), 'Node.js unavailable')
    def test_desktop(self):
        source = Path(__file__).with_name('index.html').read_text(encoding='utf-8')
        script = source.split('<script>')[1].split('</script>')[0]
        subprocess.run(['node', '--check', '-'], input=script.encode(), check=True)
        js = (script[script.index('const $='):script.index('let mode=')] +
              script[script.index('function gpu('):script.index('function draw(')] +
              'console.log(JSON.stringify(' + json.dumps(ROWS) + '.map(gpu)))')
        rows = json.loads(subprocess.check_output(['node', '-'], input=js.encode()))
        self.check_rows(rows)
        self.assertIn('风扇 100%', rows[0])
        self.assertIn('20.0 / 24.0 GiB', rows[0])
