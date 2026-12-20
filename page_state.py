"""Undo on a site no API watches, from the page's own contents: its controls, its rows and what it saved in the browser.

No model decides what changed or whether it is back. A step is recorded from one read before it and one after; putting it
back writes the earlier saved values or uses the same control again; success means the page was opened afresh and the
earlier values were read on it. Moving to another page is kept apart: it is returned to, never called an undone change.
"""
import json
import re
import urllib.parse
import zlib

import probes
from page_vision import Unclear, address

UNSEEN = '(not shown on the page)'
MOST_ROWS = 150     # page_agent.py reads no more rows than this
ROWS_AT_ONCE = 8   # more rows than this coming or going with one click is a list being loaded or opened, not an edit
MAX_SAVED = 60_000
# What sites keep for themselves: visits, adverts, experiments, sign-ins. Never recorded, never written back.
HOUSEKEEPING = re.compile(r'(?:^_|sess|remember|\bsid\b|token|csrf|xsrf|auth|jwt|login|credential|secret|passw|optimizely|amplitude|mixpanel|^mp_|^ajs|segment|hubspot|intercom|datadog|'
                          r'sentry|analytics|metric|telemetry|glean|tracking|visitor|visit|uuid|guid|^cf_|\bga\b|^gtm|gclid|doubleclick|adserv|advert|impression|banner|'
                          r'campaign|consent|experiment|bucket|module[-_]?store|ab[-_]?test|last[-_]?(?:active|seen|visit|run|update|fetch)|timestamp|expir|heartbeat|cache|recent(?:ly)?[-_]?view|log[-_]?events?)', re.I)
VOLATILE = re.compile(r'(?:time|date|stamp|_at$|At$|last|expires?|nonce|uuid|session|visit|count(?:er)?$|version$)', re.I)
CLOCK = re.compile(r'^(?:1[5-9]\d{8}(?:\d{3}|\.\d+)?|\d{4}-\d\d-\d\dT[\d:.]+Z?|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$', re.I)
PLANNED = re.compile(r'due|start|end|birth|dead_?line|schedul|event|remind|appoint', re.I)   # a date a person chose, not a clock
COUNTERS = re.compile(r'^(?:version(?:nonce)?|visits?|(?:visit|session|view)_?count|updated|seed)$', re.I)
PRIVATE = re.compile(r'"[^"]*(?i:token|secret|passw|auth|jwt|credential|api_?key|session_?id)[^"]*"\s*:\s*"[^"]+|^[0-9a-f]{32,}$|^(?=.*\d)(?=.*[a-z])(?=.*[A-Z])[A-Za-z0-9+/=]{24,}$')
LOADED = re.compile(r'loaded|page_?view|viewed', re.I)
CHOICE = re.compile(r'theme|dark|mode|colou?rs?|lang|language|locale|currency|region|country|prefs?|preferences?|settings?|options?|font|size|layout|units?|filter|sort|cart|basket|wishlist|favou?rites?|saved|compare', re.I)
PREFERENCE = re.compile(r'theme|dark|mode|colou?r|lang|locale|curr|region|country|pref|setting|option|font|size|layout|view|unit|filter|sort|cart|basket|wish|favou?r|saved|compare', re.I)
GOODS = re.compile(r'\b(?:add|remove|delete|cart|bag|basket)\b|^[x\u00d7\u2715]$', re.I)   # a button that puts an item in a cart or takes it out
COUNT = 'Items in '   # a cart's counter, named by page_agent
SENDING = re.compile(r'\b(?:confirm|invite|share|bid|buy|purchase|check ?out|transfer|request|rsvp|complete (?:the |my |your )?(?:booking|reservation|order|purchase|payment|registration|application)|send|submit|post|publish|reply|comment|order|book|reserve|donate|subscribe|sign ?up|register|apply|pay)\b', re.I)

COMMITTED = re.compile(r'\b(?:bid|booking|reservation|appointment|reserve|book now|pay|buy now|place (?:the |your |my )?order|purchase|donate)\b', re.I)
ACTS = re.compile(r'^(?:add[-_]?to[-_]?(?:cart|basket|bag|wishlist)|remove(?:[-_]item)?|delete|destroy|log[-_]?out|sign[-_]?out|unsubscribe|confirm|vote|undo[-_]item)$', re.I)


def acts_when_opened(url):
    """Some addresses do something each time they are opened (?add-to-cart=123, /item/5/delete). Those are never opened again."""
    parts = urllib.parse.urlsplit(str(url))
    path = [p for p in parts.path.split('/') if p]
    query = urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
    return any(ACTS.match(p) for p in path) or ('cart' in path and 'add' in path) or any(ACTS.match(k) or k in ('action', 'do', 'op') and (ACTS.match(v) or v == 'add') for k, v in query)


