// Hash router. Patterns like /s/:id/branches; handlers get {params, query} and return an element (or a promise of one).
// A returned element may carry a cleanup() function, called when the view is replaced (timers, listeners).
import { mount, h } from './dom.js';

const routes = [];
let target = null;
let current = null;
let renderId = 0;

export function route(pattern, handler) {
  const names = [];
  const source = pattern.split('/').map(part => {
    if (part.startsWith(':')) { names.push(part.slice(1)); return '([^/]+)'; }
    return part.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  }).join('/');
  routes.push({ regex: new RegExp('^' + source + '$'), names, handler });
}

export function parse(hash) {
  const raw = (hash || '').replace(/^#/, '') || '/';
  const [path, search] = raw.split('?');
  return { path: path || '/', query: Object.fromEntries(new URLSearchParams(search || '')) };
}

export function go(hash) {
  const next = hash.startsWith('#') ? hash : '#' + hash;
  if (location.hash === next) render(); else location.hash = next;
}

/** Replace the query part of the current hash without re-rendering (deep links for selection). */
export function setQuery(values) {
  const { path, query } = parse(location.hash);
  const merged = { ...query, ...values };
  for (const k of Object.keys(merged)) if (merged[k] === null || merged[k] === undefined || merged[k] === '') delete merged[k];
  const text = new URLSearchParams(merged).toString();
  history.replaceState(null, '', '#' + path + (text ? '?' + text : ''));
}

async function render() {
  const id = ++renderId;
  const { path, query } = parse(location.hash);
  if (current && typeof current.cleanup === 'function') { try { current.cleanup(); } catch (_) { /* ignore */ } }
  current = null;
  for (const r of routes) {
    const m = r.regex.exec(path);
    if (!m) continue;
    const params = Object.fromEntries(r.names.map((n, i) => [n, decodeURIComponent(m[i + 1])]));
    let el;
    if (target && target.firstChild) target.classList.add('loading');   // a slow screen shows it is on its way
    try { el = await r.handler({ params, query, path }); } catch (error) {
      el = errorScreen(error, path);
    }
    if (target) target.classList.remove('loading');
    if (id !== renderId) { if (el && typeof el.cleanup === 'function') el.cleanup(); return; }   // navigated away while loading
    current = el;
    mount(target, el);
    return;
  }
  mount(target, errorScreen(new Error('There is no page at ' + path + '.'), path, 'Page not found'));
}

/** An error page that keeps a way out: back to the sessions list, or try the same page again. */
function errorScreen(error, path, title = null) {
  const message = error && error.message || 'Unknown error';
  const missing = /not found/i.test(message);
  const heading = title || (/reach the Time Machine server/.test(message) ? 'Time Machine is not responding' : missing && path.startsWith('/s/') ? 'Session not found' : 'Something went wrong');
  const hint = missing && path.startsWith('/s/') ? 'It may have been created on another Time Machine data folder, or the link is mistyped.' : null;
  return h('div', { class: 'screen-error' }, h('strong', null, heading), h('span', null, message), hint ? h('span', { class: 'muted' }, hint) : null,
    h('div', { class: 'row', style: 'display:flex;gap:8px;margin-top:8px' },
      h('a', { class: 'btn btn-primary btn-sm', href: '#/sessions' }, 'Back to sessions'),
      h('button', { type: 'button', class: 'btn btn-secondary btn-sm', on: { click: () => render() } }, 'Try again')));
}

export function start(el, fallback = '/sessions') {
  target = el;
  window.addEventListener('hashchange', render);
  if (!location.hash || location.hash === '#' || location.hash === '#/') location.hash = '#' + fallback; else render();
}
