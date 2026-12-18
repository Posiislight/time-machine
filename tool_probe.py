"""Undo for any connected app: read an object before and after the agent's call, and work out how to put it back.

Nothing here knows a particular app. The read tool is found by name and arguments (update_ticket -> get_ticket), or declared
in connections.json. The way back is chosen only after seeing what actually changed, from the app's own tools, and every
restore is read back by the same probe. Execution plane.

A target (stored with the effect) is plain data:
  server, kind (change | delete), tool and args (the agent's call), read {tool, args}, prefix (the object's name in state keys),
  guessed (a person must approve the undo), strict (a failed read refuses the call), declared, write {tool, args, ...} or None,
  hidden (arguments whose effect the app never shows)
"""
import copy
import json
import re

import policy
import templates
from actions import REDACTED, redact
from classifier import DELETE_VERBS, name_hint, words
from probes import ProbeAdapter

READ_VERBS = ('get', 'retrieve', 'read', 'fetch', 'describe', 'show', 'view', 'lookup')
SETTERS = {'update', 'set', 'edit', 'modify', 'change', 'rename', 'patch', 'put', 'move', 'assign', 'replace', 'reassign'}
EDITORS = ('update', 'edit', 'modify', 'patch', 'set', 'change')
MAKERS = ('create', 'add', 'new', 'insert')
RESTORERS = ('restore', 'undelete', 'untrash', 'recover')
PAIRS = {'publish': ('unpublish',), 'share': ('unshare',), 'add': ('remove', 'delete'), 'remove': ('add',), 'attach': ('detach',), 'detach': ('attach',), 'enable': ('disable',),
         'disable': ('enable',), 'archive': ('unarchive', 'restore'), 'unarchive': ('archive',), 'star': ('unstar',), 'unstar': ('star',),
         'subscribe': ('unsubscribe',), 'open': ('close',), 'close': ('reopen', 'open'), 'reopen': ('close',), 'lock': ('unlock',),
         'unlock': ('lock',), 'pin': ('unpin',), 'unpin': ('pin',), 'assign': ('unassign',), 'unassign': ('assign',), 'mute': ('unmute',),
         'unmute': ('mute',), 'follow': ('unfollow',), 'unfollow': ('follow',), 'activate': ('deactivate',),
         'deactivate': ('activate',), 'hide': ('unhide', 'show'), 'trash': ('restore', 'untrash'), 'link': ('unlink',), 'unlink': ('link',),
         'complete': ('reopen', 'uncomplete'), 'check': ('uncheck',), 'uncheck': ('check',), 'favorite': ('unfavorite',),
         'label': ('unlabel',), 'unlabel': ('label',), 'mark': ('unmark',), 'unmark': ('mark',), 'flag': ('unflag',), 'unflag': ('flag',),
         'block': ('unblock',), 'unblock': ('block',), 'pause': ('resume',), 'resume': ('pause',), 'suspend': ('unsuspend', 'resume')}
VERBS = set(READ_VERBS) | SETTERS | set(EDITORS) | set(MAKERS) | set(RESTORERS) | set(PAIRS) | DELETE_VERBS
WRITES = SETTERS | set(MAKERS) | DELETE_VERBS
MISSING = re.compile(r"\bnot[ _-]?found\b|\bno such\b|\bdoes(?: not|n't) exist\b|\b404\b|\bno longer exists\b|\bhas been deleted\b|"
                     r"\bunknown id\b", re.I)
# stamps and counters an app keeps by itself: expected to differ after any write, so never compared
VOLATILE = re.compile(r'^(?:(?:last_?)?(?:updated|modified|edited|changed|touched|accessed|viewed)(?:_?(?:at|on|time|date|by|timestamp))?|'
                      r'version|revision|rev|etag|sequence|lock_version)$', re.I)
CREDENTIAL = re.compile(r'password|secret|token|authorization|(?:api|access|private)_?key|card_?(?:no|num)|\bcvv\b|\biban\b|\bssn\b', re.I)
GIVE_UP_AFTER = 2   # consecutive failed reads before a guessed reader is left alone


# -- values ---------------------------------------------------------------------------------------------------------------
def norm(name):
    return re.sub(r'[^a-z0-9]', '', str(name).lower())


def blank(value):
    return value is None or (isinstance(value, (str, list, dict)) and not value)


def equal(a, b):
    """The same value as far as an app is concerned: empty is empty, and 5 is 5.0."""
    if blank(a) and blank(b):
        return True
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    return a == b


