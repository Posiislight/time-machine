import json
import tempfile
import unittest

from compensations import Compensations
from core import Store
from sessions import Sessions


class CompensationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(self.tmp.name)
        self.sessions = Sessions(self.store)
        self.comp = Compensations(self.store, self.sessions)
        self.sid = self.sessions.create('x', {'agent': {'recovery': 'logical', 'state': {}}})
        self.eid = self.sessions.effect(self.sid, 'k', 'message', 'completed', 'Sent email')

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def proposed(self):
        return self.comp.propose(self.sid, self.eid, 'Send a correction email', 'Recipient informed')

    def test_happy_path(self):
        cid = self.proposed()
        self.assertEqual(self.comp.get(cid)['status'], 'proposed')
        self.comp.approve(cid, 'Dana', 'approve')
        self.assertEqual(self.comp.get(cid)['status'], 'approved')
        self.assertEqual(self.comp.execute(cid), 'Send a correction email')
        self.assertEqual(self.comp.get(cid)['status'], 'executed')
        kinds = [e['kind'] for e in self.sessions.state(self.sid)['events']]
        self.assertIn('compensation_executed', kinds)
        self.comp.verify(cid, 'verified')
        self.assertEqual(self.comp.get(cid)['status'], 'verified')
        self.assertEqual([c['id'] for c in self.comp.for_effect(self.sid, self.eid)], [cid])

    def test_execute_before_approve_raises(self):
        cid = self.proposed()
        with self.assertRaises(ValueError):
            self.comp.execute(cid)

    def test_decline_blocks_execute(self):
        cid = self.proposed()
        self.comp.approve(cid, 'Dana', 'decline')
        self.assertEqual(self.comp.get(cid)['status'], 'declined')
        with self.assertRaises(ValueError):
            self.comp.execute(cid)

    def test_approver_and_decision_validated(self):
        cid = self.proposed()
        for approver in ('', '   ', None):
            with self.assertRaises(ValueError):
                self.comp.approve(cid, approver, 'approve')
        with self.assertRaises(ValueError):
            self.comp.approve(cid, 'Dana', 'maybe')
        self.assertEqual(self.comp.get(cid)['status'], 'proposed')

    def test_verify_only_after_execute(self):
        cid = self.proposed()
        with self.assertRaises(ValueError):
            self.comp.verify(cid, 'verified')
        self.comp.approve(cid, 'Dana', 'approve')
        with self.assertRaises(ValueError):
            self.comp.verify(cid, 'verified')
        self.comp.execute(cid)
        with self.assertRaises(ValueError):
            self.comp.execute(cid)

    def test_unknown_id(self):
        with self.assertRaises(ValueError):
            self.comp.approve('nope', 'Dana', 'approve')


if __name__ == '__main__':
    unittest.main()
