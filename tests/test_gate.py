import sqlite3
import tempfile
import unittest
from unittest import mock

import actions
from core import Store
from fakes import FakeProbe
from gate import Gate
from observed import ObservedStore
from sessions import Sessions

RES = {'agent': {'recovery': 'logical', 'state': {}}}


class Clock:
    def __init__(self):
        self.t, self.on_sleep = 1000.0, None

    def now(self):
        return self.t

    def sleep(self, s):
        if self.on_sleep:
            self.on_sleep()
        self.t += s


def action(category, tool='t', args=None, resources=(), server='s'):
    a = actions.normalize('mcp', server, tool, args or {'n': tool})
    return {**a, 'category': category, 'confidence': 'native', 'resources': list(resources), 'pattern_id': None}


def ok(payload='{"id": "e1"}'):
    return {'content': [{'type': 'text', 'text': payload}], 'isError': False}


class GateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = Store(self.temp.name)
        self.s = Sessions(self.store)
        self.sid = self.s.create('Agent', RES)
        self.clock = Clock()
        self.probe = FakeProbe(world={'store:a': 1})
        self.observed = ObservedStore(self.store, clock=self.clock.now)
        self.gate = Gate(self.s, {'store': self.probe}, {}, self.observed, clock=self.clock.now, sleep=self.clock.sleep)

    def tearDown(self):
        self.temp.cleanup()

    def only(self):
        return self.s.effects(self.sid)[0]

    def test_targeted_policy_view_gives_the_same_decisions_as_the_full_ledger(self):
        import policy
        settings = {'max_sends': 2, 'max_deletes': 1, 'spend_cap': 100}
        gate = Gate(self.s, {}, settings, clock=self.clock.now, sleep=self.clock.sleep)
        for i in range(30):   # unrelated history that must not matter
            d = gate.begin(self.sid, action('update', tool='noise', args={'i': i}, resources=[f'n{i}']))
            gate.settle(self.sid, d['effect'], ok())
        for a in (action('send', tool='mail', args={'to': 'a'}), action('send', tool='mail', args={'to': 'b'}),
                  action('delete', tool='rm', args={'p': 1}), action('financial', tool='pay', args={'amount': 60}),
                  action('update', tool='open', args={'k': 1}, resources=['busy'])):
            d = gate.begin(self.sid, a)
            if d['effect'] and d['decision'] != 'require_approval':
                gate.settle(self.sid, d['effect'], ok()) if d['decision'] == 'allow' else None
        probes_ = [action('send', tool='mail', args={'to': 'a'}), action('send', tool='mail', args={'to': 'c'}),
                   action('delete', tool='rm', args={'p': 2}), action('financial', tool='pay', args={'amount': 60}),
                   action('financial', tool='pay', args={'amount': 10}), action('update', tool='other', resources=['busy']),
                   action('unknown', tool='mystery'), action('unknown', tool='noise', args={'i': 3}),
                   action('update', tool='noise', args={'i': 999}, resources=['n1'])]
        full = self.s.effects(self.sid)
        for a in probes_:
            subset = self.s.policy_effects(self.sid, a['args_hash'], a['server'], a['tool'])
            for approved in (False, True):
                self.assertEqual(policy.decide(a, subset, settings, approved), policy.decide(a, full, settings, approved), a['tool'])
        self.assertLess(len(self.s.policy_effects(self.sid, 'none', 'zz', 'zz')), len(full))

    def test_read_writes_no_effect(self):
        d = self.gate.begin(self.sid, action('read'))
        self.assertEqual((d['decision'], d['effect']), ('allow', None))
        self.assertEqual(self.s.effects(self.sid), [])

    def test_intent_written_before_allow(self):
        d = self.gate.begin(self.sid, action('update', resources=['r1']))
        e = self.only()
        self.assertEqual((d['decision'], e['id'], e['status'], e['category'], e['resources']), ('allow', d['effect'], 'pending', 'update', ['r1']))
        self.assertNotIn('args', e)

    def test_write_failure_refuses(self):
        with mock.patch.object(self.s, 'effect', side_effect=sqlite3.OperationalError('disk I/O error')):
            with self.assertLogs('gate', level='ERROR'):
                d = self.gate.begin(self.sid, action('update'))
        self.assertEqual(d['decision'], 'refuse')
        self.assertIn('Time Machine unavailable', d['reason'])

    def test_failed_probe_read_refuses_and_writes_nothing(self):
        self.probe.fail_reads = 1
        with self.assertLogs('gate', level='ERROR'):
            d = self.gate.begin(self.sid, action('update'), probe={'source': 'store', 'target': {}})
        self.assertEqual(d['decision'], 'refuse')
        self.assertEqual(self.s.effects(self.sid), [])

    def test_settle_success_without_probe_is_reported(self):
        eid = self.gate.begin(self.sid, action('create'))['effect']
        self.gate.settle(self.sid, eid, ok())
        e = self.only()
        self.assertEqual((e['status'], e['response']), ('completed', {'id': 'e1'}))
        self.assertIn('Reported by the tool', self.s.state(self.sid)['events'][-1]['detail'])

    def test_settle_is_error_marks_unknown(self):
        eid = self.gate.begin(self.sid, action('create'))['effect']
        self.gate.settle(self.sid, eid, {'content': [{'type': 'text', 'text': 'boom'}], 'isError': True})
        self.assertEqual(self.only()['status'], 'unknown')

    def test_settle_timeout_stays_pending(self):
        eid = self.gate.begin(self.sid, action('create'))['effect']
        self.gate.settle(self.sid, eid, error='timeout')
        self.assertEqual(self.only()['status'], 'pending')

    def test_settle_not_started_is_not_completed(self):
        eid = self.gate.begin(self.sid, action('create'))['effect']
        self.gate.settle(self.sid, eid, error='not_started')
        self.assertEqual(self.only()['status'], 'not_completed')

    def test_settle_with_probe_records_change_and_observes(self):
        probe = {'source': 'store', 'target': {}}
        eid = self.gate.begin(self.sid, action('update', resources=['store:a']), probe=probe)['effect']
        self.probe.world['store:a'] = 2
        self.gate.settle(self.sid, eid, ok())
        e = self.only()
        self.assertEqual((e['status'], e['before'], e['after']), ('completed', {'store:a': 1}, {'store:a': 2}))
        self.assertEqual(self.observed.get('s', 'store:a', 30, 'service'), {'store:a': 2})

    def test_probe_seeing_no_change_after_success_completes(self):
        eid = self.gate.begin(self.sid, action('update'), probe={'source': 'store', 'target': {}})['effect']
        self.gate.settle(self.sid, eid, ok())
        self.assertEqual(self.only()['status'], 'completed')

    def test_probed_write_always_reads_its_before_state_afresh(self):
        # an observed value may be stale (a shell command, a click or a restore changed it): never a probed before-state
        self.observed.put('s', 'store:a', {'store:a': 0}, 'store', 'service')
        reads = self.probe.reads
        self.gate.begin(self.sid, action('update', resources=['store:a']), probe={'source': 'store', 'target': {}})
        self.assertEqual(self.probe.reads, reads + 1)
        self.assertEqual(self.only()['before'], {'store:a': 1})
        self.assertIsNone(self.observed.get('s', 'store:a', 30))   # invalidated by the write

    def test_approval_cycle(self):
        pay = action('financial', 'pay', {'amount': 5})
        first = self.gate.begin(self.sid, pay)
        self.assertEqual(first['decision'], 'require_approval')
        self.assertEqual(self.gate.begin(self.sid, pay)['effect'], first['effect'])   # no second ticket
        self.gate.approve(self.sid, first['effect'], 'approve')
        run = self.gate.begin(self.sid, pay)
        self.assertEqual(run['decision'], 'allow')
        statuses = {e['id']: e['status'] for e in self.s.effects(self.sid)}
        self.assertEqual((statuses[first['effect']], statuses[run['effect']]), ('not_completed', 'pending'))
        self.gate.settle(self.sid, run['effect'], ok())
        self.assertEqual(self.gate.begin(self.sid, pay)['decision'], 'require_approval')   # passes once

    def test_failed_probe_on_approved_retry_keeps_ticket(self):
        pay = action('financial', 'pay', {'amount': 5})
        probe = {'source': 'store', 'target': {}}
        first = self.gate.begin(self.sid, pay, probe=probe)
        self.gate.approve(self.sid, first['effect'], 'approve')
        events = len(self.s.state(self.sid)['events'])
        self.probe.fail_reads = 1
        with self.assertLogs('gate', level='ERROR'):
            d = self.gate.begin(self.sid, pay, probe=probe)
        self.assertEqual(d['decision'], 'refuse')
        ticket = self.s.effects(self.sid)[0]
        self.assertEqual((ticket['status'], ticket['approval']), ('awaiting_approval', 'approved'))
        self.assertEqual(len(self.s.effects(self.sid)), 1)
        self.assertEqual(len(self.s.state(self.sid)['events']), events)
        self.assertEqual(self.gate.begin(self.sid, pay, probe=probe)['decision'], 'allow')

    def test_bookkeeping_failure_closes_the_recorded_effect(self):
        with mock.patch.object(self.s, 'annotate', side_effect=sqlite3.OperationalError('disk I/O error')):
            with self.assertLogs('gate', level='ERROR'):
                d = self.gate.begin(self.sid, action('send', 'send_email'))
        self.assertEqual(d['decision'], 'refuse')
        self.assertEqual(self.only()['status'], 'not_completed')

    def test_malformed_action_is_refused(self):
        with self.assertLogs('gate', level='ERROR'):
            d = self.gate.begin(self.sid, {})
        self.assertEqual(d['decision'], 'refuse')

    def test_deny(self):
        eid = self.gate.begin(self.sid, action('financial', 'pay'))['effect']
        self.gate.approve(self.sid, eid, 'deny')
        self.assertEqual(self.only()['status'], 'not_completed')
        self.assertEqual(self.s.state(self.sid)['events'][-1]['kind'], 'denied')

    def test_stage_releases_after_window(self):
        d = self.gate.begin(self.sid, action('send', 'send_email'))
        self.assertEqual((d['decision'], d['until'], self.only()['status']), ('stage', 1020.0, 'held'))
        self.assertTrue(self.gate.wait_for_release(self.sid, d['effect'], d['until']))
        self.assertEqual(self.only()['status'], 'pending')

    def test_cancel_during_window(self):
        d = self.gate.begin(self.sid, action('send', 'send_email'))
        self.clock.on_sleep = lambda: self.gate.cancel(self.sid, d['effect'])
        self.assertFalse(self.gate.wait_for_release(self.sid, d['effect'], d['until']))
        self.assertEqual(self.only()['status'], 'not_completed')

    def test_restart_cancels_held(self):
        self.gate.begin(self.sid, action('send', 'send_email'))
        Gate(self.s)
        self.assertEqual(self.only()['status'], 'not_completed')

    def test_unknown_tool_flagged_once(self):
        self.gate.begin(self.sid, action('unknown', 'click', {'x': 1}))
        self.gate.begin(self.sid, action('unknown', 'click', {'x': 2}))
        kinds = [e['kind'] for e in self.s.state(self.sid)['events']]
        self.assertEqual(kinds.count('unknown_tool'), 1)


if __name__ == '__main__':
    unittest.main()
