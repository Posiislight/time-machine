"""Northwind Supply: shopper HTML pages plus a token-protected JSON API for Time Machine."""
import hmac, html, json, os, re, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlsplit

from store.model import ADDRESSES, SHIPPING, Store

MAX_BODY = 100_000
DECLINED = 'Card declined — nothing was charged.'
CSP = "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
ITEM_ROUTE = re.compile(r'^/api/cart/items/([a-z]{1,20})$')


def esc(v):
    return html.escape(str(v), quote=True)


def money(v):
    return f'${v:,.2f}'


def page(model, query):
    c = model.cart()
    q = parse_qs(query, max_num_fields=10)
    err = (q.get('error') or [''])[0][:200]
    note = (q.get('notice') or [''])[0][:200]
    rows = ''.join(
        f'<tr><td>{esc(i["name"])}</td><td>{money(i["price"])}</td><td><form method="post" action="/shop/qty">'
        f'<input type="hidden" name="item" value="{esc(i["id"])}"><label>Quantity for {esc(i["name"])} '
        f'<input type="number" name="qty" value="{i["qty"]}" min="0" max="1000"></label> <button type="submit">Update quantity</button></form></td></tr>'
        for i in c['items'])
    ship = ''.join(f'<option{" selected" if m == c["shipping"] else ""}>{esc(m)}</option>' for m in SHIPPING)
    addr = ''.join(f'<option{" selected" if a == c["address"] else ""}>{esc(a)}</option>' for a in ADDRESSES)
    msg = (f'<p role="alert" style="color:#b00020">{esc(err)}</p>' if err else '') + (f'<p role="status" style="color:#0a6b2d">{esc(note)}</p>' if note else '')
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Northwind Supply</title><style>body{{font:16px system-ui,sans-serif;max-width:46rem;margin:2rem auto;padding:0 1rem;color:#1a1a1a}}
table{{border-collapse:collapse;width:100%}}td,th{{padding:.4rem;border-bottom:1px solid #ddd;text-align:left}}form{{margin:.5rem 0}}input,select,button{{font:inherit;padding:.3rem}}</style></head>
<body><h1>Northwind Supply</h1><p>Your cart</p>{msg}
<table><tr><th>Product</th><th>Price</th><th>Quantity</th></tr>{rows}</table>
<form method="post" action="/shop/shipping"><label>Shipping method <select name="method">{ship}</select></label> <button type="submit">Set shipping</button></form>
<form method="post" action="/shop/address"><label>Delivery address <select name="name">{addr}</select></label> <button type="submit">Set address</button></form>
<form method="post" action="/shop/coupon"><label>Coupon code <input type="text" name="code" value="{esc(c["coupon"] or "")}" maxlength="40"></label> <button type="submit">Apply coupon</button></form>
<p>Subtotal: {money(c["subtotal"])}<br>Coupon: {esc(c["coupon"] or "none")}<br>Shipping: {esc(c["shipping"])} ({money(SHIPPING[c["shipping"]])})<br>Delivering to: {esc(c["address"])}<br><strong>Total: {money(c["total"])}</strong></p>
<form method="post" action="/shop/pay"><label>Card number <input type="text" name="card" inputmode="numeric" autocomplete="off" maxlength="23"></label> <button type="submit">Pay</button></form>
<form method="post" action="/shop/order"><button type="submit">Place order</button></form></body></html>'''


class Handler(BaseHTTPRequestHandler):
    model = None
    token = ''
    timeout = 10

    def log_message(self, *a):
        pass

    def send(self, status, body, kind, extra=()):
        data = body.encode()
        self.send_response(status)
        for k, v in (('Content-Type', kind), ('Content-Length', str(len(data))), ('Cache-Control', 'no-store'),
                     ('X-Content-Type-Options', 'nosniff'), ('Content-Security-Policy', CSP), *extra):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def js(self, status, obj):
        self.send(status, json.dumps(obj), 'application/json; charset=utf-8')

    def redirect(self, msg=None, key='error'):
        self.send(303, '', 'text/plain', [('Location', f'/?{key}={quote(msg)}' if msg else '/')])

    def authed(self):
        got = self.headers.get('X-Store-Token') or ''
        return hmac.compare_digest(got.encode(), self.token.encode())

    def body(self):
        try:
            n = int(self.headers.get('Content-Length') or '0')
        except ValueError:
            raise ValueError('Invalid request size')
        if n < 0 or n > MAX_BODY:
            self.close_connection = True
            raise ValueError('Invalid request size')
        return self.rfile.read(n).decode('utf-8', 'replace')

    def json_body(self):
        try:
            d = json.loads(self.body() or 'null')
        except (ValueError, RecursionError):
            raise ValueError('Body must be JSON')
        if not isinstance(d, dict):
            raise ValueError('Body must be a JSON object')
        return d

    def do_GET(self):
        u = urlsplit(self.path)
        if u.path == '/':
            return self.send(200, page(self.model, u.query), 'text/html; charset=utf-8')
        if not u.path.startswith('/api/'):
            return self.js(404, {'error': 'Not found'})
        if not self.authed():
            return self.js(401, {'error': 'Unauthorized'})
        m = self.model
        r = {'/api/cart': m.cart, '/api/outbox': m.outbox, '/api/payments': m.payments, '/api/orders': m.orders}.get(u.path)
        self.js(200, r()) if r else self.js(404, {'error': 'Not found'})

    def api(self, method, path):
        m = self.model
        im = ITEM_ROUTE.match(path)
        if method == 'PATCH' and im:
            m.set_qty(im.group(1), self.json_body().get('qty'))
        elif (method, path) == ('PUT', '/api/cart/shipping'):
            m.set_shipping(self.json_body().get('method'))
        elif (method, path) == ('PUT', '/api/cart/address'):
            b = self.json_body()
            if not isinstance(b.get('notify', True), bool):
                raise ValueError('notify must be true or false')
            m.set_address(b.get('name'), b.get('notify', True))
        elif (method, path) == ('POST', '/api/cart/coupon'):
            m.apply_coupon(self.json_body().get('code'))
        elif (method, path) == ('POST', '/api/cart/pay'):
            r = m.pay(self.json_body().get('card'))
            return self.js(200 if r['charged'] else 402, r)
        elif (method, path) == ('POST', '/api/order'):
            return self.js(200, m.place_order())
        elif (method, path) == ('POST', '/api/reset'):
            m.reset()
        else:
            return self.js(404, {'error': 'Not found'})
        self.js(200, m.cart())

    def shop(self, path):
        f = {k: v[0] for k, v in parse_qs(self.body(), max_num_fields=20).items()}
        m = self.model
        if path == '/shop/qty':
            try:
                qty = int(f.get('qty', ''))
            except ValueError:
                raise ValueError('Quantity must be a whole number from 0 to 1000')
            m.set_qty(f.get('item'), qty)
        elif path == '/shop/shipping':
            m.set_shipping(f.get('method'))
        elif path == '/shop/address':
            m.set_address(f.get('name'))
        elif path == '/shop/coupon':
            m.apply_coupon(f.get('code'))
        elif path == '/shop/pay':
            if not m.pay(f.get('card'))['charged']:
                return self.redirect(DECLINED)
            return self.redirect('Card accepted. Place your order to finish.', 'notice')
        elif path == '/shop/order':
            return self.redirect(f'Order {m.place_order()["id"]} placed.', 'notice')
        else:
            return self.js(404, {'error': 'Not found'})
        self.redirect()

    def mutate(self, method):
        path = urlsplit(self.path).path
        shopper = path.startswith('/shop/')
        if not shopper and not path.startswith('/api/'):
            return self.js(404, {'error': 'Not found'})
        if not shopper and not self.authed():
            return self.js(401, {'error': 'Unauthorized'})
        try:
            self.shop(path) if shopper else self.api(method, path)
        except ValueError as e:
            self.redirect(str(e)) if shopper else self.js(400, {'error': str(e)})

    def do_POST(self):
        self.mutate('POST')

    def do_PUT(self):
        self.mutate('PUT')

    def do_PATCH(self):
        self.mutate('PATCH')


def make_server(model, token, host='0.0.0.0', port=int(os.environ.get('PORT', 8080))):
    if not token:
        raise ValueError('Admin token must not be empty')
    h = type('StoreHandler', (Handler,), {'model': model, 'token': token})
    return ThreadingHTTPServer((host, port), h)


if __name__ == '__main__':
    tok = os.environ.get('STORE_ADMIN_TOKEN', '')
    if not tok:
        sys.exit('STORE_ADMIN_TOKEN is required')
    srv = make_server(Store(os.environ.get('STORE_DATA', 'store-data.json')), tok)
    print(f'Northwind Supply on port {srv.server_address[1]}')
    srv.serve_forever()
