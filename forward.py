"""Roll forward: put back actions a rollback undid, from their recorded after-state, with the same checks as an undo.

Only an action with a probe on a service adapter (the store, Gmail, Calendar, Sheets, Maritime files) can be put back:
Time Machine first reads the service and checks the values are still what the rollback left, writes the recorded
after-values, then reads them back. A step is marked in effect again only when every value matches.
Page-only steps, recorded click recipes and MCP-template steps are left for the agent to do again. Actions that can't be
undone (sent messages, payments) were never undone, so they are never replayed.
"""
import hashlib
import time

import outcomes
import probes
import undo
from branches import Branches
from native_maritime import TOO_LARGE
from sessions import encoded

FOR_AGENT = 'Ask the agent to do this again: Time Machine can only put back changes it can write and read back through the service'


def _state_keys(effect):
    return [k for k, role in sorted((effect.get('changed') or {}).items()) if role == 'state']


def _moved(adapter, effect, current, keys):
    """Values that are neither what the rollback left nor what putting it back would write: someone else changed them."""
    before, after = effect.get('before') or {}, effect.get('after') or {}
    left = adapter.matches(before, current, keys)
    back = {d['key']: d['ok'] for d in adapter.matches(after, current, keys)}
    return [d for d in left if not d['ok'] and not back.get(d['key'])]


