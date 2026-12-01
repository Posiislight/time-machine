// Screen 11: session management.
import { h, mount } from '../dom.js';
import { icon } from '../icons.js';
import { get } from '../api.js';
import { setTop, listNav } from '../shell.js';
import { statusBadge, recoveryChip, button, iconButton, tabs, kbd } from '../components.js';
import { go } from '../router.js';

const TABS = [{ key: 'all', label: 'All' }, { key: 'running', label: 'Running' }, { key: 'attention', label: 'Needs attention' }, { key: 'recovered', label: 'Recovered' }];
const STATUSES = [['', 'Any status'], ['running', 'Running'], ['paused', 'Paused'], ['awaiting review', 'Awaiting review'], ['recovering', 'Recovering'], ['idle', 'Idle']];
const COLUMNS = ['Session', 'Status', 'Website', 'Actions', 'Checkpoints', 'Recovery', 'Last activity', ''];

export function ago(iso, now = Date.now()) {
  const then = Date.parse(iso || '');
  if (!then) return '—';
  const seconds = Math.max(0, (now - then) / 1000);
  if (seconds < 90) return 'now';
  if (seconds < 3600) return Math.round(seconds / 60) + ' min ago';
  if (seconds < 86400) return Math.round(seconds / 3600) + ' h ago';
  if (seconds < 172800) return 'Yesterday';
  return Math.floor(seconds / 86400) + ' days ago';
}