def enabled(env=None):
    import page_vision
    return page_vision.enabled(env)


def _noise(name, value):
    """A clock, an id or a visit counter: different every time. A number or a date a person chose is not."""
    if isinstance(value, (dict, list, bool)) or PLANNED.search(name):
        return False
    if CLOCK.match(str(value)):
        return bool(VOLATILE.search(name)) or '-' not in str(value)[:5]   # a written-out date counts unless its name says it is a clock
    return isinstance(value, (int, float)) and bool(COUNTERS.match(name))


def _leaves(value):
    if isinstance(value, dict):
        return {k: _leaves(v) for k, v in sorted(value.items()) if not _noise(str(k), v)}
    return [_leaves(v) for v in value] if isinstance(value, list) else value


def meaning(value):
    """A saved value without its clocks and ids: the same setting saved twice means the same."""
    if not isinstance(value, str):
        return value
    try:
        parsed = json.loads(value)
    except ValueError:
        return None if CLOCK.match(value) else value
    return _leaves(parsed) if isinstance(parsed, (dict, list)) else (None if CLOCK.match(value) else value)


def same_value(a, b):
    if a is None or b is None:
        return a is b
    return meaning(a) == meaning(b)


def _cookie(value):
    return value['value'] if isinstance(value, dict) and 'value' in value else value


def _too_big(value):
    return isinstance(value, dict) and 'big' in value   # only its fingerprint was kept: it can be compared, not written back


def brief(value):
    """How a saved value is shown: short ones as they are, long ones by a fingerprint."""
    if value is None:
        return None
    text = value if isinstance(value, str) else json.dumps(value, sort_keys=True)
    if len(text) <= 60 and not text.startswith(('{', '[')):
        return text
    known = meaning(value)
    return f'saved version {zlib.crc32(json.dumps(known, sort_keys=True).encode()):08x}'


def _host(url):
    return address(url).split('/', 1)[0]


def _document(url):
    return str(url).split('#', 1)[0]


def _saved_name(part, key):
    return key.split('|', 1)[0] if part == 'cookies' else key   # a cookie's key also holds its domain and path


def saved_changes(before, after, restless):
    out = {'local': {}, 'cookies': {}}
    for part in out:
        for k in set(before[part]) | set(after[part]):
            old, new = before[part].get(k), after[part].get(k)
            name = _saved_name(part, k)
            if k in restless.get(part, ()) or HOUSEKEEPING.search(name) or same_value(*((_cookie(old), _cookie(new)) if part == 'cookies' else (old, new))):
                continue
            if any('eyJ' in str(_cookie(v))[:40] or PRIVATE.search(str(_cookie(v))) for v in (old, new)):   # a sign-in token under an innocent name
                continue
            out[part][k] = [old, new]
    return out


def _chosen(name, old, elsewhere):
    """Is this saved value a choice, or something the page stored because it was opened?"""
    if LOADED.search(name) or not PREFERENCE.search(name):
        return False
    words = [w.lower() for w in re.findall(r'[A-Z]?[a-z]+|[A-Z]+', name)]
    return not elsewhere or any(CHOICE.fullmatch(w) for w in words) and not (old is None and {'country', 'region'} & set(words))


def _twins(names):
    """How many things on the page share each name: 'Email' and 'Email ~2' are told apart by order only."""
    out = {}
    for n in names:
        base = re.sub(r' ~\d+$', '', n)
        out[base] = out.get(base, 0) + 1
    return out


