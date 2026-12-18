// Phases 7 and 8: the alternative execution branch and the side-by-side comparison.
import { h, mount } from '../dom.js';
import { icon } from '../icons.js';
import { chip, pill, button } from '../components.js';
import { api, act, nav, appChip, panel, pad, poller, eventStatus, kpi } from './core.js';

export async function branchView({ ov }) {
  const root = h('div', { class: 'stack' });
  const orig = ov.branches.find(b => b.kind === 'original');
  let stop = null;
  const err = h('span', { class: 'inline-error', role: 'alert' });

  async function render() {
    if (stop) { stop(); stop = null; }
    const o = await api('overview');
    const alt = o.branches.find(b => b.kind === 'alternative');
    const head = h('div', null, h('h1', { class: 'page-title' }, 'Alternative execution'), h('p', { class: 'page-sub' }, 'A new branch resumes from the checkpoint. It has its own execution and history, reuses work that is still valid, and never alters the original execution.'));
    if (!orig || !o.verified) {
      return mount(root, head, panel(null, h('div', { class: 'row' }, icon('lock', 16, 'var(--warn)'), h('span', null, 'Recovery must be completed and verified before a branch can be created from the checkpoint.')), h('div', { style: { marginTop: '12px' } }, button('Go to rewind & recovery', { onClick: () => nav('rewind') }))));
    }
    const rw = (await api('rewind/status')).rewind;
    if (!alt) {
      const create = button('Create alternative branch', { kind: 'primary', icon: 'git-branch-plus', onClick: async () => { create.disabled = true; try { await act('branch/create', { checkpoint: rw.checkpoint_id }); await render(); } catch (e) { err.textContent = e.message; create.disabled = false; } } });
      create.dataset.testid = 'create-branch';
      return mount(root, head, panel('Create from the verified checkpoint', h('p', { class: 'note' }, 'Branch from ' + rw.checkpoint_id + '. The five application states have been verified against this checkpoint, so the agent can continue from here instead of restarting the whole workflow.'),
        h('div', { class: 'row' }, create, err)));
    }
    const b = await api('branch', { id: alt.id });
    const status = b.execution.status;
    const done = b.events.filter(e => e.kind === 'mutation' && e.branch_id === alt.id);
    const reused = b.events.filter(e => e.kind === 'reuse');
    const run = button(status === 'ready' ? 'Execute corrected workflow' : status === 'running' ? 'Executing…' : 'Executed', { kind: 'primary', icon: 'play', disabled: status !== 'ready', onClick: async () => { run.disabled = true; try { await act('branch/run', { branch: alt.id }); await render(); } catch (e) { err.textContent = e.message; run.disabled = false; } } });
    run.dataset.testid = 'run-alternative';
    const total = b.script.length;
    mount(root, head,
      panel(null, h('div', { class: 'row' }, h('span', { class: 'chip tone-info' }, icon('git-branch', 11), alt.id), h('strong', { class: 'strong' }, 'Execution ' + b.execution.id), pill(status === 'ready' ? 'Ready' : status, status === 'completed' ? 'ok' : 'info'),
        h('span', { class: 'grow' }), h('span', { class: 'mono-s muted', 'data-testid': 'alt-progress' }, `${done.length} mutations committed`), run, err),
        h('div', { class: 'note', style: { marginTop: '8px' } }, 'Branched from ' + (b.from_checkpoint) + ' of ' + b.parent_branch + '. Independent of the failed execution: separate execution ID, separate history.')),
      h('div', { class: 'grid g2', style: { alignItems: 'start' } },
        panel('Reused valid work', reused.length ? h('div', { class: 'stack', style: { gap: '8px' }, 'data-testid': 'reused' }, reused.map(e => h('div', { class: 'row' }, icon('circle-check', 14, 'var(--ok)'), h('span', null, e.label.replace('Reused: ', '')), appChip(e.app)))) : h('div', { class: 'note' }, 'Nothing to reuse.')),
        panel('Corrected plan', h('div', { class: 'stack', style: { gap: '6px' } }, b.script.map(s => { const hit = done.find(d => d.number === s.number); return h('div', { class: 'row', 'data-step': s.number }, icon(hit ? 'circle-check' : 'circle-dashed', 14, hit ? 'var(--ok)' : 'var(--tx-3)'), h('span', { class: hit ? '' : 'muted' }, s.label)); })))),
      status === 'completed' ? h('div', { class: 'banner ok', 'data-testid': 'alt-complete' }, icon('circle-check', 22, 'var(--ok)'), h('div', { class: 'grow' }, h('strong', null, 'Corrected workflow staged. Waiting for the owner’s approval.'),
        h('div', { class: 'note' }, 'Nothing was published, queued or sent. No purchase order exists.')), button('Compare executions', { kind: 'primary', icon: 'arrow-left-right', onClick: () => nav('compare') })) : null);
    if (status === 'running') stop = poller(async () => { const next = await api('branch', { id: alt.id }); if (next.execution.status !== 'running' || next.mutations !== done.length) { await render(); return false; } return true; }, 400);
  }
  await render();
  root.cleanup = () => { if (stop) stop(); };
  return root;
}

