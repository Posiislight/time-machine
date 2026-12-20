"""Selective undo: classify effects, find what depends on them, and reverse them with checks.

Every reversal re-reads the outside system first (drift), applies the inverse, then re-reads and
compares with the recorded before-state. Only a full match marks an effect undone.
"""
import hashlib
import json

from outcomes import PARTIAL
from probes import evidence, tier
from sessions import encoded

LEGACY = 'Ran the recorded undo steps on the computer.'
KEPT = ('irreversible', 'unobserved')   # never undone or replayed; kept in the ledger and disclosed


def tier_of(effect):
    if effect.get('source'):
        return tier(effect['source'])
    return 'manual' if effect['status'] in ('completed', 'not_completed', 'undone') else 'none'


def _inverse(effect):
    # rows recorded before inverses existed carry only an undo recipe
    return effect.get('inverse') or ('recipe' if effect.get('undo') else None)


def classify(effect):
    inverse, tier = _inverse(effect), tier_of(effect)
    if effect['status'] in ('pending', 'unknown', 'held'):
        return 'unresolved'
    if effect['status'] in ('not_completed', 'awaiting_approval'):
        return 'not-run'   # it never ran, so there is nothing that could or could not be undone
    if effect['kind'] in ('message', 'payment'):
        return 'irreversible'
    if effect.get('category') == 'read' and effect['status'] == 'completed':
        return 'read-only'   # a call classified as a read changed nothing there is to put back
    if (effect['status'] == 'completed' and effect.get('category') in ('unknown', 'update') and not effect.get('probe')
            and not inverse):
        return 'unobserved'   # nothing watched it: whether it changed anything is not known, so it is kept, not "irreversible"
    if effect.get('probe') and not effect.get('changed'):
        return 'read-only'
    if effect.get('probe') and not _keys(effect, 'state') and _keys(effect, 'append_only'):
        return 'irreversible'   # only appended entries, which no service can take back
    if inverse == 'restore' and tier == 'service':
        return 'reversible'
    if inverse in ('restore_conditional', 'recipe') or (tier == 'page' and inverse):
        return 'conditional'
    return 'irreversible'


def _keys(effect, *roles):
    return [k for k, role in sorted((effect.get('changed') or {}).items()) if role in roles]


def _id_like(name):
    name = str(name)
    return name.lower() == 'id' or name.lower().endswith('_id') or name.endswith('Id') or name.endswith('ID')


PLACES = ('computer_id', 'computerId')   # say where a call ran, not which object it worked on


def identifiers(value, depth=0):
    """Identifier values in a tool's arguments or response: under id-like keys, specific enough to mean one object.

    Short numbers and flags (1, true, "ok") say nothing about which object a call touched, so they never link calls."""
    out = set()
    if depth > 3:
        return out
    items = value.items() if isinstance(value, dict) else enumerate(value) if isinstance(value, list) else ()
    for k, v in items:
        if isinstance(v, (dict, list)):
            out |= identifiers(v, depth + 1)
        elif _id_like(k) and k not in PLACES and not isinstance(v, bool) and isinstance(v, (str, int)) and len(str(v)) >= 3:
            out.add(str(v))
    return out


def _linked(earlier, later):
    """later names an object that earlier created, returned or worked on (for tools no probe watches)."""
    if earlier.get('server') and later.get('server') and earlier['server'] != later['server']:
        return False
    a, b = (((e.get('probe') or {}).get('target') or {}).get('prefix') for e in (earlier, later))
    if a and (a == b or later.get('category') in ('send', 'publish')):
        return False   # what the earlier action changed is known field by field, so a shared name alone links nothing
    used = identifiers(later.get('args_redacted') or {})
    return bool(used) and bool(used & (identifiers(earlier.get('response') or {}) | identifiers(earlier.get('args_redacted') or {})))


