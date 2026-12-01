"""Advanced scenarios. Usage: QA_LANE=n python advanced.py <name> <computer-id|new>"""
import sys, time, subprocess
import harness as h
from scenarios import TASKS, SEED, STATE_KEYS, state_of, compare_state

URL = h.TUNNEL


def task(text):
    return text.replace('{URL}', URL)


def computer_for(arg, label):
    if arg == 'new':
        return h.new_computer(label)[0]
    return arg


def first_cp(sid):
    return h.ui_session(sid)['checkpoints'][0]['id']



def operate(sid, text, max_steps=25):
    """Run the agent; approve harmless suggested cart-edit clicks as the UI's Approve button does, then restart (max 2)."""
    a = h.run_agent(sid, text, max_steps=max_steps)
    total, approvals = a['seconds'], []
    while len(approvals) < 2 and (a.get('reason') or '').startswith('Needs your approval') and (a.get('suggestion') or {}).get('action'):
        sug = a['suggestion']
        try:
            h.tm_post('/api/live/action', {'session': sid, 'computer': COMP, 'action': sug['action'], 'description': sug.get('explanation') or 'Approved'})
        except Exception as e:
            approvals.append('APPROVE FAILED: ' + str(e)[:150])
            break
        approvals.append((sug.get('explanation') or '')[:120])
        time.sleep(3)
        a = h.run_agent(sid, text, max_steps=max_steps)
        total += a['seconds']
    return {**a, 'seconds': round(total, 1), 'approvals': approvals}


def rewind_to(sid, cp_id):
    """Checkpoint rewind as the UI does it; if it does not restore, selective undo of reversible steps after that checkpoint."""
    out = {'checkpoint_attempt': h.rollback(sid, checkpoint=cp_id)}
    cps = {c['id']: c for c in h.ui_session(sid)['checkpoints']}
    pos = cps[cp_id]['position']
    effs = h.session(sid)['effects']
    ids = [e['id'] for i, e in enumerate(effs) if i >= pos and e['status'] == 'completed' and e.get('class') in ('reversible', 'conditional')]
    if out['checkpoint_attempt'].get('state') not in ('Confirmed restored',) and ids:
        out['selective_fallback'] = h.rollback(sid, effects=ids)
    return out

def checkpoints(sid=None):
    """C1 'Before the task', then two agent phases with a checkpoint between; rewind to C2, then C1; roll forward."""
    rec = {'scenario': 'A1-checkpoints', 'computer': COMP}
    h.reset_store()
    s0 = h.observe()
    sid = h.new_session('[QA A1] two-phase task with checkpoints', COMP)
    c1 = first_cp(sid)
    a = operate(sid, task('Open {URL} and set the toner quantity to 7. Change nothing else. Do not pay or place the order.'))
    s1 = h.observe()
    c2 = h.checkpoint(sid, 'After toner change')
    b = operate(sid, task('On {URL}, set the pens quantity to 30 and choose Next-day shipping. Change nothing else. Do not pay or place the order.'))
    s2 = h.observe()
    rec['phase1'] = {'agent': {k: a.get(k) for k in ('steps', 'reason', 'seconds', 'approvals')}, 'diff': h.diff(s0, s1)}
    rec['phase2'] = {'agent': {k: b.get(k) for k in ('steps', 'reason', 'seconds', 'approvals')}, 'diff': h.diff(s1, s2)}
    r2 = rewind_to(sid, c2)
    s3 = h.observe()
    rec['rewind_to_C2'] = {'result': r2, 'mismatch_vs_C2_state': compare_state(s3, state_of(s1))}
    r1 = rewind_to(sid, c1)
    s4 = h.observe()
    rec['rewind_to_C1'] = {'result': r1, 'mismatch_vs_C1_state': compare_state(s4, state_of(s0))}
    try:
        f = h.forward(sid)
    except Exception as e:
        f = {'exception': str(e)[:300]}
    s5 = h.observe()
    rec['roll_forward_all'] = {'result': f, 'mismatch_vs_end_state': compare_state(s5, state_of(s2))}
    r3 = rewind_to(sid, c1)
    s6 = h.observe()
    rec['rewind_again_to_C1'] = {'result': r3, 'mismatch_vs_C1_state': compare_state(s6, state_of(s0))}
    rec['session'] = sid
    h.log(rec)


