import json
import tempfile
import unittest

import undo
from core import Store
from sessions import Sessions

RES = {'agent': {'recovery': 'logical', 'state': {}}}


class LedgerV2Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.s = Sessions(Store(self.temp.name))
        self.sid = self.s.create('T', RES)

    def tearDown(self):
        self.temp.cleanup()

    def test_revision_tracks_latest_event(self):
        first = self.s.revision(self.sid)
        self.s.record(self.sid, 'note', {})
        self.assertGreater(self.s.revision(self.sid), first)
        self.assertEqual(self.s.revision(self.sid), self.s.state(self.sid)['events'][-1]['seq'])

    def test_meta_roundtrip(self):
        self.s.effect(self.sid, 'k1', 'change', 'pending', 'Wrote a file', meta={
            'category': 'update', 'server': 'maritime', 'tool': 'write_file', 'args_redacted': {'path': '/data/a'},
            'args_hash': 'h1', 'resources': ['file:/data/a']})
        e = self.s.effects(self.sid)[0]
        self.assertEqual((e['category'], e['server'], e['args_redacted'], e['resources'], e['args_hash']),
                         ('update', 'maritime', {'path': '/data/a'}, ['file:/data/a'], 'h1'))
        self.assertIn('seq', e)

    def test_unknown_meta_is_refused_and_nothing_written(self):
        with self.assertRaisesRegex(ValueError, 'Unknown effect fields'):
            self.s.effect(self.sid, 'k1', 'change', 'pending', 'x', meta={'nope': 1})
        self.assertEqual(self.s.effects(self.sid), [])

    def test_get_effect_is_one_row_scoped_to_the_lineage(self):
        eid = self.s.effect(self.sid, 'k', 'change', 'pending', 'x', meta={'category': 'update', 'resources': ['r']})
        e = self.s.get_effect(self.sid, eid)
        self.assertEqual((e['id'], e['resources'], e['seq']), (eid, ['r'], self.s.effects(self.sid)[0]['seq']))
        self.assertIsNone(self.s.get_effect(self.sid, 'nope'))
        other = self.s.create('Other', RES)
        self.assertIsNone(self.s.get_effect(other, eid))

    def test_policy_effects_returns_only_what_can_affect_a_decision(self):
        def add(key, status, **meta):
            return self.s.effect(self.sid, key, 'change', status, key, meta=meta)
        keep = [add('open', 'pending', category='update', args_hash='a'),
                add('held', 'held', category='update', args_hash='b'),
                add('wait', 'awaiting_approval', category='update', args_hash='c'),
                add('same', 'completed', category='update', args_hash='H'),
                add('sent', 'completed', category='send', args_hash='d'),
                add('paid', 'completed', category='financial', args_hash='e'),
                add('gone', 'completed', category='delete', args_hash='f'),
                add('twin', 'completed', category='update', args_hash='g', server='S', tool='T')]
        add('noise1', 'completed', category='update', args_hash='x1', server='S', tool='other')
        add('noise2', 'not_completed', category='read', args_hash='x2')
        got = self.s.policy_effects(self.sid, 'H', 'S', 'T')
        self.assertEqual([e['id'] for e in got], keep)

    def test_complete_is_one_transaction_with_a_reconciled_event(self):
        eid = self.s.effect(self.sid, 'k', 'change', 'pending', 'x')
        self.s.complete(self.sid, eid, 'Reported by the tool', {'id': 'n1'})
        e = self.s.get_effect(self.sid, eid)
        self.assertEqual((e['status'], e['response']), ('completed', {'id': 'n1'}))
        events = [x for x in self.s.state(self.sid)['events'] if x['kind'] == 'reconciled']
        self.assertEqual(len(events), 1)
        self.assertEqual(json.loads(events[0]['detail']), {'id': eid, 'status': 'completed', 'evidence': 'Reported by the tool'})
        with self.assertRaises(ValueError):
            self.s.complete(self.sid, eid, 'again')
        other = self.s.effect(self.sid, 'k2', 'change', 'pending', 'y')
        self.s.reconcile(self.sid, other, 'completed', 'Reported by the tool')
        self.assertEqual(self.s.get_effect(self.sid, other)['status'], 'completed')
        last = [x for x in self.s.state(self.sid)['events'] if x['kind'] == 'reconciled'][-1]
        self.assertEqual(json.loads(last['detail']).keys(), json.loads(events[0]['detail']).keys())
        third = self.s.effect(self.sid, 'k3', 'change', 'pending', 'z')
        with self.assertRaises(ValueError):
            self.s.complete(self.sid, third, '  ')
        self.assertEqual(self.s.get_effect(self.sid, third)['status'], 'pending')

    def test_transition_checks_current_status(self):
        eid = self.s.effect(self.sid, 'k', 'message', 'held', 'Send')
        self.s.transition(self.sid, eid, ('held',), 'pending', 'released', {})
        self.assertEqual(self.s.effects(self.sid)[0]['status'], 'pending')
        with self.assertRaisesRegex(ValueError, 'not held'):
            self.s.transition(self.sid, eid, ('held',), 'not_completed', 'cancelled', {})

    def test_awaiting_approval_does_not_block_rewind_but_held_does(self):
        cp = self.s.checkpoint(self.sid, 'start')
        self.s.effect(self.sid, 'a', 'payment', 'awaiting_approval', 'Pay')
        self.assertFalse(self.s.preview(self.sid, cp)['blocked'])
        self.s.effect(self.sid, 'b', 'message', 'held', 'Send')
        self.assertTrue(self.s.preview(self.sid, cp)['blocked'])

    def test_cancel_held_marks_not_completed(self):
        self.s.effect(self.sid, 'b', 'message', 'held', 'Send')
        self.assertEqual(self.s.cancel_held('Cancelled: Time Machine restarted during hold'), 1)
        self.assertEqual(self.s.effects(self.sid)[0]['status'], 'not_completed')
        self.assertEqual(self.s.state(self.sid)['events'][-1]['kind'], 'cancelled')

    def test_sessions_can_share_a_lineage(self):
        a = self.s.create('A', RES, lineage='agent-1:conv-9')
        self.s.effect(a, 'k', 'message', 'completed', 'Sent')
        b = self.s.create('B', RES, lineage='agent-1:conv-9')
        self.assertEqual([e['operation_key'] for e in self.s.effects(b)], ['k'])

    def test_annotate_only_allowed_fields(self):
        eid = self.s.effect(self.sid, 'k', 'change', 'pending', 'x')
        self.s.annotate(self.sid, eid, outcome='Confirmed restored', response={'id': 'x'})
        e = self.s.effects(self.sid)[0]
        self.assertEqual((e['outcome'], e['response']), ('Confirmed restored', {'id': 'x'}))
        with self.assertRaises(ValueError):
            self.s.annotate(self.sid, eid, status='undone')

    def test_held_and_waiting_are_left_out_of_dependencies(self):
        self.s.effect(self.sid, 'a', 'change', 'held', 'x', meta={'resources': ['r']})
        self.s.effect(self.sid, 'b', 'change', 'awaiting_approval', 'y', meta={'resources': ['r']})
        effects = self.s.effects(self.sid)
        self.assertEqual(undo.classify(effects[0]), 'unresolved')
        self.assertEqual(undo.edges(effects), [])


if __name__ == '__main__':
    unittest.main()