def _same_state(earlier, later):
    """Both moved the same recorded value, or later made something inside a folder earlier made. Two computers never share files."""
    a, b = (((e.get('probe') or {}).get('target') or {}).get('identity') for e in (earlier, later))
    if a and b and a != b:
        return False
    mine, theirs = set(_keys(earlier, 'state')), set(_keys(later, 'state'))
    if mine & theirs:
        return True
    made = tuple(k + '/' for k in mine if k.startswith('file:/') and (earlier.get('before') or {}).get(k) is None)
    return bool(made) and any(k.startswith(made) for k in theirs)


def edges(effects):
    """(earlier, later) pairs where later builds on earlier: the same state key, a declared dependency, or an identifier
    that earlier created or touched and later uses. Reads and recovery calls never carry a dependency."""
    live = sorted((e for e in effects if e['status'] not in ('not_completed', 'awaiting_approval', 'held')
                   and e.get('channel') != 'recovery' and classify(e) != 'read-only'), key=lambda e: e['seq'])
    out = []
    for i, later in enumerate(live):
        declared = later.get('depends_on') or []
        out += [(earlier['id'], later['id']) for earlier in live[:i]
                if _same_state(earlier, later) or earlier['operation_key'] in declared or _linked(earlier, later)]
    return out


def closure(effects, target_id):
    members, pairs = {target_id}, edges(effects)
    grown = True
    while grown:
        grown = False
        for earlier, later in pairs:
            if earlier in members and later not in members:
                members.add(later)
                grown = True
    return sorted((e for e in effects if e['id'] in members), key=lambda e: -e['seq'])


