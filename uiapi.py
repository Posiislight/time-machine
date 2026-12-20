"""Aggregation API behind the dashboard (/api/ui/*). Recovery plane: nothing in the execution plane imports this."""
import json
import logging
import os
import re
import threading
import time
import uuid
from datetime import datetime
from urllib.parse import urlparse

import agent_tools
import continuation
import demo
import outcomes
import probes
import undo as undo_rules
from autorun import AutoRun
from branches import Branches
from forward import Forward
from live import Live

log = logging.getLogger(__name__)

REVIEW_STATES = ('Partially restored', 'Failed', 'Conflict detected', 'Uncertain')
RESTORED = ('Confirmed restored', 'Reported successful')
AUDIT_KINDS = ('session_', 'recovery_', 'compensation_', 'discrepancy_', 'irreversible_', 'branch_', 'rewound', 'undone', 'continuation', 'page_refresh', 'forward_', 'redone')
TIER_LABEL = {'service': 'API', 'page': 'DOM', 'manual': 'Manual', 'simulated': 'SIM', 'none': '—'}
AUTORUN_ENDED = {'completed': 'finished', 'finished': 'finished', 'incomplete': 'incomplete', 'stopped': 'stopped', 'failed': 'failed',
                 'interrupted': 'interrupted'}
QUIET_AFTER = 600   # seconds without any event before a session that is not driven by auto-run counts as idle


NOT_RUN = ('unsupported', 'held_back')   # plan steps the executor records but never runs


def _words(text):
    return {w[:4] for w in re.findall(r'[a-z]{3,}', str(text).lower())}


def order_fields(keys, text):
    """Fields named in the action's own description come first (Paper qty for 'Change paper quantity'), the rest keep their order."""
    mine = _words(text)
    return sorted(keys, key=lambda k: -len(_words(k) & mine))


def _show(value):
    return '—' if value is None else str(value)


def _narrative(effect, order):
    host, response = _host([effect]), effect.get('response') or {}
    when = response.get('demo_time')
    before, after, changed = effect.get('before') or {}, effect.get('after') or {}, effect.get('changed') or {}
    observed = _SIDE_EFFECT.search(str(effect.get('detail') or ''))
    if observed:
        parts = ['An earlier step caused this: ' + observed.group(1).strip().rstrip('.') + '.']
    else:
        did = action_phrase(effect) if str(effect.get('tool') or '').startswith('computer.') else None
        parts = [('The agent ' + did[0].lower() + did[1:] if did else 'The agent ran ' + str(effect.get('tool') or effect['kind'])) + (' on ' + host if host else '')
                 + (' at ' + when if when and when != 'queued' else '') + '.']
    moves = [f'{_name(k)} went from {_show(before.get(k))} to {_show(after.get(k))}' for k in order
             if k in changed and str(before.get(k)) != str(after.get(k))][:3]
    if effect['status'] == 'not_completed':
        parts.append('It did not complete, so nothing changed.')
    elif effect['status'] == 'awaiting_approval':
        parts.append('It is waiting for approval and has not run yet.')
    elif effect['status'] in ('pending', 'unknown', 'held'):
        parts.append('Its outcome is not confirmed yet.')
    elif moves:
        parts.append('; '.join(moves) + '.')
    elif undo_rules.classify(effect) == 'irreversible':
        parts.append('It reached the outside world and cannot be taken back.' if effect['kind'] in ('message', 'payment') or effect.get('category') in ('send', 'financial')
                     else 'Its outcome was not observed by any probe, so Time Machine cannot undo or verify it.')
    else:
        parts.append('It only read from the page; no state changed.')
    if response.get('flag'):
        parts.append('Flagged: ' + response['flag'] + '.')
    return ' '.join(parts)


FIELD_NAMES = {'shipping': 'Shipping', 'address': 'Delivery address', 'coupon': 'Coupon', 'subtotal': 'Subtotal', 'total': 'Total'}
PROBED_SITES = {'store': 'the store', 'shopify': 'Shopify'}   # sites whose state is read around each agent step
NO_CHANGE_TITLE = 'Looked at the page / navigated'


def humanize(key):
    """'store:cart:item:paper:qty' -> 'Paper quantity', 'store:cart:shipping' -> 'Shipping'."""
    parts = str(key).split(':')
    if parts[0] == 'shopify':   # the name is the second-last part, before the field
        if len(parts) < 5:
            return 'Order'
        return parts[-2].replace('/', ' ').replace('-', ' ').capitalize() + ' ' + parts[-1].replace('_', '-') + (' price' if parts[-1] == 'compare_at' else '')
    if parts and parts[0] == 'store':
        parts = parts[1:]
    if parts and parts[0] == 'cart':
        parts = parts[1:]
    if len(parts) >= 3 and parts[0] == 'item':
        return parts[1].replace('-', ' ').replace('_', ' ').capitalize() + ' ' + {'qty': 'quantity'}.get(parts[-1], parts[-1])
    name = ':'.join(parts)
    return FIELD_NAMES.get(name) or name.replace('-', ' ').replace('_', ' ').capitalize()


def _name(key):
    key = str(key)
    if key.startswith('file:'):
        return key[len('file:'):]
    if key.startswith(('web:', 'screen:')) and '#' in key:
        return key.split('#', 1)[1]
    if '#' in key and key.count('/') >= 2:   # a connected app's field: 'tracker/ticket/TCK-1#title'
        thing, field = key.rsplit('#', 1)
        return f"{thing.split('/', 2)[2]} {field.replace('_', ' ')}"
    return humanize(key) if key.startswith(('store:', 'shopify:')) else key


_RAW_KEY = re.compile(r'\b(?:shopify|store):[\w/-]+(?::[\w/-]+)*')


def _readable(text):
    """Raw state keys inside a sentence (evidence strings) become their readable names."""
    return _RAW_KEY.sub(lambda m: _name(m.group(0)), text) if isinstance(text, str) else text


def _labels(keys):
    return {k: _name(k) for k in keys if k}


def state_changes(effect):
    """[(field name, before, after)] for the fields a store-probed step really changed (derived totals left out)."""
    changed, before, after = effect.get('changed') or {}, effect.get('before') or {}, effect.get('after') or {}
    return [(_name(k), before.get(k), after.get(k)) for k in sorted(changed) if changed[k] == 'state' and str(before.get(k)) != str(after.get(k))]


ACTION_VERBS = {'left_click': 'Clicked', 'double_click': 'Double-clicked', 'right_click': 'Right-clicked', 'type': 'Typed', 'key': 'Pressed',
                'scroll': 'Scrolled', 'screenshot': 'Took a screenshot', 'mouse_move': 'Moved the pointer', 'navigate': 'Opened', 'wait': 'Waited'}
_SAYS = re.compile(r"\b(?:i(?:'ll| will| am going to| need to| should)|let me|now i(?:'ll| will)|next,? i(?:'ll| will)?)\s+"
                   r"(click(?:ed)?|tap|press|type|enter|select|choose|scroll|open|navigate to|go to|change|set|update|apply|remove|add)\b([^.!?\n]*)", re.I)
# The agent's sentence says what it meant to do, not what happened: titles taken from it stay in the imperative.
_PAST = {'click': 'Click', 'clicked': 'Click', 'tap': 'Tap', 'press': 'Press', 'type': 'Type', 'enter': 'Enter', 'select': 'Select',
         'choose': 'Choose', 'scroll': 'Scroll', 'open': 'Open', 'navigate to': 'Go to', 'go to': 'Go to', 'change': 'Change', 'set': 'Set',
         'update': 'Update', 'apply': 'Apply', 'remove': 'Remove', 'add': 'Add'}


def _clip(text, n=64):
    text = ' '.join(str(text).split())
    return text if len(text) <= n else text[:n - 1].rstrip(' ,;:') + '…'


def _agent_steps_end(state):
    """Index just past the agent's own steps: the recovery's inverse calls are recorded after them."""
    return next((i for i, e in enumerate(state['effects']) if e.get('channel') == 'recovery'), len(state['effects']))


def _self_described(effect):
    """MCP tools and recorded demos describe themselves. The live agent's computer.* steps do not: their detail is the model's text."""
    return bool(effect.get('tool')) and not str(effect['tool']).startswith('computer.')


def _is_reasoning(effect):
    """Live agent steps store the model's own explanation as their description: long, first-person, not a title."""
    if _self_described(effect) or effect.get('channel') == 'demo':
        return False
    text = str(effect.get('detail') or '')
    return len(text) > 70 or bool(re.search(r"\b(I|I'll|I'm|I will|let me|we)\b", text))


def action_phrase(effect):
    """'Clicked “Set address”' from the action itself when it was recorded, else from the agent's own sentence. None if unclear."""
    args = effect.get('args_redacted') or {}
    kind = args.get('action') or str(effect.get('tool') or '').rsplit('.', 1)[-1]
    if kind in ACTION_VERBS:
        target = args.get('text') if kind in ('type', 'key') else args.get('label') or args.get('target') or args.get('url')
        return ACTION_VERBS[kind] + (f' “{_clip(target, 40)}”' if target else ' a key' if kind == 'key' else '')
    found = _SAYS.search(str(effect.get('detail') or ''))
    if not found:
        return None
    verb, rest = found.group(1).lower(), found.group(2)
    quoted = re.search(r"[\"'“‘]([^\"'”’]{1,48})[\"'”’]", rest)
    obj = f'“{quoted.group(1)}”' if quoted else _clip(re.split(r'\b(?:to|so|because|which|and then)\b', rest)[0].strip(' ,:'), 44)
    return (_PAST.get(verb, verb.capitalize()) + (' ' + obj if obj else '')).strip()


