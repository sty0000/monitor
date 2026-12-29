import json
import unittest
from pathlib import Path
from unittest.mock import patch
from monitor import task_probe as probe
from controller import watch


class TimingTests(unittest.TestCase):
    def test_eta_history(self):
        from unittest.mock import mock_open
        output = mock_open()
        task = dict(name='训练', step=80, target=100, sample_at=1700000000,
                    plan=dict(unit=4), compute_eta_seconds=90,
                    eta_incomplete=['validation'])
        nodes = {'A': dict(tasks=[task, dict(name='worker')]),
                 'B': dict(tasks=[task], error='offline')}
        with patch.object(Path, 'open', output):
            watch.append_eta_history(nodes, 1700000020)
            task.update(wall_eta_seconds=0, eta_incomplete=[])
            watch.append_eta_history(nodes, 1700000080)
        self.assertEqual(output.call_args.args, ('a',))
        rows = [json.loads(call.args[0][0]) for call in output().writelines.call_args_list]
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]['unit'], 4)
        self.assertIsNone(rows[0]['wall_finish_local'])
        self.assertEqual(rows[1]['wall_finish_local'], rows[1]['sampled_local'])
        with patch.object(Path, 'open', side_effect=OSError), self.assertLogs(level='ERROR'):
            watch.append_eta_history(nodes, 1700000080)

    def test_sparse_progress(self):
        stats = {}
        for i in range(31):
            t = dict(step=51500 + (i * 2 + 1) // 3 * 100, target=100000,
                     plan=dict(kind='test'))
            stats = watch.track(t, stats, 60 * i, 'boot')
            if i < 15:
                self.assertNotIn('speed', t)
        self.assertEqual(t['paused_seconds'], 0)
        self.assertAlmostEqual(t['speed'], 2000 / 1800, places=4)
        self.assertEqual(t['wall_eta_seconds'], 41850)

    def test_validation_and_restart(self):
        t = dict(step=1000, target=2000, process_started_at=10,
                 plan=dict(kind='driver', val_every=700), validation_avg_seconds=100,
                 log_points=[[100, 100], [800, 700], [1090, 1000]],
                 validation_events=[[790, 100, True]])
        stats = watch.track(t, {}, 1100, 'boot')
        self.assertEqual(t['validation_seconds'], 100)
        self.assertEqual(t['compute_eta_seconds'], 1000)
        # Just one more scheduled validation at 1400, not a proportional
        # extrapolation of the time spent validating so far.
        self.assertEqual(t['wall_eta_seconds'], 1100)
        t = dict(step=1000, process_started_at=10, stopped=True,
                 validation_events=[[790, 100, True]])
        stats = watch.track(t, stats, 1160, 'boot')
        self.assertEqual(stats['validation'], 100)
        stats = watch.track(dict(step=1000), stats, 1220, 'boot')
        self.assertEqual(stats['paused'], 60)
        stats = watch.track(dict(step=0), stats, 1280, 'boot')
        self.assertEqual(stats['active'], 0)

    def test_promptir_log_times_and_merge_save_triggers(self):
        cfg = dict(validation_interval=60, save_every=40, save_at=[80, 111, 120])
        with patch.object(probe, 'read', return_value=json.dumps(cfg)):
            plan = probe.schedule('train_vin_ecc1.py', ['--config', 'c'], Path('.'), None, 300)
        rows = []
        at = 1000
        for step in range(1, 101):
            at += 10
            rows.append(('train', at, step, {'loss': .1, 'seconds': 10}))
            if step == 60:
                at += 100
                rows.append(('val', at, step, dict(seconds_val=100)))
            if step in (40, 60, 80):
                at += 2
                rows.append(('save', at, step, {}))
        task = dict(probe.log_timing(rows, plan, at), plan=plan, target=300)
        watch.track(task, {}, at, 'boot')
        self.assertEqual(task['compute_eta_seconds'], 2000)
        self.assertEqual(task['remaining_validations'], 4)
        # 111,120,160,180,200,240,280,300, with no double count.
        self.assertEqual(task['remaining_saves'], 8)
        self.assertEqual(task['save_avg_seconds'], 2)
        self.assertEqual(task['wall_eta_seconds'], 2416)

    def test_evssm_schedule_and_two_end_validations(self):
        conf = ('train:\n  accum_iter: 8\nval:\n  val_freq: 80000\nlogger:\n'
                '  save_checkpoint_freq: 80000\n  recovery_every_updates: 200\n'
                '  recovery_first_update: 15\n')
        with patch.object(probe, 'read', side_effect=[conf, 'End of training. ... model.validation(']):
            plan = probe.schedule('train.py', ['basicsr/train.py', '-opt', 'c'], Path('.'), None, 800000)
        task = dict(plan=plan, step=235720, target=800000,
                    validation_avg_seconds=640, save_avg_seconds=.25)
        watch.forecast(task, 3000, 18.6/8)
        self.assertEqual(task['remaining_updates'], 70535)
        self.assertEqual(task['remaining_validations'], 9)
        self.assertEqual(task['remaining_saves'], 353)
        self.assertEqual(task['compute_eta_seconds'], round(70535*18.6))
        self.assertEqual(task['wall_eta_seconds'], task['compute_eta_seconds']+9*640+88)
        self.assertEqual(task['seconds_per_update'], 18.6)
        for done in (0, 1, 2):
            t = dict(plan=plan, step=800000, target=800000, validation_at_step=done,
                     validation_avg_seconds=640, save_last_step=800000)
            watch.forecast(t, 3000, None)
            self.assertEqual(t['wall_eta_seconds'], (2-done)*640)
            self.assertEqual(t['compute_eta_seconds'], 0)

    def test_sparse_nafnet_with_combined_save_and_interpolated_validation(self):
        plan = dict(kind='driver', val_every=625, combined=True)
        rows = [('train', 1000+i, i, {'loss': .1}) for i in range(100, 701, 100)]
        rows.insert(6, ('val', 1725, 625, {}))
        rows[-1] = ('train', 1800, 700, {'loss': .1})
        rows.extend(('train', 1100+i, i, {'loss': .1}) for i in range(800, 1201, 100))
        task = dict(probe.log_timing(rows, plan, 2300), plan=plan, target=2500)
        watch.track(task, {}, 2300, 'boot')
        self.assertEqual(task['validation_avg_seconds'], 100)
        self.assertEqual(task['compute_eta_seconds'], 1300)
        self.assertEqual(task['remaining_validations'], 3)
        self.assertEqual(task['remaining_saves'], 0)
        self.assertEqual(task['wall_eta_seconds'], 1600)

    def test_basic_log_recovery_time_and_validation(self):
        lines = [
            '2026-12-23 04:00:00,000 INFO: [epoch: 1, iter:  79,984, lr:(0)] l_pix: 0.1',
            '2026-12-23 04:00:18,000 INFO: [epoch: 1, iter:  79,992, lr:(0)] l_pix: 0.1',
            '2026-12-23 04:00:36,000 INFO: [epoch: 1, iter:  80,000, lr:(0)] l_pix: 0.1',
            '2026-12-23 04:00:36,000 INFO: Saving models and training states.',
            '2026-12-23 04:10:36,000 INFO: Validation VinValFixed, # l1: 0.1',
            '2026-12-23 04:10:54,250 INFO: [epoch: 1, iter:  80,008, lr:(0)] l_pix: 0.1',
        ]
        plan = dict(kind='basic', unit=8, val_every=80000, save_every=1600, estimate_save=True)
        t = probe.log_timing(probe._rows(lines), plan, 0)
        self.assertEqual(t['validation_avg_seconds'], 600)
        self.assertEqual(t['save_avg_seconds'], .25)
        self.assertEqual(t['rolling']['units'], 16)
        self.assertEqual(t['rolling']['seconds'], 36)

    def test_missing_history_does_not_report_false_wall_eta(self):
        t = dict(step=550, target=1000, plan=dict(kind='json', val_every=625))
        watch.forecast(t, 5000, 2)
        self.assertEqual(t['compute_eta_seconds'], 900)
        self.assertIsNone(t['wall_eta_seconds'])
        self.assertEqual(t['eta_incomplete'], ['validation'])

    def test_in_progress_and_completed_validation(self):
        base = dict(step=2500, target=5000, log_updated_at=1000, validation_avg_seconds=350,
                    save_avg_seconds=1, plan=dict(kind='json', val_every=2500, save_on_val=True))
        for now, done, overhead in [(1100, 0, 602), (1349, 0, 353), (1350, 1, 352)]:
            t = dict(base, validation_at_step=done, log_updated_at=1350 if done else 1000)
            watch.forecast(t, now, 15)
            self.assertEqual(t['compute_eta_seconds'], 37500)
            self.assertEqual(t['wall_eta_seconds'], 37500+overhead)

    def test_stale_log_gets_grace_only_for_pending_validation(self):
        now = 10000
        for step, completed, age, stale in [
            (444360, 0, 180, False), (444360, 0, 181, True), (444360, 0, 600, True),
            (480000, 0, 600, False), (480000, 0, 813, True), (480000, 1, 600, True),
            (800000, 1, 600, False), (800000, 2, 600, True),
        ]:
            with self.subTest(step=step, completed=completed, age=age):
                t = dict(step=step, target=800000, log_updated_at=now-age,
                         rolling=dict(start=now-age-1800, end=now-age, units=800, seconds=1800),
                         plan=dict(kind='basic', val_every=80000, final_val=True),
                         validation_avg_seconds=632.5726, validation_at_step=completed)
                if not completed:
                    t.update(validation_history_samples=5, validation_samples=5)
                watch.track(t, {}, now, 'boot')
                self.assertEqual(t.get('timing_stale', False), stale)
                self.assertEqual('wall_eta_seconds' in t, not stale)

    def test_stale_log_does_not_fall_back_to_poll_speed(self):
        stats = {}
        for i in range(21):
            task = dict(step=100 + min(i, 10), target=200, plan=dict(kind='json'),
                        log_updated_at=1000 + min(i, 10)*60)
            stats = watch.track(task, stats, 1000 + i*60, 'boot')
        self.assertTrue(task.get('timing_stale'))
        self.assertNotIn('wall_eta_seconds', task)

    def test_track_rollover_pause_and_long_window(self):
        plan = dict(kind='json')
        rows = [('train', 1000+i*10, i, {'loss': .1, 'seconds': 10}) for i in range(250)]
        t = dict(probe.log_timing(rows, plan, 3490), plan=plan, target=500)
        stats = watch.track(t, {}, 3490, 'boot')
        self.assertEqual(t['rolling_window_seconds'], 1800)
        self.assertEqual(t['compute_eta_seconds'], 2510)
        t = dict(probe.log_timing(rows, plan, 3510), stopped=True, plan=plan, target=500)
        watch.track(t, stats, 3510, 'boot')
        self.assertNotIn('wall_eta_seconds', t)
        rows.append(('reset', 3520, 99, {}))
        rows.append(('train', 3530, 100, {'loss': .1, 'seconds': 10}))
        t = dict(probe.log_timing(rows, plan, 3530), plan=plan, target=500)
        watch.track(t, stats, 3530, 'boot')
        self.assertNotIn('compute_eta_seconds', t)

    def test_json_log_parser_and_stage_transition(self):
        data = [dict(time='2026-12-23T00:00:00+0800', update=625, loss=.001, seconds=14),
                dict(time='2026-12-23T00:05:52+0800', update=625, val_l1=.1, seconds_val=352.1),
                dict(time='2026-12-23T00:05:53+0800', update=625, saved='u.pt')]
        plan = dict(kind='json', val_every=625, val_after=50000, save_every=100, save_on_val=True)
        t = probe.log_timing(probe._rows([json.dumps(r) for r in data]+['{"time":']), plan, 0)
        self.assertEqual(t['validation_avg_seconds'], 352.1)
        self.assertEqual(t['save_avg_seconds'], 1)
        normal = dict(plan=plan, step=50000, target=100000, save_last_step=50000)
        self.assertEqual(watch.scheduled_counts(normal)[:2], (80, 560))

    def test_failed_host(self):
        with patch.dict(watch.state, nodes={}):
            watch.update('offline', dict(error='timeout'))
            self.assertEqual(watch.state['nodes']['offline']['error'], 'timeout')
