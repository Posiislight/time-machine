"""MCP proxy path against the real Maritime MCP server. Usage: python mcp_test.py <computer-id> <label>"""
import json, sys, time, urllib.request
sys.path.insert(0, r'C:\Users\adele\time-machine')
import connections
from mcp_client import McpClient
import harness as h

COMP, LABEL = sys.argv[1], sys.argv[2]
conn = connections.load(h.QA / 'connections.json')
up = conn['upstreams']['maritime']
direct = McpClient(up['url'], up.get('headers'))   # independent observer: bypasses Time Machine


def text(res):
    return '\n'.join(b.get('text', '') for b in (res or {}).get('content') or [] if b.get('type') == 'text')


def rpc(method, params=None, sid=None, mid=[0]):
    mid[0] += 1
    body = json.dumps({'jsonrpc': '2.0', 'id': mid[0], 'method': method, 'params': params or {}}).encode()
    hdr = {'Content-Type': 'application/json', 'X-Local-Token': h.ENV['TM_TOKEN']}
    if sid:
        hdr['Mcp-Session-Id'] = sid
    req = urllib.request.Request(h.TM + '/mcp', data=body, headers=hdr, method='POST')
    t = time.time()
    with urllib.request.urlopen(req, timeout=180) as r:
        return json.loads(r.read() or b'null'), r.headers.get('Mcp-Session-Id'), round(time.time() - t, 2)


def read_direct(path):
    try:
        return text(direct.call_tool('read_file', {'computer_id': COMP, 'path': path}))[:200]
    except Exception as e:
        return 'ERR ' + str(e)[:200]


rec = {'scenario': 'M1-mcp-proxy-maritime', 'label': LABEL, 'computer': COMP}
path = f'/home/desk/qa_tm_{LABEL}.txt'
known = {x['id'] for x in h.tm_get('/api/sessions')['sessions']}
init, agent, _ = rpc('initialize', {'protocolVersion': '2025-06-18'})
sid = [x['id'] for x in h.tm_get('/api/sessions')['sessions'] if x['id'] not in known][0]
rec['tm_session'] = sid
rec['before'] = read_direct(path)
lat = {}
r1, _, lat['write_v1'] = rpc('tools/call', {'name': 'write_file', 'arguments': {'computer_id': COMP, 'path': path, 'content': 'version one'}}, agent)
rec['after_v1'] = read_direct(path)
r2, _, lat['write_v2'] = rpc('tools/call', {'name': 'write_file', 'arguments': {'computer_id': COMP, 'path': path, 'content': 'version two'}}, agent)
rec['after_v2'] = read_direct(path)
r3, _, lat['run_shell'] = rpc('tools/call', {'name': 'run_shell', 'arguments': {'computer_id': COMP, 'command': f'echo shell-side-effect > /home/desk/qa_shell_{LABEL}.txt'}}, agent)
rec['shell_result'] = (r3.get('result') or {}).get('isError'), text(r3.get('result'))[:200]
rec['shell_file'] = read_direct(f'/home/desk/qa_shell_{LABEL}.txt')
rec['latency_s'] = lat
eff = h.session(sid)['effects']
rec['ledger'] = [{'tool': e.get('tool'), 'status': e['status'], 'class': e.get('class'), 'category': e.get('category'), 'source': e.get('source')} for e in eff]
cps = h.ui_session(sid)['checkpoints']
rec['checkpoints'] = [c['label'] for c in cps]
# rewind to just after the first write: expect "version one" back
after_first = cps[1]['id'] if len(cps) > 1 else None
plan = h.tm_post('/api/recovery/plan', {'session': sid, 'checkpoint': after_first})
rec['plan_to_after_first_write'] = {'blocked': plan.get('blocked'), 'reasons': plan.get('reasons'), 'steps': [(s.get('source'), s.get('best_outcome'), s['detail'][:60]) for s in plan['steps']], 'kept': len(plan.get('kept', []))}
if not plan.get('blocked'):
    t = time.time()
    try:
        run = h.tm_post('/api/recovery/run', {'session': sid, 'receipt': plan['receipt'], 'checkpoint': after_first, 'approvals': [s['id'] for s in plan['steps'] if s.get('needs_approval')]})
        rec['run_to_after_first_write'] = {'state': run.get('state'), 'steps': [(s['state'], (s.get('evidence') or '')[:100]) for s in run['steps']], 'seconds': round(time.time() - t, 1)}
    except Exception as e:
        rec['run_to_after_first_write'] = {'exception': str(e)[:300]}
rec['file_after_rewind1'] = read_direct(path)
# rewind to the start (Agent connected): the file did not exist
plan = h.tm_post('/api/recovery/plan', {'session': sid, 'checkpoint': cps[0]['id']})
rec['plan_to_start'] = {'blocked': plan.get('blocked'), 'reasons': plan.get('reasons'), 'steps': [(s.get('source'), s.get('best_outcome'), s['detail'][:60]) for s in plan['steps']], 'kept': len(plan.get('kept', []))}
if not plan.get('blocked'):
    try:
        run = h.tm_post('/api/recovery/run', {'session': sid, 'receipt': plan['receipt'], 'checkpoint': cps[0]['id'], 'approvals': [s['id'] for s in plan['steps'] if s.get('needs_approval')]})
        rec['run_to_start'] = {'state': run.get('state'), 'steps': [(s['state'], (s.get('evidence') or '')[:100]) for s in run['steps']]}
    except Exception as e:
        rec['run_to_start'] = {'exception': str(e)[:300]}
rec['file_after_rewind_to_start'] = read_direct(path)
rec['shell_file_after_rewind_to_start'] = read_direct(f'/home/desk/qa_shell_{LABEL}.txt')
h.log(rec)
