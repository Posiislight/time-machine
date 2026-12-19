import os
import unittest
from unittest import mock

import probes
from fake_shopify import FakeShopify
from shopify_probe import COMPUTER_USER, ShopifyProbe, computer_user, products_url

PRICE = 'shopify:variant:101:201:espresso-machine:price'


class ShopifyProbeTests(unittest.TestCase):
    def setUp(self):
        self.fake, self.now = FakeShopify(), 1000.0
        self.probe = ShopifyProbe('my-shop', 'id', 's3cret', request=self.fake, clock=lambda: self.now)

    def test_reads_products_prices_and_orders(self):
        self.fake.buy('burr-grinder')
        snap = self.probe.read({})
        self.assertEqual(snap[PRICE], '349.00')
        self.assertEqual(snap['shopify:product:101:espresso-machine:title'], 'Espresso Machine')
        self.assertEqual(snap['shopify:order:1001'], 'Order #1001 placed, total 129.00 USD')

    def test_a_shopify_task_runs_on_the_signed_in_computer_or_not_at_all(self):
        task, shops = 'Open https://admin.shopify.com/store/my-shop/products and change a price', {'shopify': self.probe}
        self.assertEqual(computer_user(task, shops), COMPUTER_USER)
        self.assertIsNone(computer_user('Open https://example.com', shops))
        self.assertIsNone(computer_user(None, shops))
        for other, adapters in ((task, {}), (task.replace('my-shop', 'their-shop'), shops)):
            with self.assertRaisesRegex(ValueError, 'not connected'):
                computer_user(other, adapters)
        self.fake.down = True
        with self.assertRaisesRegex(ValueError, 'cannot read'):
            computer_user(task, shops)

    def test_token_is_reused_then_renewed(self):
        self.probe.read({}); self.probe.read({})
        self.assertEqual(self.fake.tokens, 1)
        self.now += 86400
        self.probe.read({})
        self.assertEqual(self.fake.tokens, 2)

    def test_a_revoked_token_is_renewed_once(self):
        self.probe.read({})
        self.fake.expired.add('tok-1')
        self.assertEqual(self.probe.read({})[PRICE], '349.00')

    def test_wrong_credentials_never_leak_the_secret(self):
        probe = ShopifyProbe('my-shop', 'id', 'wrong-secret', request=self.fake)
        with self.assertRaises(ValueError) as caught:
            probe.read({})
        self.assertNotIn('wrong-secret', str(caught.exception))

    def test_restore_puts_back_only_the_given_price(self):
        before = self.probe.read({})
        self.fake.set_price('espresso-machine', '31.41'); self.fake.set_price('burr-grinder', '116.10')
        self.probe.restore({}, {PRICE: before[PRICE]}, self.probe.read({}))
        self.assertEqual((self.fake.price('espresso-machine'), self.fake.price('burr-grinder')), ('349.00', '116.10'))

    def test_restore_title_status_and_an_empty_compare_at_price(self):
        before = self.probe.read({})
        self.fake.products['101'].update(title='SALE', status='DRAFT', compare='349.00')
        after = self.probe.read({})
        self.probe.restore({}, {k: before[k] for k in probes.changed_keys(before, after)}, after)
        self.assertEqual(self.probe.read({}), before)

    def test_restore_reports_what_shopify_refuses(self):
        self.fake.user_error = 'Price must be positive'
        with self.assertRaisesRegex(ValueError, 'Price must be positive'):
            self.probe.restore({}, {PRICE: '349.00'}, {})

    def test_orders_and_new_products_cannot_be_taken_back(self):
        self.assertEqual(self.probe.role('shopify:order:1001', None, 'x'), 'append_only')
        self.assertEqual(self.probe.role('shopify:product:9:mug:title', None, 'Mug'), 'append_only')
        self.assertEqual(self.probe.role(PRICE, '349.00', '31.41'), 'state')
        self.assertEqual(self.probe.role('shopify:variant:101:201:espresso-machine:compare_at', None, '349.00'), 'state')
        self.assertEqual(self.probe.appended_kind(['shopify:order:1001']), 'payment')
        self.assertEqual(self.probe.appended_kind(['shopify:product:9:mug:title']), 'external')

    def test_fails_closed_when_it_cannot_see_everything(self):
        self.fake.deny_orders = True
        with self.assertRaisesRegex(ValueError, 'Access denied'):
            self.probe.read({})
        self.fake.deny_orders, self.fake.more = False, True
        with self.assertRaisesRegex(ValueError, 'more than'):
            self.probe.read({})

    def test_serves_only_this_shops_pages(self):
        yes = ('https://admin.shopify.com/store/my-shop', 'https://admin.shopify.com/store/my-shop/products/101', 'https://my-shop.myshopify.com/products/x')
        no = ('https://admin.shopify.com/store/my-shop-2/products', 'https://admin.shopify.com/', 'https://other.myshopify.com', 'https://evil.com/store/my-shop', '', None)
        self.assertTrue(all(self.probe.serves(u) for u in yes))
        self.assertFalse(any(self.probe.serves(u) for u in no))

    def test_shop_name_accepts_the_full_domain_and_rejects_others(self):
        self.assertEqual(ShopifyProbe('https://My-Shop.myshopify.com/', 'i', 's').shop, 'my-shop')
        self.assertEqual(ShopifyProbe('https://admin.shopify.com/store/My-Shop/products', 'i', 's').shop, 'my-shop')   # a pasted admin address
        for bad in ('evil.com', 'x.myshopify.com.evil.com', ''):
            with self.assertRaises(ValueError):
                ShopifyProbe(bad, 'i', 's')

    def test_registry_adds_it_when_configured(self):
        env = {'SHOPIFY_STORE': 'my-shop', 'SHOPIFY_CLIENT_ID': 'i', 'SHOPIFY_CLIENT_SECRET': 's'}
        with mock.patch.dict(os.environ, env):
            self.assertIsInstance(probes.registry()['shopify'], ShopifyProbe)
        with mock.patch.dict(os.environ, {**env, 'SHOPIFY_CLIENT_SECRET': ''}):
            self.assertNotIn('shopify', probes.registry())

    def test_example_tasks_get_the_shop_page_only_when_the_shop_is_fully_connected(self):
        env = {'SHOPIFY_STORE': 'my-shop.myshopify.com', 'SHOPIFY_CLIENT_ID': 'i', 'SHOPIFY_CLIENT_SECRET': 's'}
        self.assertEqual(products_url(env), 'https://admin.shopify.com/store/my-shop/products')
        for missing in env:
            self.assertIsNone(products_url({**env, missing: ' '}))
        self.assertIsNone(products_url({**env, 'SHOPIFY_STORE': 'not a shop!'}))


if __name__ == '__main__':
    unittest.main()
