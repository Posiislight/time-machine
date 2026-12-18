// Phases 5 and 6: impact preview, confirmed rewind, live saga progress and verification.
import { h, mount } from '../dom.js';
import { icon } from '../icons.js';
import { chip, pill, button, modal } from '../components.js';
import { api, act, nav, pick, appChip, stepChip, panel, pad, num, poller, APPS } from './core.js';

const STRAT = { restore: 'Reverse', release: 'Reverse', discard: 'Compensate', cancel: 'Compensate', void: 'Compensate' };

function summaryGrid(plan) {
  const s = plan.summary;
  const cell = (v, l, cls, id) => h('div', { class: ['c', cls], 'data-metric': id }, h('div', { class: 'v' }, String(v)), h('div', { class: 'l' }, l));
  return h('div', { class: 'sum', 'data-testid': 'summary' },
    cell(s.eligible_mutations, 'Agent mutations eligible for reversal', '', 'eligible'),
    cell(s.applications.length, 'Applications affected: ' + s.applications.join(', '), '', 'apps'),
    cell(s.pending_jobs_to_cancel, 'Pending campaign jobs to cancel', '', 'jobs'),
    cell(s.purchase_orders_to_void, 'Purchase order drafts to void', '', 'pos'),
    cell(s.human_changes_preserved, 'Independent human changes to preserve', 'keep', 'human'),
    cell(s.external_communications_delivered, 'External communications delivered (cannot be recalled)', s.external_communications_delivered ? 'warn' : '', 'delivered'),
    cell(s.irreversible_kept, 'Irreversible effects kept on record', s.irreversible_kept ? 'warn' : '', 'irreversible'),
    cell(`${s.current_sellable_units} → ${s.expected_sellable_units}`, 'Sellable units, now → after recovery', 'keep', 'sellable'));
}

function planTable(plan) {
  return panel('Rollback plan · reverse dependency order', h('div', { class: 'steps', 'data-testid': 'plan-steps', style: { margin: '0 -16px -16px' } }, plan.steps.map(s =>
    h('div', { class: 'step', 'data-number': s.number, 'data-predicted': s.predicted },
      h('span', { class: 'o' }, pad(s.ord)), h('span', { class: 'mono-s muted' }, '#' + pad(s.number)), h('span', null, appChip(s.app)),
      h('div', null, h('div', { class: 'strong' }, s.label), h('div', { class: 'note' }, (s.depends_on.length ? 'Depends on ' + s.depends_on.map(n => '#' + pad(n)).join(', ') + ' · ' : '') + 'Undoes: ' + s.action),
        s.detail ? h('div', { class: s.predicted === 'conflict' ? 'err' : 'note' }, s.detail) : null),
      h('div', { class: 'row' }, chip(STRAT[s.strategy], s.strategy === 'restore' || s.strategy === 'release' ? 'ok' : 'info', s.strategy === 'restore' || s.strategy === 'release' ? 'rotate-ccw' : 'repeat'),
        s.predicted !== 'ok' ? chip(s.predicted, s.predicted === 'conflict' ? 'bad' : 'warn') : null)))));
}

function preservedPanel(plan) {
  return panel('Independent changes that will be preserved', plan.preserved.length ? plan.preserved.map(p => h('div', { class: 'stack', style: { gap: '8px' }, 'data-testid': 'preserved' },
    h('div', { class: 'row' }, chip(p.id, 'ok', 'user'), h('strong', { class: 'strong' }, p.label)),
    h('dl', { class: 'kv' }, h('dt', null, 'Made by'), h('dd', null, (p.actor_name || p.actor) + ' · ' + p.actor), h('dt', null, 'Source'), h('dd', null, p.source_app), h('dt', null, 'Execution'), h('dd', null, p.execution_id || 'None: not associated with the agent'),
      h('dt', null, 'Available units'), h('dd', null, p.previous + ' → ' + p.updated), h('dt', null, 'Overlaps agent'), h('dd', null, p.overlaps.length ? p.overlaps.map(o => `#${pad(o.agent_action)} on ${o.field}: ${o.note}`).join('; ') : 'none')),
    h('div', { class: 'inline-note' }, icon('shield-check', 14, 'var(--ok)'), h('span', null, 'The agent’s reservations are released by their opposite amount, not by restoring an old total, so this change survives: Newark ends at 195 available, 5 damaged.')))) : h('div', { class: 'note' }, 'No independent changes since this checkpoint.'));
}

