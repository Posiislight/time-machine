"""After a recovery restored store-probed steps the agent's page is reloaded; outcome banner, run ids and effect titles."""
import json
import tempfile
import unittest

import demo
from branches import Branches
from chat import Chat
from compensations import Compensations
from continuation import Continuation
from control import Control
from core import Store
from sessions import Sessions
from uiapi import UiApi

COMPUTER = {'agent': {'recovery': 'logical', 'state': {'computer': '11111111-2222-3333-4444-555555555555'}}}
STORE = {'source': 'store', 'target': {'paths': ['cart']}}
PAPER10 = {'store:cart:item:paper:qty': 10, 'store:cart:shipping': 'Standard', 'store:cart:address': 'HQ', 'store:cart:total': 539.25}


def cart(**over):
    return {**PAPER10, **over}


class FakeLive:
    def __init__(self, fail=()):
        self.actions, self.fail = [], list(fail)

    def action(self, cid, action):
        self.actions.append((cid, action))
        if self.fail:
            raise ValueError(self.fail.pop(0))
        return {}

    def capture(self, cid):
        return {'image': 'AAAA', 'mime': 'image/jpeg'}


class FakeExecutor:
    """Records a recovery run the way the real executor does, without any service."""
    def __init__(self, sessions, states=None):
        self.sessions, self.states, self.calls = sessions, states, 0

    def run(self, sid, receipt, approvals=(), checkpoint=None, effects=None):
        self.calls += 1
        steps = []
        self.sessions.record(sid, 'recovery_started', {'total': len(effects or [])})
        for eid in effects or []:
            state = (self.states or {}).get(eid, 'Confirmed restored')
            n = f'{eid}:0'
            self.sessions.record(sid, 'recovery_step', {'step': n, 'effect': eid, 'state': state, 'seconds': 0.1})
            if state == 'Confirmed restored':
                self.sessions.verify(sid, eid, 'store', 'service', 'match', [{'key': 'store:cart:item:paper:qty', 'expected': 10, 'actual': 10, 'ok': True}])
                self.sessions.mark_undone(sid, eid, 'Confirmed by Northwind Supply: 1 of 1 values match')
            steps.append({'step': n, 'effect': eid, 'detail': 'x', 'source': 'native', 'state': state, 'evidence': 'ev ' + state})
        self.sessions.record(sid, 'recovery_run', {'state': 'Confirmed restored', 'steps': [[s['step'], s['state']] for s in steps], 'remaining': []})
        return {'steps': steps, 'kept': [], 'state': 'Confirmed restored'}


class StubPlanner:
    def plan(self, sid, checkpoint=None, effects=None):
        return {'session': sid, 'checkpoint': checkpoint, 'steps': [], 'receipt': 'r'}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(self.tmp.name)
        self.sessions = Sessions(self.store)
        self.live = FakeLive()
        self.executor = FakeExecutor(self.sessions)
        self.rt = {'store': self.store, 'sessions': self.sessions, 'control': Control(self.store),
                   'branches': Branches(self.store, self.sessions), 'chat': Chat(self.store),
                   'compensations': Compensations(self.store, self.sessions), 'continuation': Continuation(self.sessions),
                   'planner': StubPlanner(), 'executor': self.executor}
        self.ui = UiApi(self.rt, live=self.live, refresh_wait=0)

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def probed(self, sid, key, detail, before, after, changed, status='completed'):
        eid = self.sessions.effect(sid, key, 'external', status, detail, probe=STORE, before=before, inverse='restore')
        self.sessions.observe(sid, eid, after, changed)
        return eid

    def paper(self, sid, key='k1', detail='The paper field shows 10, so I will type 100.'):
        return self.probed(sid, key, detail, cart(), cart(**{'store:cart:item:paper:qty': 100, 'store:cart:total': 3484.5}),
                           {'store:cart:item:paper:qty': 'state', 'store:cart:total': 'derived'})

    def read_only(self, sid, key='k0'):
        eid = self.sessions.effect(sid, key, 'external', 'completed', 'The page is blank; I will open the shop.', probe=STORE, before=cart())
        self.sessions.observe(sid, eid, cart(), {})
        return eid

    def go(self, sid, effects):
        out = self.ui.recovery_start(sid, 'r', [], None, effects)
        self.ui._jobs[sid]['thread'].join(10)
        return out

    def kinds(self, sid):
        return [e['kind'] for e in self.sessions.state(sid)['events']]


