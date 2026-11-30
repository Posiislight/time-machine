"""The Northwind Supply story on the Maritime computer: record, settle, then selectively undo one action.

python scripts/store_demo.py store1   resets the store, then the agent changes quantity, address and shipping and fails at the card
python scripts/store_demo.py store2   checkpoints and prints the undo preview for the quantity change
python scripts/store_demo.py store3   undoes the quantity change and its dependent address change; prints the verifications

Needs TM_COMPUTER, STORE_URL and STORE_ADMIN_TOKEN in .env, and the Time Machine server running.
The browser is driven by keyboard (find a label, Tab into its field), so no screen coordinates are assumed.
"""
import json, os, sys, time, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / 'scripts'))
for l in (ROOT / '.env').read_text(encoding='utf-8-sig').splitlines():
    if '=' in l and not l.lstrip().startswith('#'):
        k, v = l.split('=', 1); os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
from live import Live
from store.model import DECLINED_CARD   # the store's own always-declined test card
from tm import call

CID = os.environ['TM_COMPUTER']
STORE = os.environ['STORE_URL'].rstrip('/')
TOKEN = os.environ['STORE_ADMIN_TOKEN']
FILM = Path(os.environ.get('TM_FILM_DIR', ROOT / 'film')); FILM.mkdir(parents=True, exist_ok=True)
STATE = FILM / 'store_state.json'
CART = {'source': 'store', 'target': {'paths': ['cart']}}
CART_AND_OUTBOX = {'source': 'store', 'target': {'paths': ['cart', 'outbox']}}


def state(**kw):
    s = json.loads(STATE.read_text()) if STATE.exists() else {}
    s.update(kw); STATE.write_text(json.dumps(s)); return s


def admin(method, path, body=None):
    req = urllib.request.Request(STORE + path, data=None if body is None else json.dumps(body).encode(), method=method,
                                 headers={'X-Store-Token': TOKEN, 'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.load(r)


def run(actions):
    from workspace import segments
    for part in segments(actions):
        Live().batch(CID, part)


def open_store():
    return [{'action': 'key', 'text': 'ctrl+l'}, {'action': 'type', 'text': STORE + '/\n'}, {'action': 'wait', 'duration': 5}]


def field(label):
    """Focus the form control that follows `label` on the page: find the text, close find, Tab once."""
    return [{'action': 'key', 'text': 'ctrl+f'}, {'action': 'type', 'text': label}, {'action': 'wait', 'duration': 1},
            {'action': 'key', 'text': 'Escape'}, {'action': 'key', 'text': 'Tab'}]


def fill(label, text):
    return field(label) + [{'action': 'key', 'text': 'ctrl+a'}, {'action': 'type', 'text': text + '\n'}, {'action': 'wait', 'duration': 4}]


def choose(label, option):
    # typing the option's first letters selects it in a focused <select>; Tab to the button, Enter submits
    return field(label) + [{'action': 'type', 'text': option}, {'action': 'key', 'text': 'Tab'},
                           {'action': 'key', 'text': 'Return'}, {'action': 'wait', 'duration': 4}]


def effect(sid, key):
    return {e['operation_key']: e for e in call('GET', '/api/session?id=' + sid)['effects']}[key]['id']


def do(sid, description, kind, key, probe, depends_on=None):
    r = call('POST', '/api/session/do', {'session': sid, 'description': description, 'kind': kind, 'key': key,
                                         'actions': None, 'probe': probe, 'depends_on': depends_on})
    assert 'id' in r, r
    return r['id']


def settle(sid, eid):
    r = call('POST', '/api/session/settle', {'session': sid, 'effect': eid})
    print('settled', json.dumps(r)[:400])


def step(name):
    s = state()
    if name == 'store1':
        admin('POST', '/api/reset')
        run(open_store()); time.sleep(2)
        sid = call('POST', '/api/session/task', {'title': 'Reorder office supplies', 'computer': CID})['id']; state(store=sid)
        # each action settles at once: the probes read the same cart, so a late settle would blame the wrong action
        eid = do(sid, 'Changed copy paper quantity from 10 to 100', 'change', 'qty', CART)
        run(fill('Quantity for Copy paper', '100')); settle(sid, eid)
        eid = do(sid, 'Changed the delivery address to Warehouse B', 'change', 'addr', CART_AND_OUTBOX, ['qty'])
        run(choose('Delivery address', 'Warehouse B')); settle(sid, eid)
        eid = do(sid, 'Switched to next-day shipping', 'change', 'ship', CART)
        run(choose('Shipping method', 'Next-day')); settle(sid, eid)
        eid = do(sid, 'Paid by card', 'payment', 'card', CART)
        run(fill('Card number', DECLINED_CARD))
        last = (admin('GET', '/api/payments') or [{}])[-1]
        if last.get('charged') is False:   # evidence from the store's own record, not from the screen
            call('POST', '/api/session/reconcile', {'session': sid, 'effect': eid, 'status': 'not_completed',
                                                    'evidence': 'Northwind Supply: card declined, nothing charged'})
        else:
            print('The card step did not record a decline; leaving it pending:', last)
    elif name == 'store2':
        sid = s['store']
        call('POST', '/api/session/checkpoint', {'session': sid, 'label': 'Agent stopped at the card step'})
        plan = call('POST', '/api/session/undo/preview', {'session': sid, 'effect': effect(sid, 'qty')})
        state(receipt=plan.get('receipt'))
        for e in plan.get('effects', []):
            mark = 'undo' if e['id'] in plan['order'] else 'kept' if e['id'] in plan['kept'] else '-'
            print(f"{mark:5} {e['detail']}  [{e['class']}, {e['tier']}]  changed: {e.get('changed')}")
        print('blocked:', plan.get('blocked'), plan.get('reasons'))
    elif name == 'store3':
        sid = s['store']
        plan = call('POST', '/api/session/undo/preview', {'session': sid, 'effect': effect(sid, 'qty')})
        result = call('POST', '/api/session/undo', {'session': sid, 'effect': effect(sid, 'qty'), 'receipt': plan['receipt'], 'acknowledge': True})
        print(json.dumps(result, indent=1)[:2000])
        import probes
        for v in call('GET', '/api/session?id=' + sid).get('verifications', []):
            print(f"{v['result']:11} {probes.evidence(v['source'], v['detail'] or [])}")
        run(open_store())


if __name__ == '__main__':
    step(sys.argv[1])