function policyPanel(plan) {
  return panel('What can and cannot be undone', h('table', { class: 't', style: { margin: '0 -4px' } }, h('tbody', null, plan.policy.map(p => h('tr', null,
    h('td', null, p.action), h('td', null, chip(p.class, p.kind === 'irreversible' ? 'bad' : p.kind === 'compensable' ? 'info' : p.kind === 'conditional' ? 'warn' : 'ok', p.kind === 'irreversible' ? 'lock' : p.kind === 'compensable' ? 'repeat' : 'rotate-ccw')),
    h('td', { class: 'note' }, p.handling))))),
    h('p', { class: 'note', style: { marginTop: '8px' } }, 'Reversal restores a value. Compensation is a new action (cancel, void, discard) that neutralises one. Time Machine never claims a delivered email can be recalled.'));
}

function diffPanel(plan) {
  return panel('Before and after, from recorded state', h('div', { class: 'ba', 'data-testid': 'diff', style: { margin: '0 -16px -16px' } },
    h('div', { class: 'h' }, ''), h('div', { class: 'h' }, 'Now'), h('div', { class: 'h' }, 'After rewind'),
    plan.diff.flatMap(cat => [h('div', { class: 'cat' }, cat.category), ...cat.rows.flatMap(r => [h('div', { class: 'muted' }, r.label), h('div', { class: ['was', r.changed && 'ch'] }, r.before), h('div', { class: r.changed ? 'ch' : '' }, r.after)])])));
}

