"""Scripted demo scenarios. Recovery plane: plays hand-written fixtures into ordinary sessions; no network, no Maritime.

These are not recordings of a real agent. Every check they store is simulated, so it is stored with tier 'simulated' and
evidence that says so, and the dashboard never presents it as a read from a real service."""
import hashlib
import json
import time
from pathlib import Path

import outcomes
import probes
import undo
from sessions import encoded

FILE = Path(__file__).resolve().parent / 'demo' / 'scenarios.json'
SUMMARY = ('id', 'title', 'subtitle', 'steps', 'reversibility', 'minutes', 'timeline')
TIER = 'simulated'


def simulated_evidence(source, detail):
    ok = sum(1 for d in detail if d['ok'])
    name = probes.SOURCE_LABEL.get(source, source) if source else 'the app'
    return f'Simulated: {ok} of {len(detail)} values match the script ({name} was not contacted)'


def honest_text(text):
    """Evidence wording written by older builds ('Confirmed by …', 'Shown on the page …') rewritten for a simulated session."""
    text = str(text or '')
    if not text or text.startswith('Simulated'):
        return text or 'Simulated from the script'
    for prefix in ('Confirmed by ', 'Shown on the page'):
        if text.startswith(prefix):
            head, _, rest = text.partition(':')
            name = head[len('Confirmed by '):] if prefix == 'Confirmed by ' else 'the page'
            return f'Simulated:{rest} ({name} was not contacted)'
    return 'Simulated: ' + text


def honest(record):
    """A verification row from a simulated session, labelled as simulated whatever tier an older build stored."""
    return {**record, 'tier': TIER, 'simulated': True}


def load():
    return json.loads(FILE.read_text(encoding='utf-8'))


# Replaced by the flash-sale lab (#/lab). Still loadable by id, so existing sessions and tests keep working.
HIDDEN = {'shopping'}


def summaries():
    return [{k: s[k] for k in SUMMARY} for s in load() if s['id'] not in HIDDEN]


def play(sessions, branches, scenario_id, compensations=None):
    scenario = next((s for s in load() if s['id'] == scenario_id), None)
    if not scenario:
        raise ValueError('Demo scenario not found')
    sid = sessions.create('[Simulated] ' + scenario['title'], {'agent': {'recovery': 'logical', 'state': {'demo': True}}})
    marks = scenario['checkpoints']

    def checkpoints_after(count):
        for mark in marks:
            if mark['after'] == count:
                sessions.checkpoint(sid, mark['label'])

    ids = []
    for i, e in enumerate(scenario['effects']):
        checkpoints_after(i)
        source = e.get('source')
        meta = {'category': e['category'], 'channel': 'demo', 'server': source or 'demo', 'tool': e['tool'],
                'args_redacted': e.get('args') or {}, 'args_hash': f'demo-{i + 1}', 'resources': e.get('resources') or [],
                'confidence': 'native',
                'response': {k: v for k, v in {'demo_time': e.get('at'), 'seconds': e.get('seconds'), 'flag': e.get('flag'),
                                               'simulate': e.get('simulate')}.items() if v is not None}}
        eid = sessions.effect(sid, f'demo-{i + 1}', e['kind'], e['status'], e['title'],
                              probe={'source': source, 'target': {}} if source else None, before=e.get('before') or None,
                              inverse=e.get('inverse'), meta=meta)
        sessions.observe(sid, eid, e.get('after') or {}, e.get('changed') or {}, e.get('inverse'))
        if e.get('verify'):
            sessions.verify(sid, eid, source, TIER, 'match', e['verify'])
        ids.append(eid)
    checkpoints_after(len(scenario['effects']))
    marked = branches.checkpoints(sid)
    for b in scenario['branches']:
        branches.create(sid, b['name'], marked[b['checkpoint'] - 1]['id'], b.get('prompt', ''), b.get('mode', 'only'))
        if b['status'] != 'draft':
            branches.set_status(sid, b['name'], b['status'])
    proposal = scenario.get('compensation')
    if proposal and compensations is not None:
        compensations.propose(sid, ids[proposal['effect'] - 1], proposal['text'], proposal['expected'])
    return sid


