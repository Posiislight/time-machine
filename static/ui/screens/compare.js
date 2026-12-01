// Screen 05: compare two branches side by side.
import { h, mount } from '../dom.js';
import { icon } from '../icons.js';
import { get } from '../api.js';
import { setTop } from '../shell.js';
import { go } from '../router.js';
import { button, chip, iconButton, reversibility, stateTable, emptyState } from '../components.js';
import { pad, plural, duration, callout, statTile } from './common.js';

const STATUS = { active: ['info', 'ACTIVE'], live: ['info', 'ACTIVE'], draft: ['warn', 'DRAFT'], historical: ['neutral', 'HISTORICAL'] };

export async function compareScreen({ params }) {
  const id = params.id;
  const [session, data] = await Promise.all([get('/api/ui/session', { id }), get('/api/ui/compare', { id, a: params.a, b: params.b })]);
  const S = { show: 'differences' };
  const names = session.branches.map(b => b.name);
  const fork = data.fork.checkpoint;
  const root = h('div', { class: 'cmp' });
  const only = { a: new Set(data.only_a), b: new Set(data.only_b) };

  setTop({ title: session.title, status: session.status, mode: session.title.startsWith('[Demo]') ? 'Recorded demo' : null, sessionId: id, branches: session.branches.length });

  const branchPicker = (side, name, role) => {
    const b = session.branches.find(x => x.name === name) || {};
    const [tone, label] = STATUS[b.status] || ['neutral', String(b.status || '').toUpperCase()];
    const select = h('select', { 'aria-label': role + ' branch', class: 'pick', on: { change: e => go('/s/' + id + '/compare/' + encodeURIComponent(side === 'a' ? e.target.value : params.a) + '/' + encodeURIComponent(side === 'b' ? e.target.value : params.b)) } },
      names.map(n => h('option', { value: n, selected: n === name }, n)));
    select.value = name;
    return h('div', { class: 'pick-card' }, icon('git-branch', 14, 'var(--info)'), h('strong', { class: 'mono' }, name), chip(label, tone), h('span', { class: 'grow' }), h('span', { class: 'faint' }, role), select);
  };

  function column(key, side, other) {
    const bad = side.failed > 0 || side.irreversible_effects.length > 0;
    const tone = bad ? 'bad' : 'ok';
    const last = side.effects.filter(e => e.reversibility !== 'read-only').slice(-1)[0];
    const finalText = Object.entries(side.final).slice(0, 4).map(([k, v]) => `${k} ${v}`).join(' · ');
    const verification = side.verification.total
      ? h('div', { class: 'vline' }, icon(side.verification.matched === side.verification.total ? 'shield-check' : 'triangle-alert', 14, side.verification.matched === side.verification.total ? 'var(--ok)' : 'var(--warn)'),
        h('span', null, `${side.verification.matched} of ${side.verification.total} checks match the recorded state`))
      : h('div', { class: 'vline' }, icon('circle-alert', 14, 'var(--warn)'), h('span', null, 'Not verified — no checks were recorded on this branch'));
    const own = side.effects.filter(e => !e.shared);
    const shown = S.show === 'everything' ? side.effects : own;
    const mine = key === 'a' ? only.a : only.b, theirs = key === 'a' ? only.b : only.a;
    const removed = other.effects.filter(e => theirs.has(e.id));
    const diffRows = side.diff.map(r => ({ field: r.field, before: r.before, after: r.after, tone: bad ? 'warn' : 'ok' }));
    const actionRows = key === 'b'
      ? [...shown.map(e => h('div', { class: ['act-r', !e.shared && 'add'] }, h('span', { class: 'mono' }, e.shared ? ' ' : '+'), h('span', { class: 'grow' }, `#${pad(e.seq)} ${e.description}`), reversibility(e.reversibility))),
        removed.length ? h('div', { class: 'act-r gone' }, h('span', { class: 'mono' }, '−'), h('span', { class: 'grow' }, removed.map(e => `#${pad(e.seq)} ${e.description}`).join(' · '))) : null]
      : shown.map(e => h('div', { class: ['act-r', e.status === 'not_completed' && 'failed'] }, h('span', { class: 'mono faint' }, '#' + pad(e.seq)), h('span', { class: 'grow' }, e.description),
        e.status === 'not_completed' ? chip('failed', 'bad', 'x') : reversibility(e.reversibility)));
    return h('section', { class: 'cmp-col' },
      callout(tone, `Outcome: ${plural(side.actions, 'action')}, ${side.failed} failed, ${side.irreversible_effects.length} irreversible`,
        [finalText, last ? 'Last change: ' + last.description + '.' : null].filter(Boolean).join(' · ') || 'No state was recorded on this branch.', bad ? 'circle-x' : 'shield-check'),
      h('div', { class: 'stats' }, statTile(side.actions, 'actions'), statTile(side.failed, 'failed', side.failed ? 'bad' : 'ok'),
        statTile(side.irreversible_effects.length, 'irreversible', side.irreversible_effects.length ? 'bad' : 'ok'), statTile(duration(side.duration), 'duration', null)),
      h('span', { class: 'eyebrow' }, `Final state · changes vs ${fork || 'the fork point'}`),
      diffRows.length ? stateTable(diffRows) : h('p', { class: 'muted' }, 'No values differ from the fork point.'),
      h('span', { class: 'eyebrow' }, 'Verification'), verification,
      side.irreversible_effects.length ? [h('span', { class: 'eyebrow' }, 'Irreversible side effects'), side.irreversible_effects.map(e => h('div', { class: 'callout tone-bad slim' }, icon('mail', 14), h('span', null, `#${pad(e.seq)} ${e.description}`)))] : null,
      h('span', { class: 'eyebrow' }, key === 'b' ? `Actions: +${mine.size} added · −${theirs.size} removed vs ${data.a.name}` : `Actions after ${fork || 'the fork'} · ${own.length} on this branch`),
      actionRows.length ? h('div', { class: 'act-list' }, actionRows) : h('p', { class: 'muted' }, 'No actions of its own.'));
  }

  function render() {
    mount(root,
      h('div', { class: 'cmp-head' }, h('h1', null, 'Compare branch outcomes'), h('span', { class: 'muted' }, fork ? `Both branches fork from ${fork}${data.fork.time ? ' · ' + data.fork.time : ''}` : 'These branches share a common start'),
        h('span', { class: 'grow' }), h('span', { class: 'muted' }, 'Show'),
        h('div', { class: 'segmented' }, [['differences', 'Differences'], ['everything', 'Everything']].map(([k, label]) => h('button', { type: 'button', role: 'tab', 'aria-selected': String(S.show === k), class: ['seg', S.show === k && 'active'], on: { click: () => { S.show = k; render(); } } }, h('span', null, label)))),
        iconButton('x', { box: 28, size: 15, title: 'Close', onClick: () => go('/s/' + id) })),
      h('div', { class: 'pick-row' }, branchPicker('a', params.a, 'baseline'),
        iconButton('arrow-left-right', { box: 28, size: 14, title: 'Swap branches', onClick: () => go('/s/' + id + '/compare/' + encodeURIComponent(params.b) + '/' + encodeURIComponent(params.a)) }), branchPicker('b', params.b, 'compared')),
      h('div', { class: 'cmp-cols' }, column('a', data.a, data.b), column('b', data.b, data.a)),
      h('div', { class: 'cmp-foot' }, h('details', null, h('summary', null, icon('chevron-down', 13), `Technical details · raw event diff (${data.a.actions} vs ${data.b.actions} actions)`),
        h('pre', { class: 'raw' }, JSON.stringify({ only_a: data.only_a, only_b: data.only_b, fork: data.fork, a: { actions: data.a.actions, final: data.a.final }, b: { actions: data.b.actions, final: data.b.final } }, null, 2))),
      h('span', { class: 'grow' }), button('Close', { kind: 'ghost', onClick: () => go('/s/' + id) }), button('Switch view to ' + params.b, { icon: 'git-branch', onClick: () => go('/s/' + id) })));
  }
  if (!data.a.effects.length && !data.b.effects.length) return h('div', { class: 'cmp' }, emptyState('Neither branch has any actions to compare.'));
  render();
  return root;
}
