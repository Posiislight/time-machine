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
