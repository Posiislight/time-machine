"""Reads the page open in the computer's own browser, and puts its saved values back. Standard library only.

This file is sent to the Maritime computer and run there (Live.page); it talks to the browser on 127.0.0.1 and nowhere else.
Passwords, card fields and sign-in cookies are never read. A page is always opened by address, never re-submitted.
"""
import base64
import json
import os
import socket
import struct
import sys
import time
import urllib.request
import zlib

PAGE = r'''(args) => {
const out = {controls: {}, rows: {}, headings: [], local: {}, set: []};
const STATE = /^(on|off|yes|no|enabled?|disabled?|checked|unchecked|true|false)$/i;
const SECRET = /passw|passcode|api.?key|access.?key|private.?key|security code|verification|recovery|seed phrase|(?:account|routing|social security) ?(?:no|num)|card|cvv|cvc|\bpin\b|\botp\b|one-time|iban|ssn|secret|token/i;
const tidy = s => String(s == null ? '' : s).replace(/\s+/g, ' ').trim();
const shown = e => e.getClientRects().length > 0;
const popup = e => {                    // a menu, tip or drawer floating over the page: it is gone when the page is opened again
  for (let p = e; p && p !== document.body; p = p.parentElement || p.getRootNode().host) {
    const at = getComputedStyle(p).position;
    if (at === 'absolute' || at === 'fixed') { const r = p.getBoundingClientRect(); if (r.width * r.height < window.innerWidth * window.innerHeight / 2) return true; }
  }
  return false;
};
const textOf = e => tidy(e.innerText != null ? e.innerText : e.textContent);
const byId = (e, id) => { const r = e.getRootNode(); return r.getElementById ? r.getElementById(id) : null; };
const labelOf = e => {
  const named = (e.getAttribute('aria-labelledby') || '').split(/\s+/).filter(Boolean).map(i => { const n = byId(e, i); return n ? textOf(n) : ''; }).join(' ');
  const wrap = e.closest('label');
  const found = [e.getAttribute('aria-label'), named, ...[...(e.labels || [])].map(textOf), wrap && textOf(wrap), e.title, e.getAttribute('data-original-title'),
    e.tagName === 'INPUT' || e.tagName === 'SELECT' || e.tagName === 'TEXTAREA' ? '' : textOf(e), e.placeholder].map(v => typeof v === 'string' ? v : '');
  return (found.map(tidy).find(t => t && !STATE.test(t)) || '').slice(0, 80);
};
const around = (e, own) => {           // the row or section a control belongs to: two 'Delete' boxes are told apart by it
  const row = e.closest('li,tr,[role=row],[role=listitem]');
  if (row && !row.closest('nav,[role=menu],[role=listbox]')) {
    const t = textOf(row).split(' ').filter(w => !STATE.test(w)).join(' ').replace(own, '').trim();
    if (t) return t.slice(0, 60);
  }
  let p = e.parentElement;
  for (let i = 0; p && i < 6; i++, p = p.parentElement || (p.getRootNode().host || null)) {
    const head = p.querySelector('legend,h1,h2,h3,h4,h5,h6,[class*=title i],[class*=heading i],[class*=label i]');
    const t = head && !head.contains(e) ? textOf(head) : '';
    if (t && !STATE.test(t) && t !== own) return t.slice(0, 60);
  }
  return '';
};
const codeName = e => [e.name, e.id].find(v => typeof v === 'string' && v) || '';   // a name only the site's authors see: the last resort
const put = (box, name, value, e, kind) => {
  name = tidy(name) || kind; let key = name, n = 2;
  while (key in box) key = name + ' ~' + n++;
  box[key] = value;
  if (e && args.set && key in args.set && box === out.controls) found.push([key, e, kind, value]);
};
const found = [], groups = new Map(), rowBoxes = [];
const all = [];
const walk = root => { for (const e of root.querySelectorAll('*')) { all.push(e); if (e.shadowRoot) walk(e.shadowRoot); } };
walk(document);
const optionName = (e, i) => labelOf(e).replace(new RegExp('^' + (e.name || '\u0000').replace(/[^\w-]/g, '.') + '$'), '') || tidy(e.value && e.value !== 'on' ? e.value : '') || 'option ' + i;
for (const e of all) {
  const t = e.tagName, role = e.getAttribute('role') || '', type = t === 'INPUT' ? String(e.type).toLowerCase() : '';
  if (t === 'INPUT' && type === 'radio' || role === 'radio' || role === 'menuitemradio') {
    const box = e.closest('[role=radiogroup],fieldset,[role=menu]') || e.parentElement;
    const id = t === 'INPUT' && e.name ? e.name : box;
    if (!groups.has(id)) groups.set(id, []);
    groups.get(id).push(e);
  } else if (t === 'INPUT' && type === 'checkbox' || role === 'checkbox' || role === 'switch' || role === 'menuitemcheckbox') {
    const on = t === 'INPUT' ? e.checked : e.getAttribute('aria-checked') === 'true';
    const own = labelOf(e), near = around(e, own);
    put(out.controls, near && near !== own && !own.includes(near) ? (own ? own + ' \u00b7 ' + near : near) : own || codeName(e), on ? 'on' : 'off', e, 'tick');
  } else if (t === 'SELECT') {
    const o = e.selectedOptions[0];
    put(out.controls, labelOf(e) || around(e, '') || codeName(e) || 'list', o ? tidy(o.textContent).slice(0, 80) : '', e, 'select');
  } else if (e.hasAttribute('aria-pressed')) {
    const own = labelOf(e), near = around(e, own);
    put(out.controls, near && near !== own ? own + ' \u00b7 ' + near : own, e.getAttribute('aria-pressed') === 'true' ? 'on' : 'off', e, 'tick');
  } else if ((t === 'TEXTAREA' || t === 'INPUT' && /^(text|number|email|tel|url|range|date|time|month|color|)$/.test(type)) && shown(e)) {
    const own = labelOf(e), hint = [own, e.name, e.id, e.autocomplete].join(' ');
    if (SECRET.test(hint) || /\bsearch\b|^q$|query/i.test([own, e.name, e.id, role].join(' ')) || e.closest('[role=search]')) continue;
    const near = around(e, own);
    put(out.controls, (near && near !== own ? (own ? own + ' \u00b7 ' : '') + near : own) || codeName(e), tidy(e.value).slice(0, 200), null, 'field');
  } else if (/^H[123]$/.test(t) && shown(e) && out.headings.length < 12) { const h = textOf(e); if (h) out.headings.push(h.slice(0, 80)); }
  if (/^(A|BUTTON)$/.test(t) || role === 'button' || role === 'link') {        // a cart or wish list counter: how most shops show what was added
    const hint = [e.getAttribute('aria-label'), e.getAttribute('href'), e.getAttribute('class'), e.id, textOf(e)].map(v => typeof v === 'string' ? v : '').join(' ');
    const what = hint.match(/\b(cart|bag|basket|wish ?list|favou?rites|compare)\b/i), n = (textOf(e) + ' ' + (e.getAttribute('aria-label') || '')).match(/(?:^|[^\d.,$\u20ac\u00a3])(\d{1,3})(?![\d.,%])/);
    if (what && n && textOf(e).length < 40 && shown(e) && !e.closest('main li,main tr')) {
      const key = 'Items in ' + what[1].toLowerCase(); if (!(key in out.controls)) out.controls[key] = n[1];
    }
  }
  if ((t === 'LI' || t === 'TR' || role === 'listitem' || role === 'row') && rowBoxes.length < 400 && shown(e)
      && !e.closest('nav,header,footer,[role=menu],[role=menubar],[role=listbox],[role=navigation],[role=tablist],[role=contentinfo]') && !popup(e)) rowBoxes.push(e);
}
for (const [, options] of groups) {
  const at = options.findIndex(e => e.tagName === 'INPUT' ? e.checked : e.getAttribute('aria-checked') === 'true');
  const first = options[0], box = first.closest('[role=radiogroup],fieldset');
  const legend = box && (tidy(box.getAttribute('aria-label')) || (box.querySelector('legend') && textOf(box.querySelector('legend'))));
  const name = tidy(legend) || around(first, labelOf(first)) || tidy(first.name) || 'choice';
  const names = options.map((e, i) => optionName(e, i + 1).slice(0, 60));
  put(out.controls, name.slice(0, 80), at < 0 ? '' : names[at], {options, names}, 'choice');
}
for (const e of rowBoxes) {
  if (e.querySelector('li,tr,[role=listitem],[role=row]')) continue;
  const t = textOf(e).split(' ').filter(w => !STATE.test(w)).join(' ');
  if (t && t.length <= 160 && Object.keys(out.rows).length < 150) put(out.rows, t, 'shown', null, 'row');
}
for (const [key, e, kind, value] of found) {      // put a control back the way a person would: by using it
  const want = args.set[key];
  if (value === want) continue;
  if (kind === 'choice') { const i = e.names.indexOf(want); if (i >= 0) { e.options[i].click(); out.set.push(key); } }
  else if (kind === 'select') { const i = [...e.options].findIndex(o => tidy(o.textContent).slice(0, 80) === want);
    if (i >= 0) { e.selectedIndex = i; e.dispatchEvent(new Event('input', {bubbles: true})); e.dispatchEvent(new Event('change', {bubbles: true})); out.set.push(key); } }
  else if (kind === 'tick') { e.click(); out.set.push(key); }
}
try { for (let i = 0; i < localStorage.length; i++) { const k = localStorage.key(i); out.local[k] = localStorage.getItem(k); } } catch (error) {}
if (args.click) {
  const dx = args.offset ? args.offset[0] : window.screenX + (window.outerWidth - window.innerWidth) / 2;
  const dy = args.offset ? args.offset[1] : window.screenY + (window.outerHeight - window.innerHeight);
  let e = document.elementFromPoint(args.click[0] - dx, args.click[1] - dy);
  while (e && e.shadowRoot) { const inner = e.shadowRoot.elementFromPoint(args.click[0] - dx, args.click[1] - dy); if (!inner || inner === e) break; e = inner; }
  const b = e && e.closest('button,a,input,[role=button],label,summary');
  out.clicked = about(b || e, b);
}
if (args.focus) out.clicked = about(document.activeElement, null);
function about(e, b) {
  if (!e || !e.tagName) return null;
  const f = e.form || e.closest('form');
  const submits = !!b && (b.tagName === 'BUTTON' && (b.type || 'submit') === 'submit' || b.tagName === 'INPUT' && /submit|image/.test(b.type)) || !!args.focus && e.tagName === 'INPUT';
  return {tag: e.tagName.toLowerCase(), label: e.tagName === 'INPUT' && /submit|button/.test(e.type) ? tidy(e.value) : labelOf(e), submits: submits && !!f,
    method: f ? (f.getAttribute('method') || 'get').toLowerCase() : '', search: !!f && (f.getAttribute('role') === 'search' || !!f.querySelector('input[type=search],input[name=q]')),
    to: f ? String(f.getAttribute('action') || '').slice(0, 200) : ''};
}
out.url = location.href; out.title = document.title; out.doc = performance.timeOrigin; out.ready = document.readyState;
return JSON.stringify(out);
}'''
BIG = 40_000   # a saved value longer than this is only fingerprinted: it can be compared, not written back


