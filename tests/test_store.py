import http.client, json, os, tempfile, threading, unittest
from urllib.parse import quote, urlencode
from store.model import Store
from store.app import make_server

FORM = {'Content-Type': 'application/x-www-form-urlencoded'}


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.model = Store(os.path.join(self.dir.name, 'state.json'))
        self.srv = make_server(self.model, 't', '127.0.0.1', 0)
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.dir.cleanup()

    def req(self, method, path, body=None, token='t', raw=None, headers=None):
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=5)
        h = dict(headers or {})
        if token is not None:
            h['X-Store-Token'] = token
        data = raw
        if body is not None:
            data = json.dumps(body)
            h['Content-Type'] = 'application/json'
        c.request(method, path, body=data, headers=h)
        r = c.getresponse()
        out = r.read().decode()
        c.close()
        return r, out

    def api(self, method, path, body=None):
        r, out = self.req(method, path, body)
        return r.status, json.loads(out)

    def shop(self, path, data):
        return self.req('POST', path, raw=urlencode(data), token=None, headers=FORM)[0]

    def test_api_requires_token(self):
        self.assertEqual(self.req('GET', '/api/cart', token=None)[0].status, 401)
        self.assertEqual(self.req('GET', '/api/cart', token='wrong')[0].status, 401)
        self.assertEqual(self.req('POST', '/api/reset', token=None)[0].status, 401)
        self.assertEqual(self.api('GET', '/api/cart')[0], 200)

    def test_seed_cart_shape_and_totals(self):
        _, c = self.api('GET', '/api/cart')
        self.assertEqual(set(c), {'items', 'shipping', 'address', 'coupon', 'subtotal', 'total'})
        self.assertEqual([(i['id'], i['qty']) for i in c['items']], [('paper', 10), ('toner', 2), ('pens', 5)])
        self.assertEqual(set(c['items'][0]), {'id', 'name', 'qty', 'price'})
        self.assertEqual((c['shipping'], c['address'], c['coupon']), ('Standard', 'HQ', 'OFFICE15'))
        self.assertEqual(c['subtotal'], 625.0)
        self.assertEqual(c['total'], round(625.0 * 0.85 + 8.0, 2))

    def test_address_notify_flag(self):
        self.assertEqual(self.api('PUT', '/api/cart/address', {'name': 'Warehouse B', 'notify': False})[0], 200)
        self.assertEqual(self.api('GET', '/api/outbox')[1], [])
        self.assertEqual(self.api('PUT', '/api/cart/address', {'name': 'HQ', 'notify': 'no'})[0], 400)
        self.assertEqual(self.api('GET', '/api/cart')[1]['address'], 'Warehouse B')

    def test_address_change_appends_outbox_entry(self):
        self.assertEqual(self.api('PUT', '/api/cart/address', {'name': 'Warehouse B'})[0], 200)
        _, ob = self.api('GET', '/api/outbox')
        self.assertEqual(len(ob), 1)
        self.assertEqual(ob[0], {'id': 1, 'to': 'procurement@acme.example', 'subject': 'Delivery address changed to Warehouse B'})
        self.api('PUT', '/api/cart/address', {'name': 'HQ'})
        self.assertEqual([m['id'] for m in self.api('GET', '/api/outbox')[1]], [1, 2])

    def test_decline_card_is_402_and_not_charged(self):
        s, b = self.api('POST', '/api/cart/pay', {'card': '4000000000000002'})
        self.assertEqual((s, b), (402, {'charged': False, 'code': 'card_declined'}))
        s, b = self.api('POST', '/api/cart/pay', {'card': '4242424242424242'})
        self.assertEqual((s, b), (200, {'charged': True}))
        _, pays = self.api('GET', '/api/payments')
        self.assertEqual([p['charged'] for p in pays], [False, True])
        self.assertNotIn('4000000000000002', json.dumps(pays))
        self.assertEqual(self.api('POST', '/api/cart/pay', {'card': 'abc'})[0], 400)

    def test_qty_out_of_range_is_400(self):
        for q in (1001, -1, 'ten', 1.5, True, None):
            s, b = self.api('PATCH', '/api/cart/items/paper', {'qty': q})
            self.assertEqual(s, 400, q)
            self.assertIn('error', b)
        self.assertEqual(self.api('PATCH', '/api/cart/items/nope', {'qty': 1})[0], 400)
        self.assertEqual(self.api('PATCH', '/api/cart/items/paper', {'qty': 1000})[0], 200)

    def test_totals_follow_quantity(self):
        before = self.api('GET', '/api/cart')[1]['total']
        self.api('PATCH', '/api/cart/items/paper', {'qty': 100})
        self.assertGreater(self.api('GET', '/api/cart')[1]['total'], before)

    def test_validation_errors_are_400(self):
        self.assertEqual(self.api('PUT', '/api/cart/shipping', {'method': 'Teleport'})[0], 400)
        self.assertEqual(self.api('PUT', '/api/cart/address', {'name': 'Nowhere'})[0], 400)
        self.assertEqual(self.api('POST', '/api/cart/coupon', {'code': 'BOGUS'})[0], 400)
        self.assertEqual(self.api('PUT', '/api/cart/shipping', {'method': 'Next-day'})[0], 200)
        self.assertEqual(self.api('GET', '/api/cart')[1]['shipping'], 'Next-day')
        self.assertEqual(self.req('PUT', '/api/cart/shipping', raw='not json')[0].status, 400)
        self.assertEqual(self.req('PUT', '/api/cart/shipping', raw='[1]')[0].status, 400)
        self.assertEqual(self.api('GET', '/api/nothing')[0], 404)

    def test_non_string_values_and_deep_nesting_are_400(self):
        for path, key in (('/api/cart/shipping', 'method'), ('/api/cart/address', 'name')):
            for v in ([1], {'a': 1}, 5, None):
                self.assertEqual(self.api('PUT', path, {key: v})[0], 400, (path, v))
        for path, key in (('/api/cart/coupon', 'code'), ('/api/cart/pay', 'card')):
            self.assertEqual(self.api('POST', path, {key: [1]})[0], 400)
        self.assertEqual(self.api('PATCH', '/api/cart/items/paper', {'qty': [1]})[0], 400)
        self.assertEqual(self.req('PUT', '/api/cart/shipping', raw='[' * 50000)[0].status, 400)
        self.assertEqual(self.shop('/shop/shipping', {}).status, 303)

    def test_empty_token_refused_and_stalled_body_times_out(self):
        with self.assertRaises(ValueError):
            make_server(self.model, '', '127.0.0.1', 0)
        from store.app import Handler
        self.assertLessEqual(Handler.timeout, 10)

    def test_body_size_cap(self):
        self.assertEqual(self.req('PUT', '/api/cart/shipping', headers={'Content-Length': '200000'})[0].status, 400)
        self.assertEqual(self.req('PUT', '/api/cart/shipping', headers={'Content-Length': '-5'})[0].status, 400)

    def test_order_empties_cart_and_empty_order_refused(self):
        s, o = self.api('POST', '/api/order')
        self.assertEqual((s, o['id']), (200, 1))
        self.assertTrue(all(i['qty'] == 0 for i in self.api('GET', '/api/cart')[1]['items']))
        self.assertEqual(self.api('POST', '/api/order')[0], 400)
        self.assertEqual(len(self.model.orders()), 1)

    def test_reset_restores_seed_and_state_persists(self):
        self.api('PUT', '/api/cart/address', {'name': 'Warehouse B'})
        self.assertEqual(Store(self.model.path).cart()['address'], 'Warehouse B')
        self.assertEqual(self.api('POST', '/api/reset')[0], 200)
        c = self.api('GET', '/api/cart')[1]
        self.assertEqual((c['address'], c['items'][0]['qty']), ('HQ', 10))
        self.assertEqual(self.api('GET', '/api/outbox')[1], [])

    def test_shopper_form_post_redirects_and_escapes(self):
        r = self.shop('/shop/qty', {'item': 'paper', 'qty': '25'})
        self.assertEqual((r.status, r.getheader('Location')), (303, '/'))
        self.assertEqual(self.model.cart()['items'][0]['qty'], 25)
        r = self.shop('/shop/coupon', {'code': '<script>alert(1)</script>'})
        self.assertEqual(r.status, 303)
        self.assertTrue(r.getheader('Location').startswith('/?error='))
        r, page = self.req('GET', '/?error=' + quote('<script>alert(1)</script>'), token=None)
        self.assertEqual(r.status, 200)
        self.assertNotIn('<script>', page)
        self.assertIn('&lt;script&gt;', page)

    def test_shopper_pages_flow(self):
        for path, data in (('/shop/shipping', {'method': 'Next-day'}), ('/shop/address', {'name': 'Warehouse B'}), ('/shop/coupon', {'code': 'office15'})):
            r = self.shop(path, data)
            self.assertEqual((r.status, r.getheader('Location')), (303, '/'), path)
        r = self.shop('/shop/pay', {'card': '4000000000000002'})
        _, page = self.req('GET', r.getheader('Location'), token=None)
        self.assertIn('Card declined — nothing was charged.', page)
        for label in ('Quantity', 'Shipping method', 'Delivery address', 'Coupon code', 'Card number'):
            self.assertIn(label, page)
        self.assertEqual(self.shop('/shop/order', {}).status, 303)
        self.assertEqual(len(self.model.orders()), 1)
        self.assertTrue(self.shop('/shop/order', {}).getheader('Location').startswith('/?error='))
        self.assertEqual(self.shop('/shop/qty', {'item': 'paper', 'qty': 'abc'}).status, 303)


if __name__ == '__main__':
    unittest.main()
