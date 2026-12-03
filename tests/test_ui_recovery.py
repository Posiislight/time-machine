"""Recovery screens' backend: preview view, demo simulator, progress, report, irreversible info, compare."""
import tempfile
import unittest

import demo
import outcomes
from branches import Branches
from chat import Chat
from compensations import Compensations
from continuation import Continuation
from control import Control
from core import Store
from planner import Planner
from sessions import Sessions
from uiapi import UiApi, order_fields


class RealExecutorGuard:
    """Stands in for the real executor: a demo session must never reach it."""
    def __init__(self):
        self.calls = []

    def run(self, *args, **kwargs):
        self.calls.append(args)
        raise AssertionError('The real executor must not run for a recorded demo')


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(self.tmp.name)
        self.sessions = Sessions(self.store)
        self.guard = RealExecutorGuard()
        self.rt = {'store': self.store, 'sessions': self.sessions, 'control': Control(self.store),
                   'branches': Branches(self.store, self.sessions), 'chat': Chat(self.store),
                   'compensations': Compensations(self.store, self.sessions), 'continuation': Continuation(self.sessions),
                   'planner': Planner(self.sessions, {}), 'executor': self.guard}
        self.ui = UiApi(self.rt)
        self.ui._demo = demo.Recovery(self.sessions, self.rt['planner'], self.rt['control'], self.rt['continuation'], delay=0)

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def play(self, scenario):
        return demo.play(self.sessions, self.rt['branches'], scenario, self.rt['compensations'])

    def checkpoint(self, sid, ordinal):
        return self.rt['branches'].checkpoints(sid)[ordinal - 1]['id']

    def run_recovery(self, sid, **target):
        preview = self.ui.rollback_preview(sid, **target)
        self.ui.recovery_start(sid, preview['plan']['receipt'], [], target.get('checkpoint'), target.get('effects'))
        self.ui._jobs[sid]['thread'].join(10)
        return self.ui.recovery_result(sid)


class PreviewTests(Base):
    def test_preview_of_a_checkpoint_lists_steps_newest_first_and_what_stays(self):
        sid = self.play('shopping')
        view = self.ui.rollback_preview(sid, checkpoint=self.checkpoint(sid, 2))['view']
        self.assertEqual([s['seq'] for s in view['steps']], [11, 9, 8, 7, 6])
        self.assertEqual(view['steps'][2]['reversibility'], 'conditional')
        self.assertEqual({u['seq'] for u in view['unchanged']}, {10, 12})
        self.assertEqual(view['target']['ordinal'], 2)
        self.assertEqual(view['target']['after']['seq'], 5)
        self.assertEqual(view['counts']['conditional'], 1)
        fields = {r['field']: r for r in view['expected']}
        self.assertEqual((fields['Paper qty']['now'], fields['Paper qty']['after']), ('100', '10'))
        self.assertEqual(fields['Deliver to']['tone'], 'warn')
        names = [r['field'] for r in view['expected']]
        self.assertLess(names.index('Paper qty'), names.index('Line total'))   # the field the action is about comes first
        self.assertIn('Coupon', {r['field'] for r in view['expected_same']})
        self.assertTrue(view['demo'])

    def test_selective_preview_includes_dependents(self):
        sid = self.play('workplace')
        board = self.sessions.effects(sid)
        owner = next(e for e in board if e['detail'].startswith('Reassign PRJ-114'))
        view = self.ui.rollback_preview(sid, effects=[owner['id']])['view']
        self.assertIn(owner['id'], [s['effect'] for s in view['steps']])
        self.assertEqual(view['selected'], [{'effect': owner['id'], 'seq': 3}])

    def test_irreversible_effects_are_kept_not_reversed(self):
        sid = self.play('irreversible')
        view = self.ui.rollback_preview(sid, checkpoint=self.checkpoint(sid, 1))['view']
        self.assertEqual([k['seq'] for k in view['kept']], [5, 3])   # newest first, like the steps
        self.assertEqual(view['counts']['irreversible'], 2)

    def test_field_order_puts_the_changed_field_first(self):
        self.assertEqual(order_fields(['Cart total', 'Line total', 'Paper qty'], 'Change paper quantity 10 → 100')[0], 'Paper qty')
        self.assertEqual(order_fields(['A', 'B'], 'nothing'), ['A', 'B'])