def unwrap(value):
    """{"ticket": {...}} -> {...}: many tools wrap the one object they return."""
    while isinstance(value, dict) and len(value) == 1 and isinstance(next(iter(value.values())), dict):
        value = next(iter(value.values()))
    return value


def flatten(value, path='', out=None):
    """Nested objects as dotted leaf paths. Lists stay whole: their order and length are part of the value."""
    out = {} if out is None else out
    for k, v in value.items():
        here = f'{path}.{k}' if path else str(k)
        if isinstance(v, dict) and v:
            flatten(v, here, out)
        else:
            out[here] = v
    return out


def parse(result):
    """What a read returned: ('ok', fields) | ('gone', None). Raises when it can't be read as either."""
    result = result or {}
    blocks = [b.get('text', '') for b in result.get('content') or [] if isinstance(b, dict) and b.get('type') == 'text']
    text = '\n'.join(blocks)
    if result.get('isError'):
        if MISSING.search(text):
            return 'gone', None
        raise ValueError(f'The app returned an error: {text[:200] or "no details"}')
    value = result.get('structuredContent')
    if not isinstance(value, dict):
        try:
            value = json.loads(blocks[0]) if blocks else ''
        except ValueError:
            raise ValueError('The app did not return data that can be compared') from None
        if value is None:
            return 'gone', None
    if isinstance(value, list) and len(value) == 1:
        value = value[0]
    if not isinstance(value, dict):
        raise ValueError('The app did not return data that can be compared')
    return 'ok', flatten(redact(unwrap(value), truncate=False))


def last(path):
    return path.rsplit('.', 1)[-1]


def name_of(key):
    return key.rsplit('#', 1)[-1]


def volatile(field):
    return bool(VOLATILE.match(last(field)))


def is_app(effect):
    return str(effect.get('source') or '').startswith('app:')


def plain(effect):
    """The effect with its before and after under the app's own field names, for templates and an AI planner."""
    if not is_app(effect):
        return effect
    return {**effect, **{f: None if effect.get(f) is None else {name_of(k): v for k, v in effect[f].items()} for f in ('before', 'after')}}


# -- tools ----------------------------------------------------------------------------------------------------------------
def split(tool):
    """'wiki-patch-page' -> (('wiki',), 'patch', ('page',)); 'ticket_update' -> ((), 'update', ('ticket',)). No verb: None."""
    parts = words(tool)
    for i, w in enumerate(parts):
        if w in VERBS:
            rest = parts[i + 1:]
            return (tuple(parts[:i]), w, tuple(rest)) if rest or not i else ((), w, tuple(parts[:i]))
    return None


def schema(meta):
    s = (meta or {}).get('inputSchema') or {}
    return s.get('properties') or {}, s.get('required') or []


def safe_read(tool, meta):
    """A read Time Machine may make by itself: marked read-only, or named as a read and not marked otherwise."""
    marks = (meta or {}).get('annotations') or {}
    if marks.get('destructiveHint') is True or marks.get('readOnlyHint') is False:
        return False
    if marks.get('readOnlyHint') is True:
        return True
    named = split(tool)
    return bool(named and named[1] in READ_VERBS and not set(words(tool)) & WRITES and not name_hint(tool))


def id_like(name):
    w = words(name)
    return bool(w) and w[-1] in ('id', 'key', 'number', 'slug', 'uuid', 'uid', 'path', 'ref')


def fill_ids(meta, args, noun=()):
    """Arguments for a tool that names one object, taken only from the agent's own call. None if any are missing."""
    props, required = schema(meta)
    ids = {k: v for k, v in args.items() if id_like(k) and isinstance(v, (str, int)) and not isinstance(v, bool)}
    out, joined = {}, norm(''.join(noun))
    for p in list(required) + [p for p in props if p not in required and id_like(p)]:
        if CREDENTIAL.search(p):
            return None
        if p in args:
            out[p] = args[p]
            continue
        wanted = {norm(p), joined + 'id', joined + norm(p)} | ({'id'} if norm(p) == joined + 'id' else set())
        match = [v for k, v in ids.items() if norm(k) in wanted] if id_like(p) else []
        if len(match) == 1:
            out[p] = match[0]
        elif p in required:
            return None
    return out or None


def _leaves(value, path=()):
    for k, v in value.items():
        if isinstance(v, dict) and v:
            yield from _leaves(v, path + (k,))
        else:
            yield path + (k,), v