class PageRefreshTests(Base):
    def test_a_restored_store_step_reloads_the_page_on_the_computer(self):
        sid = self.sessions.create('Live', COMPUTER)
        eid = self.paper(sid)
        self.go(sid, [eid])
        self.assertEqual(self.live.actions, [('11111111-2222-3333-4444-555555555555', {'action': 'key', 'text': 'F5'})])
        self.assertIn('page_refreshed', self.kinds(sid))
        self.assertNotIn('page_refresh_failed', self.kinds(sid))

    def test_computer_may_also_come_from_the_computer_resource(self):
        sid = self.sessions.create('Live', {'computer': {'recovery': 'logical', 'state': {'id': 'cccccccc-2222-3333-4444-555555555555'}}})
        eid = self.paper(sid)
        self.go(sid, [eid])
        self.assertEqual(self.live.actions[0][0], 'cccccccc-2222-3333-4444-555555555555')

    def test_no_refresh_when_nothing_was_restored(self):
        sid = self.sessions.create('Live', COMPUTER)
        eid = self.paper(sid)
        self.executor.states = {eid: 'Failed'}
        out = self.ui.recovery_start(sid, 'r', [], None, [eid])
        self.ui._jobs[sid]['thread'].join(10)
        self.assertEqual(self.live.actions, [])
        self.assertTrue(out['started'])

    def test_no_refresh_when_the_restored_step_was_not_store_probed(self):
        sid = self.sessions.create('Live', COMPUTER)
        eid = self.sessions.effect(sid, 'plain', 'external', 'completed', 'Scrolled', undo={'actions': []}, inverse='recipe')
        self.go(sid, [eid])
        self.assertEqual(self.live.actions, [])

    def test_no_refresh_without_a_computer(self):
        sid = self.sessions.create('No computer', {'agent': {'recovery': 'logical', 'state': {}}})
        eid = self.paper(sid)
        self.go(sid, [eid])
        self.assertEqual(self.live.actions, [])
        self.assertNotIn('page_refresh_failed', self.kinds(sid))

    def test_no_refresh_for_recorded_demo_sessions(self):
        sid = demo.play(self.sessions, self.rt['branches'], 'shopping', self.rt['compensations'])
        self.sessions.state(sid)['document']['resources']['agent'] = COMPUTER['agent']
        self.assertTrue(self.ui._is_demo(sid))
        self.assertEqual(self.ui.refresh_after(sid, {'steps': [{'effect': self.sessions.effects(sid)[0]['id'], 'state': 'Confirmed restored'}]}), None)
        self.assertEqual(self.live.actions, [])

    def test_ctrl_r_is_the_fallback_when_f5_is_refused(self):
        sid = self.sessions.create('Live', COMPUTER)
        self.live.fail = ['Maritime HTTP 400']
        eid = self.paper(sid)
        self.go(sid, [eid])
        self.assertEqual([a['text'] for _, a in self.live.actions], ['F5', 'ctrl+r'])
        self.assertIn('page_refreshed', self.kinds(sid))

    def test_a_failing_refresh_never_changes_the_recovery_result(self):
        sid = self.sessions.create('Live', COMPUTER)
        self.live.fail = ['Cannot reach Maritime', 'Cannot reach Maritime']
        eid = self.paper(sid)
        self.go(sid, [eid])
        result = self.ui.recovery_result(sid)
        self.assertIsNone(result['error'])
        self.assertEqual(result['result']['state'], 'Confirmed restored')
        self.assertEqual(result['report']['state'], 'Confirmed restored')
        failed = [e for e in self.sessions.state(sid)['events'] if e['kind'] == 'page_refresh_failed']
        self.assertEqual(len(failed), 1)
        self.assertIn('Cannot reach Maritime', json.loads(failed[0]['detail'])['reason'])
        self.assertEqual(self.sessions.get_effect(sid, eid)['status'], 'undone')

    def test_reload_route_refreshes_and_reports(self):
        sid = self.sessions.create('Live', COMPUTER)
        self.assertEqual(self.ui.live_refresh(sid), {'ok': True, 'reason': None})
        self.live.fail = ['nope', 'nope']
        out = self.ui.live_refresh(sid)
        self.assertFalse(out['ok'])
        self.assertIn('nope', out['reason'])
        empty = self.sessions.create('None', {'agent': {'recovery': 'logical', 'state': {}}})
        self.assertFalse(self.ui.live_refresh(empty)['ok'])


