// Phase 4: the execution history and checkpoint selection.
import { h, mount } from '../dom.js';
import { icon } from '../icons.js';
import { chip, pill, button, section } from '../components.js';
import { api, nav, pick, dot, appChip, eventStatus, revChip, actorChip, panel, APPS, pad, poller } from './core.js';

const FILTERS = [['all', 'All'], ['agent', 'Agent'], ['human', 'Human'], ['checkpoint', 'Checkpoints'], ['tm', 'Time Machine']];

function kindOf(e) {
  if (e.kind === 'checkpoint') return 'checkpoint';
  if (e.actor.type === 'human') return 'human';
  if (e.kind === 'rollback' || e.kind === 'compensation') return 'comp';
  if (e.actor.type === 'agent') return 'agent';
  return 'tm';
}

function diffBlock(changes) {
  if (!changes.length) return h('div', { class: 'note' }, 'No state change. This action only read or recorded information.');
  return h('div', { class: 'diff' }, changes.flatMap(c => [
    h('span', { class: 'b' }, c.before === null || c.before === undefined ? 'absent' : JSON.stringify(c.before)), icon('arrow-right', 12), h('span', { class: 'a' }, c.after === null ? 'absent' : typeof c.after === 'object' ? 'new document' : JSON.stringify(c.after)),
    h('span', { class: 'f' }, c.key + (c.op === 'incr' ? '  (increment)' : ''))]));
}

function inspector(e, onSelect) {
  const dependency = d => h('span', { class: 'lab-dep', on: { click: () => onSelect(d.id) } }, '#' + pad(d.number));
  const rows = [['Action', e.number ? '#' + pad(e.number) + ' · ' + e.id : e.id], ['Application', e.app_title], ['Tool', e.tool], ['Actor', null], ['Time (ET)', e.at_et], ['Execution', e.execution_id || 'none: independent of any execution'],
    ['Branch', e.branch_id || 'none'], ['Result', e.result], ['Checkpoint', e.checkpoint ? e.checkpoint.label : '—']];
  return h('div', { class: 'lab-inspector', 'data-testid': 'inspector' },
    panel(null, h('div', { class: 'row' }, h('strong', { class: 'strong grow' }, e.label), eventStatus(e.status)),
      h('div', { class: 'row wrap', style: { margin: '10px 0' } }, revChip(e.reversibility), actorChip(e.actor), appChip(e.app)),
      h('dl', { class: 'kv' }, rows.flatMap(([k, v]) => [h('dt', null, k), h('dd', null, k === 'Actor' ? e.actor.name + ' (' + e.actor.id + ')' : v)]))),
    panel('Previous state → new state', diffBlock(e.changes)),
    e.kind === 'mutation' || e.actor.type === 'human' ? panel('Dependencies', h('div', { class: 'kv' }, h('dt', null, 'Depends on'), h('dd', null, e.depends_on.length ? e.depends_on.map(dependency) : 'Nothing'),
      h('dt', null, 'Required by'), h('dd', null, e.dependents.length ? e.dependents.map(dependency) : 'Nothing'), e.reverses ? [h('dt', null, 'Reverses'), h('dd', null, e.reverses)] : null)) : null,
    e.inverse ? panel('How Time Machine would undo it', h('div', null, h('strong', { class: 'strong' }, e.inverse.label), h('div', { class: 'note' }, 'Strategy: ' + e.inverse.strategy + (['discard', 'cancel', 'void'].includes(e.inverse.strategy) ? ' (a compensating action, not an exact reversal)' : '')),
      h('div', { class: 'code', style: { marginTop: '8px' } }, JSON.stringify(e.inverse_ops, null, 1)))) : null,
    e.actor.type === 'human' ? panel('Independent change', h('p', { class: 'note' }, 'Made by a person in ' + (e.source_app || e.app_title) + ', not by the agent, and not associated with any agent execution. A rewind never reverses it.'),
      e.meta ? h('div', { class: 'kv' }, h('dt', null, 'Previous available'), h('dd', null, String(e.meta.previous_available)), h('dt', null, 'Updated available'), h('dd', null, String(e.meta.updated_available))) : null) : null);
}

