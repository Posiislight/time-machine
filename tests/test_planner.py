import tempfile
import unittest

from core import Store
from fakes import FakeProbe
from native_maritime import TOO_LARGE
from planner import Planner
from recorder import Recorder
from sessions import Sessions
import inference

RES = {'agent': {'recovery': 'logical', 'state': {}}}
TOOLS = {
    'create_contact': {'inputSchema': {'type': 'object', 'properties': {'name': {'type': 'string'}}}},
    'delete_contact': {'inputSchema': {'type': 'object', 'properties': {'contact_id': {'type': 'string'}}, 'required': ['contact_id']}},
    'update_deal': {'inputSchema': {'type': 'object', 'properties': {'deal_id': {'type': 'string'}, 'stage': {'type': 'string'}}, 'required': ['deal_id']}},
    'frobnicate': {'inputSchema': {'type': 'object'}},
}


class PlannerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.s = Sessions(Store(self.temp.name))
        self.sid = self.s.create('Plan', RES)
        self.probe = FakeProbe(world={'store:a': 1})
        self.recorder = Recorder(self.s, {'store': self.probe}, sleep=lambda s: None)
        self.planner = Planner(self.s, {'store': self.probe}, tools=lambda server: TOOLS if server == 'crm' else {})

    def mcp_effect(self, key, tool, args, response=None, before=None, category='unknown', resources=(), status='completed'):
        eid = self.s.effect(self.sid, key, 'external', 'pending', tool, before=before, meta={
            'category': category, 'channel': 'mcp', 'server': 'crm', 'tool': tool, 'args_redacted': args,
            'args_hash': key, 'resources': list(resources), 'response': response})
        if status == 'completed':
            self.s.reconcile(self.sid, eid, 'completed', 'Reported by the tool')
        return eid

    def test_candidates(self):
        self.assertEqual(inference.candidates('create_contact'), ['delete_contact', 'remove_contact'])
        self.assertIn('remove_label', inference.candidates('add_label'))

    def test_native_step_for_probed_effect(self):
        eid = self.recorder.begin(self.sid, 'a', 'change', 'Set a', probe={'source': 'store', 'target': {}})
        self.probe.world['store:a'] = 2
        self.recorder.settle(self.sid, eid)
        step = self.planner.plan(self.sid, effects=[eid])['steps'][0]
        self.assertEqual((step['source'], step['needs_approval'], step['best_outcome']), ('native', False, 'Confirmed restored'))
        self.assertEqual(step['expected_changes'], {'store:a': 1})

    def test_sends_and_payments_are_kept(self):
        eid = self.mcp_effect('m', 'send_email', {}, category='send')
        plan = self.planner.plan(self.sid, effects=[eid])
        self.assertEqual((plan['steps'], plan['kept'][0]['state']), ([], 'Irreversible'))

    def test_inferred_create_to_delete(self):
        eid = self.mcp_effect('c', 'create_contact', {'name': 'Ada'}, response={'id': 'c9'}, category='create')
        step = self.planner.plan(self.sid, effects=[eid])['steps'][0]
        self.assertEqual((step['source'], step['needs_approval']), ('inferred', True))
        self.assertEqual(step['call'], {'server': 'crm', 'tool': 'delete_contact', 'args': {'contact_id': 'c9'}})

    def test_inferred_update_uses_before_values(self):
        eid = self.mcp_effect('u', 'update_deal', {'deal_id': 'd1', 'stage': 'won'}, before={'stage': 'open'}, category='update')
        step = self.planner.plan(self.sid, effects=[eid])['steps'][0]
        self.assertEqual(step['call']['args'], {'stage': 'open', 'deal_id': 'd1'})

    def test_redacted_value_makes_step_unsupported(self):
        eid = self.mcp_effect('c', 'create_contact', {'name': 'Ada'}, response={'id': '[redacted]'})
        step = self.planner.plan(self.sid, effects=[eid])['steps'][0]
        self.assertEqual(step['source'], 'unsupported')
        self.assertIn('redacted', step['note'])

    def test_no_way_back_is_unsupported(self):
        eid = self.mcp_effect('f', 'frobnicate', {})
        step = self.planner.plan(self.sid, effects=[eid])['steps'][0]
        self.assertEqual((step['source'], step['best_outcome']), ('unsupported', 'Unsupported'))

    def test_later_effects_on_same_resource_are_included_newest_first(self):
        a = self.mcp_effect('a', 'frobnicate', {'n': 1}, resources=['doc:1'])
        b = self.mcp_effect('b', 'frobnicate', {'n': 2}, resources=['doc:1'])
        self.mcp_effect('c', 'frobnicate', {'n': 3}, resources=['doc:2'])
        self.assertEqual([e['id'] for e in self.planner.affected(self.sid, effects=[a])], [b, a])

    def test_pending_blocks_and_held_is_cancelled(self):
        cp = self.s.checkpoint(self.sid, 'start')
        self.mcp_effect('p', 'frobnicate', {}, status='pending')
        held = self.s.effect(self.sid, 'h', 'message', 'held', 'Send', meta={'category': 'send'})
        plan = self.planner.plan(self.sid, checkpoint=cp)
        self.assertTrue(plan['blocked'])
        self.assertEqual(plan['cancel'], [held])

    def test_too_large_before_is_unsupported(self):
        self.probe.world['store:a'] = TOO_LARGE
        eid = self.recorder.begin(self.sid, 'a', 'change', 'Overwrite', probe={'source': 'store', 'target': {}})
        self.probe.world['store:a'] = 'new'
        self.recorder.settle(self.sid, eid)
        step = self.planner.plan(self.sid, effects=[eid])['steps'][0]
        self.assertEqual(step['source'], 'unsupported')
        self.assertIn('too large', step['note'])

    def test_receipt_changes_when_session_changes(self):
        eid = self.mcp_effect('f', 'frobnicate', {})
        first = self.planner.plan(self.sid, effects=[eid])['receipt']
        self.s.record(self.sid, 'note', {})
        self.assertNotEqual(first, self.planner.plan(self.sid, effects=[eid])['receipt'])

    def test_plan_needs_a_target(self):
        with self.assertRaises(ValueError):
            self.planner.plan(self.sid)


if __name__ == '__main__':
    unittest.main()
