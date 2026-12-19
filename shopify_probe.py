"""Shopify probe: reads a shop's products, prices and orders through the Admin GraphQL API, and puts products and prices back.

Works on a shop you own, with an app from the same Shopify organization (client credentials grant). Needs the
write_products and read_orders scopes. Orders, and products the agent created, are recorded but never taken back.
"""
import concurrent.futures
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import probes

API_VERSION = '2026-10'
TIMEOUT = 20
MAX_PRODUCTS, MAX_VARIANTS, RECENT_ORDERS = 25, 10, 50
SHOP = re.compile(r'[a-z0-9][a-z0-9-]*')
ORDER = 'shopify:order:'

PRODUCTS = '''query Products($products: Int!, $variants: Int!) { products(first: $products) { pageInfo { hasNextPage }
  nodes { id handle title status variants(first: $variants) { pageInfo { hasNextPage } nodes { id title price compareAtPrice } } } } }'''
ORDERS = '''query Orders($orders: Int!) { orders(first: $orders, sortKey: CREATED_AT, reverse: true) {
  nodes { id name totalPriceSet { shopMoney { amount currencyCode } } } } }'''
SET_VARIANTS = '''mutation SetVariants($productId: ID!, $variants: [ProductVariantsBulkInput!]!) {
  productVariantsBulkUpdate(productId: $productId, variants: $variants) { userErrors { field message } } }'''
SET_PRODUCT = '''mutation SetProduct($product: ProductUpdateInput!) { productUpdate(product: $product) { userErrors { field message } } }'''