class RunIdentityTests(Base):
    def test_start_returns_a_run_id_and_the_result_carries_it(self):
        sid = self.sessions.create('Live', COMPUTER)
        eid = self.paper(sid)
        out = self.go(sid, [eid])
        self.assertTrue(out['run'])
        self.assertEqual(self.ui.recovery_result(sid)['run_id'], out['run'])

    def test_a_second_run_gets_a_different_id(self):
        sid = self.sessions.create('Live', COMPUTER)
        a, b = self.paper(sid, 'a'), self.paper(sid, 'b')
        first = self.go(sid, [a])
        second = self.go(sid, [b])
        self.assertNotEqual(first['run'], second['run'])
        self.assertEqual(self.ui.recovery_result(sid)['run_id'], second['run'])

    def test_a_run_that_failed_to_start_shows_its_error_and_no_old_report(self):
        sid = self.sessions.create('Live', COMPUTER)
        a = self.paper(sid, 'a')
        self.go(sid, [a])
        self.assertIsNotNone(self.ui.recovery_result(sid)['report'])
        boom = self.executor

        def fail(*args, **kwargs):
            raise ValueError('Session changed. Review a fresh recovery plan.')
        boom.run = fail
        self.go(sid, [self.paper(sid, 'b')])
        result = self.ui.recovery_result(sid)
        self.assertEqual(result['error'], 'Session changed. Review a fresh recovery plan.')
        self.assertIsNone(result['report'])

    def test_evidence_never_comes_from_another_run(self):
        sid = self.sessions.create('Live', COMPUTER)
        a = self.paper(sid, 'a')
        self.go(sid, [a])
        # the in-memory result of the job is from some other run: it must not supply the evidence text
        self.ui._jobs[sid]['result'] = {'steps': [{'step': 'zzz:0', 'effect': a, 'detail': 'x', 'source': 'unsupported', 'state': 'Unsupported',
                                                   'evidence': 'No way to reverse this action was found; a person may need to undo it in the app'}],
                                        'kept': [], 'state': 'Unsupported'}
        report = self.ui.recovery_result(sid)['report']
        texts = ' '.join(str(e['text']) for e in report['evidence'])
        self.assertNotIn('No way to reverse', texts)
        self.assertEqual([e['state'] for e in report['evidence']], ['Confirmed restored'])


