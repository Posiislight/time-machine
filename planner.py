"""Recovery planner: built when a rewind or undo is asked for, from the best available source."""
import hashlib

import classifier
import inference
import policy
import shell_probe
import templates
import tool_probe
import undo
from native_maritime import TOO_LARGE
from outcomes import CONFIRMED, IRREVERSIBLE, PARTIAL, REPORTED, UNSUPPORTED
from sessions import encoded

def _leaves(value):
    if isinstance(value, dict):
        for v in value.values():
            yield from _leaves(v)
    elif isinstance(value, (list, tuple)):
        for v in value:
            yield from _leaves(v)
    else:
        yield value


SKIP = ('not_completed', 'undone', 'awaiting_approval')
KEPT_CATEGORIES = ('send', 'financial', 'machine')
WHY = {'pattern': 'saved from an earlier approved recovery', 'inferred': 'inferred from the tool list',
       'ai': 'proposed by an AI model'}


class Planner:
    def __init__(self, sessions, adapters, tools=None, patterns=None, ai=None, native=None, trusted=(), objects=None):
        self.sessions, self.adapters = sessions, adapters
        self.tools = tools or (lambda server: {})
        self.patterns, self.ai = patterns, ai
        self.native, self.trusted, self.objects = native or {}, tuple(trusted or ()), objects

    @staticmethod
    def _parents(everything, side_effects=True):
        """effect id -> the earlier effects it builds on: probe state keys, declared or identifier links, shared resources.
        side_effects=False leaves out an action's own appended side effect (Recorder.settle splits it into a child row):
        it belongs in the same undo so it is disclosed, but it consumed nothing, so it never holds its parent back."""
        parents, by_id = {}, {e['id']: e for e in everything}
        for earlier, later in undo.edges(everything):
            if not side_effects and by_id[later]['operation_key'] == by_id[earlier]['operation_key'] + ':appended':
                continue
            parents.setdefault(later, set()).add(earlier)
        live = [e for e in everything if e['status'] not in SKIP and e.get('channel') != 'recovery' and undo.classify(e) != 'read-only']
        for later in live:
            mine = set(later.get('resources') or [])
            for earlier in live:
                if earlier['seq'] < later['seq'] and mine & set(earlier.get('resources') or []):
                    parents.setdefault(later['id'], set()).add(earlier['id'])
        return parents

    def affected(self, sid, checkpoint=None, effects=None):
        everything = self.sessions.effects(sid)
        if checkpoint:
            chosen = {e['id'] for e in self.sessions.effects_since(sid, checkpoint)}
        elif effects:
            chosen = set(effects)
        else:
            raise ValueError('Choose a checkpoint or actions to undo')
        if not chosen <= {e['id'] for e in everything}:
            raise ValueError('Action not found in this session')
        members, parents, grown = set(chosen), self._parents(everything), True
        while grown:
            grown = False
            for e in everything:
                if e['id'] in members or e['status'] in SKIP or e.get('channel') == 'recovery':
                    continue
                if parents.get(e['id'], set()) & members:
                    members.add(e['id'])
                    grown = True
        return sorted((e for e in everything if e['id'] in members), key=lambda e: -e['seq'])

    def plan(self, sid, checkpoint=None, effects=None):
        revision = self.sessions.revision(sid)   # read first: a later event must not make older data look current
        steps, kept, cancel, reasons, skipped = [], [], [], [], []
        affected = self.affected(sid, checkpoint, effects)
        members = {e['id'] for e in affected}
        parents = {k: sorted(v & members) for k, v in self._parents(self.sessions.effects(sid), side_effects=False).items()}
        gone = self._made_and_deleted(affected)
        for e in affected:
            if e['status'] in SKIP or e.get('channel') == 'recovery':
                continue
            if e['id'] in gone:
                skipped.append({'effect': e['id'], 'detail': e['detail'], 'reason': 'Created and deleted along the way: nothing is left to undo'})
                continue
            if e['status'] == 'held':
                cancel.append(e['id'])
            elif e['status'] in ('pending', 'unknown'):
                reasons.append(f"{e['detail']}: outcome uncertain. Reconcile it first.")
            elif undo.classify(e) == 'read-only':   # changed nothing: there is nothing to reverse and nothing to block
                skipped.append({'effect': e['id'], 'detail': e['detail'], 'reason': 'Read-only: nothing to undo'})
            elif self._kept(e):
                kept.append({'effect': e['id'], 'detail': e['detail'], 'state': IRREVERSIBLE, 'depends_on': parents.get(e['id'], [])})
            else:
                steps.append({**self._step(e, len(steps)), 'depends_on': parents.get(e['id'], []), 'held_back_by': None})
        self._hold_back(steps, kept)
        plan = {'session': sid, 'checkpoint': checkpoint, 'effects': sorted(effects or []), 'steps': steps, 'kept': kept,
                'skipped': skipped, 'cancel': cancel, 'blocked': bool(reasons), 'reasons': reasons,
                'revision': revision}
        plan['receipt'] = hashlib.sha256(encoded(plan).encode()).hexdigest()
        return plan

    @staticmethod
    def _made_and_deleted(affected):
        """Everything done to an object that the same set of actions both created and deleted. Undoing any of it would only
        bring back something that was not there at the start."""
        out = set()
        for d in affected:
            target = (d.get('probe') or {}).get('target') or {}
            if d['status'] != 'completed' or target.get('kind') != 'delete':
                continue
            ids = {str(v) for v in target['read']['args'].values()}
            makers = [c for c in affected if c['seq'] < d['seq'] and c['status'] == 'completed' and c.get('server') == d.get('server')
                      and (tool_probe.split(c.get('tool')) or ((), None, ()))[1] in tool_probe.MAKERS
                      and ids <= undo.identifiers(c.get('response') or {}) and not ids & undo.identifiers(c.get('args_redacted') or {})]
            if makers:
                out |= {d['id'], makers[-1]['id']} | {e['id'] for e in affected if makers[-1]['seq'] < e['seq'] < d['seq'] and
                                                     ((e.get('probe') or {}).get('target') or {}).get('prefix') == target['prefix']}
        return out

    @staticmethod
    def _hold_back(steps, kept):
        """A step whose later dependent stays in effect (kept as irreversible, or with no way to reverse it) is left in
        place too: undoing what that dependent built on or consumed would leave the world inconsistent. Independent
        steps are unaffected."""
        detail = {k['effect']: k['detail'] for k in kept}
        detail.update({s['effect']: s['detail'] for s in steps})
        parents = {k['effect']: set(k.get('depends_on') or []) for k in kept}
        parents.update({s['effect']: set(s.get('depends_on') or []) for s in steps})
        stays = [k['effect'] for k in kept] + [s['effect'] for s in steps if s['source'] == 'unsupported']
        because = {}
        while stays:
            child = stays.pop()
            for parent in parents.get(child, ()):
                if parent not in because:
                    because[parent] = because.get(child, child)
                    stays.append(parent)
        for i, s in enumerate(steps):
            if s['effect'] in because and s['source'] != 'unsupported':
                by = because[s['effect']]
                steps[i] = {**s, 'source': 'held_back', 'needs_approval': False, 'best_outcome': UNSUPPORTED, 'call': None,
                            'check': None, 'held_back_by': by,
                            'note': f"Left in place: {detail.get(by, 'a later action')} depends on it and stays in effect"}

    def _kept(self, e):
        if e.get('source') == shell_probe.SOURCE and undo.classify(e) == 'reversible':   # the files a command changed can be put back
            return False
        if e.get('category') in KEPT_CATEGORIES or e['kind'] in ('message', 'payment'):
            return True
        return bool(e.get('probe')) and not tool_probe.is_app(e) and undo.classify(e) == 'irreversible'

    def _step(self, e, order):
        changed = sorted(e.get('changed') or {})
        base = {'id': f"{e['id']}:{order}", 'effect': e['id'], 'detail': e['detail'], 'order': order,
                'target_resources': e.get('resources') or [], 'required_before': changed, 'call': None, 'check': None,
                'template': None, 'pattern_id': None, 'note': None, 'preconditions': [], 'expected_changes': {},
                'irreversible_notes': ['People may already have seen it'] if e.get('category') == 'publish' else []}

        def unsupported(note):
            return {**base, 'source': 'unsupported', 'needs_approval': False, 'best_outcome': UNSUPPORTED, 'note': note}

        if e.get('probe') and e.get('source') in self.adapters and undo.classify(e) in ('reversible', 'conditional'):
            if TOO_LARGE in (e.get('before') or {}).values():
                return unsupported('The earlier content was too large to keep')
            if tool_probe.is_app(e):
                return {**base, **self._app_step(e, changed)}
            if e.get('source') == shell_probe.SOURCE:
                left = shell_probe.leaves_behind(e['probe']['target'])
                base.update(note='; '.join(left) or None)
            else:
                left = []
            return {**base, 'source': 'native', 'needs_approval': False,
                    'best_outcome': PARTIAL if left else CONFIRMED if undo.tier_of(e) == 'service' else REPORTED,
                    'preconditions': ['Current values still match what was recorded after the action'],
                    'expected_changes': {k: (e.get('before') or {}).get(k) for k in changed}}
        if e.get('undo') and not e.get('probe'):
            return {**base, 'source': 'native', 'needs_approval': False, 'best_outcome': REPORTED,
                    'note': 'Replays the recorded undo steps'}
        tools = self.tools(e['server']) if e.get('server') else {}
        watched, e = e['probe']['target']['read'] if tool_probe.is_app(e) else None, tool_probe.plain(e)
        found, source, note = None, None, None
        if self.patterns and e.get('server'):
            p = self.patterns.lookup(e['server'], e['tool'], e.get('server_version'))
            if p:
                found, source = p, 'pattern'
        if not found and tools:
            found, source = inference.infer(e, tools), 'inferred'
        if not found and self.ai and tools:
            try:
                found, source = self.ai.propose(e, tools), 'ai'
            except Exception as error:   # an unreachable model is a missing source, never a failed rewind
                note = f'AI planner unavailable: {error}'
        if not found:
            return unsupported(note or 'No way to reverse this action was found; a person may need to undo it in the app')
        check = found.get('check')
        for named in (found['tool'], check and check['tool']):
            if named and named not in tools:
                return unsupported(f'{source} recovery rejected: the tool {named} is not offered by this server')
        dropped = None
        if check and classifier.classify(e['server'], check['tool'], check['args'], tools.get(check['tool']),
                                         self.native, None, self.trusted)['category'] != 'read' \
                and not (self.objects and self.objects.safe_read(e['server'], check['tool'])):
            # the check runs outside the Gate, so it must be a known read; otherwise the step goes unverified
            check, dropped = None, f"verification step dropped: {found['check']['tool']} is not a known read"
        problems = templates.validate(found['args'], (tools.get(found['tool']) or {}).get('inputSchema'))
        if check:
            problems += templates.validate(check['args'], (tools.get(check['tool']) or {}).get('inputSchema'))
        try:
            if problems:
                raise ValueError('; '.join(problems))
            ctx = templates.context(e)
            call = {'server': e['server'], 'tool': found['tool'], 'args': templates.render(found['args'], ctx)}
            rendered_check = {'server': e['server'], 'tool': check['tool'], 'args': templates.render(check['args'], ctx)} if check else None
            if watched:   # the object was watched all along: check the reversal with the same read
                rendered_check, dropped = {'server': e['server'], **watched}, None
        except ValueError as error:
            return unsupported(f'{source} recovery rejected: {error}')
        if any(v == TOO_LARGE for v in _leaves([call['args'], rendered_check and rendered_check['args']])):
            return unsupported('The earlier content was too large to keep')
        refused = self._consequential(e, found, call, tools, bool(watched))
        if refused:
            return unsupported(f'{source} recovery rejected: {refused}')
        trusted = source == 'pattern' and not dropped and self.patterns.trusted(found, e.get('server_version'))
        blind = not e.get('before') and not rendered_check   # nothing to detect a conflict with
        note = '; '.join(n for n in (found.get('rationale'), dropped) if n) or None
        return {**base, 'source': source, 'call': call, 'check': rendered_check,
                'template': {'tool': found['tool'], 'args': found['args'], 'check': check},
                'pattern_id': found.get('id') if source == 'pattern' else None, 'note': note,
                # a check alone cannot detect a conflict: unattended only with a recorded before-state
                'needs_approval': not trusted or blind or not e.get('before'), 'best_outcome': CONFIRMED if rendered_check else REPORTED,
                'preconditions': ([] if trusted else [f'Approve this step: it was {WHY[source]}'])
                + ([f"Reads {rendered_check['tool']} first and stops if it no longer shows what the action left"] if rendered_check
                   else ['Current state not read before this step'])}

    def _app_step(self, e, changed):
        """An undo through a connected app's own tools, worked out and stored when the action ran."""
        target, before = e['probe']['target'], e.get('before') or {}
        write, notes = target['write'], []
        roles = e.get('changed') or {}
        if write.get('recreates'):
            notes.append('It will be recreated with a new id; its comments, history and links will not come back')
        if target.get('hidden'):
            notes.append('The app does not show what these did, so they stay: ' + ', '.join(target['hidden']))
        shown = [k for k in changed if roles.get(k) == 'state']
        return {'source': 'native', 'call': {'server': e['server'], 'tool': write['tool'], 'args': write['args']},
                'needs_approval': bool(target.get('guessed')), 'best_outcome': PARTIAL if notes else CONFIRMED, 'note': '; '.join(notes) or None,
                'required_before': shown, 'expected_changes': {k: before.get(k) for k in shown},
                'preconditions': ['Current values still match what was recorded after the action']
                + (["Approve this step: the undo was worked out from the app's tool list"] if target.get('guessed') else [])}

    def _consequential(self, e, found, call, tools, watched=False):
        """Why a proposed reversal must not run (it would repeat the original or reach the outside world), or None."""
        category = classifier.classify(call['server'], call['tool'], call['args'], tools.get(call['tool']), self.native,
                                       None, self.trusted)['category']
        if category in policy.RECOVERY_REFUSED:
            return f"{call['tool']} would itself send, publish or move money"
        if call['tool'] == e.get('tool'):
            restores = any(isinstance(v, str) and v.startswith('{{before.') for v in _leaves(found['args']))
            same = call['args'] == (e.get('args_redacted') or {})
            if same or not (restores or watched):   # watched: different arguments, and the object is read back afterwards
                return f"calling {call['tool']} again would repeat the original action rather than reverse it"
        return None
