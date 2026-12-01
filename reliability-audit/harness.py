"""QA harness: drives an isolated Time Machine instance over HTTP and observes the Northwind store independently."""
import json, os, time, urllib.request, urllib.error, base64
from pathlib import Path

QA = Path(__file__).resolve().parent
ENV = dict(l.split('=', 1) for l in (QA / 'env.qa').read_text().split() if '=' in l)
LANE = int(os.environ.get('QA_LANE', '0'))
TM = f'http://127.0.0.1:{8865 + LANE}'
STORE = f'http://127.0.0.1:{8870 + LANE}'
STORE_FILE = QA / ('qa-store.json' if LANE == 0 else f'qa-store-{LANE}.json')
RESULTS = QA / 'results.jsonl'
_T = QA / ('tunnel.url' if LANE == 0 else f'tunnel{LANE}.url')
TUNNEL = _T.read_text().strip() if _T.exists() else None


def _req(method, url, body=None, headers=None, timeout=90):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, method=method, headers={'Content-Type': 'application/json', **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw)
        except ValueError:
            return e.code, {'raw': raw[:300].decode('utf-8', 'replace')}


def tm_get(path, **q):
    from urllib.parse import urlencode
    s, b = _req('GET', TM + path + ('?' + urlencode(q) if q else ''))
    if s != 200:
        raise RuntimeError(f'GET {path} -> {s} {b}')
    return b


def tm_post(path, body, ok=(200,)):
    s, b = _req('POST', TM + path, body, {'X-Local-Token': ENV['TM_TOKEN']})
    if s not in ok:
        raise RuntimeError(f'POST {path} -> {s} {b}')
    return b


def store_api(method, path, body=None):
    return _req(method, STORE + path, body, {'X-Store-Token': ENV['STORE_TOKEN']})


def observe():
    """Independent view of the store: admin API plus the raw JSON file on disk."""
    _, cart = store_api('GET', '/api/cart')
    _, outbox = store_api('GET', '/api/outbox')
    _, payments = store_api('GET', '/api/payments')
    _, orders = store_api('GET', '/api/orders')
    raw = json.loads(STORE_FILE.read_text())
    flat = {f"qty.{i['id']}": i['qty'] for i in cart['items']}
    flat.update({k: cart[k] for k in ('shipping', 'address', 'coupon', 'subtotal', 'total')})
    flat.update({'outbox': len(outbox), 'payments': len(payments), 'orders': len(orders)})
    assert raw['qty'] == {i['id']: i['qty'] for i in cart['items']}, 'API and file disagree'
    return {'flat': flat, 'outbox': outbox, 'payments': payments, 'orders': orders}


def diff(a, b):
    return {k: [a['flat'].get(k), b['flat'].get(k)] for k in sorted(set(a['flat']) | set(b['flat'])) if a['flat'].get(k) != b['flat'].get(k)}


def reset_store():
    s, _ = store_api('POST', '/api/reset')
    assert s == 200


def set_store(**qty_and_fields):
    """Simulate someone else changing the store (external drift)."""
    for k, v in qty_and_fields.items():
        if k in ('paper', 'toner', 'pens'):
            store_api('PATCH', '/api/cart/items/' + k, {'qty': v})
        elif k == 'shipping':
            store_api('PUT', '/api/cart/shipping', {'method': v})
        elif k == 'address':
            store_api('PUT', '/api/cart/address', {'name': v, 'notify': False})


def new_computer(tag):
    t = time.time()
    c = tm_post('/api/live/create', {'user': f'qa-audit-{tag}-{int(t)}', 'os': 'linux'})
    cid = c.get('id') or c.get('computerId') or c.get('computer_id')
    with (QA / 'computers.txt').open('a') as f:
        f.write(f'{cid} {tag} lane{LANE}' + chr(10))
    return cid, round(time.time() - t, 1), c


def new_session(title, computer):
    return tm_post('/api/session/task', {'title': title[:120], 'computer': computer})['id']


def checkpoint(sid, label):
    return tm_post('/api/session/checkpoint', {'session': sid, 'label': label})['id']