_SIDE_EFFECT = re.compile(r'side effect seen \(\d+ new entr(?:y|ies)\):\s*(.+)$', re.I | re.S)


def effect_title(effect):
    """Short title from what the step actually did; the agent's own text (written before the action) stays secondary."""
    if effect.get('channel') == 'recovery':   # an inverse call Time Machine made while restoring, not an agent action
        return 'Recovery step: ' + _clip(effect.get('detail') or effect.get('tool') or 'restore', 64)
    seen = _SIDE_EFFECT.search(str(effect.get('detail') or ''))
    if seen:   # a side effect the probe observed (the address-change email): say what left, not who caused it
        return 'Side effect: ' + _clip(seen.group(1), 72)
    probed = (effect.get('source') or (effect.get('probe') or {}).get('source')) in PROBED_SITES
    if not probed or _self_described(effect) or effect['status'] not in ('completed', 'undone'):   # recorded demos and MCP tools describe themselves
        if _is_reasoning(effect):
            return action_phrase(effect) or 'Agent step: ' + _clip(effect['detail'], 56)
        return effect['detail']
    moves = []
    for name, was, now in state_changes(effect):
        moves.append(f'Changed {name} {_show(was)} → {_show(now)}' if name.endswith(('quantity', 'price')) else f'Set {name} to {_show(now)}')
    if not moves:   # the recorded action is a fact; the store read shows it changed nothing
        return (action_phrase(effect) if effect.get('args_redacted') else None) or NO_CHANGE_TITLE
    return moves[0] if len(moves) == 1 else '; '.join(moves[:2]) + (f' and {len(moves) - 2} more' if len(moves) > 2 else '')


def page_step(effect):
    """A step that only opened another page. Rewinding it goes back there; nothing is undone."""
    return effect.get('source') == 'web' and ((effect.get('probe') or {}).get('target') or {}).get('kind') == 'page'


def ui_kind(effect):
    """Reversibility as the dashboard shows it. A completed step on a site with no probe ('unknown', nothing read before or
    after) is not known to be irreversible; its outcome was simply never observed."""
    if effect.get('channel') == 'recovery':
        return 'recovery'
    if effect.get('tool') == agent_tools.REQUEST:   # asking changes nothing; what it undoes is recorded on those actions
        return 'read-only'
    kind = undo_rules.classify(effect)
    if (kind == 'irreversible' and effect.get('category') == 'unknown' and not effect.get('probe') and effect['status'] == 'completed'
            and effect['kind'] not in ('message', 'payment')):
        return 'unobserved'
    return kind


def significant(effect, kind):
    """Worth a row of its own in a live history: it changed something, failed, waits, is flagged, or was undone."""
    return not (kind == 'read-only' and effect['status'] == 'completed' and not (effect.get('response') or {}).get('flag'))


def _seconds(started, ended=None):
    try:
        begin = datetime.fromisoformat(started)
        return round(((datetime.fromisoformat(ended) if ended else datetime.now(begin.tzinfo)) - begin).total_seconds(), 1)
    except (TypeError, ValueError):
        return 0


def _detail(event):
    try:
        value = json.loads(event['detail'])
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _host(effects):
    for e in effects:
        for resource in e.get('resources') or []:
            host = urlparse(str(resource)).netloc
            if host:
                return host
    for e in effects:
        if e.get('server') and e['server'] != 'maritime-computer':   # the stand-in for 'no particular website'
            return e['server']
    return ''


def waiting_for(effect):
    """What a connected agent is asking a person to allow, or None. (An auto-run's held step has its own approval card.)"""
    if effect['status'] != 'awaiting_approval' or effect.get('channel') != 'mcp':
        return None
    args, is_undo = effect.get('args_redacted') or {}, effect.get('tool') == agent_tools.REQUEST
    if is_undo:
        lines = [f"{s['action']}: " + (' · '.join(f'{_name(k)} → {"removed again" if v is None else v}' for k, v in s['puts_back'].items()) or 'reversed')
                 + (f". {s['note']}" if s.get('note') else '') for s in args.get('would_undo', [])]
        lines += [f"Stays: {s['action']}" + (f" ({s['why']})" if s.get('why') else '') for s in args.get('would_stay', [])]
    else:
        lines = [f'{k}: {_show(v)}' for k, v in args.items()]
    return {'undo': is_undo, 'approved': effect.get('approval') == 'approved', 'lines': lines[:12], 'more': max(0, len(lines) - 12)}


