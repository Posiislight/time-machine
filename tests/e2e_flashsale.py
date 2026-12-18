"""End-to-end run of the whole flash-sale demonstration in a real browser.

    python tests/e2e_flashsale.py [--runs 3] [--shots DIR]

Starts its own server on a free port with a throwaway data folder, so it never touches your data and needs no cleanup.
Requires Playwright with Chromium (pip install playwright && playwright install chromium).
"""
import argparse
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parent.parent


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


class Server:
    def __init__(self, data):
        self.port = free_port()
        self.base = f'http://127.0.0.1:{self.port}'
        env = {**os.environ, 'TIME_MACHINE_PORT': str(self.port), 'TIME_MACHINE_DATA': data, 'NO_BROWSER': '1',
               'FLASH_AGENT_PACE': '0.08', 'FLASH_REWIND_PACE': '0.3'}
        self.proc = subprocess.Popen([sys.executable, 'server.py'], cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:
                self.get('/api/fs/overview')
                return
            except OSError:
                time.sleep(0.1)
        raise RuntimeError('Server did not start')

    def get(self, path):
        with urllib.request.urlopen(self.base + path, timeout=10) as r:
            return json.loads(r.read())

    def stop(self):
        self.proc.terminate()
        self.proc.wait(10)


def step(name):
    print('  ok  ' + name, flush=True)


def shot(page, folder, name):
    if folder:
        page.screenshot(path=str(Path(folder) / f'{name}.png'))


def reset(page, server):
    page.goto(server.base + '/#/lab/objective')
    page.get_by_test_id('reset').click()
    page.locator('.modal').get_by_role('button', name='Reset demo').click()
    expect(page.get_by_test_id('start-disaster')).to_contain_text('Start disaster scenario')
    state = server.get('/api/fs/overview')
    assert state['counts']['events'] == 0 and state['rewind'] is None and not state['branches'], state['counts']
    assert state['clock']['eastern'] == 'Thu Nov 26, 3:30:00 PM EST', state['clock']


def run_disaster(page, server):
    page.get_by_test_id('start-disaster').click()
    expect(page.get_by_test_id('agent-progress')).to_have_text('17 of 17 mutations committed', timeout=60000)
    events = server.get('/api/fs/timeline')['events']
    agent = [e for e in events if e['kind'] == 'mutation' and e['actor']['type'] == 'agent']
    human = [e for e in events if e['actor']['type'] == 'human']
    assert [e['number'] for e in agent] == list(range(1, 18)), [e['number'] for e in agent]
    assert len(human) == 1 and human[0]['execution_id'] is None, human


def check_disaster(page, server, shots):
    page.goto(server.base + '/#/lab/ops')
    expect(page.get_by_test_id('health-banner')).to_contain_text('13 deviations')
    kpis = page.get_by_test_id('kpis')
    for text in ('Sony WH-1000XM4', '$112.50', '55%', '400 units', '95 units', 'Overnight Shipping', '$46.50 / order', '12,000 customers'):
        expect(kpis).to_contain_text(text)
    expect(page.get_by_test_id('exposure-total')).to_have_text('$41,600')
    shot(page, shots, '1-damage')
    checks = {'storefront': [('banner-live', 'Sony WH-1000XM4'), ('effective', '55%')], 'inventory': [('total-available', '95'), ('alloc', '400 units')],
              'fulfilment': [('method', 'Overnight Shipping'), ('fee', 'Free'), ('priority', 'Same-Day')], 'marketing': [('audience', '12,000'), ('pending-jobs', '1')],
              'procurement': [('po-qty', '400 units')]}
    for app, expected in checks.items():
        page.goto(server.base + '/#/lab/' + app)
        expect(page.get_by_test_id('app-' + app)).to_be_visible()
        for testid, text in expected:
            expect(page.get_by_test_id(testid)).to_contain_text(text)


def inspect_and_preview(page, server, shots):
    page.goto(server.base + '/#/lab/history')
    expect(page.locator('[data-event][data-kind=agent][data-number="17"]')).to_be_visible()
    page.locator('[data-checkpoint][data-ordinal="0"]').click()
    page.locator('[data-event][data-number="7"]').first.click()
    expect(page.get_by_test_id('inspector')).to_contain_text('Release 150 units')
    expect(page.get_by_test_id('inspector')).to_contain_text('Reversible if no conflict')
    shot(page, shots, '2-history')
    page.get_by_role('button', name='Preview rewind to this checkpoint').click()
    summary = page.get_by_test_id('summary')
    for metric, value in (('eligible', '17'), ('apps', '5'), ('jobs', '1'), ('pos', '1'), ('human', '1'), ('delivered', '0'), ('sellable', '95 → 495')):
        expect(summary.locator(f'[data-metric={metric}] .v')).to_have_text(value)
    expect(page.get_by_test_id('preserved')).to_contain_text('Marcus Bell')
    expect(page.get_by_test_id('plan-steps').locator('.step')).to_have_count(17)
    shot(page, shots, '3-preview')


def confirm(page, inject=None):
    if inject:
        page.get_by_test_id('inject').select_option(str(inject))
    page.get_by_test_id('confirm-rewind').click()
    page.locator('.modal').get_by_role('button', name='Confirm rewind').dblclick()


def check_restored(page, server, shots):
    expect(page.get_by_test_id('rewind-verified')).to_contain_text('Recovery verified', timeout=60000)
    expect(page.get_by_test_id('rewind-count')).to_have_text('17 of 17 operations settled')
    expect(page.get_by_test_id('verification').locator('[data-app-ok$=":1"]')).to_have_count(5)
    shot(page, shots, '4-verified')
    expect(page.locator('body')).to_contain_text('Restored to checkpoint')
    expect(page.locator('body')).not_to_contain_text('7 deviations')
    status = server.get('/api/fs/rewind/status')['rewind']
    assert status['status'] == 'verified' and status['counts'] == {'completed': 14, 'compensated': 3}, status['counts']
    events = server.get('/api/fs/timeline')['events']
    assert len([e for e in events if e['kind'] in ('rollback', 'compensation')]) == 17, 'compensations must not be duplicated'
    checks = {'storefront': [('banner-off', 'No promotional banner')], 'inventory': [('total-available', '495'), ('alloc', 'Not set')],
              'fulfilment': [('method', 'Standard Ground'), ('fee', '$7.99'), ('priority', 'Standard carrier')], 'marketing': [('audience', 'none selected'), ('pending-jobs', '0'), ('delivered', '0')],
              'procurement': [('po-qty', '0 units')]}
    for app, expected in checks.items():
        page.goto(server.base + '/#/lab/' + app)
        for testid, text in expected:
            expect(page.get_by_test_id(testid)).to_contain_text(text)
    page.goto(server.base + '/#/lab/inventory')
    newark = page.locator('tr[data-warehouse=EWR]')
    expect(newark.locator('[data-field=available]')).to_have_text('195')
    expect(newark.locator('[data-field=damaged]')).to_have_text('5')
    expect(page.locator('tr[data-warehouse=LAX] [data-field=available]')).to_have_text('300')


def alternative_and_compare(page, server, shots):
    page.goto(server.base + '/#/lab/branch')
    page.get_by_test_id('create-branch').click()
    expect(page.get_by_test_id('reused')).to_be_visible()
    page.get_by_test_id('run-alternative').click()
    expect(page.get_by_test_id('alt-complete')).to_be_visible(timeout=60000)
    expect(page.get_by_test_id('alt-progress')).to_have_text('7 mutations committed')
    page.goto(server.base + '/#/lab/marketing')
    expect(page.locator('tr[data-campaign="CMP-2002"]')).to_contain_text('Fri Nov 27, 9:00:00 AM EST')
    expect(page.get_by_test_id('pending-jobs')).to_have_text('0')
    page.goto(server.base + '/#/lab/storefront')
    expect(page.get_by_test_id('promo-price')).to_have_text('$255.00')
    page.goto(server.base + '/#/lab/inventory')
    expect(page.get_by_test_id('total-available')).to_have_text('455')
    page.goto(server.base + '/#/lab/compare')
    expect(page.locator('body')).to_contain_text(re.compile(r'Agent mutations\s*7(?!\d)'))
    table = page.get_by_test_id('compare-table')
    expect(table).to_be_visible()
    cells = table.locator('[data-ok]')
    expect(cells).to_have_count(26)
    results = [cells.nth(i).get_attribute('data-ok') for i in range(26)]
    assert results[0::2].count('0') == 13 and results[1::2].count('1') == 13, results
    expect(page.get_by_test_id('lane-orig').locator('.lane-item')).to_have_count(17)
    shot(page, shots, '5-compare')


def failure_and_retry(page, server, shots):
    """A rollback operation fails; the UI says so, and retrying repeats nothing."""
    reset(page, server)
    run_disaster(page, server)
    page.goto(server.base + '/#/lab/rewind')
    confirm(page, inject=9)
    expect(page.get_by_test_id('rewind-halted')).to_contain_text('Recovery is incomplete', timeout=60000)
    expect(page.locator('.step[data-status=failed]')).to_have_count(1)
    shot(page, shots, '6-halted')
    page.reload()
    expect(page.get_by_test_id('rewind-halted')).to_be_visible()
    page.get_by_test_id('retry-rewind').click()
    expect(page.get_by_test_id('rewind-verified')).to_be_visible(timeout=60000)
    events = server.get('/api/fs/timeline')['events']
    assert len([e for e in events if e['kind'] in ('rollback', 'compensation')]) == 17


def presentation_mode(page, server):
    reset(page, server)
    page.get_by_test_id('present-toggle').click()
    bar = page.get_by_test_id('phase-bar')
    expect(bar.locator('[data-phase="1"]')).to_have_class('phase now')
    expect(bar.locator('[data-phase="3"]')).to_be_disabled()
    run_disaster(page, server)
    for phase, view in ((3, 'ops'), (4, 'history'), (5, 'rewind')):
        page.locator('[data-next]').click()
        page.wait_for_url(f'**/#/lab/{view}')
        expect(page.locator(f'[data-view-body={view}]')).to_be_visible()
        expect(page.get_by_test_id('phase-bar').locator(f'[data-phase="{phase}"]')).to_have_class('phase now')
    expect(page.get_by_test_id('phase-bar').locator('[data-phase="7"]')).to_be_disabled()
    page.get_by_test_id('present-toggle').click()
    expect(page.get_by_test_id('phase-bar')).to_have_count(0)


def human_form(page, server):
    """The warehouse form is a real independent change and survives a rewind."""
    reset(page, server)
    run_disaster(page, server)
    page.goto(server.base + '/#/lab/inventory')
    page.get_by_test_id('damage-warehouse').select_option('LAX')
    page.get_by_test_id('damage-qty').fill('3')
    page.get_by_test_id('damage-submit').click()
    expect(page.locator('tr[data-warehouse=LAX] [data-field=damaged]')).to_have_text('3')
    page.goto(server.base + '/#/lab/rewind')
    expect(page.get_by_test_id('summary').locator('[data-metric=human] .v')).to_have_text('2')
    confirm(page)
    expect(page.get_by_test_id('rewind-verified')).to_be_visible(timeout=60000)
    page.goto(server.base + '/#/lab/inventory')
    expect(page.get_by_test_id('total-available')).to_have_text('492')


def main():
    args = argparse.ArgumentParser()
    args.add_argument('--runs', type=int, default=3)
    args.add_argument('--shots')
    options = args.parse_args()
    if options.shots:
        Path(options.shots).mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as data:
        server = Server(data)
        errors = []
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch()
                page = browser.new_page(viewport={'width': 1440, 'height': 900})
                page.on('pageerror', lambda e: errors.append(str(e)))
                page.on('console', lambda m: m.type == 'error' and errors.append(m.text))
                for run in range(1, options.runs + 1):
                    print(f'Run {run} of {options.runs}', flush=True)
                    shots = options.shots if run == 1 else None
                    reset(page, server); step('reset restores seed data and the virtual clock')
                    run_disaster(page, server); step('17 mutations and 1 independent human change persisted')
                    check_disaster(page, server, shots); step('dashboard and five applications show the damage')
                    inspect_and_preview(page, server, shots); step('history, checkpoint and rewind preview')
                    confirm(page)
                    expect(page.get_by_test_id('rewind-steps')).to_be_visible()
                    page.reload(); step('browser refreshed during recovery')
                    check_restored(page, server, shots); step('rewind verified, all five restored, damaged units preserved')
                    alternative_and_compare(page, server, shots); step('alternative branch executed and compared')
                print('Extra scenarios', flush=True)
                failure_and_retry(page, server, options.shots); step('injected failure, honest halt, retry without duplicates')
                presentation_mode(page, server); step('presentation mode follows real state')
                human_form(page, server); step('manual warehouse adjustment preserved')
                browser.close()
        finally:
            server.stop()
        assert not errors, 'Browser errors: ' + '; '.join(errors[:5])
    print('END TO END PASSED')


if __name__ == '__main__':
    main()
