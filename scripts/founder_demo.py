"""Prepare and evidence the founder demonstration. Reads keys from .env; never prints them.

python scripts/founder_demo.py check                 which keys and services are present (no network calls)
python scripts/founder_demo.py prepare DATA_DIR      reset the Northwind store to its seed cart, create a clean, empty
                                                    Time Machine data folder, and add two SIMULATED backup scenarios
python scripts/founder_demo.py snapshot LABEL        read the store's cart, outbox, payments and orders straight from the
                                                    store's admin API (not through Time Machine) and save them as
                                                    film/evidence-LABEL.json
python scripts/founder_demo.py diff LABEL_A LABEL_B  compare two snapshots field by field

The snapshot is the independent evidence in the demo: it bypasses Time Machine's own records and reads the store
directly, so "restored" can be checked without trusting the tool that claims it.
"""
import json
import os
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
ENV = ROOT / '.env'
if ENV.exists():
    for line in ENV.read_text(encoding='utf-8-sig').splitlines():
        if '=' in line and not line.lstrip().startswith('#'):
            k, v = line.split('=', 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
FILM = Path(os.environ.get('TM_FILM_DIR', ROOT / 'film'))
KEYS = ('MARITIME_API_KEY', 'OPENROUTER_API_KEY', 'STORE_URL', 'STORE_ADMIN_TOKEN')


def store(method, path, body=None):
    url = os.environ['STORE_URL'].rstrip('/') + path
    req = urllib.request.Request(url, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={'X-Store-Token': os.environ['STORE_ADMIN_TOKEN'], 'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.load(r)


def check():
    missing = [k for k in KEYS if not os.environ.get(k, '').strip()]
    for k in KEYS:
        print(f'{k:20} {"set" if k not in missing else "MISSING"}')
    if missing:
        print('\nThe live part of the demo needs every key above. The simulated scenarios work without them.')
    return not missing


def prepare(data_dir):
    folder = Path(data_dir)
    if folder.exists() and any(folder.iterdir()):
        sys.exit(f'{folder} is not empty. Use a new folder so the demo starts with no old test sessions.')
    folder.mkdir(parents=True, exist_ok=True)
    if check():
        store('POST', '/api/reset')
        snapshot('0-seed')
    import demo
    from branches import Branches
    from compensations import Compensations
    from core import Store
    from sessions import Sessions
    sessions = Sessions(Store(folder))
    branches = Branches(sessions.store, sessions)
    for scenario in ('workplace', 'irreversible'):   # backups for the dependency graph and the irreversible dialog; labelled Simulated
        demo.play(sessions, branches, scenario, Compensations(sessions.store, sessions))
    print(f'\nReady. Start the server on this folder:\n  $env:TIME_MACHINE_DATA="{folder.resolve()}"; $env:NO_BROWSER="1"; python server.py')
    print('Two SIMULATED backup sessions were added. The real session is created live with "Start live task".')


def snapshot(label):
    FILM.mkdir(parents=True, exist_ok=True)
    out = {k: store('GET', '/api/' + k) for k in ('cart', 'outbox', 'payments', 'orders')}
    path = FILM / f'evidence-{label}.json'
    path.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding='utf-8')
    cart = out['cart']
    print(f'{label}: read directly from the store admin API, saved to {path}')
    print(json.dumps({'items': {i.get('id') or i.get('sku') or i.get('name'): i.get('qty') for i in cart.get('items', [])},
                      'shipping': cart.get('shipping'), 'address': cart.get('address'), 'total': cart.get('total'),
                      'outbox': len(out['outbox']), 'payments': len(out['payments']), 'orders': len(out['orders'])}, indent=1, ensure_ascii=False))


def flat(value, prefix=''):
    if isinstance(value, dict):
        return {k2: v2 for k, v in value.items() for k2, v2 in flat(v, f'{prefix}{k}.').items()}
    if isinstance(value, list):
        return {k2: v2 for i, v in enumerate(value) for k2, v2 in flat(v, f'{prefix}{i}.').items()}
    return {prefix.rstrip('.'): value}


def diff(a, b):
    left = flat(json.loads((FILM / f'evidence-{a}.json').read_text(encoding='utf-8')))
    right = flat(json.loads((FILM / f'evidence-{b}.json').read_text(encoding='utf-8')))
    changed = sorted(k for k in left.keys() | right.keys() if left.get(k) != right.get(k))
    print(f'{len(changed)} field(s) differ between {a} and {b}' + (':' if changed else ' — identical.'))
    for k in changed:
        print(f'  {k}: {left.get(k)!r} -> {right.get(k)!r}')


if __name__ == '__main__':
    cmd, args = (sys.argv[1] if len(sys.argv) > 1 else 'check'), sys.argv[2:]
    {'check': lambda: check(), 'prepare': lambda: prepare(*args), 'snapshot': lambda: snapshot(*args), 'diff': lambda: diff(*args)}[cmd]()
