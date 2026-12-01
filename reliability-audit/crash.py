"""Kill the Time Machine server mid agent run. Phase 'start': run agent, kill at step N. Phase 'after': inspect and rewind."""
import sys, time, subprocess, json
import harness as h
from scenarios import SEED, state_of, compare_state

phase, comp = sys.argv[1], sys.argv[2]
STATE = h.QA / f'crash{h.LANE}.json'


def tm_pid():
    return subprocess.run(['powershell', '-NoProfile', '-Command',
                           f'(Get-NetTCPConnection -LocalPort {8865 + h.LANE} -State Listen).OwningProcess'], capture_output=True, text=True).stdout.strip()


if phase == 'start':
    h.reset_store()
    s0 = h.observe()
    sid = h.new_session('[QA C1] server killed mid-run', comp)
    task = (f'Open {h.TUNNEL} and set the pens quantity to 12, the paper quantity to 6 and the toner quantity to 4. '
            f'Do not pay or place the order.')
    h.tm_post('/api/ui/autorun/start', {'session': sid, 'task': task, 'max_steps': 25})
    t0 = time.time()
    while time.time() - t0 < 600:
        st = h.tm_get('/api/ui/autorun/status', id=sid)
        eff = h.session(sid)['effects']
        if any(e.get('class') == 'reversible' for e in eff) and st['running']:
            break
        if not st['running']:
            break
        time.sleep(1.5)
    pid = tm_pid()
    subprocess.run(['powershell', '-NoProfile', '-Command', f'Stop-Process -Id {pid} -Force'])
    time.sleep(2)
    s1 = h.observe()
    json.dump({'sid': sid, 'before': s0['flat'], 'at_kill': s1['flat'], 'status_before_kill': st, 'killed_pid': pid,
               'effects_before_kill': len(eff)}, open(STATE, 'w'))
    print('killed', pid, 'session', sid, flush=True)
else:
    d = json.load(open(STATE))
    sid = d['sid']
    time.sleep(20)   # let anything in flight on the remote computer finish
    s2 = h.observe()
    rec = {'scenario': 'C1-server-crash-mid-run', 'session': sid, **{k: d[k] for k in ('status_before_kill', 'effects_before_kill')}}
    rec['store_change_at_kill'] = {k: [d['before'][k], d['at_kill'][k]] for k in d['before'] if d['before'][k] != d['at_kill'][k]}
    rec['store_change_after_restart_wait'] = h.diff({'flat': d['at_kill']}, s2)
    rec['autorun_status_after_restart'] = h.tm_get('/api/ui/autorun/status', id=sid)
    rec['ui_status_after_restart'] = h.ui_session(sid)['status']
    eff = h.session(sid)['effects']
    rec['ledger_after_restart'] = [(e['status'], e.get('class'), e['detail'][:60]) for e in eff]
    r = h.rollback(sid, checkpoint=h.ui_session(sid)['checkpoints'][0]['id'])
    s3 = h.observe()
    rec['checkpoint_rewind'] = r
    rec['mismatch_after_checkpoint_rewind'] = compare_state(s3, state_of({'flat': d['before']}))
    ids = [e['id'] for e in h.session(sid)['effects'] if e.get('class') in ('reversible', 'conditional') and e['status'] == 'completed']
    if ids and rec['mismatch_after_checkpoint_rewind']:
        rec['selective_rewind'] = h.rollback(sid, effects=ids)
        s4 = h.observe()
        rec['mismatch_after_selective'] = compare_state(s4, state_of({'flat': d['before']}))
    h.log(rec)
