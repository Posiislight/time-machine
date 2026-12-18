// Frame: left rail (applications and Time Machine), execution context bar and the guided-demo phase bar.
import { h, mount } from '../dom.js';
import { icon } from '../icons.js';
import { pill, button, modal } from '../components.js';
import { setTop } from '../shell.js';
import { api, act, APPS, nav, presenting, setPresenting, healthPill, num } from './core.js';

const PHASE_VIEW = { 1: 'objective', 2: 'agent', 3: 'ops', 4: 'history', 5: 'rewind', 6: 'rewind', 7: 'branch', 8: 'compare' };
export const VIEWS = ['objective', 'agent', 'ops', 'storefront', 'inventory', 'fulfilment', 'marketing', 'procurement', 'history', 'rewind', 'branch', 'compare'];

function railItem(view, label, active, glyph, opts = {}) {
  return h('a', { class: ['rail-item', active && 'active', opts.locked && 'locked'], href: '#/lab/' + view, 'data-view': view },
    opts.color ? h('span', { class: 'dot', style: { background: opts.color } }) : icon(glyph, 14, active ? '#fff' : null), h('span', { class: 'grow' }, label), opts.flag ? h('span', { class: 'flag', title: 'Deviates from the instruction' }) : null);
}

function bar(ov) {
  const orig = ov.branches.find(b => b.kind === 'original');
  const alt = ov.branches.find(b => b.kind === 'alternative');
  const live = alt && alt.execution && alt.execution.status !== 'ready' ? alt : orig;
  const seg = (label, value) => h('span', { class: 'seg-info' }, label, h('strong', null, value));
  return [
    live ? seg('Execution', live.execution.id) : seg('Execution', 'not started'),
    live ? seg('Branch', live.id + ' · ' + live.kind) : null,
    live ? pill(live.execution.status === 'ready' ? 'Ready' : live.execution.status, live.execution.status === 'completed' ? 'ok' : live.execution.status === 'failed' ? 'bad' : 'info') : null,
    orig ? seg('Agent mutations', String(ov.counts.agent_mutations)) : null,
    seg('Human events', String(ov.counts.human_events)), seg('Checkpoints', String(ov.counts.checkpoints)),
    orig ? seg('Original', orig.status) : null,
    h('span', { class: 'grow' }), healthPill(ov.dashboard.health, ov.dashboard.failing),
    h('span', { class: 'seg-info', title: 'Virtual demo clock. The machine clock is never used.' }, icon('clock', 12), 'Virtual · ', h('strong', null, ov.clock.eastern)),
  ];
}

function phaseBar(ov, view) {
  const current = Object.entries(PHASE_VIEW).filter(([, v]) => v === view).map(([n]) => Number(n));
  const now = current.length ? (current.includes(ov.phase) ? ov.phase : current[0]) : ov.phase;
  const items = ov.phases.map(p => {
    const locked = p.n > ov.unlocked;
    return h('button', { type: 'button', class: ['phase', p.n < ov.unlocked && p.n < now && 'done', p.n === now && 'now', locked && 'locked'], disabled: locked, 'data-phase': p.n,
      on: { click: () => nav(PHASE_VIEW[p.n]) } }, h('span', { class: 'n' }, String(p.n)), p.title);
  });
  const back = button('Back', { size: 'sm', icon: 'arrow-left', disabled: now <= 1, onClick: () => nav(PHASE_VIEW[now - 1]) });
  const next = button('Next', { size: 'sm', kind: 'primary', disabled: now >= ov.unlocked, onClick: () => nav(PHASE_VIEW[now + 1]) });
  next.dataset.next = '1';
  return h('div', { class: 'phases', 'data-testid': 'phase-bar' }, items, h('span', { class: 'grow' }), back, next);
}

