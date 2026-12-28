import unittest
from pathlib import Path
from unittest.mock import patch
from concurrent.futures import Future
from monitor import task_probe as probe
from controller import watch


class SamplingTests(unittest.TestCase):
    def test_inactive_lap15_cannot_label_training_or_idle(self):
        root=Path.home()/'lap15_1225'
        with patch.object(Path, 'readlink', return_value=root), patch.object(probe,'read') as read:
            active=set()
            for args in (['python','driver.py','--config','l0425_s42.json'],
                         ['python','worker.py','nih','0','smoke'],
                         ['python','/other/report.py','nih']):
                item=probe.lap15_activity(Path('proc'),args,Path(args[1]).name,root)
                if item:
                    active.add(item)
            self.assertEqual(probe.evaluation_status(active),'')
            read.assert_not_called()

    def test_active_lap15_follows_worker_then_cpu_summary(self):
        root=Path.home()/'lap15_1225'
        def activity(script,*args):
            return probe.lap15_activity(Path('proc'),['python3','-Bu',script,*args],script,root)
        with patch.object(Path,'readlink',return_value=root):
            parent=activity('finish.py','nih')
            self.assertEqual(probe.evaluation_status({parent,activity('worker.py','nih','1')}),'NIH 推理中')
            self.assertEqual(probe.evaluation_status({activity('launch.py','vin')}),'Vin 推理中')
            self.assertEqual(probe.evaluation_status({parent,activity('report.py','nih')}),'NIH 汇总中')
            self.assertEqual(probe.evaluation_status({parent,activity('combine.py')}),'NIH 汇总中')
        with patch.object(Path,'readlink',return_value=root.parent):
            self.assertIsNone(activity('worker.py','nih','1'))

    def test_dv2_temperature_recovery(self):
        host='Server5090DV2'
        with patch.dict(watch.state,nodes={}),patch.object(watch,'event') as notify:
            for i,t in enumerate([85,84,87,82,81,83,82,82,None,82,82,'lost',82,82,81]):
                v=dict(error='timeout') if t=='lost' else dict(
                    seen=1000+i*60,boot='b',tasks=[],disk=5,ram=40,
                    gpus=[['0','gpu',t,98],['1','gpu',70,99]])
                watch.update(host,v)
                self.assertEqual('hot0' in watch.state['nodes'][host]['alerts'],i<14)
            self.assertEqual(notify.call_count,2)
            self.assertIn('已降至 81°C',notify.call_args.args[0])

    def test_slow_host_does_not_delay_other_results(self):
        a,b,c=Future(),Future(),Future()
        s=watch.Sampler(['A','B','C'])
        with patch.object(watch,'dispatch',side_effect=[a,b,c]):
            s.tick(0)
            s.tick(.5)
            self.assertEqual(len(s.running),1)
            s.tick(1)
            s.tick(2)
            self.assertEqual(len(s.running),2)
            b.set_result({'seen':3})
            self.assertEqual(s.tick(3),{'B':{'seen':3}})
            self.assertIn('C',s.running)
            self.assertIn('error',s.tick(30)['A'])
            a.set_result({'seen':31})
            self.assertNotIn('A',s.tick(31))

    def test_retry_cap_and_refresh_debounce(self):
        s=watch.Sampler(['A'])
        f=Future()
        f.set_result({'error':'timeout'})
        with patch.object(watch,'dispatch',return_value=f) as launch:
            for start,delay in [(0,60),(60,120),(180,180),(360,180)]:
                s.tick(start)
                s.tick(start+1,True)
                self.assertEqual(s.due['A'],start+delay)
            self.assertEqual(launch.call_count,4)

    def test_stale_view_and_grouping(self):
        n={'A':{'seen':1},'B':{'seen':100}}
        snapshot=watch.snapshot_nodes(n,182)
        self.assertTrue(snapshot['A']['stale'])
        self.assertNotIn('error',n['A'])
        self.assertNotIn('error',snapshot['B'])
        msg=watch.compact_alerts(['12-25 18:25 '+h+' 监控连接中断，请检查映射或主机' for h in n])
        self.assertEqual(msg,'监控连接中断 · A、B')
