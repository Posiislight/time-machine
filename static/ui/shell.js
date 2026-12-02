// Top bar and the left navigation used by the list screens.
import { h, mount } from './dom.js';
import { icon } from './icons.js';
import { pill, iconButton, statusBadge, button } from './components.js';
import { appState } from './api.js';

let top = null;
let connection = { checked: false, configured: false };

export function init(el) {
  top = el;
  appState().then(s => { connection = { checked: true, configured: !!s.maritimeConfigured }; if (last) setTop(last); }).catch(() => { connection = { checked: true, configured: false }; });
}

let last = null;

/**
 * options: {title, sessionId, status ('running'|'paused'|...|null), mode (text pill), branch, branches (count), live (pill override [label, tone])}
 */
export function setTop(options = {}) {
  last = options;
  if (!top) return;
  const { title = 'All sessions', status = 'idle', mode = null, branch = 'main', branches = 0, sessionId = null, statusPill = null, simulated = false } = options;
  // every session screen says plainly whether it is a scripted simulation or a real agent run
  const kind = simulated ? h('span', { title: 'A scripted scenario. No real agent, computer, website or account is involved.' }, pill('Simulated · no real site', 'warn'))
    : sessionId ? h('span', { title: 'A real agent session. Its actions reached real systems.' }, pill('Real session', 'ok')) : null;
  const brand = h('a', { class: 'brand', href: '#/sessions', 'aria-label': 'Time Machine home' },
    h('span', { class: 'brand-mark' }, icon('history', 14, '#fff')),
    h('span', { class: 'brand-text' }, h('strong', null, 'Time Machine'), h('small', null, 'for Maritime')));
  const crumb = h('div', { class: 'crumb' }, icon('folder-clock', 14), h('a', { href: '#/sessions' }, 'Sessions'), h('span', { class: 'faint' }, '/'),
    h('strong', null, title), icon('chevron-down', 13));
  const branchButton = sessionId ? h('a', { class: 'branch-select', href: '#/s/' + sessionId + '/branches', title: 'Branches' },
    icon('git-branch', 13, 'var(--info)'), h('span', { class: 'mono' }, branch), h('span', { class: 'faint' }, branches ? '· ' + branches + ' branch' + (branches === 1 ? '' : 'es') : ''),
    icon('chevrons-up-down', 12)) : h('span', { class: 'branch-select' }, icon('git-branch', 13, 'var(--info)'), h('span', { class: 'mono' }, 'main'));
  const link = h('span', { class: 'conn' }, h('span', { class: ['conn-dot', connection.configured && 'on'] }),
    h('span', null, connection.configured ? 'Maritime · connected' : 'Maritime · not connected'));
  mount(top,
    h('div', { class: 'top-left' }, brand, h('span', { class: 'top-sep' }), crumb, statusPill || (simulated && status === 'simulated' ? null : statusBadge(status)), kind, mode ? pill(mode, 'warn') : null),
    h('div', { class: 'top-right' }, branchButton, link,
      iconButton('search', { title: 'Search sessions (/)', onClick: () => { const f = document.querySelector('[data-search]'); if (f) f.focus(); } }),
      h('a', { class: 'icon-btn', href: '/classic', title: 'Settings — opens the classic dashboard (keys and connections)', 'aria-label': 'Settings', style: { width: '28px', height: '28px' } }, icon('settings-2', 15)),
      h('span', { class: 'avatar' }, 'TM')));
}

/** Left navigation for the list screens. active: 'all'|'running'|'attention'|'archived'|'demo'. */
export function listNav({ active = 'all', counts = null, websites = [], onFilter = null, onSite = null, activeSite = null, withNew = true, demoActive = false } = {}) {
  const item = (iconName, label, count, on, click, key) => h('button', { type: 'button', class: ['nav-item', on && 'active'], on: { click }, 'data-nav': key },
    icon(iconName, 14, on ? '#fff' : null), h('span', { class: 'nav-label' }, label), count !== null && count !== undefined ? h('span', { class: 'nav-count' }, String(count)) : null);
  const go = key => () => (onFilter ? onFilter(key) : (location.hash = '#/sessions' + (key === 'all' ? '' : '?filter=' + key)));
  const c = counts || {};
  return h('nav', { class: 'left-nav', 'aria-label': 'Sessions' },
    withNew ? button('New session', { kind: 'primary', block: true, onClick: () => { location.hash = '#/demo'; } }) : null,
    withNew ? h('div', { class: 'nav-gap' }) : null,
    item('layers', 'All sessions', counts ? c.all : null, active === 'all' && !demoActive, go('all'), 'all'),
    item('radio', 'Running', counts ? c.running : null, active === 'running', go('running'), 'running'),
    item('triangle-alert', 'Needs attention', counts ? c.attention : null, active === 'attention', go('attention'), 'attention'),
    item('archive', 'Archived', counts ? c.archived : null, active === 'archived', go('archived'), 'archived'),
    websites.length ? h('div', { class: 'nav-gap lg' }) : null,
    websites.length ? h('span', { class: 'eyebrow' }, 'Websites') : null,
    websites.map(w => item('globe', w.host, w.count, activeSite === w.host, () => onSite && onSite(activeSite === w.host ? '' : w.host), 'site')),
    h('div', { class: 'nav-spacer' }),
    h('button', { type: 'button', class: ['demo-card', demoActive && 'active'], on: { click: () => { location.hash = '#/demo'; } } }, icon('circle-play', 14, 'var(--warn)'),
      h('span', { class: 'demo-card-text' }, h('strong', null, 'Demonstration mode'), h('small', null, 'Simulated scenarios'))));
}