export function frame(ov, view, body, { onReset } = {}) {
  const rail = h('nav', { class: 'lab-rail', 'aria-label': 'Flash sale lab' });
  const barEl = h('div', { class: 'ctxbar', 'data-testid': 'ctxbar' });
  const phases = h('div', { class: 'phases-slot', style: { display: 'contents' } });
  const dashChecks = ov.dashboard.checks;
  const deviates = ids => ov.dashboard.health !== 'restored' && dashChecks.some(c => ids.includes(c.id) && !c.ok);
  const flags = { storefront: deviates(['product', 'discount', 'stacking', 'published']), inventory: deviates(['units', 'limit']), fulfilment: deviates(['delivery', 'fee', 'priority']),
    marketing: deviates(['audience', 'schedule', 'sent']), procurement: deviates(['po']) };
  const orig = ov.branches.find(b => b.kind === 'original');
  const present = presenting();

  const clockText = h('strong', null, ov.clock.eastern);
  const toggle = h('button', { type: 'button', class: ['rail-item', present && 'active'], 'data-testid': 'present-toggle', on: { click: () => { setPresenting(!presenting()); location.reload(); } } },
    icon('circle-play', 14, present ? '#fff' : null), h('span', { class: 'grow' }, 'Presentation mode'), pill(present ? 'On' : 'Off', present ? 'info' : 'neutral'));
  const reset = button('Reset demo', { kind: 'danger', icon: 'rotate-ccw', size: 'sm', block: true, onClick: () => {
    modal('Reset the demo?', h('p', { class: 'muted' }, 'This restores the seeded business data, clears every execution, branch, recovery and simulated job, and restores the virtual clock. It never touches real systems.'), [
      { label: 'Cancel' }, { label: 'Reset demo', kind: 'danger', onClick: async () => { await act('reset'); setPresenting(presenting()); sessionStorage.clear(); if (location.hash === '#/lab/objective') location.reload(); else nav('objective'); } }]);
  } });
  reset.dataset.testid = 'reset';
  mount(rail,
    h('span', { class: 'eyebrow group' }, 'Business'), railItem('objective', '1 · Objective', view === 'objective', 'file-text'), railItem('agent', '2 · Agent execution', view === 'agent', 'sparkles'),
    railItem('ops', '3 · Operations dashboard', view === 'ops', 'layers'),
    h('span', { class: 'eyebrow group' }, 'Applications'), ...Object.keys(flags).map(a => railItem(a, APPS[a].title.replace(' Management', '').replace(' Admin', ' admin'), view === a, null, { color: APPS[a].color, flag: orig && flags[a] })),
    h('span', { class: 'eyebrow group' }, 'Time Machine'), railItem('history', '4 · Execution history', view === 'history', 'history'),
    railItem('rewind', '5-6 · Rewind & recovery', view === 'rewind', 'rotate-ccw'), railItem('branch', '7 · Alternative branch', view === 'branch', 'git-branch-plus', { locked: !ov.verified }),
    railItem('compare', '8 · Comparison', view === 'compare', 'arrow-left-right', { locked: ov.unlocked < 8 }),
    h('div', { class: 'rail-foot' }, toggle, h('div', { class: 'clock-card' }, h('span', null, 'Virtual clock · ', ov.clock.timezone), clockText,
      h('span', null, 'Tomorrow 9 AM ET = ', ov.clock.tomorrow_9am_et)), reset));
  mount(barEl, ...bar(ov));
  if (present) mount(phases, phaseBar(ov, view));
  const content = h('div', { class: ['lab-body', (view === 'history' || view === 'rewind') && 'wide'], 'data-view-body': view }, body);
  const main = h('div', { class: 'lab-main' }, barEl, phases, content);
  const root = h('div', { class: 'lab', 'data-testid': 'lab' }, rail, main);
  setTop({ title: 'Flash Sale Lab', status: 'idle', statusPill: pill('Sandbox · virtual clock', 'warn') });
  // context stays current while the presenter moves between applications
  let stopped = false;
  const refresh = async () => {
    if (stopped) return;
    try { const next = await api('overview'); mount(barEl, ...bar(next)); clockText.textContent = next.clock.eastern; if (presenting()) mount(phases, phaseBar(next, view)); } catch (_) { /* keep the last bar */ }
    if (!stopped) timer = setTimeout(refresh, 1500);
  };
  let timer = setTimeout(refresh, 1500);
  root.cleanup = () => { stopped = true; clearTimeout(timer); if (body.cleanup) body.cleanup(); };
  return root;
}