def default_request(url, data, headers):
    req = urllib.request.Request(url, data=data, method='POST', headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as response:
            raw, status = response.read(5_000_001), response.status
    except urllib.error.HTTPError as error:
        raw, status = error.read(100_000), error.code
    try:
        return status, json.loads(raw)
    except ValueError:
        return status, {}


def shop_name(text):
    """'https://My-Shop.myshopify.com/' or 'my-shop' -> 'my-shop'."""
    name = re.sub(r'^https?://', '', str(text or '').strip().lower())
    name = re.sub(r'^admin\.shopify\.com/store/', '', name).split('/')[0].split(':')[0].removesuffix('.myshopify.com')
    if not SHOP.fullmatch(name):
        raise ValueError('SHOPIFY_STORE must be your shop name, such as my-shop or my-shop.myshopify.com')
    return name


def products_url(env=None):
    """The connected shop's products page, for the example tasks; None unless all three keys are there, as nothing could be undone without them."""
    env = os.environ if env is None else env
    if not all(str(env.get(k) or '').strip() for k in ('SHOPIFY_STORE', 'SHOPIFY_CLIENT_ID', 'SHOPIFY_CLIENT_SECRET')):
        return None
    try:
        return f"https://admin.shopify.com/store/{shop_name(env['SHOPIFY_STORE'])}/products"
    except ValueError:
        return None


COMPUTER_USER = 'shopify-demo'   # Maritime keeps one computer per user name: the one a person signed in to Shopify on


def computer_user(task, adapters):
    """Whose saved computer a task must run on: the signed-in Shopify one for a task on the watched shop, else None.
    Raises when the shop is not connected or cannot be read, because nothing the agent did there could be undone."""
    import autorun   # lazy: the dashboard plane
    shop, target = adapters.get('shopify'), autorun.target_from(task)
    if not target or not (target['host'] == 'admin.shopify.com' or target['host'].endswith('.myshopify.com')):
        return None
    if not (shop and shop.serves(target['url'])):
        raise ValueError('Not started: this Time Machine is not connected to that Shopify store, so it could not undo anything there.')
    try:
        shop.read({})
    except Exception as error:
        raise ValueError('Not started: Time Machine cannot read the Shopify store, so it could not undo anything there. ' + str(error)) from None
    return COMPUTER_USER


def number(gid):
    return str(gid).rsplit('/', 1)[-1]


class ShopifyProbe(probes.ProbeAdapter):
    source = 'shopify'
    label = 'Shopify'
    everything = ['products', 'prices', 'orders']

    def __init__(self, shop, client_id, client_secret, request=None, clock=time.time):
        self.shop, self._id, self._secret = shop_name(shop), client_id, client_secret
        self.request, self.clock = request or default_request, clock
        self.base = f'https://{self.shop}.myshopify.com/admin'
        self._token, self._expires, self._lock = None, 0, threading.Lock()

    def serves(self, url):
        """True only for this shop's own admin or storefront: admin.shopify.com is shared by every shop."""
        text = str(url or '').strip().lower()
        parts = urllib.parse.urlsplit(text if '//' in text else '//' + text)
        if parts.hostname == 'admin.shopify.com':
            return (parts.path + '/').startswith(f'/store/{self.shop}/')
        return parts.hostname == self.shop + '.myshopify.com'

    # -- transport -----------------------------------------------------------------------------
    def _access(self, renew=False):
        with self._lock:
            if renew or not self._token or self.clock() > self._expires - 300:
                form = urllib.parse.urlencode({'grant_type': 'client_credentials', 'client_id': self._id, 'client_secret': self._secret})
                status, body = self.request(self.base + '/oauth/access_token', form.encode(), {'Content-Type': 'application/x-www-form-urlencoded'})
                if status != 200 or not isinstance(body, dict) or not body.get('access_token'):
                    why = body.get('error') if isinstance(body, dict) else None
                    raise ValueError(f'Shopify refused the app credentials (HTTP {status}{": " + str(why)[:80] if why else ""}). '
                                     'Check that the app is installed on this shop and belongs to the same organization.')
                self._token, self._expires = body['access_token'], self.clock() + int(body.get('expires_in') or 0)
            return self._token

    def graphql(self, query, variables):
        data = json.dumps({'query': query, 'variables': variables}).encode()
        url = f'{self.base}/api/{API_VERSION}/graphql.json'
        for renew in (False, True):
            status, body = self.request(url, data, {'Content-Type': 'application/json', 'X-Shopify-Access-Token': self._access(renew)})
            if status != 401:
                break
        errors = body.get('errors') if isinstance(body, dict) else None
        if status != 200 or errors or not isinstance(body, dict) or not isinstance(body.get('data'), dict):
            said = '; '.join(str(e.get('message')) for e in errors if isinstance(e, dict)) if isinstance(errors, list) else str(errors or '')
            raise ValueError(f'Shopify could not answer (HTTP {status}): {said[:300] or "no data"}')
        return body['data']

    def _write(self, mutation, name, variables):
        result = self.graphql(mutation, variables).get(name) or {}
        if result.get('userErrors'):
            raise ValueError('Shopify refused the change: ' + '; '.join(str(e.get('message')) for e in result['userErrors'])[:300])

    # -- probe ---------------------------------------------------------------------------------
    def read(self, target):
        self._access(False)   # one token for both questions, then ask them together: half the waiting
        with concurrent.futures.ThreadPoolExecutor(1) as pool:
            orders = pool.submit(self.graphql, ORDERS, {'orders': RECENT_ORDERS})
            found, out = self.graphql(PRODUCTS, {'products': MAX_PRODUCTS, 'variants': MAX_VARIANTS})['products'], {}
            orders = orders.result()
        if found['pageInfo']['hasNextPage'] or any(p['variants']['pageInfo']['hasNextPage'] for p in found['nodes']):
            # a partial view could miss what a step changed, so refuse instead of recording it as "nothing changed"
            raise ValueError(f'This shop has more than {MAX_PRODUCTS} products, or a product with more than {MAX_VARIANTS} variants; Time Machine cannot watch all of it')
        for p in found['nodes']:
            pid, handle = number(p['id']), p['handle']
            out[f'shopify:product:{pid}:{handle}:title'], out[f'shopify:product:{pid}:{handle}:status'] = p['title'], p['status']
            for v in p['variants']['nodes']:
                name = handle if v['title'] == 'Default Title' else handle + '/' + re.sub(r'[^a-z0-9]+', '-', v['title'].lower()).strip('-')
                key = f"shopify:variant:{pid}:{number(v['id'])}:{name}:"
                out[key + 'price'], out[key + 'compare_at'] = v['price'], v['compareAtPrice']
        for o in orders['orders']['nodes']:
            money = o['totalPriceSet']['shopMoney']
            out[ORDER + number(o['id'])] = f"Order {o['name']} placed, total {money['amount']} {money['currencyCode']}"
        return out

    def role(self, key, before_value, after_value):
        if key.startswith(ORDER):
            return 'append_only'
        # a product that did not exist before has no earlier state to put back; an empty compare-at price does
        return 'append_only' if before_value is None and not key.endswith(':compare_at') else 'state'

    def appended_kind(self, keys=None):
        return 'payment' if any(k.startswith(ORDER) for k in keys or []) else 'external'

    def restore(self, target, before, current):
        products, variants = {}, {}
        for key, value in sorted(before.items()):
            parts = key.split(':')
            kind, field = parts[1], parts[-1]
            if kind not in ('product', 'variant') or (value is None and field != 'compare_at'):
                raise ValueError(f'No earlier value was recorded for {key}')
            if kind == 'product':
                products.setdefault(parts[2], {})[field] = value
            else:
                variants.setdefault(parts[2], {}).setdefault(parts[3], {})['price' if field == 'price' else 'compareAtPrice'] = value
        calls = []
        for pid, fields in products.items():
            self._write(SET_PRODUCT, 'productUpdate', {'product': {'id': f'gid://shopify/Product/{pid}', **fields}})
            calls.append('productUpdate ' + pid)
        for pid, items in variants.items():
            self._write(SET_VARIANTS, 'productVariantsBulkUpdate', {
                'productId': f'gid://shopify/Product/{pid}',
                'variants': [{'id': f'gid://shopify/ProductVariant/{vid}', **fields} for vid, fields in items.items()]})
            calls.append('productVariantsBulkUpdate ' + pid)
        return {'calls': calls}