class UiApi:
    def __init__(self, rt, live=None, refresh_wait=1.5):
        self.rt, self._live, self.refresh_wait = rt, live, refresh_wait
        self._jobs, self._forwards, self._lock = {}, {}, threading.Lock()
        self._auto = None
        self._forward = None

    @property
    def auto(self):
        with self._lock:
            if self._auto is None:
                self._auto = AutoRun(self.rt['sessions'], self.rt['control'], self.rt['chat'], live=self._live, adapters=self.rt.get('adapters'),
                                     gate=self.rt.get('gate'))
            return self._auto

    @property
    def live(self):
        return self._live or Live()

    # -- derived state -----------------------------------------------------------------
    def _status(self, sid, events, demo_session=None):
        """What the session is doing now. Never 'running' unless something is actually running:
        scripted sessions are 'simulated'; an auto-run that ended says how; a quiet session is 'idle'."""
        control = self.rt['control'].get(sid)
        if control['state'] == 'paused':
            return 'paused'
        if self._recovering(events) or self._recovering(events, 'forward'):
            return 'recovering'
        runs = [e for e in events if e['kind'] == 'recovery_run']
        last = _detail(runs[-1]) if runs else {}
        only_kept = (last.get('state') == 'Partially restored' and not last.get('remaining') and not last.get('held_back')
                     and all(st in RESTORED for _, st in last.get('steps') or [('', '')]))   # partial only because irreversible steps stay
        if runs and last.get('state') in REVIEW_STATES and not only_kept and not any(e['kind'] == 'discrepancy_accepted' and e['seq'] > runs[-1]['seq'] for e in events):
            return 'awaiting review'
        if control['state'] == 'stopped':
            return 'stopped'
        if demo_session if demo_session is not None else self._is_demo(sid):
            return 'simulated'
        auto = self._autorun_state(sid, events)
        if auto:
            return auto
        last = events[-1]['created'] if events else None
        return 'running' if last and _seconds(last) < QUIET_AFTER else 'idle'

    def _autorun_state(self, sid, events):
        """'running', 'awaiting approval' or how the last auto-run ended; None for sessions auto-run never drove."""
        started = max((e['seq'] for e in events if e['kind'] == 'session_autorun_started'), default=0)
        if not started:   # nothing drove it yet: a computer session with no steps has not started, however recent it is
            refused = any(e['kind'] == 'session_autorun_blocked' for e in events)
            return 'not started' if refused or (self._computer(sid) and not self.rt['sessions'].effects(sid)) else None
        ended = [e for e in events if e['kind'] == 'session_autorun_ended' and e['seq'] > started]
        if ended:
            return AUTORUN_ENDED.get(_detail(ended[-1]).get('state'), 'finished')
        try:
            status = self.auto.status(sid) or {}
        except Exception:
            status = {}
        state = status.get('state')
        if state == 'awaiting_approval' or (not status.get('running') and (status.get('suggestion') or {}).get('action')):
            return 'awaiting approval'
        if state in AUTORUN_ENDED:
            return AUTORUN_ENDED[state]
        if status.get('running') or state == 'running':
            return 'running'
        if status.get('done'):
            return 'finished'
        if status.get('reason'):
            return 'stopped'
        return 'interrupted'   # started, never ended, and nothing is running now: the server restarted mid-run

    @staticmethod
    def _recovering(events, kind='recovery'):
        """A recovery (or, with kind='forward', a roll forward) started and has not finished yet."""
        started = max((e['seq'] for e in events if e['kind'] == kind + '_started'), default=0)
        finished = max((e['seq'] for e in events if e['kind'] == kind + '_run'), default=0)
        return bool(started) and started > finished

    @staticmethod
    def _blocked_reason(events):
        """Why the last start was refused, unless a run started after it."""
        for e in reversed(events):
            if e['kind'] == 'session_autorun_started':
                return None
            if e['kind'] == 'session_autorun_blocked':
                return _detail(e).get('reason')
        return None

    def _summary(self, sid):
        state = self.rt['sessions'].state(sid)
        events, effects = state['events'], state['effects']
        runs = [e for e in events if e['kind'] == 'recovery_run']
        simulated = demo.is_demo(state['document'])
        run = _detail(runs[-1]) if runs else {}
        recovery = run.get('state', 'Not needed')
        if recovery in RESTORED and run.get('steps') == [] and not run.get('remaining'):
            recovery = 'Nothing reversed'
        # a rewind copy shares its original's history: listing it again is clutter, unless an agent worked in it
        copy = bool(state.get('parent')) and not any(e['session'] == sid and e['kind'] == 'session_autorun_started' for e in events)
        return {'id': sid, 'copy': copy, 'title': state['document']['title'], 'status': self._status(sid, events, simulated), 'simulated': simulated,
                'kind': 'simulated' if simulated else 'live' if any(e['kind'] == 'session_autorun_started' for e in events) else 'agent',
                'website': _host(effects), 'actions': len(effects), 'checkpoints': len(state['checkpoints']),
                'recovery': recovery,
                'last_activity': events[-1]['created'] if events else None, 'archived': False}

    def sessions(self, filter=None, query=''):
        rows = [self._summary(s['id']) for s in self.rt['sessions'].list()]
        rows = [r for r in rows if not r.pop('copy')]
        live = [r for r in rows if not r['archived']]
        counts = {'all': len(live), 'running': len([r for r in live if r['status'] in ('running', 'awaiting approval', 'recovering')]),
                  'attention': len([r for r in live if self._attention(r)]),
                  'archived': len(rows) - len(live)}
        hosts = {}
        for r in live:
            if r['website']:
                hosts[r['website']] = hosts.get(r['website'], 0) + 1
        keep = {'running': lambda r: r['status'] in ('running', 'awaiting approval', 'recovering'), 'attention': self._attention,
                'archived': lambda r: r['archived'], 'recovered': lambda r: r['recovery'] in RESTORED}.get(filter)
        shown = [r for r in (rows if filter == 'archived' else live) if keep is None or keep(r)]
        needle = (query or '').strip().lower()
        if needle:
            shown = [r for r in shown if needle in r['title'].lower() or needle in r['website'].lower()]
        return {'sessions': shown, 'counts': counts,
                'websites': [{'host': h, 'count': n} for h, n in sorted(hosts.items(), key=lambda p: (-p[1], p[0]))]}

    @staticmethod
    def _attention(row):
        return row['status'] in ('awaiting review', 'paused', 'awaiting approval', 'interrupted', 'failed')

    # -- one session ---------------------------------------------------------------------
    def _computer(self, sid):
        resources = self.rt['sessions'].state(sid)['document']['resources']
        found = ((resources.get('computer') or {}).get('state') or {}).get('id') \
            or ((resources.get('agent') or {}).get('state') or {}).get('computer')
        return found or None

    def session(self, sid):
        state = self.rt['sessions'].state(sid)
        marks = self.rt['branches'].checkpoints(sid)
        tag = {m['position']: f"C{m['ordinal']}" for m in reversed(marks)}
        effects = [{'id': e['id'], 'seq': e['seq'], 'tool': e.get('tool') or e['kind'], 'description': e['detail'], 'title': effect_title(e),
                    'reversibility': ui_kind(e), 'page': page_step(e), 'status': e['status'], 'waiting': waiting_for(e), 'checkpoint': tag.get(i + 1),
                    'significant': significant(e, undo_rules.classify(e)),
                    'time': (e.get('response') or {}).get('demo_time') or '',
                    'flagged': e['status'] in ('not_completed', 'unknown', 'awaiting_approval')
                    or ui_kind(e) in ('irreversible', 'unobserved') or bool((e.get('response') or {}).get('flag'))}
                   for i, e in enumerate(state['effects'])]
        simulated = demo.is_demo(state['document'])
        return {'id': sid, 'title': state['document']['title'], 'status': self._status(sid, state['events'], simulated), 'host': _host(state['effects']),
                'simulated': simulated, 'computer': bool(self._computer(sid)),
                'control': self.rt['control'].get(sid), 'effects': effects, 'checkpoints': marks,
                'dependencies': [list(p) for p in undo_rules.edges(state['effects'])],
                'branches': self.rt['branches'].list(sid), 'chat': self.rt['chat'].list(sid), 'outcome': self._outcome(state),
                'position': self._position(state, marks), 'rewinds': self._rewinds(state, marks),
                'recovering': self._recovering(state['events']), 'forwarding': self._recovering(state['events'], 'forward'),
                'blocked_reason': self._blocked_reason(state['events'])}

    def action(self, sid, eid):
        state = self.rt['sessions'].state(sid)
        effect = next((e for e in state['effects'] if e['id'] == eid), None)
        if not effect:
            raise ValueError('Action not found')
        deps = []
        for earlier, later in undo_rules.edges(state['effects']):
            if earlier == eid:
                deps.append({'effect': later, 'relation': 'dependent'})
            elif later == eid:
                deps.append({'effect': earlier, 'relation': 'depends on'})
        keys = set(effect.get('before') or {}) | set(effect.get('after') or {})
        order = order_fields(sorted(keys), effect['detail'])
        kind = ui_kind(effect)
        return {'what': effect['detail'], 'title': effect_title(effect), 'reasoning': effect['detail'] if _is_reasoning(effect) and not _SIDE_EFFECT.search(effect['detail']) else None,
                'description': effect['detail'], 'narrative': _narrative(effect, order), 'order': order,
                'simulated': demo.is_demo(state['document']),
                'before': effect.get('before'), 'after': effect.get('after'),
                'labels': _labels(sorted(keys | {d.get('key') for v in state['verifications'] if v['effect'] == eid for d in v.get('detail') or []
                                                 if isinstance(d, dict) and d.get('key')})),
                'reversibility': kind, 'inverse': effect.get('inverse'), 'dependencies': deps,
                'flag': (effect.get('response') or {}).get('flag'),
                'evidence': [demo.honest(v) for v in state['verifications'] if v['effect'] == eid] if demo.is_demo(state['document'])
                else [v for v in state['verifications'] if v['effect'] == eid],
                'compensations': self.rt['compensations'].for_effect(sid, eid),
                'irreversible': self._irreversible(effect, state['events']) if kind == 'irreversible' else None, 'raw': effect}

    @staticmethod
    def _position(state, marks):
        """Where the world is now: the last action still in effect (undone and failed ones are not), or the checkpoint a rewind went back to."""
        effects = state['effects']
        last = max((i for i, e in enumerate(effects) if e['status'] not in ('undone', 'not_completed', 'awaiting_approval', 'held')
                    and e.get('channel') != 'recovery'), default=-1)   # a step that never ran is not in effect; restores are not steps
        rewound, mark_id = state.get('parent'), None
        if rewound:
            at = Branches._positions(state['events']).get(rewound)
            if at is not None:
                last, mark_id = min(last, at - 1), rewound
        if mark_id is None:
            mark_id = next((m['id'] for m in marks if m['position'] == last + 1), None)
        return {'seq': last + 1, 'effect': effects[last]['id'] if last >= 0 else None, 'checkpoint': mark_id,
                'title': effect_title(effects[last]) if last >= 0 else None}

    @staticmethod
    def _rewinds(state, marks):
        """Every rollback and roll forward, in order, as a move along the timeline (seqs are 1-based, 0 = the start).
        kind: 'back' (steps undone) or 'forward' (undone steps put back). from: the step in effect when it ran; steps: the
        steps it moved; target: where it went (for 'back' the checkpoint, or just before the first step it undid; for
        'forward' the last step it put back); to: the step in effect afterwards (the same as 'from' when only middle steps
        moved). Each run is one move; undos outside a run join the one before them until the agent acts again.
        'current' is true while no new action came after it; 'latest' marks the newest move."""
        effects = state['effects']
        index = {e['id']: i for i, e in enumerate(effects)}
        failed = {e['id'] for e in effects if e['status'] == 'not_completed'}
        positions = {m['id']: m['position'] for m in marks}
        ordinal = {m['id']: m['ordinal'] for m in marks}
        gone, seen, groups, group, target = set(), 0, [], None, None
        own = {e['id'] for e in effects if e.get('channel') == 'recovery'}   # the recovery's own inverse calls

        def at():   # last step in effect among the actions recorded so far
            return max((i for i in range(min(seen, len(effects))) if effects[i]['id'] not in gone and effects[i]['id'] not in failed), default=-1)

        for e in state['events']:
            kind = e['kind']
            detail = _detail(e) if kind in ('recovery_started', 'forward_started', 'rewound', 'undone', 'redone') else {}
            if kind == 'external_action' and _detail(e).get('id') in own:
                seen += 1
            elif kind == 'external_action':
                seen, group, target = seen + 1, None, None
                for g in groups:
                    g['current'] = False
            elif kind in ('recovery_started', 'forward_started'):
                group, target = None, detail.get('checkpoint')
            elif kind == 'rewound' and group is not None:
                group['checkpoint_id'] = detail.get('checkpoint') or group['checkpoint_id']
            elif kind in ('undone', 'redone') and detail.get('id') in index:
                move = 'back' if kind == 'undone' else 'forward'
                if group is None or group['kind'] != move:
                    group = {'kind': move, 'from': at() + 1, 'moved': [], 'checkpoint_id': target, 'current': True}
                    groups.append(group)
                if move == 'back':
                    gone.add(detail['id'])
                else:
                    gone.discard(detail['id'])
                group['moved'].append(detail['id'])
                group['to'], group['time'] = at() + 1, e['created']
        out = []
        for g in groups:
            cid = g['checkpoint_id']
            steps = sorted(index[x] + 1 for x in g['moved'])
            if g['kind'] == 'back':
                goal = min(positions[cid] if cid in positions else steps[0] - 1, steps[0] - 1)
            else:
                goal = steps[-1]
            out.append({'kind': g['kind'], 'from': g['from'], 'to': g['to'], 'target': goal, 'steps': steps,
                        'undone': g['moved'] if g['kind'] == 'back' else [], 'redone': g['moved'] if g['kind'] == 'forward' else [],
                        'checkpoint_id': cid, 'checkpoint': f"C{ordinal[cid]}" if cid in ordinal else None, 'time': g['time'],
                        'titles': [effect_title(effects[n - 1]) for n in steps], 'current': g['current'], 'latest': g is groups[-1]})
        return out

    @staticmethod
    def _outcome(state):
        """Plain-language result of the latest recovery run, for the banner (None before any run).

        One entry per field with the value it went back to (the before-state of the oldest undone step that touched it),
        never intermediate values or blanks; steps not undone are named once by their title. 'superseded' is true when
        the agent acted again after the run, so the banner no longer describes the world."""
        events = state['events']
        runs = [e for e in events if e['kind'] == 'recovery_run']
        if not runs:
            return None
        run = runs[-1]
        began = max((e['seq'] for e in events if e['kind'] == 'recovery_started' and e['seq'] < run['seq']), default=0)
        final = {}
        for e in events:
            if began < e['seq'] < run['seq'] and e['kind'] == 'recovery_step':
                d = _detail(e)
                if d.get('state') != 'running':
                    final[d['step']] = d
        by_id = {e['id']: e for e in state['effects']}
        undone, left, partly = [], [], []
        for d in final.values():
            eff = by_id.get(d.get('effect'))
            if eff:
                (undone if d['state'] in RESTORED else partly if d['state'] == outcomes.PARTIAL else left).append((eff, d['state']))
        left += [(by_id[x.split(':')[0]], 'not reached') for x in _detail(run).get('remaining', []) if x.split(':')[0] in by_id]
        began_at = next((e['created'] for e in events if e['seq'] == began), '')
        checks = [([v for v in state['verifications'] if v['effect'] == eff['id'] and v['created'] >= began_at] or [None])[-1] for eff, _ in undone]
        simulated = demo.is_demo(state['document']) or any(v and v.get('tier') == 'simulated' for v in checks)
        sites = {v['source'] if v and v['result'] == 'match' else None for v in checks}
        site = None if simulated or len(sites) != 1 else PROBED_SITES.get(sites.pop())
        fields = {}
        pages = [eff for eff, _ in undone if page_step(eff)]
        undone = [(eff, s) for eff, s in undone if not page_step(eff)]
        for eff, _ in sorted(undone, key=lambda p: p[0]['seq']):   # oldest first: its before-state is what the field returned to
            for name, was, _now in state_changes(eff):
                if was is not None or eff.get('source') != 'store':
                    fields.setdefault(name, was)   # the first answer stays, so a thing made and later deleted reads as gone, not back
        back = [f'{name} is gone again' if value is None else f'{name} is back to {_clip(value, 60)}' for name, value in fields.items()]
        quiet = [effect_title(eff) for eff, _ in undone if not state_changes(eff)]
        undone_text = '; '.join(dict.fromkeys(back + quiet))
        reasons = {'not reached': 'not reached', 'Conflict detected': 'changed since', 'Uncertain': 'could not be checked',
                   'Unsupported': 'no way to undo it', 'Irreversible': 'cannot be undone', 'held_back': 'left in place: a later step depends on it'}
        left_text = '; '.join(dict.fromkeys(f'{effect_title(eff)} ({reasons.get(s, s.lower())})' for eff, s in left))
        partly_text = 'Partly undone, see the report: ' + '; '.join(dict.fromkeys(effect_title(eff) for eff, _ in partly)) if partly else ''
        if undone and not left:
            text = 'Undone: ' + undone_text + (' (simulated)' if simulated else f' (checked in {site})' if site else '')
        elif left:
            text = 'Still in effect: ' + left_text + ('. Undone: ' + undone_text if undone else '') + (' (simulated)' if simulated else '')
        else:
            text = partly_text or ('Returned to the earlier page; no change was undone' if pages else 'Nothing was undone')
        if partly and (undone or left):
            text += '. ' + partly_text
        after = [e for e in events if e['seq'] > run['seq']]
        refreshed = True if any(e['kind'] == 'page_refreshed' for e in after) else False if any(e['kind'] == 'page_refresh_failed' for e in after) else None
        return {'run': f"rcv_{run['seq']:04x}", 'tone': 'ok' if undone and not left and not partly else 'warn', 'text': text, 'finished': run['created'],
                'refreshed': refreshed, 'simulated': simulated, 'superseded': any(e['kind'] == 'external_action' for e in after)}

    @staticmethod
    def _irreversible(effect, events):
        host = _host([effect]) or 'the service'
        if effect['kind'] == 'message' or effect.get('category') == 'send':
            why = "The message has already left your mail server and is in the recipient's inbox. Sent messages cannot be recalled."
            stays = ["The message stays in the recipient's inbox", 'Copies in other mailboxes cannot be deleted',
                     'A correction or retraction is a new message, not a reversal']
        elif effect['kind'] == 'payment' or effect.get('category') == 'financial':
            why = (f'{host} charged the card and confirmed the order. Time Machine has no endpoint it can call to void a confirmed '
                   'purchase, and any confirmation message has already left your mail server.')
            stays = [f"The order and the charge remain in {host}'s records", "The confirmation email stays in the recipient's inbox",
                     'A refund, if granted, is a separate transaction']
        else:
            why = 'No recorded inverse operation exists for this action, and the service does not offer a way to take it back.'
            stays = ["The result stays in the service's records", 'Anything that already saw it keeps what it saw',
                     'A compensating action is a new change, not a reversal']
        acknowledged = [_detail(e) for e in events if e['kind'] == 'irreversible_acknowledged' and _detail(e).get('effect') == effect['id']]
        return {'why': why, 'stays': stays, 'host': host, 'acknowledged': acknowledged[-1] if acknowledged else None}

    # -- recovery ------------------------------------------------------------------------
    def _is_demo(self, sid):
        return demo.is_demo(self.rt['sessions'].state(sid)['document'])

    def _engine(self, sid):
        """(planner, executor). Recorded demo sessions use the simulator, so they never reach a real service."""
        if not self._is_demo(sid):
            return self.rt['planner'], self.rt['executor']
        if '_demo' not in self.__dict__:
            self._demo = demo.Recovery(self.rt['sessions'], self.rt['planner'], self.rt.get('control'), self.rt.get('continuation'))
        return self._demo, self._demo

    def rollback_preview(self, sid, checkpoint=None, effects=None):
        """The dry-run plan plus everything screen 03 and 06 show: ordered steps, what stays, expected state."""
        planner, _ = self._engine(sid)
        plan = planner.plan(sid, checkpoint, effects)
        everything = self.rt['sessions'].effects(sid)
        number = {e['id']: i + 1 for i, e in enumerate(everything)}
        by_id = {e['id']: e for e in everything}
        marks = self.rt['branches'].checkpoints(sid)
        mark = next((m for m in marks if m['id'] == checkpoint), None)
        steps = []
        for s in plan.get('steps', []):
            e = by_id[s['effect']]
            how = (f"{s['call']['tool']}({', '.join(f'{k}={v}' for k, v in sorted((s['call'].get('args') or {}).items()))})"
                   if s.get('call') else ' · '.join(f'{_name(k)} ← {_show(v)}' for k, v in (s.get('expected_changes') or {}).items() if v is not None))
            steps.append({**s, 'page': page_step(e), 'title': effect_title(e), 'seq': number[e['id']], 'tool': e.get('tool') or e['kind'], 'reversibility': undo_rules.classify(e),
                          'how': how if s.get('source') not in NOT_RUN else '', 'inverse': e.get('inverse'),
                          'labels': _labels(sorted(s.get('expected_changes') or {})),
                          'runnable': s.get('source') not in NOT_RUN, 'depends_on': s.get('depends_on') or [],
                          'held_back_by': s.get('held_back_by')})
        runnable = [s for s in steps if s['runnable']]
        kept = [{**k, 'title': effect_title(by_id[k['effect']]) if k['effect'] in by_id else None, 'seq': number.get(k['effect']), 'tool': (by_id.get(k['effect']) or {}).get('tool'),
                 'at': ((by_id.get(k['effect']) or {}).get('response') or {}).get('demo_time')} for k in plan.get('kept', [])]
        moving = {s['effect'] for s in steps} | {k['effect'] for k in kept} | set(plan.get('cancel', []))
        scope = [e for e in everything[mark['position']:] if e['id'] not in moving] if mark else []
        unchanged = []
        for e in scope:
            reason = ('did not complete · nothing to undo' if e['status'] == 'not_completed'
                      else 'waiting for approval · has not run' if e['status'] == 'awaiting_approval'
                      else 'read-only · no state to undo' if undo_rules.classify(e) == 'read-only' else 'independent · replayed onto ' + (f"C{mark['ordinal']}"))
            unchanged.append({'effect': e['id'], 'seq': number[e['id']], 'detail': e['detail'], 'title': effect_title(e), 'reason': reason})
        # expected state: what each field reads now, and what the reversed (earliest) before-state puts back
        now, back, owner = {}, {}, {}
        for e in everything:
            if e['status'] == 'completed':
                now.update(e.get('after') or {})
        for e in everything:   # only steps that will actually run can change what the fields read afterwards
            if e['id'] in {s['effect'] for s in runnable}:
                for k in order_fields(sorted(e.get('changed') or {}), e['detail']):
                    if k not in back:
                        back[k], owner[k] = (e.get('before') or {}).get(k), e['id']
        rows = [{'field': _name(k), 'now': now.get(k), 'after': back[k], 'owner': owner[k],
                 'tone': 'warn' if undo_rules.classify(by_id[owner[k]]) == 'conditional' else 'ok'} for k in back]
        same = [{'field': _name(k), 'now': v, 'after': v, 'owner': None, 'tone': 'neutral'} for k, v in now.items() if k not in back]
        scoped = [by_id[i] for i in (plan.get('effects') or [])]
        target = None
        if mark:
            at = everything[mark['position'] - 1] if mark['position'] else None
            target = {'ordinal': mark['ordinal'], 'label': mark['label'], 'position': mark['position'],
                      'after': ({'seq': number[at['id']], 'detail': at['detail'], 'time': (at.get('response') or {}).get('demo_time')} if at else None)}
        view = {'reverses': len(runnable), 'steps': steps, 'kept': kept, 'unchanged': unchanged, 'expected': rows, 'expected_same': same, 'target': target,
                'selected': [{'effect': e['id'], 'seq': number[e['id']]} for e in scoped],
                'counts': {'scope': len(steps) + len(kept) + len(unchanged), 'reversed': len(runnable), 'unchanged': len(unchanged),
                           'conditional': len([s for s in runnable if s['reversibility'] == 'conditional']), 'irreversible': len(kept),
                           'unsupported': len([s for s in steps if s.get('source') == 'unsupported']),
                           'held_back': len([s for s in steps if s.get('source') == 'held_back']),
                           'approvals': len([s for s in runnable if s.get('needs_approval')])},
                'host': _host(everything), 'paused': self.rt['control'].get(sid)['state'] == 'paused', 'demo': self._is_demo(sid)}
        return {'plan': plan, 'view': view, 'reverses': len(runnable)}

    def progress(self, sid):
        events = self.rt['sessions'].state(sid)['events']
        start = max((i for i, e in enumerate(events) if e['kind'] == 'recovery_started'), default=None)
        if start is None:
            return {'steps': [], 'total': 0, 'done': 0, 'running': 0, 'failed': 0, 'interrupted': None, 'queued': 0, 'fields': [],
                    'started': None, 'elapsed': 0, 'finished': False}
        seen, interrupted, finished = {}, None, None
        for e in events[start + 1:]:
            d = _detail(e)
            if e['kind'] == 'recovery_step':
                seen[d['step']] = {'step': d['step'], 'effect': d.get('effect'), 'state': d['state'], 'seconds': d.get('seconds', 0)}
            elif e['kind'] == 'recovery_paused':
                interrupted = 'paused'
            elif e['kind'] == 'recovery_aborted':
                interrupted = 'aborted'
            elif e['kind'] == 'recovery_run':
                finished = e['created']
        job = self._jobs.get(sid)
        planned = job['steps'] if job and job.get('steps') else []
        all_effects = self.rt['sessions'].effects(sid)
        by_eff = {e['id']: e for e in all_effects}
        numbers = {e['id']: (i + 1, e['detail']) for i, e in enumerate(all_effects)}
        ordered = [p['id'] for p in planned] + [k for k in seen if k not in {p['id'] for p in planned}]
        info = {p['id']: p for p in planned}
        rows = []
        for sid_step in ordered:
            s = seen.get(sid_step) or {'step': sid_step, 'effect': info[sid_step]['effect'], 'state': 'queued', 'seconds': 0}
            eff = s.get('effect') or (info.get(sid_step) or {}).get('effect')
            seq, detail = numbers.get(eff, (None, (info.get(sid_step) or {}).get('detail', '')))
            rows.append({**s, 'seq': seq, 'detail': detail, 'title': effect_title(by_eff[eff]) if eff in by_eff else detail, 'how': (info.get(sid_step) or {}).get('how', '')})
        if finished is not None or interrupted:   # the run is over: steps it never reached did not run, they are not waiting
            rows = [{**r, 'state': 'not run'} if r['state'] in ('queued', 'running') else r for r in rows]
        started = events[start]['created']
        args = (job or {}).get('args') or {}
        mark = next((m for m in self.rt['branches'].checkpoints(sid) if m['id'] == args.get('checkpoint')), None)
        states = {r['step']: r['state'] for r in rows}
        fields = [{'field': f['field'], 'state': ('verified' if states.get(f['step']) in RESTORED else 'running' if states.get(f['step']) == 'running'
                                                  else 'failed' if states.get(f['step']) not in (None, 'queued') else 'pending')}
                  for f in (job.get('fields') if job else []) or []]
        return {'steps': rows, 'total': _detail(events[start]).get('total', len(rows)),
                'done': len([r for r in rows if r['state'] in RESTORED]),
                'running': len([r for r in rows if r['state'] == 'running']),
                'queued': len([r for r in rows if r['state'] == 'queued']),
                'failed': len([r for r in rows if r['state'] not in ('running', 'queued', 'not run', 'held_back') and r['state'] not in RESTORED]),
                'held_back': len([r for r in rows if r['state'] == 'held_back']),
                'not_run': len([r for r in rows if r['state'] == 'not run']),
                'page_checked': any(e.get('source') in probes.PAGE_SOURCES for e in all_effects),
                'interrupted': interrupted, 'fields': fields, 'started': started, 'elapsed': _seconds(started, finished),
                'target': f"C{mark['ordinal']}" if mark else None,
                'finished': finished is not None}

    def recovery_start(self, sid, receipt, approvals=(), checkpoint=None, effects=None):
        with self._lock:
            job = self._jobs.get(sid)
            if job and job['running']:
                raise ValueError('Recovery already running')
            job = {'id': uuid.uuid4().hex[:12], 'running': True, 'result': None, 'error': None, 'args': {'checkpoint': checkpoint, 'effects': list(effects or [])},
                   'steps': [], 'fields': []}
            try:   # what the progress screen shows as queued; the executor rebuilds the same plan and checks the receipt
                view = self.rollback_preview(sid, checkpoint, effects)['view']
                job['steps'] = [{'id': s['id'], 'effect': s['effect'], 'detail': s['detail'], 'how': s['how']} for s in view['steps']]
                job['fields'] = [{'field': r['field'], 'step': next((s['id'] for s in view['steps'] if s['effect'] == r['owner']), None)}
                                 for r in view['expected']]
            except (ValueError, KeyError):
                pass
            _, executor = self._engine(sid)
            job['thread'] = threading.Thread(target=self._run, args=(executor, sid, job, receipt, list(approvals or ()), checkpoint, effects),
                                             daemon=True)
            self._jobs[sid] = job
        job['thread'].start()
        return {'started': True, 'run': job['id']}

    # -- roll forward ----------------------------------------------------------------------
    @property
    def forward(self):
        with self._lock:
            if self._forward is None:
                self._forward = self.rt.get('forward') or Forward(self.rt['sessions'], self.rt.get('adapters') or {}, self._is_demo, delay=1.0, title=effect_title,
                                                              observed=self.rt.get('observed'))
            return self._forward

    def forward_preview(self, sid, checkpoint=None, effects=None):
        """What a roll forward would put back, oldest first, and the checkpoints it can go forward to."""
        plan = self.forward.plan(sid, checkpoint, effects)
        everything = self.rt['sessions'].effects(sid)
        number = {e['id']: i + 1 for i, e in enumerate(everything)}
        by_id = {e['id']: e for e in everything}
        steps = [{**s, 'seq': number[s['effect']], 'title': effect_title(by_id[s['effect']]),
                  'tool': by_id[s['effect']].get('tool') or by_id[s['effect']]['kind'], 'reversibility': undo_rules.classify(by_id[s['effect']]),
                  'how': ' · '.join(f'{_name(k)} ← {_show(v)}' for k, v in (s.get('expected') or {}).items() if v is not None),
                  'labels': _labels(sorted(s.get('expected') or {}))} for s in plan['steps']]
        marks = self.rt['branches'].checkpoints(sid)
        undone = [i for i, e in enumerate(everything) if e['status'] == 'undone']
        targets = [{'id': m['id'], 'ordinal': m['ordinal'], 'label': m['label'], 'position': m['position'],
                    'count': len([i for i in undone if i < m['position']])} for m in marks]
        mark = next((m for m in marks if m['id'] == checkpoint), None)
        return {'plan': plan, 'view': {'steps': steps, 'targets': [x for x in targets if x['count']], 'undone': len(undone),
                                       'demo': self._is_demo(sid), 'host': _host(everything),
                                       'target': {'id': mark['id'], 'ordinal': mark['ordinal'], 'label': mark['label']} if mark else None,
                                       'runnable': len([s for s in steps if s['source'] != 'unsupported'])}}

    def forward_start(self, sid, receipt, checkpoint=None, effects=None):
        self.forward.plan(sid, checkpoint, effects)   # fail fast on a bad request, before any thread
        with self._lock:
            job = self._forwards.get(sid)
            if (job and job['running']) or (self._jobs.get(sid) or {}).get('running'):
                raise ValueError('A rollback or roll forward is already running')
            job = {'id': uuid.uuid4().hex[:12], 'running': True, 'result': None, 'error': None}
            job['thread'] = threading.Thread(target=self._run_forward, args=(sid, job, receipt, checkpoint, effects), daemon=True)
            self._forwards[sid] = job
        job['thread'].start()
        return {'started': True, 'run': job['id']}

    def _run_forward(self, sid, job, receipt, checkpoint, effects):
        try:
            job['result'] = self.forward.run(sid, receipt, checkpoint, effects)
            self.refresh_after(sid, job['result'])
        except Exception as error:   # shown to the person through forward_result; never raised into the thread
            log.exception('Roll forward failed')
            job['error'] = str(error)
        finally:
            job['running'] = False

    def forward_result(self, sid):
        """The latest roll forward: its steps (live while running), result and error."""
        job = self._forwards.get(sid)
        events = self.rt['sessions'].state(sid)['events']
        start = max((i for i, e in enumerate(events) if e['kind'] == 'forward_started'), default=None)
        final = {}
        for e in events[start + 1:] if start is not None else []:
            if e['kind'] == 'forward_step':
                d = _detail(e)
                final[d['step']] = d
            elif e['kind'] == 'forward_run':
                break
        return {'running': bool(job and job['running']), 'run_id': job['id'] if job else None, 'error': job['error'] if job else None,
                'result': job['result'] if job else None, 'steps': list(final.values()),
                'total': _detail(events[start]).get('total') if start is not None else 0}

    def _run(self, executor, sid, job, receipt, approvals, checkpoint, effects):
        try:
            job['result'] = executor.run(sid, receipt, approvals, checkpoint, effects)
            self.refresh_after(sid, job['result'])
        except Exception as error:   # shown to the person through recovery_result; never raised into the thread
            log.exception('Recovery run failed')
            job['error'] = str(error)
        finally:
            job['running'] = False

    def refresh_after(self, sid, result):
        """Reload the agent's page after real recovery steps changed the store behind it. Never raises, never changes the result."""
        try:
            if self._is_demo(sid) or (result or {}).get('demo'):
                return None
            by_id = {e['id']: e for e in self.rt['sessions'].effects(sid)}
            touched = [s for s in (result or {}).get('steps', []) if s.get('state') in outcomes.RESTORED
                       and ((by_id.get(s.get('effect')) or {}).get('probe') or {}).get('source') in PROBED_SITES]
            return self.live_refresh(sid) if touched and self._computer(sid) else None
        except Exception:   # a refresh problem must not look like a recovery problem
            log.exception('Page refresh after recovery failed')
            return None

    def live_refresh(self, sid):
        """Reload the page on the session's computer (F5, ctrl+r as the fallback) and record how it went."""
        computer = self._computer(sid)
        if not computer:
            return {'ok': False, 'reason': 'No computer is attached to this session'}
        reason = None
        for key in ('F5', 'ctrl+r'):
            try:
                self.live.action(computer, {'action': 'key', 'text': key})
                if self.refresh_wait:
                    time.sleep(self.refresh_wait)
                self.rt['sessions'].record(sid, 'page_refreshed', {'key': key})
                return {'ok': True, 'reason': None}
            except (ValueError, OSError) as error:
                reason = str(error) or type(error).__name__
        self.rt['sessions'].record(sid, 'page_refresh_failed', {'reason': reason})
        return {'ok': False, 'reason': reason}

    def recovery_result(self, sid):
        job = self._jobs.get(sid)
        if not job:
            return {'running': False, 'run_id': None, 'result': None, 'error': None, 'report': self._report(sid, None)}
        failed = not job['running'] and job['result'] is None   # it never produced a run: an older report is not its result
        return {'running': job['running'], 'run_id': job['id'], 'result': job['result'], 'error': job['error'],
                'report': None if job['running'] or failed else self._report(sid, job)}

    def _report(self, sid, job):
        """Expected-vs-actual table, failed operation and options for the last finished recovery (screens 08 and 09)."""
        state = self.rt['sessions'].state(sid)
        events = state['events']
        start = max((i for i, e in enumerate(events) if e['kind'] == 'recovery_started'), default=None)
        runs = [e for e in events[start or 0:] if e['kind'] == 'recovery_run'] if start is not None else []
        if not runs:
            return None
        run, began = _detail(runs[-1]), events[start]
        result = (job or {}).get('result') or {}
        if [[x['step'], x['state']] for x in result.get('steps', [])] != [list(x) for x in run.get('steps', [])]:
            result, job = {}, None   # that job's result belongs to another run
        numbers = {e['id']: i + 1 for i, e in enumerate(state['effects'])}
        by_id = {e['id']: e for e in state['effects']}
        simulated = demo.is_demo(state['document'])
        steps = {s['step']: s for s in result.get('steps', [])}
        final, order = {}, []
        for e in events[start + 1:]:
            if e['kind'] == 'recovery_step':
                d = _detail(e)
                if d['state'] != 'running':
                    final[d['step']] = d
                    order.append(d['step'])
        done = [(sid_step, final[sid_step]) for sid_step in dict.fromkeys(order)]
        held = [{'seq': numbers.get(d['effect']), 'detail': effect_title(by_id[d['effect']]) if d.get('effect') in by_id else d.get('effect'),
                 'reason': (next((x for x in result.get('held_back', []) if x.get('step') == sid_step), {}) or {}).get('reason')
                 or 'Left in place: a later step that depends on it stays in effect'} for sid_step, d in done if d['state'] == 'held_back']
        done = [(sid_step, d) for sid_step, d in done if d['state'] != 'held_back']
        rows = []
        for step_id, d in done:
            eff = by_id.get(d['effect']) or {}
            checks = [v for v in state['verifications'] if v['effect'] == d['effect'] and v['created'] >= began['created']]
            check = checks[-1] if checks else None
            detail = (check or {}).get('detail') or []
            source = 'SIM' if simulated else TIER_LABEL.get((check or {}).get('tier'), '—')
            if detail:
                for item in detail:
                    derived = (eff.get('changed') or {}).get(item.get('key')) == 'derived'
                    rows.append({'field': _name(item.get('key')) + (f" (after #{numbers.get(d['effect']):02d})" if derived and numbers.get(d['effect']) else ''), 'expected': item.get('expected'), 'actual': item.get('actual'), 'source': source,
                                 'result': 'match' if item.get('ok') else 'mismatch', 'seq': numbers.get(d['effect']), 'step': step_id})
            elif d['state'] not in RESTORED:
                rows += [{'field': _name(k), 'expected': (eff.get('before') or {}).get(k), 'actual': 'unreadable', 'source': source,
                          'result': 'unverified', 'seq': numbers.get(d['effect']), 'step': step_id} for k in sorted(eff.get('changed') or {})]
        reached = {sid_step for sid_step, _ in done}
        for left in run.get('remaining', []):
            effect_id = left.split(':')[0]
            eff = by_id.get(effect_id) or {}
            rows += [{'field': _name(k), 'expected': (eff.get('before') or {}).get(k), 'actual': 'not reached', 'source': '—', 'result': 'unverified',
                      'seq': numbers.get(effect_id), 'step': left} for k in sorted(eff.get('changed') or {})]
        latest = {}
        for r in rows:   # one row per field: the last step to touch it decides what the field is now
            latest.pop(r['field'], None)
            latest[r['field']] = r
        rows = sorted(latest.values(), key=lambda r: r['seq'] or 0)
        tally = {k: len([r for r in rows if r['result'] == k]) for k in ('match', 'mismatch', 'unverified')}
        failed = []
        for step_id, d in done:
            if d['state'] in RESTORED:
                continue
            eff = by_id.get(d['effect']) or {}
            sim = (eff.get('response') or {}).get('simulate') or {}
            failed.append({'step': step_id, 'order': int(step_id.rsplit(':', 1)[1]) + 1, 'seq': numbers.get(d['effect']), 'detail': effect_title(eff) if eff else None,
                           'title': effect_title(eff) if eff else None,
                           'state': d['state'], 'evidence': (steps.get(step_id) or {}).get('evidence') or sim.get('note'),
                           'http': sim.get('http'), 'request': sim.get('request'), 'response': sim.get('response')})
        succeeded = len([1 for _, d in done if d['state'] in RESTORED])
        args = (job or {}).get('args') or {}
        if not args.get('checkpoint') and not args.get('effects'):
            rewound = next((_detail(e) for e in events[start:] if e['kind'] == 'rewound'), {})
            if _detail(began).get('checkpoint') or rewound.get('checkpoint'):
                args = {**args, 'checkpoint': _detail(began).get('checkpoint') or rewound.get('checkpoint')}
        marks = self.rt['branches'].checkpoints(sid)
        mark = next((m for m in marks if m['id'] == args.get('checkpoint')), None)
        target = f"C{mark['ordinal']}" if mark else ('the selected actions' if args.get('effects') else 'the earlier state')
        unverified_fields = [r for r in rows if r['result'] == 'unverified' and r['actual'] == 'unreadable']
        options = []
        if failed:
            options = [
                {'key': 'retry', 'title': f"Retry step {failed[0]['order']} as is", 'text': 'Builds a fresh plan for what is left and shows it before anything runs.'},
                {'key': 'handoff', 'title': 'Fix it yourself in the live browser', 'text': 'Time Machine marks the recovery as handed to you and keeps the agent paused.'},
                {'key': 'accept', 'title': 'Accept discrepancy', 'text': 'Keeps the current state. Recorded in the audit log as an accepted difference.'}]
        kept = [{'detail': effect_title(by_id[k['effect']]) if k.get('effect') in by_id else k['detail'], 'state': k['state'],
                 'icon': 'mail' if (by_id.get(k.get('effect')) or {}).get('kind') == 'message' or (by_id.get(k.get('effect')) or {}).get('category') == 'send'
                 else 'credit-card' if (by_id.get(k.get('effect')) or {}).get('category') == 'financial' else 'lock'} for k in result.get('kept', [])]
        if not kept and mark and job is None:   # no job in memory: the irreversible steps after the checkpoint that are still in effect
            after = state['effects'][mark['position']:_agent_steps_end(state)]
            kept = [{'detail': effect_title(e), 'state': 'Irreversible',
                     'icon': 'mail' if e['kind'] == 'message' or e.get('category') == 'send' else 'credit-card' if e.get('category') == 'financial' else 'lock'}
                    for e in after if e['status'] == 'completed' and ui_kind(e) == 'irreversible']
        ok = run['state'] in RESTORED
        # every step that could run was restored and checked; the run is only 'partial' because irreversible actions stay
        only_kept = (not ok and not failed and not run.get('remaining') and not tally['mismatch'] and not tally['unverified'] and bool(done)
                     and run['state'] == 'Partially restored')
        control = self.rt['control'].get(sid)
        page_checked = any((by_id.get(d['effect']) or {}).get('source') in probes.PAGE_SOURCES for _, d in done)
        only_pages = bool(done) and all(page_step(by_id.get(d['effect']) or {}) for _, d in done)   # moving between pages is never an undone change
        checked = 'put back, checked on the page' if page_checked else 'verified'   # a model read the page: never 'verified'
        verb = 'Simulated restore of' if simulated else 'Restored to'
        # without a checkpoint there is no state to be restored 'to': say what happened instead
        done_what = 'Returned to the earlier page' if only_pages else f'{verb} {target}' if mark or simulated else 'Changes reversed'
        if only_pages:
            checked = 'no change was undone'
        nothing = not done and not held and not run.get('remaining')
        return {'state': run['state'], 'nothing_reversed': nothing, 'tone': 'warn' if nothing else 'ok' if ok or only_kept else 'bad' if run['state'] == 'Failed' else 'warn', 'simulated': simulated,
                'only_kept': only_kept,
                'page_checked': page_checked,
                'headline': 'Nothing was reversed' if nothing else (f'{done_what} — ' + ('simulated checks match' if simulated else checked)) if ok and not tally['mismatch'] and not tally['unverified']
                else (f'{done_what} — {checked}' if not kept else f'{done_what}, except {len(kept)} irreversible action' + (' that stays' if len(kept) == 1 else 's that stay')) if only_kept
                else f'Partially restored — needs attention' if run['state'] == 'Partially restored'
                else 'Recovery failed' if run['state'] == 'Failed' else 'Recovery needs review',
                'target': target, 'counts': tally, 'checks': len(rows), 'operations': {'done': succeeded, 'total': len(done) + len(run.get('remaining', []))},
                'finished': runs[-1]['created'], 'duration': _seconds(began['created'], runs[-1]['created']), 'run': f"rcv_{runs[-1]['seq']:04x}",
                'paused': control['state'] == 'paused', 'rows': rows, 'failed': failed, 'options': options, 'kept': kept, 'held_back': held,
                'unverified_note': (f"{unverified_fields[0]['field']} could not be read. Unverified is not the same as restored — reconnect the account to check it."
                                    if unverified_fields else None),
                'interrupted': next((k[9:] for k in ('recovery_paused', 'recovery_aborted') if any(e['kind'] == k for e in events[start:])), None),
                'args': args, 'outcome': self._outcome(state), 'run_id': (job or {}).get('id'),
                'evidence': [self._evidence(state, by_id, step_id, d, steps, began['created'], simulated) for step_id, d in done],
                'demo': bool(result.get('demo')) or self._is_demo(sid)}

    @staticmethod
    def _evidence(state, by_id, step_id, d, steps, since, simulated=False):
        eff = by_id.get(d['effect']) or {}
        text = (steps.get(step_id) or {}).get('evidence')
        if not text and d['state'] in RESTORED:
            checks = [v for v in state['verifications'] if v['effect'] == d['effect'] and v['created'] >= since and v['result'] == 'match']
            text = probes.evidence(checks[-1]['source'], checks[-1]['detail'] or []) if checks and checks[-1]['detail'] else 'Reversed'
        if simulated:
            text = demo.honest_text(text)
        return {'detail': effect_title(eff) if eff else d['effect'], 'state': d['state'], 'text': _readable(text)}

    def accept_discrepancy(self, sid, note):
        if not isinstance(note, str) or len(note.strip()) < 3 or len(note) > 1000:
            raise ValueError('Add a short audit note (3 to 1000 characters)')
        report = self.recovery_result(sid).get('report')
        self.rt['sessions'].record(sid, 'discrepancy_accepted', {'note': note.strip(), 'state': (report or {}).get('state'),
                                                                 'fields': [r['field'] for r in (report or {}).get('rows', []) if r['result'] != 'match']})
        return {'ok': True}

    def recovery_handoff(self, sid):
        self.rt['sessions'].record(sid, 'recovery_handed_off', {})
        return {'ok': True}

    def acknowledge_irreversible(self, sid, effect, note=''):
        if not self.rt['sessions'].get_effect(sid, effect):
            raise ValueError('Action not found')
        self.rt['sessions'].record(sid, 'irreversible_acknowledged', {'effect': effect, 'note': str(note or '')[:1000]})
        return {'ok': True}

    def audit(self, sid, limit=200):
        events = [e for e in self.rt['sessions'].state(sid)['events'] if e['kind'].startswith(AUDIT_KINDS)]
        return {'events': [{'seq': e['seq'], 'kind': e['kind'], 'created': e['created'], 'detail': _detail(e)} for e in events[-limit:]]}

    # -- live pane and chat --------------------------------------------------------------
    def live_frame(self, sid):
        computer = self._computer(sid)
        if not computer:
            return {'connected': False, 'reason': 'No computer is attached to this session'}
        last = self.__dict__.setdefault('_last_frames', {})
        try:
            shot = self.live.capture(computer)
        except (ValueError, OSError) as error:
            if computer in last:   # the computer went idle: keep showing its last picture
                return {'connected': True, 'stale': True, 'image': last[computer]['image'], 'mime': last[computer]['mime'], 'reason': str(error)}
            return {'connected': False, 'reason': str(error)}
        last[computer] = {'image': shot['image'], 'mime': shot['mime']}
        return {'connected': True, 'image': shot['image'], 'mime': shot['mime']}

    def chat(self, sid, text):
        """Stores the instruction and puts the agent to work on it: it joins a running agent, or starts one that is given the
        original task too. Every step still passes the agent's own safety stops. Without a computer it waits for the connected agent."""
        mid = self.rt['chat'].add(sid, 'user', text)
        out = self._continue_agent(sid, text.strip())
        if not out['started'] and not out['queued']:
            self.rt['continuation'].queue(sid, 'The person sent you an instruction: ' + text.strip())
            if self._computer(sid):
                self.rt['chat'].add(sid, 'system', ('The agent did not start: ' + out['reason'])[:3900])
        return {'id': mid, 'suggestion': None, **out}

    # -- auto-run: the agent works through a live task on its own ------------------------------
    def autorun_start(self, sid, task, max_steps=None):
        if isinstance(task, str) and task.strip() and not self.auto.status(sid).get('running'):
            self.rt['sessions'].record(sid, 'session_task', {'task': task.strip()[:4000]})   # kept whole, for a later chat or resume
        try:
            return self.auto.start(sid, task, max_steps)   # records session_autorun_started with the task and its target
        except ValueError as error:
            self._refused(sid, str(error))
            raise

    def autorun_continue(self, sid, instruction=None):
        """'Resume agent on main': carry on with the task from where the computer is now."""
        if instruction is not None and str(instruction).strip():
            self.rt['chat'].add(sid, 'user', str(instruction).strip())
            instruction = str(instruction).strip()
        else:
            instruction = None
        out = self._continue_agent(sid, instruction)
        if not out['started'] and not out['queued']:
            self.rt['chat'].add(sid, 'system', ('The agent did not start: ' + out['reason'])[:3900])
        return out

    def _refused(self, sid, reason):
        """Keep why a start was refused, so it is still there when the session is reopened."""
        try:
            if not self.auto.status(sid).get('running'):
                self.rt['sessions'].record(sid, 'session_autorun_blocked', {'reason': reason[:500]})
        except Exception:
            log.exception('Could not record why the agent did not start')

    def _continue_agent(self, sid, instruction):
        def said(started=False, queued=False, reason=None):
            return {'started': started, 'queued': queued, 'reason': reason}
        state = self.rt['sessions'].state(sid)
        if demo.is_demo(state['document']):
            return said(reason='This is a simulated session: there is no agent.')
        if not self._computer(sid):
            return said(reason='This session has no computer; your message waits for the connected agent.')
        if instruction:
            with self.auto._lock:
                run = self.auto._runs.get(sid)
                if run and run['running']:   # the next step's prompt carries it
                    run['task'] += '\n\nLater instruction from the person (it overrides the task where they differ): ' + instruction
                    return said(queued=True)
        elif self.auto.status(sid).get('running'):
            return said(queued=True)
        if not os.environ.get('OPENROUTER_API_KEY', '').strip():
            return said(reason='Add your OpenRouter key in Settings first')
        if self._recovering(state['events']) or self._recovering(state['events'], 'forward'):
            return said(reason='A rewind is still running; send it again when it has finished.')
        task = self._task_so_far(sid, state)
        if not task:
            return said(reason='There is no task to continue. Tell the agent what to do.')
        try:
            if self.rt['control'].get(sid)['state'] != 'running':
                self.resume(sid)
            self.auto.start(sid, task)
        except ValueError as error:
            self._refused(sid, str(error))
            return said(reason=str(error))
        return said(started=True)

    def _task_so_far(self, sid, state):
        """The original task, the person's later messages and, after a rewind, what was reversed."""
        events = state['events']
        first = next((e for e in reversed(events) if e['kind'] == 'session_task'), None) \
            or next((e for e in events if e['kind'] == 'session_autorun_started'), None)
        task = _detail(first).get('task', '') if first else ''
        later = [m['text'] for m in self.rt['chat'].list(sid) if m['role'] == 'user' and (not first or m['created'] >= first['created'])][-6:]
        if not task:
            return '\n'.join(later)
        parts = [task]
        if later:
            parts.append('Later instructions from the person, newest last (they override the task where they differ):\n'
                         + '\n'.join('- ' + x for x in later))
        rewound = next((e for e in reversed(events) if e['kind'] == 'continuation'), None)
        if rewound and (not first or rewound['seq'] > first['seq']):
            # addresses in the summary must not be mistaken for the task's own site
            parts.append(re.sub(r'https?://\S+', 'the site', continuation.text(_detail(rewound))))
            parts.append('Carry on with the task from what is on screen now.')
        return '\n\n'.join(parts)

    def autorun_approve(self, sid, suggestion):
        return self.auto.approve(sid, suggestion)

    def autorun_handback(self, sid):
        return self.auto.handback(sid)

    def autorun_dismiss(self, sid, suggestion):
        return self.auto.dismiss(sid, suggestion)

    def live_action(self, sid, computer, action, description):
        """A step the person chose, recorded and checked like an agent step. Not for agent suggestions: use autorun_approve."""
        return {'outcome': self.auto.manual(sid, computer, action, description)}

    def autorun_stop(self, sid):
        return self.auto.stop(sid)

    def autorun_status(self, sid):
        return self.auto.status(sid)

    # -- control -------------------------------------------------------------------------
    def _set(self, sid, state):
        self.rt['sessions'].state(sid)   # raises for an unknown session
        self.rt['control'].set(sid, state)
        self.rt['sessions'].record(sid, 'session_' + state, {})
        return {'state': state}

    def pause(self, sid):
        return self._set(sid, 'paused')

    def resume(self, sid):
        return self._set(sid, 'running')

    def stop(self, sid):
        return self._set(sid, 'stopped')

    def pause_after_step(self, sid):
        self.rt['control'].flag(sid, 'pause_after_step')
        return {'ok': True}

    def abort(self, sid):
        self.rt['control'].flag(sid, 'abort')
        return {'ok': True}

    # -- branches ------------------------------------------------------------------------
    def branches(self, sid):
        return {'branches': self.rt['branches'].list(sid), 'checkpoints': self.rt['branches'].checkpoints(sid)}

    def create_branch(self, sid, name, checkpoint, prompt='', mode='only'):
        """'restore' returns the recovery plan for review; running it is a separate, explicit step."""
        branch = self.rt['branches'].create(sid, name, checkpoint, prompt, mode)
        if mode == 'restore':
            return {'branch': branch, **self.rollback_preview(sid, checkpoint)}
        return {'branch': branch}

    def activate_branch(self, sid, name):
        """Work from now on belongs to this branch; its instructions reach the agent with the next tool result."""
        branches = self.rt['branches']
        found = next((b for b in branches.list(sid) if b['name'] == name), None)
        if not found or name == 'main':
            raise ValueError('Branch not found')
        branches.activate(sid, name)
        if found.get('prompt'):
            self.rt['continuation'].queue(sid, 'Continue from the restored state on the branch ' + name + '. Instructions: ' + found['prompt'])
        self.rt['sessions'].record(sid, 'branch_activated', {'name': name})
        return {'ok': True}

    def compare(self, sid, a, b):
        """Branch comparison plus what screen 05 shows: final state, duration, verification and the irreversible side effects."""
        result = self.rt['branches'].compare(sid, a, b)
        state = self.rt['sessions'].state(sid)
        by_id = {e['id']: e for e in state['effects']}
        number = {e['id']: i + 1 for i, e in enumerate(state['effects'])}
        checks = {}
        for v in state['verifications']:
            checks.setdefault(v['effect'], []).append(v)
        shared = [i for i in (e['id'] for e in result['a']['effects']) if i in {e['id'] for e in result['b']['effects']}]

        def fold(ids):
            final = {}
            for e in sorted((by_id[i] for i in ids), key=lambda x: x['seq']):
                if e['status'] == 'completed':
                    final.update(e.get('after') or {})
            return final

        base = fold(shared)
        for side in (result['a'], result['b']):
            ids = [e['id'] for e in side['effects']]
            final = fold(ids)
            total = sum(len(v.get('detail') or []) for i in ids for v in checks.get(i, [])[-1:])
            matched = sum(len([d for d in (v.get('detail') or []) if d.get('ok')]) for i in ids for v in checks.get(i, [])[-1:])
            side['final'] = final
            side['diff'] = [{'field': _name(k), 'key': k, 'before': base.get(k), 'after': v} for k, v in final.items() if str(base.get(k)) != str(v)]
            side['duration'] = round(sum(((by_id[i].get('response') or {}).get('seconds') or 0) for i in ids), 1)
            side['verification'] = {'matched': matched, 'total': total}
            side['irreversible_effects'] = [{'id': i, 'seq': number[i], 'description': by_id[i]['detail']} for i in ids
                                            if undo_rules.classify(by_id[i]) == 'irreversible' and by_id[i]['status'] == 'completed']
            side['effects'] = [{**e, 'seq': number[e['id']], 'tool': by_id[e['id']].get('tool'), 'reversibility': undo_rules.classify(by_id[e['id']]),
                                'time': (by_id[e['id']].get('response') or {}).get('demo_time'), 'shared': e['id'] in shared}
                               for e in side['effects']]
        marks = self.rt['branches'].checkpoints(sid)
        fork = next((m for m in marks if m['position'] == len(shared)), None)
        last = by_id[shared[-1]] if shared else None
        result['fork'] = ({'checkpoint': f"C{fork['ordinal']}", 'position': len(shared),
                           'time': (last.get('response') or {}).get('demo_time') if last else None} if fork else {'checkpoint': None, 'position': len(shared), 'time': None})
        return result

    # -- compensations -------------------------------------------------------------------
    def compensation_propose(self, sid, effect, text, expected=''):
        return {'id': self.rt['compensations'].propose(sid, effect, text, expected)}

    def compensation_approve(self, cid, approver, decision):
        self.rt['compensations'].approve(cid, approver, decision)
        return {'status': self.rt['compensations'].get(cid)['status']}

    def compensation_execute(self, cid):
        return {'text': self.rt['compensations'].execute(cid)}

    def compensation_verify(self, cid, result):
        self.rt['compensations'].verify(cid, result)
        return {'status': self.rt['compensations'].get(cid)['status']}

    # -- demonstration mode --------------------------------------------------------------
    def demo_scenarios(self):
        return {'scenarios': demo.summaries()}

    def demo_play(self, scenario_id):
        return {'id': demo.play(self.rt['sessions'], self.rt['branches'], scenario_id, self.rt.get('compensations'))}