class Forward:
    def __init__(self, sessions, adapters, is_demo=lambda sid: False, delay=0.0, title=None, observed=None):
        self.sessions, self.adapters, self.is_demo, self.delay = sessions, adapters, is_demo, delay
        self.observed = observed   # recent reads that putting a value back makes stale
        self.title = title or (lambda effect: effect['detail'])   # short words for a step in reasons

    # -- which actions ------------------------------------------------------------------------------------------------
    def affected(self, sid, checkpoint=None, effects=None):
        """Undone actions to put back, oldest first: those before the checkpoint, the chosen ones, or every undone one.
        An earlier undone action that a chosen one builds on (same state) comes along, so values are put back in order."""
        state = self.sessions.state(sid)
        everything = state['effects']
        undone = [e for e in everything if e['status'] == 'undone']
        if checkpoint:
            if not any(c['id'] == checkpoint for c in state['checkpoints']):
                raise ValueError('Checkpoint does not belong to session')
            position = Branches._positions(state['events']).get(checkpoint, len(everything))
            index = {e['id']: i for i, e in enumerate(everything)}
            chosen = {e['id'] for e in undone if index[e['id']] < position}
        elif effects:
            known = {e['id']: e for e in everything}
            missing = [x for x in effects if x not in known]
            if missing:
                raise ValueError('Action not found in this session')
            if any(known[x]['status'] != 'undone' for x in effects):
                raise ValueError('Only undone actions can be rolled forward')
            chosen = set(effects)
        else:
            chosen = {e['id'] for e in undone}
        if not chosen:
            raise ValueError('Nothing to roll forward: no undone actions up to that point')
        pairs, grown = undo.edges(everything), True
        while grown:
            grown = False
            for earlier, later in pairs:
                if later in chosen and earlier not in chosen and any(e['id'] == earlier for e in undone):
                    chosen.add(earlier)
                    grown = True
        return sorted((e for e in undone if e['id'] in chosen), key=lambda e: e['seq'])

    # -- plan ---------------------------------------------------------------------------------------------------------
    def plan(self, sid, checkpoint=None, effects=None):
        revision = self.sessions.revision(sid)   # read first: a later event must not make older data look current
        demo = self.is_demo(sid)
        steps, reasons, projected = [], [], {}
        number = {x['id']: i + 1 for i, x in enumerate(self.sessions.effects(sid))}
        for e in self.affected(sid, checkpoint, effects):
            name = f"#{number[e['id']]:02d} {self.title(e)}"
            keys, after = _state_keys(e), e.get('after') or {}
            base = {'id': f"{e['id']}:f{len(steps)}", 'effect': e['id'], 'detail': e['detail'], 'order': len(steps),
                    'keys': keys, 'expected': {k: after.get(k) for k in keys}, 'note': None}
            if demo:
                steps.append({**base, 'source': 'demo', 'note': 'Simulated from the recording',
                              'best_outcome': outcomes.CONFIRMED if undo.classify(e) == 'reversible' else outcomes.REPORTED})
                continue
            adapter = self.adapters.get(e.get('source'))
            if (not e.get('probe') or adapter is None or not keys or undo.tier_of(e) != 'service'
                    or undo.classify(e) not in ('reversible', 'conditional') or e.get('inverse') == 'recipe'
                    or not adapter.redoable(e['probe'].get('target'))):
                steps.append({**base, 'source': 'unsupported', 'note': FOR_AGENT, 'best_outcome': outcomes.UNSUPPORTED})
                continue
            if TOO_LARGE in after.values():
                steps.append({**base, 'source': 'unsupported', 'note': 'The content was too large to keep', 'best_outcome': outcomes.UNSUPPORTED})
                continue
            source_key = (e['source'], encoded(e['probe'].get('target')))
            if source_key not in projected:
                try:
                    projected[source_key] = dict(adapter.read(e['probe'].get('target')))
                except Exception as error:   # unreadable means a change since the rollback can't be ruled out
                    reasons.append(f"{name}: could not read {e['source']} ({error}).")
                    projected[source_key] = None
            current = projected[source_key]
            if current is not None:
                drift = _moved(adapter, e, current, keys)
                if drift:
                    now = ', '.join(f"{d['key']} is now {d['actual']}" for d in drift)
                    reasons.append(f"{name}: changed since the rollback ({now}).")
                current.update({k: after.get(k) for k in keys})   # the next step sees what this one will leave
            steps.append({**base, 'source': 'native', 'best_outcome': outcomes.CONFIRMED,
                          'preconditions': ['Current values are still what the rollback left']})
        plan = {'session': sid, 'checkpoint': checkpoint, 'effects': sorted(effects or []), 'steps': steps,
                'blocked': bool(reasons), 'reasons': reasons, 'revision': revision}
        plan['receipt'] = hashlib.sha256(encoded(plan).encode()).hexdigest()
        return plan

    # -- run ----------------------------------------------------------------------------------------------------------
    def run(self, sid, receipt, checkpoint=None, effects=None):
        plan = self.plan(sid, checkpoint, effects)
        if receipt != plan['receipt']:
            raise ValueError('Session changed. Review a fresh roll-forward plan.')
        if plan['blocked']:
            raise ValueError('Roll forward blocked. ' + ' '.join(plan['reasons']))
        runnable = [s for s in plan['steps'] if s['source'] != 'unsupported']
        if not runnable:
            raise ValueError('Nothing here can be put back by Time Machine. ' + FOR_AGENT + '.')
        self.sessions.record(sid, 'forward_started', {'total': len(runnable), 'checkpoint': checkpoint})
        results, held, failed = [], [], {}
        parents = {}
        for earlier, later in undo.edges(self.sessions.effects(sid)):
            parents.setdefault(later, set()).add(earlier)
        details = {s['effect']: s['detail'] for s in plan['steps']}
        for step in plan['steps']:
            blocker = next((failed[p] for p in parents.get(step['effect'], ()) if p in failed), None)
            if blocker:   # it builds on something that was not put back: putting it back alone would be inconsistent
                failed[step['effect']] = blocker
                held.append({'step': step['id'], 'effect': step['effect'], 'detail': step['detail'], 'by': blocker,
                             'reason': f"Not put back: it builds on {details.get(blocker, 'an earlier action')}, which was not"})
                continue
            if step['source'] == 'unsupported':
                results.append({'step': step['id'], 'effect': step['effect'], 'detail': step['detail'], 'state': outcomes.UNSUPPORTED,
                                'evidence': step['note']})
                continue
            began = time.monotonic()
            self.sessions.record(sid, 'forward_step', {'step': step['id'], 'effect': step['effect'], 'state': 'running', 'seconds': 0})
            if self.delay and step['source'] == 'demo':   # a recorded demo shows its progress at a readable pace
                time.sleep(self.delay)
            try:
                state, evidence = self._simulate(sid, step) if step['source'] == 'demo' else self._redo(sid, step)
            except Exception as error:   # a bug or an outage must end the run honestly, never leave it "running"
                self.sessions.record(sid, 'forward_error', {'id': step['effect'], 'error': str(error)})
                state, evidence = outcomes.UNCERTAIN, 'Time Machine hit an error while putting this back; check the app'
            self.sessions.record(sid, 'forward_step', {'step': step['id'], 'effect': step['effect'], 'state': state,
                                                       'seconds': round(time.monotonic() - began, 2)})
            results.append({'step': step['id'], 'effect': step['effect'], 'detail': step['detail'], 'state': state, 'evidence': evidence})
            if state not in outcomes.RESTORED:
                failed[step['effect']] = step['effect']   # later steps that build on it are held; independent ones go on
        done = {r['step'] for r in results} | {h['step'] for h in held}
        remaining = [s['id'] for s in plan['steps'] if s['id'] not in done]
        states = [r['state'] for r in results if r['state'] != outcomes.UNSUPPORTED]
        out = {'steps': results, 'held_back': held, 'remaining': remaining,
               'state': outcomes.run_state(states, len(remaining) + len(held)),
               'checkpoint': checkpoint, 'demo': any(s['source'] == 'demo' for s in plan['steps'])}
        self.sessions.record(sid, 'forward_run', {'state': out['state'], 'steps': [[r['step'], r['state']] for r in results],
                                                  'held_back': [h['step'] for h in held], 'remaining': remaining})
        return out

    def _effect(self, sid, eid):
        return next(e for e in self.sessions.effects(sid) if e['id'] == eid)

    def _redo(self, sid, step):
        e = self._effect(sid, step['effect'])
        if e['status'] != 'undone':
            return outcomes.CONFLICT, 'This action is no longer undone; nothing was touched'
        adapter, source, target = self.adapters[e['source']], e['source'], e['probe'].get('target')
        before, after, keys = e.get('before') or {}, e.get('after') or {}, _state_keys(e)
        tier = undo.tier_of(e)
        try:
            current = adapter.read(target)
        except Exception as error:
            self.sessions.verify(sid, e['id'], source, tier, 'not_checked', [])
            return outcomes.UNCERTAIN, f'Could not read {probes.label(source)}: {error}'
        if _moved(adapter, e, current, keys):
            self.sessions.verify(sid, e['id'], source, tier, 'drift', adapter.matches(before, current, keys))
            return outcomes.CONFLICT, 'Changed since the rollback; nothing was touched'
        if self.observed and e.get('server'):   # this write bypasses the Gate: retire what was seen there
            self.observed.touch(e['server'], e.get('resources') or [])
        try:
            adapter.restore(target, {k: after.get(k) for k in keys}, current)
        except Exception as error:
            self.sessions.record(sid, 'forward_failed', {'id': e['id'], 'error': str(error)})
            return outcomes.FAILED, f'The app refused: {error}'
        try:
            actual = adapter.read(target)
        except Exception as error:
            self.sessions.verify(sid, e['id'], source, tier, 'not_checked', [])
            return outcomes.UNCERTAIN, f'Could not read the result: {error}'
        # derived values (totals) are compared too, unless another action still in effect moved them later
        others = [x for x in self.sessions.effects(sid) if x['seq'] > e['seq'] and x['status'] == 'completed']
        contested = {k for x in others for k in (x.get('changed') or {})}
        derived = [k for k, role in sorted((e.get('changed') or {}).items()) if role == 'derived' and k not in contested]
        detail = adapter.matches(after, actual, keys + derived)
        if all(d['ok'] for d in detail):
            self.sessions.verify(sid, e['id'], source, tier, 'match', detail)
            evidence = probes.evidence(source, detail)
            self.sessions.mark_redone(sid, e['id'], evidence)
            return outcomes.CONFIRMED, evidence
        self.sessions.verify(sid, e['id'], source, tier, 'mismatch', detail)
        return outcomes.FAILED, 'The app shows different values after putting it back'

    def _simulate(self, sid, step):
        e = self._effect(sid, step['effect'])
        after = e.get('after') or {}
        keys = [k for k in sorted(e.get('changed') or {}) if k in after]
        detail = [{'key': k, 'expected': after.get(k), 'actual': after.get(k), 'ok': True} for k in keys]
        tier = probes.tier(e.get('source'))
        self.sessions.verify(sid, e['id'], e.get('source'), tier, 'match', detail)
        evidence = probes.evidence(e.get('source'), detail) if detail else 'Simulated from the recording'
        self.sessions.mark_redone(sid, e['id'], evidence)
        return (outcomes.CONFIRMED if undo.classify(e) == 'reversible' else outcomes.REPORTED), evidence
