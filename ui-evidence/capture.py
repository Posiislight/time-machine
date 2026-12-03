"""Playwright walk-through of the demo-facing screens. Usage: python ui-evidence/capture.py <base url> <out dir>

Drives the isolated server only (no keys configured). Plays the three scripted scenarios, opens the screens the audits
flagged, runs the Shopping checkpoint rewind and the Workplace selective rollback, and saves one screenshot per step.
Prints a JSON summary of the facts each screenshot is meant to prove so before/after runs can be diffed.
"""
import json
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = sys.argv[1].rstrip('/') if len(sys.argv) > 1 else 'http://127.0.0.1:8790'
OUT = Path(sys.argv[2] if len(sys.argv) > 2 else 'ui-evidence/after')
OUT.mkdir(parents=True, exist_ok=True)
facts = {}


def api(path, body=None):
    if body is None:
        with urllib.request.urlopen(BASE + path) as r:
            return json.load(r)
    token = api('/api/state')['token']
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode(), method='POST',
                                 headers={'Content-Type': 'application/json', 'X-Local-Token': token})
    with urllib.request.urlopen(req) as r:
        return json.load(r)


def wait_run(sid, timeout=40):
    end = time.time() + timeout
    while time.time() < end:
        r = api(f'/api/ui/recovery/result?id={sid}')
        if not r['running'] and r.get('report'):
            return r
        time.sleep(0.5)
    return api(f'/api/ui/recovery/result?id={sid}')


def text(page, sel):
    el = page.query_selector(sel)
    return el.inner_text().strip() if el else None


with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page(viewport={'width': 1440, 'height': 900})
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))

    def shot(name, wait=700):
        page.wait_for_timeout(wait)
        page.screenshot(path=str(OUT / f'{name}.png'))

    # 1. first run
    page.goto(BASE + '/#/sessions')
    shot('01-first-run')
    facts['first_run_text'] = text(page, '.table')

    # 2. demo page
    page.goto(BASE + '/#/demo')
    shot('02-demo-page')
    facts['demo_lede'] = text(page, '.demo-page .lede')

    # 3. shopping: workspace, inspector on #07
    shop = api('/api/ui/demo/play', {'id': 'shopping'})['id']
    data = api(f'/api/ui/session?id={shop}')
    e7 = data['effects'][6]['id']
    page.goto(f'{BASE}/#/s/{shop}')
    shot('03-shopping-workspace', 1500)
    facts['workspace_stage'] = text(page, '.ws-stage')
    facts['top_mode'] = text(page, '.top-left')
    page.goto(f'{BASE}/#/s/{shop}?a={e7}')
    shot('04-inspector-07', 1500)
    facts['inspector_07'] = text(page, '.inspector')
    page.click('text=Evidence')
    shot('05-inspector-07-evidence')
    facts['inspector_07_evidence'] = text(page, '.insp-body')

    # 4. the card's recommended path: rewind to C2
    c2 = data['checkpoints'][1]['id']
    page.goto(f'{BASE}/#/s/{shop}/rollback?checkpoint={c2}')
    shot('06-rewind-C2-preview', 1500)
    facts['preview_C2'] = text(page, '.modal') or text(page, '.rb')
    prev = api(f'/api/ui/rollback/preview?id={shop}&checkpoint={c2}')
    run = api('/api/ui/recovery/start', {'session': shop, 'receipt': prev['plan']['receipt'], 'checkpoint': c2})
    page.goto(f'{BASE}/#/s/{shop}/recovery?run={run["run"]}')
    shot('07-rewind-C2-progress', 1800)
    result = wait_run(shop)
    page.wait_for_timeout(1500)
    shot('08-rewind-C2-report', 500)
    facts['report_C2'] = {'state': result['report']['state'], 'headline': result['report']['headline'], 'outcome': (result['report'].get('outcome') or {}).get('text')}
    facts['report_C2_page'] = text(page, '.rec-main')
    page.goto(f'{BASE}/#/s/{shop}')
    shot('09-shopping-after-rewind', 1500)
    facts['toolbar_after_rewind'] = text(page, '.ws-toolbar')
    facts['banner_after_rewind'] = text(page, '.outcome-slot')

    # 5. workplace: selective rollback of PRJ-114
    work = api('/api/ui/demo/play', {'id': 'workplace'})['id']
    wd = api(f'/api/ui/session?id={work}')
    e3 = wd['effects'][2]['id']
    page.goto(f'{BASE}/#/s/{work}/selective?effects={e3}')
    shot('10-selective-PRJ114', 1500)
    sp = api(f'/api/ui/rollback/preview?id={work}&effects={e3}')
    run = api('/api/ui/recovery/start', {'session': work, 'receipt': sp['plan']['receipt'], 'effects': [e3]})
    wait_run(work)
    page.goto(f'{BASE}/#/s/{work}/recovery?run={run["run"]}')
    shot('11-selective-report', 1500)
    facts['selective_report'] = text(page, '.rec-main')
    page.goto(f'{BASE}/#/s/{work}')
    shot('12-workplace-after-selective', 1500)
    facts['toolbar_after_selective'] = text(page, '.ws-toolbar')
    facts['timeline_after_selective'] = text(page, '.tl-wrap')

    # 6. irreversible preview (do not confirm)
    irr = api('/api/ui/demo/play', {'id': 'irreversible'})['id']
    idata = api(f'/api/ui/session?id={irr}')
    page.goto(f"{BASE}/#/s/{irr}/rollback?checkpoint={idata['checkpoints'][0]['id']}")
    shot('13-irreversible-preview', 1500)

    # 6b. the scripted 409 now lives in its own scenario
    con = api('/api/ui/demo/play', {'id': 'conflict'})['id']
    cd = api(f'/api/ui/session?id={con}')
    cp = api(f"/api/ui/rollback/preview?id={con}&checkpoint={cd['checkpoints'][1]['id']}")
    run = api('/api/ui/recovery/start', {'session': con, 'receipt': cp['plan']['receipt'], 'checkpoint': cd['checkpoints'][1]['id']})
    res = wait_run(con)
    page.goto(f'{BASE}/#/s/{con}/recovery?run={run["run"]}')
    shot('13b-conflict-partial-report', 1500)
    facts['conflict_report'] = {'state': res['report']['state'], 'outcome': (res['report'].get('outcome') or {}).get('text'),
                                'failed': [f.get('title') for f in res['report']['failed']]}
    facts['conflict_history'] = text(page, '.hist')

    # 7. sessions list with the played demos
    page.goto(BASE + '/#/sessions')
    shot('14-sessions-list', 1200)
    facts['sessions_list'] = text(page, '.table')

    # 8. errors
    page.goto(BASE + '/#/s/doesnotexist')
    shot('15-error-unknown-session', 1200)
    facts['error_unknown'] = text(page, '#app') or text(page, 'main')

    facts['page_errors'] = errors
    browser.close()

(OUT / 'facts.json').write_text(json.dumps(facts, indent=2, ensure_ascii=False), encoding='utf-8')
print(json.dumps({k: (v if not isinstance(v, str) else v[:300]) for k, v in facts.items()}, indent=2, ensure_ascii=False))
