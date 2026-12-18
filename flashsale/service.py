"""The facade the HTTP server calls. Every method returns plain JSON-able data derived from the world's state."""
import threading
import time

from . import clock, scenario, views
from .rewind import POLICY, Rewinder
from .world import APPS, World

ACTOR_NAMES = {'agent': scenario.AGENT_NAME, 'timemachine': 'Time Machine', 'system': 'Sandbox dispatcher'}
PHASES = [(1, 'Business objective'), (2, 'Agent execution'), (3, 'The disaster'), (4, 'Time Machine'), (5, 'Impact preview'), (6, 'Recovery'),
          (7, 'Alternative branch'), (8, 'Comparison')]
APP_TITLES = {'storefront': 'Storefront Admin', 'inventory': 'Inventory', 'fulfilment': 'Fulfilment', 'marketing': 'Marketing', 'procurement': 'Procurement'}


class FlashSale:
    def __init__(self, root, agent_pace=0.45, rewind_pace=0.5):
        self.w = World(root)
        self.agent_pace = agent_pace
        self.rewinder = Rewinder(self.w, pace=rewind_pace)
        self.rewinder.resume_interrupted()
        self._threads = {}
        for ex in self.w.executions():   # an agent run interrupted by a restart is reported as failed, never left "running"
            if ex['status'] == 'running':
                self.w.finish_execution(ex['id'], 'failed', 'Interrupted by a restart')

    # -- event presentation ------------------------------------------------------------------------------------------
    def _actor(self, e):
        meta = e.get('meta') or {}
        return {'type': e['actor_type'], 'id': e['actor_id'], 'name': meta.get('actor_name') or ACTOR_NAMES.get(e['actor_type'], e['actor_id'])}

    def _public(self, e, by_id, checkpoints):
        deps = [by_id[d] for d in (e['depends_on'] or []) if d in by_id]
        cp = checkpoints.get(e['checkpoint_id'])
        status = e['status']
        return {'id': e['id'], 'seq': e['seq'], 'number': e['number'], 'kind': e['kind'], 'app': e['app'], 'app_title': APP_TITLES.get(e['app'], 'Time Machine'),
                'tool': e['tool'], 'label': e['label'], 'narration': e['narration'], 'actor': self._actor(e), 'at': e['at'], 'at_et': clock.label_et(e['at']),
                'execution_id': e['execution_id'], 'branch_id': e['branch_id'], 'status': status, 'result': e['result'], 'reversibility': e['reversibility'],
                'strategy': e['strategy'], 'checkpoint': {'id': cp['id'], 'label': cp['label']} if cp else None, 'changes': e['changes'] or [],
                'depends_on': [{'id': d['id'], 'number': d['number']} for d in deps], 'reverses': e['reverses'], 'source_app': e['source_app'], 'meta': e['meta'],
                'inverse': {'strategy': e['inverse']['strategy'], 'label': e['inverse']['label']} if e['inverse'] else None,
                'checkpoint_marker': (e['meta'] or {}).get('checkpoint') if e['kind'] == 'checkpoint' else None}

    def timeline(self, branch=None):
        events = self.w.events()
        by_id = {e['id']: e for e in events}
        cps = {c['id']: c for c in self.w.checkpoints()}
        dependents = {}
        for e in events:
            for d in e['depends_on'] or []:
                dependents.setdefault(d, []).append({'id': e['id'], 'number': e['number']})
        out = []
        for e in events:
            if branch and e['branch_id'] not in (branch, None):
                continue
            item = self._public(e, by_id, cps)
            item['dependents'] = dependents.get(e['id'], [])
            out.append(item)
        return out

    def event(self, eid):
        for e in self.timeline():
            if e['id'] == eid:
                full = self.w.event(eid)
                e['ops'] = full['ops']
                e['inverse_ops'] = full['inverse']['ops'] if full['inverse'] else []
                return e
        raise ValueError('Action not found')

    # -- overview and phases -----------------------------------------------------------------------------------------
    def _branch_info(self):
        out = []
        events = self.w.events()
        executions = {e['id']: e for e in self.w.executions()}
        for b in self.w.branches():
            ex = executions.get(b['execution_id'])
            mine = [e for e in events if e['branch_id'] == b['id'] and e['kind'] == 'mutation' and e['actor_type'] == 'agent']
            out.append({**b, 'execution': {k: ex[k] for k in ('id', 'status', 'planned', 'created', 'finished', 'error')} if ex else None,
                        'mutations': len(mine), 'in_effect': sum(1 for e in mine if e['status'] == 'committed'), 'reversed': sum(1 for e in mine if e['status'] in ('undone', 'compensated')),
                        'retained': sum(1 for e in mine if e['status'] == 'retained')})
        return out

    def overview(self):
        docs = self.w.docs()
        branches = self._branch_info()
        rw = self.rewinder.status()
        original = next((b for b in branches if b['kind'] == 'original'), None)
        alt = [b for b in branches if b['kind'] == 'alternative']
        events = self.w.events()
        humans = [e for e in events if e['actor_type'] == 'human' and e['kind'] == 'mutation']
        done_orig = bool(original and original['execution']['status'] == 'completed')
        verified = bool(rw and rw['status'] in ('verified', 'verified_with_exceptions'))
        alt_done = any(b['execution'] and b['execution']['status'] == 'completed' for b in alt)
        unlocked = 1 + (1 if original else 0) + (4 if done_orig else 0) + (1 if verified else 0) + (1 if alt_done else 0)
        phase = 1 if not original else 2 if not done_orig else 3 if not rw else 6 if rw['status'] != 'verified' and rw['status'] != 'verified_with_exceptions' else 7 if not alt_done else 8
        now = self.w.now()
        current = branches[-1]['id'] if branches else None
        dashboard = views.overview(docs)
        # A verified rewind leaves the sale unconfigured on purpose: that is restored, not a set of deviations.
        if rw and rw['status'] == 'verified' and not any(b['execution'] and b['execution']['status'] != 'ready' for b in alt):
            dashboard['health'], dashboard['status'] = 'restored', 'Restored to the checkpoint. The sale has not been configured again yet.'
        if not original:
            dashboard['health'], dashboard['status'] = 'idle', 'No execution yet. Nothing has been configured.'
        return {'instruction': scenario.INSTRUCTION, 'clock': {'utc': now, 'eastern': clock.label_et(now), 'timezone': clock.TZ_NAME, 'virtual': True,
                                                              'tomorrow_9am_et': clock.label_et(clock.tomorrow_nine_et(now))},
                'dashboard': dashboard, 'branches': branches, 'rewind': rw and {k: rw[k] for k in ('id', 'status', 'branch_id', 'checkpoint_id', 'total', 'settled', 'counts')},
                'counts': {'agent_mutations': sum(1 for e in events if e['kind'] == 'mutation' and e['actor_type'] == 'agent' and e['branch_id'] == current),
                           'human_events': len(humans), 'events': len(events), 'checkpoints': len(self.w.checkpoints())},
                'phase': phase, 'phases': [{'n': n, 'title': t} for n, t in PHASES], 'unlocked': min(unlocked, 8), 'verified': verified,
                'apps': [{'id': a, 'title': APP_TITLES[a]} for a in APPS], 'agent': {'name': scenario.AGENT_NAME, 'id': scenario.AGENT_ID}}

    def app(self, name):
        if name not in APPS:
            raise ValueError('Unknown application')
        docs = self.w.docs()
        events = [e for e in self.timeline() if e['app'] == name and e['kind'] in ('mutation', 'rollback', 'compensation')]
        return {'app': name, 'title': APP_TITLES[name], 'view': views.app_view(docs, name), 'recent': events[-8:][::-1], 'clock': clock.label_et(self.w.now())}

    # -- agent -------------------------------------------------------------------------------------------------------
    def agent_script(self):
        return scenario.public_script(scenario.faulty_steps(self.w))

    def agent_status(self):
        branches = self._branch_info()
        original = next((b for b in branches if b['kind'] == 'original'), None)
        script = self.agent_script()
        if not original:
            return {'state': 'idle', 'instruction': scenario.INSTRUCTION, 'script': script, 'done': 0, 'total': len(script), 'steps': [], 'reads': []}
        events = [e for e in self.timeline(original['id']) if e['actor']['type'] == 'agent']
        mutations = [e for e in events if e['kind'] == 'mutation']
        return {'state': original['execution']['status'], 'instruction': scenario.INSTRUCTION, 'script': script, 'done': len(mutations), 'total': len(script),
                'steps': mutations, 'reads': [e for e in events if e['kind'] == 'read'], 'branch': original['id'], 'execution': original['execution'],
                'human': [e for e in self.timeline() if e['actor']['type'] == 'human']}

    def agent_start(self, pace=None):
        if self.w.branches():
            raise ValueError('A disaster execution already exists. Reset the demo to run it again.')
        pace = self.agent_pace if pace is None else pace
        errors = []

        def work():
            try:
                scenario.run_faulty(self.w, pace)
            except Exception as error:
                errors.append(error)
        thread = threading.Thread(target=work, daemon=True)
        thread.start()
        deadline = time.time() + 3
        while not self.w.branches() and thread.is_alive() and time.time() < deadline:
            time.sleep(0.01)
        if errors:
            raise ValueError(str(errors[0]))
        if pace == 0:
            thread.join(30)
        return self.agent_status()

    # -- independent actions -----------------------------------------------------------------------------------------
    def human_damage(self, warehouse='EWR', qty=5):
        return self.event(scenario.human_adjust(self.w, warehouse, qty)['id'])

    def dispatcher_release(self):
        return [self.event(e['id']) for e in scenario.release_dispatcher(self.w)]

    def reset(self):
        self.w.reset()
        self.rewinder._running.clear()
        return self.overview()

    # -- time machine ------------------------------------------------------------------------------------------------
    def checkpoints(self, branch=None):
        events = self.w.events()
        out = []
        for cp in self.w.checkpoints(branch):
            after = [e for e in events if e['branch_id'] == cp['branch_id'] and e['seq'] > cp['event_seq'] and e['kind'] == 'mutation' and e['actor_type'] == 'agent']
            out.append({**cp, 'at_et': clock.label_et(cp['at']), 'actions_after': len(after), 'actions_in_effect': sum(1 for e in after if e['status'] == 'committed'),
                        'apps_after': sorted({e['app'] for e in after}),
                        'independent_after': sum(1 for e in events if e['seq'] > cp['event_seq'] and e['actor_type'] == 'human' and e['kind'] == 'mutation')})
        return out

    def rewind_preview(self, branch, checkpoint):
        return self.rewinder.plan(branch, checkpoint)

    def rewind_start(self, branch, checkpoint, receipt=None, inject=None):
        return self.rewinder.start(branch, checkpoint, receipt, inject, background=self.rewinder.pace > 0)

    def rewind_status(self, rid=None):
        return self.rewinder.status(rid)

    def rewind_retry(self, rid):
        return self.rewinder.retry(rid, background=self.rewinder.pace > 0)

    def policy(self):
        return POLICY

    # -- branches ----------------------------------------------------------------------------------------------------
    def branch_create(self, checkpoint):
        with self.w.tx():   # atomic: a double click creates one branch
            return self._branch_create(checkpoint)

    def _branch_create(self, checkpoint):
        cp = self.w.get_checkpoint(checkpoint)
        rw = self.rewinder.status()
        original = self.w.branch(cp['branch_id'])
        if original['kind'] != 'original' or original['status'] != 'rewound' or not rw or rw['checkpoint_id'] != checkpoint or rw['status'] not in ('verified', 'verified_with_exceptions'):
            raise ValueError('Rewind the original execution to this checkpoint and verify it before branching from it')
        if any(b['kind'] == 'alternative' and b['parent_branch'] == original['id'] for b in self.w.branches()):
            raise ValueError('An alternative branch already exists for this execution')
        bid, eid = self.w.create_branch('alternative', 'Alternative execution', original['id'], checkpoint)
        self.w.new_execution(eid, bid, scenario.INSTRUCTION, len(scenario.alternative_steps(self.w)), status='ready')
        reused = [e for e in self.w.events(original['id']) if e['kind'] == 'read' and e['seq'] < cp['event_seq']]
        for e in reused:
            self.w.record(actor_type='agent', actor_id=scenario.AGENT_ID, app=e['app'], tool=e['tool'], kind='reuse', label='Reused: ' + e['label'],
                          narration='Completed before the checkpoint and still valid, so it is not repeated. ' + (e['narration'] or ''), branch_id=bid,
                          execution_id=eid, reversibility='read-only', strategy='none', result='reused', status='completed', meta={'from_event': e['id']})
        self.w.checkpoint(bid, eid, 'Resumed from “' + cp['label'] + '”')
        return {'branch': bid, 'execution': eid, 'reused': len(reused)}

    def branch_run(self, branch, wait=None):
        if self.w.branch(branch)['kind'] != 'alternative':
            raise ValueError('Not an alternative branch')
        pace = self.agent_pace if wait is None else wait
        errors = []

        def work():
            try:
                scenario.run_alternative(self.w, branch, pace)
            except Exception as error:
                errors.append(error)
        if self.w.execution(self.w.branch(branch)['execution_id'])['status'] != 'ready':
            raise ValueError('This alternative branch has already been executed')
        thread = threading.Thread(target=work, daemon=True)
        thread.start()
        if pace == 0:
            thread.join(30)
        elif not errors:
            time.sleep(0.05)
        if errors:
            raise ValueError(str(errors[0]))
        return self.branch_status(branch)

    def branch_status(self, branch):
        info = next(b for b in self._branch_info() if b['id'] == branch)
        script = scenario.public_script(scenario.alternative_steps(self.w)) if info['kind'] == 'alternative' else []
        return {**info, 'events': self.timeline(branch), 'script': script}

    def compare(self):
        branches = self._branch_info()
        original = next((b for b in branches if b['kind'] == 'original'), None)
        alt = next((b for b in branches if b['kind'] == 'alternative'), None)
        if not original or not alt:
            raise ValueError('Create and execute the alternative branch first')
        rw = self.rewinder.status()
        rows = {r['id']: r for r in self.rewinder.rewinds()}
        pre = self.w.docs() if not rw else None
        original_docs = (self._json(rows[rw['id']]['pre_snapshot']) if rw else None) or self.w.execution(original['execution']['id'])['final_snapshot']
        alt_exec = self.w.execution(alt['execution']['id'])
        alt_docs = alt_exec['final_snapshot'] or self.w.docs()
        out = views.compare(original_docs, alt_docs)
        out['timelines'] = {'original': self._compact(original['id']), 'alternative': self._compact(alt['id'])}
        out['branches'] = {'original': original, 'alternative': alt}
        out['rewind'] = rw and {k: rw[k] for k in ('id', 'status', 'verification')}
        return out

    @staticmethod
    def _json(text):
        import json
        return json.loads(text) if text else None

    def _compact(self, branch):
        events = [e for e in self.timeline(branch) if e['branch_id'] == branch and e['kind'] in ('mutation', 'reuse', 'read', 'notice')]
        return [{'id': e['id'], 'number': e['number'], 'app': e['app'], 'label': e['label'], 'kind': e['kind'], 'status': e['status'], 'at_et': e['at_et']} for e in events]
