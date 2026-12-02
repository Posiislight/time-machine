"""Recovery executor: runs an approved plan newest first, through the Gate, and reports honest outcome states."""
import hashlib
import time

import actions
import classifier
import outcomes
import probes
from gate import extract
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
        results, interrupted = [], None
        self.sessions.record(sid, 'recovery_started', {'total': len(plan['steps']), 'checkpoint': checkpoint})
        for step in plan['steps']:
            if self.control and self.control.get(sid)['abort']:
                interrupted = 'aborted'
                self.control.flag(sid, 'abort', False)
                self.sessions.record(sid, 'recovery_aborted', {})
                break
            began = time.monotonic()
            self.sessions.record(sid, 'recovery_step', {'step': step['id'], 'effect': step['effect'], 'state': 'running', 'seconds': 0})
            state, evidence = self._step(sid, step)
            self.sessions.record(sid, 'recovery_step', {'step': step['id'], 'effect': step['effect'], 'state': state,
                                                        'seconds': round(time.monotonic() - began, 2)})
            results.append({'step': step['id'], 'effect': step['effect'], 'detail': step['detail'], 'source': step['source'],
                            'state': state, 'evidence': evidence})
            if state not in outcomes.RESTORED:
                break
            if self.control and self.control.get(sid)['pause_after_step'] and len(results) < len(plan['steps']):
                interrupted = 'paused'
                self.control.flag(sid, 'pause_after_step', False)
                self.sessions.record(sid, 'recovery_paused', {'after': step['id']})
                break
        remaining = [s['id'] for s in plan['steps'][len(results):]]
        states = [r['state'] for r in results] + [k['state'] for k in plan['kept']]
        out = {'steps': results, 'kept': plan['kept'], 'cancelled': plan['cancel'], 'remaining': remaining,
               'state': outcomes.run_state(states, len(remaining)), 'memory_restored': False, 'interrupted': interrupted}
        self.sessions.record(sid, 'recovery_run', {'state': out['state'], 'steps': [[r['step'], r['state']] for r in results],
                                                   'remaining': remaining})
        if checkpoint:
            out['branch'] = self._branch(sid, checkpoint)
        if self.continuation:
            out['continuation'] = self.continuation.publish(sid, out)
        return out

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
            return self._native(sid, effect, self.undo.reverse_one(sid, effect))
        return self._template(sid, effect, step)

    def _native(self, sid, effect, reason):
        if reason == 'drift':
            return outcomes.CONFLICT, 'Changed since it was recorded; nothing was touched'
        if reason == 'mismatch':
            return outcomes.FAILED, 'Values did not return to what was recorded'
        if reason == 'failed':
            return outcomes.FAILED, 'The app refused the reversal'
        if reason == 'error':
            return outcomes.UNCERTAIN, 'Time Machine hit an error while reversing this action; check the app'
        if reason == 'read_failed':
            return outcomes.UNCERTAIN, 'Could not read the result'
        if self._effect(sid, effect['id'])['status'] != 'undone':
            return outcomes.UNCERTAIN, 'Nothing could be compared'
        checks = [v for v in self.sessions.state(sid)['verifications'] if v['effect'] == effect['id']]
        last = checks[-1] if checks else None
        if last and last['result'] == 'match':
            return outcomes.from_check('match', last['tier'], len(last['detail'] or [])), probes.evidence(last['source'], last['detail'])
        return outcomes.REPORTED, 'Ran the recorded undo steps'

    def _template(self, sid, effect, step):
        call = step['call']
        first = hashlib.sha256(f"{effect['id']}:recovery".encode()).hexdigest()   # stable: a plan position shifts between runs
        earlier = [e for e in self.sessions.effects(sid)
                   if e['operation_key'] == first or (e.get('channel') == 'recovery' and e.get('parent') == effect['id'])]
        retried = [e for e in earlier if e['status'] == 'not_completed']   # known not to have run: free to try again
        live = [e for e in earlier if e['status'] != 'not_completed']
        if any(e['status'] == 'completed' for e in live):
            return self._finish(sid, effect, step)
        if live:
            return outcomes.UNCERTAIN, 'An earlier attempt at this step has an uncertain outcome; reconcile it first'
        key = hashlib.sha256(f"{effect['id']}:recovery:{len(retried)}".encode()).hexdigest() if retried else first
        if call['server'] not in self.clients:
            return outcomes.FAILED, f"No connection to {call['server']} is configured"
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

    def _finish(self, sid, effect, step):
        state, evidence = outcomes.REPORTED, f"Reported by the tool: {step['call']['tool']} succeeded"
        check = step.get('check')
        if check and check['server'] in self.clients:
            before = effect.get('before') or {}
            try:
                seen = extract(self.clients[check['server']].call_tool(check['tool'], check['args'])) or {}
                detail = [{'key': k, 'expected': before[k], 'actual': seen.get(k), 'ok': seen.get(k) == before[k]}
                          for k in sorted(before) if k in seen]
            except (TimeoutError, McpError, OSError):
                detail = []
            result = 'not_checked' if not detail else ('match' if all(d['ok'] for d in detail) else 'mismatch')
            self.sessions.verify(sid, effect['id'], effect.get('server'), 'service', result, detail)
            if result == 'match':
                state, evidence = outcomes.CONFIRMED, probes.evidence(effect.get('server'), detail)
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
