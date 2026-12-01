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
RES = {'agent': {'recovery': 'logical', 'state': {'computer': COMPUTER, 'step': 'Ready'}}}


class FakeStore:
    """A tiny in-memory Northwind cart behind StoreProbe's request hook."""
    def __init__(self):
        self.qty, self.down = 10, False

    def __call__(self, method, url, body=None, headers=None):
        if self.down:
            raise OSError('connection refused')
        path = url.split('/api', 1)[1]
        if method == 'PATCH' and path == '/cart/items/paper':
            self.qty = body['qty']
        elif not (method == 'GET' and path == '/cart'):
            return 404, {'error': 'unexpected ' + method + path}
        return 200, {'items': [{'id': 'paper', 'qty': self.qty}], 'shipping': 'Standard', 'address': 'HQ',
                     'coupon': 'OFFICE15', 'subtotal': self.qty * 5.0, 'total': self.qty * 4.0}


class FakeLive:
    def __init__(self, script, on_action=None):
        self.script, self.actions, self.on_action = list(script), [], on_action

    def suggest(self, cid, task):
        return self.script.pop(0) if self.script else {'explanation': 'All done', 'action': None}

    def action(self, cid, action):
        self.actions.append(action)
        if self.on_action:
            self.on_action(action)
        return {'ok': True}


def step(why, **action):
    return {'explanation': why, 'action': action}


class AutoRunStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Store(self.tmp.name)
        self.sessions, self.control, self.chat = Sessions(self.db), Control(self.db), Chat(self.db)
        self.sid = self.sessions.create('Task', RES)
        self.fake = FakeStore()
        self.probe = StoreProbe('http://store.test', 't', request=self.fake)

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def go(self, script, on_action=None, adapters=None):
        live = FakeLive(script, on_action)
        run = AutoRun(self.sessions, self.control, self.chat, live=live, step_delay=0, sleep=lambda s: time.sleep(0.001),
                      adapters={'store': self.probe} if adapters is None else adapters)
        run.start(self.sid, 'Reorder paper')
        run.wait(self.sid)
        return run.status(self.sid)

    def effects(self):
        return self.sessions.state(self.sid)['effects']

    def set_qty(self, action):
        if action['action'] == 'type':
            self.fake.qty = 100

    def test_cart_change_records_before_after_and_is_reversible(self):
        self.go([step('Type the new quantity', action='type', text='100\n'), {'explanation': 'Done', 'action': None}], self.set_qty)
        [e] = self.effects()
        self.assertEqual((e['status'], e['source'], e['inverse']), ('completed', 'store', 'restore'))
        self.assertEqual((e['before']['store:cart:item:paper:qty'], e['after']['store:cart:item:paper:qty']), (10, 100))
        self.assertIn('store:cart:item:paper:qty', e['changed'])
        self.assertEqual(undo.classify(e), 'reversible')

    def test_navigation_records_no_cart_change(self):
        status = self.go([step('Scroll down', action='scroll', scroll_direction='down'),
                          step('Click the Products link', action='left_click', coordinate=[1, 2]),
                          {'explanation': 'Done', 'action': None}])
        self.assertTrue(status['done'])
        effects = self.effects()
        self.assertEqual([(e['status'], undo.classify(e), e['changed']) for e in effects], [('completed', 'read-only', {})] * 2)

    def test_unreachable_store_runs_step_but_records_it_unverified(self):
        self.fake.down = True
        status = self.go([step('Click Update quantity', action='left_click', coordinate=[1, 2]), {'explanation': 'Done', 'action': None}])
        self.assertEqual((status['steps'], status['done']), (1, True))
        [e] = self.effects()
        self.assertEqual((e['status'], e['probe']), ('unknown', None))
        system = [m['text'] for m in self.chat.list(self.sid) if m['role'] == 'system']
        self.assertEqual(len(system), 1)
        self.assertIn('unverified', system[0])

    def test_no_store_probe_keeps_scroll_recipe(self):
        self.go([step('Scroll down', action='scroll', scroll_direction='down'), {'explanation': 'Done', 'action': None}], adapters={})
        [e] = self.effects()
        self.assertEqual((e['inverse'], e['status'], e['probe']), ('recipe', 'completed', None))
        self.assertIn('"scroll_direction":"up"', str(e['undo']))

    def test_undo_restores_the_cart(self):
        ws = Workspace(self.sessions, probes={'store': self.probe})
        self.go([step('Type the new quantity', action='type', text='100\n'), {'explanation': 'Done', 'action': None}], self.set_qty)
        [e] = self.effects()
        plan = ws.preview_undo(self.sid, e['id'])
        self.assertFalse(plan['blocked'])
        ws.undo(self.sid, e['id'], plan['receipt'], True)
        self.assertEqual(self.fake.qty, 10)
        self.assertEqual(self.effects()[0]['status'], 'undone')

    def test_rewind_restores_the_cart(self):
        ws = Workspace(self.sessions, probes={'store': self.probe})
        cp = self.sessions.checkpoint(self.sid, 'Before')
        self.go([step('Type the new quantity', action='type', text='100\n'), {'explanation': 'Done', 'action': None}], self.set_qty)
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
