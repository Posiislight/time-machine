"""Scroll units, needless approvals, same-site addresses and honest labels in the live agent."""
import unittest

import live
import undo
from autorun import AutoRun
from test_autorun import AutoRunTests, DONE, click


def enter(why, target='', **extra):
    return {'explanation': why, 'target': target, 'action': {'action': 'key', 'text': 'Return'}, **extra}


def typed(text, why='Type it', target='', **extra):
    return {'explanation': why, 'target': target, 'action': {'action': 'type', 'text': text}, **extra}


class Base(unittest.TestCase):
    setUp, tearDown, make, go, effects, texts, events = (AutoRunTests.setUp, AutoRunTests.tearDown, AutoRunTests.make,
                                                         AutoRunTests.go, AutoRunTests.effects, AutoRunTests.texts, AutoRunTests.events)

    def fresh(self):
        self.tearDown()
        self.setUp()


class ScrollTests(Base):
    def test_the_prompt_says_the_unit(self):
        self.assertIn('wheel clicks, not pixels', live.SYSTEM)

    def test_a_pixel_sized_scroll_is_capped(self):
        self.go([{'explanation': 'Scroll', 'action': {'action': 'scroll', 'scroll_direction': 'down', 'scroll_amount': 500}}])
        self.assertEqual(self.live.actions[0]['scroll_amount'], live.MAX_SCROLL)

    def test_the_transport_caps_it_too(self):
        sent = []

        class Spy(live.Live):
            def request(self, path, body=None, binary=False, retry=False):
                sent.append(body)
                return {}

            def path(self, cid):
                return '/c'
        for given, expected in ((800, live.MAX_SCROLL), (3, 3), ('lots', 3), (-9, 1)):
            Spy.forget_screens()
            Spy().action('c', {'action': 'scroll', 'scroll_direction': 'down', 'scroll_amount': given})
            self.assertEqual(sent[-1]['scroll_amount'], expected, given)


class ApprovalTests(Base):
    def assert_runs(self, *steps, task='Do it'):
        self.fresh()
        status = self.go(list(steps) + [DONE], task=task)
        self.assertEqual((status['state'], len(self.live.actions)), ('completed', len(steps)), (status['reason'], steps))

    def assert_stops(self, step):
        self.fresh()
        status = self.go([step])
        self.assertEqual((status['state'], self.live.actions), ('awaiting_approval', []), step)

    def test_everyday_steps_do_not_stop(self):
        self.assert_runs(typed('buy milk', "Type 'buy milk' into the new todo box", 'What needs to be done?'),
                         enter("Press Enter to add 'buy milk'", 'What needs to be done?'),
                         typed('book a dentist', "Type 'book a dentist'", 'What needs to be done?'),
                         enter("Press Enter to add 'book a dentist'", 'What needs to be done?'),
                         typed('send mum a card', 'Type the third todo', 'What needs to be done?'),
                         enter('Press Enter to submit the todo', 'What needs to be done?'),
                         click("Tick 'buy milk' to mark it completed", target='buy milk'))
        self.assert_runs(typed('weather in Lagos this weekend', 'Type the search', 'Search'),
                         enter('Press Enter to submit the search query', 'Search'))
        self.assert_runs(typed('how to buy a house\n', 'Type the query and send it to Google', 'Search'))
        self.assert_runs(click("Click the search box so I can search for 'delete my cookies'", target='Search'))
        self.assert_runs(click('Click Pricing to see what it costs to buy', target='Pricing'))
        self.assert_runs(click('Open the docs to learn how to sign up', target='Docs'))
        self.assert_runs(click('Open the article', target='How to buy your first house without paying too much'))
        self.assert_runs(click('Click the Google Search button to submit the search', target='Google Search'))

    def test_real_risks_still_stop(self):
        for step in (click('Click the button', target='Place order'), click('Continue', target='Buy now'),
                     click('Click it', target='Send'), click('Click it', target='Delete'), click('Click it', target='Sign in'),
                     click('Click the arrow to send the message', target='arrow'), click('Click to pay for the basket', target='OK'),
                     click('Click Continue to complete the payment', target='Continue'), click('Click it', target='Post'),
                     click('Click Publish', target='Publish'), click('Click Place order to buy it'), click('Click it', target='Clear completed'),
                     enter('Press Enter to send the message', 'Message'), enter('Press Enter', 'Type a message'),
                     enter('Press Enter to sign in', 'Email'), enter('Press Enter', 'Password'),
                     enter('Press Enter to place the order', 'Checkout'), enter('Press Enter to pay', ''),
                     typed('see you at 5\n', 'Type the reply', 'Reply'), enter('Press Enter', 'Send')):
            self.assert_stops(step)

    def test_repeating_a_harmless_step_after_other_steps_does_not_ask(self):
        self.assert_runs(click('Next', x=1, target='Next'), {'explanation': 'Scroll', 'action': {'action': 'scroll', 'scroll_direction': 'down'}},
                         click('Next', x=1, target='Next'))

    def test_the_same_search_in_a_follow_up_run_does_not_ask(self):
        run = self.make([click('Open', x=7), DONE, click('Open', x=7), DONE])
        for _ in range(2):
            run.start(self.sid, 'Do it')
            run.wait(self.sid)
        self.assertEqual((run.status(self.sid)['state'], len(self.live.actions)), ('completed', 2))


