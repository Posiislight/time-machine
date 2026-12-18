"""Regression tests for recovery correctness and planning defects found by the December 2026 audits.

Each class reproduces one defect through the real modules (proxy, Gate, planner, executor, undo, forward) against
in-memory fakes. Nothing here is specific to a demo store: the fakes are a generic file computer and a generic
ticket server.
"""
import hashlib
import re
import tempfile
import unittest

import native_maritime as nm
import outcomes
import probes
import undo
from core import Store
from executor import Executor
from fakes import FakeProbe
from forward import Forward
from gate import Gate
from mcp_proxy import McpProxy
from observed import ObservedStore
from planner import Planner
from recorder import Recorder
from sessions import Sessions

RES = {'agent': {'recovery': 'logical', 'state': {}}}


def ok(value='ok'):
    import json
    return {'content': [{'type': 'text', 'text': value if isinstance(value, str) else json.dumps(value)}], 'isError': False}


class FakeComputer:
    """A generic computer behind an MCP server: files, a shell that can overwrite them, and GUI clicks."""
    server_info = {'version': '1'}

    def __init__(self):
        self.files, self.calls, self.fail_reads = {}, [], 0

    def list_tools(self):
        return [{'name': n, 'inputSchema': {'type': 'object'}} for n in ('read_file', 'write_file', 'run_shell', 'computer')]

    def call_tool(self, name, args):
        self.calls.append((name, dict(args)))
        if name == 'read_file':
            if self.fail_reads:
                self.fail_reads -= 1
                raise OSError('connection reset')
            if args['path'] not in self.files:
                return {'content': [{'type': 'text', 'text': 'No such file'}], 'isError': True}
            return ok(self.files[args['path']])
        if name == 'write_file':
            self.files[args['path']] = args['content']
            return ok()
        if name == 'run_shell':
            m = re.match(r'echo (\S+) > (\S+)', args.get('command', ''))
            if m:
                self.files[m.group(2)] = m.group(1)
            m = re.match(r"rm -f -- '?([^']+)'?$", args.get('command', ''))
            if m:
                self.files.pop(m.group(1), None)
            return ok()
        return ok('clicked')


class ProxyHarness(unittest.TestCase):
    """The v2 path end to end: /mcp proxy -> Gate -> planner -> executor, with the native write_file recovery."""
    PATH = '/home/desk/report.txt'

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(self.tmp.name)
        self.now = [1000.0]
        self.s, self.observed, self.pc = Sessions(self.store), ObservedStore(self.store, clock=lambda: self.now[0]), FakeComputer()
        self.adapters = probes.registry()
        self.adapters['maritime_file'] = nm.FileProbe(self.pc)
        self.gate = Gate(self.s, self.adapters, {}, self.observed, 30, clock=lambda: self.now[0])
        self.proxy = McpProxy(self.gate, self.s, {'maritime': self.pc}, nm.table('maritime'), (), self.observed)
        self.planner = Planner(self.s, self.adapters, tools=lambda server: {})
        self.undo = undo.Undo(self.s, self.adapters, lambda r: None, observed=self.observed)
        self.ex = Executor(self.s, self.gate, self.planner, self.undo, {'maritime': self.pc})
        self.sid = self.s.create('x', RES)

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def call(self, tool, **args):
        self.now[0] += 1
        return self.proxy.call(self.sid, tool, args, {})

    def last(self, tool):
        return [e for e in self.s.effects(self.sid) if e.get('tool') == tool and e.get('channel') != 'recovery'][-1]

    def run_plan(self, **target):
        plan = self.planner.plan(self.sid, **target)
        return plan, self.ex.run(self.sid, plan['receipt'], [s['id'] for s in plan['steps']], **target)


