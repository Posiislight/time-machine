import json
import tempfile
import time
import unittest

from autorun import AutoRun
from chat import Chat
from control import Control
from core import Store
from sessions import Sessions

COMPUTER = '11111111-2222-3333-4444-555555555555'
RES = {'agent': {'recovery': 'logical', 'state': {'computer': COMPUTER, 'step': 'Ready'}}}


def click(why='Click the link', x=10):
    return {'explanation': why, 'action': {'action': 'left_click', 'coordinate': [x, 5]}}


class FakeLive:
    def __init__(self, script, fail_on=None):
        self.script, self.tasks, self.actions, self.fail_on = list(script), [], [], fail_on

    def suggest(self, cid, task):
        self.tasks.append(task)
        item = self.script.pop(0) if self.script else {'explanation': 'All done', 'action': None}
        if isinstance(item, Exception):
            raise item
        return item

    def action(self, cid, action):
        if self.fail_on is not None and len(self.actions) == self.fail_on:
            raise ValueError('Maritime HTTP 500')
        self.actions.append(action)
        return {'ok': True}


class AutoRunTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(self.tmp.name)
        self.sessions, self.control, self.chat = Sessions(self.store), Control(self.store), Chat(self.store)
        self.sid = self.sessions.create('Task', RES)
        self.sleeps = []

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def make(self, script, **kw):
        self.live = FakeLive(script, kw.pop('fail_on', None))
        kw.setdefault('step_delay', 0)
        self.run_ = AutoRun(self.sessions, self.control, self.chat, live=self.live, sleep=lambda s: (self.sleeps.append(s), time.sleep(0.001)), **kw)
        return self.run_

    def go(self, script, task='Open example.com', **kw):
        run = self.make(script, **kw)
        run.start(self.sid, task)
        run.wait(self.sid)
        return run.status(self.sid)

    def texts(self, role=None):
        return [m['text'] for m in self.chat.list(self.sid) if role is None or m['role'] == role]

    def test_runs_scripted_steps_and_records_settled_effects(self):
        status = self.go([click('Click the address bar'), {'explanation': 'Type the URL', 'action': {'action': 'type', 'text': 'example.com'}},
                          {'explanation': 'The heading is Example Domain', 'action': None}])
        self.assertEqual((status['running'], status['steps'], status['done']), (False, 2, True))
        self.assertEqual([a['action'] for a in self.live.actions], ['left_click', 'type'])
        effects = self.sessions.state(self.sid)['effects']
        self.assertEqual([(e['detail'], e['status']) for e in effects], [('Click the address bar', 'completed'), ('Type the URL', 'completed')])
        self.assertEqual(self.texts('agent'), ['Click the address bar', 'Type the URL', 'The heading is Example Domain'])

    def test_one_or_two_unusable_replies_are_retried(self):
        bad = ValueError('The model did not return a usable action')
        status = self.go([bad, bad, click('Recovered'), {'explanation': 'Done', 'action': None}])
        self.assertTrue(status['done'])
        self.assertEqual(self.texts('system').count('The model gave an unusable reply, retrying'), 2)

    def test_three_consecutive_unusable_replies_stop_with_clear_reason(self):
        bad = ValueError('The model did not return a usable action')
        status = self.go([bad, bad, bad])
        self.assertFalse(status['done'])
        self.assertIn('did not return a usable action', status['reason'])

    def test_unusable_counter_resets_after_a_good_step(self):
        bad = ValueError('The model did not return a usable action')
        status = self.go([bad, bad, click('ok'), bad, bad, {'explanation': 'Done', 'action': None}])
        self.assertTrue(status['done'])

    def test_progress_summary_is_sent_to_the_model(self):
        self.go([click('First step'), click('Second step')])
        self.assertEqual(self.live.tasks[0], 'Open example.com')
        self.assertIn('First step', self.live.tasks[1])
        self.assertIn('Second step', self.live.tasks[2])

    def test_stops_when_there_is_no_action(self):
        status = self.go([{'explanation': 'Nothing more to do', 'action': None}])
        self.assertEqual((status['done'], status['steps'], self.live.actions), (True, 0, []))

    def test_stops_at_max_steps(self):
        status = self.go([click(x=i) for i in range(10)], max_steps=3)
        self.assertEqual((status['steps'], status['done'], len(self.live.actions)), (3, False, 3))
        self.assertIn('3 steps', status['reason'])

    def test_stopped_session_runs_nothing(self):
        self.control.set(self.sid, 'stopped')
        status = self.go([click()])
        self.assertEqual((status['steps'], self.live.actions), (0, []))
        self.assertIn('Stopped', status['reason'])

    def test_abort_flag_ends_the_run(self):
        self.control.flag(self.sid, 'abort')
        self.assertIn('Aborted', self.go([click()])['reason'])
        self.assertEqual(self.live.actions, [])

    def test_stop_during_run(self):
        run = self.make([click(x=i) for i in range(5)])
        orig = self.live.action
        def action(cid, a):
            orig(cid, a)
            run.stop(self.sid)
        self.live.action = action
        run.start(self.sid, 'task')
        run.wait(self.sid)
        self.assertEqual(len(self.live.actions), 1)
        self.assertIn('Stopped', run.status(self.sid)['reason'])

    def test_paused_waits_then_continues_when_resumed(self):
        self.control.set(self.sid, 'paused')
        run = self.make([click(), {'explanation': 'ok', 'action': None}], poll=0.5)
        def sleep(s):
            self.sleeps.append(s)
            self.control.set(self.sid, 'running')   # the person resumes during the wait
        run.sleep = sleep
        run.start(self.sid, 'task')
        run.wait(self.sid)
        self.assertIn(0.5, self.sleeps)
        self.assertEqual((len(self.live.actions), run.status(self.sid)['done']), (1, True))

    def test_paused_then_stopped_ends(self):
        self.control.set(self.sid, 'paused')
        run = self.make([click()])
        run.sleep = lambda s: self.control.set(self.sid, 'stopped')
        run.start(self.sid, 'task')
        run.wait(self.sid)
        self.assertEqual(self.live.actions, [])
        self.assertIn('Stopped', run.status(self.sid)['reason'])

    def test_refuses_password_and_card_text(self):
        for text in ('hunter2 password', '4111 1111 1111 1111'):
            self.setUp()
            status = self.go([{'explanation': 'Fill in the field', 'action': {'action': 'type', 'text': text}}])
            self.assertEqual(self.live.actions, [], text)
            self.assertTrue(status['reason'].startswith('Needs your approval'))
            self.assertEqual(status['suggestion']['action']['text'], text)
            self.assertTrue(self.texts('system')[0].startswith('Needs your approval: '))
            self.assertEqual(self.sessions.state(self.sid)['effects'], [])
            self.tearDown()
        self.setUp()

    def test_refuses_secret_task(self):
        status = self.go([click()], task='Enter my password on the site')
        self.assertEqual(self.live.actions, [])
        self.assertTrue(status['reason'].startswith('Needs your approval'))

    def test_task_that_forbids_risky_things_is_fine(self):
        status = self.go([click()], task='Open example.com. Do not log in, buy or submit anything.')
        self.assertEqual(status['steps'], 1)

    def test_refuses_risky_explanation(self):
        for why in ('Click Place order to buy it', 'Press Submit to send the form', 'Click Delete account', 'Pay now'):
            self.setUp()
            status = self.go([click(why)])
            self.assertEqual(self.live.actions, [], why)
            self.assertEqual(self.texts('system'), ['Needs your approval: ' + why])
            self.assertEqual(status['suggestion']['explanation'], why)
            self.tearDown()
        self.setUp()

    def test_submitting_a_url_is_allowed(self):
        status = self.go([{'explanation': 'Press Enter to submit the URL', 'action': {'action': 'key', 'text': 'Return'}}])
        self.assertEqual(status['steps'], 1)

    def test_model_asking_for_a_person_is_not_reported_as_finished(self):
        status = self.go([{'explanation': 'Sign in to continue', 'action': None, 'needs_human': True}])
        self.assertEqual((status['done'], status['needs_human'], status['reason']), (False, True, 'Needs your input: Sign in to continue'))
        self.assertEqual(self.texts('system'), ['Needs your input: Sign in to continue'])

    def test_needs_human_only_when_waiting_on_a_person(self):
        self.assertFalse(self.go([click()])['needs_human'])
        self.assertTrue(self.go([click('Pay now')])['needs_human'])
        self.assertTrue(self.go([click()], task='Enter my password on the site')['needs_human'])

    def test_unsupported_action_needs_approval(self):
        status = self.go([{'explanation': 'Open the terminal', 'action': {'action': 'open_app', 'text': 'terminal'}}])
        self.assertEqual(self.live.actions, [])
        self.assertTrue(status['reason'].startswith('Needs your approval'))

    def test_exception_in_suggest_ends_cleanly(self):
        status = self.go([click(), ValueError('Cannot reach OpenRouter')])
        self.assertEqual((status['running'], status['steps']), (False, 1))
        self.assertIn('Cannot reach OpenRouter', status['reason'])

    def test_exception_in_action_records_failure(self):
        status = self.go([click('Click it'), click()], fail_on=0)
        self.assertFalse(status['running'])
        self.assertIn('Maritime HTTP 500', status['reason'])
        self.assertEqual([e['status'] for e in self.sessions.state(self.sid)['effects']], ['not_completed'])

    def test_scroll_gets_an_undo_recipe(self):
        self.go([{'explanation': 'Scroll down', 'action': {'action': 'scroll', 'coordinate': [5, 5], 'scroll_direction': 'down', 'scroll_amount': 3}}])
        effect = self.sessions.state(self.sid)['effects'][0]
        self.assertEqual(json.loads(effect['undo'])['actions'][0]['scroll_direction'], 'up')

    def test_double_start_raises(self):
        run = self.make([click(x=i) for i in range(5)])
        run.control.set(self.sid, 'paused')
        run.start(self.sid, 'task')
        with self.assertRaises(ValueError):
            run.start(self.sid, 'task')
        run.stop(self.sid)
        run.wait(self.sid)
        self.control.set(self.sid, 'running')
        run.start(self.sid, 'again')   # a finished run can start again
        run.wait(self.sid)

    def test_start_validates(self):
        run = self.make([])
        with self.assertRaises(ValueError):
            run.start(self.sid, '  ')
        other = self.sessions.create('No computer', {'agent': {'recovery': 'logical', 'state': {}}})
        with self.assertRaises(ValueError):
            run.start(other, 'task')

    def test_status_of_unknown_session(self):
        self.assertEqual(self.make([]).status('nope')['running'], False)


    def test_ui_api_routes(self):
        from uiapi import UiApi
        live = FakeLive([click('Click it'), {'explanation': 'Heading is Example Domain', 'action': None}])
        ui = UiApi({'sessions': self.sessions, 'control': self.control, 'chat': self.chat}, live=live)
        ui.auto.step_delay = 0
        self.assertFalse(ui.autorun_status(self.sid)['running'])
        ui.autorun_start(self.sid, 'Open example.com')
        ui.auto.wait(self.sid)
        status = ui.autorun_status(self.sid)
        self.assertEqual((status['steps'], status['done']), (1, True))
        self.assertEqual(ui.autorun_stop(self.sid)['steps'], 1)
        self.assertTrue(any(e['kind'] == 'session_autorun_started' for e in self.sessions.state(self.sid)['events']))


if __name__ == '__main__':
    unittest.main()
