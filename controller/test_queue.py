"""Queue contracts using in-memory fixtures, with no SSH or GPU calls."""
import json
from html import unescape
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from controller import mobile
from monitor import task_probe as probe


class QueueMetadata(TestCase):
    def setUp(self):
        self.root = Path("test-root")
        self.tags = ["l0450_s42", "l0600_s48", "l0000_s73"]
        self.manifest = dict(hostname="ecc", guidance="zero", jobs=self.tags)
        self.files = {}
        for tag in self.tags:
            self.files[self.root/"configs"/(tag+".json")] = dict(
                run_name="zero_"+tag, guidance="zero", execution=dict(
                    accumulation_steps=4, micro_iterations=400000, updates=100000,
                    val_interval_micro_iterations=2500))
        self.marks = set()

    def sample(self, hostname='ECC', launcher=True, follower=False):
        self.files[self.root/"queue.json"] = self.manifest
        with patch.object(probe, "read", lambda p: json.dumps(self.files.get(p))), \
                patch.object(Path, "is_file", lambda p: p in self.files or p in self.marks), \
                patch.object(Path, "glob", lambda p, pattern: [
                    m for m in self.marks if m.parent.parent == p and m.match(pattern)]):
            return probe.zero15_queue(self.root, hostname, launcher, follower)

    def test_handoff(self):
        tag = 'l0425_s73'
        receipt = {'from': 'pro4000', 'to': 'pro4500', 'tag': tag}
        cfg = self.root/'configs'/(tag+'.json')
        self.files[cfg] = dict(self.files[self.root/'configs'/(self.tags[-1]+'.json')], run_name='zero_'+tag)
        self.manifest.update(hostname='pro4000', jobs=self.tags[:2]+[tag])
        self.files[self.root/'train'/tag/'assigned.json'] = receipt
        origin = self.sample('pro4000')
        self.assertEqual([j['tag'] for j in origin['jobs']], self.tags[:2])
        self.manifest.update(hostname='pro4500', jobs=self.tags)
        self.files[self.root/'assigned_0425.json'] = receipt
        self.assertFalse(self.sample('pro4500')['launcher'])
        target = self.sample('pro4500', follower=True)
        self.assertTrue(target['launcher'])
        self.assertEqual([j['tag'] for j in target['jobs']], self.tags+[tag])
        self.assertFalse(target['jobs'][-1]['done'])
        self.assertFalse(self.sample('pro4500', launcher=False, follower=True)['launcher'])
        self.marks.update(self.root/'train'/t/'success' for t in self.tags)
        self.assertTrue(self.sample('pro4500', launcher=False, follower=True)['launcher'])

    def test_formal_and_recovered_receipts_only(self):
        self.marks.update([self.root/"train"/self.tags[0]/"recovery_20261226_003612"/"success",
                           self.root/"train"/self.tags[1]/"success",
                           self.root/"smoke"/self.tags[2]/"success",
                           self.root/"train"/self.tags[2]/"stdout.log"])
        q = self.sample()
        self.assertEqual([j['tag'] for j in q['jobs']], self.tags)
        self.assertEqual([j['done'] for j in q['jobs']], [True, True, False])
        self.assertEqual(q['jobs'][2]['validations'], 160)
        self.assertEqual(q['jobs'][2]['updates'], 100000)

    def test_single_transfer_requires_explicit_manifest(self):
        self.manifest.update(hostname='pro4000', jobs=self.tags[:1])
        self.assertEqual(self.sample('pro4000'), {'error': True})
        self.manifest.update(transfer='ServerPro4000-2')
        q = self.sample('pro4000')
        self.assertTrue(q['launcher'])
        self.assertEqual([j['tag'] for j in q['jobs']], self.tags[:1])
        self.assertEqual(q['jobs'][0]['validations'], 160)

    def test_missing_and_invalid_manifests(self):
        with patch.object(Path, "is_file", return_value=False):
            self.assertIsNone(probe.zero15_queue(self.root, 'ecc', True))
        for tags in [self.tags[:2], [self.tags[0]]*3, ['../other', *self.tags[1:]]]:
            self.manifest['jobs'] = tags
            self.assertEqual(self.sample(), {'error': True})
        self.manifest.update(jobs=self.tags, hostname='other-host')
        self.assertEqual(self.sample(), {'error': True})

    def test_wrong_interval_or_unreadable_config(self):
        self.files[self.root/"configs"/(self.tags[0]+".json")]['execution']['accumulation_steps'] = 0
        self.assertEqual(self.sample(), {'error': True})
        self.files.clear()
        self.assertEqual(self.sample(), {'error': True})

    def test_phone_projection_drops_non_display_data(self):
        q = self.sample()
        q['path'] = '/private'
        q['jobs'][0]['secret'] = 'private'
        node = dict(seen=1, queue=q, tasks=[dict(queue_tag=self.tags[0], pids=['private'],
                                                name='private', eta_incomplete=['validation'])])
        payload = mobile.phone_queues([('host"><script>', node)])
        self.assertNotIn('private', payload)
        self.assertNotIn('<script>', payload)
        projected = json.loads(unescape(payload))[0]
        self.assertTrue(projected['tasks'][0]['eta_incomplete'])
        self.assertEqual(projected['queue']['jobs'][1]['validations'], 160)
