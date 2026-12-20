"""The Gate: every tool call passes here before and after it runs. Execution plane: no dashboard imports."""
import json
import logging
import threading
import time
from collections import Counter

import policy
import probes
from actions import redact
from recorder import Recorder

log = logging.getLogger(__name__)

KIND = {'send': 'message', 'financial': 'payment', 'unknown': 'external', 'composite': 'external'}
META = ('category', 'channel', 'server', 'tool', 'server_version', 'args_redacted', 'args_hash', 'resources',
        'confidence', 'pattern_id', 'parent')


def kind_of(category):
    return KIND.get(category, 'change')


def describe(action):
    if action.get('description'):   # a channel that knows what the step is for (auto-run) says so itself
        return str(action['description'])[:300]
    where = f" ({', '.join(action['resources'][:3])})" if action.get('resources') else ''
    return f"{action['tool']} on {action['server']}{where}"


def extract(result):
    """The tool result as data: structuredContent, else the first text block when it is a JSON object."""
    if not isinstance(result, dict):
        return None
    if isinstance(result.get('structuredContent'), dict):
        return result['structuredContent']
    for block in result.get('content') or []:
        if isinstance(block, dict) and block.get('type') == 'text':
            try:
                value = json.loads(block.get('text', ''))
            except ValueError:
                return None
            return value if isinstance(value, dict) else None
    return None