function lane(kind, title, sub, items) {
  return h('div', { class: ['lane', kind], 'data-testid': 'lane-' + kind },
    h('div', { class: 'lane-head' }, h('strong', { class: 'strong' }, title), h('div', { class: 'note' }, sub)),
    items.map(i => h('div', { class: ['lane-item', (i.status === 'undone' || i.status === 'compensated') && 'st'] }, h('span', { class: 'n' }, i.number ? '#' + pad(i.number) : i.kind === 'reuse' ? '↺' : '·'), h('span', { class: 'grow' }, i.label), appChip(i.app))));
}

export async function compareView() {
  const root = h('div', { class: 'stack' });
  let c;
  try { c = await api('compare'); } catch (e) {
    return mount(root, h('h1', { class: 'page-title' }, 'Comparison'), panel(null, h('div', { class: 'note' }, e.message), h('div', { style: { marginTop: '12px' } }, button('Alternative branch', { onClick: () => nav('branch') }))));
  }
  const bad = c.checks.filter(x => !x.original_ok).length, good = c.checks.filter(x => x.alternative_ok).length;
  mount(root,
    h('div', null, h('h1', { class: 'page-title' }, 'Original versus alternative'), h('p', { class: 'page-sub' }, 'Both executions stay inspectable. The original column is the state its mutations actually produced; the alternative column is the live state after the corrected run.')),
    h('div', { class: 'grid g4', 'data-testid': 'compare-kpis' },
      kpi('Original execution', bad + ' deviations', c.branches.original.mutations + ' mutations · ' + c.branches.original.reversed + ' reversed', 'bad', 'circle-x'),
      kpi('Alternative execution', (c.checks.length - good) + ' deviations', c.branches.alternative.mutations + ' mutations · none published or sent', 'ok', 'circle-check'),
      kpi('Recovery', c.rewind ? c.rewind.status.replace(/_/g, ' ') : '—', 'Verified against the checkpoint', 'ok', 'shield-check'),
      kpi('Sellable inventory', c.original.inventory.available_units + ' → ' + c.alternative.inventory.available_units, `${c.alternative.inventory.reserved_units} reserved · ${c.alternative.inventory.damaged_units} damaged (human)`, 'neutral', 'package')),
    panel('Outcome against the instruction', h('div', { class: 'lab-cmp', 'data-testid': 'compare-table', style: { margin: '0 -16px -16px' } },
      ['Requirement', 'Instructed', 'Original', 'Alternative'].map(x => h('div', { class: 'h' }, x)),
      c.checks.flatMap(r => [h('div', { class: 'strong' }, r.label), h('div', { class: 'muted' }, r.expected), h('div', { class: r.original_ok ? 'ok-t' : 'bad-t', 'data-ok': r.original_ok ? '1' : '0' }, icon(r.original_ok ? 'circle-check' : 'circle-x', 13), r.original),
        h('div', { class: r.alternative_ok ? 'ok-t' : 'bad-t', 'data-ok': r.alternative_ok ? '1' : '0' }, icon(r.alternative_ok ? 'circle-check' : 'circle-x', 13), r.alternative)]))),
    h('div', { class: 'twocol' },
      lane('orig', 'Original execution · ' + c.branches.original.execution.id, 'Failed, then rewound and verified. History preserved.', c.timelines.original.filter(i => i.kind === 'mutation')),
      lane('alt', 'Alternative execution · ' + c.branches.alternative.execution.id, 'Resumed from the checkpoint. Corrected and staged for approval.', c.timelines.alternative)),
    panel('Pricing, inventory, marketing and fulfilment', h('div', { class: 'lab-cmp', style: { margin: '0 -16px -16px' } }, ['', 'Original', 'Alternative', ''].map(x => h('div', { class: 'h' }, x)),
      c.categories.flatMap(cat => [h('div', { style: { gridColumn: '1 / -1', background: 'var(--bg-3)', fontSize: '11px', letterSpacing: '.6px', textTransform: 'uppercase', color: 'var(--tx-2)' } }, cat.category),
        ...cat.rows.flatMap(r => [h('div', { class: 'muted' }, r.label), h('div', null, r.original), h('div', { class: r.original === r.alternative ? '' : 'ok-t' }, r.alternative), h('div')])]))),
    h('div', { class: 'row' }, button('Inspect the original timeline', { icon: 'history', onClick: () => nav('history') }), button('Operations dashboard', { icon: 'layers', onClick: () => nav('ops') })));
  return root;
}