export async function sessionsScreen({ query }) {
  const state = { filter: TABS.some(t => t.key === query.filter) || query.filter === 'archived' ? query.filter : 'all', site: '', q: '', status: '', selected: 0, rows: [], data: null };
  setTop({ title: 'All sessions', status: 'idle' });

  const nav = h('div', { class: 'nav-slot', style: { display: 'contents' } });
  const tabsSlot = h('div', { class: 'tabbar' });
  const body = h('div', { class: 'table' });
  const foot = h('div', { class: 'table-foot' });
  const menu = h('div', { class: 'menu', hidden: true });
  menu.hidden = true;
  const search = h('input', { type: 'search', placeholder: 'Search sessions or websites', 'aria-label': 'Search sessions or websites', 'data-search': '' });
  let timer = null;
  search.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(() => { state.q = search.value; load(); }, 200); });

  const open = row => go('/s/' + row.id);
  const select = index => {
    if (!state.rows.length) return;
    state.selected = Math.max(0, Math.min(state.rows.length - 1, index));
    [...body.querySelectorAll('.t-row:not(.t-head)')].forEach((r, i) => r.classList.toggle('sel', i === state.selected));
    const sel = body.querySelectorAll('.t-row:not(.t-head)')[state.selected];
    if (sel && sel.scrollIntoView) sel.scrollIntoView({ block: 'nearest' });
  };

  function setFilter(key) { state.filter = key; state.site = ''; load(); }

  function render() {
    const { counts, websites } = state.data;
    mount(nav, listNav({ active: state.filter === 'recovered' ? 'all' : state.filter, counts, websites, onFilter: setFilter, activeSite: state.site,
      onSite: host => { state.site = host; load(); } }));
    mount(tabsSlot, tabs(TABS, state.filter === 'archived' ? '' : state.filter, setFilter));
    const rows = state.rows;
    mount(body,
      h('div', { class: 't-row t-head' }, COLUMNS.map(c => h('div', { class: 't-cell' }, c))),
      rows.length ? rows.map((row, i) => h('div', { class: ['t-row', i === state.selected && 'sel'], tabindex: 0, role: 'row', on: {
        click: () => { select(i); },
        dblclick: () => open(row),
        keydown: e => { if (e.key === 'Enter') open(row); },
      } },
      h('div', { class: 't-cell col' }, h('span', { class: 't-title', title: row.title }, row.title), h('span', { class: 't-id' }, 'ses_' + row.id.slice(0, 8))),
      h('div', { class: 't-cell' }, statusBadge(row.status)),
      h('div', { class: 't-cell t-site' }, row.website ? [icon('globe', 12), h('span', { class: 't-site' }, row.website)] : h('span', { class: 'faint' }, '—')),
      h('div', { class: 't-cell' }, h('span', { class: 't-num' }, String(row.actions))),
      h('div', { class: 't-cell' }, h('span', { class: ['diamond', row.checkpoints ? '' : 'zero'] }), h('span', { class: 't-num' }, String(row.checkpoints))),
      h('div', { class: 't-cell' }, recoveryChip(row.recovery)),
      h('div', { class: 't-cell muted' }, ago(row.last_activity)),
      h('div', { class: 't-cell t-actions' }, button(row.status === 'running' ? 'Open' : 'Resume', { size: 'sm', onClick: e => { e.stopPropagation(); open(row); } }),
        iconButton('scan-search', { box: 26, size: 14, title: 'Inspect', onClick: e => { e.stopPropagation(); open(row); } }),
        iconButton('archive', { box: 26, size: 14, title: 'Archiving is not available yet', disabled: true })))) : h('div', { class: 'empty-state' }, 'No sessions match.'));
    const total = state.data.counts.all;
    mount(foot, h('span', null, `Showing ${rows.length} of ${total} · ${state.data.counts.archived} archived`),
      h('span', { class: 'keys' }, kbd('J'), kbd('K'), h('span', null, 'navigate · ↵ open')));
  }

  async function load() {
    const filter = state.filter === 'all' ? undefined : state.filter;
    try {
      state.data = await get('/api/ui/sessions', { filter, q: state.site || undefined });
      // a free-text query and a website selection narrow together
      state.rows = state.data.sessions.filter(r => (!state.site || r.website === state.site) && (!state.status || r.status === state.status)
        && (!state.q || (r.title + ' ' + r.website).toLowerCase().includes(state.q.toLowerCase())));
      state.selected = Math.min(state.selected, Math.max(state.rows.length - 1, 0));
      render();
    } catch (error) {
      mount(body, h('div', { class: 'empty-state inline-error' }, error.message));
    }
  }

  const filterButton = button('Filter', { icon: 'list-filter', onClick: () => { menu.hidden = !menu.hidden; } });
  const rebuildMenu = () => mount(menu, STATUSES.map(([value, label]) => h('button', { type: 'button', class: state.status === value ? 'on' : '', on: { click: () => {
    state.status = value; menu.hidden = true; rebuildMenu(); load(); } } }, h('span', { class: 'check' }, state.status === value ? icon('check', 13) : null), label)));
  rebuildMenu();

  const onKey = e => {
    if (e.target && ['INPUT', 'SELECT', 'TEXTAREA'].includes(e.target.tagName)) { if (e.key === 'Escape') e.target.blur(); return; }
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    if (e.key === 'j' || e.key === 'ArrowDown') { e.preventDefault(); select(state.selected + 1); }
    else if (e.key === 'k' || e.key === 'ArrowUp') { e.preventDefault(); select(state.selected - 1); }
    else if (e.key === 'Enter' && state.rows[state.selected] && !(e.target && e.target.closest && e.target.closest('button'))) open(state.rows[state.selected]);
    else if (e.key === '/') { e.preventDefault(); search.focus(); }
  };
  document.addEventListener('keydown', onKey);

  const screen = h('div', { class: 'screen' }, nav,
    h('div', { class: 'page' },
      h('div', { class: 'page-head' }, h('div', null, h('h1', null, 'Sessions'), h('p', null, 'Recent agent sessions on your Maritime workspace')),
        h('div', { class: 'head-tools' }, h('label', { class: 'search-box' }, icon('search', 13), search), filterButton, menu)),
      tabsSlot, body, foot));
  screen.cleanup = () => { document.removeEventListener('keydown', onKey); clearTimeout(timer); };
  await load();
  return screen;
}