class ActionDetailTests(Base):
    def test_action_has_a_narrative_order_and_the_demo_flag(self):
        sid = self.play('shopping')
        flagged = next(e for e in self.ui.session(sid)['effects'] if e['description'].startswith('Change paper quantity'))
        self.assertTrue(flagged['flagged'])
        detail = self.ui.action(sid, flagged['id'])
        self.assertEqual(detail['order'][0], 'Paper qty')
        self.assertIn('Paper qty went from 10 to 100', detail['narrative'])
        self.assertIn('northwind-supply.com', detail['narrative'])
        self.assertTrue(detail['flag'])
        self.assertIsNone(detail['irreversible'])

    def test_irreversible_action_explains_why_and_what_stays(self):
        sid = self.play('irreversible')
        sent = next(e for e in self.ui.session(sid)['effects'] if e['reversibility'] == 'irreversible')
        detail = self.ui.action(sid, sent['id'])
        self.assertIn('mail server', detail['irreversible']['why'])
        self.assertTrue(detail['irreversible']['stays'])
        self.assertIsNone(detail['irreversible']['acknowledged'])
        self.ui.acknowledge_irreversible(sid, sent['id'], 'Seen')
        self.assertEqual(self.ui.action(sid, sent['id'])['irreversible']['acknowledged']['note'], 'Seen')
        self.assertEqual(self.ui.audit(sid)['events'][-1]['kind'], 'irreversible_acknowledged')


class DemoRecoveryTests(Base):
    def test_a_demo_recovery_never_reaches_the_real_executor_and_can_end_partial(self):
        sid = self.play('conflict')   # the scripted 409 lives in its own scenario, so Shopping's own rewind path succeeds
        out = self.run_recovery(sid, checkpoint=self.checkpoint(sid, 2))
        self.assertEqual(self.guard.calls, [])
        self.assertEqual(out['result']['state'], outcomes.PARTIAL)
        report = out['report']
        self.assertEqual(report['state'], outcomes.PARTIAL)
        self.assertEqual(report['tone'], 'warn')
        self.assertEqual([f['seq'] for f in report['failed']], [8])
        self.assertEqual(report['failed'][0]['http'], '409 Conflict')
        self.assertEqual(report['failed'][0]['order'], 3)
        self.assertEqual(report['operations'], {'done': 4, 'total': 5})   # like the real executor, independent steps continue
        results = {r['field']: r['result'] for r in report['rows']}
        self.assertEqual(results['Deliver to'], 'mismatch')
        self.assertEqual(results['Shipping'], 'match')
        self.assertEqual(results['Paper qty'], 'match')   # #07 does not depend on the refused #08
        self.assertEqual({o['key'] for o in report['options']}, {'retry', 'handoff', 'accept'})
        statuses = {e['detail']: e['status'] for e in self.sessions.effects(sid)}
        self.assertEqual(statuses['Proceed to checkout'], 'undone')
        self.assertEqual(statuses['Set delivery address to Warehouse B'], 'completed')

    def test_a_clean_demo_recovery_is_verified(self):
        sid = self.play('workplace')
        out = self.run_recovery(sid, checkpoint=self.checkpoint(sid, 1))
        report = out['report']
        self.assertEqual(report['state'], outcomes.CONFIRMED)
        self.assertEqual(report['tone'], 'ok')
        self.assertTrue(report['headline'].startswith('Simulated restore of C1'))
        self.assertTrue(report['simulated'])
        self.assertEqual((report['counts']['mismatch'], report['counts']['unverified']), (0, 0))
        self.assertEqual(report['failed'], [])
        self.assertGreater(report['counts']['match'], 0)

    def test_selective_demo_recovery_reverses_only_the_action_and_its_dependents(self):
        sid = self.play('shopping')
        qty = next(e for e in self.sessions.effects(sid) if e['detail'].startswith('Change paper quantity'))
        view = self.ui.rollback_preview(sid, effects=[qty['id']])['view']
        self.assertEqual([s['seq'] for s in view['steps']], [11, 9, 7])   # #08 shares no state, so it is left alone
        out = self.run_recovery(sid, effects=[qty['id']])
        self.assertEqual(out['report']['state'], outcomes.CONFIRMED)
        self.assertTrue(out['report']['headline'].startswith('Simulated restore of the selected actions'))
        self.assertEqual(self.guard.calls, [])

    def test_progress_lists_planned_steps_as_queued_with_field_chips(self):
        sid = self.play('conflict')
        preview = self.ui.rollback_preview(sid, checkpoint=self.checkpoint(sid, 2))
        self.ui._demo.delay = 0.4
        self.ui.recovery_start(sid, preview['plan']['receipt'], [], self.checkpoint(sid, 2), None)
        try:
            for _ in range(100):
                running = self.ui.progress(sid)
                if running['running']:
                    break
                self.ui._jobs[sid]['thread'].join(0.02)
            self.assertEqual(running['total'], 5)
            self.assertEqual(len(running['steps']), 5)
            self.assertEqual(running['steps'][0]['seq'], 11)
            self.assertIn('queued', {s['state'] for s in running['steps']})
            self.assertEqual({f['state'] for f in running['fields']} - {'verified', 'running', 'pending'}, set())
        finally:
            self.ui._jobs[sid]['thread'].join(10)
        done = self.ui.progress(sid)
        self.assertTrue(done['finished'])
        self.assertEqual(done['failed'], 1)
        self.assertEqual(done['queued'], 0)    # a finished run has nothing waiting
        self.assertEqual(done['not_run'], 0)   # independent steps after the refusal still ran

    def test_stale_receipt_is_refused(self):
        sid = self.play('workplace')
        cp = self.checkpoint(sid, 1)
        receipt = self.ui.rollback_preview(sid, checkpoint=cp)['plan']['receipt']
        self.sessions.record(sid, 'note', {})
        with self.assertLogs('uiapi', 'ERROR'):
            self.ui.recovery_start(sid, receipt, [], cp, None)
            self.ui._jobs[sid]['thread'].join(10)
        self.assertIn('Session changed', self.ui.recovery_result(sid)['error'])

    def test_accepting_a_discrepancy_needs_a_note_and_is_audited(self):
        sid = self.play('conflict')
        self.run_recovery(sid, checkpoint=self.checkpoint(sid, 2))
        with self.assertRaises(ValueError):
            self.ui.accept_discrepancy(sid, ' ')
        self.ui.accept_discrepancy(sid, 'Keep Warehouse B saved')
        self.ui.recovery_handoff(sid)
        kinds = [e['kind'] for e in self.ui.audit(sid)['events']]
        self.assertIn('discrepancy_accepted', kinds)
        self.assertIn('recovery_handed_off', kinds)
        self.assertEqual(self.ui.audit(sid)['events'][kinds.index('discrepancy_accepted')]['detail']['note'], 'Keep Warehouse B saved')

    def test_an_abort_between_steps_stops_the_demo_run(self):
        sid = self.play('workplace')
        cp = self.checkpoint(sid, 1)
        preview = self.ui.rollback_preview(sid, checkpoint=cp)
        self.ui.abort(sid)
        self.ui.recovery_start(sid, preview['plan']['receipt'], [], cp, None)
        self.ui._jobs[sid]['thread'].join(10)
        self.assertEqual(self.ui.recovery_result(sid)['result']['interrupted'], 'aborted')
        self.assertEqual(self.ui.recovery_result(sid)['report']['interrupted'], 'aborted')


