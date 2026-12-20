// Screen 03: rollback preview (a dry run in a dialog over the workspace). Nothing runs until Confirm.
import { h } from '../dom.js';
import { icon } from '../icons.js';
import { get, post } from '../api.js';
import { go } from '../router.js';
import { chip, modal, segmented, stateTable } from '../components.js';
import { reversal, NOTHING_TO_UNDO } from '../rewind.js';
import { workspaceScreen } from './workspace.js';
import { pad, plural, toggle, checkbox, callout, statTile } from './common.js';

const STEP_BADGE = {
  reversible: ['ok', 'rotate-ccw', 'Can be restored'], conditional: ['warn', 'triangle-alert', 'Conditional'],
};

function stepBadge(step) {
  if (step.source === 'unsupported') return chip('Cannot be undone automatically', 'bad', 'circle-x');
  if (step.source === 'held_back' || step.runnable === false) return chip('Left in place', 'warn', 'circle-pause');
  if (step.source === 'demo') return chip('Simulated', 'warn', 'film');
  if (step.page) return chip('Goes back to this page', 'neutral', 'history');
  const [tone, glyph, label] = STEP_BADGE[step.reversibility] || ['neutral', 'rotate-ccw', 'Planned'];
  return chip(label, tone, glyph);
}

export async function rollbackScreen({ params, query }) {
  const id = params.id;
  if (query.branch === '1' && query.checkpoint) {   // "Rewind & branch" from the inspector starts in the branch panel
    queueMicrotask(() => go('/s/' + id + '/branches?checkpoint=' + encodeURIComponent(query.checkpoint)));
    return h('div');
  }
  const backdrop = await workspaceScreen({ params, query: {} });
  const effects = query.effects ? query.effects.split(',').filter(Boolean) : null;
  const preview = await get('/api/ui/rollback/preview', { id, checkpoint: query.checkpoint, effects: effects ? effects.join(',') : null });
  const { plan, view } = preview;
  const will = reversal(preview);
  const approvals = new Set();
  let showSame = false, busy = false;
  const error = h('p', { class: 'inline-error' });

  const target = view.target;
  const title = target ? `Rewind main to checkpoint C${target.ordinal}`
    : query.rewind ? 'Rewind this task'
    : (effects && effects.length === 1 && view.steps.length > 1 ? `Undo #${pad(view.steps[view.steps.length - 1].seq)} and ${plural(view.steps.length - 1, 'dependent')}`
      : `Undo ${plural(view.steps.length, 'action')}`);
  const sub = target ? [`C${target.ordinal}`, target.after ? `after #${pad(target.after.seq)} “${target.after.detail}”` : null, target.after && target.after.time, view.host].filter(Boolean).join(' · ')
    : [plural(view.steps.length, 'action') + ' in this plan', view.host].filter(Boolean).join(' · ');

  const head = h('div', { class: 'rb-head' },
    h('div', { class: 'rb-title' },
      h('div', { class: 'rb-eyebrow' }, h('span', { class: 'eyebrow' }, 'Rollback preview'), chip('Dry run', 'info', 'eye')),
      h('h2', null, target ? h('span', { class: 'ckpt-diamond big' }) : icon('undo-2', 18), title),
      h('p', null, sub)),
    segmented([{ key: 'timeline', label: 'Rewind timeline', icon: 'history' }, { key: 'selective', label: 'Selective rollback', icon: 'list-checks' }],
      target ? 'timeline' : 'selective', key => {
        if (key === 'selective') go('/s/' + id + '/selective' + (effects ? '?effects=' + effects.join(',') : ''));
        else if (!target) go('/s/' + id);
      }));

  // ---- left column: steps, what stays, irreversible side effects --------------------------------------------------
  const steps = will.steps.map((s, i) => {
    const needs = s.needs_approval;
    return h('li', { class: 'seq' },
      h('span', { class: 'seq-n' }, String(i + 1)),
      h('div', { class: 'seq-body' },
        h('div', { class: 'seq-line' }, h('span', { class: 'mono faint' }, '#' + pad(s.seq)), h('strong', { title: s.detail }, s.title || s.detail), h('span', { class: 'grow' }), stepBadge(s)),
        s.how ? h('div', { class: 'seq-how mono' }, icon('corner-down-right', 11), h('span', null, s.how)) : null,
        s.reversibility === 'conditional' ? h('div', { class: 'seq-note warn' }, 'Reversal is conditional: it only runs while the current values are what the agent left, and the app may still refuse it.') : null,
        needs ? h('label', { class: 'seq-approve' }, checkbox(approvals.has(s.id), 'Approve step ' + (i + 1), on => { on ? approvals.add(s.id) : approvals.delete(s.id); refreshFoot(); }),
          h('span', null, 'I approve this step. ' + ((s.preconditions || []).join(' ') || ''))) : null));
  });

  const notReversed = will.left.length ? h('section', { class: 'rb-sec' }, h('span', { class: 'eyebrow' }, 'Will not be reversed'),
    h('div', { class: 'stay' }, will.left.map(s => h('div', { class: 'stay-row' }, stepBadge(s), h('span', { class: 'mono faint' }, '#' + pad(s.seq)),
      h('span', { class: 'grow', title: s.detail }, s.title || s.detail),
      h('span', { class: 'faint' }, s.held_back_by ? 'a later step that depends on it cannot be undone' : s.note || 'nothing to reverse'))))) : null;

  const unchanged = view.unchanged.length ? h('section', { class: 'rb-sec' }, h('span', { class: 'eyebrow' }, 'Stays unchanged'),
    h('div', { class: 'stay' }, view.unchanged.map(u => h('div', { class: 'stay-row' }, icon('circle-check', 14, 'var(--tx-2)'), h('span', { class: 'mono faint' }, '#' + pad(u.seq)),
      h('span', { class: 'grow', title: u.detail }, u.title || u.detail), h('span', { class: 'faint' }, u.reason))))) : null;

  const irreversible = view.kept.length ? h('section', { class: 'rb-sec' }, h('span', { class: 'eyebrow bad' }, 'Irreversible external side effect'),
    view.kept.map(k => h('div', { class: 'callout tone-bad' }, icon(/send|mail|email|message/i.test(k.title || k.detail || '') ? 'mail' : 'lock', 15), h('div', { class: 'callout-text' }, h('strong', null, k.title || k.detail),
      h('span', null, `Recorded at #${pad(k.seq)}${k.at ? ' · ' + k.at : ''}. A rollback cannot undo it — it stays as it is and is never replayed.`),
      h('a', { class: 'link', href: '#/s/' + id + '/irreversible?effect=' + encodeURIComponent(k.effect) }, 'Compensation options'))))) : null;

  const left = h('div', { class: 'rb-left' },
    steps.length ? h('div', { class: 'rb-sec-head' }, h('span', { class: 'eyebrow' }, 'Will be reversed · runs in this order'), h('span', { class: 'faint' }, 'Independent actions are kept')) : null,
    steps.length ? h('ol', { class: 'seq-list' }, steps) : h('div', null, h('p', null, h('strong', null, NOTHING_TO_UNDO + '.')), h('p', { class: 'muted' }, 'Nothing will be changed.'),
      target ? h('button', { type: 'button', class: 'link', on: { click: () => go('/s/' + id + '/forward?checkpoint=' + encodeURIComponent(query.checkpoint)) } },
        `Roll forward to C${target.ordinal} instead`) : null),
    notReversed, unchanged, irreversible);

  // ---- right column: expected state ------------------------------------------------------------------------------------
  const table = h('div', { class: 'rb-table' });
  const renderTable = () => {
    const rows = [...(will.count ? view.expected : []), ...(showSame ? view.expected_same : [])].map(r => ({ field: r.field, before: r.now, after: r.after, tone: r.tone }));
    table.replaceChildren(rows.length ? h('div', { class: 'rb-cols' }, h('span', null, 'Field'), h('span', null, 'Now (live)'), h('span', null, 'After rollback')) : h('p', { class: 'muted' }, 'No recorded values change.'),
      ...(rows.length ? [stateTable(rows)] : []));   // replaceChildren(null) would print "null"
  };
  renderTable();
  const right = h('div', { class: 'rb-right' },
    h('div', { class: 'rb-sec-head' }, h('span', { class: 'eyebrow' }, 'Expected state after rollback'),
      h('label', { class: 'switch-label' }, 'Show unchanged', toggle('Show unchanged', false, on => { showSame = on; renderTable(); }))),
    table,
    h('div', { class: 'legend-row' }, h('span', { class: 'lg ok' }, view.demo ? 'restored (simulated)' : 'restored, then read back'), h('span', { class: 'lg warn' }, 'conditional'), h('span', { class: 'lg' }, 'unchanged')),
    h('section', { class: 'rb-sec' }, h('span', { class: 'eyebrow' }, 'Verification after rollback'),
      h('p', { class: 'muted' }, !will.count ? 'Nothing will be reversed, so there is nothing to check.' : view.demo ? `In a real session Time Machine reads the app back after each inverse and compares ${plural(view.expected.length, 'field')}. Here the read-back is simulated from the script.`
        : `Time Machine reads the app back after each inverse and compares ${plural(view.expected.length, 'field')} against ${target ? 'C' + target.ordinal : 'the recorded state'}. Anything it can’t read is reported as unverified — never as restored.`)));

  const c = view.counts;
  const stats = h('div', { class: 'stats' },
    statTile(c.scope, target ? `actions after C${target.ordinal}` : 'actions in scope'), statTile(will.count - will.steps.filter(s => s.page).length, 'will be reversed', 'ok'),
    c.unsupported ? statTile(c.unsupported, 'cannot be undone automatically', 'bad') : null, c.held_back ? statTile(c.held_back, 'left in place', 'warn') : null,
    statTile(c.unchanged, 'stay unchanged'), statTile(c.conditional, 'conditional inverse', c.conditional ? 'warn' : null),
    statTile(c.irreversible, 'irreversible side effect', c.irreversible ? 'bad' : null));

  const blocked = plan.blocked ? callout('bad', 'This plan is blocked', (plan.reasons || []).join(' '), 'triangle-alert') : null;
  const body = h('div', { class: 'rb' },
    h('div', { class: 'rb-top' }, view.demo ? callout('warn', 'Simulated session — nothing real will be touched.',
      'This scenario is scripted. Confirming plays the reversal through the same engine, but no website is contacted and every check is simulated.', 'film')
      : callout('info', 'Nothing has been executed yet.',
      `This plan is computed from recorded snapshots. ${view.host || 'The site'} stays exactly as it is until you confirm. ` + (view.paused ? 'The agent is paused.' : 'The agent is not paused: pause it first if it might act while the rollback runs.'), 'eye'), blocked),
    stats, h('div', { class: 'rb-grid' }, left, right), error);

  const needsApproval = () => will.steps.filter(s => s.needs_approval && !approvals.has(s.id)).length;
  let dialog;
  const actions = () => [
    { label: 'Cancel', kind: 'ghost' },
    ...(target && !query.onto ? [{ label: 'Rewind & create branch', icon: 'git-branch-plus', onClick: () => { go('/s/' + id + '/branches?checkpoint=' + encodeURIComponent(query.checkpoint)); return 'quiet'; } }] : []),
    ...(will.count ? [{ label: busy ? 'Starting rollback…' : 'Confirm rollback', kind: 'primary', icon: busy ? 'loader-circle' : 'history', disabled: busy || plan.blocked || needsApproval() > 0, onClick: confirm }] : []),
  ];
  function refreshFoot() { if (dialog) dialog.setActions(actions()); }

  async function confirm() {
    busy = true; refreshFoot(); error.textContent = '';
    try {
      const started = await post('/api/ui/recovery/start', { session: id, receipt: plan.receipt, approvals: [...approvals], checkpoint: query.checkpoint || null, effects });
      go('/s/' + id + '/recovery?run=' + encodeURIComponent(started.run || '') + (query.onto ? '&branch=' + encodeURIComponent(query.onto) : ''));
      return 'quiet';
    } catch (e) { error.textContent = e.message; busy = false; refreshFoot(); return false; }
  }

  const footNote = h('span', { class: 'foot-note' }, icon('clock', 13), h('span', null,
    `${plural(will.steps.length, 'inverse operation')}${needsApproval() ? ' · ' + plural(needsApproval(), 'step') + ' need your approval' : ''}` + (view.demo ? ' · simulated' : view.paused ? ' · the agent stays paused until you resume' : '')));
  dialog = modal('Rollback preview', body, actions(), { width: 1060, head, flush: true, foot: footNote, onClose: () => go('/s/' + id) });
  const screen = backdrop;
  const inner = backdrop.cleanup;
  screen.cleanup = () => { dialog.close(true); if (inner) inner(); };
  return screen;
}
