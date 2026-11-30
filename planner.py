"""Recovery planner: built when a rewind or undo is asked for, from the best available source."""
import hashlib

import classifier
import inference
import templates
import undo
from native_maritime import TOO_LARGE
from outcomes import CONFIRMED, IRREVERSIBLE, REPORTED, UNSUPPORTED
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
    def __init__(self, sessions, adapters, tools=None, patterns=None, ai=None, native=None, trusted=()):
        self.sessions, self.adapters = sessions, adapters
        self.tools = tools or (lambda server: {})
        self.patterns, self.ai = patterns, ai
        self.native, self.trusted = native or {}, tuple(trusted or ())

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
        members, pairs, grown = set(chosen), undo.edges(everything), True
        while grown:
            grown = False
            for e in everything:
                if e['id'] in members or e['status'] in SKIP or e.get('channel') == 'recovery':
                    continue
                mine = set(e.get('resources') or [])
                if any(a in members and b == e['id'] for a, b in pairs) or any(
                        m['seq'] < e['seq'] and mine & set(m.get('resources') or []) for m in everything if m['id'] in members):
                    members.add(e['id'])
                    grown = True
        return sorted((e for e in everything if e['id'] in members), key=lambda e: -e['seq'])

    def plan(self, sid, checkpoint=None, effects=None):
        revision = self.sessions.revision(sid)   # read first: a later event must not make older data look current
        steps, kept, cancel, reasons = [], [], [], []
        for e in self.affected(sid, checkpoint, effects):
            if e['status'] in SKIP or e.get('channel') == 'recovery':
                continue
            if e['status'] == 'held':
                cancel.append(e['id'])
            elif e['status'] in ('pending', 'unknown'):
                reasons.append(f"{e['detail']}: outcome uncertain. Reconcile it first.")
            elif self._kept(e):
                kept.append({'effect': e['id'], 'detail': e['detail'], 'state': IRREVERSIBLE})
            else:
                steps.append(self._step(e, len(steps)))
        plan = {'session': sid, 'checkpoint': checkpoint, 'effects': sorted(effects or []), 'steps': steps, 'kept': kept,
                'cancel': cancel, 'blocked': bool(reasons), 'reasons': reasons,
                'revision': revision}
        plan['receipt'] = hashlib.sha256(encoded(plan).encode()).hexdigest()
        return plan

    def _kept(self, e):
        if e.get('category') in KEPT_CATEGORIES or e['kind'] in ('message', 'payment'):
            return True
        return bool(e.get('probe')) and undo.classify(e) == 'irreversible'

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
            return {**base, 'source': 'native', 'needs_approval': False,
                    'best_outcome': CONFIRMED if undo.tier_of(e) == 'service' else REPORTED,
                    'preconditions': ['Current values still match what was recorded after the action'],
                    'expected_changes': {k: (e.get('before') or {}).get(k) for k in changed}}
        if e.get('undo') and not e.get('probe'):
            return {**base, 'source': 'native', 'needs_approval': False, 'best_outcome': REPORTED,
                    'note': 'Replays the recorded undo steps'}
        tools = self.tools(e['server']) if e.get('server') else {}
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
                                         self.native, None, self.trusted)['category'] != 'read':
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
        except ValueError as error:
            return unsupported(f'{source} recovery rejected: {error}')
        if any(v == TOO_LARGE for v in _leaves([call['args'], rendered_check and rendered_check['args']])):
            return unsupported('The earlier content was too large to keep')
        trusted = source == 'pattern' and not dropped and self.patterns.trusted(found, e.get('server_version'))
        blind = not e.get('before') and not rendered_check   # nothing to detect a conflict with
        note = '; '.join(n for n in (found.get('rationale'), dropped) if n) or None
        return {**base, 'source': source, 'call': call, 'check': rendered_check,
                'template': {'tool': found['tool'], 'args': found['args'], 'check': check},
                'pattern_id': found.get('id') if source == 'pattern' else None, 'note': note,
                # a check alone cannot detect a conflict: unattended only with a recorded before-state
                'needs_approval': not trusted or blind or not e.get('before'), 'best_outcome': CONFIRMED if rendered_check else REPORTED,
                'preconditions': [] if trusted else [f'Approve this step: it was {WHY[source]}']}
