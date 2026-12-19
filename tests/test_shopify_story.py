"""The founder demo on Shopify: the agent saves three prices (one wrong), a customer buys, only the wrong price is undone."""
import tempfile
import time
import unittest

import uiapi
import undo
from autorun import AutoRun
from chat import Chat
from control import Control
from core import Store
from executor import Executor
from fake_shopify import FakeShopify
from gate import Gate
from planner import Planner
from sessions import Sessions
from shopify_probe import ShopifyProbe

ADMIN = 'https://admin.shopify.com/store/my-shop/products'
SALE = [('espresso-machine', '31.41'), ('burr-grinder', '116.10'), ('pour-over-kettle', '71.10')]   # 31.41 should have been 314.10


class FakeLive:
    def __init__(self, shop, sale):
        self.shop, self.sale, self.x = shop, sale, 0
        self.script = [{'explanation': f'Save the new price of {h}', 'page_url': ADMIN, 'target': 'Save',
                        'action': {'action': 'left_click', 'coordinate': [i, 5]}} for i, (h, _) in enumerate(sale)]

    def suggest(self, cid, task):
        return self.script.pop(0) if self.script else {'status': 'done', 'explanation': 'All done', 'action': None}

    def action(self, cid, action):
        if action['action'] == 'left_click':
            self.shop.set_price(*self.sale[action['coordinate'][0]])
        return {'ok': True}


class ShopifyStory(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Store(self.tmp.name)
        self.s, control = Sessions(self.db), Control(self.db)
        self.shop = FakeShopify()
        adapters = {'shopify': ShopifyProbe('my-shop', 'id', 's3cret', request=self.shop)}
        target = {'url': ADMIN, 'host': 'admin.shopify.com'}
        self.sid = self.s.create('Sale', {'agent': {'recovery': 'logical', 'state': {'computer': '1' * 8 + '-2222-3333-4444-555555555555', 'target': target}}})
        self.s.checkpoint(self.sid, 'Before the task')
        self.before = self.s.state(self.sid)['checkpoints'][-1]['id']
        gate = Gate(self.s, adapters, {}, None, control=control)
        run = AutoRun(self.s, control, Chat(self.db), live=FakeLive(self.shop, SALE), step_delay=0, sleep=lambda x: time.sleep(0.001), adapters=adapters, gate=gate)
        run.start(self.sid, 'Update three prices')
        run.wait(self.sid)
        self.status = run.status(self.sid)
        self.planner = Planner(self.s, adapters)
        self.ex = Executor(self.s, gate, self.planner, undo.Undo(self.s, adapters, lambda r: None), {})
        self.effects = self.s.effects(self.sid)

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def recover(self, **what):
        plan = self.planner.plan(self.sid, **what)
        return self.ex.run(self.sid, plan['receipt'], **what)

    def test_each_save_is_recorded_as_a_reversible_shopify_change(self):
        self.assertEqual(self.status['state'], 'completed', self.status)
        self.assertEqual([(e['source'], undo.classify(e)) for e in self.effects], [('shopify', 'reversible')] * 3)
        self.assertEqual(uiapi.effect_title(self.effects[0]), 'Changed Espresso machine price 349.00 → 31.41')

    def test_undoing_one_price_keeps_the_others_and_the_customers_order(self):
        self.shop.buy('espresso-machine')
        out = self.recover(effects=[self.effects[0]['id']])
        self.assertEqual(out['state'], 'Confirmed restored')
        self.assertEqual([self.shop.price(h) for h, _ in SALE], ['349.00', '116.10', '71.10'])
        self.assertEqual(self.shop.orders[0]['totalPriceSet']['shopMoney']['amount'], '31.41')

    def test_full_rewind_puts_back_all_prices_and_keeps_the_order(self):
        self.shop.buy('espresso-machine')
        self.assertEqual(self.recover(checkpoint=self.before)['state'], 'Confirmed restored')
        self.assertEqual([self.shop.price(h) for h, _ in SALE], ['349.00', '129.00', '79.00'])
        self.assertEqual(len(self.shop.orders), 1)

    def test_a_price_someone_else_changed_is_left_alone(self):
        self.shop.set_price('espresso-machine', '299.00')
        self.assertEqual(self.recover(effects=[self.effects[0]['id']])['state'], 'Conflict detected')
        self.assertEqual(self.shop.price('espresso-machine'), '299.00')

    def test_shopify_unreachable_is_uncertain_never_restored(self):
        self.shop.down = True
        self.assertNotIn(self.recover(effects=[self.effects[0]['id']])['state'], ('Confirmed restored', 'Reported successful'))
        self.shop.down = False
        self.assertEqual(self.shop.price('espresso-machine'), '31.41')


if __name__ == '__main__':
    unittest.main()
