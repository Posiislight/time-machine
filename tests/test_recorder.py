import tempfile
import unittest

from core import Store
from sessions import Sessions
from recorder import Recorder
from fakes import FakeProbe

PROBE = {'source': 'store', 'target': {}}


class RecorderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.engine = Sessions(Store(self.temp.name))
        self.sid = self.engine.create('Recorder', {'agent': {'recovery': 'logical', 'state': {}}})

    def tearDown(self):
        self.temp.cleanup()

    def test_settle_stores_before_after_and_completes_with_service_evidence(self):
        p = FakeProbe(world={'store:cart:item:paper:qty': 10})
        r = Recorder(self.engine, {'store': p}, sleep=lambda s: None)
        eid = r.begin(self.sid, 'qty', 'change', 'Set paper to 100', probe=PROBE)
        p.world['store:cart:item:paper:qty'] = 100
        e = r.settle(self.sid, eid)
        self.assertEqual((e['status'], e['before'], e['after']), ('completed', {'store:cart:item:paper:qty': 10}, {'store:cart:item:paper:qty': 100}))
        self.assertEqual(e['inverse'], 'restore')
        self.assertIn('Confirmed by Northwind Supply', self.engine.state(self.sid)['events'][-1]['detail'])

    def test_a_save_that_lands_in_parts_is_recorded_whole(self):
        p = FakeProbe(world={'store:title': 'Grinder', 'store:price': '129.00'})
        later = [{'store:title': 'Black Friday: Grinder'}, {'store:price': '90.30'}]   # one part per look
        r = Recorder(self.engine, {'store': p}, sleep=lambda s: p.world.update(later.pop(0) if later else {}))
        eid = r.begin(self.sid, 'save', 'change', 'Save', probe=PROBE)
        p.world.update(later.pop(0))
        self.assertEqual(set(r.settle(self.sid, eid)['changed']), {'store:title', 'store:price'})

    def test_no_change_after_three_reads_is_unknown(self):
        p = FakeProbe(world={'store:a': 1})
        r = Recorder(self.engine, {'store': p}, sleep=lambda s: None)
        eid = r.begin(self.sid, 'k', 'change', 'x', probe=PROBE)
        self.assertEqual(r.settle(self.sid, eid)['status'], 'unknown')
        self.assertEqual(p.reads, 4)  # 1 before + 3 settle reads

    def test_appended_keys_become_an_irreversible_child(self):
        p = FakeProbe(world={'store:cart:address': 'HQ'}, roles={'store:outbox:': 'append_only'})
        r = Recorder(self.engine, {'store': p}, sleep=lambda s: None)
        eid = r.begin(self.sid, 'addr', 'change', 'Address to Warehouse B', probe=PROBE)
        p.world.update({'store:cart:address': 'Warehouse B', 'store:outbox:1': 'Address changed'})
        r.settle(self.sid, eid)
        effects = {e['operation_key']: e for e in self.engine.state(self.sid)['effects']}
        self.assertEqual(effects['addr']['changed'], {'store:cart:address': 'state'})
        child = effects['addr:appended']
        self.assertEqual((child['kind'], child['status'], child['depends_on'], child['inverse']), ('message', 'completed', ['addr'], None))

    def test_message_effect_keeps_its_appended_keys(self):
        p = FakeProbe(source='gmail', world={}, roles={'gmail:': 'append_only'})
        r = Recorder(self.engine, {'gmail': p}, sleep=lambda s: None)
        eid = r.begin(self.sid, 'send', 'message', 'Sent 2 follow-ups', probe={'source': 'gmail', 'target': {}})
        p.world['gmail:msg:1:labels'] = ['SENT']
        self.assertEqual(r.settle(self.sid, eid)['status'], 'completed')
        self.assertEqual(len(self.engine.state(self.sid)['effects']), 1)

    def test_before_read_failure_dispatches_nothing(self):
        r = Recorder(self.engine, {'store': FakeProbe(fail_reads=1)}, sleep=lambda s: None)
        with self.assertRaises(OSError):
            r.begin(self.sid, 'k', 'change', 'x', probe=PROBE)
        self.assertEqual(self.engine.state(self.sid)['effects'], [])

    def test_settle_read_failure_leaves_pending(self):
        p = FakeProbe(world={'store:a': 1})
        r = Recorder(self.engine, {'store': p}, sleep=lambda s: None)
        eid = r.begin(self.sid, 'k', 'change', 'x', probe=PROBE)
        p.fail_reads = 3   # every look fails: one failed read alone is retried
        with self.assertRaises(OSError): r.settle(self.sid, eid)
        self.assertEqual(self.engine.state(self.sid)['effects'][0]['status'], 'pending')
        self.assertIn('settle_failed', [e['kind'] for e in self.engine.state(self.sid)['events']])

    def test_conditional_reversibility_marks_inverse(self):
        p = FakeProbe(world={'store:a': 1}, conditional=True)
        r = Recorder(self.engine, {'store': p}, sleep=lambda s: None)
        eid = r.begin(self.sid, 'k', 'change', 'x', probe=PROBE)
        p.world['store:a'] = 2
        self.assertEqual(r.settle(self.sid, eid)['inverse'], 'restore_conditional')

    def test_unknown_source_raises_before_writing(self):
        r = Recorder(self.engine, {}, sleep=lambda s: None)
        with self.assertRaisesRegex(ValueError, 'No probe adapter for store'):
            r.begin(self.sid, 'k', 'change', 'x', probe=PROBE)
        self.assertEqual(self.engine.state(self.sid)['effects'], [])

    def test_settle_without_probe_is_refused(self):
        r = Recorder(self.engine, {}, sleep=lambda s: None)
        r.begin(self.sid, 'k', 'change', 'x', undo={'computer': 'c', 'actions': []})
        effect = self.engine.state(self.sid)['effects'][0]
        self.assertEqual(effect['inverse'], 'recipe')
        with self.assertRaisesRegex(ValueError, 'no probe'):
            r.settle(self.sid, effect['id'])


if __name__ == '__main__':
    unittest.main()
