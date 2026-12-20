// Screen 06: selective rollback. Pick actions on the left; the graph shows what depends on them; the right panel is the dry-run plan.
import { h, s, mount } from '../dom.js';
import { icon } from '../icons.js';
import { get, post } from '../api.js';
import { setTop } from '../shell.js';
import { go, setQuery } from '../router.js';
import { button, chip, emptyState } from '../components.js';
import { historyColumn, pad, plural, checkbox, callout, statTile } from './common.js';
import { reversal, NOTHING_TO_UNDO } from '../rewind.js';

const BOX_W = 150, BOX_H = 44, GAP_X = 26, GAP_Y = 54;

export async function selectiveScreen({ params, query }) {
  const id = params.id;
  const data = await get('/api/ui/session', { id });
  const effects = data.effects;
  const number = new Map(effects.map((e, i) => [e.id, i + 1]));
  const byId = new Map(effects.map(e => [e.id, e]));
  const nothingToUndo = eid => ['read-only', 'not-run'].includes((byId.get(eid) || {}).reversibility);
  const S = { hint: '', selected: new Set((query.effects || '').split(',').filter(id2 => byId.has(id2) && !nothingToUndo(id2))), preview: null, approvals: new Set(), error: '', busy: false, token: 0 };

  setTop({ title: data.title, status: data.status, simulated: data.simulated, sessionId: id, branches: data.branches.length });

  const closure = ids => {
    const members = new Set(ids);
    let grown = true;
    while (grown) {
      grown = false;
      for (const [a, b] of data.dependencies) if (members.has(a) && !members.has(b)) { members.add(b); grown = true; }
    }
    return members;
  };

  // ---- left column --------------------------------------------------------------------------------------------------------
  const left = h('div', { style: 'display:contents' });
  const centre = h('div', { class: 'sel-centre' });
  const right = h('aside', { class: 'sel-plan', 'aria-label': 'Selective rollback plan' });

  function toggle(eid) {
    if (nothingToUndo(eid)) { S.hint = 'That step changed nothing, so there is nothing to undo.'; renderLeft(); return; }
    S.hint = '';
    S.selected.has(eid) ? S.selected.delete(eid) : S.selected.add(eid);
    setQuery({ effects: [...S.selected].join(',') });
    renderLeft(); renderCentre(); loadPlan();
  }

  function renderLeft() {
    const deps = closure(S.selected);
    const dependents = [...deps].filter(x => !S.selected.has(x)).length;
    const tags = {};
    for (const e of effects) if (nothingToUndo(e.id)) tags[e.id] = { label: 'nothing to undo', tone: 'neutral', icon: 'eye', dim: true };
    for (const eid of deps) if (!S.selected.has(eid)) tags[eid] = { label: 'dependent', tone: 'warn', icon: 'link' };
    mount(left, historyColumn({ title: 'Select actions', effects, checked: S.selected, onToggle: toggle, tags,
      foot: [h('span', { class: 'faint' }, S.hint || `${S.selected.size} selected · ${plural(dependents, 'dependent')}`), button('Clear', { kind: 'ghost', size: 'sm', onClick: () => { S.selected.clear(); setQuery({ effects: '' }); renderLeft(); renderCentre(); loadPlan(); } })] }));
  }

  // ---- centre: mode cards + dependency graph -----------------------------------------------------------------------------
  function strip() {
    const deps = closure(S.selected);
    return h('div', { class: 'strip', 'aria-hidden': 'true' }, effects.map(e => h('span', { class: ['blk', S.selected.has(e.id) ? 'sel' : deps.has(e.id) ? 'dep' : ''] })));
  }

  function graph() {
    const deps = closure(S.selected);
    const upstream = new Set(data.dependencies.filter(([a, b]) => S.selected.has(b) && !deps.has(a)).map(([a]) => a));
    const chain = effects.filter(e => deps.has(e.id) || upstream.has(e.id));
    const independent = effects.filter(e => !deps.has(e.id) && !upstream.has(e.id) && (e.reversibility !== 'read-only' || e.status !== 'completed'));
    if (!S.selected.size) return emptyState('Select one or more actions on the left to see what depends on them.', 'list-checks');
    const perRow = 4, pos = new Map();
    chain.forEach((e, i) => pos.set(e.id, { x: 12 + (i % perRow) * (BOX_W + GAP_X), y: 12 + Math.floor(i / perRow) * (BOX_H + GAP_Y) }));
    const rows = Math.ceil(chain.length / perRow);
    const loneTop = 12 + rows * (BOX_H + GAP_Y) + 28;
    independent.forEach((e, i) => pos.set(e.id, { x: 12 + (i % perRow) * (BOX_W + GAP_X), y: loneTop + Math.floor(i / perRow) * (BOX_H + 18) }));
    const width = 12 + perRow * (BOX_W + GAP_X);
    const height = loneTop + Math.ceil(independent.length / perRow) * (BOX_H + 18) + 12;
    const svg = s('svg', { viewBox: `0 0 ${width} ${height}`, width, height, class: 'dep-svg', role: 'img', 'aria-label': 'Dependency graph' });
    for (const [a, b] of data.dependencies) {
      if (!pos.has(a) || !pos.has(b) || !chain.some(e => e.id === a) || !chain.some(e => e.id === b)) continue;
      const p = pos.get(a), q = pos.get(b), same = Math.abs(p.y - q.y) < 1;
      const near = same && Math.abs(p.x - q.x) <= BOX_W + GAP_X + 1;
      const d = near ? `M ${p.x + BOX_W} ${p.y + BOX_H / 2} L ${q.x} ${q.y + BOX_H / 2}`
        : `M ${p.x + BOX_W / 2} ${p.y + BOX_H} C ${p.x + BOX_W / 2} ${p.y + BOX_H + 34} ${q.x + BOX_W / 2} ${q.y - 34} ${q.x + BOX_W / 2} ${q.y}`;
      svg.appendChild(s('path', { d, fill: 'none', stroke: S.selected.has(a) || deps.has(a) ? 'var(--warn)' : 'var(--line-2)', 'stroke-width': 1.5, 'stroke-dasharray': near ? '' : '4 3' }));
    }
    const box = (e, kind) => {
      const p = pos.get(e.id);
      const stroke = kind === 'sel' ? '#fff' : kind === 'dep' ? 'var(--warn)' : kind === 'up' ? 'var(--line-2)' : 'var(--ok-line)';
      const label = kind === 'sel' ? 'will be reversed' : kind === 'dep' ? 'reversed with it' : kind === 'up' ? 'upstream · kept' : 'stays unchanged';
      const dot = kind === 'sel' ? '#fff' : kind === 'dep' ? 'var(--warn)' : kind === 'up' ? 'var(--tx-3)' : 'var(--ok)';
      const g = s('g', { transform: `translate(${p.x} ${p.y})`, class: 'dep-node' });
      g.append(s('rect', { width: BOX_W, height: BOX_H, rx: 6, fill: kind === 'sel' ? '#161616' : 'var(--bg-2)', stroke, 'stroke-width': kind === 'sel' ? 2 : 1.2 }));
      const t1 = s('text', { x: 10, y: 17, class: 'dep-t1' }); t1.textContent = '#' + pad(number.get(e.id)) + ' ' + ((e.title || e.description).length > 17 ? (e.title || e.description).slice(0, 16) + '…' : (e.title || e.description));
      const t2 = s('text', { x: 20, y: 34, class: 'dep-t2' }); t2.textContent = label;
      g.append(t1, s('circle', { cx: 12, cy: 31, r: 3, fill: dot }), t2, s('title', {}, e.description));
      svg.appendChild(g);
    };
    chain.forEach(e => box(e, S.selected.has(e.id) ? 'sel' : deps.has(e.id) ? 'dep' : 'up'));
    independent.forEach(e => box(e, 'free'));
    const note = independent.length ? 'Actions that share no state with the selection are not touched: ' + independent.map(e => '#' + pad(number.get(e.id))).join(', ') + '.' : null;
    return h('div', { class: 'dep-wrap' }, svg, independent.length ? h('div', { class: 'safe' }, h('span', { class: 'eyebrow' }, 'Safe to leave unchanged'), h('span', { class: 'muted' }, note)) : null);
  }

  function renderCentre() {
    mount(centre,
      h('div', { class: 'modes' },
        h('button', { type: 'button', class: 'mode', on: { click: () => { const last = data.checkpoints[data.checkpoints.length - 1]; go('/s/' + id + (last ? '/rollback?checkpoint=' + last.id : '')); } } },
          h('div', { class: 'mode-t' }, icon('history', 15), h('strong', null, 'Rewind timeline')), strip(),
          h('span', { class: 'muted' }, 'Goes back to a checkpoint. Everything after it is undone, even unrelated work.')),
        h('div', { class: 'mode on', 'aria-current': 'true' },
          h('div', { class: 'mode-t' }, icon('list-checks', 15), h('strong', null, 'Selective rollback'), chip('this mode', 'info')), strip(),
          h('span', { class: 'muted' }, 'Undoes only the chosen action and what depends on it. Everything else is kept.'))),
      h('div', { class: 'dep-head' }, h('strong', null, 'Dependencies'), h('span', { class: 'faint' }, 'arrows = “was computed from”'),
        h('span', { class: 'grow' }), h('span', { class: 'lg sel' }, 'selected'), h('span', { class: 'lg warn' }, 'dependent'), h('span', { class: 'lg ok' }, 'independent')),
      graph());
  }

  // ---- right: the plan ----------------------------------------------------------------------------------------------------
  const refreshPlan = () => {
    const p = S.preview;
    const will = p ? reversal(p) : null;
    const pending = will ? will.steps.filter(x => x.needs_approval && !S.approvals.has(x.id)).length : 0;
    const confirmButton = button(S.busy ? 'Starting rollback…' : 'Confirm selective rollback', { kind: 'primary', icon: S.busy ? 'loader-circle' : 'history', disabled: S.busy || !p || p.plan.blocked || pending > 0, onClick: confirm });
    const body = !S.selected.size ? h('div', { class: 'sel-empty' }, emptyState('Choose the actions to undo. Dependents are added automatically.', 'list-checks'))
      : !p ? h('div', { class: 'sel-empty' }, S.error ? h('p', { class: 'inline-error pad' }, S.error) : emptyState('Planning…', 'loader-circle'))
        : (() => {
          const v = p.view;
          const conditional = will.steps.filter(x => x.reversibility === 'conditional');
          const unchanged = effects.length - will.steps.length - v.kept.length;
          return h('div', { class: 'plan-body' },
            callout('info', 'Nothing has been executed yet.', 'Review the sequence below. The live site changes only after you confirm.', 'eye'),
            p.plan.blocked ? callout('bad', 'This plan is blocked', (p.plan.reasons || []).join(' '), 'triangle-alert') : null,
            will.count ? h('span', { class: 'eyebrow' }, 'Rollback sequence · newest first') : callout('warn', NOTHING_TO_UNDO + '.', 'Nothing will be changed.', 'info'),
            h('ol', { class: 'seq-list tight' }, will.steps.map((x, i) => h('li', { class: 'seq' }, h('span', { class: 'seq-n' }, String(i + 1)),
              h('div', { class: 'seq-body' },
                h('div', { class: 'seq-line' }, h('span', { class: 'mono faint' }, '#' + pad(x.seq)), h('strong', { title: x.detail }, x.title || x.detail), h('span', { class: 'grow' }),
                  S.selected.has(x.effect) ? chip('Selected', 'ok', 'shield-check') : chip(x.reversibility === 'conditional' ? 'Conditional' : 'Dependent', 'warn', 'triangle-alert')),
                x.how ? h('div', { class: 'seq-how mono' }, icon('corner-down-right', 11), h('span', null, x.how)) : null,
                x.reversibility === 'conditional' ? h('div', { class: 'seq-note warn' }, 'Runs only while the current values are what the agent left; the app may still refuse it.') : null,
                x.needs_approval ? h('label', { class: 'seq-approve' }, checkbox(S.approvals.has(x.id), 'Approve step ' + (i + 1), on => { on ? S.approvals.add(x.id) : S.approvals.delete(x.id); refreshPlan(); }),
                  h('span', null, 'I approve this step.')) : null)))),
            conditional.length ? h('div', { class: 'callout tone-warn' }, icon('triangle-alert', 15), h('div', { class: 'callout-text' }, h('strong', null, 'Conditional reversal'),
              h('span', null, conditional.map(x => '#' + pad(x.seq)).join(', ') + ' can only be reversed while the app still shows what the agent left. If it was changed since, Time Machine stops and reports a conflict instead of forcing it.'))) : null,
            h('span', { class: 'eyebrow' }, 'Result'),
            h('div', { class: 'stats flat' }, statTile(will.count, 'reversed', 'ok'), statTile(Math.max(unchanged, 0), 'unchanged'), statTile(conditional.length, 'conditional', conditional.length ? 'warn' : null)),
            S.error ? h('p', { class: 'inline-error' }, S.error) : null);
        })();
    mount(right, h('div', { class: 'plan-head' }, h('strong', null, 'Selective rollback plan'), chip('Dry run', 'info', 'eye')), body,
      h('div', { class: 'plan-foot' }, button('Cancel', { kind: 'ghost', onClick: () => go('/s/' + id) }), will && !will.count ? null : confirmButton));
  };

  async function loadPlan() {
    const mine = ++S.token;
    S.preview = null; S.error = ''; S.approvals.clear();
    refreshPlan();
    if (!S.selected.size) return;
    try {
      const next = await get('/api/ui/rollback/preview', { id, effects: [...S.selected].join(',') });
      if (mine !== S.token) return;
      S.preview = next;
    } catch (e) { if (mine !== S.token) return; S.error = e.message; }
    refreshPlan();
  }

  async function confirm() {
    S.busy = true; S.error = ''; refreshPlan();
    try {
      const started = await post('/api/ui/recovery/start', { session: id, receipt: S.preview.plan.receipt, approvals: [...S.approvals], checkpoint: null, effects: [...S.selected] });
      go('/s/' + id + '/recovery?run=' + encodeURIComponent(started.run || ''));
    } catch (e) { S.error = e.message; S.busy = false; refreshPlan(); }
  }

  renderLeft(); renderCentre(); refreshPlan(); loadPlan();
  return h('div', { class: 'ws' }, left, centre, right);
}
