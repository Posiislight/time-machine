import tempfile
import unittest
from unittest import mock

import outcomes
import undo
from core import Store
from executor import Executor
from fakes import FakeProbe
from gate import Gate
from planner import Planner
from recorder import Recorder
from sessions import Sessions

RES = {'agent': {'recovery': 'logical', 'state': {}}}
TOOLS = {
    'create_contact': {'inputSchema': {'type': 'object', 'properties': {'name': {'type': 'string'}}}},
    'delete_contact': {'inputSchema': {'type': 'object', 'properties': {'contact_id': {'type': 'string'}}, 'required': ['contact_id']}},
    'create_notice': {'inputSchema': {'type': 'object'}},
}


class FakeClient:
    def __init__(self, handlers):
        self.handlers, self.calls = handlers, []

    def call_tool(self, name, args):
        self.calls.append((name, args))
        return self.handlers[name](args)


def ok(text='ok'):
    return {'content': [{'type': 'text', 'text': text}], 'isError': False}


class ExecutorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.s = Sessions(Store(self.temp.name))
        self.sid = self.s.create('Run', RES)
        self.probe = FakeProbe(world={'store:a': 1})
        adapters = {'store': self.probe}
        self.recorder = Recorder(self.s, adapters, sleep=lambda s: None)
        self.gate = Gate(self.s, adapters)
        self.client = FakeClient({'delete_contact': lambda a: ok()})
        self.planner = Planner(self.s, adapters, tools=lambda server: TOOLS)
        self.ex = Executor(self.s, self.gate, self.planner, undo.Undo(self.s, adapters, lambda r: None), {'crm': self.client})

    def probed(self, value):
        eid = self.recorder.begin(self.sid, f'a{value}', 'change', f'Set a to {value}', probe={'source': 'store', 'target': {}})
        self.probe.world['store:a'] = value
        self.recorder.settle(self.sid, eid)
        return eid

    def created(self, key, tool='create_contact', response=None):
        eid = self.s.effect(self.sid, key, 'external', 'pending', tool, meta={
            'category': 'create', 'channel': 'mcp', 'server': 'crm', 'tool': tool, 'args_redacted': {'name': 'Ada'},
            'args_hash': key, 'response': response or {'id': key}})
        self.s.reconcile(self.sid, eid, 'completed', 'Reported by the tool')
        return eid

    def execute(self, effects, approvals=()):
        plan = self.planner.plan(self.sid, effects=effects)
        return self.ex.run(self.sid, plan['receipt'], [s['id'] for s in plan['steps']] if approvals == 'all' else approvals, effects=effects)

    def test_native_step_confirms(self):
        eid = self.probed(2)
        out = self.execute([eid])
        self.assertEqual((out['state'], out['steps'][0]['state']), (outcomes.CONFIRMED, outcomes.CONFIRMED))
        self.assertEqual(self.probe.world['store:a'], 1)
        self.assertEqual(self.s.effects(self.sid)[0]['status'], 'undone')

    def test_native_drift_is_conflict(self):
        eid = self.probed(2)
        plan = self.planner.plan(self.sid, effects=[eid])
        self.probe.world['store:a'] = 3   # someone else changed it
        out = self.ex.run(self.sid, plan['receipt'], [], effects=[eid])
        self.assertEqual(out['steps'][0]['state'], outcomes.CONFLICT)
        self.assertEqual(self.probe.world['store:a'], 3)

    def test_inferred_step_needs_approval_then_reports(self):
        eid = self.created('c9')
        plan = self.planner.plan(self.sid, effects=[eid])
        with self.assertRaisesRegex(ValueError, 'Approve'):
            self.ex.run(self.sid, plan['receipt'], [], effects=[eid])
        out = self.execute([eid], 'all')
        self.assertEqual(out['steps'][0]['state'], outcomes.REPORTED)
        self.assertEqual(self.client.calls, [('delete_contact', {'contact_id': 'c9'})])
        effects = {e['id']: e for e in self.s.effects(self.sid)}
        self.assertEqual(effects[eid]['status'], 'undone')
        recovery = [e for e in effects.values() if e.get('channel') == 'recovery']
        self.assertEqual((recovery[0]['parent'], recovery[0]['status']), (eid, 'completed'))

    def test_app_error_is_failed_and_partial_overall(self):
        older, newer = self.created('c1'), self.created('c2')
        self.client.handlers['delete_contact'] = lambda a: ok() if a['contact_id'] == 'c2' else {'content': [], 'isError': True}
        out = self.execute([older, newer], 'all')
        self.assertEqual([s['state'] for s in out['steps']], [outcomes.REPORTED, outcomes.FAILED])
        self.assertEqual(out['state'], outcomes.PARTIAL)

    def test_rerun_after_crash_does_not_call_twice(self):
        eid = self.created('c9')
        plan = self.planner.plan(self.sid, effects=[eid])
        step = plan['steps'][0]
        import hashlib
        key = hashlib.sha256(f"{eid}:{step['order']}".encode()).hexdigest()
        self.s.effect(self.sid, key, 'change', 'pending', 'delete_contact on crm', meta={'channel': 'recovery', 'parent': eid})
        plan = self.planner.plan(self.sid, effects=[eid])
        out = self.ex.run(self.sid, plan['receipt'], [s['id'] for s in plan['steps']], effects=[eid])
        self.assertEqual(out['steps'][0]['state'], outcomes.UNCERTAIN)
        self.assertEqual(self.client.calls, [])

    def test_recovery_that_would_send_is_refused(self):
        eid = self.created('n1', tool='create_notice')
        self.planner.tools = lambda server: {'create_notice': TOOLS['create_notice'],
                                             'remove_notice': {'inputSchema': {'type': 'object', 'properties': {'id': {}}, 'required': ['id']}}}
        self.client.handlers['remove_notice'] = lambda a: ok()
        as_send = {'category': 'send', 'confidence': 'hinted', 'resources': [], 'pattern_id': None}
        with mock.patch('classifier.classify', return_value=as_send):   # the inverse looks like a send: never planned to run
            plan = self.planner.plan(self.sid, effects=[eid])
            out = self.execute([eid], 'all')
        self.assertEqual(plan['steps'][0]['source'], 'unsupported')   # the preview already says so
        self.assertEqual(out['steps'][0]['state'], outcomes.UNSUPPORTED)
        self.assertEqual(self.client.calls, [])

    def test_gate_still_refuses_a_recovery_send_that_reaches_it(self):
        import actions
        act = {**actions.normalize('recovery', 'crm', 'remove_notice', {'id': 'n1'}, session=self.sid),
               'category': 'send', 'resources': [], 'parent': 'x', 'op_key': 'y'}
        self.assertEqual(self.gate.begin(self.sid, act)['decision'], 'refuse')

    def test_stale_receipt_and_held_cancel(self):
        eid = self.probed(2)
        with self.assertRaisesRegex(ValueError, 'Session changed'):
            self.ex.run(self.sid, 'stale', [], effects=[eid])
        cp = self.s.checkpoint(self.sid, 'cp')
        held = self.s.effect(self.sid, 'h', 'message', 'held', 'Send', meta={'category': 'send'})
        plan = self.planner.plan(self.sid, checkpoint=cp)
        out = self.ex.run(self.sid, plan['receipt'], [], checkpoint=cp)
        self.assertEqual(out['cancelled'], [held])
        self.assertEqual(next(e for e in self.s.effects(self.sid) if e['id'] == held)['status'], 'not_completed')

    def test_kept_irreversible_makes_run_partial(self):
        eid = self.probed(2)
        sent = self.s.effect(self.sid, 'm', 'message', 'completed', 'Sent', meta={'category': 'send'})
        out = self.execute([eid, sent])
        self.assertEqual(out['state'], outcomes.PARTIAL)


    def test_timeout_then_rerun_calls_each_tool_once(self):
        older, newer = self.created('c1'), self.created('c2')
        seen = {'c1': 0}

        def delete(a):
            if a['contact_id'] == 'c1':
                seen['c1'] += 1
                if seen['c1'] == 1:
                    raise TimeoutError()
            return ok()
        self.client.handlers['delete_contact'] = delete
        first = self.execute([older, newer], 'all')
        self.assertEqual([s['state'] for s in first['steps']], [outcomes.REPORTED, outcomes.UNCERTAIN])
        second = self.execute([older, newer], 'all')
        self.assertEqual(second['steps'][0]['state'], outcomes.UNCERTAIN)
        self.assertEqual(sorted(a['contact_id'] for _, a in self.client.calls), ['c1', 'c2'])

    def test_refused_attempt_can_be_retried(self):
        eid = self.created('c9')
        tries = {'n': 0}

        def delete(a):
            tries['n'] += 1
            if tries['n'] <= 2:
                raise ConnectionRefusedError()
            return ok()
        self.client.handlers['delete_contact'] = delete
        self.assertEqual(self.execute([eid], 'all')['steps'][0]['state'], outcomes.FAILED)
        self.assertEqual(self.execute([eid], 'all')['steps'][0]['state'], outcomes.FAILED)   # a second refusal: a new key again
        out = self.execute([eid], 'all')
        self.assertEqual(out['steps'][0]['state'], outcomes.REPORTED)
        self.assertEqual(len(self.client.calls), 3)   # exactly once per run
        effects = self.s.effects(self.sid)
        self.assertEqual(next(e for e in effects if e['id'] == eid)['status'], 'undone')
        attempts = [e for e in effects if e.get('parent') == eid]
        self.assertEqual(sorted(e['status'] for e in attempts), ['completed', 'not_completed', 'not_completed'])
        self.assertEqual(len({e['operation_key'] for e in attempts}), 3)
        self.assertEqual(self.execute([eid], 'all')['steps'], [])   # done: nothing left to recover
        self.assertEqual(len(self.client.calls), 3)

    def test_reconciled_not_completed_timeout_can_be_retried(self):
        eid = self.created('c9')
        tries = {'n': 0}

        def delete(a):
            tries['n'] += 1
            if tries['n'] == 1:
                raise TimeoutError()
            return ok()
        self.client.handlers['delete_contact'] = delete
        self.assertEqual(self.execute([eid], 'all')['steps'][0]['state'], outcomes.UNCERTAIN)
        self.assertEqual(self.execute([eid], 'all')['steps'][0]['state'], outcomes.UNCERTAIN)   # still unreconciled: no call
        self.assertEqual(len(self.client.calls), 1)
        attempt = next(e for e in self.s.effects(self.sid) if e.get('parent') == eid)
        self.s.reconcile(self.sid, attempt['id'], 'not_completed', 'Checked in the app: it never ran')
        self.assertEqual(self.execute([eid], 'all')['steps'][0]['state'], outcomes.REPORTED)
        self.assertEqual(len(self.client.calls), 2)

    def test_missing_client_fails_without_writing_an_effect(self):
        eid = self.created('c9')
        self.ex.clients = {}
        before = len(self.s.effects(self.sid))
        out = self.execute([eid], 'all')
        self.assertEqual(out['steps'][0]['state'], outcomes.FAILED)
        self.assertIn('No connection to crm', out['steps'][0]['evidence'])
        self.assertEqual(len(self.s.effects(self.sid)), before)

    def test_missing_check_client_is_reported_not_error(self):
        eid = self.created('c9')
        effect = next(e for e in self.s.effects(self.sid) if e['id'] == eid)
        step = {'call': {'tool': 'delete_contact'}, 'check': {'server': 'gone', 'tool': 'get', 'args': {}}}
        state, _ = self.ex._finish(self.sid, effect, step)
        self.assertEqual(state, outcomes.REPORTED)

    def test_template_check_match_and_mismatch(self):
        for value, expected in (('Ada', outcomes.CONFIRMED), ('Eve', outcomes.FAILED)):
            eid = self.s.effect(self.sid, f'k{value}', 'external', 'pending', 'update', meta={
                'category': 'update', 'channel': 'mcp', 'server': 'crm', 'tool': 'update_contact'}, before={'name': 'Ada'})
            self.s.reconcile(self.sid, eid, 'completed', 'x')
            effect = next(e for e in self.s.effects(self.sid) if e['id'] == eid)
            self.client.handlers['get'] = lambda a, v=value: ok(f'{{"name": "{v}"}}')
            step = {'call': {'tool': 'update_contact'}, 'check': {'server': 'crm', 'tool': 'get', 'args': {}}}
            with mock.patch('executor.extract', return_value={'name': value}):
                state, _ = self.ex._finish(self.sid, effect, step)
            self.assertEqual(state, expected)

    def test_refused_send_writes_no_recovery_effect(self):
        eid = self.created('n1', tool='create_notice')
        self.planner.tools = lambda server: {'create_notice': TOOLS['create_notice'],
                                             'remove_notice': {'inputSchema': {'type': 'object', 'properties': {'id': {}}, 'required': ['id']}}}
        as_send = {'category': 'send', 'confidence': 'hinted', 'resources': [], 'pattern_id': None}
        with mock.patch('classifier.classify', return_value=as_send):
            self.execute([eid], 'all')
        self.assertEqual([e for e in self.s.effects(self.sid) if e.get('channel') == 'recovery'], [])

    def test_native_restore_error_is_failed(self):
        eid = self.probed(2)
        with mock.patch.object(self.probe, 'restore', side_effect=RuntimeError('boom')):
            out = self.execute([eid])
        self.assertEqual(out['steps'][0]['state'], outcomes.FAILED)

    def test_native_internal_error_is_uncertain_and_recorded(self):
        eid = self.probed(2)
        with mock.patch.object(self.s, 'mark_undone', side_effect=RuntimeError('db')):
            out = self.execute([eid])
        self.assertEqual(out['steps'][0]['state'], outcomes.UNCERTAIN)
        self.assertTrue(any(ev['kind'] == 'undo_error' for ev in self.s.state(self.sid)['events']))


if __name__ == '__main__':
    unittest.main()
