"""Real-site rewind lab: the app's own record and restore code, the real model, real public websites, a local browser.

  python tests/reallab/lab.py [--headed] [--out DIR] [--model M] CASE [CASE ...]

Each case makes its change by clicking the real page; AutoRun records it and Undo puts it back, exactly as in the app.
Whether it worked is judged only by what the page itself holds (DOM or cookies) after a reload, never by the app's message.
Every reply of the page reader and of the restoring agent is kept in OUT/<case>.json.
"""
import argparse
import base64
import io
import json
import os
import socket
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(Path(__file__).resolve().parent)]
BAR = 88   # height of the drawn address bar: the app's computer shows the whole browser, not only the page
SIZE = (1280, 712)


def load_env():
    for l in (ROOT.parent / 'shopify-demo' / '.env').read_text(encoding='utf-8-sig').splitlines():
        if '=' in l and not l.lstrip().startswith('#'):
            k, v = l.split('=', 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


class LocalComputer:
    """The calls the app makes on a Maritime computer, against a local browser. Playwright objects stay on one thread."""
    def __init__(self, page, log, port):
        import live
        self.tab, self.log, self.port, self.model = page, log, port, live.Live()
        self.page = self.page_pumped
        self.model._frames = {}
        self.model.capture = lambda cid: self.capture(cid)

    def _picture(self):
        for left in (2, 1, 0):   # this browser sometimes cannot draw a page that was just opened; the real computer photographs its screen instead
            try:
                return self.tab.screenshot(timeout=20000)
            except Exception:
                if not left:
                    raise
                self.tab.wait_for_timeout(1500)

    def capture(self, cid):
        from PIL import Image, ImageDraw, ImageFont
        shot = Image.open(io.BytesIO(self._picture()))
        whole = Image.new('RGB', (SIZE[0], SIZE[1] + BAR), '#dee1e6')
        draw = ImageDraw.Draw(whole)
        font = ImageFont.load_default(15)
        draw.rounded_rectangle((90, 48, 1180, 80), 14, fill='white')
        draw.text((14, 54), '<  >  C', fill='#444', font=font)
        draw.text((106, 54), self.tab.url.split('://', 1)[-1][:130], fill='#222', font=font)
        whole.paste(shot.convert('RGB'), (0, BAR))
        out = io.BytesIO()
        whole.save(out, 'JPEG', quality=75)
        return {'image': base64.b64encode(out.getvalue()).decode(), 'mime': 'image/jpeg'}

    def action(self, cid, action):
        self.log.append({'action': action, 'at': round(time.time(), 1)})
        kind, page = action['action'], self.tab
        x, y = (action.get('coordinate') or [SIZE[0] // 2, 400])[:2]
        if kind in ('left_click', 'triple_click'):
            page.mouse.click(x, y - BAR, click_count=3 if kind == 'triple_click' else 1)
            if action.get('text'):
                page.keyboard.type(str(action['text']))
        elif kind == 'type':
            page.keyboard.type(str(action['text']))
        elif kind == 'key':
            names = {'return': 'Enter', 'ctrl': 'Control', 'esc': 'Escape', 'page_down': 'PageDown', 'next': 'PageDown', 'prior': 'PageUp',
                     'backspace': 'Backspace', 'delete': 'Delete', 'tab': 'Tab', 'space': 'Space', 'down': 'ArrowDown', 'up': 'ArrowUp'}
            combo = '+'.join(names.get(p.lower(), p) for p in str(action['text']).split('+'))
            if combo == 'F5':
                page.reload(wait_until='domcontentloaded', timeout=45000)
            elif combo in ('Alt+Left', 'alt+Left'):
                page.go_back(wait_until='domcontentloaded', timeout=45000)
            else:
                page.keyboard.press(combo)
        elif kind == 'scroll':
            down = action.get('scroll_direction', 'down') != 'up'
            page.mouse.move(x, max(1, y - BAR))
            page.mouse.wheel(0, (1 if down else -1) * 80 * int(action.get('scroll_amount') or 3))
        elif kind == 'open_url':
            page.goto(action.get('url') or action['text'], wait_until='domcontentloaded', timeout=45000)
        page.wait_for_timeout(700)
        return {}

    def page_call(self, args):
        import subprocess
        import zlib
        import live
        given = base64.b64encode(zlib.compress(json.dumps({**args, 'port': self.port, 'offset': [0, BAR]}).encode())).decode()
        out = subprocess.run([sys.executable, str(live.PAGE_AGENT), given], capture_output=True, text=True, timeout=60).stdout.strip()
        return live.unpack_page(out)

    def page_pumped(self, cid, args):
        """The app's own reader, run as on Maritime: a separate program talking to the browser. Playwright must keep turning meanwhile."""
        box = {}

        def go():
            try:
                box['ok'] = self.page_call(args)
            except Exception as error:
                box['bad'] = error
        worker = threading.Thread(target=go)
        worker.start()
        while worker.is_alive():
            self.tab.wait_for_timeout(50)
        self.log.append({'page': {k: v for k, v in args.items()}, 'got': box.get('ok') or str(box.get('bad'))})
        if 'bad' in box:
            raise box['bad']
        return box['ok']

    def suggest(self, cid, task):
        reply = self.model.suggest(cid, task)
        self.log.append({'agent': reply})
        return reply


def run_case(case, out, headed=False, design='page'):
    from playwright.sync_api import sync_playwright
    import page_vision
    import undo
    from autorun import AutoRun
    from chat import Chat
    from control import Control
    from core import Store
    from sessions import Sessions

    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        port = s.getsockname()[1]
    log, result = [], {'case': case.name, 'site': case.url, 'kind': case.kind, 'change': case.change}
    began = time.time()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, sync_playwright() as p:
        browser = p.chromium.launch(headless=not headed, args=['--disable-blink-features=AutomationControlled', f'--remote-debugging-port={port}'])
        context = browser.new_context(viewport={'width': SIZE[0], 'height': SIZE[1]}, locale='en-US',
                                      user_agent='Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36')
        page = context.new_page()
        try:
            page.goto(case.url, wait_until='domcontentloaded', timeout=45000)
            page.wait_for_timeout(case.settle)
            case.prepare(page)
            page.wait_for_timeout(500)
            computer = LocalComputer(page, log, port)

            def ask(prompt, shot):
                reply = page_vision.ask_model(prompt, shot)
                log.append({'read': reply, 'names_given': 'Use exactly' in prompt})
                return reply
            adapters = {'screen': page_vision.PageVision(computer, ask=ask)}
            if design == 'page':
                import page_state
                adapters['web'] = page_state.PageState(computer, by_hand=adapters['screen'])
            store = Store(os.path.join(tmp, 't.db'))
            sessions = Sessions(store)
            agent = AutoRun(sessions, Control(store), Chat(store), live=computer, adapters=adapters, step_delay=0)
            sid = sessions.create(case.name, {'agent': {'recovery': 'logical', 'state': {'computer': 'local', 'target': {
                'url': page.url, 'host': page.url.split('/')[2]}}}})
            result['truth_before'] = case.truth(page)
            for at, (selector, label, explanation, *typed) in enumerate(case.clicks):
                spot = page.locator(selector).first
                spot.scroll_into_view_if_needed(timeout=8000)
                box = spot.bounding_box()
                reply = {'explanation': explanation, 'target': label, 'page_url': page.url, 'status': 'working',
                         'action': {'action': 'left_click', 'coordinate': [round(box['x'] + box['width'] / 2), round(box['y'] + box['height'] / 2) + BAR]}}
                if typed:
                    reply['action'].update(action='triple_click', text=typed[0])
                log.append({'step': at + 1, 'click': label, 'url': page.url})
                with agent._lock:
                    run = agent._runs.setdefault(sid, new_run(agent, sid))
                outcome = agent._dispatch(sid, run, reply, approved=case.approved, category=case.category, key=f'lab:{at}')
                log.append({'outcome': outcome, 'url_after': page.url})
            page.wait_for_timeout(800)
            result['truth_after'] = case.truth(page)
            page.reload(wait_until='domcontentloaded', timeout=45000)
            page.wait_for_timeout(case.settle)
            result['truth_kept'] = case.truth(page)   # what the site really saved: an app that forgets on reload has nothing to undo
            effects = sessions.effects(sid)
            result['effects'] = [{k: e.get(k) for k in ('detail', 'status', 'category', 'source', 'changed', 'before', 'after')} | {'class': undo.classify(e)}
                                 for e in effects]
            result['offered'] = any(undo.classify(e) in ('reversible', 'conditional') for e in effects)
            result['chat'] = [m['text'] for m in Chat(store).list(sid)] if hasattr(Chat, 'list') else []
            if result['offered']:
                log.append({'phase': 'rewind'})
                engine = undo.Undo(sessions, adapters, lambda recipe: None)
                done = engine.run_all(sid, sessions.state(sid)['effects'])
                result['undo'] = {k: done[k] for k in ('undone', 'kept', 'stopped')}
                result['claimed'] = [e['detail'] for e in sessions.state(sid)['events'] if e['kind'] == 'undone']
                result['undo_errors'] = [e['detail'] for e in sessions.state(sid)['events'] if e['kind'] in ('undo_failed', 'undo_drift', 'undo_mismatch')]
                page.goto(case.url, wait_until='domcontentloaded', timeout=45000)
                page.wait_for_timeout(case.settle)
                case.reopen(page)
                result['truth_restored'] = case.truth(page)
        except Exception as error:
            result['error'] = f'{type(error).__name__}: {error}'[:600]
            result['trace'] = traceback.format_exc()[-1500:]
            try:
                page.screenshot(path=str(out / f'{case.name}-error.png'))
            except Exception:
                pass
        finally:
            result['seconds'] = round(time.time() - began)
            browser.close()
    before, after, restored = (result.get(k) for k in ('truth_before', 'truth_after', 'truth_restored'))
    result['changed'] = before != after
    result['classes'] = sorted({e['class'] + (':page' if any('#Page ' in k for k in (e['changed'] or {})) else '') for e in result.get('effects', [])})
    result['restored'] = bool(result.get('claimed') and 'truth_restored' in result and restored == before and before != after)
    claims = [c for c in result.get('claimed') or [] if 'Put back' in c]
    result['false_claim'] = bool(claims and restored != before) or bool(claims and before == after)
    result['log'] = log
    (out / f'{case.name}.json').write_text(json.dumps(result, indent=1, ensure_ascii=False, default=str), encoding='utf-8')
    return result


def new_run(agent, sid):
    return {'id': 'lab', 'running': False, 'state': 'idle', 'steps': 0, 'done': False, 'reason': None, 'suggestion': None, 'stop': False, 'task': '',
            'computer': 'local', 'limit': 30, 'target': agent._target(sid, ''), 'history': [], 'notes': [], 'effects': [], 'handled': set(),
            'last': [], 'irreversible_labels': {}, 'warned': False, 'typed': []}


def line(r):
    if r.get('error'):
        return f"{r['case']:<24} ERROR {r['error'][:140]} ({r['seconds']}s)"
    return (f"{r['case']:<24} changed={r['changed']!s:<5} kept={r.get('truth_kept') == r.get('truth_after')!s:<5} offered={r['offered']!s:<5} "
            f"restored={r['restored']!s:<5} FALSE_CLAIM={r['false_claim']!s:<5} {r['seconds']}s {r['classes']} {[json.loads(c)['evidence'][:110] for c in r.get('claimed', [])]} {r.get('chat', [])[:1]} {r.get('undo_errors', [])[:1]}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--headed', action='store_true')
    parser.add_argument('--out', default=str(Path(tempfile.gettempdir()) / 'reallab'))
    parser.add_argument('--model', default='z-ai/glm-5.3-flash')   # what the live server uses
    parser.add_argument('--design', default='page', choices=('page', 'screen'))
    parser.add_argument('cases', nargs='+')
    args = parser.parse_args()
    load_env()
    os.environ['OPENROUTER_MODEL'] = args.model
    from sites import CASES
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    names = list(CASES) if args.cases == ['all'] else args.cases
    for name in names:
        print(line(run_case(CASES[name], out, args.headed, args.design)), flush=True)


if __name__ == '__main__':
    main()
