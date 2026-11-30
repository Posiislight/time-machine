"""Northwind Supply demo store state: one JSON file, atomic writes, stdlib only."""
import json, os, tempfile, threading

ITEMS = {'paper': ('Copy paper, A4, box of 5 reams', 38.50), 'toner': ('Laser toner cartridge, black', 89.00), 'pens': ('Ballpoint pens, box of 50', 12.40)}
SHIPPING = {'Standard': 8.00, 'Next-day': 25.00}
ADDRESSES = ('HQ', 'Warehouse B')
COUPONS = {'OFFICE15': 0.15}
DECLINED_CARD = '4000000000000002'
MAX_QTY = 1000
NOTIFY_TO = 'procurement@acme.example'


def _seed():
    return {'qty': {'paper': 10, 'toner': 2, 'pens': 5}, 'shipping': 'Standard', 'address': 'HQ', 'coupon': 'OFFICE15',
            'outbox': [], 'payments': [], 'orders': []}


class Store:
    def __init__(self, path):
        self.path = path
        self.lock = threading.RLock()
        if not os.path.exists(path):
            self.reset()

    def _load(self):
        with open(self.path, encoding='utf-8') as f:
            return json.load(f)

    def _save(self, s):
        d = os.path.dirname(os.path.abspath(self.path))
        fd, tmp = tempfile.mkstemp(dir=d, suffix='.tmp')
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as f:
                json.dump(s, f)
            os.replace(tmp, self.path)
        except BaseException:
            if os.path.exists(tmp):
                os.unlink(tmp)
            raise

    @staticmethod
    def _cart(s):
        items = [{'id': i, 'name': ITEMS[i][0], 'qty': s['qty'][i], 'price': ITEMS[i][1]} for i in ITEMS]
        subtotal = round(sum(x['qty'] * x['price'] for x in items), 2)
        discount = round(subtotal * COUPONS.get(s['coupon'], 0), 2)
        total = round(subtotal - discount + SHIPPING[s['shipping']], 2)
        return {'items': items, 'shipping': s['shipping'], 'address': s['address'], 'coupon': s['coupon'], 'subtotal': subtotal, 'total': total}

    def cart(self):
        with self.lock:
            return self._cart(self._load())

    def set_qty(self, item_id, qty):
        if not isinstance(item_id, str) or item_id not in ITEMS:
            raise ValueError('Unknown item')
        if type(qty) is not int or not 0 <= qty <= MAX_QTY:
            raise ValueError(f'Quantity must be a whole number from 0 to {MAX_QTY}')
        with self.lock:
            s = self._load()
            s['qty'][item_id] = qty
            self._save(s)

    def set_shipping(self, method):
        if not isinstance(method, str) or method not in SHIPPING:
            raise ValueError('Unknown shipping method')
        with self.lock:
            s = self._load()
            s['shipping'] = method
            self._save(s)

    def set_address(self, name, notify=True):
        if not isinstance(name, str) or name not in ADDRESSES:
            raise ValueError('Unknown address')
        with self.lock:
            s = self._load()
            s['address'] = name
            if notify:
                s['outbox'].append({'id': len(s['outbox']) + 1, 'to': NOTIFY_TO, 'subject': f'Delivery address changed to {name}'})
            self._save(s)

    def apply_coupon(self, code):
        code = code.strip().upper() if isinstance(code, str) else ''
        if code not in COUPONS:
            raise ValueError('Unknown coupon')
        with self.lock:
            s = self._load()
            s['coupon'] = code
            self._save(s)

    def pay(self, card):
        card = card.replace(' ', '') if isinstance(card, str) else ''
        if not card.isascii() or not card.isdigit() or not 12 <= len(card) <= 19:
            raise ValueError('Enter a card number of 12 to 19 digits')
        r = {'charged': False, 'code': 'card_declined'} if card == DECLINED_CARD else {'charged': True}
        with self.lock:
            s = self._load()
            s['payments'].append({'id': len(s['payments']) + 1, 'card_last4': card[-4:], **r})
            self._save(s)
        return r

    def place_order(self):
        with self.lock:
            s = self._load()
            c = self._cart(s)
            if not any(x['qty'] for x in c['items']):
                raise ValueError('Cart is empty')
            o = {'id': len(s['orders']) + 1, **c}
            s['orders'].append(o)
            s['qty'] = {i: 0 for i in ITEMS}
            self._save(s)
            return o

    def outbox(self):
        with self.lock:
            return self._load()['outbox']

    def payments(self):
        with self.lock:
            return self._load()['payments']

    def orders(self):
        with self.lock:
            return self._load()['orders']

    def reset(self):
        with self.lock:
            self._save(_seed())
