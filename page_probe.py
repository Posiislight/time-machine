"""Page probe: reads what a Maritime Android computer shows through ui_tree. Never navigates.

Maritime documents ui_tree only as "elements with text and centers" (detail adds bounds and ids),
Android only. The parser therefore accepts a flat list or nested children, under `elements`,
`nodes` or `children`, and reads the page URL from a top-level `url` or Chrome's url_bar.
"""
import probes

MAX_NAME = 80
STATE_FLAGS = ('checked', 'selected')


def _elements(node):
    if isinstance(node, list):
        for item in node:
            yield from _elements(item)
    elif isinstance(node, dict):
        if 'text' in node or 'role' in node or 'class' in node:
            yield node
        for field in ('elements', 'nodes', 'children'):
            if field in node:
                yield from _elements(node[field])


def _bare(url):
    url = (url or '').strip().lower()
    for prefix in ('https://', 'http://'):
        if url.startswith(prefix):
            url = url[len(prefix):]
    return url[4:] if url.startswith('www.') else url


def page_url(tree):
    if isinstance(tree, dict) and isinstance(tree.get('url'), str) and tree['url'].strip():
        return tree['url']
    for el in _elements(tree):
        if str(el.get('id', '')).endswith('url_bar') and str(el.get('text', '')).strip():
            return el['text']
    return None


def role_of(el):
    role = el.get('role') or str(el.get('class', '')).rsplit('.', 1)[-1]
    return str(role).strip().lower()


def _value(el):
    for flag in STATE_FLAGS:
        if el.get(flag) is True:
            return flag
    return str(el.get('text', '')).strip()


def parse(tree, target):
    match = (target or {}).get('match') or {}
    want_role = str(match.get('role', '')).strip().lower()
    needle = str(match.get('name_contains', '')).strip().lower()
    base = _bare(target['url']).rstrip('/')
    out = {}
    for el in _elements(tree):
        name = ' '.join(str(el.get('text', '')).split())
        if (want_role and role_of(el) != want_role) or (needle and needle not in name.lower()) or not name:
            continue
        key = f'page:{base}#{role_of(el)}/{name[:MAX_NAME]}'
        n, unique = 2, key
        while unique in out:
            unique, n = f'{key}~{n}', n + 1
        out[unique] = _value(el)
    return out


class PageProbe(probes.ProbeAdapter):
    source = 'page'

    def __init__(self, live=None):
        self.live = live

    def read(self, target):
        target = target or {}
        if not target.get('computer') or not target.get('url'):
            raise ValueError('A page probe needs a computer and a url')
        if self.live is None:
            from live import Live   # lazy: live imports maritime
            self.live = Live()
        tree = self.live.action(target['computer'], {'action': 'ui_tree', 'detail': True})
        shown = page_url(tree)
        if shown is None:
            raise ValueError("Can't tell which page the computer is showing; ui_tree has no url")
        if not _bare(shown).startswith(_bare(target['url']).rstrip('/')):
            raise ValueError(f"The computer is not showing {target['url']}")
        return parse(tree, target)

    def restore(self, target, before, current):
        return None   # page effects undo only through recipes
