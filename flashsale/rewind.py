"""Cross-application rewind as a persisted saga.

A rewind never restores a snapshot. It reverses recorded agent mutations, newest dependency first, by applying each
mutation's recorded inverse under preconditions. Independent changes (human or system) are never touched: increments are
reversed by their opposite delta, and a field someone else changed is reported as a conflict instead of being overwritten.
Snapshots are used only afterwards, as the oracle that verification compares against.
"""
import copy
import hashlib
import heapq
import json
import threading
import time

from . import ops, views
from .world import Irreversible, OperationConflict, js, un

ACTIVE = ('running', 'halted', 'verification_failed')
DONE_STEP = ('completed', 'compensated', 'retained')
COMPENSATING = ('discard', 'cancel', 'void')
POLICY = [
    {'action': 'Email already delivered', 'class': 'Irreversible external side effect', 'kind': 'irreversible', 'handling': 'Kept on the record. Never recalled.'},
    {'action': 'Completed payment', 'class': 'Irreversible external side effect', 'kind': 'irreversible', 'handling': 'Kept on the record. Needs a separate refund process.'},
    {'action': 'Campaign queued but undelivered', 'class': 'Reversible through cancellation', 'kind': 'compensable', 'handling': 'Job cancelled before it runs (compensation).'},
    {'action': 'Draft purchase order', 'class': 'Reversible through voiding', 'kind': 'compensable', 'handling': 'Order voided, record kept (compensation).'},
    {'action': 'Product configuration', 'class': 'Reversible', 'kind': 'reversible', 'handling': 'Previous values restored exactly.'},
    {'action': 'Inventory reservation', 'class': 'Reversible subject to conflicts', 'kind': 'conditional', 'handling': 'Released by delta; independent adjustments survive.'},
    {'action': 'Controlled storefront publication', 'class': 'Reversible', 'kind': 'reversible', 'handling': 'Unpublished and previous state restored.'},
]


class StalePreview(ValueError):
    pass


def reverse_dependency_order(events):
    """Order events so every event is reversed before the events it depends on. Ties go to the most recent first."""
    ids = {e['id']: e for e in events}
    dependents = {i: 0 for i in ids}
    for e in events:
        for d in e.get('depends_on') or []:
            if d in ids:
                dependents[d] += 1
    heap = [(-e['seq'], e['id']) for e in events if dependents[e['id']] == 0]
    heapq.heapify(heap)
    out = []
    while heap:
        _, eid = heapq.heappop(heap)
        out.append(ids[eid])
        for d in ids[eid].get('depends_on') or []:
            if d in ids:
                dependents[d] -= 1
                if dependents[d] == 0:
                    heapq.heappush(heap, (-ids[d]['seq'], d))
    if len(out) != len(events):
        raise ValueError('Dependency cycle in recorded actions')
    return out


def retained_set(events, root_id):
    """What must stay when an external effect can't be taken back: the delivery itself and the campaign it was sent from.
    Everything else the agent derived it from (price, stacking, audience) is still safe to restore."""
    root = next(e for e in events if e['id'] == root_id)
    campaigns = {f"marketing/campaign/{o['value']['campaign']}" for o in root['ops'] if o['op'] == 'create' and o['value'].get('campaign')}
    return {root_id} | {e['id'] for e in events if any(o['path'] in campaigns for o in e['ops'])}


def expected_docs(checkpoint, human_events):
    """The state the system should be in after the rewind: the checkpoint, plus independent changes made since."""
    docs = copy.deepcopy(checkpoint['snapshot'])
    for e in human_events:
        for op in e['ops']:
            if op['path'] in docs and op['op'] != 'create':
                ops.apply(docs, op)
    return docs


