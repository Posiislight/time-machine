import os
import tempfile
import threading
import unittest
from unittest import mock

import probes
import undo
from core import Store as SessionStore
from recorder import Recorder
from sessions import Sessions
from store.app import make_server
from store.model import Store
from store_probe import StoreProbe

TOKEN = 't'


class StoreProbeTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.srv = make_server(Store(os.path.join(self.dir.name, 'state.json')), TOKEN, '127.0.0.1', 0)
        self.url = f'http://127.0.0.1:{self.srv.server_address[1]}'
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.probe = StoreProbe(self.url, TOKEN)

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.dir.cleanup()

    def api(self, method, path, body=None):
        return self.probe._call(method, path, body)

    def test_keys_and_roles(self):
        self.api('PUT', '/api/cart/address', {'name': 'Warehouse B'})
        snap = self.probe.read({'paths': ['cart', 'outbox']})
        self.assertEqual(snap['store:cart:item:paper:qty'], 10)
        self.assertEqual((snap['store:cart:shipping'], snap['store:cart:address'], snap['store:cart:coupon']), ('Standard', 'Warehouse B', 'OFFICE15'))
        self.assertIn('store:cart:subtotal', snap)
        self.assertIn('store:cart:total', snap)
        outbox = [k for k in snap if k.startswith('store:outbox:')]
        self.assertEqual(len(outbox), 1)
        self.assertIsInstance(snap[outbox[0]], str)
        self.assertEqual(set(self.probe.read({'paths': ['outbox']})), set(outbox))
        self.assertEqual([self.probe.role(k, None, 1) for k in ('store:cart:subtotal', 'store:cart:total', outbox[0], 'store:cart:address', 'store:cart:item:paper:qty')],
                         ['derived', 'derived', 'append_only', 'state', 'state'])
        self.assertEqual(self.probe.appended_kind(), 'message')

    def test_restore_sets_state_and_leaves_outbox(self):
        self.api('PATCH', '/api/cart/items/paper', {'qty': 100})
        self.api('PUT', '/api/cart/address', {'name': 'Warehouse B'})
        done = self.probe.restore({'paths': ['cart']}, {'store:cart:item:paper:qty': 10, 'store:cart:address': 'HQ', 'store:cart:total': 1.0, 'store:outbox:1': None}, {})
        self.assertEqual(len(done['calls']), 2)
        after = self.probe.read({'paths': ['cart', 'outbox']})
        self.assertEqual(after['store:cart:item:paper:qty'], 10)
        self.assertEqual(after['store:cart:address'], 'HQ')
        # the store itself emails on every address change, so restoring adds one; the original is never removed
        self.assertEqual(sorted(k for k in after if k.startswith('store:outbox:')), ['store:outbox:1', 'store:outbox:2'])
        self.assertEqual(after['store:outbox:1'], 'Delivery address changed to Warehouse B')

    def test_errors_and_registry(self):
        with self.assertRaisesRegex(ValueError, 'Unauthorized'):
            StoreProbe(self.url, 'wrong').read({'paths': ['cart']})
        with self.assertRaises(OSError):
            StoreProbe('http://127.0.0.1:1', TOKEN).read({'paths': ['cart']})
        with mock.patch.dict(os.environ, {'STORE_URL': self.url, 'STORE_ADMIN_TOKEN': TOKEN}):
            self.assertIsInstance(probes.registry()['store'], StoreProbe)
        with mock.patch.dict(os.environ, {'STORE_URL': '', 'STORE_ADMIN_TOKEN': TOKEN}):
            self.assertNotIn('store', probes.registry())

    def test_full_store_story(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        sessions = Sessions(SessionStore(temp.name))
        sid = sessions.create('Store story', {'agent': {'recovery': 'logical', 'state': {}}})
        rec = Recorder(sessions, {'store': self.probe}, sleep=lambda s: None)
        engine = undo.Undo(sessions, {'store': self.probe}, lambda recipe: None)
        cart = {'source': 'store', 'target': {'paths': ['cart']}}
        both = {'source': 'store', 'target': {'paths': ['cart', 'outbox']}}

        qty = rec.begin(sid, 'qty', 'change', 'Paper quantity 10 to 100', probe=cart)
        self.api('PATCH', '/api/cart/items/paper', {'qty': 100})
        rec.settle(sid, qty)
        addr = rec.begin(sid, 'addr', 'change', 'Address to Warehouse B', probe=both, depends_on=['qty'])
        self.api('PUT', '/api/cart/address', {'name': 'Warehouse B'})
        rec.settle(sid, addr)
        ship = rec.begin(sid, 'ship', 'change', 'Next-day shipping', probe=cart)
        self.api('PUT', '/api/cart/shipping', {'method': 'Next-day'})
        rec.settle(sid, ship)
        card = rec.begin(sid, 'card', 'payment', 'Pay by card', probe=cart)
        status, declined = self.probe.request('POST', self.url + '/api/cart/pay', {'card': '4000000000000002'}, {'X-Store-Token': TOKEN})
        self.assertEqual((status, declined['charged']), (402, False))
        sessions.reconcile(sid, card, 'not_completed', 'Northwind Supply: card declined, nothing charged')

        plan = engine.preview(sid, qty)
        self.assertFalse(plan['blocked'])
        names = {e['id']: e['operation_key'] for e in sessions.state(sid)['effects']}
        self.assertEqual({names[i] for i in plan['order']}, {'qty', 'addr'})
        self.assertEqual([names[i] for i in plan['kept']], ['addr:appended'])
        result = engine.run(sid, qty, plan['receipt'], True)
        self.assertEqual(len(result['undone']), 2)

        current = self.api('GET', '/api/cart')
        self.assertEqual(next(i['qty'] for i in current['items'] if i['id'] == 'paper'), 10)
        self.assertEqual((current['address'], current['shipping']), ('HQ', 'Next-day'))
        outbox = self.api('GET', '/api/outbox')   # the original email stays; the store's own notice for the restored address is the second
        self.assertEqual([(m['id'], m['subject']) for m in outbox], [(1, 'Delivery address changed to Warehouse B'), (2, 'Delivery address changed to HQ')])
        checks = sessions.state(sid)['verifications']
        self.assertEqual(len(checks), 2)
        self.assertTrue(all(v['tier'] == 'service' and v['result'] == 'match' for v in checks))


if __name__ == '__main__':
    unittest.main()
