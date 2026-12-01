import json
import tempfile
import threading
import unittest
import unittest.mock

from branches import Branches
from chat import Chat
from compensations import Compensations
from continuation import Continuation
from control import Control
from core import Store
from sessions import Sessions
from uiapi import UiApi

RES = {'agent': {'recovery': 'logical', 'state': {}}}
COMPUTER = {'agent': {'recovery': 'logical', 'state': {'computer': '11111111-2222-3333-4444-555555555555'}}}


class StubPlanner:
    def __init__(self):
        self.calls = []

    def plan(self, sid, checkpoint=None, effects=None):
        self.calls.append((sid, checkpoint, effects))
        return {'session': sid, 'checkpoint': checkpoint, 'steps': [], 'receipt': 'r'}


class StubExecutor:
    def __init__(self):
        self.calls, self.gate, self.release = [], threading.Event(), threading.Event()
        self.release.set()

    def run(self, sid, receipt, approvals=(), checkpoint=None, effects=None):
        self.calls.append(sid)
        self.gate.set()
        self.release.wait(5)
        return {'state': 'Confirmed restored', 'steps': []}


class StubLive:
    def __init__(self):
        self.captured, self.suggested = [], []

    def capture(self, cid):
        self.captured.append(cid)
        return {'image': 'AAAA', 'mime': 'image/jpeg'}

    def suggest(self, cid, task):
        self.suggested.append((cid, task))
        return {'explanation': 'x', 'action': {'action': 'left_click', 'coordinate': [1, 2]}}


class UiApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(self.tmp.name)
        self.sessions = Sessions(self.store)
        self.planner, self.executor, self.live = StubPlanner(), StubExecutor(), StubLive()
        self.rt = {'store': self.store, 'sessions': self.sessions, 'control': Control(self.store),
                   'branches': Branches(self.store, self.sessions), 'chat': Chat(self.store),
                   'compensations': Compensations(self.store, self.sessions), 'continuation': Continuation(self.sessions),
                   'planner': self.planner, 'executor': self.executor}
        self.ui = UiApi(self.rt, live=self.live)

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def make(self, title, url=None, resources=RES):
        sid = self.sessions.create(title, resources)
        if url:
            self.sessions.effect(sid, 'k-' + title, 'external', 'completed', 'Opened page', meta={'resources': [url]})
        return sid

    def row(self, sid):
        return next(s for s in self.ui.sessions()['sessions'] if s['id'] == sid)

    def test_status_derivation(self):
        sid = self.make('A')
        self.assertEqual(self.row(sid)['status'], 'running')
        self.assertEqual(self.row(sid)['recovery'], 'Not needed')
        self.rt['control'].set(sid, 'paused')
        self.assertEqual(self.row(sid)['status'], 'paused')
        self.rt['control'].set(sid, 'stopped')
        self.assertEqual(self.row(sid)['status'], 'idle')
        self.rt['control'].set(sid, 'running')
        self.sessions.record(sid, 'recovery_started', {'total': 2})
        self.assertEqual(self.row(sid)['status'], 'recovering')
        self.sessions.record(sid, 'recovery_run', {'state': 'Partially restored', 'steps': [], 'remaining': ['x']})
        self.assertEqual(self.row(sid)['status'], 'awaiting review')
        self.assertEqual(self.row(sid)['recovery'], 'Partially restored')
        self.sessions.record(sid, 'recovery_started', {'total': 1})
        self.sessions.record(sid, 'recovery_run', {'state': 'Confirmed restored', 'steps': [], 'remaining': []})
        self.assertEqual(self.row(sid)['status'], 'running')
        self.assertEqual(self.row(sid)['recovery'], 'Confirmed restored')

    def test_counts_filter_and_websites(self):
        a = self.make('Shop one', 'https://shop.example/cart')
        b = self.make('Shop two', 'https://shop.example/pay')
        c = self.make('Mail', 'https://mail.example/inbox')
        self.sessions.record(c, 'recovery_run', {'state': 'Failed', 'steps': [], 'remaining': []})
        out = self.ui.sessions()
        self.assertEqual(out['counts'], {'all': 3, 'running': 2, 'attention': 1, 'archived': 0})
        self.assertEqual({w['host']: w['count'] for w in out['websites']}, {'shop.example': 2, 'mail.example': 1})
        self.assertEqual({s['id'] for s in self.ui.sessions('attention')['sessions']}, {c})
        self.assertEqual({s['id'] for s in self.ui.sessions('running')['sessions']}, {a, b})
        self.assertEqual({s['id'] for s in self.ui.sessions(query='mail')['sessions']}, {c})
        self.assertEqual({s['id'] for s in self.ui.sessions(query='shop.example')['sessions']}, {a, b})
        self.assertEqual(self.row(a)['actions'], 1)

    def test_progress_from_synthetic_events(self):
        sid = self.make('P')
        idle = self.ui.progress(sid)
        self.assertEqual((idle['steps'], idle['total'], idle['done'], idle['running'], idle['failed'], idle['interrupted']), ([], 0, 0, 0, 0, None))
        rec = self.sessions.record
        rec(sid, 'recovery_started', {'total': 3})
        rec(sid, 'recovery_step', {'step': 's1', 'effect': 'e1', 'state': 'running', 'seconds': 0})
        rec(sid, 'recovery_step', {'step': 's1', 'effect': 'e1', 'state': 'Confirmed restored', 'seconds': 1.5})
        rec(sid, 'recovery_step', {'step': 's2', 'effect': 'e2', 'state': 'running', 'seconds': 0})
        out = self.ui.progress(sid)
        self.assertEqual((out['total'], out['done'], out['running'], out['failed']), (3, 1, 1, 0))
        self.assertEqual({k: out['steps'][0][k] for k in ('step', 'state', 'seconds')}, {'step': 's1', 'state': 'Confirmed restored', 'seconds': 1.5})
        rec(sid, 'recovery_step', {'step': 's2', 'effect': 'e2', 'state': 'Failed', 'seconds': 0.5})
        rec(sid, 'recovery_paused', {'after': 's2'})
        out = self.ui.progress(sid)
        self.assertEqual((out['done'], out['running'], out['failed'], out['interrupted']), (1, 0, 1, 'paused'))
        rec(sid, 'recovery_started', {'total': 1})   # a new run starts from scratch
        self.assertEqual(self.ui.progress(sid)['steps'], [])

    def test_live_frame_not_connected_without_a_computer(self):
        sid = self.make('L')
        out = self.ui.live_frame(sid)
        self.assertFalse(out['connected'])
        self.assertTrue(out['reason'])
        self.assertEqual(self.live.captured, [])

    def test_live_frame_with_a_computer(self):
        sid = self.make('L', resources=COMPUTER)
        out = self.ui.live_frame(sid)
        self.assertEqual(out, {'connected': True, 'image': 'AAAA', 'mime': 'image/jpeg'})

    def test_chat_queues_and_never_executes_the_suggestion(self):
        sid = self.make('C', resources=COMPUTER)
        with unittest.mock.patch.dict('os.environ', {'OPENROUTER_API_KEY': 'k'}):
            out = self.ui.chat(sid, 'Change the quantity to 10')
        self.assertTrue(out['id'])
        self.assertEqual(out['suggestion']['action']['action'], 'left_click')
        self.assertIn('Change the quantity to 10', self.rt['continuation'].take(sid))
        self.assertEqual([m['text'] for m in self.rt['chat'].list(sid)], ['Change the quantity to 10'])
        self.assertEqual(self.sessions.effects(sid), [])   # nothing was recorded or run for the suggestion
        self.assertEqual(self.live.captured, [])

    def test_chat_has_no_suggestion_without_computer_or_key(self):
        sid = self.make('C')
        self.assertIsNone(self.ui.chat(sid, 'hello')['suggestion'])
        sid2 = self.make('C2', resources=COMPUTER)
        with unittest.mock.patch.dict('os.environ', {}, clear=True):
            self.assertIsNone(self.ui.chat(sid2, 'hello')['suggestion'])
        self.assertEqual(self.live.suggested, [])

    def test_restore_branch_returns_a_plan_and_never_runs_the_executor(self):
        sid = self.make('B')
        cp = self.sessions.checkpoint(sid, 'C1')
        out = self.ui.create_branch(sid, 'fix', cp, 'try again', 'restore')
        self.assertEqual(out['plan']['receipt'], 'r')
        self.assertEqual(self.planner.calls, [(sid, cp, None)])
        self.assertEqual(self.executor.calls, [])
        only = self.ui.create_branch(sid, 'other', cp, '', 'only')
        self.assertNotIn('plan', only)
        self.assertEqual([b['name'] for b in self.ui.branches(sid)['branches']], ['main', 'fix', 'other'])

    def test_compensation_approval_needs_a_named_approver(self):
        sid = self.make('K')
        eid = self.sessions.effect(sid, 'mail', 'message', 'completed', 'Sent email')
        cid = self.ui.compensation_propose(sid, eid, 'Send a correction', 'Recipient informed')['id']
        with self.assertRaises(ValueError):
            self.ui.compensation_approve(cid, '', 'approve')
        self.assertEqual(self.rt['compensations'].get(cid)['status'], 'proposed')
        self.ui.compensation_approve(cid, 'Dana', 'approve')
        self.assertEqual(self.ui.compensation_execute(cid)['text'], 'Send a correction')
        self.ui.compensation_verify(cid, 'verified')
        self.assertEqual(self.rt['compensations'].get(cid)['status'], 'verified')

    def test_second_recovery_start_raises_then_result_is_stored(self):
        sid = self.make('R')
        self.executor.release.clear()
        self.assertEqual(self.ui.recovery_start(sid, 'r', [], None, None), {'started': True})
        self.assertTrue(self.executor.gate.wait(5))
        with self.assertRaises(ValueError) as caught:
            self.ui.recovery_start(sid, 'r', [], None, None)
        self.assertEqual(str(caught.exception), 'Recovery already running')
        self.assertTrue(self.ui.recovery_result(sid)['running'])
        self.executor.release.set()
        self.ui._jobs[sid]['thread'].join(5)
        out = self.ui.recovery_result(sid)
        self.assertFalse(out['running'])
        self.assertEqual(out['result']['state'], 'Confirmed restored')
        self.assertEqual(self.ui.recovery_start(sid, 'r', [], None, None), {'started': True})   # allowed again once finished
        self.ui._jobs[sid]['thread'].join(5)

    def test_session_detail_and_action(self):
        sid = self.make('D')
        e1 = self.sessions.effect(sid, 'a', 'external', 'completed', 'Set quantity to 100', before={'qty': '10'},
                                  meta={'tool': 'set_qty', 'category': 'update'})
        self.sessions.checkpoint(sid, 'After first')
        e2 = self.sessions.effect(sid, 'b', 'message', 'completed', 'Sent email')
        detail = self.ui.session(sid)
        self.assertEqual([e['seq'] for e in detail['effects']], [1, 2])
        self.assertEqual(detail['effects'][0]['tool'], 'set_qty')
        self.assertEqual(detail['effects'][0]['checkpoint'], 'C1')
        self.assertEqual(detail['effects'][0]['time'], '')   # only recorded demo effects carry a clock time
        self.assertEqual(detail['effects'][1]['reversibility'], 'irreversible')
        self.assertEqual(detail['checkpoints'][0]['ordinal'], 1)
        self.assertEqual(detail['control']['state'], 'running')
        act = self.ui.action(sid, e1)
        self.assertEqual(act['what'], 'Set quantity to 100')
        self.assertEqual(act['before'], {'qty': '10'})
        self.assertEqual(self.ui.action(sid, e2)['reversibility'], 'irreversible')
        with self.assertRaises(ValueError):
            self.ui.action(sid, 'nope')

    def test_control_calls_set_state_and_flags(self):
        sid = self.make('Ctl')
        self.ui.pause(sid)
        self.assertEqual(self.rt['control'].get(sid)['state'], 'paused')
        self.ui.resume(sid)
        self.assertTrue(self.rt['control'].allows(sid))
        self.ui.pause_after_step(sid)
        self.ui.abort(sid)
        self.assertEqual({k: v for k, v in self.rt['control'].get(sid).items() if k != 'state'},
                         {'pause_after_step': True, 'abort': True})
        self.ui.stop(sid)
        self.assertEqual(self.rt['control'].get(sid)['state'], 'stopped')
        json.dumps(self.ui.session(sid))   # serialisable


if __name__ == '__main__':
    unittest.main()