class Gate:
    def __init__(self, sessions, adapters=None, settings=None, observed=None, ttl=30, clock=time.time, sleep=time.sleep, control=None):
        self.sessions = sessions
        self.control = control
        self.adapters = adapters if adapters is not None else {}
        self.recorder = Recorder(sessions, self.adapters, sleep=sleep)
        self.settings, self.observed, self.ttl = settings or {}, observed, ttl
        self.clock, self.sleep = clock, sleep
        self.lock = threading.Lock()
        self.reads = Counter()
        sessions.cancel_held('Cancelled: Time Machine restarted during hold')

    def effect(self, sid, eid):
        found = self.sessions.get_effect(sid, eid)
        if not found:
            raise ValueError('Action not found')
        return found

    def begin(self, sid, action, probe=None, approved=False, record_wait=True):
        if action.get('category') == 'read' and action.get('channel') != 'recovery':
            self.reads[sid] += 1
            return {'decision': 'allow', 'effect': None}
        if self.control is not None and action.get('channel') != 'recovery' and not self.control.allows(sid):
            return {'decision': 'refuse', 'effect': None, 'reason': 'Session is paused'}
        with self.lock:
            try:
                return self._begin(sid, action, probe, approved, record_wait)
            except Exception as error:   # fail closed: nothing is forwarded without its intent on record
                log.exception('Gate.begin failed')
                return {'decision': 'refuse', 'effect': None, 'reason': f'Time Machine unavailable: {error}'}

    def _key(self, action, effects):
        if action.get('op_key'):
            return action['op_key']
        return f"{action['args_hash']}:{1 + sum(1 for e in effects if e.get('args_hash') == action['args_hash'])}"

    def _before(self, action, probe):
        """An earlier observation of the one resource this action names, for actions without a probe.

        A probed action always reads afresh (Recorder.begin): its before-state is what a later undo writes back and checks
        against, so it must never come from a value that a shell command, a GUI click, a restore or anything outside Time
        Machine may have changed since. Unprobed actions only get a best-effort value from the current generation."""
        resources = action.get('resources') or []
        if probe or not self.observed or len(resources) != 1:
            return None
        seen = self.observed.latest(action['server'], resources[0])
        return seen['values'] if seen else None

    def _begin(self, sid, action, probe, approved=False, record_wait=True):
        key = action['args_hash']
        effects = self.sessions.policy_effects(sid, key, action['server'], action['tool'])
        waiting = [e for e in effects if e.get('args_hash') == key and e['status'] == 'awaiting_approval']
        ticket = next((e for e in waiting if e.get('approval') == 'approved'), None)
        decision = policy.decide(action, effects, self.settings,
                                 approved=approved or ticket is not None or action.get('channel') == 'recovery')
        meta = {k: action[k] for k in META if action.get(k) is not None}
        if decision['decision'] == 'refuse':
            return {**decision, 'effect': None}
        if decision['decision'] == 'require_approval':
            if waiting or not record_wait:
                return {**decision, 'effect': waiting[0]['id'] if waiting else None}
            eid = self.sessions.effect(sid, self._key(action, effects), kind_of(action['category']), 'awaiting_approval',
                                       describe(action), meta=meta)
            return {**decision, 'effect': eid}
        status = 'held' if decision['decision'] == 'stage' else 'pending'
        before = self._before(action, probe)
        if probe and (probe.get('target') or {}).get('guessed') is not None and not probe['target'].get('strict'):
            try:   # a read Time Machine worked out by itself must never hold the agent up
                before = probes.check_size(self.adapters[probe['source']].read(probe['target']))
            except Exception as error:
                log.info('No earlier value for %s: %s', action['tool'], error)
                probe = None
        eid = self.recorder.begin(sid, self._key(action, effects), kind_of(action['category']), describe(action), probe,
                                  status=status, meta=meta, before=before)
        try:
            if ticket:
                self.sessions.transition(sid, ticket['id'], ('awaiting_approval',), 'not_completed', 'approval_used',
                                         {'evidence': 'Approved; recorded again as the action that ran'})
            if before is not None and not probe:
                self.sessions.record(sid, 'observed_before', {'id': eid, 'note': 'Before-state taken from an earlier read, not a fresh probe'})
            if self.observed:   # this call may change the scope, named resources or not
                self.observed.touch(action['server'], action.get('resources') or [])
            if decision.get('flag'):
                self.sessions.record(sid, 'unknown_tool', {'server': action['server'], 'tool': action['tool']})
            out = {**decision, 'effect': eid}
            if status == 'held':
                out['until'] = self.clock() + decision['seconds']
                self.sessions.annotate(sid, eid, hold_until=out['until'])
            return out
        except Exception:
            try:
                self.sessions.transition(sid, eid, ('pending', 'held'), 'not_completed', 'not_forwarded',
                                         {'evidence': 'Not forwarded: Time Machine failed after recording the action'})
            except Exception:
                log.exception('Could not close effect %s after a failed begin', eid)
            raise

    def settle(self, sid, eid, result=None, error=None):
        effect = self.effect(sid, eid)
        if error == 'timeout':
            self.sessions.record(sid, 'outcome_uncertain', {'id': eid, 'reason': 'The call timed out'})
            return
        if error == 'not_started':
            self.sessions.reconcile(sid, eid, 'not_completed', 'The upstream refused the connection; the call did not start')
            return
        if error:
            self.sessions.mark_unknown(sid, eid, f'The call failed: {error}')
            return
        failed = bool((result or {}).get('isError'))
        response = extract(result)
        if not effect.get('probe') and not failed:
            self.sessions.complete(sid, eid, 'Reported by the tool', None if response is None else redact(response))
            return
        if response is not None:
            self.sessions.annotate(sid, eid, response=redact(response))
        if effect.get('probe') and hasattr(self.adapters.get(effect['source']), 'settled'):
            return self._settle_object(sid, effect, failed)
        if effect.get('probe'):
            try:
                self.recorder.settle(sid, eid, attempts=1)
            except Exception:
                return   # stays pending; the recorder logged settle_failed
            after = self.effect(sid, eid)
            if after['status'] == 'unknown' and not failed:
                label = probes.label(after['source'])
                self.sessions.reconcile(sid, eid, 'completed', f'Tool reported success; {label} saw no change')
            if self.observed and after.get('after') and effect.get('resources'):
                self.observed.put(effect['server'], effect['resources'][0], after['after'], effect['source'], 'service')
            return
        if failed:
            self.sessions.mark_unknown(sid, eid, 'The tool reported an error; it may have done part of its work')
        else:
            self.sessions.reconcile(sid, eid, 'completed', 'Reported by the tool')

    def _settle_object(self, sid, effect, failed):
        eid, name = effect['id'], probes.label(effect['source'])
        known = self.recorder.settle_object(sid, eid, failed)
        seen = self.effect(sid, eid)
        changed = sorted(k for k, role in (seen.get('changed') or {}).items() if role != 'volatile')
        if known and changed:
            self.sessions.reconcile(sid, eid, 'completed', probes.observed(seen['source'], changed, seen.get('before') or {}, seen.get('after') or {}))
        elif known and failed:
            self.sessions.reconcile(sid, eid, 'not_completed', f'The tool reported an error and {name} shows no change')
        elif known:
            self.sessions.reconcile(sid, eid, 'completed', f'Tool reported success; {name} saw no change')
        elif failed:
            self.sessions.mark_unknown(sid, eid, 'The tool reported an error; it may have done part of its work')
        else:
            self.sessions.reconcile(sid, eid, 'completed', 'Reported by the tool')

    def approve(self, sid, eid, decision):
        e = self.effect(sid, eid)
        if e['status'] != 'awaiting_approval' or e.get('approval'):
            raise ValueError('This action is not waiting for approval')
        if decision == 'approve':
            self.sessions.annotate(sid, eid, approval='approved')
            self.sessions.record(sid, 'approved', {'id': eid})
        elif decision == 'deny':
            self.sessions.annotate(sid, eid, approval='denied')
            self.sessions.transition(sid, eid, ('awaiting_approval',), 'not_completed', 'denied', {'evidence': 'Denied by the user'})
        else:
            raise ValueError('Decision must be approve or deny')

    def cancel(self, sid, eid):
        self.sessions.transition(sid, eid, ('held',), 'not_completed', 'cancelled', {'evidence': 'Cancelled before release'})

    def wait_for_release(self, sid, eid, until):
        while True:
            if self.effect(sid, eid)['status'] != 'held':
                return False
            left = until - self.clock()
            if left <= 0:
                break
            self.sleep(min(0.25, left))
        try:
            self.sessions.transition(sid, eid, ('held',), 'pending', 'released', {})
        except ValueError:
            return False   # cancelled at the last moment
        return True
