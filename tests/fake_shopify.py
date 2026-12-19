"""Test-only Shopify Admin API: the token endpoint and the GraphQL calls shopify_probe makes, with Shopify's documented reply shapes."""
import json
import urllib.parse

PRODUCTS = [('101', '201', 'espresso-machine', 'Espresso Machine', '349.00'), ('102', '202', 'burr-grinder', 'Burr Grinder', '129.00'),
            ('103', '203', 'pour-over-kettle', 'Pour-over Kettle', '79.00')]


class FakeShopify:
    def __init__(self, secret='s3cret'):
        self.secret, self.tokens, self.calls, self.down = secret, 0, [], False
        self.products = {p: {'id': p, 'vid': v, 'handle': h, 'title': t, 'status': 'ACTIVE', 'price': price, 'compare': None}
                         for p, v, h, t, price in PRODUCTS}
        self.orders, self.deny_orders, self.more, self.user_error, self.expired = [], False, False, None, set()

    def price(self, handle):
        return next(p['price'] for p in self.products.values() if p['handle'] == handle)

    def set_price(self, handle, price):
        next(p for p in self.products.values() if p['handle'] == handle)['price'] = price

    def buy(self, handle):
        n = 1001 + len(self.orders)
        self.orders.insert(0, {'id': f'gid://shopify/Order/{n}', 'name': f'#{n}',
                               'totalPriceSet': {'shopMoney': {'amount': self.price(handle), 'currencyCode': 'USD'}}})

    def __call__(self, url, data, headers):
        if self.down:
            raise OSError('connection refused')
        if url.endswith('/admin/oauth/access_token'):
            form = dict(urllib.parse.parse_qsl(data.decode()))
            if form.get('client_secret') != self.secret or form.get('grant_type') != 'client_credentials':
                return 400, {'error': 'invalid_client', 'error_description': 'bad credentials'}
            self.tokens += 1
            return 200, {'access_token': f'tok-{self.tokens}', 'scope': 'write_products,read_orders', 'expires_in': 86399}
        if headers.get('X-Shopify-Access-Token') != f'tok-{self.tokens}' or headers['X-Shopify-Access-Token'] in self.expired:
            return 401, {'errors': '[API] Invalid API key or access token (unrecognized login or wrong password)'}
        body = json.loads(data)
        query, v = body['query'], body.get('variables') or {}
        self.calls.append(query.split('(')[0].split('{')[0].strip())
        if 'productVariantsBulkUpdate' in query:
            return self._write('productVariantsBulkUpdate', self._variants, v)
        if 'productUpdate' in query:
            return self._write('productUpdate', self._product, v)
        if 'orders(' in query:
            if self.deny_orders:
                return 200, {'errors': [{'message': 'Access denied for orders field.', 'extensions': {'code': 'ACCESS_DENIED'}}]}
            return 200, {'data': {'orders': {'nodes': self.orders[:50]}}}
        nodes = [{'id': f"gid://shopify/Product/{p['id']}", 'handle': p['handle'], 'title': p['title'], 'status': p['status'],
                  'variants': {'nodes': [{'id': f"gid://shopify/ProductVariant/{p['vid']}", 'title': 'Default Title', 'price': p['price'],
                                          'compareAtPrice': p['compare']}], 'pageInfo': {'hasNextPage': False}}} for p in self.products.values()]
        return 200, {'data': {'products': {'nodes': nodes, 'pageInfo': {'hasNextPage': self.more}}}}

    def _write(self, name, fn, v):
        errors = [{'field': ['price'], 'message': self.user_error}] if self.user_error else fn(v)
        return 200, {'data': {name: {'userErrors': errors}}}

    def _variants(self, v):
        p = self.products.get(v['productId'].rsplit('/', 1)[-1])
        if not p:
            return [{'field': ['productId'], 'message': 'Product does not exist'}]
        for item in v['variants']:
            p['price'], p['compare'] = item.get('price', p['price']), item.get('compareAtPrice', p['compare'])
        return []

    def _product(self, v):
        p = self.products.get(v['product']['id'].rsplit('/', 1)[-1])
        if not p:
            return [{'field': ['id'], 'message': 'Product does not exist'}]
        p['title'], p['status'] = v['product'].get('title', p['title']), v['product'].get('status', p['status'])
        return []