def run_agent(sid, task, max_steps=25, timeout=1500, poll=3, on_step=None):
    t = time.time()
    tm_post('/api/ui/autorun/start', {'session': sid, 'task': task, 'max_steps': max_steps})
    last = None
    while time.time() - t < timeout:
        st = tm_get('/api/ui/autorun/status', id=sid)
        if on_step and st['steps'] != (last or {}).get('steps'):
            on_step(st)
        last = st
        if not st['running']:
            break
        time.sleep(poll)
    else:
        tm_post('/api/ui/autorun/stop', {'session': sid})
        last = {**(last or {}), 'reason': 'QA TIMEOUT'}
    return {**last, 'seconds': round(time.time() - t, 1)}


def session(sid):
    return tm_get('/api/session', id=sid)


def ui_session(sid):
    return tm_get('/api/ui/session', id=sid)


def effects_summary(sid):
    out = []
    for e in session(sid)['effects']:
        out.append({'id': e['id'], 'status': e['status'], 'class': e.get('class'), 'detail': e['detail'][:90],
                    'changed': e.get('changed'), 'source': e.get('source')})
    return out


def rollback(sid, checkpoint=None, effects=None, approvals=(), timeout=300):
    t = time.time()
    q = {'id': sid}
    if checkpoint:
        q['checkpoint'] = checkpoint
    if effects:
        q['effects'] = ','.join(effects)
    prev = tm_get('/api/ui/rollback/preview', **q)
    plan = prev['plan']
    if plan.get('blocked'):
        return {'blocked': True, 'reasons': plan.get('reasons'), 'preview': prev['view']['counts'], 'seconds': round(time.time() - t, 1)}
    body = {'session': sid, 'receipt': plan['receipt'], 'approvals': list(approvals)}
    if checkpoint:
        body['checkpoint'] = checkpoint
    if effects:
        body['effects'] = list(effects)
    tm_post('/api/ui/recovery/start', body)
    while time.time() - t < timeout:
        r = tm_get('/api/ui/recovery/result', id=sid)
        if not r['running']:
            break
        time.sleep(1)
    res = r.get('result') or {}
    return {'blocked': False, 'error': r.get('error'), 'state': res.get('state'),
            'steps': [(s.get('state'), (s.get('evidence') or '')[:120]) for s in res.get('steps', [])],
            'kept': len(plan.get('kept', [])), 'planned': len(plan.get('steps', [])), 'preview': prev['view']['counts'],
            'seconds': round(time.time() - t, 1)}


def forward(sid, checkpoint=None, effects=None, timeout=300):
    t = time.time()
    q = {'id': sid}
    if checkpoint:
        q['checkpoint'] = checkpoint
    if effects:
        q['effects'] = ','.join(effects)
    prev = tm_get('/api/ui/forward/preview', **q)
    plan = prev['plan']
    if plan.get('blocked'):
        return {'blocked': True, 'reasons': plan['reasons']}
    body = {'session': sid, 'receipt': plan['receipt']}
    if checkpoint:
        body['checkpoint'] = checkpoint
    if effects:
        body['effects'] = list(effects)
    tm_post('/api/ui/forward/start', body)
    while time.time() - t < timeout:
        r = tm_get('/api/ui/forward/result', id=sid)
        if not r['running']:
            break
        time.sleep(1)
    res = r.get('result') or {}
    return {'blocked': False, 'error': r.get('error'), 'state': res.get('state'),
            'steps': [(s.get('state'), (s.get('evidence') or '')[:120]) for s in res.get('steps', [])], 'seconds': round(time.time() - t, 1)}


def screenshot(sid, path):
    f = tm_get('/api/ui/live/frame', id=sid)
    if f.get('image'):
        Path(path).write_bytes(base64.b64decode(f['image']))
    return f.get('connected'), f.get('reason')


def chat(sid):
    return [(c['role'], c['text'][:200]) for c in ui_session(sid)['chat']]


def log(record):
    record['at'] = time.strftime('%Y-%m-%dT%H:%M:%S'); record['lane'] = LANE
    with RESULTS.open('a', encoding='utf-8') as f:
        f.write(json.dumps(record, default=str) + '\n')
    print(json.dumps(record, default=str, indent=1)[:6000], flush=True)
