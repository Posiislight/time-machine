"""Page-tier demo: an app with no integration, checked only by what the screen shows.

python scripts/page_demo.py page1   adds a todo under a page probe, settles it
python scripts/page_demo.py page2   selectively undoes it (recipe: tap the row, tap its destroy button)

Needs TM_COMPUTER set to an ANDROID Maritime computer (ui_tree is Android-only) with Chrome open,
and the Time Machine server running. Evidence is labelled "Shown on the page", never "verified".
"""
import json, os, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / 'scripts'))
for l in (ROOT / '.env').read_text(encoding='utf-8-sig').splitlines():
    if '=' in l and not l.lstrip().startswith('#'):
        k, v = l.split('=', 1); os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
from live import Live
from page_probe import _elements
from tm import call

CID = os.environ['TM_COMPUTER']
URL = 'https://demo.playwright.dev/todomvc/'
TODO = 'Buy printer paper (Time Machine test)'
FILM = Path(os.environ.get('TM_FILM_DIR', ROOT / 'film')); FILM.mkdir(parents=True, exist_ok=True)
STATE = FILM / 'page_state.json'
PROBE = {'source': 'page', 'target': {'computer': CID, 'url': URL, 'match': {'name_contains': 'Time Machine test'}}}


def state(**kw):
    s = json.loads(STATE.read_text()) if STATE.exists() else {}
    s.update(kw); STATE.write_text(json.dumps(s)); return s


def input_box():
    """Where the new-todo box is, from ui_tree (the probe's own channel), so the undo taps don't guess the layout."""
    tree = Live().action(CID, {'action': 'ui_tree', 'detail': True})
    box = next((e for e in _elements(tree) if 'what needs to be done' in str(e.get('text', '')).lower()), None)
    if not box or 'center' not in box:
        raise SystemExit('The todo input is not on screen; open ' + URL + ' in Chrome first')
    return box


def remove_recipe(box):
    x, y = box['center']
    height = (box['bounds'][3] - box['bounds'][1]) if box.get('bounds') else 120
    right = (box['bounds'][2] - height // 2) if box.get('bounds') else x * 2 - 60
    row = y + height   # the first todo sits directly under the input
    return [{'action': 'left_click', 'coordinate': [x, row]}, {'action': 'wait', 'duration': 1},   # a tap shows the destroy button
            {'action': 'left_click', 'coordinate': [right, row]}, {'action': 'wait', 'duration': 2}]


def step(name):
    if name == 'page1':
        Live().batch(CID, [{'action': 'key', 'text': 'ctrl+l'}, {'action': 'type', 'text': URL + '\n'}, {'action': 'wait', 'duration': 5}])
        box = input_box()
        sid = call('POST', '/api/session/task', {'title': 'Add a todo', 'computer': CID})['id']; state(page=sid)
        add = [{'action': 'left_click', 'coordinate': box['center']}, {'action': 'type', 'text': TODO + '\n'}, {'action': 'wait', 'duration': 2}]
        # recorded before it runs; with actions given, Time Machine performs them and settles through the page probe
        r = call('POST', '/api/session/do', {'session': sid, 'description': 'Added a todo', 'kind': 'change', 'key': 'todo',
                                             'actions': add, 'undo': remove_recipe(box), 'probe': PROBE})
        print(r)
        e = {e['operation_key']: e for e in call('GET', '/api/session?id=' + sid)['effects']}['todo']
        print(e['status'], e.get('changed'), e.get('after'))
    elif name == 'page2':
        sid = state()['page']
        eid = {e['operation_key']: e for e in call('GET', '/api/session?id=' + sid)['effects']}['todo']['id']
        plan = call('POST', '/api/session/undo/preview', {'session': sid, 'effect': eid})
        print(json.dumps(call('POST', '/api/session/undo', {'session': sid, 'effect': eid, 'receipt': plan['receipt'], 'acknowledge': True}), indent=1)[:1500])
        import probes
        for v in call('GET', '/api/session?id=' + sid).get('verifications', []):
            print(f"{v['result']:11} {probes.evidence(v['source'], v['detail'] or [])}")


if __name__ == '__main__':
    step(sys.argv[1])
