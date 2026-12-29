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

    def test_temperature_recovery_needs_a_reading_from_the_same_gpu(self):
        host='Server5090'
        with patch.dict(watch.state,nodes={},manual_off={}),patch.object(watch,'event') as notify:
            def sample(cards):
                watch.update(host,dict(boot='b',tasks=[],gpus=[
                    [idx,'gpu',temp,98] for idx,temp in cards]))
                return watch.state['nodes'][host]['alerts']
            self.assertIn('hot0',sample([('0',89)]))
            for cards in ([],[('1',60)],[('0',None)]):
                self.assertIn('温度暂不可用',sample(cards)['hot0'])
                self.assertEqual(notify.call_count,1)
            self.assertNotIn('hot0',sample([('0',84)]))
            self.assertEqual(notify.call_count,2)
            self.assertIn('已解除 · GPU 0 已降至 84°C',notify.call_args.args[0])

    def test_manual_off_does_not_clear_hot_gpu(self):
        host='Server5090'
        with patch.dict(watch.state,nodes={},manual_off={}),patch.object(watch,'event') as notify:
            watch.update(host,dict(boot='b',tasks=[],gpus=[['0','gpu',89,98]]))
            watch.state['manual_off'][host]={'at':1000}
            watch.update(host,dict(error='连接超时',seen=1060))
            self.assertIn('hot0',watch.state['nodes'][host]['alerts'])
            self.assertEqual(notify.call_count,1)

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

    def test_outage_reminder_and_recovery_gap_summary(self):
        host='ServerPro4000'
        online=lambda ts: dict(seen=ts,boot='b',tasks=[],disk=5,ram=40,gpus=[['0','g',40,50]])
        with patch.dict(watch.state,nodes={},manual_off={},events=[],pending=[]), patch.object(watch,'event') as notify:
            watch.update(host,online(1000))
            watch.update(host,dict(error='连接超时',seen=1060))
            watch.update(host,dict(error='连接超时',seen=1120))
            self.assertEqual(notify.call_count,1)
            self.assertIn('监控连接中断',notify.call_args.args[0])
            # Before 1h: no reminder
            watch.update(host,dict(error='连接超时',seen=1120+1800))
            self.assertEqual(notify.call_count,1)
            # After 1h: continuous outage reminder
            watch.update(host,dict(error='连接超时',seen=1120+3600))
            self.assertEqual(notify.call_count,2)
            self.assertIn('监控持续断联',notify.call_args.args[0])
            # Recovery emits gap summary
            watch.update(host,online(1120+3600+600))
            self.assertEqual(notify.call_count,3)
            self.assertIn('缺测约',notify.call_args.args[0])
            self.assertIsNone(watch.state['nodes'][host]['outage_since'])
        grouped=watch.compact_alerts([
            '12-28 03:00 A 监控持续断联（已中断 1时18分）',
            '12-28 03:00 B 监控持续断联（已中断 1时18分）',
        ])
        self.assertEqual(grouped,'监控持续断联 · A、B（已中断 1时18分）')
        rec=watch.compact_alerts([
            '12-28 11:00 A 已解除 · 监控连接中断（缺测约 9时18分，12-28 01:42–11:00）',
            '12-28 11:00 B 已解除 · 监控连接中断（缺测约 9时18分，12-28 01:42–11:00）',
        ])
        self.assertIn('监控连接恢复 · A、B（缺测约 9时18分',rec)

    def test_manual_off_suppresses_alerts_and_auto_clears_online(self):
        from controller import mobile, reports
        host='Server5090DV2-5060ti'
        with patch.dict(watch.state,nodes={},manual_off={host:{'at':1000,'reason':'人工关机'}},events=[],pending=[]), patch.object(watch,'event') as notify:
            watch.update(host,dict(error='连接超时',seen=1060))
            watch.update(host,dict(error='连接超时',seen=1120))
            node=watch.state['nodes'][host]
            self.assertTrue(node['manual_off'])
            self.assertEqual(node['alerts'],{})
            notify.assert_not_called()
            snap=watch.snapshot_nodes({host:node},5000)[host]
            self.assertFalse(snap['stale'])
            self.assertEqual(snap['error'],'人工关机')
            self.assertFalse(reports.matches({'cond':'offline'},snap))
            self.assertFalse(reports.matches({'cond':'alert'},snap))
            self.assertTrue(reports.matches({'cond':'all'},snap))
            self.assertIn('人工关机',reports.row(host,snap))
            self.assertIn('人工关机',mobile.card(host,snap))
            # Auto-clear when host comes back online
            watch.update(host,dict(seen=5100,boot='b',tasks=[],disk=5,ram=40,gpus=[['0','g',40,0]]))
            self.assertNotIn(host,watch.state['manual_off'])
            self.assertFalse(watch.state['nodes'][host]['manual_off'])
            self.assertIn('自动解除人工关机',notify.call_args.args[0])

    def test_fan_service_failure_alert_and_probe_filtering(self):
        host='Server5090DV2-ECC-2'
        sample_ok=lambda ts: dict(seen=ts,boot='b',tasks=[],disk=5,ram=40,gpus=[['0','g',60,99]],
                                  fan_services=[{'unit':'ecc2-fans-all60.service','state':'active','expected':True}])
        sample_bad=lambda ts: dict(seen=ts,boot='b',tasks=[],disk=5,ram=40,gpus=[['0','g',80,99]],
                                   fan_services=[{'unit':'ecc2-fans-all60.service','state':'inactive','expected':True}])
        with patch.dict(watch.state,nodes={},manual_off={},events=[],pending=[]), patch.object(watch,'event') as notify:
            watch.update(host,sample_ok(1000))
            watch.update(host,sample_bad(1060))
            self.assertEqual(watch.state['nodes'][host]['alerts'],{})
            watch.update(host,sample_bad(1120))
            self.assertIn('fan:ecc2-fans-all60.service',watch.state['nodes'][host]['alerts'])
            self.assertEqual(notify.call_count,1)
            self.assertIn('风扇服务失效',notify.call_args.args[0])
            watch.update(host,sample_ok(1180))
            self.assertEqual(watch.state['nodes'][host]['alerts'],{})
            self.assertEqual(notify.call_count,2)
            self.assertIn('已解除',notify.call_args.args[0])
        with patch.object(probe.subprocess,'check_output',side_effect=[
            '  nvidia-fan-threshold.service loaded active running NVIDIA\n  ubuntu-fan.service loaded active exited Net\n',
            'nvidia-fan-threshold.service enabled enabled\ngpu-fan.service disabled enabled\nubuntu-fan.service enabled enabled\n',
        ]), patch.object(Path,'glob',return_value=[]):
            svcs=probe.fan_services()
            self.assertEqual(svcs,[{'unit':'nvidia-fan-threshold.service','state':'active','expected':True}])

    def test_delivery_log_records_and_caps(self):
        with patch.dict(watch.state,delivery_log=[]):
            for i in range(55):
                watch.record_delivery('alert',2,f'msg {i}\nline2','' if i%2==0 else 'err')
            self.assertEqual(len(watch.state['delivery_log']),50)
            self.assertEqual(watch.state['delivery_log'][0]['preview'],'msg 54')
            self.assertTrue(watch.state['delivery_log'][0]['ok'])
            self.assertFalse(watch.state['delivery_log'][1]['ok'])

    def test_disk_details_and_mobile_render(self):
        from controller import mobile
        lsblk_out='sda sata 1 ST3000NM0033-9ZM178\nnvme0n1 nvme 0 STELLAR LN2000 NVMe SSD 1TB\n'
        df_out=('Filesystem Type 1B-blocks Used Available Use% Mounted on\n'
                '/dev/nvme0n1p2 ext4 1005867986944 86934654976 867762561024 10% /\n'
                '/dev/nvme0n1p1 vfat 1124999168 6438912 1118560256 1% /boot/efi\n'
                '/dev/sda1 exfat 3000578867200 8388608 3000570478592 1% /mnt/data\n')
        with patch.object(probe.subprocess,'check_output',side_effect=[lsblk_out,df_out]):
            disks=probe.disk_details()
        self.assertEqual([d['mount'] for d in disks],['/','/mnt/data'])
        self.assertEqual(disks[0]['kind'],'NVMe')
        self.assertEqual(disks[1]['kind'],'HDD')
        self.assertEqual(disks[1]['fstype'],'exfat')
        html=mobile.card('ServerPro4500',{'seen':1000,'tasks':[],'gpus':[],'disks':disks})
        self.assertIn('/mnt/data (HDD)',html)
        self.assertIn('可用 2.73 TiB',html)
