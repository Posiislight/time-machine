"""Aggregation API behind the dashboard (/api/ui/*). Recovery plane: nothing in the execution plane imports this."""
import json
import logging
import os
import threading
from urllib.parse import urlparse

import demo
import undo as undo_rules
from live import Live

log = logging.getLogger(__name__)

REVIEW_STATES = ('Partially restored', 'Failed', 'Conflict detected', 'Uncertain')
RESTORED = ('Confirmed restored', 'Reported successful')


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
        if e.get('server'):
            return e['server']
    return ''


class UiApi:
    def __init__(self, rt, live=None):
        self.rt, self._live = rt, live
        self._jobs, self._lock = {}, threading.Lock()

    @property
    def live(self):
        return self._live or Live()

    # -- derived state -----------------------------------------------------------------
    def _status(self, sid, events):
        control = self.rt['control'].get(sid)
        if control['state'] == 'paused':
            return 'paused'
        if control['state'] == 'stopped':
            return 'idle'
        started = max((e['seq'] for e in events if e['kind'] == 'recovery_started'), default=0)
        runs = [e for e in events if e['kind'] == 'recovery_run']
        if started and started > (runs[-1]['seq'] if runs else 0):
            return 'recovering'
        if runs and _detail(runs[-1]).get('state') in REVIEW_STATES:
            return 'awaiting review'
        return 'running'

    def _summary(self, sid):
        state = self.rt['sessions'].state(sid)
        events, effects = state['events'], state['effects']
        runs = [e for e in events if e['kind'] == 'recovery_run']
        return {'id': sid, 'title': state['document']['title'], 'status': self._status(sid, events),
                'website': _host(effects), 'actions': len(effects), 'checkpoints': len(state['checkpoints']),
                'recovery': _detail(runs[-1]).get('state', 'Not needed') if runs else 'Not needed',
                'last_activity': events[-1]['created'] if events else None, 'archived': False}

    def sessions(self, filter=None, query=''):
        rows = [self._summary(s['id']) for s in self.rt['sessions'].list()]
        live = [r for r in rows if not r['archived']]
        counts = {'all': len(live), 'running': len([r for r in live if r['status'] == 'running']),
                  'attention': len([r for r in live if self._attention(r)]),
                  'archived': len(rows) - len(live)}
        hosts = {}
        for r in live:
            if r['website']:
                hosts[r['website']] = hosts.get(r['website'], 0) + 1
        keep = {'running': lambda r: r['status'] == 'running', 'attention': self._attention,
                'archived': lambda r: r['archived'], 'recovered': lambda r: r['recovery'] in RESTORED}.get(filter)
        shown = [r for r in (rows if filter == 'archived' else live) if keep is None or keep(r)]
        needle = (query or '').strip().lower()
        if needle:
            shown = [r for r in shown if needle in r['title'].lower() or needle in r['website'].lower()]
        return {'sessions': shown, 'counts': counts,
                'websites': [{'host': h, 'count': n} for h, n in sorted(hosts.items(), key=lambda p: (-p[1], p[0]))]}

    @staticmethod
    def _attention(row):
        return row['status'] in ('awaiting review', 'paused')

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
        effects = [{'id': e['id'], 'seq': e['seq'], 'tool': e.get('tool') or e['kind'], 'description': e['detail'],
                    'reversibility': undo_rules.classify(e), 'status': e['status'], 'checkpoint': tag.get(i + 1),
                    'time': (e.get('response') or {}).get('demo_time') or '',
                    'flagged': e['status'] in ('not_completed', 'unknown', 'awaiting_approval')
                    or undo_rules.classify(e) == 'irreversible'}
                   for i, e in enumerate(state['effects'])]
        return {'id': sid, 'title': state['document']['title'], 'status': self._status(sid, state['events']),
                'control': self.rt['control'].get(sid), 'effects': effects, 'checkpoints': marks,
                'dependencies': [list(p) for p in undo_rules.edges(state['effects'])],
                'branches': self.rt['branches'].list(sid), 'chat': self.rt['chat'].list(sid)}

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
        return {'what': effect['detail'], 'before': effect.get('before'), 'after': effect.get('after'),
                'reversibility': undo_rules.classify(effect), 'inverse': effect.get('inverse'), 'dependencies': deps,
                'evidence': [v for v in state['verifications'] if v['effect'] == eid],
                'compensations': self.rt['compensations'].for_effect(sid, eid), 'raw': effect}

    # -- recovery ------------------------------------------------------------------------
    def progress(self, sid):
        events = self.rt['sessions'].state(sid)['events']
        start = max((i for i, e in enumerate(events) if e['kind'] == 'recovery_started'), default=None)
        if start is None:
            return {'steps': [], 'total': 0, 'done': 0, 'running': 0, 'failed': 0, 'interrupted': None}
        steps, interrupted = {}, None
        for e in events[start + 1:]:
            d = _detail(e)
            if e['kind'] == 'recovery_step':
                steps[d['step']] = {'step': d['step'], 'state': d['state'], 'seconds': d.get('seconds', 0)}
            elif e['kind'] == 'recovery_paused':
                interrupted = 'paused'
            elif e['kind'] == 'recovery_aborted':
                interrupted = 'aborted'
        rows = list(steps.values())
        return {'steps': rows, 'total': _detail(events[start]).get('total', len(rows)),
                'done': len([r for r in rows if r['state'] in RESTORED]),
                'running': len([r for r in rows if r['state'] == 'running']),
                'failed': len([r for r in rows if r['state'] != 'running' and r['state'] not in RESTORED]),
                'interrupted': interrupted}

    def recovery_start(self, sid, receipt, approvals=(), checkpoint=None, effects=None):
        with self._lock:
            job = self._jobs.get(sid)
            if job and job['running']:
                raise ValueError('Recovery already running')
            job = {'running': True, 'result': None, 'error': None}
            job['thread'] = threading.Thread(target=self._run, args=(sid, job, receipt, list(approvals or ()), checkpoint, effects),
                                             daemon=True)
            self._jobs[sid] = job
        job['thread'].start()
        return {'started': True}

    def _run(self, sid, job, receipt, approvals, checkpoint, effects):
        try:
            job['result'] = self.rt['executor'].run(sid, receipt, approvals, checkpoint, effects)
        except Exception as error:   # shown to the person through recovery_result; never raised into the thread
            log.exception('Recovery run failed')
            job['error'] = str(error)
        finally:
            job['running'] = False

    def recovery_result(self, sid):
        job = self._jobs.get(sid)
        if not job:
            return {'running': False, 'result': None, 'error': None}
        return {'running': job['running'], 'result': job['result'], 'error': job['error']}

    # -- live pane and chat --------------------------------------------------------------
    def live_frame(self, sid):
        computer = self._computer(sid)
        if not computer:
            return {'connected': False, 'reason': 'No computer is attached to this session'}
        try:
            shot = self.live.capture(computer)
        except (ValueError, OSError) as error:
            return {'connected': False, 'reason': str(error)}
        return {'connected': True, 'image': shot['image'], 'mime': shot['mime']}

    def chat(self, sid, text):
        """Stores the instruction and queues it for the agent. A suggestion is only ever returned, never executed."""
        mid = self.rt['chat'].add(sid, 'user', text)
        self.rt['continuation'].queue(sid, 'The person sent you an instruction: ' + text.strip())
        suggestion, computer = None, self._computer(sid)
        if computer and os.environ.get('OPENROUTER_API_KEY', '').strip():
            try:
                suggestion = self.live.suggest(computer, text)
            except (ValueError, OSError):
                suggestion = None
        return {'id': mid, 'suggestion': suggestion}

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
            return {'branch': branch, 'plan': self.rt['planner'].plan(sid, checkpoint)}
        return {'branch': branch}

    def compare(self, sid, a, b):
        return self.rt['branches'].compare(sid, a, b)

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