# -- 1. stale before-state ---------------------------------------------------------------------------------------------
class StaleBeforeStateTests(ProxyHarness):
    def test_shell_change_between_writes_is_not_hidden_by_an_observed_before_state(self):
        self.call('write_file', path=self.PATH, content='draft')
        self.call('run_shell', command=f'echo final > {self.PATH}')
        self.call('write_file', path=self.PATH, content='oops')
        e = self.last('write_file')
        self.assertEqual(e['before'], {'file:' + self.PATH: 'final'})
        _, out = self.run_plan(effects=[e['id']])
        self.assertEqual(self.pc.files[self.PATH], 'final')
        self.assertEqual(out['state'], outcomes.CONFIRMED)

    def test_write_after_a_rewind_records_what_the_rewind_left(self):
        self.call('write_file', path=self.PATH, content='v1')
        cp = self.s.checkpoint(self.sid, 'after v1')
        self.call('write_file', path=self.PATH, content='v2')
        self.run_plan(checkpoint=cp)
        self.assertEqual(self.pc.files[self.PATH], 'v1')
        self.call('write_file', path=self.PATH, content='v5')
        e = self.last('write_file')
        self.assertEqual(e['before'], {'file:' + self.PATH: 'v1'})
        _, out = self.run_plan(effects=[e['id']])
        self.assertEqual((self.pc.files[self.PATH], out['state']), ('v1', outcomes.CONFIRMED))

    def test_a_read_followed_by_a_write_never_stands_in_for_the_before_read(self):
        self.pc.files[self.PATH] = 'seen'
        self.call('read_file', path=self.PATH)
        self.pc.files[self.PATH] = 'changed outside'   # nothing Time Machine could see
        self.pc.calls.clear()
        self.call('write_file', path=self.PATH, content='new')
        self.assertEqual(self.last('write_file')['before'], {'file:' + self.PATH: 'changed outside'})
        self.assertEqual(self.pc.calls[0][0], 'read_file')


# -- 2. recovery and roll-forward invalidate observed state --------------------------------------------------------------
class ObservedInvalidationTests(ProxyHarness):
    def resource(self):
        return f'file:default:{self.PATH}'

    def test_any_non_read_call_on_the_server_retires_earlier_observations(self):
        self.pc.files[self.PATH] = 'a'
        self.call('read_file', path=self.PATH)
        self.assertIsNotNone(self.observed.latest('maritime', self.resource()))
        self.call('run_shell', command=f'echo b > {self.PATH}')   # no resources: still may have changed the file
        self.assertIsNone(self.observed.latest('maritime', self.resource()))
        self.assertIsNone(self.observed.get('maritime', self.resource(), 30))

    def test_native_recovery_retires_observations(self):
        self.call('write_file', path=self.PATH, content='v1')
        e = self.last('write_file')
        self.call('read_file', path=self.PATH)
        self.assertIsNotNone(self.observed.latest('maritime', self.resource()))
        self.run_plan(effects=[e['id']])
        self.assertIsNone(self.observed.latest('maritime', self.resource()))

    def test_roll_forward_retires_observations(self):
        self.pc.files[self.PATH] = 'v0'
        self.call('write_file', path=self.PATH, content='v1')
        e = self.last('write_file')
        self.run_plan(effects=[e['id']])
        self.call('read_file', path=self.PATH)   # the agent looks at the rolled-back file
        self.assertIsNotNone(self.observed.latest('maritime', self.resource()))
        fwd = Forward(self.s, self.adapters, observed=self.observed)
        plan = fwd.plan(self.sid, effects=[e['id']])
        out = fwd.run(self.sid, plan['receipt'], effects=[e['id']])
        self.assertEqual((out['state'], self.pc.files[self.PATH]), (outcomes.CONFIRMED, 'v1'))
        self.assertIsNone(self.observed.latest('maritime', self.resource()))

    def test_legacy_undo_retires_observations(self):
        self.call('write_file', path=self.PATH, content='v1')
        e = self.last('write_file')
        self.call('read_file', path=self.PATH)
        self.undo.run_all(self.sid, [self.last('write_file')])
        self.assertNotIn(self.PATH, self.pc.files)
        self.assertIsNone(self.observed.latest('maritime', self.resource()))
        self.assertEqual(e['status'], 'completed')