class SiteTests(Base):
    def test_same_site_addresses(self):
        for task, page in (('https://google.com', 'https://www.google.com/search?q=x'), ('https://maritime.sh', 'https://docs.maritime.sh/start'),
                           ('https://www.maritime.sh', 'https://maritime.sh/pricing'), ('https://docs.maritime.sh', 'https://maritime.sh'),
                           ('https://admin.shopify.com/store/mine/products', 'https://admin.shopify.com/store/mine/products/1'),
                           ('https://admin.shopify.com/store/mine', 'https://mine.myshopify.com/products')):
            self.fresh()
            run = AutoRun(self.sessions, self.control, self.chat)
            target = {'url': task, 'host': task.split('/')[2]}
            self.assertIsNone(run._off_target({'target': target}, {'action': 'left_click'}, page), (task, page))

    def test_unrelated_sites_stay_out(self):
        for task, page in (('https://a.github.io', 'https://b.github.io'), ('https://github.io', 'https://b.github.io'),
                           ('https://google.com', 'https://evilgoogle.com'), ('https://google.com', 'https://google.com.evil.io'),
                           ('https://bbc.co.uk', 'https://itv.co.uk'), ('https://a.vercel.app', 'https://b.vercel.app'),
                           ('https://mine.myshopify.com', 'https://theirs.myshopify.com'),
                           ('https://admin.shopify.com/store/mine', 'https://admin.shopify.com/store/theirs/products'),
                           ('https://admin.shopify.com/store/mine', 'https://theirs.myshopify.com')):
            run = AutoRun(self.sessions, self.control, self.chat)
            target = {'url': task, 'host': task.split('/')[2]}
            self.assertIsNotNone(run._off_target({'target': target}, {'action': 'left_click'}, page), (task, page))


class LabelTests(Base):
    def test_a_step_that_never_ran_is_not_irreversible(self):
        for status in ('not_completed', 'awaiting_approval'):
            for kind in ('external', 'message', 'payment'):
                self.assertEqual(undo.classify({'status': status, 'kind': kind}), 'not-run')

    def test_an_unwatched_ordinary_change_is_unobserved(self):
        self.assertEqual(undo.classify({'status': 'completed', 'kind': 'change', 'category': 'update'}), 'unobserved')

    def test_an_approved_step_is_recorded_once(self):
        for steps in ([click('Click it', target='Place order')], [click('Open', x=3)] * 2):
            self.fresh()
            run = self.make(steps + [DONE])
            run.start(self.sid, 'Do it')
            run.wait(self.sid)
            before = len(self.effects())
            run.approve(self.sid, run.status(self.sid)['suggestion']['id'])
            run.wait(self.sid)
            self.assertEqual([e['status'] for e in self.effects()], ['completed'] * (before + 1))


if __name__ == '__main__':
    unittest.main()
