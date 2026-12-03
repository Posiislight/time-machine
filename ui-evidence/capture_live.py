"""Approval and grouped-history screenshots on the merged build (fix/ui-demo + fix/live-agent).

The held step is injected by intercepting GET /api/ui/autorun/status, because no Maritime computer runs here. The
Approve and Decline clicks still go to the real server routes; with no held step on the server they must fail visibly
(that proves the UI talks to /api/ui/autorun/approve|dismiss and shows the server's refusal). A second pass intercepts
approve to show the success path. Usage: python ui-evidence/capture_live.py <base> <session id> <out dir>
"""
import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE, SID, OUT = sys.argv[1].rstrip('/'), sys.argv[2], Path(sys.argv[3])
OUT.mkdir(parents=True, exist_ok=True)
HELD = {'running': False, 'state': 'awaiting_approval', 'steps': 12, 'done': False, 'reason': 'Needs your approval',
        'target': {'url': 'https://northwind-supply.test/cart', 'host': 'northwind-supply.test'},
        'suggestion': {'id': 'sug-1', 'approvable': True, 'why': 'The step changes the delivery address, which emails procurement.',
                       'explanation': "The dropdown shows 'Warehouse B'. I'll click 'Set address' to apply it.",
                       'action': {'action': 'left_click', 'coordinate': [812, 440], 'label': 'Set address'}}}
facts, posts = {}, []

with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page(viewport={'width': 1440, 'height': 900})
    state = {'status': HELD, 'approve_ok': False}
    page.route('**/api/ui/autorun/status*', lambda r: r.fulfill(status=200, content_type='application/json', body=json.dumps(state['status'])))

    def on_decide(route):
        posts.append((route.request.url.rsplit('/', 1)[-1], json.loads(route.request.post_data or '{}')))
        if state['approve_ok']:
            state['status'] = {**HELD, 'running': True, 'state': 'running', 'suggestion': None, 'reason': None}
            route.fulfill(status=200, content_type='application/json', body=json.dumps(state['status']))
        else:
            route.continue_()   # the real server: it has no held step, so it must refuse
    page.route('**/api/ui/autorun/approve', on_decide)
    page.route('**/api/ui/autorun/dismiss', on_decide)

    page.goto(f'{BASE}/#/s/{SID}')
    page.wait_for_timeout(1500)
    page.screenshot(path=str(OUT / 'L01-live-grouped-history-and-held-step.png'))
    facts['history'] = page.inner_text('.hist')
    facts['suggest'] = page.inner_text('.suggest')
    facts['toolbar'] = page.inner_text('.ws-toolbar')

    page.click('.act-group')
    page.wait_for_timeout(400)
    page.screenshot(path=str(OUT / 'L02-group-expanded.png'))

    page.click('text=Decline')
    page.wait_for_timeout(1200)
    facts['decline_against_real_server'] = page.inner_text('.chat')
    page.screenshot(path=str(OUT / 'L03-decline-refused-by-server.png'))

    state['approve_ok'] = True
    page.reload()
    page.wait_for_timeout(1500)
    page.click('text=Approve step')
    page.wait_for_timeout(1500)
    facts['after_approve'] = page.inner_text('.chat')
    facts['toolbar_after_approve'] = page.inner_text('.ws-toolbar')
    page.screenshot(path=str(OUT / 'L04-approved.png'))

    # irreversible email row: inspector
    page.click('text=side effect seen')
    page.wait_for_timeout(1200)
    page.screenshot(path=str(OUT / 'L05-email-side-effect-inspector.png'))
    facts['email_inspector'] = page.inner_text('.inspector')
    browser.close()

facts['posts'] = posts
(OUT / 'facts-live.json').write_text(json.dumps(facts, indent=2, ensure_ascii=False), encoding='utf-8')
print(json.dumps(facts, indent=2, ensure_ascii=False)[:4000])