def _put(args, path, value):
    for part in path[:-1]:
        args = args.setdefault(part, {})
    args[path[-1]] = value


def _nothing(prop):
    """How to write 'empty' to an argument: null where it is allowed, else the empty value of its type."""
    kind = (prop or {}).get('type')
    kinds = kind if isinstance(kind, list) else [kind]
    return None if 'null' in kinds or kind is None else '' if 'string' in kinds else [] if 'array' in kinds else None


def _reshape(value, key):
    """Read shape to write shape: [{'name': 'x', ...}] -> ['x'] when the app writes names but reads objects."""
    if key and isinstance(value, list):
        return [x.get(key) if isinstance(x, dict) else x for x in value]
    return value


def _written_as(written, seen):
    """The key by which a list of names the agent wrote shows up as a list of objects, or None."""
    if isinstance(written, list) and isinstance(seen, list) and seen and all(isinstance(x, dict) for x in seen):
        for key in seen[0]:
            if sorted(str(x.get(key)) for x in seen) == sorted(map(str, written)):
                return key
    return None


def _named_by(prop, value):
    """The same question with nothing written to learn from: the tool takes a list of strings, the app shows objects."""
    if ((prop or {}).get('items') or {}).get('type') == 'string' and isinstance(value, list) and value and isinstance(value[0], dict):
        return next((k for k in ('name', 'login', 'title', 'email', 'id') if k in value[0]), None)
    return None


