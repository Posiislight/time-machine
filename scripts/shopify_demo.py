"""Set up and run the Shopify demo. Reads keys from .env; never prints them.

python scripts/shopify_demo.py check     can Time Machine read the shop? lists its products and prices (changes nothing)
python scripts/shopify_demo.py reset     put the three demo products back to their starting prices
python scripts/shopify_demo.py login     open Shopify on the demo's Maritime computer and print a link where YOU sign in
python scripts/shopify_demo.py start     start the agent on that computer (Time Machine must be running)

The demo computer is kept between runs, so you sign in to Shopify once. Time Machine never sees or types your password.
"""
import json
import os
from decimal import Decimal
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def load_env():
    """Only when run as a script: importing this file (the tests do) must not put the real keys in the environment."""
    if (ROOT / '.env').exists():
        for line in (ROOT / '.env').read_text(encoding='utf-8-sig').splitlines():
            if '=' in line and not line.lstrip().startswith('#'):
                k, v = line.split('=', 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


import probes
import shopify_probe
from live import Live
from mcp_client import McpClient

KEYS = ('SHOPIFY_STORE', 'SHOPIFY_CLIENT_ID', 'SHOPIFY_CLIENT_SECRET', 'MARITIME_API_KEY', 'OPENROUTER_API_KEY')
USER = shopify_probe.COMPUTER_USER
# handle: (name, starting price, what the agent is told). The first one is the planted mistake: 10% off 349.00 is 314.10.
DEMO = {'espresso-machine': ('Espresso Machine', '349.00', '31.41'), 'burr-grinder': ('Burr Grinder', '129.00', '116.10'),
        'pour-over-kettle': ('Pour-over Kettle', '79.00', '71.10')}


def shop():
    missing = [k for k in KEYS[:3] if not os.environ.get(k, '').strip()]
    if missing:
        sys.exit('Add these to .env first: ' + ', '.join(missing))
    return probes.registry()['shopify']


def price_keys(snapshot):
    """{handle: snapshot key} for the demo products; stops with a clear message when one is missing."""
    found = {k.split(':')[4]: k for k in snapshot if k.startswith('shopify:variant:') and k.endswith(':price')}
    missing = [DEMO[h][0] for h in DEMO if h not in found]
    if missing:
        sys.exit('Add these products in Shopify (no variants): ' + ', '.join(missing))
    return {h: found[h] for h in DEMO}


def same_price(a, b):
    """349.0 and 349.00 are the same price."""
    try:
        return Decimal(str(a)) == Decimal(str(b))
    except Exception:
        return str(a) == str(b)


def check():
    for k in KEYS:
        print(f'{k:22} {"set" if os.environ.get(k, "").strip() else "MISSING"}')
    snapshot = shop().read({})
    for handle, key in price_keys(snapshot).items():
        print(f'{DEMO[handle][0]:22} {snapshot[key]}' + ('' if same_price(snapshot[key], DEMO[handle][1]) else f'   (starts at {DEMO[handle][1]}: run reset)'))
    print(f'{"Orders visible":22} {sum(k.startswith("shopify:order:") for k in snapshot)}')


def reset():
    adapter = shop()
    keys = price_keys(adapter.read({}))
    adapter.restore({}, {key: DEMO[h][1] for h, key in keys.items()}, {})
    now = adapter.read({})
    wrong = [DEMO[h][0] for h, key in keys.items() if not same_price(now[key], DEMO[h][1])]
    sys.exit('Shopify did not take the starting price for: ' + ', '.join(wrong)) if wrong else print('Starting prices are back.')


def computer():
    found = Live().create(USER, 'linux')   # Maritime keeps one persistent computer per user name
    return found.get('id') or found.get('computerId') or found.get('computer_id') or sys.exit('Maritime returned no computer ID')


def task(admin):
    names = {h: n for h, (n, _, _) in DEMO.items()}
    order = ('pour-over-kettle', 'burr-grinder', 'espresso-machine')   # the order the products are listed in, so "next product" is the right one
    prices = ', '.join(f'{names[h]} to {DEMO[h][2]}' for h in order)
    return (f'Open {admin} and change three product prices: {prices}. The list shows them in that order: click the first one, {names[order[0]]}. '
            'For each product: triple-click the number in its Price box and give the new number as the text of that same triple_click action '
            '(it selects the number and types over it in one step). An "Unsaved changes" bar then appears at the top of the page: click its Save button, and wait until it is saved. '
            'Then click the down arrow at the top right of the page to go to the next product. '
            'Change nothing else.')


def login():
    cid = computer()
    for step in ({'action': 'key', 'text': 'ctrl+l'}, {'action': 'type', 'text': 'https://admin.shopify.com\n'}):   # Linux computers have no open_url
        Live().action(cid, step)
    mcp = McpClient('https://mcp.maritime.sh/mcp', {'Authorization': 'Bearer ' + os.environ['MARITIME_API_KEY']})
    said = mcp.call_tool('request_takeover', {'computer_id': cid, 'reason': 'Sign in to Shopify for the demo', 'wait': False})
    text = '\n'.join(b.get('text', '') for b in said.get('content') or [] if isinstance(b, dict))
    link = re.search(r'https://[^\s"\'<>\\]+', text)
    print('Computer: ' + cid)
    print('Open this link, pass the human check, sign in to Shopify yourself, then hand the computer back:\n' + link.group(0) if link else text)


def start():
    adapter = shop()
    base = f"http://127.0.0.1:{os.environ.get('TIME_MACHINE_PORT') or 8765}"

    def call(path, body=None, token=''):
        req = urllib.request.Request(base + path, data=None if body is None else json.dumps(body).encode(),
                                     headers={'Content-Type': 'application/json', 'X-Local-Token': token})
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                return json.load(r)
        except urllib.error.HTTPError as error:
            sys.exit('Time Machine: ' + str(json.load(error).get('error')))
        except urllib.error.URLError:
            sys.exit(f'Time Machine is not running on {base}')
    reset()
    live, cid = Live(), computer()
    for key in ('ctrl+0', 'ctrl+minus', 'ctrl+minus', 'ctrl+minus'):   # zoomed out, Shopify's Save bar stays on screen and the agent needs far fewer steps
        live.action(cid, {'action': 'key', 'text': key})
    token, admin = call('/api/state')['token'], f'https://admin.shopify.com/store/{adapter.shop}/products'
    sid = call('/api/session/task', {'title': 'Holiday sale: 10% off', 'computer': computer(), 'target': admin}, token)['id']
    call('/api/ui/autorun/start', {'session': sid, 'task': task(admin), 'max_steps': 45}, token)
    print(f'The agent is working: {base}/#/s/{sid}')


if __name__ == '__main__':
    load_env()
    command = {'check': check, 'reset': reset, 'login': login, 'start': start}.get((sys.argv[1:] or [''])[0])
    if not command:
        sys.exit(__doc__)
    try:
        command()
    except (ValueError, OSError) as error:
        sys.exit(str(error))
