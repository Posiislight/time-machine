"""Before/after probes: read an outside system's state so effects can be checked and undone."""
import json
import os

SOURCE_TIER = {'gmail': 'service', 'calendar': 'service', 'sheets': 'service', 'store': 'service', 'shopify': 'service', 'page': 'page', 'maritime_file': 'service', 'maritime_shell': 'service', 'screen': 'page', 'web': 'page'}
SOURCE_LABEL = {'gmail': 'Google Gmail', 'calendar': 'Google Calendar', 'sheets': 'Google Sheets', 'store': 'Northwind Supply', 'shopify': 'Shopify', 'page': 'the page', 'maritime_file': 'the Maritime computer', 'maritime_shell': 'the Maritime computer', 'screen': 'the page', 'web': 'the page'}
PAGE_SOURCES = ('screen', 'web')   # read from the page a person sees, so never worded as an API confirmation
MAX_KEYS = 200
APP = 'app:'   # any connected app, read and restored through its own tools (tool_probe.py): 'app:<server>'
MAX_BYTES = 256_000


def tier(source):
    return 'service' if str(source).startswith(APP) else SOURCE_TIER.get(source, 'none')


def label(source):
    source = str(source)
    return source[len(APP):] if source.startswith(APP) else SOURCE_LABEL.get(source, source)


def check_size(snapshot):
    if len(snapshot) > MAX_KEYS:
        raise ValueError(f'probe snapshot has {len(snapshot)} keys; limit is {MAX_KEYS} keys')
    if len(json.dumps(snapshot).encode('utf-8')) > MAX_BYTES:
        raise ValueError(f'probe snapshot exceeds the 256 KB limit ({MAX_BYTES} bytes)')
    return snapshot


def changed_keys(before, after):
    return sorted(k for k in set(before) | set(after) if k not in before or k not in after or before[k] != after[k])


def evidence(source, detail):
    ok = sum(1 for d in detail if d['ok'])
    if source == 'web' and detail and all('#Page ' in d['key'] for d in detail):   # only moved between pages: nothing was undone
        return ('Returned to page: ' if ok == len(detail) else 'Not returned to page: ') + str(detail[0]['expected'])
    if source in PAGE_SOURCES:
        word = 'Put back, checked on the page' if ok == len(detail) else 'Not restored, checked on the page'
        return f'{word}: {ok} of {len(detail)} values match'
    if tier(source) == 'page':
        return f'Shown on the page: {ok} of {len(detail)} values match'
    return f'Confirmed by {label(source)}: {ok} of {len(detail)} values match'


def observed(source, changed, before, after):
    shown = [f'{k} {before.get(k)} → {after.get(k)}' for k in changed[:3]]
    more = f' and {len(changed) - 3} more' if len(changed) > 3 else ''
    prefix = 'Shown on the page' if tier(source) == 'page' else f'Confirmed by {label(source)}'
    return f'{prefix}: {", ".join(shown)}{more}'


class ProbeAdapter:
    source = ''

    def read(self, target):
        raise NotImplementedError

    def restore(self, target, before, current):
        return None

    def reversibility(self, before, after):
        return 'reversible'

    def role(self, key, before_value, after_value):
        return 'state'

    def appended_kind(self, keys=None):
        return 'external'

    def redoable(self, target):
        return True   # a roll forward may write the recorded after-values

    def matches(self, before, actual, keys):
        return [{'key': k, 'expected': before.get(k), 'actual': actual.get(k), 'ok': before.get(k) == actual.get(k)} for k in keys]


def registry():
    from page_probe import PageProbe   # lazy: page_probe imports this module
    adapters = {'page': PageProbe()}
    import page_vision   # lazy: page_vision imports this module
    if page_vision.enabled():
        import page_state
        adapters['screen'] = page_vision.PageVision()
        adapters['web'] = page_state.PageState(by_hand=adapters['screen'])
    url, token = os.environ.get('STORE_URL', '').strip(), os.environ.get('STORE_ADMIN_TOKEN', '').strip()
    if url and token:
        from store_probe import StoreProbe   # lazy: store_probe imports this module
        adapters['store'] = StoreProbe(url, token)
    shop = [os.environ.get(k, '').strip() for k in ('SHOPIFY_STORE', 'SHOPIFY_CLIENT_ID', 'SHOPIFY_CLIENT_SECRET')]
    if all(shop):
        from shopify_probe import ShopifyProbe   # lazy: shopify_probe imports this module
        adapters['shopify'] = ShopifyProbe(*shop)
    cid, secret, refresh = (os.environ.get(k, '').strip() for k in ('GOOGLE_CLIENT_ID', 'GOOGLE_CLIENT_SECRET', 'GOOGLE_REFRESH_TOKEN'))
    if cid and secret and refresh:
        import google_api   # lazy: google_api imports this module
        auth = google_api.GoogleAuth(cid, secret, refresh)   # one shared token cache; no network until first use
        for name, cls in (('gmail', 'GmailProbe'), ('calendar', 'CalendarProbe'), ('sheets', 'SheetsProbe')):
            adapters[name] = getattr(google_api, cls)(auth)
    return adapters