def is_demo(document):
    return bool((((document.get('resources') or {}).get('agent') or {}).get('state') or {}).get('demo'))


class Recovery:
    """Plans and runs recoveries for recorded demo sessions with the same shapes as Planner.plan and Executor.run.

    Nothing leaves the process: every reversal is simulated from the scripted before-state. An effect scripted with a
    `simulate` entry fails the way the script says, so the partial-recovery screens can be shown.
    """

    def __init__(self, sessions, planner, control=None, continuation=None, delay=1.0):
        self.sessions, self.planner, self.control, self.continuation, self.delay = sessions, planner, control, continuation, delay

    def affected(self, sid, checkpoint=None, effects=None):
        """Everything since the checkpoint, or the chosen actions and what depends on them (shared state, not shared pages)."""
        everything = self.sessions.effects(sid)
        if checkpoint:
            return sorted(self.sessions.effects_since(sid, checkpoint), key=lambda e: -e['seq'])
        if not effects or not {e['id'] for e in everything} >= set(effects):
            raise ValueError('Choose a checkpoint or actions to undo')
        members = {e['id'] for chosen in effects for e in undo.closure(everything, chosen)}
        return sorted((e for e in everything if e['id'] in members), key=lambda e: -e['seq'])

    def plan(self, sid, checkpoint=None, effects=None):
        revision = self.sessions.revision(sid)
        steps, kept, cancel, reasons = [], [], [], []
        for e in self.affected(sid, checkpoint, effects):
            if e['status'] in ('not_completed', 'undone', 'awaiting_approval') or e.get('channel') == 'recovery':
                continue
            kind = undo.classify(e)
            if e['status'] == 'held':
                cancel.append(e['id'])
            elif e['status'] in ('pending', 'unknown'):
                reasons.append(f"{e['detail']}: outcome uncertain. Reconcile it first.")
            elif kind == 'irreversible':
                kept.append({'effect': e['id'], 'detail': e['detail'], 'state': outcomes.IRREVERSIBLE})
            elif kind != 'read-only':
                changed = sorted(e.get('changed') or {})
                steps.append({'id': f"{e['id']}:{len(steps)}", 'effect': e['id'], 'detail': e['detail'], 'order': len(steps),
                              'target_resources': e.get('resources') or [], 'required_before': changed,
                              'call': None, 'check': None, 'template': None, 'pattern_id': None, 'note': 'Simulated from the recording',
                              'preconditions': [], 'expected_changes': {k: (e.get('before') or {}).get(k) for k in changed},
                              'irreversible_notes': [], 'source': 'demo', 'needs_approval': False,
                              'best_outcome': outcomes.CONFIRMED if kind == 'reversible' else outcomes.REPORTED})
        plan = {'session': sid, 'checkpoint': checkpoint, 'effects': sorted(effects or []), 'steps': steps, 'kept': kept,
                'cancel': cancel, 'blocked': bool(reasons), 'reasons': reasons, 'revision': revision}
        plan['receipt'] = hashlib.sha256(encoded(plan).encode()).hexdigest()
        return plan

    def run(self, sid, receipt, approvals=(), checkpoint=None, effects=None):
        plan = self.plan(sid, checkpoint, effects)
        if receipt != plan['receipt']:
            raise ValueError('Session changed. Review a fresh recovery plan.')
        if plan['blocked']:
            raise ValueError('Recovery blocked. ' + ' '.join(plan['reasons']))
        results, interrupted, held, holds = [], None, [], set()
        edges = undo.edges(self.sessions.effects(sid))
        self.sessions.record(sid, 'recovery_started', {'total': len(plan['steps']), 'checkpoint': checkpoint, 'demo': True})
        for step in plan['steps']:
            if step['effect'] in holds:   # a later step that depends on this one stays in effect: undoing it would leave the app inconsistent
                held.append({'step': step['id'], 'effect': step['effect'], 'detail': step['detail'],
                             'reason': 'Left in place: a later step that depends on it could not be undone'})
                self.sessions.record(sid, 'recovery_step', {'step': step['id'], 'effect': step['effect'], 'state': 'held_back', 'seconds': 0})
                continue
            if self.control and self.control.get(sid)['abort']:
                interrupted = 'aborted'
                self.control.flag(sid, 'abort', False)
                self.sessions.record(sid, 'recovery_aborted', {})
                break
            began = time.monotonic()
            self.sessions.record(sid, 'recovery_step', {'step': step['id'], 'effect': step['effect'], 'state': 'running', 'seconds': 0})
            time.sleep(self.delay)
            state, evidence = self._reverse(sid, step)
            self.sessions.record(sid, 'recovery_step', {'step': step['id'], 'effect': step['effect'], 'state': state,
                                                        'seconds': round(time.monotonic() - began, 2)})
            results.append({'step': step['id'], 'effect': step['effect'], 'detail': step['detail'], 'source': step['source'],
                            'state': state, 'evidence': evidence})
            if state not in outcomes.RESTORED:   # like the real executor: keep going with steps that do not depend on this one
                holds |= self._ancestors(edges, step['effect'])
            if self.control and self.control.get(sid)['pause_after_step'] and len(results) < len(plan['steps']):
                interrupted = 'paused'
                self.control.flag(sid, 'pause_after_step', False)
                self.sessions.record(sid, 'recovery_paused', {'after': step['id']})
                break
        reached = {r['step'] for r in results} | {x['step'] for x in held}
        remaining = [s['id'] for s in plan['steps'] if s['id'] not in reached] if interrupted else []
        states = [r['state'] for r in results] + [k['state'] for k in plan['kept']] + [outcomes.UNSUPPORTED for _ in held]
        out = {'steps': results, 'kept': plan['kept'], 'cancelled': plan['cancel'], 'remaining': remaining, 'held_back': held,
               'state': outcomes.run_state(states, len(remaining)), 'memory_restored': False, 'interrupted': interrupted, 'demo': True}
        self.sessions.record(sid, 'recovery_run', {'state': out['state'], 'steps': [[r['step'], r['state']] for r in results],
                                                   'remaining': remaining, 'held_back': [x['step'] for x in held]})
        if self.continuation:
            out['continuation'] = self.continuation.publish(sid, out)
        return out

    @staticmethod
    def _ancestors(edges, effect):
        """Every earlier effect the given one depends on, directly or through others."""
        found, frontier = set(), {effect}
        while frontier:
            frontier = {earlier for earlier, later in edges if later in frontier} - found
            found |= frontier
        return found

    def _reverse(self, sid, step):
        effect = next(e for e in self.sessions.effects(sid) if e['id'] == step['effect'])
        before, after = effect.get('before') or {}, effect.get('after') or {}
        keys = [k for k in sorted(effect.get('changed') or {}) if k in before]   # only values the recording knew before the action
        tier = TIER
        failure = (effect.get('response') or {}).get('simulate')
        if failure:
            detail = [{'key': k, 'expected': before.get(k), 'actual': after.get(k), 'ok': False} for k in keys]
            self.sessions.verify(sid, effect['id'], effect.get('source'), tier, 'mismatch', detail)
            self.sessions.annotate(sid, effect['id'], outcome=outcomes.FAILED)
            return outcomes.FAILED, 'Simulated failure: ' + (failure.get('note') or 'the script makes the app refuse the reversal')
        detail = [{'key': k, 'expected': before.get(k), 'actual': before.get(k), 'ok': True} for k in keys]
        self.sessions.verify(sid, effect['id'], effect.get('source'), tier, 'match', detail)
        state = outcomes.CONFIRMED if undo.classify(effect) == 'reversible' else outcomes.REPORTED
        self.sessions.annotate(sid, effect['id'], outcome=state)
        evidence = simulated_evidence(effect.get('source'), detail)
        self.sessions.mark_undone(sid, effect['id'], evidence)
        return state, evidence
