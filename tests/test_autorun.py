import json
import tempfile
import time
import unittest

import autorun
from autorun import fills_secret, AutoRun, looks_risky, risky_label, target_from
from chat import Chat
from control import Control
from core import Store
from live import MaritimeError
from sessions import Sessions

COMPUTER = '11111111-2222-3333-4444-555555555555'
RES = {'agent': {'recovery': 'logical', 'state': {'computer': COMPUTER, 'step': 'Ready'}}}
DONE = {'status': 'done', 'explanation': 'All done', 'action': None}


def click(why='Click the link', x=10, **extra):
    return {'explanation': why, 'action': {'action': 'left_click', 'coordinate': [x, 5]}, **extra}


class FakeLive:
    def __init__(self, script, fail_on=None, error=None):
        self.script, self.tasks, self.actions, self.fail_on = list(script), [], [], fail_on
        self.error = error or ValueError('Maritime HTTP 500')

    def suggest(self, cid, task):
        self.tasks.append(task)
        item = self.script.pop(0) if self.script else DONE
        if isinstance(item, Exception):
            raise item
        return item

    def action(self, cid, action):
        if self.fail_on is not None and len(self.actions) == self.fail_on:
            self.fail_on = None
            raise self.error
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
        self.live = FakeLive(script, kw.pop('fail_on', None), kw.pop('error', None))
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

    def effects(self):
        return self.sessions.state(self.sid)['effects']

    def events(self, kind):
        return [json.loads(e['detail']) for e in self.sessions.state(self.sid)['events'] if e['kind'] == kind]

    # -- the basic loop ------------------------------------------------------------------------
    def test_runs_scripted_steps_and_records_settled_effects(self):
        status = self.go([click('Click the address bar'), {'explanation': 'Type the URL', 'action': {'action': 'type', 'text': 'example.com'}},
                          {'status': 'done', 'explanation': 'The heading is Example Domain', 'action': None}])
        self.assertEqual((status['running'], status['steps'], status['done'], status['state']), (False, 2, True, 'completed'))
        self.assertEqual([a['action'] for a in self.live.actions], ['left_click', 'type'])
        effects = self.effects()
        self.assertEqual([(e['detail'], e['status'], e['category']) for e in effects],
                         [('Click the address bar', 'completed', 'unknown'), ('Type the URL', 'completed', 'read')])
        self.assertEqual(self.texts('agent'), ['Click the address bar', 'Type the URL', 'The heading is Example Domain'])
        self.assertEqual({e['channel'] for e in effects}, {'autorun'})

    def test_unprobed_click_is_never_shown_as_read_only(self):
        self.go([click('Click Archive'), DONE])
        [e] = self.effects()
        self.assertEqual((e['category'], e['probe']), ('unknown', None))
        self.assertIn('was not observed', [json.loads(x['detail']) for x in self.sessions.state(self.sid)['events'] if x['kind'] == 'reconciled'][0]['evidence'])

    def test_one_or_two_unusable_replies_are_retried(self):
        bad = ValueError('The model did not return a usable action')
        status = self.go([bad, bad, click('Recovered'), DONE])
        self.assertTrue(status['done'])
        self.assertEqual(self.texts('system').count('The model gave an unusable reply, retrying'), 2)

    def test_three_consecutive_unusable_replies_stop_with_clear_reason(self):
        bad = ValueError('The model did not return a usable action')
        status = self.go([bad, bad, bad])
        self.assertEqual((status['done'], status['state']), (False, 'failed'))
        self.assertIn('did not return a usable action', status['reason'])

    def test_unusable_counter_resets_after_a_good_step(self):
        bad = ValueError('The model did not return a usable action')
        status = self.go([bad, bad, click('ok'), bad, bad, DONE])
        self.assertTrue(status['done'])

    def test_progress_summary_is_sent_to_the_model(self):
        self.go([click('First step'), click('Second step', x=20)])
        self.assertTrue(self.live.tasks[0].startswith('Open example.com'))
        self.assertIn('First step', self.live.tasks[1])
        self.assertIn('Second step', self.live.tasks[2])

    def test_stops_at_max_steps_as_incomplete(self):
        status = self.go([click(x=i) for i in range(10)], max_steps=3)
        self.assertEqual((status['steps'], status['done'], status['state'], len(self.live.actions)), (3, False, 'incomplete', 3))
        self.assertIn('3 steps', status['reason'])

    # -- completion claims ------------------------------------------------------------------------
    def test_done_with_status_finishes_and_reports_what_was_observed(self):
        status = self.go([{'status': 'done', 'explanation': 'Nothing more to do', 'action': None}])
        self.assertEqual((status['done'], status['state'], status['steps'], self.live.actions), (True, 'completed', 0, []))
        self.assertTrue(any(t.startswith('What Time Machine observed') for t in self.texts('system')))
        self.assertIn('Its answer: Nothing more to do', status['reason'])

    def test_null_action_that_still_describes_a_step_is_not_success(self):
        """S2 in the reliability audit: 'To commit this change, click Update quantity' with action null was reported as finished."""
        commit = {'explanation': "To commit this change, click the 'Update quantity' button", 'action': None}
        status = self.go([commit, commit])
        self.assertEqual((status['done'], status['state']), (False, 'incomplete'))
        self.assertIn('without finishing', status['reason'])
        self.assertIn('did not finish the task', self.live.tasks[1])   # one reminder first

    def test_null_action_after_a_reminder_can_still_return_the_step(self):
        status = self.go([{'explanation': 'Click Update quantity to apply it', 'action': None}, click('Click Update quantity'), DONE])
        self.assertEqual((status['state'], status['steps']), ('completed', 1))

    def test_done_claim_with_a_pending_instruction_is_not_accepted(self):
        status = self.go([{'status': 'done', 'explanation': 'Done. You need to click Save to apply it.', 'action': None}] * 2)
        self.assertEqual(status['state'], 'incomplete')

    def test_blocked_ends_incomplete_at_once(self):
        status = self.go([{'status': 'blocked', 'explanation': 'A login page is shown', 'action': None}])
        self.assertEqual((status['state'], len(self.live.tasks)), ('incomplete', 1))

    def test_finished_text_without_status_is_accepted(self):
        self.assertTrue(self.go([{'explanation': 'The cart now shows pens 12 and Next-day shipping. Task complete.', 'action': None}])['done'])

    # -- stopping, pausing ---------------------------------------------------------------------------
    def test_stopped_session_runs_nothing(self):
        self.control.set(self.sid, 'stopped')
        status = self.go([click()])
        self.assertEqual((status['steps'], self.live.actions, status['state']), (0, [], 'stopped'))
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
        run = self.make([click(), DONE], poll=0.5)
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

    # -- safety stops ------------------------------------------------------------------------------
    def test_refuses_password_and_card_text_and_never_lets_it_be_approved(self):
        for text in ('hunter2 password', '4111 1111 1111 1111'):
            self.setUp()
            run = self.make([{'explanation': 'Fill in the field', 'action': {'action': 'type', 'text': text}}])
            run.start(self.sid, 'Open example.com')
            run.wait(self.sid)
            status = run.status(self.sid)
            self.assertEqual(self.live.actions, [], text)
            self.assertEqual(status['state'], 'awaiting_approval')
            self.assertFalse(status['suggestion']['approvable'])
            self.assertTrue(self.texts('system')[0].startswith('Needs your approval: '))
            self.assertEqual(self.effects(), [])
            with self.assertRaisesRegex(ValueError, 'cannot be approved'):
                run.approve(self.sid, status['suggestion']['id'])
            self.tearDown()
        self.setUp()

    def test_a_task_about_a_password_stops_only_at_the_password_step(self):
        email = {'explanation': 'Type the email, then the password comes next', 'target': 'Email', 'action': {'action': 'type', 'text': 'sam@example.com'}}
        secret = {'explanation': 'Fill in the field', 'target': 'Password', 'action': {'action': 'type', 'text': 'hunter2'}}
        status = self.go([click('Open the account page'), email, secret], task='Open the account page and enter my password hunter2')
        self.assertEqual([a['action'] for a in self.live.actions], ['left_click', 'type'])
        self.assertEqual((status['state'], status['steps'], status['suggestion']['approvable']), ('awaiting_approval', 2, False))

    def test_the_secret_itself_is_never_shown_or_kept(self):
        status = self.go([{'explanation': 'Type hunter2 in the password field', 'action': {'action': 'type', 'text': 'hunter2'}}])
        self.assertEqual(status['suggestion']['approvable'], False)
        self.assertNotIn('hunter2', json.dumps([status, self.texts(), [dict(e) for e in self.sessions.state(self.sid)['events']]], default=str))

    def test_typing_into_a_secret_field_is_stopped_whatever_the_text(self):
        for why, label, kind, text in (('Type it', 'Card number', 'type', 'x'), ('Type hunter2 in the password field', '', 'type', 'hunter2'),
                                       ('Enter the security code', 'Code', 'type', '123'), ('Press h', 'Password', 'key', 'h'),
                                       ('Replace it', 'Password', 'triple_click', 'hunter2')):
            self.assertTrue(fills_secret({'action': kind, 'text': text}, why, label), why)
        for why, label, kind, text in (('Type the query', 'Search', 'type', 'password managers'), ('Press Tab to reach the password field', '', 'key', 'Tab'),
                                       ('Type the name of the gift cards', 'Product', 'type', 'gift cards'),
                                       ('Type the new price', 'Price', 'triple_click', '24.43'), ('Select the text', 'Password', 'triple_click', '')):
            self.assertFalse(fills_secret({'action': kind, 'text': text}, why, label), why)

    def test_handback_continues_without_running_the_step(self):
        secret = {'explanation': 'Enter the password', 'target': 'Password', 'action': {'action': 'type', 'text': 'hunter2'}}
        blocked = {'status': 'blocked', 'explanation': 'Solve the captcha', 'action': None}
        for stop in (secret, blocked):
            self.tearDown(); self.setUp()
            run = self.make([click(), stop, click('Open orders', x=3)])
            run.start(self.sid, 'Open example.com')
            run.wait(self.sid)
            self.assertTrue(run.status(self.sid)['needs_human'])
            run.handback(self.sid)
            run.wait(self.sid)
            status = run.status(self.sid)
            self.assertEqual((status['state'], status['needs_human'], len(self.live.actions)), ('completed', False, 2))
            self.assertIn('did this step themselves', self.live.tasks[-1])
            with self.assertRaisesRegex(ValueError, 'not waiting'):
                run.handback(self.sid)

    def test_task_that_forbids_risky_things_is_fine(self):
        status = self.go([click()], task='Open example.com. Do not log in, buy or submit anything.')
        self.assertEqual(status['steps'], 1)

    def test_refuses_risky_explanation(self):
        for why in ('Click Place order to buy it', 'Press Submit to send the form', 'Click Delete account', 'Pay now',
                    "Click 'Place order' without paying yet"):
            self.setUp()
            status = self.go([click(why)])
            self.assertEqual(self.live.actions, [], why)
            self.assertTrue(self.texts('system')[0].startswith('Needs your approval: ' + why), self.texts('system'))
            self.assertEqual(status['suggestion']['explanation'], why)
            self.tearDown()
        self.setUp()

    def test_reassurances_do_not_stop_harmless_steps(self):
        """The model's own 'no payment or order will be placed' stopped 4 of 6 runs of the main demo."""
        for why in ("Click 'Set address' to save Warehouse B. No payment or order placement will be done.",
                    "Click 'Set shipping'. I will not pay or place the order.",
                    'Click Update quantity to apply 12 pens; nothing will be submitted for payment',
                    "Select Next-day in the dropdown, without placing an order"):
            self.assertFalse(looks_risky(why), why)

    def test_a_scroll_towards_a_risky_button_is_not_stopped_but_the_click_is(self):
        scroll = {'explanation': 'Scroll down to find the Place order button', 'action': {'action': 'scroll', 'scroll_direction': 'down'}}
        status = self.go([scroll, click('Click Place order', x=4)])
        self.assertEqual([a['action'] for a in self.live.actions], ['scroll'])
        self.assertEqual(status['state'], 'awaiting_approval')
        self.assertIn('Place order', status['suggestion']['explanation'])

    def test_typed_secrets_are_stopped_whatever_the_action(self):
        status = self.go([{'explanation': 'Type it', 'action': {'action': 'type', 'text': '4242 4242 4242 4242'}}])
        self.assertEqual((self.live.actions, status['suggestion']['approvable']), ([], False))

    def test_the_clicked_label_is_checked_whatever_the_prose_says(self):
        self.assertTrue(risky_label('Place order'))
        self.assertTrue(risky_label('Pay now'))
        self.assertFalse(risky_label('Set address'))
        status = self.go([click('Continue to the next page', target='Place order')])
        self.assertEqual((self.live.actions, status['state']), ([], 'awaiting_approval'))

    def test_submitting_a_url_is_allowed(self):
        status = self.go([{'explanation': 'Press Enter to submit the URL', 'action': {'action': 'key', 'text': 'Return'}}])
        self.assertEqual(status['steps'], 1)

    def test_needs_human_only_when_waiting_on_a_person(self):
        self.assertFalse(self.go([click()])['needs_human'])
        for script, task in (([click('Pay now')], 'Open example.com'), ([click('Click Send')], 'Enter my password on the site'),
                             ([{'status': 'blocked', 'explanation': 'A login page is shown', 'action': None}], 'Open example.com')):
            self.tearDown(); self.setUp()
            self.assertTrue(self.go(script, task=task)['needs_human'], script)

    def test_unsupported_action_needs_approval(self):
        status = self.go([{'explanation': 'Open the terminal', 'action': {'action': 'open_app', 'text': 'terminal'}}])
        self.assertEqual(self.live.actions, [])
        self.assertTrue(status['reason'].startswith('Needs your approval'))

    # -- approval ------------------------------------------------------------------------------
    def test_approve_runs_the_step_exactly_once_and_the_agent_resumes(self):
        run = self.make([click('Click Place order'), DONE])
        run.start(self.sid, 'Open example.com')
        run.wait(self.sid)
        status = run.status(self.sid)
        self.assertEqual((status['state'], self.live.actions), ('awaiting_approval', []))
        sug = status['suggestion']['id']
        run.approve(self.sid, sug)
        run.wait(self.sid)
        with self.assertRaisesRegex(ValueError, 'already handled'):
            run.approve(self.sid, sug)
        status = run.status(self.sid)
        self.assertEqual((status['state'], status['steps'], len(self.live.actions)), ('completed', 1, 1))
        ran = [e for e in self.effects() if e['status'] == 'completed']
        self.assertEqual(len(ran), 1)
        self.assertEqual((ran[0]['category'], ran[0]['kind']), ('financial', 'payment'))   # recorded as what it is: kept, never undone
        self.assertIn('approved', self.live.tasks[-1])   # the agent is told the approved step happened
        self.assertTrue(self.events('autorun_approved'))

    def test_dismiss_runs_nothing(self):
        run = self.make([click('Click Send')])
        run.start(self.sid, 'Open example.com')
        run.wait(self.sid)
        sug = run.status(self.sid)['suggestion']['id']
        status = run.dismiss(self.sid, sug)
        self.assertEqual((status['state'], self.live.actions), ('stopped', []))
        with self.assertRaises(ValueError):
            run.approve(self.sid, sug)

    def test_stale_suggestion_is_refused(self):
        run = self.make([click('Click Send')])
        run.start(self.sid, 'Open example.com')
        run.wait(self.sid)
        with self.assertRaisesRegex(ValueError, 'no longer waiting'):
            run.approve(self.sid, 'not-this-one')

    def test_manual_action_checks_the_agent_computer(self):
        run = self.make([])
        with self.assertRaisesRegex(ValueError, 'does not match'):
            run.manual(self.sid, 'other', {'action': 'left_click', 'coordinate': [1, 1]}, 'x')
        self.assertEqual(run.manual(self.sid, COMPUTER, {'action': 'left_click', 'coordinate': [1, 1]}, 'Click it'), 'ok')
        [e] = self.effects()
        self.assertEqual(e['status'], 'completed')

    # -- errors -----------------------------------------------------------------------------------
    def test_exception_in_suggest_ends_cleanly(self):
        status = self.go([click(), ValueError('Cannot reach OpenRouter')])
        self.assertEqual((status['running'], status['steps'], status['state']), (False, 1, 'failed'))
        self.assertIn('Cannot reach OpenRouter', status['reason'])

    def test_server_error_on_action_leaves_outcome_unknown(self):
        status = self.go([click('Click it'), click()], fail_on=0)
        self.assertEqual((status['running'], status['state']), (False, 'failed'))
        self.assertIn('Maritime HTTP 500', status['reason'])
        self.assertEqual([e['status'] for e in self.effects()], ['unknown'])   # a 500 may have run the click

    def test_rejected_action_is_not_completed_and_the_model_is_told(self):
        error = MaritimeError(422, 'coordinate out of range', 'rejected')
        status = self.go([click('Click it', x=9999), click('Click it again'), DONE], fail_on=0, error=error)
        self.assertEqual(status['state'], 'completed')
        self.assertEqual([e['status'] for e in self.effects()], ['not_completed', 'completed'])
        self.assertIn('coordinate out of range', self.live.tasks[1])

    def test_machine_limit_stops_with_maritimes_message(self):
        error = MaritimeError(429, 'You have 5 machines awake. Your plan permits 5.', 'limit')
        status = self.go([click()], fail_on=0, error=error)
        self.assertEqual(status['state'], 'failed')
        self.assertIn('5 machines awake', status['reason'])
        self.assertEqual([e['status'] for e in self.effects()], ['not_completed'])

    def test_an_identical_unobserved_click_needs_approval(self):
        """Off the probe, the Gate's exact-duplicate rule holds a second identical click (same spot, page and label)."""
        status = self.go([click(x=3)] * 5)
        self.assertEqual((status['state'], len(self.live.actions)), ('awaiting_approval', 1))
        self.assertIn('already happened', status['suggestion']['why'])

    # -- target binding ----------------------------------------------------------------------------
    def test_target_is_taken_from_the_task_and_opened_first(self):
        status = self.go([click('Click the cart', page_url='https://shop.test/cart'), DONE], task='Open https://shop.test/ and go to the cart')
        self.assertEqual(status['target'], {'url': 'https://shop.test/', 'host': 'shop.test'})
        self.assertEqual(self.live.actions[0]['action'], 'open_url')   # a fresh page, never a stale one
        self.assertEqual(self.sessions.state(self.sid)['document']['resources']['agent']['state']['target']['host'], 'shop.test')
        self.assertIn('Work only on https://shop.test/', self.live.tasks[0])

    def test_a_bound_session_refuses_a_task_for_another_site(self):
        self.go([DONE], task='Open https://shop.test/')
        with self.assertRaisesRegex(ValueError, 'bound to shop.test'):
            self.make([]).start(self.sid, 'Open https://other.test/')

    def test_step_on_another_site_is_not_run(self):
        wrong = click('Click Update quantity', page_url='https://other-lane.test/cart')
        status = self.go([wrong, wrong], task='Open https://shop.test/')
        clicks = [a for a in self.live.actions if a['action'] == 'left_click']
        self.assertEqual(clicks, [])
        self.assertEqual(status['state'], 'stopped')
        self.assertIn('wrong site', status['reason'])
        self.assertEqual(sum(1 for a in self.live.actions if a['action'] == 'open_url'), 2)   # opened, then reopened once

    def test_typing_another_sites_url_is_not_run(self):
        status = self.go([{'explanation': 'Go elsewhere', 'action': {'action': 'type', 'text': 'https://evil.test/\n'}}] * 2, task='Open https://shop.test/')
        self.assertFalse(any(a.get('text') == 'https://evil.test/\n' for a in self.live.actions))
        self.assertEqual(status['state'], 'stopped')

    def test_target_from(self):
        self.assertEqual(target_from('Open https://a.trycloudflare.com/ and go'), {'url': 'https://a.trycloudflare.com/', 'host': 'a.trycloudflare.com'})
        self.assertIsNone(target_from('Open example.com'))

    # -- lifecycle --------------------------------------------------------------------------------
    def test_lifecycle_events_and_interrupted_after_restart(self):
        self.go([click(), DONE])
        ended = self.events('session_autorun_ended')
        self.assertEqual(ended[-1]['state'], 'completed')
        fresh = AutoRun(self.sessions, self.control, self.chat, live=FakeLive([]))   # as after a server restart
        self.assertEqual(fresh.status(self.sid)['state'], 'completed')
        other = self.sessions.create('Cut off', RES)
        self.sessions.record(other, 'session_autorun_started', {'task': 't'})
        self.assertEqual(fresh.status(other)['state'], 'interrupted')
        self.assertEqual(fresh.status(self.sessions.create('Never ran', RES))['state'], 'idle')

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
        live = FakeLive([click('Click Delete on the draft'), DONE])
        ui = UiApi({'sessions': self.sessions, 'control': self.control, 'chat': self.chat}, live=live)
        ui.auto.step_delay = 0
        self.assertFalse(ui.autorun_status(self.sid)['running'])
        ui.autorun_start(self.sid, 'Open example.com')
        ui.auto.wait(self.sid)
        status = ui.autorun_status(self.sid)
        self.assertEqual(status['state'], 'awaiting_approval')
        ui.autorun_approve(self.sid, status['suggestion']['id'])
        ui.auto.wait(self.sid)
        ui.auto.wait(self.sid)
        status = ui.autorun_status(self.sid)
        self.assertEqual((status['steps'], status['done']), (1, True))
        self.assertEqual(ui.autorun_stop(self.sid)['steps'], 1)
        self.assertTrue(any(e['kind'] == 'session_autorun_started' for e in self.sessions.state(self.sid)['events']))

    def test_two_sessions_cannot_drive_one_computer(self):
        run = self.make([click(x=i) for i in range(5)])
        self.control.set(self.sid, 'paused')
        run.start(self.sid, 'task')
        other = self.sessions.create('Other', RES)
        with self.assertRaisesRegex(ValueError, 'Another session'):
            run.start(other, 'task')
        run.stop(self.sid)
        run.wait(self.sid)


if __name__ == '__main__':
    unittest.main()
