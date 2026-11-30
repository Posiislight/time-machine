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
    'delete_thing': {'inputSchema': {'type': 'object'}},
    'get_contact': {'inputSchema': {'type': 'object'}, 'annotations': {'readOnlyHint': True}},
    'read_file': {'inputSchema': {'type': 'object'}},
}
NATIVE = {'crm': {'read_file': {'category': 'read'}}}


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

    # ---- fix round 1 ----
    def test_receipt_stable_for_unchanged_session(self):
        eid = self.mcp_effect('f', 'frobnicate', {})
        self.assertEqual(self.planner.plan(self.sid, effects=[eid])['receipt'], self.planner.plan(self.sid, effects=[eid])['receipt'])

    def planner_with(self, patterns=None, ai=None, native=None, trusted=()):
        return Planner(self.s, {'store': self.probe}, lambda server: TOOLS if server == 'crm' else {}, patterns, ai, native, trusted)

    def pattern(self, trusted, **over):
        found = {'id': 'p1', 'tool': 'delete_contact', 'args': {'contact_id': '{{response.id}}'}, 'check': None,
                 'server_version': '1', 'confirmed': 0, 'failed': 0, **over}

        class P:
            def lookup(self, server, tool, version):
                return found

            def trusted(self, pattern, version):
                return trusted
        return P()

    def test_pattern_tier_approval(self):
        eid = self.mcp_effect('c', 'create_contact', {'name': 'Ada'}, response={'id': 'c9'}, before={'x': 1})
        step = self.planner_with(self.pattern(False)).plan(self.sid, effects=[eid])['steps'][0]
        self.assertEqual((step['source'], step['pattern_id'], step['needs_approval']), ('pattern', 'p1', True))
        step = self.planner_with(self.pattern(True)).plan(self.sid, effects=[eid])['steps'][0]
        self.assertEqual((step['source'], step['needs_approval']), ('pattern', False))

    def test_trusted_pattern_with_check_but_no_before_needs_approval(self):
        eid = self.mcp_effect('c', 'create_contact', {'name': 'Ada'}, response={'id': 'c9'})
        checked = self.pattern(True, check={'tool': 'read_file', 'args': {}})
        step = self.planner_with(checked, native=NATIVE).plan(self.sid, effects=[eid])['steps'][0]
        self.assertIsNotNone(step['check'])
        self.assertTrue(step['needs_approval'])
        eid = self.mcp_effect('d', 'create_contact', {'name': 'Bo'}, response={'id': 'c8'}, before={'x': 1})
        step = self.planner_with(checked, native=NATIVE).plan(self.sid, effects=[eid])['steps'][0]
        self.assertFalse(step['needs_approval'])

    def test_check_that_is_not_a_known_read_is_dropped(self):
        eid = self.mcp_effect('c', 'create_contact', {'name': 'Ada'}, response={'id': 'c9'}, before={'x': 1})
        p = self.pattern(True, check={'tool': 'delete_thing', 'args': {}})
        step = self.planner_with(p, native=NATIVE, trusted=('crm',)).plan(self.sid, effects=[eid])['steps'][0]
        self.assertEqual((step['source'], step['check'], step['best_outcome']), ('pattern', None, 'Reported successful'))
        self.assertIn('verification step dropped: delete_thing is not a known read', step['note'])
        self.assertTrue(step['needs_approval'])   # its trust rested on the check it no longer has
        p = self.pattern(True, check={'tool': 'get_contact', 'args': {}})   # readOnlyHint but the server is not trusted
        step = self.planner_with(p).plan(self.sid, effects=[eid])['steps'][0]
        self.assertIsNone(step['check'])

    def test_check_on_native_read_or_trusted_read_only_tool_is_kept(self):
        eid = self.mcp_effect('c', 'create_contact', {'name': 'Ada'}, response={'id': 'c9'}, before={'x': 1})
        step = self.planner_with(self.pattern(True, check={'tool': 'read_file', 'args': {}}), native=NATIVE).plan(
            self.sid, effects=[eid])['steps'][0]
        self.assertEqual(step['check'], {'server': 'crm', 'tool': 'read_file', 'args': {}})
        step = self.planner_with(self.pattern(True, check={'tool': 'get_contact', 'args': {}}), trusted=('crm',)).plan(
            self.sid, effects=[eid])['steps'][0]
        self.assertEqual(step['check'], {'server': 'crm', 'tool': 'get_contact', 'args': {}})
        self.assertNotIn('dropped', step['note'] or '')

    def test_blind_rule_applies_even_when_trusted(self):
        eid = self.mcp_effect('c', 'create_contact', {'name': 'Ada'}, response={'id': 'c9'})
        step = self.planner_with(self.pattern(True)).plan(self.sid, effects=[eid])['steps'][0]
        self.assertEqual((step['source'], step['needs_approval']), ('pattern', True))

    def test_ai_tier(self):
        eid = self.mcp_effect('f', 'frobnicate', {}, response={'id': 'z1'})

        class Ai:
            def propose(self, effect, tools):
                return {'tool': 'delete_contact', 'args': {'contact_id': '{{response.id}}'}, 'check': None, 'rationale': 'guess'}

        step = self.planner_with(ai=Ai()).plan(self.sid, effects=[eid])['steps'][0]
        self.assertEqual((step['source'], step['needs_approval']), ('ai', True))

        class Broken:
            def propose(self, effect, tools):
                raise RuntimeError('offline')

        step = self.planner_with(ai=Broken()).plan(self.sid, effects=[eid])['steps'][0]
        self.assertEqual(step['source'], 'unsupported')
        self.assertIn('AI planner unavailable', step['note'])

    def test_dependency_growth_via_depends_on(self):
        a = self.mcp_effect('a', 'frobnicate', {}, resources=['doc:1'])
        b = self.s.effect(self.sid, 'b', 'external', 'completed', 'B', depends_on=['a'],
                          meta={'category': 'unknown', 'channel': 'mcp', 'server': 'crm', 'tool': 'frobnicate'})
        self.assertEqual([e['id'] for e in self.planner.affected(self.sid, effects=[a])], [b, a])

    def test_dependency_growth_via_shared_state_key(self):
        a = self.recorder.begin(self.sid, 'a', 'change', 'A', probe={'source': 'store', 'target': {}})
        self.probe.world['store:a'] = 2
        self.recorder.settle(self.sid, a)
        b = self.recorder.begin(self.sid, 'b', 'change', 'B', probe={'source': 'store', 'target': {}})
        self.probe.world['store:a'] = 3
        self.recorder.settle(self.sid, b)
        self.assertEqual([e['id'] for e in self.planner.affected(self.sid, effects=[a])], [b, a])

    def test_append_only_probed_effect_is_kept(self):
        self.probe.roles = {'store:log': 'append_only'}
        eid = self.recorder.begin(self.sid, 'l', 'change', 'Log', probe={'source': 'store', 'target': {}})
        self.probe.world['store:log'] = 'entry'
        self.recorder.settle(self.sid, eid)
        plan = self.planner.plan(self.sid, effects=[eid])
        self.assertEqual((plan['steps'], [k['effect'] for k in plan['kept']]), ([], [eid]))

    def test_undone_and_not_completed_are_skipped(self):
        a = self.mcp_effect('a', 'frobnicate', {})
        b = self.mcp_effect('b', 'frobnicate', {}, status='pending')
        self.s.reconcile(self.sid, b, 'not_completed', 'never ran')
        plan = self.planner.plan(self.sid, effects=[a, b])
        self.assertEqual([s['effect'] for s in plan['steps']], [a])
        self.assertFalse(plan['blocked'])

    def test_recovery_channel_effects_are_skipped(self):
        a = self.mcp_effect('a', 'frobnicate', {}, resources=['doc:1'])
        r = self.s.effect(self.sid, 'r', 'external', 'completed', 'Inverse',
                          meta={'category': 'unknown', 'channel': 'recovery', 'server': 'crm', 'tool': 'frobnicate', 'resources': ['doc:1']})
        plan = self.planner.plan(self.sid, effects=[a, r])
        self.assertEqual([s['effect'] for s in plan['steps']], [a])
        self.assertEqual([e['id'] for e in self.planner.affected(self.sid, effects=[a])], [a])

    def test_missing_tool_is_unsupported(self):
        eid = self.mcp_effect('f', 'frobnicate', {})
        step = self.planner_with(self.pattern(True, tool='vanish_contact')).plan(self.sid, effects=[eid])['steps'][0]
        self.assertEqual(step['source'], 'unsupported')
        self.assertIn('vanish_contact', step['note'])

    def test_too_large_rendered_value_is_unsupported(self):
        eid = self.mcp_effect('c', 'create_contact', {'name': 'Ada'}, response={'id': TOO_LARGE}, before={'x': 1})
        step = self.planner_with(self.pattern(True)).plan(self.sid, effects=[eid])['steps'][0]
        self.assertEqual(step['source'], 'unsupported')
        self.assertIn('too large', step['note'])


if __name__ == '__main__':
    unittest.main()