class Undo:
    def __init__(self, sessions, adapters, run_recipe, observed=None):
        self.sessions, self.adapters, self.run_recipe = sessions, adapters, run_recipe
        self.observed = observed   # recent reads that a restore makes stale

    def _adapter(self, effect):
        adapter = self.adapters.get(effect['source'])
        if adapter is None:
            raise ValueError('No probe adapter for ' + effect['source'])
        return adapter

    def _drift(self, adapter, effect, current):
        if hasattr(adapter, 'drift'):
            return adapter.drift(effect['probe'].get('target'), effect.get('after') or {}, current, _keys(effect, 'state'))
        return adapter.matches(effect.get('after') or {}, current, _keys(effect, 'state'))

    def preview(self, sid, eid):
        state = self.sessions.state(sid)
        target = next((e for e in state['effects'] if e['id'] == eid), None)
        if not target:
            raise ValueError('Action not found in this session')
        if target['status'] == 'undone':
            raise ValueError('This action is already undone')
        if target['status'] in ('not_completed', 'awaiting_approval'):
            raise ValueError('This action never happened')
        reasons = {'read-only': ['Nothing to undo'], 'irreversible': ["This action can't be undone"],
                   'unobserved': ['Nothing observed what this action changed, so it cannot be undone']}.get(classify(target), [])
        rows, order, kept = [], [], []
        for e in closure(state['effects'], eid):
            cls, current, drift = classify(e), None, []
            if cls == 'unresolved':
                reasons.append(f"{e['detail']}: outcome uncertain. Reconcile it first.")
            if e.get('probe') and e['status'] == 'completed':
                adapter = self._adapter(e)
                try:
                    # a preview must not touch the outside world: an adapter whose read reloads a page offers peek()
                    snapshot = getattr(adapter, 'peek', adapter.read)(e['probe'].get('target'))
                except Exception as error:   # unreadable means drift can't be ruled out
                    reasons.append(f"{e['detail']}: could not read {e['source']} ({error})")
                else:   # only keys this undo touches, so unrelated activity keeps the receipt valid
                    current = {k: snapshot[k] for k in _keys(e, 'state', 'derived') if k in snapshot}
                    try:
                        drift = [d for d in self._drift(adapter, e, current) if not d['ok']]
                    except ValueError as error:
                        reasons.append(f"{e['detail']}: {error}")
                if drift:
                    reasons.append(f"{e['detail']}: changed since it was recorded")
            if e['status'] != 'undone' and cls in ('reversible', 'conditional'):
                order.append(e['id'])
            elif cls in KEPT:
                kept.append(e['id'])
            rows.append({'id': e['id'], 'seq': e['seq'], 'detail': e['detail'], 'kind': e['kind'], 'status': e['status'],
                         'class': cls, 'tier': tier_of(e), 'source': e.get('source'), 'changed': e.get('changed'),
                         'before': e.get('before'), 'after': e.get('after'), 'current': current, 'drift': drift})
        plan = {'session': sid, 'target': eid, 'effects': rows, 'order': order, 'kept': kept,
                'blocked': bool(reasons), 'reasons': reasons, 'revision': state['events'][-1]['seq']}
        plan['receipt'] = hashlib.sha256(encoded(plan).encode()).hexdigest()
        return plan

    def run(self, sid, eid, receipt, acknowledge):
        plan = self.preview(sid, eid)
        if receipt != plan['receipt']:
            raise ValueError('Session changed. Review a fresh undo preview.')
        if plan['blocked']:
            raise ValueError('Undo blocked. ' + ' '.join(plan['reasons']))
        if acknowledge is not True:
            raise ValueError('Review and acknowledge undo consequences first')
        for k in plan['kept']:
            self.sessions.record(sid, 'kept', {'id': k})
        lineage, members = self.sessions.state(sid)['effects'], {r['id'] for r in plan['effects']}
        effects = {e['id']: e for e in lineage}
        return self._walk(sid, [effects[i] for i in plan['order']], plan['kept'], [e for e in lineage if e['id'] not in members])

    def run_all(self, sid, effects):
        """Rewind's walk: every reversible or conditional completed effect, newest first; never raises on a stop."""
        newest = sorted(effects, key=lambda e: -e['seq'])
        todo = [e for e in newest if e['status'] == 'completed' and classify(e) in ('reversible', 'conditional')]
        members = {e['id'] for e in effects}
        others = [e for e in self.sessions.state(sid)['effects'] if e['id'] not in members]
        return self._walk(sid, todo, [e['id'] for e in newest if classify(e) in KEPT], others)

    def reverse_one(self, sid, effect):
        """Reverse a single effect with the usual drift check and verification; the executor's native tier."""
        others = [e for e in self.sessions.state(sid)['effects'] if e['id'] != effect['id']]
        result = {'undone': [], 'kept': [], 'verifications': [], 'stopped': None}
        try:
            return self._reverse(sid, effect, result, others)
        except Exception as error:
            if getattr(error, 'undo_apply_failed', False):   # the inverse itself failed; _apply recorded undo_failed
                return 'failed'
            self.sessions.record(sid, 'undo_error', {'id': effect['id'], 'error': str(error)})
            return 'error'

    def _walk(self, sid, todo, kept, others):
        """others: lineage effects outside the undo set, whose later changes to derived keys stay in place."""
        result = {'undone': [], 'kept': kept, 'verifications': [], 'stopped': None}
        for e in todo:
            reason = self._reverse(sid, e, result, others)
            if reason:
                result['stopped'] = {'effect': e['id'], 'reason': reason}
                break
        return result

    def _touch(self, e):
        """A restore is about to write outside the Gate: observations of that server stop being reusable."""
        if self.observed and e.get('server'):
            self.observed.touch(e['server'], e.get('resources') or [])

    def _follow(self, sid, e, adapter, moved):
        prefix = e['probe']['target'].get('prefix')
        self.sessions.record(sid, 'recreated', {'id': e['id'], **moved['renamed']})
        for other in self.sessions.effects(sid):
            target = (other.get('probe') or {}).get('target') or {}
            if target.get('prefix') == prefix and other.get('source') == e['source']:
                self.sessions.annotate(sid, other['id'], probe={**other['probe'], 'target': adapter.retarget(target, moved['renamed'])})

    def _apply(self, sid, e, step):
        try:
            return step()
        except Exception as error:
            self.sessions.record(sid, 'undo_failed', {'id': e['id'], 'error': str(error)})
            try:
                error.undo_apply_failed = True
            except Exception:
                pass
            raise

    def _reverse(self, sid, e, result, others):
        def verify(source, tier, outcome, detail):
            result['verifications'].append(self.sessions.verify(sid, e['id'], source, tier, outcome, detail))
        if not e.get('probe'):   # legacy recipe: nothing to read, so nothing is checked
            self._touch(e)
            self._apply(sid, e, lambda: self.run_recipe(json.loads(e['undo'])))
            self.sessions.mark_undone(sid, e['id'], LEGACY)
            verify(None, 'none', 'not_checked', [])
            result['undone'].append(e['id'])
            return None
        adapter, source, tier, target = self._adapter(e), e['source'], tier_of(e), e['probe'].get('target')
        before = e.get('before') or {}

        def failed(error, reason='read_failed'):
            verify(source, tier, 'not_checked', [])
            self.sessions.record(sid, 'undo_failed', {'id': e['id'], 'error': str(error)})
            return reason
        try:
            current = adapter.read(target)
        except Exception as error:
            return failed(error)
        try:
            drift = self._drift(adapter, e, current)
        except ValueError as error:   # nothing left to compare with
            return failed(error)
        if not all(d['ok'] for d in drift):
            back = adapter.already(target, before, current, _keys(e, 'state')) if hasattr(adapter, 'already') else None
            if back:   # nothing was written: the site had not kept the change
                verify(source, tier, 'match', back)
                self.sessions.mark_undone(sid, e['id'], f'The site had not kept this change: opened again, the page shows the earlier values ({len(back)} of {len(back)})')
                result['undone'].append(e['id'])
                return None
            verify(source, tier, 'drift', drift)
            self.sessions.record(sid, 'undo_drift', {'id': e['id'], 'keys': [d['key'] for d in drift if not d['ok']]})
            return 'drift'
        self._touch(e)
        if _inverse(e) == 'recipe':
            self._apply(sid, e, lambda: self.run_recipe(json.loads(e['undo'])))
        else:   # None marks a key that did not exist before
            moved = self._apply(sid, e, lambda: adapter.restore(target, {k: before.get(k) for k in _keys(e, 'state')}, current))
            if isinstance(moved, dict) and moved.get('renamed'):   # recreated under a new id: earlier actions on it follow it there
                target = moved['target']
                self._follow(sid, e, adapter, moved)
        try:
            actual = adapter.read(target)
        except Exception as error:   # the restore ran; only its result is unknown
            return failed(error, 'result_unread')
        # skip derived keys a later action outside the undo set also moved: they can't return to their old value
        contested = {k for x in others if x['seq'] > e['seq'] for k in (x.get('changed') or {})}
        compared = (adapter.compared(target, e.get('changed') or {}) if hasattr(adapter, 'compared')
                    else _keys(e, 'state') + [k for k in _keys(e, 'derived') if k not in contested])
        detail = adapter.matches(before, actual, compared)
        if not detail:   # zero keys compared proves nothing
            verify(source, tier, 'not_checked', [])
            return None
        if all(d['ok'] for d in detail):
            verify(source, tier, 'match', detail)
            left = adapter.left_over(target, before, e.get('changed') or {}, current, actual) if hasattr(adapter, 'left_over') else []
            if left:
                self.sessions.annotate(sid, e['id'], outcome=PARTIAL)
            self.sessions.mark_undone(sid, e['id'], '; '.join([evidence(source, detail)] + left))
            result['undone'].append(e['id'])
            return None
        verify(source, tier, 'mismatch', detail)
        self.sessions.record(sid, 'undo_mismatch', {'id': e['id'], 'keys': [d['key'] for d in detail if not d['ok']]})
        return 'mismatch'