class OutcomeTests(Base):
    def test_banner_says_what_was_undone_in_plain_words(self):
        sid = self.sessions.create('Live', COMPUTER)
        eid = self.paper(sid)
        self.assertIsNone(self.ui.session(sid)['outcome'])
        self.go(sid, [eid])
        outcome = self.ui.session(sid)['outcome']
        self.assertEqual(outcome['tone'], 'ok')
        self.assertEqual(outcome['text'], 'Undone: Paper quantity is back to 10 (checked in the store)')
        self.assertEqual(outcome['refreshed'], True)
        self.assertEqual(self.ui.recovery_result(sid)['report']['outcome']['text'], outcome['text'])

    def test_banner_names_each_changed_field_and_skips_derived_totals(self):
        sid = self.sessions.create('Live', COMPUTER)
        ship = self.probed(sid, 's', 'x', cart(), cart(**{'store:cart:shipping': 'Next-day'}), {'store:cart:shipping': 'state', 'store:cart:total': 'derived'})
        addr = self.probed(sid, 'a', 'y', cart(), cart(**{'store:cart:address': 'Warehouse B'}), {'store:cart:address': 'state'})
        self.go(sid, [addr, ship])
        text = self.ui.session(sid)['outcome']['text']
        self.assertIn('Delivery address is back to HQ', text)
        self.assertIn('Shipping is back to Standard', text)
        self.assertNotIn('total', text.lower())

    def test_banner_warns_when_a_step_was_not_undone_or_the_reload_failed(self):
        sid = self.sessions.create('Live', COMPUTER)
        eid = self.paper(sid)
        self.live.fail = ['down', 'down']
        self.go(sid, [eid])
        outcome = self.ui.session(sid)['outcome']
        self.assertEqual(outcome['refreshed'], False)
        sid2 = self.sessions.create('Live2', COMPUTER)
        e2 = self.paper(sid2)
        self.executor.states = {e2: 'Failed'}
        self.go(sid2, [e2])
        out2 = self.ui.session(sid2)['outcome']
        self.assertEqual(out2['tone'], 'warn')
        self.assertTrue(out2['text'].startswith('Still in effect'))
        self.assertIn('Paper quantity', out2['text'])


class TitleTests(Base):
    def titles(self, sid):
        return {e['id']: e['title'] for e in self.ui.session(sid)['effects']}

    def test_store_steps_are_titled_from_what_actually_changed(self):
        sid = self.sessions.create('Live', COMPUTER)
        read = self.read_only(sid)
        paper = self.paper(sid)
        ship = self.probed(sid, 's', 'r', cart(), cart(**{'store:cart:shipping': 'Next-day'}), {'store:cart:shipping': 'state', 'store:cart:total': 'derived'})
        addr = self.probed(sid, 'a', 'r', cart(), cart(**{'store:cart:address': 'Warehouse B'}), {'store:cart:address': 'state'})
        titles = self.titles(sid)
        self.assertEqual(titles[read], 'Looked at the page / navigated')
        self.assertEqual(titles[paper], 'Changed Paper quantity 10 → 100')
        self.assertEqual(titles[ship], 'Set Shipping to Next-day')
        self.assertEqual(titles[addr], 'Set Delivery address to Warehouse B')
        row = next(e for e in self.ui.session(sid)['effects'] if e['id'] == paper)
        self.assertTrue(row['description'].startswith('The paper field'))   # the agent's reasoning stays available

    def test_other_actions_keep_their_description_as_title(self):
        sid = self.sessions.create('Live', COMPUTER)
        eid = self.sessions.effect(sid, 'x', 'external', 'completed', 'Scrolled down')
        self.assertEqual(self.titles(sid)[eid], 'Scrolled down')

    def test_action_detail_has_title_and_reasoning(self):
        sid = self.sessions.create('Live', COMPUTER)
        eid = self.paper(sid)
        detail = self.ui.action(sid, eid)
        self.assertEqual(detail['title'], 'Changed Paper quantity 10 → 100')
        self.assertTrue(detail['reasoning'].startswith('The paper field'))