# -- the probe ------------------------------------------------------------------------------------------------------------
class ToolProbe(ProbeAdapter):
    """One connected server. Reads and restores any object its tools can name."""

    def __init__(self, server, client, tools):
        self.server, self.client, self._tools = server, client, tools
        self.source, self.failures = 'app:' + server, {}

    def tools(self):
        return self._tools(self.server)

    # -- reading ----------------------------------------------------------------------------------------------------------
    def read(self, target):
        tool = target['read']['tool']
        try:
            found, fields = parse(self.client.call_tool(tool, target['read']['args']))
        except Exception:
            self.failures[tool] = self.failures.get(tool, 0) + 1
            raise
        self.failures[tool] = 0
        return {} if found == 'gone' else {f"{target['prefix']}#{k}": v for k, v in fields.items()}

    def matches(self, before, actual, keys):
        return [{'key': k, 'expected': before.get(k), 'actual': actual.get(k), 'ok': equal(before.get(k), actual.get(k))} for k in keys]

    # -- after the agent's call -------------------------------------------------------------------------------------------
    def settled(self, effect, failed=False):
        """What the call changed and how to reverse it: {target, after, changed, inverse}.

        None when this probe can't speak for the call: it did something the read never shows, or it made the object."""
        target, before = copy.deepcopy(effect['probe']['target']), effect.get('before') or {}
        after = self.read(target)
        b, a = ({name_of(k): v for k, v in d.items()} for d in (before, after))
        written = {norm(p[-1]) for p, _ in _leaves(target['args'])}
        moved = [k for k in sorted(set(b) | set(a)) if not equal(b.get(k), a.get(k))]
        stamps = [k for k in moved if volatile(k) and norm(last(k)) not in written]
        real = [k for k in moved if k not in stamps]
        target['hidden'] = [] if failed else self._hidden(target, b, a)
        roles = {}
        if real and not b:
            return None   # it made the object: the create and delete tools cover that
        if real and not a:
            target['kind'], target['write'] = 'delete', self._undelete(target, b)
            roles = {k: 'state' for k in real}
        elif real:
            target['write'], covered = self._way_back(target, effect, b, a, real)
            verb = (split(target['tool']) or ((), None, ()))[1]
            if not target['write'] and verb in MAKERS:
                return None   # add_comment and the like: undone by deleting what was added, if the app allows it
            roles = {k: 'state' if k in covered or not target['write'] else 'other' for k in real}
        elif target['hidden']:
            return None
        if target['write'] and name_hint(target['write']['tool']) in policy.RECOVERY_REFUSED:
            target['write'] = None   # an undo never sends, publishes or pays, whatever it is the opposite of
        if real:
            roles.update({k: 'volatile' for k in stamps})
        return {'target': target, 'after': after, 'changed': {f"{target['prefix']}#{k}": r for k, r in roles.items()},
                'inverse': 'restore' if target['write'] else None}

    @staticmethod
    def _hidden(target, b, a):
        """Arguments the agent passed that the read never shows: whatever they did can't be seen or undone here."""
        names = {norm(x) for k in set(a) | set(b) for x in (k, last(k))}
        values = [x for d in (a, b) for v in d.values() if not blank(v) for x in ([v] + (v if isinstance(v, list) else []))]
        inside = {norm(v) for x in values if isinstance(x, dict) for v in x.values() if isinstance(v, (str, int))}
        ids, out = list(target['read']['args'].values()), []
        for path, value in _leaves(target['args']):
            if value == REDACTED:   # a secret: never stored, so neither its change nor its earlier value is known
                out.append('.'.join(path))
                continue
            if blank(value) or value is False or value in ids or norm(path[-1]) in names or norm('.'.join(path)) in names:
                continue
            listed = isinstance(value, list) and all(norm(v) in inside or v in values for v in value)
            if not listed and not any(equal(value, v) for v in values) and a:
                out.append('.'.join(path))
        return out

    # -- choosing the way back --------------------------------------------------------------------------------------------
    def _sibling(self, tool, verbs):
        """Tools of the same service for the same kind of object, with one of these verbs, in order of preference."""
        prefix, _, noun = split(tool) or ((), '', ())
        for verb in verbs:
            for name, meta in self.tools().items():
                if split(name) == (prefix, verb, noun):
                    yield name, meta

    @staticmethod
    def _mapping(meta, args, b, a, changed, sets):
        """Which argument writes which changed field: by path, by name, or by the value it left.

        sets: the tool's name says it sets values. Without that, a matching name only counts if the value arrived as written, so
        a relative change (add 5) is never mistaken for an absolute one (make it 5)."""
        out, taken = {}, set()

        def take(field, path, key=None):
            if field not in out and path not in taken:
                out[field] = {'path': list(path), 'key': key}
                taken.add(path)
        written = [(p, v) for p, v in _leaves(args)]
        for path, value in written:
            hits = ([f for f in changed if norm(f) == norm('.'.join(path))]
                    or [f for f in changed if norm(last(f)) == norm(path[-1])])
            key = _written_as(value, a.get(hits[0])) if len(hits) == 1 else None
            if len(hits) == 1 and (sets or key or equal(a.get(hits[0]), value)):
                take(hits[0], path, key)
        if sets:
            for path, value in written:
                hits = [f for f in changed if f not in out and equal(a.get(f), value)]
                if path not in taken and not blank(value) and not isinstance(value, bool) and len(hits) == 1:
                    take(hits[0], path)
        for field in changed:   # fields the agent didn't write but this tool can
            for p, prop in schema(meta)[0].items():
                if norm(p) == norm(field) and not id_like(p):
                    take(field, (p,), _named_by(prop, b.get(field)))
        return out

    @staticmethod
    def _edit(tool, meta, target, mapping, b, noun):
        """A call that writes the old values with an edit tool, or None if something it needs isn't on record."""
        props, required = schema(meta)
        naming = {'inputSchema': {'properties': {p: props[p] for p in props if id_like(p)}, 'required': [p for p in required if id_like(p)]}}
        args = fill_ids(naming, target['args'], noun) or {}
        for field, how in mapping.items():
            value = _reshape(b.get(field), how['key'])
            if value == REDACTED or (isinstance(value, list) and REDACTED in value):
                return None
            _put(args, how['path'], _nothing(props.get(how['path'][0])) if value is None and len(how['path']) == 1 else value)
        for p in required:
            if p not in args:
                old = next((v for f, v in b.items() if norm(f) == norm(p)), None)
                value = target['args'].get(p) if blank(old) else old
                if value is None:
                    return None
                args[p] = value
        return {'tool': tool, 'args': args}

    def _way_back(self, target, effect, b, a, changed):
        """(call, fields it puts back). In order: the same edit with the old values, the opposite tool, the object's edit tool."""
        if (target.get('declared') or {}).get('write'):
            return self._declared(target, effect, b, changed)
        tools, tool, args = self.tools(), target['tool'], target['args']
        verb = (split(tool) or ((), None, ()))[1]
        noun = (split(target['read']['tool']) or ((), '', ()))[2]
        opposite = next(self._sibling(tool, PAIRS.get(verb, ())), None)
        if verb in SETTERS or verb is None:
            mapping = self._mapping(tools.get(tool), args, b, a, changed, sets=verb in SETTERS)
            if mapping and not (opposite and all(blank(b.get(f)) for f in mapping)):
                call = self._edit(tool, tools.get(tool), target, mapping, b, noun)
                if call:
                    return call, list(mapping)
        if opposite:
            props, required = schema(opposite[1])
            call = {p: args[p] for p in props if p in args}
            if all(p in call for p in required):
                return {'tool': opposite[0], 'args': call}, changed
        for name, meta in self._sibling(target['read']['tool'], EDITORS):
            mapping = self._mapping(meta, {}, b, a, changed, sets=True)
            call = self._edit(name, meta, target, mapping, b, noun) if mapping else None
            if call:
                return call, list(mapping)
        return None, []

    @staticmethod
    def _declared(target, effect, b, changed):
        write, args, fields = target['declared']['write'], {}, []
        ctx = {**templates.context({**effect, 'before': b, 'after': {}}), 'args': target['args']}
        for name, ref in write['args'].items():
            m = templates.REF.match(ref) if isinstance(ref, str) else None
            if not (m and m.group(3) == 'before'):
                args[name] = templates.render(ref, ctx)
            elif m.group(4) in changed:
                args[name] = templates.render(ref, ctx) if m.group(4) in b else None
                fields.append(m.group(4))
        return ({'tool': write['tool'], 'args': args}, fields) if fields else (None, [])

    def _undelete(self, target, b):
        noun = (split(target['read']['tool']) or ((), '', ()))[2]
        verb = (split(target['tool']) or ((), None, ()))[1]   # unarchive brings back what archive hid, never what delete removed
        for name, meta in self._sibling(target['tool'], tuple(v for v in PAIRS.get(verb, ()) if v not in MAKERS) + RESTORERS):
            args = fill_ids(meta, target['args'], noun)
            if args:
                return {'tool': name, 'args': args}
        for name, meta in self._sibling(target['read']['tool'], MAKERS):
            props, required = schema(meta)
            args, fields = {}, []
            for p, prop in props.items():
                field = next((f for f in b if norm(f) == norm(p)), None) or next((f for f in b if norm(last(f)) == norm(p)), None)
                if field and not id_like(p) and not blank(b[field]) and b[field] != REDACTED:
                    args[p] = _reshape(b[field], _named_by(prop, b[field]))
                    fields.append(field)
            if args and all(p in args for p in required):
                return {'tool': name, 'args': args, 'recreates': True, 'fields': fields}
        return None

    # -- putting it back --------------------------------------------------------------------------------------------------
    def restore(self, target, before, current):
        """Runs the chosen call. A recreated object has a new id, so its new target is returned for the read-back."""
        write = target.get('write')
        if not write:
            raise ValueError('No way to put this back was found')
        result = self.client.call_tool(write['tool'], write['args']) or {}
        if result.get('isError'):
            text = ' '.join(b.get('text', '') for b in result.get('content') or [] if isinstance(b, dict))
            raise ValueError('The app refused: ' + text[:200])
        if not write.get('recreates'):
            return None
        _, made = parse(result)
        old = target['read']['args']
        new = {p: next((made[f] for f in made if norm(f) == norm(p)), made.get('id', v)) if id_like(p) else v for p, v in old.items()}
        if new == old:
            raise ValueError('The app did not say what the recreated item is called')
        return {'target': {**target, 'read': {**target['read'], 'args': new}}, 'renamed': {'from': old, 'to': new}}

    def compared(self, target, changed):
        """The keys a read-back must match. A recreated object can only match what its create tool accepts."""
        write = target.get('write') or {}
        if write.get('recreates'):
            return [f"{target['prefix']}#{f}" for f in write['fields']]
        return [k for k, role in sorted(changed.items()) if role == 'state']

    def left_over(self, target, before, changed, current, actual):
        """What a successful restore still did not put back, in words. Empty when the object is as it was."""
        out, recreated = [], (target.get('write') or {}).get('recreates')
        if recreated:
            new = ', '.join(str(v) for p, v in sorted(target['read']['args'].items()) if id_like(p))
            out.append(f'recreated as {new}: comments, history and links to the old item were not brought back')
        want = [k for k, role in sorted(changed.items()) if role == ('state' if recreated else 'other') and not id_like(last(name_of(k)))]
        differs = [name_of(k) for k in want if not equal(before.get(k), actual.get(k))]
        if differs:
            out.append('not put back: ' + ', '.join(differs[:5]))
        if target.get('hidden'):
            out.append('the app does not show what these did: ' + ', '.join(target['hidden'][:5]))
        if target['kind'] != 'delete':
            extra = [name_of(k) for k in sorted(set(current) | set(actual))
                     if k not in changed and not volatile(name_of(k)) and not equal(current.get(k), actual.get(k))]
            if extra:
                out.append('also changed while undoing: ' + ', '.join(extra[:5]))
        return out

    @staticmethod
    def retarget(target, renamed):
        """The same object under its new id, for earlier actions on it that still have to be undone."""
        swap = {json.dumps(v): renamed['to'][p] for p, v in renamed['from'].items() if v != renamed['to'][p]}

        def ids(args):
            return {k: swap.get(json.dumps(v), v) if id_like(k) and isinstance(v, (str, int)) else v for k, v in args.items()}
        out = {**target, 'args': ids(target['args']), 'read': {**target['read'], 'args': ids(target['read']['args'])}}
        if target.get('write'):
            out['write'] = {**target['write'], 'args': ids(target['write']['args'])}
        return out

    def redoable(self, target):
        return False   # the write is worked out for going back only; going forward again is the agent's job


