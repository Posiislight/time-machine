"""Northwind Supply probe: reads the cart and outbox through the store's admin API."""
import json
import urllib.error
import urllib.parse
import urllib.request

import probes

TIMEOUT = 15
APPEND_ONLY = ('store:outbox:', 'store:orders:', 'store:payments:')
EVERYTHING = ['cart', 'outbox', 'orders', 'payments']   # every store state a shopper's click can change


def default_request(method, url, body=None, headers=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as response:
            raw, status = response.read(2_000_001), response.status
    except urllib.error.HTTPError as error:
        raw, status = error.read(2_000_001), error.code
    try:
        return status, (json.loads(raw) if raw else {})
    except ValueError:
        return status, {'error': 'The store returned a non-JSON response'}


class StoreProbe(probes.ProbeAdapter):
    source = 'store'
    label = 'Northwind Supply'
    everything = EVERYTHING

    def __init__(self, base_url, token, request=None):
        self.base, self.token, self.request = base_url.rstrip('/'), token, request or default_request
        self.host = (urllib.parse.urlsplit(self.base).hostname or '').lower()

    def serves(self, url_or_host):
        """True when a page URL (or bare host) belongs to this store: only then may its state stand for what a click did."""
        text = str(url_or_host or '').strip().lower()
        host = (urllib.parse.urlsplit(text if '//' in text else '//' + text).hostname or '') if text else ''
        return bool(host) and host == self.host

    def _call(self, method, path, body=None):
        headers = {'X-Store-Token': self.token, 'Content-Type': 'application/json'}
        status, payload = self.request(method, self.base + path, body, headers)   # network failure raises OSError
        if not 200 <= status < 300:
            message = payload.get('error') or payload.get('message') if isinstance(payload, dict) else None
            raise ValueError(str(message or f'Northwind Supply returned HTTP {status}'))
        return payload

    def read(self, target):
        paths = (target or {}).get('paths') or ['cart']
        out = {}
        if 'cart' in paths:
            cart = self._call('GET', '/api/cart')
            for item in cart['items']:
                out[f"store:cart:item:{item['id']}:qty"] = item['qty']
            for k in ('shipping', 'address', 'coupon', 'subtotal', 'total'):
                out['store:cart:' + k] = cart[k]
        if 'outbox' in paths:
            for entry in self._call('GET', '/api/outbox'):
                out[f"store:outbox:{entry['id']}"] = f"Email to {entry.get('to', '?')}: {entry['subject']}"
        if 'orders' in paths:
            for entry in self._call('GET', '/api/orders'):
                out[f"store:orders:{entry['id']}"] = f"Order #{entry['id']} placed, total {entry.get('total')}"
        if 'payments' in paths:
            for entry in self._call('GET', '/api/payments'):
                state = 'charged' if entry.get('charged') else 'declined'
                out[f"store:payments:{entry['id']}"] = f"Card ending {entry.get('card_last4', '????')} {state}"
        return out

    def role(self, key, before_value, after_value):
        if key in ('store:cart:subtotal', 'store:cart:total'):
            return 'derived'
        return 'append_only' if key.startswith(APPEND_ONLY) else 'state'

    def appended_kind(self, keys=None):
        """An email the store sent is a message; an order or a card payment is a payment. Neither can be taken back."""
        keys = list(keys or [])
        if any(k.startswith(('store:orders:', 'store:payments:')) for k in keys):
            return 'payment'
        return 'message'

    def restore(self, target, before, current):
        calls = []
        for key in sorted(before):
            value, parts = before[key], key.split(':')
            if value is None:
                continue   # no prior value to set (and the store has no remove-coupon call)
            if parts[:3] == ['store', 'cart', 'item'] and len(parts) == 5 and parts[4] == 'qty':
                calls.append(('PATCH', '/api/cart/items/' + parts[3], {'qty': value}))
            elif key == 'store:cart:shipping':
                calls.append(('PUT', '/api/cart/shipping', {'method': value}))
            elif key == 'store:cart:address':
                calls.append(('PUT', '/api/cart/address', {'name': value, 'notify': False}))
            elif key == 'store:cart:coupon':
                calls.append(('POST', '/api/cart/coupon', {'code': value}))
            # derived totals and the outbox are never written
        for method, path, body in calls:
            self._call(method, path, body)
        return {'calls': [f'{m} {p}' for m, p, _ in calls]}