# -- 3/4. read-only and unsupported steps never halt the walk -------------------------------------------------------------
class ProbedHarness(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(self.tmp.name)
        self.s = Sessions(self.store)
        self.sid = self.s.create('Run', RES)
        self.probe = FakeProbe(world={'store:a': 1, 'store:b': 1, 'store:c': 1})
        self.adapters = {'store': self.probe}
        self.recorder = Recorder(self.s, self.adapters, sleep=lambda s: None)
        self.gate = Gate(self.s, self.adapters)
        self.planner = Planner(self.s, self.adapters, tools=lambda server: {})
        self.ex = Executor(self.s, self.gate, self.planner, undo.Undo(self.s, self.adapters, lambda r: None), {})

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def probed(self, key=None, value=None, title=None):
        n = len(self.s.effects(self.sid))
        eid = self.recorder.begin(self.sid, f'k{n}', 'change', title or f'Set {key} to {value}', probe={'source': 'store', 'target': {}})
        if key:
            self.probe.world[key] = value
        try:
            self.recorder.settle(self.sid, eid, attempts=1)
        except ValueError:
            pass
        if self.s.get_effect(self.sid, eid)['status'] == 'unknown':   # a look at the page: nothing changed
            self.s.reconcile(self.sid, eid, 'completed', 'Store saw no change')
        return eid

    def unknown_click(self):
        n = len(self.s.effects(self.sid))
        eid = self.s.effect(self.sid, f'click{n}', 'external', 'pending', 'computer on maritime',
                            meta={'category': 'unknown', 'channel': 'mcp', 'server': 'maritime', 'tool': 'computer',
                                  'args_hash': f'click{n}', 'args_redacted': {'action': 'left_click'}})
        self.s.reconcile(self.sid, eid, 'completed', 'Reported by the tool')
        return eid

    def rewind(self, cp):
        plan = self.planner.plan(self.sid, checkpoint=cp)
        return plan, self.ex.run(self.sid, plan['receipt'], [s['id'] for s in plan['steps']], checkpoint=cp)


class ReadOnlyTests(ProbedHarness):
    def test_checkpoint_rewind_restores_every_field_despite_interleaved_page_views(self):
        cp = self.s.checkpoint(self.sid, 'Before the task')
        self.probed(title='Looked at the page')
        self.probed('store:a', 12)
        self.probed(title='Clicked into a field')
        self.probed('store:b', 6)
        self.probed(title='Looked at the page')
        self.probed('store:c', 9)
        self.probed(title='Looked at the page')
        plan, out = self.rewind(cp)
        self.assertEqual([s['detail'] for s in plan['steps']], ['Set store:c to 9', 'Set store:b to 6', 'Set store:a to 12'])
        self.assertEqual(len(plan['skipped']), 4)
        self.assertEqual(self.probe.world, {'store:a': 1, 'store:b': 1, 'store:c': 1})
        self.assertEqual(out['state'], outcomes.CONFIRMED)

    def test_a_completed_read_category_effect_is_read_only(self):
        eid = self.s.effect(self.sid, 'r', 'external', 'completed', 'list_messages on mail',
                            meta={'category': 'read', 'server': 'mail', 'tool': 'list_messages'})
        self.assertEqual(undo.classify(self.s.get_effect(self.sid, eid)), 'read-only')
        plan = self.planner.plan(self.sid, effects=[eid])
        self.assertEqual((plan['steps'], [x['effect'] for x in plan['skipped']]), ([], [eid]))


class UnobservedTests(ProbedHarness):
    def unobserved(self):
        return self.s.effect(self.sid, 'click', 'external', 'completed', 'Clicked Archive on mail.example', meta={
            'category': 'unknown', 'channel': 'autorun'})

    def test_a_completed_unknown_action_nobody_watched_is_unobserved_not_irreversible(self):
        self.assertEqual(undo.classify(self.s.get_effect(self.sid, self.unobserved())), 'unobserved')

    def test_unobserved_actions_are_disclosed_never_run_and_never_block(self):
        cp = self.s.checkpoint(self.sid, 'start')
        self.probed('store:a', 5)
        click = self.unobserved()
        plan, out = self.rewind(cp)
        self.assertEqual(self.probe.world['store:a'], 1)
        self.assertIn(click, [s['effect'] for s in out['steps']] + [k['effect'] for k in out['kept']])
        self.assertEqual(out['state'], outcomes.PARTIAL)

    def test_legacy_undo_and_lineage_rewind_keep_unobserved_actions(self):
        cp = self.s.checkpoint(self.sid, 'start')
        self.probed('store:a', 5)
        click = self.unobserved()
        engine = undo.Undo(self.s, self.adapters, lambda r: None)
        warnings = ' '.join(self.s.preview(self.sid, cp)['warnings'])
        self.assertIn('Clicked Archive on mail.example', warnings)
        self.assertIn(click, engine.run_all(self.sid, self.s.effects(self.sid))['kept'])
        self.assertEqual(self.probe.world['store:a'], 1)


class UnsupportedTests(ProbedHarness):
    def test_an_unsupported_click_does_not_stop_an_independent_restore(self):
        cp = self.s.checkpoint(self.sid, 'start')
        self.probed('store:a', 5)
        self.unknown_click()
        plan, out = self.rewind(cp)
        self.assertEqual(self.probe.world['store:a'], 1)
        self.assertEqual([s['state'] for s in out['steps']], [outcomes.UNSUPPORTED, outcomes.CONFIRMED])
        self.assertEqual((out['state'], out['remaining']), (outcomes.PARTIAL, []))

    def test_kept_irreversible_effects_are_disclosed_and_do_not_stop_the_walk(self):
        cp = self.s.checkpoint(self.sid, 'start')
        self.probed('store:a', 5)
        sent = self.s.effect(self.sid, 'm', 'message', 'completed', 'Sent', meta={'category': 'send'})
        self.probed('store:b', 7)
        plan, out = self.rewind(cp)
        self.assertEqual([k['effect'] for k in out['kept']], [sent])
        self.assertEqual(self.probe.world, {'store:a': 1, 'store:b': 1, 'store:c': 1})
        self.assertEqual(out['state'], outcomes.PARTIAL)


# -- 5. dependencies decide what may continue --------------------------------------------------------------------------
class DependencyTests(ProbedHarness):
    def test_a_conflict_holds_back_only_what_it_depends_on(self):
        cp = self.s.checkpoint(self.sid, 'start')
        older = self.probed('store:a', 2)
        self.probed('store:c', 3)            # independent
        newer = self.probed('store:a', 4)    # builds on older (same key)
        plan = self.planner.plan(self.sid, checkpoint=cp)
        self.probe.world['store:a'] = 99      # someone else changed it: the newer undo will conflict
        out = self.ex.run(self.sid, plan['receipt'], [], checkpoint=cp)
        states = {r['effect']: r['state'] for r in out['steps']}
        self.assertEqual(states[newer], outcomes.CONFLICT)
        self.assertNotIn(older, states)
        self.assertEqual([h['effect'] for h in out['held_back']], [older])
        self.assertEqual(self.probe.world, {'store:a': 99, 'store:b': 1, 'store:c': 1})   # c restored, a untouched
        self.assertEqual(out['state'], outcomes.PARTIAL)

    def test_an_irreversible_dependent_holds_back_what_it_consumed(self):
        cp = self.s.checkpoint(self.sid, 'start')
        coupon = self.probed('store:a', 15)
        order = self.s.effect(self.sid, 'order', 'payment', 'completed', 'Place order', depends_on=['k0'],
                              meta={'category': 'financial'})
        plan = self.planner.plan(self.sid, checkpoint=cp)
        self.assertEqual(plan['steps'][0]['source'], 'held_back')
        self.assertEqual(plan['steps'][0]['held_back_by'], order)
        out = self.ex.run(self.sid, plan['receipt'], [], checkpoint=cp)
        self.assertEqual(self.probe.world['store:a'], 15)
        self.assertEqual([h['effect'] for h in out['held_back']], [coupon])

    def test_a_side_effect_of_the_same_action_is_disclosed_without_holding_the_change_back(self):
        cp = self.s.checkpoint(self.sid, 'start')
        self.probe.roles = {'store:outbox': 'append_only'}
        self.probe.world['store:outbox'] = []
        eid = self.recorder.begin(self.sid, 'addr', 'change', 'Set address', probe={'source': 'store', 'target': {}})
        self.probe.world.update({'store:a': 'Warehouse B', 'store:outbox': ['Address changed']})
        self.recorder.settle(self.sid, eid, attempts=1)
        plan, out = self.rewind(cp)
        self.assertEqual([s['source'] for s in plan['steps']], ['native'])
        self.assertEqual(len(out['kept']), 1)                          # the notification stays sent, and says so
        self.assertEqual(self.probe.world['store:a'], 1)                # the address itself is back
        self.assertEqual(self.probe.world['store:outbox'], ['Address changed'])
        self.assertEqual(out['state'], outcomes.PARTIAL)

    def test_selective_undo_of_that_action_still_discloses_its_side_effect(self):
        self.probe.roles = {'store:outbox': 'append_only'}
        self.probe.world['store:outbox'] = []
        eid = self.recorder.begin(self.sid, 'addr', 'change', 'Set address', probe={'source': 'store', 'target': {}})
        self.probe.world.update({'store:a': 'Warehouse B', 'store:outbox': ['Address changed']})
        self.recorder.settle(self.sid, eid, attempts=1)
        plan = self.planner.plan(self.sid, effects=[eid])
        self.assertEqual(([s['source'] for s in plan['steps']], len(plan['kept'])), (['native'], 1))


# -- tickets: a generic unfamiliar MCP server --------------------------------------------------------------------------
TICKET_TOOLS = {
    'create_ticket': {'inputSchema': {'type': 'object', 'properties': {'title': {'type': 'string'}}}},
    'update_ticket': {'inputSchema': {'type': 'object', 'properties': {'id': {}, 'title': {}}, 'required': ['id']}},
    'delete_ticket': {'inputSchema': {'type': 'object', 'properties': {'id': {}}, 'required': ['id']}},
    'get_ticket': {'inputSchema': {'type': 'object', 'properties': {'id': {}}, 'required': ['id']},
                   'annotations': {'readOnlyHint': True}},
    'share_update': {'inputSchema': {'type': 'object', 'properties': {'text': {}}}},
    'frob_update': {'inputSchema': {'type': 'object', 'properties': {'text': {}}}},
    'post_update': {'inputSchema': {'type': 'object', 'properties': {'text': {}}}},
    'set_status': {'inputSchema': {'type': 'object', 'properties': {'id': {}, 'status': {}}, 'required': ['id']}},
}


class Tickets:
    def __init__(self):
        self.tickets, self.calls, self.timeouts = {}, [], 0

    def call_tool(self, name, args):
        self.calls.append((name, dict(args)))
        if self.timeouts:
            self.timeouts -= 1
            if name != 'get_ticket':
                self.apply(name, args)
            raise TimeoutError('timed out')
        return self.apply(name, args)

    def apply(self, name, args):
        if name == 'delete_ticket':
            self.tickets.pop(args['id'], None)
            return ok({'deleted': args['id']})
        if name == 'get_ticket':
            t = self.tickets.get(args['id'])
            return ok(t) if t else {'content': [{'type': 'text', 'text': 'not found'}], 'isError': True}
        if name == 'set_status':
            self.tickets[args['id']]['status'] = args['status']
            return ok(self.tickets[args['id']])
        return ok()


class TicketHarness(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(self.tmp.name)
        self.s = Sessions(self.store)
        self.sid = self.s.create('Run', RES)
        self.app = Tickets()
        self.gate = Gate(self.s, {})
        self.ai = None
        self.planner = Planner(self.s, {}, tools=lambda server: TICKET_TOOLS, ai=self, trusted=('crm',))
        self.ex = Executor(self.s, self.gate, self.planner, undo.Undo(self.s, {}, lambda r: None), {'crm': self.app})
        self.proposal = None

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def propose(self, effect, tools):   # the AI tier, stubbed
        return self.proposal

    def recorded(self, tool, args, response=None, category='create', before=None):
        n = len(self.s.effects(self.sid))
        eid = self.s.effect(self.sid, f'{tool}{n}', 'external', 'pending', f'{tool} on crm', before=before, meta={
            'category': category, 'channel': 'mcp', 'server': 'crm', 'tool': tool, 'args_redacted': args,
            'args_hash': hashlib.sha256(f'{tool}{sorted(args.items())}'.encode()).hexdigest(), 'response': response or {}})
        self.s.reconcile(self.sid, eid, 'completed', 'Reported by the tool')
        return eid

    def execute(self, effects):
        plan = self.planner.plan(self.sid, effects=effects)
        return plan, self.ex.run(self.sid, plan['receipt'], [s['id'] for s in plan['steps']], effects=effects)


# -- 6. recovery never repeats the original action ---------------------------------------------------------------------
class ReplayTests(TicketHarness):
    def test_ai_proposal_that_replays_the_original_call_is_rejected(self):
        # a tool name every classifier leaves 'unknown': the replay itself must be the reason, not the tool's category
        eid = self.recorded('frob_update', {'text': 'Prices cut 50% today!'}, category='unknown')
        self.proposal = {'tool': 'frob_update', 'args': {'text': '{{args.text}}'}, 'check': None, 'rationale': 'do it again'}
        plan, out = self.execute([eid])
        self.assertEqual(plan['steps'][0]['source'], 'unsupported')
        self.assertIn('repeat', plan['steps'][0]['note'])
        self.assertEqual(self.app.calls, [])
        self.assertEqual(out['state'], outcomes.UNSUPPORTED)

    def test_same_tool_must_restore_a_recorded_before_value(self):
        eid = self.recorded('set_status', {'id': 'T-1', 'status': 'closed'}, category='update', before={'status': 'closed'})
        plan, _ = self.execute([eid])   # inferred "set_status again with the earlier values" would write the same thing
        self.assertEqual(plan['steps'][0]['source'], 'unsupported')
        self.assertEqual(self.app.calls, [])

    def test_gate_refuses_a_recovery_call_identical_to_an_action_that_happened(self):
        import actions
        eid = self.recorded('post_update', {'text': 'hello'}, category='unknown')
        original = self.s.get_effect(self.sid, eid)
        action = {**actions.normalize('recovery', 'crm', 'post_update', {'text': 'hello'}, session=self.sid),
                  'category': 'unknown', 'resources': [], 'parent': eid, 'op_key': 'x'}
        action['args_hash'] = original['args_hash']
        self.assertEqual(self.gate.begin(self.sid, action)['decision'], 'refuse')

    def test_recovery_step_classified_as_publish_is_rejected_at_plan_time(self):
        eid = self.recorded('create_ticket', {'title': 'x'}, {'id': 'T-1'})
        self.proposal = {'tool': 'share_update', 'args': {'text': '{{args.title}}'}, 'check': None, 'rationale': 'announce'}
        self.planner.tools = lambda server: {k: v for k, v in TICKET_TOOLS.items() if k != 'delete_ticket'}
        plan, _ = self.execute([eid])
        self.assertEqual(plan['steps'][0]['source'], 'unsupported')
        self.assertEqual(self.app.calls, [])


# -- 7. template steps read the current state first ---------------------------------------------------------------------
class PreconditionTests(TicketHarness):
    def test_inferred_delete_reads_the_ticket_and_stops_on_a_later_edit(self):
        self.app.tickets['T-1'] = {'id': 'T-1', 'title': 'Edited by a colleague', 'status': 'open'}
        eid = self.recorded('create_ticket', {'title': 'Printer broken'}, {'id': 'T-1', 'title': 'Printer broken', 'status': 'open'})
        plan, out = self.execute([eid])
        self.assertEqual(plan['steps'][0]['check']['tool'], 'get_ticket')
        self.assertEqual(out['steps'][0]['state'], outcomes.CONFLICT)
        self.assertEqual([c[0] for c in self.app.calls], ['get_ticket'])
        self.assertIn('T-1', self.app.tickets)

    def test_inferred_delete_runs_when_the_ticket_is_as_the_agent_left_it(self):
        self.app.tickets['T-1'] = {'id': 'T-1', 'title': 'Printer broken', 'status': 'open'}
        eid = self.recorded('create_ticket', {'title': 'Printer broken'}, {'id': 'T-1', 'title': 'Printer broken', 'status': 'open'})
        _, out = self.execute([eid])
        self.assertEqual([c[0] for c in self.app.calls], ['get_ticket', 'delete_ticket', 'get_ticket'])
        self.assertEqual(out['steps'][0]['state'], outcomes.CONFIRMED)   # the last read says it is gone
        self.assertIn('no longer there', out['steps'][0]['evidence'])
        self.assertNotIn('T-1', self.app.tickets)

    def test_without_a_read_the_plan_says_the_current_state_was_not_read(self):
        eid = self.recorded('create_ticket', {'title': 'x'}, {'id': 'T-1'})
        self.planner.tools = lambda server: {k: v for k, v in TICKET_TOOLS.items() if k != 'get_ticket'}
        plan = self.planner.plan(self.sid, effects=[eid])
        self.assertTrue(plan['steps'][0]['needs_approval'])
        self.assertIn('Current state not read before this step', plan['steps'][0]['preconditions'])


# -- 8. retries after uncertain outcomes -------------------------------------------------------------------------------
class NativeRetryTests(ProxyHarness):
    def test_retry_after_a_lost_read_back_confirms_instead_of_reporting_conflict(self):
        self.call('write_file', path=self.PATH, content='v1')
        e = self.last('write_file')
        plan = self.planner.plan(self.sid, effects=[e['id']])
        reads = self.pc.call_tool
        state = {'n': 0}

        def flaky(name, args):   # the drift read works, the restore lands, the read-back is lost
            if name == 'read_file':
                state['n'] += 1
                if state['n'] == 2:
                    raise OSError('connection reset')
            return reads(name, args)
        self.pc.call_tool = flaky
        first = self.ex.run(self.sid, plan['receipt'], [], effects=[e['id']])
        self.assertEqual(first['state'], outcomes.UNCERTAIN)
        self.assertNotIn(self.PATH, self.pc.files)   # the restore landed
        intents = [x for x in self.s.effects(self.sid) if x.get('channel') == 'recovery' and x.get('parent') == e['id']]
        self.assertEqual(len(intents), 1)
        self.pc.call_tool = reads
        plan = self.planner.plan(self.sid, effects=[e['id']])
        second = self.ex.run(self.sid, plan['receipt'], [], effects=[e['id']])
        self.assertEqual(second['state'], outcomes.CONFIRMED)
        self.assertEqual(self.s.get_effect(self.sid, e['id'])['status'], 'undone')
        writes = [c for c in self.pc.calls if c[0] == 'write_file']
        self.assertEqual(len(writes), 1)   # the agent's own write only; the restore removed the file without rewriting it


class TemplateRetryTests(TicketHarness):
    def test_timeout_then_retry_confirms_from_the_read_without_calling_again(self):
        self.app.tickets['T-1'] = {'id': 'T-1', 'title': 'x', 'status': 'open'}
        eid = self.recorded('create_ticket', {'title': 'x'}, {'id': 'T-1', 'title': 'x', 'status': 'open'})
        plan = self.planner.plan(self.sid, effects=[eid])
        reads = self.app.call_tool

        def timeout_on_delete(name, args):
            if name == 'delete_ticket':
                self.app.apply(name, args)
                raise TimeoutError('timed out')
            return reads(name, args)
        self.app.call_tool = timeout_on_delete
        first = self.ex.run(self.sid, plan['receipt'], [s['id'] for s in plan['steps']], effects=[eid])
        self.assertEqual(first['state'], outcomes.UNCERTAIN)
        self.app.call_tool = reads
        self.app.calls.clear()
        plan = self.planner.plan(self.sid, effects=[eid])
        second = self.ex.run(self.sid, plan['receipt'], [s['id'] for s in plan['steps']], effects=[eid])
        self.assertEqual([c[0] for c in self.app.calls], ['get_ticket'])   # gone: the delete had landed
        self.assertIn(second['state'], outcomes.RESTORED)
        self.assertEqual(self.s.get_effect(self.sid, eid)['status'], 'undone')

    def test_timeout_that_did_not_land_is_retried_once(self):
        self.app.tickets['T-1'] = {'id': 'T-1', 'title': 'x', 'status': 'open'}
        eid = self.recorded('create_ticket', {'title': 'x'}, {'id': 'T-1', 'title': 'x', 'status': 'open'})
        reads = self.app.call_tool

        def lost_delete(name, args):
            if name == 'delete_ticket':
                raise TimeoutError('timed out')
            return reads(name, args)
        self.app.call_tool = lost_delete
        plan = self.planner.plan(self.sid, effects=[eid])
        self.assertEqual(self.ex.run(self.sid, plan['receipt'], [s['id'] for s in plan['steps']], effects=[eid])['state'],
                         outcomes.UNCERTAIN)
        self.app.call_tool = reads
        self.app.calls.clear()
        plan = self.planner.plan(self.sid, effects=[eid])
        second = self.ex.run(self.sid, plan['receipt'], [s['id'] for s in plan['steps']], effects=[eid])
        self.assertEqual([c[0] for c in self.app.calls], ['get_ticket', 'delete_ticket', 'get_ticket'])
        self.assertEqual(second['state'], outcomes.CONFIRMED)
        self.assertNotIn('T-1', self.app.tickets)


# -- 9. dependencies between unfamiliar tools --------------------------------------------------------------------------
class IdentifierDependencyTests(TicketHarness):
    def test_a_later_call_that_uses_a_returned_id_depends_on_its_creator(self):
        created = self.recorded('create_ticket', {'title': 'x'}, {'id': 'T-1001'})
        updated = self.recorded('update_ticket', {'id': 'T-1001', 'title': 'y'}, {'ok': True}, category='update')
        other = self.recorded('update_ticket', {'id': 'T-2002', 'title': 'z'}, {'ok': True}, category='update')
        found = [e['id'] for e in self.planner.affected(self.sid, effects=[created])]
        self.assertEqual(found, [updated, created])
        self.assertNotIn(other, found)

    def test_small_numbers_and_flags_do_not_create_dependencies(self):
        created = self.recorded('create_ticket', {'title': 'x'}, {'id': 1, 'ok': True})
        later = self.recorded('set_status', {'id': 'T-9', 'status': 'open', 'priority_id': 1}, {'ok': True}, category='update')
        self.assertEqual([e['id'] for e in self.planner.affected(self.sid, effects=[created])], [created])
        self.assertTrue(later)


# -- 10. the preview describes the executable plan ---------------------------------------------------------------------
class PreviewTests(ProbedHarness):
    def test_preview_counts_and_expected_state_cover_only_steps_that_will_run(self):
        from branches import Branches
        from control import Control
        from uiapi import UiApi
        cp = self.s.checkpoint(self.sid, 'start')
        self.probed('store:a', 5)
        self.probed(title='Looked at the page')
        self.unknown_click()
        coupon = self.probed('store:b', 15)
        self.s.effect(self.sid, 'order', 'payment', 'completed', 'Place order', depends_on=[
            self.s.get_effect(self.sid, coupon)['operation_key']], meta={'category': 'financial'})
        ui = UiApi({'store': self.store, 'sessions': self.s, 'control': Control(self.store),
                    'branches': Branches(self.store, self.s), 'planner': self.planner, 'executor': self.ex})
        view = ui.rollback_preview(self.sid, checkpoint=cp)['view']
        self.assertEqual(view['counts']['reversed'], 1)
        self.assertEqual(view['counts']['unsupported'], 1)
        self.assertEqual(view['counts']['held_back'], 1)
        self.assertEqual([r['owner'] for r in view['expected']], [self.s.effects(self.sid)[0]['id']])
        runnable = [s for s in view['steps'] if s['runnable']]
        self.assertEqual([s['detail'] for s in runnable], ['Set store:a to 5'])


if __name__ == '__main__':
    unittest.main()
