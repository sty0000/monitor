import json
import unittest
from unittest.mock import Mock, patch

from controller import watch


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        for context in (
            patch.dict(watch.state, pending=[], outbox=[], events=[], delivery_log=[],
                       delivery='', plans=[], reportStatus='', error=''),
            patch.object(watch, 'enabled', return_value=True),
            patch.object(watch, 'KEY', read_bytes=Mock(return_value=b'encrypted')),
            patch.object(watch, 'save'),
            patch.object(watch.threading, 'Thread'),
            patch.dict('sys.modules', win32crypt=Mock(
                CryptUnprotectData=Mock(return_value=('', b'test')))),
        ):
            context.start()
            self.addCleanup(context.stop)
        connection = patch.object(watch.http.client, 'HTTPSConnection')
        self.client = connection.start()
        self.addCleanup(connection.stop)
        self.wire = self.client.return_value
        self.wire.getresponse.return_value.status = 200
        self.wire.getresponse.return_value.read.return_value = b'{"errcode":0}'

    def poll_once(self):
        with patch.object(watch, 'stop') as stop:
            stop.wait.return_value = False
            stop.is_set.side_effect = [False, True]
            watch.poll()
        self.assertEqual(watch.state['error'], '')

    def received(self):
        messages = []
        for call in self.wire.request.call_args_list:
            content = json.loads(call.args[2])['text']['content']
            self.assertLessEqual(len(content.encode('utf-8')), 1980)
            self.assertTrue(content.startswith('集群监控\n'))
            messages.append(content.removeprefix('集群监控\n'))
        return messages

    def test_retry_starts_at_failed_page(self):
        lines = [f'12-29 10:00 A 任务出现 {i} ' + '测'*155 + '🚀' for i in range(5)]
        watch.state['pending'] = lines.copy()
        self.wire.getresponse.return_value.read.side_effect = [
            b'{"errcode":0}', b'{"errcode":1}', b'{"errcode":0}']
        self.poll_once()
        self.assertEqual(self.received(), ['\n'.join(lines[:3]), '\n'.join(lines[3:])])
        self.assertEqual(watch.state['pending'], lines[3:])
        self.assertEqual([(entry['ok'],entry['count']) for entry in watch.state['delivery_log']],
                         [(False,2),(True,3)])
        self.poll_once()
        self.assertEqual(self.received()[2:], ['\n'.join(lines[3:])])
        self.assertEqual(watch.state['pending'], [])

    def test_oversized_single_preserves_host_and_conclusion(self):
        line = '12-29 10:00 A ' + '测🚀'*500 + ' 日志步数 20 分钟未更新'
        watch.state['pending'] = [line, '下一条']
        self.poll_once()
        shortened, following = self.received()
        self.assertTrue(shortened.startswith('12-29 10:00 A '))
        self.assertTrue(shortened.endswith(' 日志步数 20 分钟未更新'))
        self.assertIn('省略', shortened)
        self.assertNotIn('\ufffd', shortened)
        self.assertEqual(following, '下一条')
        self.assertFalse(watch.state['pending'])

    def test_exact_budget_includes_heading(self):
        line = 'a' * (1980 - len('集群监控\n'.encode()))
        watch.state['pending'] = [line, 'B']
        self.poll_once()
        self.assertEqual(self.received(), [line, 'B'])

    def test_failure_keeps_failed_and_unsent_pages(self):
        lines = [c*1500 for c in 'ABC']
        watch.state['pending'] = lines.copy()
        self.wire.getresponse.return_value.read.side_effect = [
            b'{"errcode":0}', TimeoutError()]
        self.poll_once()
        self.assertEqual(self.received(), lines[:2])
        self.assertEqual(watch.state['pending'], lines[1:])

    def test_link_compaction_retains_raw_count(self):
        hosts = [f'H{i}' for i in range(10)]
        watch.state['pending'] = [
            f'12-29 10:00 {h} 监控连接中断，请检查映射或主机' for h in hosts] + ['B']
        self.poll_once()
        self.assertEqual(self.received(), ['监控连接中断 · ' + '、'.join(hosts)])
        self.assertEqual(watch.state['delivery_log'][0]['count'], 10)
        self.assertEqual(watch.state['pending'], ['B'])

    def test_append_during_send_survives_ack(self):
        watch.state['pending'] = ['A']
        self.wire.request.side_effect = lambda *args: watch.event('追加')
        self.poll_once()
        self.assertEqual(len(watch.state['pending']), 1)
        self.assertTrue(watch.state['pending'][0].endswith('追加'))

    def test_replaced_queue_and_rotated_key_do_not_ack_or_continue(self):
        lines = ['A'*1500, 'B'*1500]
        for replacement in (True, False):
            with self.subTest(replacement=replacement):
                self.wire.request.reset_mock()
                watch.state['pending'] = lines.copy()
                def change(*args):
                    if replacement:
                        watch.state['pending'] = lines.copy()
                    else:
                        watch.KEY.read_bytes.return_value = b'changed'
                self.wire.request.side_effect = change
                self.poll_once()
                self.assertEqual(watch.state['pending'], lines)
                self.assertEqual(self.received(), lines[:1])
                self.assertFalse(watch.state['delivery_log'])

    def test_full_queue_during_send_records_overflow_without_shifting_ack(self):
        lines = [str(i) for i in range(80)]
        watch.state['pending'] = lines.copy()
        self.wire.request.side_effect = lambda *args: watch.event('追加')
        with self.assertLogs(level='WARNING'):
            self.poll_once()
        self.assertEqual(watch.state['pending'], lines[5:])
        self.assertIn('队列已满',watch.state['events'][0])
        self.assertIn('追加',watch.state['events'][0])
        self.assertFalse(watch.state['delivery_log'][1]['ok'])

    def test_push_rejects_unpaged_oversize_before_network(self):
        self.assertTrue(watch.push('test','测'*700))
        self.client.assert_not_called()

    def test_report_pages_keep_order_and_failure_is_retryable(self):
        watch.state['outbox'] = ['正常报告', '大'*700, '后续报告']
        self.wire.getresponse.return_value.read.side_effect = [
            b'{"errcode":0}', b'{"errcode":1}']
        self.poll_once()
        first, second = self.received()
        self.assertEqual(first, '正常报告')
        self.assertIn('省略', second)
        self.assertEqual(watch.state['outbox'], ['大'*700, '后续报告'])
        self.assertIn('错误', watch.state['reportStatus'])
        self.assertEqual(watch.state['delivery_log'][0]['kind'], 'report')

    def test_report_overflow_is_recorded(self):
        watch.state['outbox'] = [str(i) for i in range(38)]
        with self.assertLogs(level='WARNING'):
            self.poll_once()
        self.assertEqual(self.received(), [str(i) for i in range(2,8)])
        self.assertIn('最早 2 页未发送', watch.state['events'][0])
        self.assertFalse(watch.state['delivery_log'][-1]['ok'])
        self.assertEqual(watch.state['delivery_log'][-1]['count'], 2)