class Objects:
    """Chooses what to watch for a call to a connected app. conf: {server: {capture: bool, recover: {tool: {read, write}}}}."""

    def __init__(self, clients, tools, conf=None, skip=()):
        self.conf, self.tools = conf or {}, tools
        self.probes = {s: ToolProbe(s, c, tools) for s, c in clients.items() if s not in skip}

    def adapters(self):
        return {p.source: p for p in self.probes.values()}

    def safe_read(self, server, tool):
        conf = self.conf.get(server) or {}
        if server not in self.probes:
            return False
        if any((r.get('read') or {}).get('tool') == tool for r in (conf.get('recover') or {}).values()):
            return True
        return bool(conf.get('capture', True)) and safe_read(tool, self.tools(server).get(tool))

    def probe(self, server, tool, args, category):
        """A probe for this call, or None when nothing suitable can be read."""
        probe = self.probes.get(server)
        if not probe or category in ('read', 'send', 'financial') or not isinstance(args, dict):
            return None
        conf, tools = self.conf.get(server) or {}, self.tools(server)
        declared, read = (conf.get('recover') or {}).get(tool), None
        if declared:
            try:
                read = {'tool': declared['read']['tool'], 'args': templates.render(declared['read']['args'], {'args': args, 'response': {},
                        'before': {}, 'after': {}, 'added': [], 'removed': []})}
            except ValueError:   # the rule needs an argument this call doesn't have: it isn't the kind of call it was written for
                declared = None
        if not read and conf.get('capture', True):
            read = self._reader(tool, args, tools)
            if read and probe.failures.get(read['tool'], 0) >= GIVE_UP_AFTER:
                read = None
        if not read:
            return None
        noun = (split(read['tool']) or ((), '', ()))[2]
        ids = ','.join(str(v) for _, v in sorted(read['args'].items()))
        return {'source': probe.source, 'target': {
            'server': server, 'kind': 'change', 'tool': tool, 'read': read, 'prefix': f"{server}/{'-'.join(noun) or read['tool']}/{ids}",
            'args': {**redact(args, truncate=False), **{k: v for k, v in args.items() if id_like(k) and not CREDENTIAL.search(k)}},
            'guessed': not (declared or {}).get('write'), 'strict': bool(declared), 'declared': declared, 'write': None, 'hidden': []}}

    @staticmethod
    def _reader(tool, args, tools):
        """The read tool for the object this call works on: same noun, else the noun of an id argument, else the only one that fits."""
        prefix, _, noun = split(tool) or ((), None, tuple(words(tool)))
        ids = [tuple(words(k)[:-1]) for k in args if id_like(k) and len(words(k)) > 1]
        found = []
        for name, meta in tools.items():
            s = split(name)
            if name == tool or not s or not safe_read(name, meta):
                continue
            filled = fill_ids(meta, args, s[2])
            if not filled:
                continue
            if s[2] == noun:
                rank = 0
            elif s[2] and noun[:len(s[2])] == s[2]:   # update_ticket_status -> get_ticket
                rank = 1
            elif noun and s[2][:len(noun)] == noun and set(s[2][len(noun):]) <= {'details', 'detail', 'info', 'by', 'id', 'full'}:
                rank = 2
            elif s[2] in ids:
                rank = 3
            else:
                rank = 9
            found.append(((rank, s[0] != prefix), name, filled))
        found.sort(key=lambda f: f[0])
        if not found or (found[0][0][0] == 9 and len(found) > 1):
            return None   # nothing fits, or several might and none is clearly about this object
        return {'tool': found[0][1], 'args': found[0][2]}
