import json
import tempfile
import time
import unittest

import undo
from autorun import AutoRun, looks_risky
from chat import Chat
from control import Control
from core import Store
from sessions import Sessions
from store_probe import StoreProbe
from workspace import Workspace

COMPUTER = '11111111-2222-3333-4444-555555555555'
STORE = 'https://store.test/'
DONE = {'status': 'done', 'explanation': 'All done', 'action': None}


def res(target=STORE):
    state = {'computer': COMPUTER, 'step': 'Ready'}
    if target:
        state['target'] = {'url': target, 'host': target.split('/')[2]}
    return {'agent': {'recovery': 'logical', 'state': state}}


class FakeStore:
    """A tiny in-memory Northwind store behind StoreProbe's request hook: cart, outbox, orders, payments."""
    def __init__(self):
        self.qty, self.address, self.down = 10, 'HQ', False
        self.outbox, self.orders, self.payments = [], [], []

    def set_address(self, name):
        self.address = name
        self.outbox.append({'id': len(self.outbox) + 1, 'to': 'procurement@acme.example', 'subject': 'Delivery address changed to ' + name})

    def __call__(self, method, url, body=None, headers=None):
        if self.down:
            raise OSError('connection refused')
        path = url.split('/api', 1)[1]
        if method == 'PATCH' and path == '/cart/items/paper':
            self.qty = body['qty']
        elif method == 'PUT' and path == '/cart/address':
            self.address = body['name']
        elif method == 'GET' and path in ('/outbox', '/orders', '/payments'):
            return 200, getattr(self, path[1:])
        elif not (method == 'GET' and path == '/cart'):
            return 404, {'error': 'unexpected ' + method + path}
        return 200, {'items': [{'id': 'paper', 'qty': self.qty}], 'shipping': 'Standard', 'address': self.address,
                     'coupon': 'OFFICE15', 'subtotal': self.qty * 5.0, 'total': self.qty * 4.0}


class FakeLive:
    def __init__(self, script, on_action=None):
        self.script, self.actions, self.on_action, self.tasks = list(script), [], on_action, []

    def suggest(self, cid, task):
        self.tasks.append(task)
        return self.script.pop(0) if self.script else DONE

    def action(self, cid, action):
        self.actions.append(action)
        if self.on_action:
            self.on_action(action)
        return {'ok': True}


def step(why, page='https://store.test/cart', target='', **action):
    return {'explanation': why, 'page_url': page, 'target': target, 'action': action}


class AutoRunStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Store(self.tmp.name)
        self.sessions, self.control, self.chat = Sessions(self.db), Control(self.db), Chat(self.db)
        self.sid = self.sessions.create('Task', res())
        self.fake = FakeStore()
        self.probe = StoreProbe('https://store.test', 't', request=self.fake)

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def go(self, script, on_action=None, adapters=None, sid=None):
        self.live = FakeLive(script, on_action)
        self.run = AutoRun(self.sessions, self.control, self.chat, live=self.live, step_delay=0, sleep=lambda s: time.sleep(0.001),
                           adapters={'store': self.probe} if adapters is None else adapters)
        self.run.start(sid or self.sid, 'Reorder paper')
        self.run.wait(sid or self.sid)
        return self.run.status(sid or self.sid)

    def effects(self, sid=None):
        return [e for e in self.sessions.state(sid or self.sid)['effects']]

    def system(self):
        return [m['text'] for m in self.chat.list(self.sid) if m['role'] == 'system']

    def set_qty(self, action):
        if action['action'] == 'type':
            self.fake.qty = 100

    def test_cart_change_records_before_after_and_is_reversible(self):
        self.go([step('Type the new quantity', action='type', text='100\n'), DONE], self.set_qty)
        [e] = self.effects()
        self.assertEqual((e['status'], e['source'], e['inverse'], e['category']), ('completed', 'store', 'restore', 'update'))
        self.assertEqual((e['before']['store:cart:item:paper:qty'], e['after']['store:cart:item:paper:qty']), (10, 100))
        self.assertIn('store:cart:item:paper:qty', e['changed'])
        self.assertEqual(undo.classify(e), 'reversible')

    def test_navigation_on_the_bound_store_records_no_change_with_its_evidence(self):
        status = self.go([step('Scroll down', action='scroll', scroll_direction='down'),
                          step('Click the Products link', action='left_click', coordinate=[1, 2]), DONE])
        self.assertTrue(status['done'])
        effects = self.effects()
        self.assertEqual([(e['status'], undo.classify(e), e['changed'], e['category']) for e in effects],
                         [('completed', 'read-only', None, 'read'), ('completed', 'read-only', {}, 'update')])   # a scroll is not read against the store
        evidence = [json.loads(x['detail'])['evidence'] for x in self.sessions.state(self.sid)['events'] if x['kind'] == 'reconciled']
        self.assertIn('cart, outbox, orders, payments', evidence[-1])
        self.assertIn('store.test', evidence[-1])

    def test_store_probe_is_never_applied_to_another_site(self):
        """Architecture P0-3 / reliability §4.6: a session on another site must not be judged by the Northwind cart."""
        other = self.sessions.create('Mail task', res('https://mail.test/'))
        self.go([step('Click Archive', page='https://mail.test/inbox', action='left_click', coordinate=[1, 2]), DONE], sid=other)
        [e] = self.effects(other)
        self.assertEqual((e['probe'], e['category'], e['status']), (None, 'unknown', 'completed'))
        self.assertNotEqual(undo.classify(e), 'read-only')

    def test_unbound_session_gets_no_store_probe(self):
        other = self.sessions.create('Unbound', res(None))
        self.go([step('Click Update quantity', page='', action='left_click', coordinate=[1, 2]), DONE], sid=other)
        [e] = self.effects(other)
        self.assertEqual((e['probe'], e['category']), (None, 'unknown'))

    def test_address_change_email_is_recorded_kept_and_disclosed(self):
        """Reliability §4.3: the store's notification email was sent and never recorded."""
        def act(action):
            if action['action'] == 'left_click':
                self.fake.set_address('Warehouse B')
        status = self.go([step("Click 'Set address'. No payment or order will be placed.", target='Set address', action='left_click', coordinate=[5, 5]),
                          DONE], act)
        self.assertEqual(status['state'], 'completed')
        effects = self.effects()
        parent = next(e for e in effects if not e['operation_key'].endswith(':appended'))
        child = next(e for e in effects if e['operation_key'].endswith(':appended'))
        self.assertEqual(undo.classify(parent), 'reversible')
        self.assertEqual((child['kind'], undo.classify(child)), ('message', 'irreversible'))
        self.assertIn('Delivery address changed to Warehouse B', child['detail'])
        self.assertTrue(any('cannot undo' in t and 'Warehouse B' in t for t in self.system()))
        self.assertIn('Side effects that cannot be undone', status['reason'])
        self.assertTrue(any(e['kind'] == 'irreversible_side_effect' for e in self.sessions.state(self.sid)['events']))

    def test_repeating_a_step_that_sent_an_email_needs_approval(self):
        def act(action):
            if action['action'] == 'left_click':
                self.fake.set_address('Warehouse B' if self.fake.address == 'HQ' else 'HQ')
        again = step("Click 'Set address'", target='Set address', action='left_click', coordinate=[5, 5])
        status = self.go([again, again], act)
        self.assertEqual(status['state'], 'awaiting_approval')
        self.assertIn('cannot be undone', status['suggestion']['why'])
        self.assertEqual(len(self.fake.outbox), 1)   # the second email was not sent
        self.run.approve(self.sid, status['suggestion']['id'])
        self.run.wait(self.sid)
        self.assertEqual(len(self.fake.outbox), 2)   # approved: sent once, no more
        approved = [e for e in self.effects() if not e['operation_key'].endswith(':appended')][-1]
        self.assertEqual((approved['category'], undo.classify(approved)), ('update', 'reversible'))   # the address change stays undoable
        self.assertEqual(sum(1 for e in self.effects() if e['kind'] == 'message'), 2)

    def test_order_placed_after_approval_is_kept_as_a_payment(self):
        def act(action):
            if action['action'] == 'left_click':
                self.fake.orders.append({'id': 1, 'total': 40.0})
                self.fake.qty = 0
        status = self.go([step('Click Place order', target='Place order', action='left_click', coordinate=[5, 5])], act)
        self.assertEqual((status['state'], self.fake.orders), ('awaiting_approval', []))
        self.run.approve(self.sid, status['suggestion']['id'])
        self.run.wait(self.sid)
        kinds = sorted((e['kind'], undo.classify(e)) for e in self.effects() if e['status'] == 'completed')
        self.assertIn(('payment', 'irreversible'), kinds)

    def test_unreachable_store_fails_closed_before_a_click(self):
        self.fake.down = True
        status = self.go([step('Click Update quantity', action='left_click', coordinate=[1, 2]), DONE])
        self.assertEqual((status['steps'], status['state']), (0, 'failed'))
        self.assertIn('could not be read', status['reason'])
        self.assertEqual([a['action'] for a in self.live.actions], ['open_url'])   # the click never ran
        self.assertEqual(self.effects(), [])

    def test_unreachable_store_still_lets_a_scroll_run_unverified(self):
        self.fake.down = True
        status = self.go([step('Scroll down', action='scroll', scroll_direction='down'), DONE])
        self.assertEqual(status['steps'], 1)
        [e] = self.effects()
        self.assertEqual((e['status'], e['probe']), ('completed', None))   # a scroll cannot change the store, so it is not read: an unreachable store does not matter
        self.assertEqual(len([t for t in self.system() if 'unverified' in t]), 0)

    def test_same_click_without_any_store_change_three_times_stops(self):
        status = self.go([step('Click Update quantity', target='Update quantity', action='left_click', coordinate=[3, 3])] * 5)
        self.assertEqual(status['state'], 'incomplete')
        self.assertEqual(len([a for a in self.live.actions if a['action'] == 'left_click']), 3)

    def test_undo_restores_the_cart(self):
        ws = Workspace(self.sessions, probes={'store': self.probe})
        self.go([step('Type the new quantity', action='type', text='100\n'), DONE], self.set_qty)
        [e] = self.effects()
        plan = ws.preview_undo(self.sid, e['id'])
        self.assertFalse(plan['blocked'])
        ws.undo(self.sid, e['id'], plan['receipt'], True)
        self.assertEqual(self.fake.qty, 10)
        self.assertEqual(self.effects()[0]['status'], 'undone')

    def test_rewind_restores_the_cart(self):
        ws = Workspace(self.sessions, probes={'store': self.probe})
        cp = self.sessions.checkpoint(self.sid, 'Before')
        self.go([step('Type the new quantity', action='type', text='100\n'), DONE], self.set_qty)
        self.assertEqual(self.fake.qty, 100)
        plan = self.sessions.preview(self.sid, cp)
        ws.rewind(self.sid, cp, plan['receipt'], True)
        self.assertEqual(self.fake.qty, 10)

    def test_cart_edit_labels_do_not_stop_but_checkout_and_card_do(self):
        for ok in ('Click the Update quantity button', "Click 'Set shipping'", 'Click Set address', 'Click Apply coupon',
                   'Click Update quantity to submit the new quantity'):
            self.assertFalse(looks_risky(ok), ok)
        for bad in ('Click Apply coupon then Checkout', 'Click Place order', 'Click Pay now', 'Click Purchase', 'Enter the card details',
                    'Click Update quantity and Remove the item', 'Click Submit'):
            self.assertTrue(looks_risky(bad), bad)


if __name__ == '__main__':
    unittest.main()