export async function historyView({ ov }) {
  const state = { filter: 'all', branch: 'all', selected: pick.event || '' };
  const orig = ov.branches.find(b => b.kind === 'original');
  const list = h('div', { class: 'panel flush', 'data-testid': 'timeline' });
  const side = h('div');
  const cpRow = h('div', { class: 'rail-cp', 'data-testid': 'checkpoints' });
  const cpInfo = h('div');
  const filters = h('div', { class: 'row wrap' });
  const root = h('div', { class: 'stack' });
  let events = [], cps = [];

  const select = async id => { state.selected = id; pick.event = id; renderList(); try { mount(side, inspector(await api('event', { id }), select)); } catch (e) { mount(side, h('div', { class: 'note' }, e.message)); } };
  const selectCp = id => { pick.checkpoint = id; renderCps(); };

  function renderCps() {
    if (!cps.length) { mount(cpRow, h('div', { class: 'note' }, 'No checkpoints yet. They are created automatically at meaningful boundaries once the agent runs.')); mount(cpInfo); return; }
    if (!cps.some(c => c.id === pick.checkpoint)) pick.checkpoint = cps[0].id;
    mount(cpRow, cps.map(c => h('button', { type: 'button', class: ['cpcard', c.id === pick.checkpoint && 'sel'], 'data-checkpoint': c.id, 'data-ordinal': c.ordinal, on: { click: () => selectCp(c.id) } },
      h('span', { class: 't' }, icon('diamond', 12, 'var(--info)'), c.label), h('span', { class: 's' }, c.id + ' · ' + c.at_et), h('span', { class: 's' }, c.actions_in_effect + ' actions after · ' + (c.apps_after.length || 0) + ' apps'))));
    const c = cps.find(x => x.id === pick.checkpoint);
    const rewound = orig && orig.status === 'rewound';
    mount(cpInfo, panel('Selected checkpoint: ' + c.label, h('div', { class: 'row wrap' },
      chip(c.actions_in_effect + ' agent actions after it still in effect', c.actions_in_effect ? 'warn' : 'ok', 'list'), chip((c.apps_after.join(', ') || 'no applications') + ' affected', 'neutral', 'layers'),
      chip(c.independent_after + ' independent change' + (c.independent_after === 1 ? '' : 's') + ' to preserve', c.independent_after ? 'ok' : 'neutral', 'user'), h('span', { class: 'grow' }),
      button(rewound ? 'Already rewound' : 'Preview rewind to this checkpoint', { kind: 'primary', icon: 'rotate-ccw', disabled: !!rewound && false, onClick: () => nav('rewind', { checkpoint: c.id }) }))));
  }

  function renderList() {
    const rows = events.filter(e => {
      if (state.branch !== 'all' && e.branch_id !== state.branch && e.branch_id !== null) return false;
      const k = kindOf(e);
      return state.filter === 'all' || (state.filter === 'agent' && (k === 'agent')) || (state.filter === 'human' && k === 'human') || (state.filter === 'checkpoint' && k === 'checkpoint') || (state.filter === 'tm' && (k === 'comp' || k === 'tm'));
    });
    let humanCount = 0;
    mount(list, rows.length ? rows.map(e => {
      const k = kindOf(e);
      const label = k === 'human' ? 'H' + ++humanCount : e.number ? '#' + pad(e.number) : k === 'checkpoint' ? '◆' : '·';
      const faded = e.kind === 'read' || e.kind === 'reuse' || e.kind === 'notice' || e.kind === 'rewind';
      return h('div', { class: ['ev', k === 'checkpoint' && 'cp', k === 'human' && 'human', k === 'comp' && 'comp', e.status === 'undone' && 'undone', faded && 'faded', state.selected === e.id && 'sel'],
        'data-event': e.id, 'data-number': e.number || '', 'data-kind': k, on: { click: () => (k === 'checkpoint' && e.checkpoint_marker ? selectCp(e.checkpoint_marker) || select(e.id) : select(e.id)) } },
        h('span', { class: 'n' }, label), dot(e.app),
        h('div', null, h('div', { class: 'd' }, e.label), h('div', { class: 'm' }, e.kind === 'mutation' || k === 'comp' ? eventStatus(e.status) : null, actorChip(e.actor), e.kind === 'mutation' || k === 'human' ? revChip(e.reversibility) : null),
          h('div', { class: 'm' }, h('span', null, e.at_et),
            e.depends_on.length ? h('span', null, '← ', e.depends_on.map(d => h('span', { class: 'lab-dep' }, '#' + pad(d.number) + ' '))) : null,
            e.reverses ? h('span', null, 'reverses ' + e.reverses) : null, e.branch_id ? h('span', { class: 'faint' }, e.branch_id) : h('span', { class: 'faint' }, 'no execution'))));
    }) : h('div', { class: 'note', style: { padding: '24px' } }, 'No actions recorded yet. Start the disaster scenario first.'));
  }

  function renderFilters() {
    mount(filters, FILTERS.map(([k, label]) => h('button', { type: 'button', class: ['btn btn-sm', state.filter === k ? 'btn-primary' : 'btn-secondary'], on: { click: () => { state.filter = k; renderFilters(); renderList(); } } }, label)),
      h('span', { class: 'grow' }),
      ov.branches.length > 1 ? h('select', { 'aria-label': 'Branch', on: { change: e => { state.branch = e.target.value; renderList(); } } }, h('option', { value: 'all' }, 'All branches'), ov.branches.map(b => h('option', { value: b.id }, b.id + ' · ' + b.kind))) : null);
  }

  const load = async () => {
    const [t, c] = await Promise.all([api('timeline'), orig ? api('checkpoints', { branch: orig.id }) : { checkpoints: [] }]);
    const stamp = JSON.stringify([t.events.map(e => e.id + e.status), c.checkpoints.map(x => x.id + x.actions_in_effect)]);
    if (stamp === load.last) return;
    load.last = stamp; events = t.events; cps = c.checkpoints; renderCps(); renderList();
  };
  await load();
  renderFilters();
  mount(root,
    h('div', null, h('h1', { class: 'page-title' }, 'Execution history'), h('p', { class: 'page-sub' }, 'Every committed action, who made it, what it changed and what depends on it. Select a checkpoint to see what a rewind to it would involve.')),
    cpRow, cpInfo, filters, h('div', { class: 'lab-hist' }, list, side));
  if (state.selected) select(state.selected);
  else mount(side, panel(null, h('div', { class: 'note' }, 'Select an action to inspect its before and after state, dependencies and how it would be undone.')));
  root.cleanup = poller(async () => { await load(); return true; }, 1500);
  return root;
}
