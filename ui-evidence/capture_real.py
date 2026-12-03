"""Read-only screenshots of a REAL live-agent run (real Maritime computer, isolated Northwind store).

Run against a server started on a sqlite *backup copy* of the live-agent's data folder, with no MARITIME/OpenRouter/store
keys in the environment, so nothing here can reach the computer or the store. Only the recovery preview is opened;
recovery is never run. Usage: python ui-evidence/capture_real.py <base> <session id> <out dir>
"""
import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE, SID, OUT = sys.argv[1].rstrip('/'), sys.argv[2], Path(sys.argv[3])
OUT.mkdir(parents=True, exist_ok=True)
facts, errors = {}, []

with sync_playwright() as p:
    page = p.chromium.launch().new_page(viewport={'width': 1440, 'height': 900})
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.goto(f'{BASE}/#/sessions')
    page.wait_for_timeout(1500)
    page.screenshot(path=str(OUT / 'R01-sessions-list.png'))
    page.goto(f'{BASE}/#/s/{SID}')
    page.wait_for_timeout(2000)
    page.screenshot(path=str(OUT / 'R02-real-run-history.png'))
    facts['top'] = page.inner_text('header') if page.query_selector('header') else ''
    facts['history'] = page.inner_text('.hist')
    rows = page.locator('.hist .act-row:not(.act-group)')
    reversible = rows.filter(has_text='Reversible')
    if reversible.count():
        reversible.first.click()
        page.wait_for_timeout(1200)
        page.screenshot(path=str(OUT / 'R03-real-step-inspector.png'))
        facts['step_inspector'] = page.inner_text('.inspector')
    email = rows.filter(has_text='Side effect')
    if email.count():
        email.first.click()
        page.wait_for_timeout(1200)
        page.screenshot(path=str(OUT / 'R04-real-email-irreversible.png'))
        facts['email_inspector'] = page.inner_text('.inspector')
    page.goto('about:blank')
    page.goto(f'{BASE}/#/s/{SID}/rollback?checkpoint={sys.argv[4]}')
    page.wait_for_timeout(2500)
    page.screenshot(path=str(OUT / 'R05-real-recovery-preview.png'), full_page=True)
    facts['preview'] = page.inner_text('#view')

facts['page_errors'] = errors
(OUT / 'facts-real.json').write_text(json.dumps(facts, indent=2, ensure_ascii=False), encoding='utf-8')
print(json.dumps(facts, indent=2, ensure_ascii=False)[:6000])