class BranchTests(Base):
    def test_restore_branch_returns_the_view_and_activation_queues_the_prompt(self):
        sid = self.play('shopping')
        out = self.ui.create_branch(sid, 'fix-qty', self.checkpoint(sid, 2), 'Keep paper at 10.', 'restore')
        self.assertTrue(out['view']['steps'])
        self.assertEqual(self.guard.calls, [])
        self.ui.activate_branch(sid, 'fix-qty')
        self.assertIn('Keep paper at 10.', self.rt['continuation'].take(sid))
        self.assertEqual(next(b for b in self.ui.branches(sid)['branches'] if b['name'] == 'fix-qty')['status'], 'active')
        with self.assertRaises(ValueError):
            self.ui.activate_branch(sid, 'main')

    def test_compare_adds_final_state_duration_and_irreversible_effects(self):
        sid = self.play('irreversible')
        cp = self.checkpoint(sid, 1)
        self.ui.create_branch(sid, 'other', cp, '', 'only')
        out = self.ui.compare(sid, 'main', 'other')
        self.assertEqual(out['fork']['checkpoint'], 'C1')
        self.assertEqual(out['a']['actions'], 6)
        self.assertEqual([e['seq'] for e in out['a']['irreversible_effects']], [3, 5])
        self.assertGreater(out['a']['duration'], 0)
        self.assertEqual(out['b']['irreversible_effects'], [])
        self.assertEqual(out['a']['final']['Order'], 'NW-48213 placed')
        self.assertIn('Order', {d['field'] for d in out['a']['diff']})
        self.assertEqual(out['b']['diff'], [])
        self.assertTrue(all('seq' in e and 'shared' in e for e in out['a']['effects']))


if __name__ == '__main__':
    unittest.main()
