import contextlib
import io
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import autorun
import shopify_demo
from fake_shopify import FakeShopify
from shopify_probe import ShopifyProbe


class ShopifyDemoTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeShopify()
        patch = mock.patch.object(shopify_demo, 'shop', lambda: ShopifyProbe('my-shop', 'id', 's3cret', request=self.fake))
        patch.start(); self.addCleanup(patch.stop)

    def run_quietly(self, fn):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            fn()
        return out.getvalue()

    def test_reset_puts_back_the_starting_prices(self):
        self.fake.set_price('espresso-machine', '31.41')
        self.run_quietly(shopify_demo.reset)
        self.assertEqual(self.fake.price('espresso-machine'), '349.00')

    def test_check_lists_prices_but_never_the_secret(self):
        with mock.patch.dict(os.environ, {'SHOPIFY_CLIENT_SECRET': 's3cret'}):
            text = self.run_quietly(shopify_demo.check)
        self.assertIn('349.00', text)
        self.assertNotIn('s3cret', text)

    def test_a_missing_product_is_named(self):
        del self.fake.products['102']
        with self.assertRaisesRegex(SystemExit, 'Burr Grinder'):
            shopify_demo.reset()

    def test_the_task_is_bound_to_the_shop_and_does_not_look_risky(self):
        text = shopify_demo.task('https://admin.shopify.com/store/my-shop/products')
        self.assertEqual(autorun.target_from(text)['url'], 'https://admin.shopify.com/store/my-shop/products')
        self.assertFalse(autorun.looks_secret(text))
        self.assertFalse(autorun.risky_label('Save'))


if __name__ == '__main__':
    unittest.main()
