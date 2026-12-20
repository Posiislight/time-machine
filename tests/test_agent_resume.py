"""Chat and resume start the agent, never-started sessions say so, rewind copies stay out of the list, previews use names."""
import unittest
import unittest.mock

import test_uiapi as base
from uiapi import _name, _readable

Fixtures = base.UiApiTests
del base.UiApiTests   # borrowed for its fixtures only: do not run it twice

PRICE = 'shopify:variant:15627:4411:burr-grinder:price'
KEY = {'OPENROUTER_API_KEY': 'k'}


class DoneLive(base.StubLive):
    def suggest(self, cid, task):
        self.suggested.append((cid, task))
        return {'status': 'done', 'explanation': 'Done.', 'action': None}

    def action(self, cid, action):
        return {}


class AgentResumeTests(unittest.TestCase):
    def setUp(self):
        Fixtures.setUp(self)
        self.live = DoneLive()
        self.ui = base.UiApi(self.rt, live=self.live)
        patcher = unittest.mock.patch.dict('os.environ', KEY)
        patcher.start()
        self.addCleanup(patcher.stop)

    tearDown = Fixtures.tearDown
    make = Fixtures.make
    row = Fixtures.row

    def computer_session(self, title='C'):
        return self.make(title, resources=base.COMPUTER)

    def test_chat_starts_the_agent_with_the_original_task_and_the_instruction(self):
        sid = self.computer_session()
        task = 'Add three todos. ' + 'x' * 400 + ' THE END OF THE TASK'
        self.ui.autorun_start(sid, task)
        self.ui.auto.wait(sid)
        out = self.ui.chat(sid, 'Now tick the second one')
        self.ui.auto.wait(sid)
        self.assertEqual((out['started'], out['suggestion']), (True, None))
        prompt = self.live.suggested[-1][1]
        self.assertIn('THE END OF THE TASK', prompt)
        self.assertIn('Now tick the second one', prompt)

    def test_chat_adds_to_a_running_agent_without_starting_a_second_one(self):
        sid = self.computer_session()
        self.ui.auto._runs[sid] = {'running': True, 'state': 'running', 'task': 'First', 'computer': 'c', 'suggestion': None,
                                   'steps': 0, 'done': False, 'reason': None, 'target': None}
        out = self.ui.chat(sid, 'Also do this')
        self.assertEqual((out['started'], out['queued']), (False, True))
        self.assertIn('Also do this', self.ui.auto._runs[sid]['task'])

    def test_chat_without_a_computer_queues_for_the_connected_agent(self):
        sid = self.make('M')
        out = self.ui.chat(sid, 'hello')
        self.assertFalse(out['started'])
        self.assertIn('hello', self.rt['continuation'].take(sid))

    def test_continue_after_a_rewind_restarts_a_paused_session(self):
        sid = self.computer_session()
        self.ui.autorun_start(sid, 'Make the burr grinder cheaper')
        self.ui.auto.wait(sid)
        self.rt['continuation'].publish(sid, {'state': 'Confirmed restored', 'steps': [], 'kept': []})
        self.ui.pause(sid)
        out = self.ui.autorun_continue(sid)
        self.ui.auto.wait(sid)
        self.assertTrue(out['started'])
        self.assertEqual(self.rt['control'].get(sid)['state'], 'running')
        prompt = self.live.suggested[-1][1]
        self.assertIn('Make the burr grinder cheaper', prompt)
        self.assertIn('rewound part of this task', prompt)

    def test_never_started_session_is_not_running_and_keeps_its_reason(self):
        sid = self.computer_session()
        self.assertEqual(self.row(sid)['status'], 'not started')
        with self.assertRaises(ValueError):
            self.ui.autorun_start(sid, '   ')
        with unittest.mock.patch.object(self.ui.auto, 'busy', return_value={'11111111-2222-3333-4444-555555555555'}):
            with self.assertRaises(ValueError):
                self.ui.autorun_start(sid, 'Do a thing')
        seen = base.UiApi(self.rt, live=self.live).session(sid)
        self.assertEqual(seen['status'], 'not started')
        self.assertIn('running on this computer', seen['blocked_reason'])
        self.ui.autorun_start(sid, 'Do a thing')
        self.ui.auto.wait(sid)
        self.assertIsNone(self.ui.session(sid)['blocked_reason'])

    def test_rewind_copies_have_an_honest_name_and_are_not_listed(self):
        sid = self.make('Task')
        cp = self.sessions.checkpoint(sid, 'start')
        branch = self.sessions.rewind(sid, cp, self.sessions.preview(sid, cp)['receipt'], True)
        again = self.sessions.checkpoint(branch, 'again')
        second = self.sessions.rewind(branch, again, self.sessions.preview(branch, again)['receipt'], True)
        titles = [self.sessions.state(x)['document']['title'] for x in (branch, second)]
        self.assertEqual(titles, ['Task / rewind copy'] * 2)
        listed = self.ui.sessions()
        self.assertEqual([r['id'] for r in listed['sessions']], [sid])
        self.assertEqual(listed['counts']['all'], 1)

    def test_a_run_that_reversed_nothing_does_not_claim_a_restore(self):
        sid = self.make('N')
        self.sessions.record(sid, 'recovery_started', {'total': 0})
        self.sessions.record(sid, 'recovery_run', {'state': 'Confirmed restored', 'steps': [], 'remaining': []})
        report = self.ui.recovery_result(sid)['report'] or self.ui._report(sid, None)
        self.assertEqual(report['headline'], 'Nothing was reversed')
        self.assertTrue(report['nothing_reversed'])
        self.assertNotEqual(report['tone'], 'ok')
        self.assertEqual(self.row(sid)['recovery'], 'Nothing reversed')

    def test_preview_counts_reversals_and_uses_readable_names(self):
        sid = self.make('P')
        eid = self.sessions.effect(sid, 'k', 'external', 'completed', 'Changed price', before={PRICE: '129.00'})
        out = self.ui.rollback_preview(sid, effects=[eid])
        self.assertEqual((out['reverses'], out['view']['reverses']), (0, 0))
        self.assertEqual(self.ui.action(sid, eid)['labels'], {PRICE: 'Burr grinder price'})
        self.assertEqual(_name(PRICE), 'Burr grinder price')
        self.assertEqual(_readable(f'Confirmed by Shopify: {PRICE} = 129.00'), 'Confirmed by Shopify: Burr grinder price = 129.00')


if __name__ == '__main__':
    unittest.main()