class Socket:
    """Just enough of a WebSocket for one local browser tab."""
    def __init__(self, url):
        host, path = url.split('://', 1)[1].split('/', 1)
        name, port = host.rsplit(':', 1)
        self.sock = socket.create_connection((name, int(port)), timeout=25)
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((f'GET /{path} HTTP/1.1\r\nHost: {host}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n'
                           f'Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n').encode())
        self.buffer = b''
        while b'\r\n\r\n' not in self.buffer:
            self.buffer += self._more()
        self.buffer = self.buffer.split(b'\r\n\r\n', 1)[1]
        self.last = 0

    def _more(self):
        data = self.sock.recv(1 << 16)
        if not data:
            raise ConnectionError('The browser closed the connection')
        return data

    def _take(self, n):
        while len(self.buffer) < n:
            self.buffer += self._more()
        out, self.buffer = self.buffer[:n], self.buffer[n:]
        return out

    def _frame(self, code, data):
        mask = os.urandom(4)
        size = len(data)
        head = bytes([0x80 | code]) + (bytes([0x80 | size]) if size < 126 else bytes([0x80 | 126]) + struct.pack('>H', size) if size < 65536
                                       else bytes([0x80 | 127]) + struct.pack('>Q', size))
        body = (int.from_bytes(data, 'big') ^ int.from_bytes((mask * (size // 4 + 1))[:size], 'big')).to_bytes(size, 'big') if size else b''
        self.sock.sendall(head + mask + body)

    def _message(self):
        whole = b''
        while True:
            first, second = self._take(2)
            size = second & 127
            if size == 126:
                size = struct.unpack('>H', self._take(2))[0]
            elif size == 127:
                size = struct.unpack('>Q', self._take(8))[0]
            data, code = self._take(size), first & 15
            if code == 9:
                self._frame(10, data)
            elif code == 8:
                raise ConnectionError('The browser closed the connection')
            elif code in (0, 1, 2):
                whole += data
                if first & 0x80:
                    return json.loads(whole)

    def call(self, method, **params):
        self.last += 1
        mine = self.last
        self._frame(1, json.dumps({'id': mine, 'method': method, 'params': params}).encode())
        while True:
            reply = self._message()
            if reply.get('method') == 'Page.javascriptDialogOpening' and reply['params'].get('type') == 'beforeunload':
                self.last += 1   # leaving the page is the point; every other dialog is the person's to answer
                self._frame(1, json.dumps({'id': self.last, 'method': 'Page.handleJavaScriptDialog', 'params': {'accept': True}}).encode())
            if reply.get('id') == mine:
                if 'error' in reply:
                    raise RuntimeError(method + ': ' + str(reply['error'].get('message')))
                return reply.get('result') or {}


class Tab:
    def __init__(self, port):
        with urllib.request.urlopen(f'http://127.0.0.1:{port}/json', timeout=5) as res:
            pages = [p for p in json.load(res) if p.get('type') == 'page' and p.get('webSocketDebuggerUrl')
                     and not p['url'].startswith(('chrome-extension:', 'devtools:'))]
        if not pages:
            raise RuntimeError('No page is open in the browser')
        best = None
        for page in pages[:12]:   # the one the person sees: focused, else visible
            try:
                link = Socket(page['webSocketDebuggerUrl'])
                value = link.call('Runtime.evaluate', expression='(document.hasFocus()?2:0)+(document.visibilityState=="visible"?1:0)')['result'].get('value') or 0
            except Exception:
                continue
            if best is None or value > best[0]:
                best = (value, link)
            if value == 3:
                break
        if best is None:
            raise RuntimeError('No page in the browser could be read')
        self.link = best[1]
        self.link.call('Page.enable')

    def run(self, args):
        for attempt in range(3):   # a page that is loading throws its context away under us
            try:
                frame = self.link.call('Page.getFrameTree')['frameTree']['frame']['id']
                world = self.link.call('Page.createIsolatedWorld', frameId=frame, worldName='time-machine')['executionContextId']
                got = self.link.call('Runtime.evaluate', expression='(' + PAGE + ')(' + json.dumps(args) + ')', contextId=world, returnByValue=True)
                if got.get('exceptionDetails'):
                    raise RuntimeError(str(got['exceptionDetails'].get('exception', {}).get('description') or got['exceptionDetails'].get('text'))[:300])
                return json.loads(got['result']['value'])
            except (RuntimeError, KeyError):
                if attempt == 2:
                    raise
                time.sleep(0.7)

    def settle(self, longest=12):
        until = time.time() + longest
        while time.time() < until:
            try:
                if self.link.call('Runtime.evaluate', expression='document.readyState')['result'].get('value') == 'complete':
                    return
            except RuntimeError:
                pass
            time.sleep(0.25)

    def cookies(self):
        kept = {}
        for c in self.link.call('Network.getCookies').get('cookies', []):
            if not c.get('httpOnly'):   # a script on the page cannot read these either: they are sign-ins, not settings
                kept['|'.join((c['name'], c['domain'], c['path']))] = {k: c[k] for k in ('name', 'value', 'domain', 'path', 'secure', 'sameSite', 'expires', 'session') if k in c}
        return kept

    def snap(self, args):
        state = self.run(args)
        state['cookies'] = self.cookies()
        for k, v in state['local'].items():
            if len(v) > BIG:
                state['local'][k] = {'big': len(v), 'crc': zlib.crc32(v.encode())}
        return state

    def open(self, url, wait=1.5):
        """By address, through an empty page: always a fresh GET, so a form the page came from is never sent again."""
        self.link.call('Page.navigate', url='about:blank')
        self.settle(3)
        error = self.link.call('Page.navigate', url=url).get('errorText')
        if error:
            raise RuntimeError('The page could not be opened: ' + error)
        self.settle()
        time.sleep(wait)

    def write(self, local, cookies):
        for key, value in local.items():
            change = f'localStorage.removeItem({json.dumps(key)})' if value is None else f'localStorage.setItem({json.dumps(key)},{json.dumps(value)})'
            self.link.call('Runtime.evaluate', expression=change)
        for key, value in cookies.items():
            name, domain, path = key.split('|', 2)
            if value is None:
                self.link.call('Network.deleteCookies', name=name, domain=domain, path=path)
            else:
                fields = {k: value[k] for k in ('name', 'value', 'domain', 'path', 'secure', 'sameSite') if k in value}
                if not value.get('session') and value.get('expires', -1) > 0:
                    fields['expires'] = value['expires']
                self.link.call('Network.setCookie', **fields)


def handle(args):
    tab = Tab(args.get('port') or 9222)
    if args.get('open'):
        tab.open(args['open'])
    if args.get('local') or args.get('cookies'):
        tab.write(args.get('local') or {}, args.get('cookies') or {})
        tab.open(args['open'])
    ask = {k: args[k] for k in ('click', 'offset', 'focus') if args.get(k)}
    if not args.get('open'):
        tab.settle(args.get('wait') or 8)
    if args.get('set'):
        done = tab.run({'set': args['set']})['set']
        time.sleep(1.5)
        tab.settle()
        return {**tab.snap({}), 'set': done}
    first = tab.snap(ask)
    if args.get('calm'):   # a row fades out, a total arrives: wait until the page stops changing
        for _ in range(6):
            time.sleep(0.5)
            again = tab.snap({})
            if all(again[part] == first[part] for part in ('url', 'doc', 'controls', 'rows', 'local', 'cookies')):
                break
            first = again
    if args.get('twice'):   # what moves by itself (clocks, counters, adverts) is not something the next click changed
        time.sleep(0.6)
        again = tab.snap({})
        first['restless'] = {part: sorted(k for k in set(first[part]) | set(again[part]) if first[part].get(k) != again[part].get(k))
                             for part in ('controls', 'rows', 'local', 'cookies')}
    return first


if __name__ == '__main__':
    try:
        given = sys.argv[1]
        result = handle(json.loads(open(given[1:], encoding='utf-8').read() if given.startswith('@') else zlib.decompress(base64.b64decode(given))))
    except Exception as error:
        result = {'error': (type(error).__name__ + ': ' + str(error))[:400]}
    print(base64.b64encode(zlib.compress(json.dumps(result).encode())).decode())