class PositionTests(Base):
    def test_position_is_the_last_step_still_in_effect(self):
        sid = self.sessions.create('Live', COMPUTER)
        self.assertEqual(self.ui.session(sid)['position'], {'seq': 0, 'effect': None, 'checkpoint': None, 'title': None})
        a, b, c = self.read_only(sid), self.paper(sid), self.probed(sid, 's', 'r', cart(), cart(**{'store:cart:shipping': 'Next-day'}), {'store:cart:shipping': 'state'})
        pos = self.ui.session(sid)['position']
        self.assertEqual((pos['seq'], pos['effect'], pos['title']), (3, c, 'Set Shipping to Next-day'))
        self.go(sid, [c, b])   # undoing the newest two moves the position back to the read-only step
        pos = self.ui.session(sid)['position']
        self.assertEqual((pos['seq'], pos['effect']), (1, a))

    def test_a_middle_step_undone_does_not_move_the_position(self):
        sid = self.sessions.create('Live', COMPUTER)
        b = self.paper(sid)
        c = self.probed(sid, 's', 'r', cart(), cart(**{'store:cart:shipping': 'Next-day'}), {'store:cart:shipping': 'state'})
        self.go(sid, [b])
        self.assertEqual(self.ui.session(sid)['position']['effect'], c)

    def test_failed_steps_are_not_in_effect(self):
        sid = self.sessions.create('Live', COMPUTER)
        a = self.paper(sid)
        self.sessions.effect(sid, 'bad', 'external', 'not_completed', 'Rejected')
        self.assertEqual(self.ui.session(sid)['position']['effect'], a)

    def test_a_rewind_branch_sits_at_its_checkpoint(self):
        sid = self.sessions.create('Live', COMPUTER)
        a = self.paper(sid, 'a')
        cp = self.sessions.checkpoint(sid, 'After the first change')
        self.paper(sid, 'b')
        self.assertEqual(self.ui.session(sid)['position']['seq'], 2)
        self.assertEqual(self.ui.session(sid)['position']['checkpoint'], None)
        branch = self.sessions.rewind(sid, cp, self.sessions.preview(sid, cp)['receipt'], True)
        pos = self.ui.session(branch)['position']
        self.assertEqual((pos['seq'], pos['effect'], pos['checkpoint']), (1, a, cp))


class RewindTests(Base):
    def shipping(self, sid, key='s'):
        return self.probed(sid, key, 'r', cart(), cart(**{'store:cart:shipping': 'Next-day'}), {'store:cart:shipping': 'state'})

    def rewinds(self, sid):
        return self.ui.session(sid)['rewinds']

    def test_no_rewind_before_any_undo(self):
        sid = self.sessions.create('Live', COMPUTER)
        self.paper(sid)
        self.assertEqual(self.rewinds(sid), [])

    def test_undoing_the_newest_steps_moves_back_from_where_you_were(self):
        sid = self.sessions.create('Live', COMPUTER)
        self.read_only(sid)
        b, c = self.paper(sid), self.shipping(sid)
        self.go(sid, [c, b])
        [r] = self.rewinds(sid)
        self.assertEqual((r['from'], r['to'], r['target'], r['steps'], r['current'], r['latest']), (3, 1, 1, [2, 3], True, True))
        self.assertEqual(r['titles'], ['Changed Paper quantity 10 → 100', 'Set Shipping to Next-day'])
        self.assertTrue(r['time'])

    def test_undoing_a_middle_step_is_a_rollback_that_keeps_the_newest_step(self):
        sid = self.sessions.create('Live', COMPUTER)
        b = self.paper(sid)
        self.shipping(sid)
        self.go(sid, [b])
        [r] = self.rewinds(sid)
        self.assertEqual((r['from'], r['to'], r['target'], r['steps']), (2, 2, 0, [1]))

    def test_each_recovery_run_is_its_own_rollback(self):
        sid = self.sessions.create('Live', COMPUTER)
        b, c = self.paper(sid), self.shipping(sid)
        self.go(sid, [b])
        self.go(sid, [c])
        first, second = self.rewinds(sid)
        self.assertEqual((first['steps'], first['latest'], first['current']), ([1], False, True))
        self.assertEqual((second['steps'], second['latest'], second['current'], second['to']), ([2], True, True, 0))

    def test_a_rollback_stops_being_current_once_the_agent_acts_again(self):
        sid = self.sessions.create('Live', COMPUTER)
        self.read_only(sid)
        b = self.paper(sid)
        self.go(sid, [b])
        self.shipping(sid)
        [r] = self.rewinds(sid)
        self.assertEqual((r['from'], r['to'], r['current']), (2, 1, False))

    def test_a_rewind_to_a_checkpoint_names_it(self):
        sid = self.sessions.create('Live', COMPUTER)
        cp = self.sessions.checkpoint(sid, 'Before the task')
        b = self.paper(sid)
        self.sessions.record(sid, 'recovery_started', {'total': 1, 'checkpoint': cp})
        self.sessions.mark_undone(sid, b, 'checked')
        [r] = self.rewinds(sid)
        self.assertEqual((r['from'], r['to'], r['target'], r['checkpoint'], r['checkpoint_id']), (1, 0, 0, 'C1', cp))