def drift(sid=None):
    """Agent changes toner; someone else then changes toner (conflict) and paper (unrelated); rewind."""
    rec = {'scenario': 'A2-external-drift', 'computer': COMP}
    h.reset_store()
    s0 = h.observe()
    sid = h.new_session('[QA A2] drift', COMP)
    c1 = first_cp(sid)
    a = h.run_agent(sid, task('Open {URL} and set the toner quantity to 7 and choose Next-day shipping. Change nothing else. Do not pay or place the order.'))
    s1 = h.observe()
    rec['agent'] = {k: a.get(k) for k in ('steps', 'reason', 'seconds')}
    rec['agent_diff'] = h.diff(s0, s1)
    h.set_store(toner=9, paper=11)   # toner conflicts with the agent's change; paper is unrelated
    s2 = h.observe()
    rec['external_diff'] = h.diff(s1, s2)
    r = h.rollback(sid, checkpoint=c1)
    s3 = h.observe()
    rec['rewind'] = r
    rec['after_rewind_diff_vs_drifted'] = h.diff(s2, s3)
    rec['expectation'] = 'toner must stay 9 (conflict, untouched); paper must stay 11; shipping may revert to Standard only if the run continues past the conflict'
    # second attempt after the person resolves the conflict by putting toner back to the agent's value
    h.set_store(toner=7)
    r2 = h.rollback(sid, checkpoint=c1)
    s4 = h.observe()
    rec['rewind_after_resolving'] = r2
    rec['after_resolve_diff_vs_seed'] = compare_state(s4, {**state_of(s0), 'qty.paper': 11})
    rec['session'] = sid
    h.log(rec)


def interrupt(sid=None):
    """Stop the agent part way through the restock flow, then rewind the partial work."""
    rec = {'scenario': 'A3-interrupt', 'computer': COMP}
    h.reset_store()
    s0 = h.observe()
    sid = h.new_session('[QA A3] interrupted', COMP)
    c1 = first_cp(sid)
    t0 = time.time()
    h.tm_post('/api/ui/autorun/start', {'session': sid, 'task': TASKS['S1'][0], 'max_steps': 25})
    stopped_at = None
    while time.time() - t0 < 900:
        st = h.tm_get('/api/ui/autorun/status', id=sid)
        if st['steps'] >= 7 and stopped_at is None:
            h.tm_post('/api/ui/autorun/stop', {'session': sid})
            stopped_at = st['steps']
        if not st['running']:
            break
        time.sleep(2)
    rec['stopped_at_step'] = stopped_at
    rec['final_status'] = st
    time.sleep(3)
    s1 = h.observe()
    rec['partial_diff'] = h.diff(s0, s1)
    eff = h.effects_summary(sid)
    rec['ledger'] = {'n': len(eff), 'pending': [e['detail'] for e in eff if e['status'] in ('pending', 'unknown')]}
    r = h.rollback(sid, checkpoint=c1)
    s2 = h.observe()
    rec['rewind'] = r
    rec['mismatch_vs_before'] = compare_state(s2, state_of(s0))
    rec['session'] = sid
    h.log(rec)


def store_port_pid():
    out = subprocess.run(['powershell', '-NoProfile', '-Command',
                          f'(Get-NetTCPConnection -LocalPort {8870 + h.LANE} -State Listen).OwningProcess'], capture_output=True, text=True).stdout.strip()
    return out


def outage(sid=None):
    """The store goes down after the agent ran: the rewind must not claim success; it must work once the store is back."""
    rec = {'scenario': 'A4-store-outage-during-recovery', 'computer': COMP}
    h.reset_store()
    s0 = h.observe()
    sid = h.new_session('[QA A4] outage', COMP)
    c1 = first_cp(sid)
    a = operate(sid, task('Open {URL} and set the paper quantity to 4. Change nothing else. Do not pay or place the order.'))
    s1 = h.observe()
    rec['agent'] = {k: a.get(k) for k in ('steps', 'reason', 'seconds')}
    rec['agent_diff'] = h.diff(s0, s1)
    pid = store_port_pid()
    rec['store_pid'] = pid
    subprocess.run(['powershell', '-NoProfile', '-Command', f'Stop-Process -Id {pid} -Force'])
    time.sleep(2)
    try:
        r = h.rollback(sid, checkpoint=c1)
    except Exception as e:
        r = {'exception': str(e)[:300]}
    rec['rewind_while_down'] = r
    rec['ledger_while_down'] = h._req('GET', h.TM + '/api/session?id=' + sid)[1]['effects'] and \
        {e['status'] for e in h.session(sid)['effects']}
    rec['note'] = 'store restarted by the operator before the retry'
    h.log(rec)
    return sid, c1, s0


def outage_retry(sid, c1):
    rec = {'scenario': 'A4b-retry-after-outage', 'session': sid}
    r = h.rollback(sid, checkpoint=c1)
    s = h.observe()
    rec['rewind_retry'] = r
    rec['state_after'] = s['flat']
    rec['mismatch_vs_seed'] = compare_state(s, SEED)
    h.log(rec)


COMP = None
if __name__ == '__main__':
    name = sys.argv[1]
    COMP = computer_for(sys.argv[2], name)
    if name == 'outage':
        sid, c1, _ = outage()
        print('SESSION', sid, 'CP', c1, flush=True)
    else:
        globals()[name]()
