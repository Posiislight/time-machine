"""Recovery executor: runs an approved plan newest first, through the Gate, and reports honest outcome states."""
import hashlib
import json
import time

import actions
import classifier
import outcomes
import probes
import tool_probe
import undo
from mcp_client import McpError


class Executor:
    def __init__(self, sessions, gate, planner, undo_engine, clients, native=None, patterns=None, continuation=None, control=None):
        self.control = control
        self.sessions, self.gate, self.planner, self.undo = sessions, gate, planner, undo_engine
        self.clients, self.native, self.patterns, self.continuation = clients, native or {}, patterns, continuation

    def run(self, sid, receipt, approvals=(), checkpoint=None, effects=None):
        plan = self.planner.plan(sid, checkpoint, effects)
        if receipt != plan['receipt']:
            raise ValueError('Session changed. Review a fresh recovery plan.')
        if plan['blocked']:
            raise ValueError('Recovery blocked. ' + ' '.join(plan['reasons']))
        missing = [s['id'] for s in plan['steps'] if s['needs_approval'] and s['id'] not in set(approvals or ())]
        if missing:
            raise ValueError('Approve these steps first: ' + ', '.join(missing))
        for eid in plan['cancel']:
            self.gate.cancel(sid, eid)
        results, held, interrupted = [], [], None
        self.sessions.record(sid, 'recovery_started', {'total': len(plan['steps']), 'checkpoint': checkpoint})
        parents = {k['effect']: set(k.get('depends_on') or []) for k in plan['kept']}
        parents.update({s['effect']: set(s.get('depends_on') or []) for s in plan['steps']})
        details = {s['effect']: s['detail'] for s in plan['steps']}
        stuck = {}   # effect id -> the later action that stays in effect and builds on it
        reached = 0
        for step in plan['steps']:
            if self.control and self.control.get(sid)['abort']:
                interrupted = 'aborted'
                self.control.flag(sid, 'abort', False)
                self.sessions.record(sid, 'recovery_aborted', {})
                break
            reached += 1
            if step['source'] == 'held_back' or step['effect'] in stuck:
                by = step.get('held_back_by') if step['source'] == 'held_back' else stuck[step['effect']]
                reason = step['note'] if step['source'] == 'held_back' else (
                    f"Left in place: {details.get(by, 'a later action')} depends on it and was not undone")
                held.append({'step': step['id'], 'effect': step['effect'], 'detail': step['detail'], 'reason': reason, 'by': by})
                self.sessions.record(sid, 'recovery_step', {'step': step['id'], 'effect': step['effect'], 'state': 'held_back', 'seconds': 0})
                self._stick(stuck, parents, step['effect'], by)
                continue
            began = time.monotonic()
            self.sessions.record(sid, 'recovery_step', {'step': step['id'], 'effect': step['effect'], 'state': 'running', 'seconds': 0})
            state, evidence = self._step(sid, step)
            self.sessions.record(sid, 'recovery_step', {'step': step['id'], 'effect': step['effect'], 'state': state,
                                                        'seconds': round(time.monotonic() - began, 2)})
            results.append({'step': step['id'], 'effect': step['effect'], 'detail': step['detail'], 'source': step['source'],
                            'state': state, 'evidence': evidence})
            if state not in outcomes.RESTORED and state != outcomes.PARTIAL:
                # whatever this action built on must stay too; independent steps carry on
                self._stick(stuck, parents, step['effect'], step['effect'])
            if self.control and self.control.get(sid)['pause_after_step'] and reached < len(plan['steps']):
                interrupted = 'paused'
                self.control.flag(sid, 'pause_after_step', False)
                self.sessions.record(sid, 'recovery_paused', {'after': step['id']})
                break
        remaining = [s['id'] for s in plan['steps'][reached:]]
        states = [r['state'] for r in results] + [outcomes.UNSUPPORTED for _ in held] + [k['state'] for k in plan['kept']]
        out = {'steps': results, 'kept': plan['kept'], 'held_back': held, 'skipped': plan.get('skipped', []),
               'cancelled': plan['cancel'], 'remaining': remaining,
               'state': outcomes.run_state(states, len(remaining)), 'memory_restored': False, 'interrupted': interrupted}
        self.sessions.record(sid, 'recovery_run', {'state': out['state'], 'steps': [[r['step'], r['state']] for r in results],
                                                   'held_back': [h['step'] for h in held], 'remaining': remaining})
        if checkpoint:
            out['branch'] = self._branch(sid, checkpoint)
        if self.continuation:
            out['continuation'] = self.continuation.publish(sid, out)
        return out

    @staticmethod
    def _stick(stuck, parents, effect, by):
        todo = [effect]
        while todo:
            for parent in parents.get(todo.pop(), ()):
                if parent not in stuck:
                    stuck[parent] = by
                    todo.append(parent)

    def _branch(self, sid, checkpoint):
        try:
            preview = self.sessions.preview(sid, checkpoint)
            return self.sessions.rewind(sid, checkpoint, preview['receipt'], True)
        except ValueError as error:   # e.g. a recovery step left an uncertain effect
            self.sessions.record(sid, 'branch_skipped', {'reason': str(error)})
            return None

    def _effect(self, sid, eid):
        return next(e for e in self.sessions.effects(sid) if e['id'] == eid)

    def _step(self, sid, step):
        if step['source'] == 'unsupported':
            return outcomes.UNSUPPORTED, step.get('note')
        effect = self._effect(sid, step['effect'])
        if step['source'] == 'native':
            return self._native_step(sid, effect)
        return self._template(sid, effect, step)

    # -- recovery intents: every step is on the ledger before it touches anything ------------------------------------------
    def _attempts(self, sid, effect):
        first = hashlib.sha256(f"{effect['id']}:recovery".encode()).hexdigest()   # stable: a plan position shifts between runs
        earlier = [e for e in self.sessions.effects(sid)
                   if e['operation_key'] == first or (e.get('channel') == 'recovery' and e.get('parent') == effect['id'])]
        retried = [e for e in earlier if e['status'] == 'not_completed']   # known not to have run: free to try again
        return first, retried, [e for e in earlier if e['status'] != 'not_completed']

    @staticmethod
    def _key(effect, first, retried):
        return hashlib.sha256(f"{effect['id']}:recovery:{len(retried)}".encode()).hexdigest() if retried else first

    def _settle_attempts(self, sid, attempts, status, evidence):
        for a in attempts:
            if a['status'] in ('pending', 'unknown'):
                self.sessions.reconcile(sid, a['id'], status, evidence)

    # -- native tier ------------------------------------------------------------------------------------------------------
    def _native_step(self, sid, effect):
        first, retried, live = self._attempts(sid, effect)
        if live and effect['status'] != 'undone':
            landed = self._native_landed(sid, effect)
            if landed == 'restored':
                self._settle_attempts(sid, live, 'completed', 'Read back after an uncertain attempt: the earlier values are in place')
                return self._native_confirm(sid, effect)
            if landed == 'as_left' and (((effect['probe'].get('target') or {}).get('write')) or {}).get('recreates'):
                return outcomes.UNCERTAIN, 'An earlier attempt may have recreated this under a new id; look for a copy before trying again'
            if landed == 'as_left':
                self._settle_attempts(sid, live, 'not_completed', 'Read back after an uncertain attempt: nothing had changed')
                retried = retried + live
            elif landed == 'unread':
                return outcomes.UNCERTAIN, 'An earlier attempt at this step has an uncertain outcome and the app could not be read'
            else:
                return outcomes.CONFLICT, 'Changed since it was recorded and since the earlier attempt; nothing was touched'
        server = effect.get('server') or effect.get('source') or 'local'
        action = {**actions.normalize('recovery', server, 'restore', {'effect': effect['id'], 'attempt': len(retried)}, session=sid),
                  'category': 'update', 'confidence': 'native', 'resources': effect.get('resources') or [], 'pattern_id': None,
                  'parent': effect['id'], 'op_key': self._key(effect, first, retried), 'server_version': effect.get('server_version')}
        d = self.gate.begin(sid, action)
        if d['decision'] != 'allow':
            return outcomes.FAILED, d.get('reason') or 'Time Machine would not run this step'
        reason = self.undo.reverse_one(sid, effect)
        rid = d['effect']
        if reason in ('drift', 'read_failed'):
            self.sessions.reconcile(sid, rid, 'not_completed', 'Nothing was written: ' + (
                'the values had changed' if reason == 'drift' else 'the app could not be read first'))
        elif reason in ('result_unread', 'failed', 'error'):
            self.sessions.mark_unknown(sid, rid, 'The restore may have been applied; its result was not read back')
        else:
            self.sessions.reconcile(sid, rid, 'completed', 'Restore applied' + (' and read back' if reason is None else ''))
        return self._native(sid, effect, reason)

    def _native_landed(self, sid, effect):
        """After an uncertain restore: 'restored' (the earlier values are back), 'as_left' (still what the action left),
        'moved' (neither) or 'unread'."""
        adapter = self.undo.adapters.get(effect.get('source'))
        if adapter is None or not effect.get('probe'):
            return 'unread'
        keys = undo._keys(effect, 'state')
        try:
            current = adapter.read(effect['probe'].get('target'))
        except Exception:
            return 'unread'
        if keys and all(d['ok'] for d in adapter.matches(effect.get('before') or {}, current, keys)):
            return 'restored'
        if keys and all(d['ok'] for d in adapter.matches(effect.get('after') or {}, current, keys)):
            return 'as_left'
        return 'moved'

    def _native_confirm(self, sid, effect):
        adapter = self.undo.adapters[effect['source']]
        current = adapter.read(effect['probe'].get('target'))
        detail = adapter.matches(effect.get('before') or {}, current, undo._keys(effect, 'state'))
        tier = undo.tier_of(effect)
        self.sessions.verify(sid, effect['id'], effect['source'], tier, 'match', detail)
        evidence = probes.evidence(effect['source'], detail)
        left = adapter.left_over(effect['probe'].get('target'), effect.get('before') or {}, effect.get('changed') or {}, current, current) \
            if hasattr(adapter, 'left_over') else []
        if left:
            evidence = '; '.join([evidence] + left)
            self.sessions.annotate(sid, effect['id'], outcome=outcomes.PARTIAL)
        self.sessions.mark_undone(sid, effect['id'], evidence)
        if left:
            return outcomes.PARTIAL, evidence
        return outcomes.from_check('match', tier, len(detail)), evidence

    def _native(self, sid, effect, reason):
        if reason == 'drift':
            return outcomes.CONFLICT, 'Changed since it was recorded; nothing was touched'
        if reason == 'mismatch':
            return outcomes.FAILED, 'Values did not return to what was recorded'
        if reason == 'failed':   # its recovery intent stays unknown, so a retry reads before writing again
            return outcomes.FAILED, 'The app refused the reversal'
        if reason == 'error':
            return outcomes.UNCERTAIN, 'Time Machine hit an error while reversing this action; check the app'
        if reason == 'read_failed':
            return outcomes.UNCERTAIN, 'Could not read the app before reversing; nothing was touched'
        if reason == 'result_unread':
            return outcomes.UNCERTAIN, 'Could not read the result'
        if self._effect(sid, effect['id'])['status'] != 'undone':
            return outcomes.UNCERTAIN, 'Nothing could be compared'
        checks = [v for v in self.sessions.state(sid)['verifications'] if v['effect'] == effect['id']]
        last = checks[-1] if checks else None
        if self._effect(sid, effect['id']).get('outcome') == outcomes.PARTIAL:
            return outcomes.PARTIAL, self._undone_evidence(sid, effect)
        if last and last['result'] == 'match':
            return outcomes.from_check('match', last['tier'], len(last['detail'] or [])), (self._undone_evidence(sid, effect) if last['source'] == 'web'
                                                                                                     else probes.evidence(last['source'], last['detail']))
        return outcomes.REPORTED, 'Ran the recorded undo steps'

    def _undone_evidence(self, sid, effect):
        events = [json.loads(e['detail']) for e in self.sessions.state(sid)['events'] if e['kind'] == 'undone']
        return next((d['evidence'] for d in reversed(events) if d['id'] == effect['id']), 'Partly put back')

    # -- template tier ----------------------------------------------------------------------------------------------------
    def _read(self, check):
        """The check read: ('ok', values) | ('gone', None) when the app says the object is not there | ('unread', None)."""
        if not check or check['server'] not in self.clients:
            return 'unread', None
        try:
            result = self.clients[check['server']].call_tool(check['tool'], check['args'])
        except (TimeoutError, McpError, OSError):
            return 'unread', None
        try:
            return tool_probe.parse(result)
        except ValueError:   # an error that isn't "not found" says nothing about the object
            return 'unread', None

    @staticmethod
    def _compare(effect, kind, seen):
        """Where the object stands: 'restored', 'as_left', 'moved' or 'unknown' (nothing comparable)."""
        effect = tool_probe.plain(effect)
        before = {k: v for k, v in (effect.get('before') or {}).items() if not tool_probe.volatile(k)}
        after = effect.get('after') or tool_probe.flatten(tool_probe.unwrap(effect.get('response') or {}))
        left = {k: v for k, v in after.items() if not isinstance(v, (dict, list)) and not tool_probe.volatile(k)}
        if kind == 'gone':
            return 'restored' if not before else 'moved'   # a created object that is gone is back to "not there"
        if kind != 'ok':
            return 'unknown'
        back = [k for k in before if k in seen]
        if back and all(seen[k] == before[k] for k in back):
            return 'restored'
        now = [k for k in left if k in seen]
        if now:
            return 'as_left' if all(seen[k] == left[k] for k in now) else 'moved'
        return 'unknown'

    def _template(self, sid, effect, step):
        call, check = step['call'], step.get('check')
        first, retried, live = self._attempts(sid, effect)
        if any(e['status'] == 'completed' for e in live):
            return self._finish(sid, effect, step)
        read = None
        if live:   # an earlier attempt's outcome is unknown: read before deciding, never call twice blind
            if not check:
                return outcomes.UNCERTAIN, 'An earlier attempt at this step has an uncertain outcome; reconcile it first'
            read = self._read(check)
            where = self._compare(effect, *read)
            if where == 'restored':
                self._settle_attempts(sid, live, 'completed', 'Read back after an uncertain attempt: the reversal is in place')
                return self._finish(sid, effect, step, read)
            if where != 'as_left':
                return outcomes.UNCERTAIN, 'An earlier attempt at this step has an uncertain outcome; reconcile it first'
            self._settle_attempts(sid, live, 'not_completed', 'Read back after an uncertain attempt: it had not taken effect')
            retried = retried + live
        if call['server'] not in self.clients:
            return outcomes.FAILED, f"No connection to {call['server']} is configured"
        if check and read is None:   # precondition: the object must still be as the action left it
            read = self._read(check)
            where = self._compare(effect, *read)
            if where in ('moved', 'restored'):
                self.sessions.verify(sid, effect['id'], check['server'], 'service', 'drift', [])
                return outcomes.CONFLICT, 'Changed since it was recorded; nothing was touched'
        key = self._key(effect, first, retried)
        tools = self.planner.tools(call['server'])
        found = classifier.classify(call['server'], call['tool'], call['args'], tools.get(call['tool']), self.native)
        action = {**actions.normalize('recovery', call['server'], call['tool'], call['args'], session=sid), **found,
                  'parent': effect['id'], 'op_key': key, 'server_version': effect.get('server_version')}
        d = self.gate.begin(sid, action)
        if d['decision'] != 'allow':
            return outcomes.FAILED, d.get('reason') or 'Time Machine would not run this step'
        rid = d['effect']
        try:
            result = self.clients[call['server']].call_tool(call['tool'], call['args'])
        except TimeoutError:
            self.gate.settle(sid, rid, error='timeout')
            return outcomes.UNCERTAIN, 'The recovery call timed out'
        except ConnectionRefusedError:
            self.gate.settle(sid, rid, error='not_started')
            return outcomes.FAILED, 'The upstream server refused the connection'
        except (McpError, OSError) as error:
            self.gate.settle(sid, rid, error=str(error) or 'error')
            return outcomes.UNCERTAIN, f'Upstream error: {error}'
        self.gate.settle(sid, rid, result)
        if result.get('isError'):
            self._learn(effect, step, outcomes.FAILED)
            return outcomes.FAILED, 'The app reported an error'
        return self._finish(sid, effect, step)

    def _finish(self, sid, effect, step, read=None):
        state, evidence = outcomes.REPORTED, f"Reported by the tool: {step['call']['tool']} succeeded"
        check = step.get('check')
        if check and check['server'] in self.clients:
            own = tool_probe.plain(effect)
            moved = {tool_probe.name_of(k) for k, role in (effect.get('changed') or {}).items() if role != 'volatile'}
            before = {k: v for k, v in (own.get('before') or {}).items() if not moved or k in moved}
            kind, seen = read or self._read(check)
            seen = seen or {}
            detail = [{'key': k, 'expected': before[k], 'actual': seen.get(k), 'ok': seen.get(k) == before[k]}
                      for k in sorted(before) if k in seen] if kind == 'ok' else []
            if kind == 'gone' and not before:   # it was created by this action, and the app says it is no longer there
                detail = [{'key': 'exists', 'expected': False, 'actual': False, 'ok': True}]
            result = 'not_checked' if not detail else ('match' if all(d['ok'] for d in detail) else 'mismatch')
            self.sessions.verify(sid, effect['id'], effect.get('server'), 'service', result, detail)
            if result == 'match':
                state = outcomes.CONFIRMED
                evidence = (f"Confirmed by {effect.get('server')}: it is no longer there" if kind == 'gone'
                            else probes.evidence(effect.get('server'), detail))
            elif result == 'mismatch':
                state, evidence = outcomes.FAILED, 'The app shows different values after the reversal'
        else:   # no check, or no connection to run it: nothing was compared
            self.sessions.verify(sid, effect['id'], None, 'none', 'not_checked', [])
        self.sessions.annotate(sid, effect['id'], outcome=state)
        if state in outcomes.RESTORED:
            self.sessions.annotate(sid, effect['id'], inverse='planned')
            self.sessions.mark_undone(sid, effect['id'], evidence)
        self._learn(effect, step, state)
        return state, evidence

    def _learn(self, effect, step, state):
        if not self.patterns:
            return
        restored = state in outcomes.RESTORED
        if step['source'] == 'pattern' and step.get('pattern_id'):
            self.patterns.record(step['pattern_id'], ok=restored, confirmed=state == outcomes.CONFIRMED)
        elif step['source'] in ('inferred', 'ai') and restored and step.get('template'):
            tools = self.planner.tools(effect['server'])
            check = step['template'].get('check')
            try:
                self.patterns.save(effect['server'], effect['tool'], effect.get('server_version'), effect.get('category') or 'unknown',
                                   step['template'], source='approved', confirmed=state == outcomes.CONFIRMED,
                                   schema=(tools.get(step['template']['tool']) or {}).get('inputSchema'),
                                   check_schema=(tools.get(check['tool']) or {}).get('inputSchema') if check else None)
            except ValueError:
                pass   # a template that fails validation is simply not learned