class ForwardApiTests(Base):
    """Roll forward through the UI API: preview, run in the background, and the move it leaves on the timeline."""
    def setUp(self):
        super().setUp()
        from fakes import FakeProbe
        self.world = FakeProbe(world=cart(), roles={'store:cart:total': 'derived'})
        self.rt['adapters'] = {'store': self.world}

    def shipping(self, sid, key='s'):
        return self.probed(sid, key, 'r', cart(), cart(**{'store:cart:shipping': 'Next-day'}), {'store:cart:shipping': 'state'})

    def forward(self, sid, checkpoint=None, effects=None):
        receipt = self.ui.forward_preview(sid, checkpoint, effects)['plan']['receipt']
        out = self.ui.forward_start(sid, receipt, checkpoint, effects)
        self.ui._forwards[sid]['thread'].join(10)
        return out

    def test_preview_lists_steps_and_checkpoints_to_go_forward_to(self):
        sid = self.sessions.create('Live', COMPUTER)
        cp = self.sessions.checkpoint(sid, 'Start')
        c = self.shipping(sid)
        self.go(sid, [c])
        view = self.ui.forward_preview(sid)['view']
        self.assertEqual([(s['seq'], s['source'], s['title']) for s in view['steps']], [(1, 'native', 'Set Shipping to Next-day')])
        self.assertEqual(view['runnable'], 1)
        self.assertEqual(view['targets'], [])   # C1 sits before every undone step: nothing to put back before it
        self.assertEqual(self.ui.forward_preview(sid, None, [c])['view']['steps'][0]['how'], 'store:cart:shipping ← Next-day')
        del cp

    def test_roll_forward_puts_the_step_back_and_marks_the_timeline(self):
        sid = self.sessions.create('Live', COMPUTER)
        self.read_only(sid)
        c = self.shipping(sid)
        self.go(sid, [c])
        self.assertFalse(self.ui.session(sid)['forwarding'])
        out = self.forward(sid)
        self.assertTrue(out['started'])
        self.assertEqual(self.world.world['store:cart:shipping'], 'Next-day')
        data = self.ui.session(sid)
        self.assertEqual(next(e['status'] for e in data['effects'] if e['id'] == c), 'completed')
        self.assertEqual(data['position']['seq'], 2)
        back, fwd = data['rewinds']
        self.assertEqual((back['kind'], back['latest']), ('back', False))
        self.assertEqual((fwd['kind'], fwd['from'], fwd['to'], fwd['target'], fwd['steps'], fwd['current'], fwd['latest']),
                         ('forward', 1, 2, 2, [2], True, True))
        result = self.ui.forward_result(sid)
        self.assertEqual((result['running'], result['error'], result['result']['state']), (False, None, 'Confirmed restored'))
        self.assertEqual([s['state'] for s in result['steps']], ['Confirmed restored'])
        self.assertIn('redone', [e['kind'] for e in self.ui.audit(sid)['events']])

    def test_a_blocked_roll_forward_reports_why(self):
        sid = self.sessions.create('Live', COMPUTER)
        c = self.shipping(sid)
        self.go(sid, [c])
        receipt = self.ui.forward_preview(sid)['plan']['receipt']
        self.world.world['store:cart:shipping'] = 'Pickup'   # changed after the rollback
        self.ui.forward_start(sid, receipt)
        self.ui._forwards[sid]['thread'].join(10)
        result = self.ui.forward_result(sid)
        self.assertIn('Session changed', result['error'])
        self.assertEqual(self.world.world['store:cart:shipping'], 'Pickup')


if __name__ == '__main__':
    unittest.main()