export async function rewindView({ ov, query }) {
  const orig = ov.branches.find(b => b.kind === 'original');
  const root = h('div', { class: 'stack' });
  if (!orig) { mount(root, panel(null, h('div', { class: 'note' }, 'There is no execution to rewind yet.'), button('Go to the business objective', { onClick: () => nav('objective') }))); return root; }
  if (query.checkpoint) pick.checkpoint = query.checkpoint;
  let stop = null;

  async function render() {
    if (stop) { stop(); stop = null; }
    const { rewind: rw } = await api('rewind/status');
    if (rw) return renderProgress(rw);
    return renderPreview();
  }

  async function renderPreview() {
    const { checkpoints: cps } = await api('checkpoints', { branch: orig.id });
    if (!cps.some(c => c.id === pick.checkpoint)) pick.checkpoint = cps[0] && cps[0].id;
    const cp = pick.checkpoint;
    const select = h('select', { 'aria-label': 'Checkpoint', 'data-testid': 'cp-select', on: { change: e => { pick.checkpoint = e.target.value; render(); } } }, cps.map(c => h('option', { value: c.id }, `${c.id} · ${c.label} (${c.actions_in_effect} actions after)`)));
    select.value = cp;
    let plan;
    try { plan = await api('rewind/preview', { branch: orig.id, checkpoint: cp }); } catch (e) { return mount(root, panel(null, h('div', { class: 'note' }, e.message))); }
    const inject = h('select', { 'aria-label': 'Simulate a failure', 'data-testid': 'inject' }, h('option', { value: '' }, 'None'), plan.steps.map(s => h('option', { value: s.number }, `Fail while reversing #${pad(s.number)}`)));
    const err = h('span', { class: 'inline-error', role: 'alert' });
    let busy = false;
    const confirm = button('Confirm rewind', { kind: 'danger', icon: 'rotate-ccw', disabled: plan.blocked || !plan.steps.length, onClick: () => {
      modal('Confirm rewind?', h('div', { class: 'stack' }, h('p', null, `Time Machine will lock branch ${orig.id}, then reverse ${plan.summary.eligible_mutations} agent mutations in reverse dependency order across ${plan.summary.applications.length} applications, cancel ${plan.summary.pending_jobs_to_cancel} pending campaign job, void ${plan.summary.purchase_orders_to_void} purchase order draft, and verify every application against “${plan.checkpoint.label}”.`),
        h('p', { class: 'note' }, `${plan.summary.human_changes_preserved} independent human change is preserved. The original execution history is kept.`)),
      [{ label: 'Cancel' }, { label: 'Confirm rewind', kind: 'danger', onClick: async () => {
        if (busy) return false;
        busy = true; confirm.disabled = true;
        try { await act('rewind/start', { branch: orig.id, checkpoint: cp, receipt: plan.receipt, inject: inject.value ? [Number(inject.value)] : [] }); await render(); }
        catch (e) { err.textContent = e.message; busy = false; confirm.disabled = false; }
      } }]);
    } });
    confirm.dataset.testid = 'confirm-rewind';
    mount(root,
      h('div', null, h('h1', { class: 'page-title' }, 'Rewind preview'), h('p', { class: 'page-sub' }, 'Generated from the recorded ledger and a dry run of every inverse operation against the current state. Nothing has changed yet.')),
      h('div', { class: 'row' }, h('span', { class: 'k' }, 'Rewind to'), select, plan.blocked ? pill('Blocked by conflicts', 'bad') : pill('Dry run clean', 'ok'), pill(plan.forecast.ok ? 'Verification forecast: passes' : 'Verification forecast: fails', plan.forecast.ok ? 'ok' : 'bad')),
      plan.blocked ? h('div', { class: 'banner bad', 'data-testid': 'conflicts' }, icon('triangle-alert', 18, 'var(--bad)'), h('div', null, h('strong', null, 'A conflict was detected'), plan.conflicts.map(c => h('div', { class: 'note' }, c)),
        h('div', { class: 'note' }, 'Time Machine will not overwrite a value someone else changed.'))) : null,
      summaryGrid(plan),
      planTable(plan),
      h('div', { class: 'grid g2', style: { alignItems: 'start' } }, preservedPanel(plan), policyPanel(plan)),
      diffPanel(plan),
      h('div', { class: 'row wrap' }, confirm, h('span', { class: 'fi' }, 'Test hook · simulate a failure: ', inject), err));
  }

  async function renderProgress(rw) {
    const running = rw.status === 'running';
    const verified = rw.status === 'verified' || rw.status === 'verified_with_exceptions';
    const settled = rw.settled, total = rw.total;
    const failedStep = rw.steps.find(s => s.status === 'failed' || s.status === 'conflict');
    const retry = button('Retry the remaining operations', { kind: 'primary', icon: 'rotate-cw', onClick: async () => { retry.disabled = true; try { await act('rewind/retry', { id: rw.id }); } catch (e) { /* shown on next poll */ } render(); } });
    retry.dataset.testid = 'retry-rewind';
    const banner = verified ? h('div', { class: 'banner ok', 'data-testid': 'rewind-verified' }, icon('circle-check', 22, 'var(--ok)'), h('div', { class: 'grow' }, h('strong', null, rw.status === 'verified' ? 'Recovery verified' : 'Recovered, with irreversible effects retained'),
        h('div', { class: 'note' }, rw.status === 'verified' ? 'Every application matches the checkpoint, plus the independent changes made since.' : 'Everything that could be reversed was; delivered effects are kept on record and not claimed as undone.')))
      : rw.status === 'halted' ? h('div', { class: 'banner bad', 'data-testid': 'rewind-halted' }, icon('triangle-alert', 22, 'var(--bad)'), h('div', { class: 'grow' }, h('strong', null, 'Recovery is incomplete'), h('div', { class: 'note' }, (failedStep && (failedStep.error || '')) + ' ' + (rw.error || '') + ' Completed operations are not repeated on retry.')), retry)
      : rw.status === 'verification_failed' ? h('div', { class: 'banner bad' }, icon('circle-x', 22, 'var(--bad)'), h('div', { class: 'grow' }, h('strong', null, 'Operations finished but verification failed'), h('div', { class: 'note' }, 'The state does not match the checkpoint. Not reporting success.')), retry)
      : h('div', { class: 'banner warn', 'data-testid': 'rewind-running' }, icon('loader-circle', 22, 'var(--info)'), h('div', { class: 'grow' }, h('strong', null, 'Rewinding…'), h('div', { class: 'note' }, 'Branch is locked. Each operation is applied, checked and recorded before the next starts.')));
    const steps = h('div', { class: 'steps', 'data-testid': 'rewind-steps', style: { margin: '0 -16px -16px' } }, rw.steps.map(s => h('div', { class: ['step', s.status], 'data-number': s.number, 'data-status': s.status },
      h('span', { class: 'o' }, pad(s.ord)), h('span', { class: 'mono-s muted' }, '#' + pad(s.number)), h('span', null, appChip(s.app)),
      h('div', null, h('div', { class: 'strong' }, s.label), s.evidence ? h('div', { class: 'ev-line' }, s.evidence) : null, s.error ? h('div', { class: 'err' }, s.error) : null, s.attempts > 1 ? h('div', { class: 'note' }, 'Attempts: ' + s.attempts) : null),
      h('div', null, stepChip(s.status)))));
    const v = rw.verification;
    mount(root,
      h('div', null, h('h1', { class: 'page-title' }, 'Recovery'), h('p', { class: 'page-sub' }, 'A coordinated rewind across five applications. Counts below are read from the persisted recovery record, not estimated.')),
      banner,
      panel(null, h('div', { class: 'row' }, h('strong', { class: 'strong', 'data-testid': 'rewind-count' }, `${settled} of ${total} operations settled`), h('span', { class: 'grow' }),
        Object.entries(rw.counts).map(([k, n]) => h('span', { style: { marginLeft: '6px' } }, stepChip(k), ' ', h('span', { class: 'mono-s' }, n)))),
        h('div', { class: ['progress', verified && 'ok'], style: { marginTop: '10px' } }, h('i', { style: { width: Math.round(100 * settled / (total || 1)) + '%' } }))),
      panel('Rollback operations', steps),
      v ? panel('Verification against checkpoint', h('div', { class: 'grid g4', 'data-testid': 'verification' }, Object.entries(v.per_app).map(([app, r]) => h('div', { class: 'kpi ' + (r.ok ? 'ok' : 'bad'), 'data-app-ok': app + ':' + (r.ok ? '1' : '0') },
        h('span', { class: 'k' }, (APPS[app] || { title: app }).title), h('span', { class: 'v' }, r.ok ? 'Verified' : r.mismatches.length + ' differences'), h('span', { class: 's' }, r.checked + ' records compared')))),
        h('table', { class: 't', style: { marginTop: '10px' } }, h('tbody', null, v.invariants.map(i => h('tr', null, h('td', { style: { width: '24px' } }, icon(i.ok ? 'circle-check' : 'circle-x', 14, i.ok ? 'var(--ok)' : 'var(--bad)')), h('td', null, i.label), h('td', { class: 'num' }, 'expected ' + i.expected), h('td', { class: 'num' }, 'actual ' + i.actual))))),
        v.retained_paths.length ? h('p', { class: 'note' }, 'Retained (not verified as reversed): ' + v.retained_paths.join(', ')) : null,
        Object.values(v.per_app).flatMap(r => r.mismatches).slice(0, 8).map(m => h('div', { class: 'err' }, `${m.path}.${m.field}: expected ${JSON.stringify(m.expected)}, found ${JSON.stringify(m.actual)}`))) : null,
      verified ? h('div', { class: 'row' }, button('Create alternative branch', { kind: 'primary', icon: 'git-branch-plus', onClick: () => nav('branch') }), button('Operations dashboard', { icon: 'layers', onClick: () => nav('ops') }),
        h('span', { class: 'note' }, 'The original failed execution stays inspectable in the execution history.')) : null);
    if (running) stop = poller(async () => { const { rewind: next } = await api('rewind/status'); if (!next) return false; if (next.status !== 'running' || next.settled !== rw.settled) { await render(); return false; } return true; }, 350);
  }

  await render();
  root.cleanup = () => { if (stop) stop(); };
  return root;
}