def compare_states(expected, actual, ignore=()):
    """Per-application verification. A voided/cancelled/discarded/released document counts as absent."""
    per_app = {}
    for path in sorted(set(expected) | set(actual)):
        app = path.split('/')[0]
        entry = per_app.setdefault(app, {'ok': True, 'checked': 0, 'mismatches': [], 'ignored': []})
        if path in ignore:
            entry['ignored'].append(path)
            continue
        entry['checked'] += 1
        want, got = expected.get(path), actual.get(path)
        if want is None:
            if got is not None and not ops.tombstoned(got):
                entry['mismatches'].append({'path': path, 'field': '(document)', 'expected': 'absent', 'actual': 'present'})
            continue
        if got is None:
            entry['mismatches'].append({'path': path, 'field': '(document)', 'expected': 'present', 'actual': 'missing'})
            continue
        for field in sorted(set(want) | set(got)):
            if want.get(field) != got.get(field):
                entry['mismatches'].append({'path': path, 'field': field, 'expected': want.get(field), 'actual': got.get(field)})
    for entry in per_app.values():
        entry['ok'] = not entry['mismatches']
    return per_app


class Rewinder:
    def __init__(self, world, pace=0.0):
        self.w = world
        self.pace = pace
        self._running = set()
        self._guard = threading.Lock()

    # -- planning ----------------------------------------------------------------------------------------------------
    def plan(self, branch_id, checkpoint_id):
        w = self.w
        with w.tx():
            branch, cp = w.branch(branch_id), w.get_checkpoint(checkpoint_id)
            if cp['branch_id'] != branch_id:
                raise ValueError('That checkpoint belongs to a different branch')
            events = w.events(branch_id)
            after = [e for e in events if e['seq'] > cp['event_seq']]
            agent = [e for e in after if e['kind'] == 'mutation' and e['actor_type'] == 'agent']
            todo = [e for e in agent if e['status'] == 'committed']
            ordered = reverse_dependency_order(todo)
            everything = w.events(after_seq=cp['event_seq'])
            humans = [e for e in everything if e['actor_type'] == 'human' and e['kind'] == 'mutation' and e['status'] == 'committed']
            systems = [e for e in everything if e['actor_type'] == 'system' and e['kind'] == 'mutation' and e['status'] == 'committed']
            current = w.docs()
            sim, steps, conflicts, retained = copy.deepcopy(current), [], [], set()
            numbers = {e['id']: e['number'] for e in agent}
            for i, e in enumerate(ordered, 1):
                verdict, detail = ('retained', 'Kept: it records what was delivered') if e['id'] in retained else ('ok', '')
                if verdict == 'ok':
                    for op in e['inverse']['ops']:
                        v, d = ops.check_inverse(sim, op)
                        if v in ('conflict', 'irreversible'):
                            verdict, detail = v, d
                            break
                    if verdict == 'ok':
                        for op in e['inverse']['ops']:
                            if ops.check_inverse(sim, op)[0] == 'ok':
                                ops.apply(sim, op)
                    elif verdict == 'irreversible':
                        retained |= retained_set(todo, e['id'])
                steps.append({'ord': i, 'event_id': e['id'], 'number': e['number'], 'app': e['app'], 'label': e['inverse']['label'], 'action': e['label'],
                              'strategy': e['inverse']['strategy'], 'reversibility': e['reversibility'], 'status': 'pending', 'predicted': verdict, 'detail': detail,
                              'depends_on': [numbers.get(d, d) for d in e['depends_on']],
                              'ops': e['inverse']['ops']})
                if verdict == 'conflict':
                    conflicts.append(f"#{e['number']:02d} {e['inverse']['label']}: {detail}")
            expected = expected_docs(cp, humans)
            kept_paths = {o['path'] for e in todo if e['id'] in retained for o in e['ops']}
            forecast = compare_states(expected, sim, ignore=kept_paths)
            preserved = [self._preserved(h, ordered) for h in humans]
            apps = sorted({e['app'] for e in ordered})
            summary = {'eligible_mutations': sum(1 for s in steps if s['predicted'] in ('ok', 'noop')), 'total_after_checkpoint': len(ordered), 'applications': apps,
                       'pending_jobs_to_cancel': sum(1 for s in steps if s['strategy'] == 'cancel' and s['predicted'] == 'ok'),
                       'purchase_orders_to_void': sum(1 for s in steps if s['strategy'] == 'void' and s['predicted'] == 'ok'),
                       'campaign_drafts_to_discard': sum(1 for s in steps if s['strategy'] == 'discard' and s['predicted'] == 'ok'),
                       'human_changes_preserved': len(preserved), 'external_communications_delivered': views.marketing(current)['delivered_messages'],
                       'irreversible_kept': sum(1 for s in steps if s['predicted'] in ('irreversible', 'retained')),
                       'expected_sellable_units': views.inventory(expected)['available_units'], 'current_sellable_units': views.inventory(current)['available_units']}
            plan = {'branch': branch_id, 'branch_label': branch['label'], 'checkpoint': {k: cp[k] for k in ('id', 'label', 'ordinal', 'at')}, 'steps': steps,
                    'summary': summary, 'preserved': preserved,
                    'dependent': [{'id': s['id'], 'label': s['label'], 'actor': s['actor_id'], 'note': 'Made by the system after the agent acted. Kept as it happened.'} for s in systems],
                    'non_reversible': [{'number': s['number'], 'label': s['action'], 'reason': s['detail']} for s in steps if s['predicted'] in ('irreversible', 'retained')],
                    'diff': views.category_diff(current, sim), 'conflicts': conflicts, 'blocked': bool(conflicts),
                    'forecast': {'ok': all(v['ok'] for v in forecast.values()), 'per_app': {a: {'ok': v['ok'], 'checked': v['checked']} for a, v in forecast.items()}},
                    'policy': POLICY}
            plan['receipt'] = hashlib.sha256(js({'b': branch_id, 'c': checkpoint_id, 'docs': current, 's': [s['event_id'] for s in steps]}).encode()).hexdigest()[:24]
            return plan

    @staticmethod
    def _preserved(human, rolled_back):
        agent_ops = {(o['path'], o['field']): (e, o) for e in rolled_back for o in e['ops'] if o.get('field')}
        overlaps = []
        for op in human['ops']:
            hit = agent_ops.get((op['path'], op.get('field')))
            if hit:
                e, aop = hit
                overlaps.append({'field': ops.label(op), 'agent_action': e['number'], 'compatible': op['op'] == 'incr' and aop['op'] == 'incr',
                                 'note': 'Both are increments, so each is reversed independently' if op['op'] == 'incr' and aop['op'] == 'incr'
                                 else 'Both set the same value: reversing would overwrite this change'})
        meta = human.get('meta') or {}
        return {'id': human['id'], 'label': human['label'], 'actor': human['actor_id'], 'actor_name': meta.get('actor_name'), 'at': human['at'], 'app': human['app'],
                'source_app': human['source_app'], 'execution_id': human['execution_id'], 'previous': meta.get('previous_available'), 'updated': meta.get('updated_available'),
                'overlaps': overlaps}

    # -- starting ----------------------------------------------------------------------------------------------------
    def start(self, branch_id, checkpoint_id, receipt=None, inject=None, background=False):
        w = self.w
        with w.tx() as c:
            for r in self.rewinds():
                if r['status'] in ACTIVE:
                    if r['branch_id'] == branch_id and r['checkpoint_id'] == checkpoint_id:
                        if background:
                            self._spawn(r['id'])
                        return self.status(r['id'])   # a double click or a refresh never starts a second rewind
                    raise ValueError('Another rewind is already in progress. Finish or retry it first.')
            if w.branch(branch_id)['status'] == 'rewound':
                raise ValueError('This branch has already been rewound')
            plan = self.plan(branch_id, checkpoint_id)
            if receipt is not None and receipt != plan['receipt']:
                raise StalePreview('The state changed since this preview. Review a fresh preview before confirming.')
            if plan['blocked']:
                raise ValueError('Rewind blocked by conflicts: ' + '; '.join(plan['conflicts']))
            if not plan['steps']:
                raise ValueError('Nothing to rewind after this checkpoint')
            rid = w.next_id('rewind', 2)
            c.execute('INSERT INTO rewinds VALUES(?,?,?,?,?,?,?,?,?,?,?)', (rid, branch_id, checkpoint_id, 'running', plan['receipt'], js({k: plan[k] for k in ('summary', 'preserved')}),
                                                                           js(w.docs()), None, w.now(), None, None))
            for s in plan['steps']:
                c.execute('INSERT INTO rewind_steps(id,rewind_id,ord,event_id,number,app,label,strategy,status,attempts) VALUES(?,?,?,?,?,?,?,?,?,0)',
                          (f"{rid}:{s['ord']:02d}", rid, s['ord'], s['event_id'], s['number'], s['app'], s['label'], s['strategy'], 'pending'))
            w.update_branch(branch_id, locked=1, status='rewinding')
            w.set_meta('inject', list(inject or []))
            w.record(actor_type='timemachine', actor_id='timemachine', app='timemachine', tool='rewind.start', kind='rewind', branch_id=branch_id,
                     label=f"Rewind started to checkpoint “{plan['checkpoint']['label']}” ({len(plan['steps'])} operations)", result='started', status='completed',
                     meta={'rewind': rid, 'checkpoint': checkpoint_id})
        if background:
            self._spawn(rid)
        else:
            self.run(rid)
        return self.status(rid)

    def _spawn(self, rid):
        threading.Thread(target=self._safe_run, args=(rid,), daemon=True).start()

    def _safe_run(self, rid):
        try:
            self.run(rid)
        except Exception as error:   # a bug must end the saga honestly, never leave it "running"
            try:
                self._halt(rid, f'Rewind stopped: {error}')
            except Exception:
                pass

    # -- running -----------------------------------------------------------------------------------------------------
    def run(self, rid):
        w = self.w
        with self._guard:
            if rid in self._running:
                return
            self._running.add(rid)
        gen = w.gen
        try:
            with w.tx() as c:
                row = c.execute('SELECT status FROM rewinds WHERE id=?', (rid,)).fetchone()
                if not row or row['status'] not in ACTIVE:
                    return
                c.execute("UPDATE rewinds SET status='running' WHERE id=?", (rid,))
            while w.gen == gen:
                step = self._next_step(rid)
                if step is None:
                    break
                if self.pace:
                    time.sleep(self.pace)
                    if w.gen != gen:
                        return
                outcome = self._run_step(rid, step)
                if outcome in ('failed', 'conflict'):
                    return self._halt(rid, None)
            if w.gen == gen:
                self._finish(rid)
        finally:
            with self._guard:
                self._running.discard(rid)

    def _next_step(self, rid):
        with self.w.tx() as c:
            row = c.execute("SELECT * FROM rewind_steps WHERE rewind_id=? AND status IN ('pending','running','failed','conflict') ORDER BY ord LIMIT 1", (rid,)).fetchone()
            return dict(row) if row else None

    def _set_step(self, c, step_id, status, evidence=None, error=None, started=False):
        c.execute('UPDATE rewind_steps SET status=?, evidence=COALESCE(?,evidence), error=?, finished=?, started=COALESCE(started,?) WHERE id=?',
                  (status, evidence, error, None if status == 'running' else self.w.now(), self.w.now() if started else None, step_id))

    def _run_step(self, rid, step):
        w = self.w
        with w.tx() as c:
            c.execute('UPDATE rewind_steps SET attempts=attempts+1 WHERE id=?', (step['id'],))
            self._set_step(c, step['id'], 'running', started=True)
        pending = w.meta('inject', [])
        if step['number'] in pending:
            w.set_meta('inject', [n for n in pending if n != step['number']])
            with w.tx() as c:
                self._set_step(c, step['id'], 'failed', error='Simulated downstream failure while reversing this action. No state was changed; retry is safe.')
            return 'failed'
        try:
            with w.tx() as c:
                event = w.event(step['event_id'])
                if event['status'] != 'committed':
                    self._set_step(c, step['id'], 'completed', evidence='Already reversed; nothing repeated')
                    return 'completed'
                compensating = event['inverse']['strategy'] in COMPENSATING
                try:
                    done = w.commit(actor_type='timemachine', actor_id='timemachine:rewind', app=event['app'], tool='rewind.' + event['inverse']['strategy'],
                                    kind='compensation' if compensating else 'rollback', label=event['inverse']['label'], ops_list=event['inverse']['ops'],
                                    inverse_mode=True, reverses=event['id'], branch_id=event['branch_id'], execution_id=event['execution_id'], number=event['number'],
                                    reversibility='n/a', strategy='none', depends_on=[event['id']], meta={'rewind': rid}, result='applied', status='completed')
                except OperationConflict as error:
                    if isinstance(error, Irreversible):
                        self._retain(c, rid, step, str(error))
                        return 'retained'
                    raise
                docs = w.docs()
                for op in event['inverse']['ops']:
                    if op['op'] == 'set' and docs[op['path']].get(op['field']) != op['value']:
                        raise RuntimeError(f"Post-check failed for {ops.label(op)}")
                evidence = '; '.join(f"{ch['key']}: {self._show(ch['before'])} → {self._show(ch['after'])}" for ch in done['changes']) or 'Already restored'
                status = 'compensated' if compensating else 'completed'
                w.set_event_status(event['id'], 'compensated' if compensating else 'undone')
                self._set_step(c, step['id'], status, evidence=evidence)
                return status
        except OperationConflict as error:
            with w.tx() as c:
                self._set_step(c, step['id'], 'conflict', error=str(error))
            return 'conflict'
        except Exception as error:
            with w.tx() as c:
                self._set_step(c, step['id'], 'failed', error=str(error))
            return 'failed'

    @staticmethod
    def _show(value):
        return 'none' if value is None else json.dumps(value) if not isinstance(value, str) else value

    def _retain(self, c, rid, step, reason):
        w = self.w
        steps = [dict(r) for r in c.execute('SELECT * FROM rewind_steps WHERE rewind_id=?', (rid,))]
        closure = retained_set([e for e in w.events() if e['kind'] == 'mutation' and e['actor_type'] == 'agent'], step['event_id'])
        for s in steps:
            if s['event_id'] in closure and s['status'] in ('pending', 'running', 'failed', 'conflict'):
                note = reason if s['id'] == step['id'] else 'Kept: it records what was delivered'
                self._set_step(c, s['id'], 'retained', evidence=note)
                w.set_event_status(s['event_id'], 'retained')

    def _halt(self, rid, message):
        with self.w.tx() as c:
            c.execute("UPDATE rewinds SET status='halted', summary=COALESCE(?, summary) WHERE id=?", (message and js({'error': message}), rid))
            c.execute("UPDATE rewind_steps SET status='pending' WHERE rewind_id=? AND status='running'", (rid,))

    def retry(self, rid, background=False):
        with self.w.tx() as c:
            row = c.execute('SELECT status FROM rewinds WHERE id=?', (rid,)).fetchone()
            if not row:
                raise ValueError('Rewind not found')
            if row['status'] not in ACTIVE:
                raise ValueError('This rewind has already finished')
            c.execute("UPDATE rewinds SET status='running' WHERE id=?", (rid,))
        if background:
            self._spawn(rid)
        else:
            self.run(rid)
        return self.status(rid)

    def resume_interrupted(self):
        """After a restart: a rewind left 'running' is halted so it can be resumed safely (each step is atomic)."""
        n = 0
        for r in self.rewinds():
            if r['status'] == 'running' and r['id'] not in self._running:
                self._halt(r['id'], 'Interrupted by a restart. Resume to continue; completed operations are not repeated.')
                n += 1
        return n

    # -- verification ------------------------------------------------------------------------------------------------
    def verify(self, rid):
        w = self.w
        with w.tx() as c:
            rw = dict(c.execute('SELECT * FROM rewinds WHERE id=?', (rid,)).fetchone())
            cp = w.get_checkpoint(rw['checkpoint_id'])
            humans = [e for e in w.events(after_seq=cp['event_seq']) if e['actor_type'] == 'human' and e['kind'] == 'mutation' and e['status'] == 'committed']
            expected = expected_docs(cp, humans)
            retained_events = {e['id'] for e in w.events(rw['branch_id']) if e['status'] == 'retained'}
            kept = {o['path'] for e in w.events(rw['branch_id']) if e['id'] in retained_events for o in e['ops']}
            actual = w.docs()
            per_app = compare_states(expected, actual, ignore=kept)
            ledger = [e['number'] for e in w.events(rw['branch_id']) if e['kind'] == 'mutation' and e['actor_type'] == 'agent' and e['seq'] > cp['event_seq']
                      and e['status'] == 'committed']
            inv = views.inventory(actual)
            exp_inv = views.inventory(expected)
            invariants = [
                {'label': 'Agent mutations still in effect after the checkpoint', 'expected': 0, 'actual': len(ledger), 'ok': not ledger},
                {'label': 'Sellable units across warehouses', 'expected': exp_inv['available_units'], 'actual': inv['available_units'],
                 'ok': inv['available_units'] == exp_inv['available_units'] or bool(kept)},
                {'label': 'Units reserved by the agent', 'expected': exp_inv['reserved_units'], 'actual': inv['reserved_units'], 'ok': inv['reserved_units'] == exp_inv['reserved_units']},
                {'label': 'Independent human adjustments preserved (damaged units)', 'expected': exp_inv['damaged_units'], 'actual': inv['damaged_units'],
                 'ok': inv['damaged_units'] == exp_inv['damaged_units']},
            ]
            ok = all(v['ok'] for v in per_app.values()) and all(i['ok'] for i in invariants)
            return {'ok': ok, 'per_app': per_app, 'invariants': invariants, 'retained_paths': sorted(kept), 'expected_sellable': exp_inv['available_units'],
                    'actual_sellable': inv['available_units']}

    def _finish(self, rid):
        w = self.w
        with w.tx() as c:
            result = self.verify(rid)
            steps = [dict(r) for r in c.execute('SELECT status FROM rewind_steps WHERE rewind_id=?', (rid,))]
            retained = sum(1 for s in steps if s['status'] == 'retained')
            if not all(s['status'] in DONE_STEP for s in steps):
                return
            status = ('verified_with_exceptions' if retained else 'verified') if result['ok'] else 'verification_failed'
            rw = dict(c.execute('SELECT * FROM rewinds WHERE id=?', (rid,)).fetchone())
            c.execute('UPDATE rewinds SET status=?, verification=?, finished=? WHERE id=?', (status, js(result), w.now(), rid))
            if result['ok']:
                w.update_branch(rw['branch_id'], status='rewound', locked=0)
            w.record(actor_type='timemachine', actor_id='timemachine', app='timemachine', tool='rewind.verify', kind='rewind', branch_id=rw['branch_id'],
                     label=('Rewind verified against the checkpoint' + (f' with {retained} irreversible effect(s) retained' if retained else '')) if result['ok']
                     else 'Rewind finished but verification found differences', result=status, status='completed', meta={'rewind': rid})

    # -- reading -----------------------------------------------------------------------------------------------------
    def rewinds(self):
        with self.w.tx() as c:
            return [dict(r) for r in c.execute('SELECT * FROM rewinds ORDER BY rowid')]

    def status(self, rid=None):
        with self.w.tx() as c:
            row = c.execute('SELECT * FROM rewinds WHERE id=?', (rid,)).fetchone() if rid else c.execute('SELECT * FROM rewinds ORDER BY rowid DESC LIMIT 1').fetchone()
            if not row:
                return None
            rw = dict(row)
            steps = [dict(r) for r in c.execute('SELECT * FROM rewind_steps WHERE rewind_id=? ORDER BY ord', (rw['id'],))]
        counts = {}
        for s in steps:
            counts[s['status']] = counts.get(s['status'], 0) + 1
        plan = un(rw['plan']) or {}
        return {'id': rw['id'], 'branch_id': rw['branch_id'], 'checkpoint_id': rw['checkpoint_id'], 'status': rw['status'], 'created': rw['created'], 'finished': rw['finished'],
                'steps': steps, 'counts': counts, 'verification': un(rw['verification']), 'summary': plan.get('summary'), 'preserved': plan.get('preserved'),
                'error': (un(rw['summary']) or {}).get('error'), 'total': len(steps), 'settled': sum(1 for s in steps if s['status'] in DONE_STEP)}