class PageState(probes.ProbeAdapter):
    source = 'web'

    def __init__(self, live=None, by_hand=None):
        self._live, self.by_hand = live, by_hand   # by_hand: PageVision, for what only clicking through the site can put back
        self._ready = set()

    @property
    def live(self):
        if self._live is None:
            from live import Live
            self._live = Live()
        return self._live

    def ready(self, computer):
        """Switch the reader on for this computer. Called before a run opens its page, because it may restart the browser."""
        if hasattr(self.live, 'open_page_reader') and not self.live.open_page_reader(computer):
            raise Unclear("The browser on this computer can't be read")
        self._ready.add(computer)

    # -- recording -------------------------------------------------------------------------------
    def before(self, computer, action=None):
        args = {'twice': True}
        if action and action['action'] in ('left_click', 'triple_click') and action.get('coordinate'):
            args['click'] = action['coordinate'][:2]
        elif action:
            args['focus'] = True
        return self.live.page(computer, args)

    def after(self, computer, before):
        """What the step did: {'kind': 'change' | 'page' | 'sent', ...} or None when nothing on the page moved."""
        return self.compare(computer, before, self.live.page(computer, {'calm': True}))

    def compare(self, computer, b, a):
        host, restless = _host(b['url']), b.get('restless') or {}
        same_host, same_page = host == _host(a['url']), address(b['url']) == address(a['url'])
        moved, reloaded = b['url'] != a['url'], b['doc'] != a['doc']
        saved = saved_changes(b, a, restless) if same_host else {'local': {}, 'cookies': {}}
        if reloaded:   # a page saves things of its own while it loads: only something named like a choice is this step's
            saved = {part: {k: v for k, v in values.items() if _chosen(_saved_name(part, k), v[0], not same_page)} for part, values in saved.items()}
        stored = any(not _too_big(v) for part in saved.values() for pair in part.values() for v in [pair[0] if _too_big(pair[0]) else pair[1]])
        controls, rows, goods = {}, {}, {}
        clicked = b.get('clicked') or {}
        if same_page:
            controls = {k: [b['controls'][k], a['controls'][k]] for k in set(b['controls']) & set(a['controls'])
                        if b['controls'][k] != a['controls'][k] and k not in restless.get('controls', ())}
            rows = {k: [b['rows'].get(k), a['rows'].get(k)] for k in set(b['rows']) ^ set(a['rows']) if k not in restless.get('rows', ())}
            if len(rows) > ROWS_AT_ONCE:
                rows = {}
            if any(k.startswith(COUNT) for k in controls) or GOODS.search((clicked.get('label') or '').strip()):   # an item leaves a cart together with its quantity box
                goods = {k: [b['controls'].get(k), a['controls'].get(k)] for k in set(b['controls']) ^ set(a['controls'])
                         if k not in restless.get('controls', ()) and str(b['controls'].get(k) or a['controls'].get(k)).isdigit()}
                if len(goods) > ROWS_AT_ONCE:
                    goods = {}
        posted = reloaded and clicked.get('submits') and clicked.get('method') == 'post' and not clicked.get('search')
        if posted and (SENDING.search(clicked.get('label') or '') or not (stored or controls or rows or goods)):
            return {'kind': 'sent', 'to': _host(a['url']), 'label': clicked.get('label') or 'the form', 'posted': True}
        label, button = clicked.get('label') or '', clicked.get('tag') != 'a'
        if button and (moved or stored or controls or rows or goods) and (
                COMMITTED.search(label) or SENDING.search(label) and not stored and not clicked.get('search') and (not same_page or rows and not controls)):
            return {'kind': 'sent', 'to': _host(a['url']), 'label': label, 'posted': False}   # a button without a form can send just as well
        if acts_when_opened(b['url']) and (moved or stored or controls or rows or goods):
            return {'kind': 'unsure', 'why': f"going back would open {address(b['url'])[:120]} again, and that address does something each time it is opened"}
        if not stored and moved and not (same_page and not reloaded and (controls or rows or goods) and _document(b['url']) == _document(a['url'])):
            key = f"web:{host}#Page {address(a['url'])}"[:160]
            return {'kind': 'page', 'before': {key: b['url']}, 'after': {key: a['url']}, 'changed': {key: 'state'},
                    'target': {'computer': computer, 'url': b['url'], 'kind': 'page', 'to': a['url']}}
        if not (stored or controls or rows or goods):
            return None
        if not (stored or rows) and all(k.startswith(COUNT) for k in {**controls, **goods}) and any((old or '0') != '0' for old, _ in {**controls, **goods}.values()):
            k, (old, new) = next(iter({**controls, **goods}.items()))
            return {'kind': 'unsure', 'why': f'"{k}" went from {old} to {new or 0}, but the page does not say which item that was, so it cannot be put back safely'}
        names = lambda k: f'web:{host}#{k}'[:200]
        was, now, changed = {}, {}, {}
        for k, (old, new) in controls.items():
            was[names(k)], now[names(k)], changed[names(k)] = old, new, 'state'
        for k, (old, new) in {**rows, **goods}.items():
            key = names('Item: ' + k)
            changed[key] = 'state'
            if old:
                was[key] = old
            if new:
                now[key] = new
        visible = bool(changed)
        for part in saved:
            for k, (old, new) in saved[part].items():
                key = names(f'Saved setting {_saved_name(part, k)}')
                changed[key] = 'derived' if visible else 'state'   # the person sees the control; the saved value behind it is checked too
                if old is not None:
                    was[key] = brief(_cookie(old))
                if new is not None:
                    now[key] = brief(_cookie(new))
        steady = [k for k in b['controls'] if b['controls'][k] == a['controls'].get(k)][:6] + [r for r in b['rows'] if r in a['rows']][:6] + \
                 [h for h in b['headings'] if h in a['headings']][:4]
        steady = list(dict.fromkeys(steady))   # a title shown three times is one landmark
        twins = {k: n for k, n in _twins(a['controls']).items() if n > 1 and any(re.sub(r' ~\d+$', '', c) == k for c in controls)}
        others = {'controls': {k: str(v)[:200] for k, v in b['controls'].items() if a['controls'].get(k) == v and k not in restless.get('controls', ())},
                  'still': not restless.get('rows') and max(len(b['rows']), len(a['rows'])) < MOST_ROWS and set(b['rows']) ^ set(a['rows']) == set(rows),
                  'rows': [k for k in b['rows'] if k in a['rows'] and k not in restless.get('rows', ())]}
        others['controls'] = dict(list(others['controls'].items())[:120])
        if any(was.get(k) == now.get(k) for k in changed):   # nothing can be put back, or claimed, where nothing differs
            changed = {k: role for k, role in changed.items() if was.get(k) != now.get(k)}
            if 'state' not in changed.values():
                return None
        size = len(json.dumps(saved))
        target = {'computer': computer, 'url': b['url'], 'kind': 'change', 'saved': saved if size <= MAX_SAVED else {'local': {}, 'cookies': {}},
                  'too_big': size > MAX_SAVED, 'controls': {k: v for k, v in controls.items()}, 'rows': rows, 'goods': goods, 'steady': steady,
                  'others': others, 'twins': twins}
        return {'kind': 'change', 'stored': stored, 'before': was, 'after': now, 'changed': changed, 'target': target}

    # -- reading back ----------------------------------------------------------------------------
    def _values(self, target, state):
        """The recorded keys as the page has them now. A control that is not on the page is UNSEEN, never assumed."""
        if address(state['url']) != address(target['url']):
            raise Unclear(f"{target['url']} opened another page instead ({address(state['url'])})")
        steady = set(target.get('steady') or [])
        seen = set(state['controls']) | set(state['rows']) | set(state['headings'])
        if len(seen & steady) * 2 < len(steady):   # an error page or a sign-in wall has no rows either: that is not "removed"
            raise Unclear('The page did not show what it showed before, so nothing on it can be compared')
        if not steady and (target.get('rows') or target.get('goods')):
            raise Unclear('The page shows nothing else to tell whether it loaded, so a missing item proves nothing')
        host = _host(target['url'])
        out, twins = {}, _twins(state['controls'])
        for k in target.get('controls') or {}:
            base = re.sub(r' ~\d+$', '', k)
            same = twins.get(base, 0) == (target.get('twins') or {}).get(base, 1)   # with one of two namesakes gone, the name may mean the other
            out[f'web:{host}#{k}'[:200]] = state['controls'].get(k, UNSEEN) if same or 'twins' not in target else UNSEEN
        for k in target.get('rows') or {}:
            if k in state['rows']:
                out[f'web:{host}#Item: {k}'[:200]] = 'shown'
            elif len(state['rows']) >= MOST_ROWS:   # it may be further down than was read
                out[f'web:{host}#Item: {k}'[:200]] = UNSEEN
        for k in target.get('goods') or {}:
            if k in state['controls']:
                out[f'web:{host}#Item: {k}'[:200]] = state['controls'][k]
        for part, values in (target.get('saved') or {}).items():
            for k in values:
                value = _cookie(state[part].get(k))
                if value is not None:
                    out[f'web:{host}#Saved setting {_saved_name(part, k)}'[:200]] = brief(value)
        return out

    def read(self, target):
        """Open the page afresh by its address, then read what it really kept. For a page step: only where the browser is."""
        if target.get('kind') == 'page':
            state = self.live.page(target['computer'], {})
            return {f"web:{_host(target['url'])}#Page {address(target['to'])}"[:160]: state['url']}
        return self._values(target, self.live.page(target['computer'], {'open': target['url'], 'calm': True}))

    def peek(self, target):
        state = self.live.page(target['computer'], {})
        if target.get('kind') == 'page':
            return {f"web:{_host(target['url'])}#Page {address(target['to'])}"[:160]: state['url']}
        return self._values(target, state)

    # -- comparing -------------------------------------------------------------------------------
    def matches(self, before, actual, keys):
        """Something that cannot be seen is never a match, whatever else is."""
        return [{'key': k, 'expected': before.get(k), 'actual': actual.get(k), 'ok': before.get(k) == actual.get(k)} for k in keys]

    def drift(self, target, after, current, keys):
        if target.get('kind') == 'page':   # going back to a page overwrites nothing, wherever the browser is now
            return []
        everything = sorted(set(keys) | {k for k in set(after) | set(current) if '#Saved setting ' in k})
        rows = [r for r in self.matches(after, current, everything) if r['actual'] != UNSEEN]
        if not rows:
            raise Unclear('Nothing this step changed is shown on the page any more, so it cannot be checked')
        return rows

    def already(self, target, before, current, keys):
        """The site itself dropped the change when the page was opened again."""
        keys = sorted(set(keys) | {k for k in set(before) | set(current) if '#Saved setting ' in k})
        if any(not v[0] for v in {**(target.get('rows') or {}), **(target.get('goods') or {})}.values()):
            return None   # an added item that is not listed may be on page two or behind a tab: that is not proof it is gone
        rows = self.matches(before, current, keys)
        return rows if rows and len(rows) == len(keys) and all(r['ok'] for r in rows) else None

    def compared(self, target, changed):
        return sorted(changed)

    def redoable(self, target):
        return False

    # -- putting back ----------------------------------------------------------------------------
    def restore(self, target, before, current):
        computer, url = target['computer'], target['url']
        if target.get('kind') == 'page':
            self.live.page(computer, {'open': url})
            return None
        saved = target.get('saved') or {}
        local = {k: v[0] for k, v in (saved.get('local') or {}).items() if v[0] is None or isinstance(v[0], str)}
        state = self.live.page(computer, {'open': url, 'local': local, 'cookies': {k: v[0] for k, v in (saved.get('cookies') or {}).items()}})
        self._values(target, state)
        wanted = {k: v[0] for k, v in (target.get('controls') or {}).items() if state['controls'].get(k, v[0]) != v[0]}
        if wanted:   # the site keeps this one itself: use the same control again
            start, state = state, self.live.page(computer, {'set': wanted})
            if any(state['controls'].get(k, w) != w for k, w in wanted.items()) is False:
                state = self.live.page(computer, {'open': url, 'calm': True})   # did the site keep it?
            self._nothing_else(target, start, state)
        left = {k: v[0] for k, v in (target.get('controls') or {}).items() if state['controls'].get(k, v[0]) != v[0]}
        rows = {k: v[0] for k, v in (target.get('rows') or {}).items() if (k in state['rows']) != bool(v[0])}
        rows.update({k: v[0] for k, v in (target.get('goods') or {}).items() if state['controls'].get(k) != v[0]})
        if rows:   # the count follows the item; asked for by itself, any item would do
            left = {k: v for k, v in left.items() if not k.startswith(COUNT)}
        if (left or rows) and self.by_hand:
            host = _host(url)
            ask = {**{f'web:{host}#{k}': v for k, v in left.items()}, **{f'web:{host}#{k}': v for k, v in rows.items()}}
            now = {**{f'web:{host}#{k}': state['controls'].get(k) for k in left}, **{f'web:{host}#{k}': state['controls'].get(k, 'shown') for k in rows if k in state['rows'] or k in state['controls']}}
            for _ in range(2):
                self.by_hand.restore(target, ask, now)
                fresh = self.live.page(computer, {'open': url, 'calm': True})
                self._nothing_else(target, state, fresh)
                if (fresh['rows'], fresh['controls']) != (state['rows'], state['controls']):
                    break   # something moved, so doing it again could do it twice; only an attempt the site missed entirely is repeated
        return None

    def _nothing_else(self, target, before, now):
        """Clicking through a site can change more than was asked. What this step never touched must be as it was before the rewind began."""
        others = target.get('others') or {}
        hurt = [k for k in others.get('controls') or {} if k in before['controls'] and now['controls'].get(k) != before['controls'][k]]
        hurt += [k for k in others.get('rows') or [] if k in before['rows'] and k not in now['rows'] and len(now['rows']) < MOST_ROWS]
        asked = {**(target.get('rows') or {}), **(target.get('goods') or {})}
        if others.get('still'):
            hurt += [k for k in now['rows'] if k not in before['rows'] and k not in asked]
        if target.get('goods'):
            hurt += [k for k, v in now['controls'].items() if k not in before['controls'] and k not in asked and str(v).isdigit()]
        if hurt:
            raise ValueError('Putting it back also changed something else on the page (' + ', '.join(hurt[:3])[:200] + '). Please check the page')
