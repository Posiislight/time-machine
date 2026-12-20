// Screen 10: "This action can't be undone". Compensation is a separate, human-approved workflow; the page never approves for the agent.
import { h, mount } from '../dom.js';
import { icon } from '../icons.js';
import { get, post } from '../api.js';
import { go } from '../router.js';
import { button, chip, modal, stateTable, diffRows } from '../components.js';
import { workspaceScreen } from './workspace.js';
import { pad } from './common.js';

const STEPS = [
  ['Propose', 'Time Machine drafts the request · you review the text'],
  ['Approve', 'Needs sign-off from a named person — not the agent, not this page'],
  ['Execute', 'Sent by you from your own account, logged as a compensation, not a rollback'],
  ['Verify', 'The outcome is checked; the result may take days to settle'],
];
// how far along the workflow a compensation status is: index of the step that is current
const CURRENT = { proposed: 1, approved: 2, executed: 3, verified: 4, not_verified: 4, declined: 1 };

export async function irreversibleScreen({ params, query }) {
  const id = params.id;
  const eid = query.effect;
  const backdrop = await workspaceScreen({ params, query: {} });
  if (!eid) throw new Error('Choose an action to look at');
  const [session, detail] = await Promise.all([get('/api/ui/session', { id }), get('/api/ui/action', { id, effect: eid })]);
  const index = session.effects.findIndex(e => e.id === eid);
  const effect = session.effects[index];
  if (!effect) throw new Error('Action not found');
  if (!detail.irreversible) throw new Error('This action can be reversed; use the rollback preview instead.');
  const S = { comp: detail.compensations[detail.compensations.length - 1] || null, draft: '', expected: '', approver: '', error: '', note: '', released: null, busy: false, ack: detail.irreversible.acknowledged };
  const body = h('div', { class: 'irr' });
  let dialog;
  const reload = async () => { const next = await get('/api/ui/action', { id, effect: eid }); S.comp = next.compensations[next.compensations.length - 1] || null; S.ack = next.irreversible.acknowledged; render(); };
  const run = fn => async () => { S.busy = true; S.error = ''; render(); try { await fn(); await reload(); } catch (e) { S.error = e.message; } S.busy = false; render(); };

  const rows = diffRows(detail.before, detail.after, 'bad', detail.order, detail.labels);
  const paused = session.control.state === 'paused';

  const head = h('div', { class: 'irr-head' }, h('span', { class: 'irr-lock' }, icon('lock', 20, 'var(--bad)')),
    h('div', null, h('div', { class: 'irr-title' }, h('h2', null, 'This action can’t be undone'), chip('Irreversible', 'bad', 'lock')),
      h('p', null, [`#${pad(index + 1)} ${effect.description}`, effect.time && effect.time !== 'queued' ? effect.time : null, detail.irreversible.host].filter(Boolean).join(' · '))));

  function workflow() {
    const c = S.comp;
    const current = c ? CURRENT[c.status] : 0;
    return h('ol', { class: 'flow' }, STEPS.map(([title, text], i) => {
      const done = i < current;
      return h('li', { class: ['flow-step', done && 'done', i === current && 'now'] },
        h('span', { class: 'flow-n' }, done ? icon('check', 11) : String(i + 1)),
        h('div', null, h('strong', null, title), h('span', { class: 'muted' }, text), flowControls(i)));
    }));
  }

  function flowControls(i) {
    const c = S.comp;
    if (!c) return null;
    if (i === 1 && c.status === 'proposed') {
      const name = h('input', { type: 'text', placeholder: 'Approver’s full name', 'aria-label': 'Approver name', value: S.approver, on: { input: e => { S.approver = e.target.value; refreshButtons(); } } });
      const approve = button('Approve as this person', { size: 'sm', kind: 'primary', disabled: S.busy || !S.approver.trim(), onClick: run(() => post('/api/ui/compensation/approve', { id: c.id, approver: S.approver.trim(), decision: 'approve' })) });
      const decline = button('Decline', { size: 'sm', disabled: S.busy || !S.approver.trim(), onClick: run(() => post('/api/ui/compensation/approve', { id: c.id, approver: S.approver.trim(), decision: 'decline' })) });
      flowControls.buttons = [approve, decline];
      return h('div', { class: 'flow-ctl' }, name, h('div', { class: 'row' }, approve, decline), h('span', { class: 'faint small' }, 'A person types their own name here. Time Machine never approves on behalf of the agent.'));
    }
    if (i === 1 && c.approver) return h('span', { class: ['small', c.status === 'declined' ? 'bad' : 'ok'] }, (c.status === 'declined' ? 'Declined by ' : 'Approved by ') + c.approver);
    if (i === 2 && c.status === 'approved') return h('div', { class: 'flow-ctl' }, button('Mark as executed', { size: 'sm', kind: 'primary', disabled: S.busy, onClick: run(async () => { const out = await post('/api/ui/compensation/execute', { id: c.id }); S.released = out.text; }) }),
      h('span', { class: 'faint small' }, 'Time Machine sends nothing itself. Carry out the approved request yourself, then mark it executed.'));
    if (i === 3 && c.status === 'executed') return h('div', { class: 'flow-ctl' }, h('div', { class: 'row' },
      button('Verified', { size: 'sm', kind: 'primary', disabled: S.busy, onClick: run(() => post('/api/ui/compensation/verify', { id: c.id, result: 'verified' })) }),
      button('Not verified', { size: 'sm', disabled: S.busy, onClick: run(() => post('/api/ui/compensation/verify', { id: c.id, result: 'not_verified' })) })));
    if (i === 3 && ['verified', 'not_verified'].includes(c.status)) return h('span', { class: ['small', c.status === 'verified' ? 'ok' : 'warn'] }, c.status === 'verified' ? 'Verified' : 'Not verified');
    return null;
  }
  const refreshButtons = () => { if (flowControls.buttons) flowControls.buttons.forEach(b => { b.disabled = S.busy || !S.approver.trim(); }); };

  function proposal() {
    const c = S.comp;
    if (c) {
      return h('div', { class: 'proposal' }, h('div', { class: 'prop-head' }, icon('repeat', 15, 'var(--warn)'), h('strong', null, 'Compensation proposal'),
        h('span', { class: 'grow' }), chip(c.status.replace('_', ' '), c.status === 'declined' || c.status === 'not_verified' ? 'bad' : c.status === 'verified' ? 'ok' : 'warn', 'triangle-alert')),
      h('p', null, c.text),
      c.expected ? h('div', { class: 'prop-meta' }, h('span', { class: 'faint' }, 'Expected recovery'), h('span', null, c.expected)) : null,
      S.released ? h('div', { class: 'callout tone-info' }, icon('send', 14), h('div', { class: 'callout-text' }, h('strong', null, 'Send this request yourself'), h('span', null, S.released))) : null);
    }
    return h('div', { class: 'proposal' }, h('div', { class: 'prop-head' }, icon('repeat', 15, 'var(--warn)'), h('strong', null, 'Describe a compensating action')),
      h('label', { class: 'field' }, h('span', { class: 'faint small' }, 'What should be asked or done?'),
        h('textarea', { rows: 4, placeholder: 'e.g. Email the supplier asking them to cancel the order and refund the card', 'aria-label': 'Compensating action', value: S.draft, on: { input: e => { S.draft = e.target.value; refreshFoot(); } } })),
      h('label', { class: 'field' }, h('span', { class: 'faint small' }, 'How will you know it worked?'),
        h('input', { type: 'text', placeholder: 'e.g. Order shows as cancelled and a refund is issued', 'aria-label': 'Expected outcome', value: S.expected, on: { input: e => { S.expected = e.target.value; } } })));
  }

  function render() {
    mount(body,
      h('div', { class: 'irr-left' },
        h('span', { class: 'eyebrow' }, 'What happened'), rows.length ? stateTable(rows) : h('p', { class: 'muted' }, 'No state was recorded for this action.'),
        h('span', { class: 'eyebrow' }, 'Why it can’t be reversed'), h('p', null, detail.irreversible.why),
        h('span', { class: 'eyebrow' }, 'What stays true even after a compensating action'),
        h('ul', { class: 'stays' }, detail.irreversible.stays.map((t, i) => h('li', null, h('span', { class: i === 1 ? 'bad' : '' }, '—'), t))),
        h('div', { class: 'callout tone-warn' }, icon('triangle-alert', 15), h('div', { class: 'callout-text' },
          h('strong', null, paused ? 'The agent is paused.' : 'The agent is not paused.'),
          h('span', null, paused ? 'Resuming it will not repeat this action — it stays on the list of side effects Time Machine never replays.'
            : 'Time Machine never replays this action, whatever the agent does next. Pause the agent first if you want it to wait for the outcome.'))),
        S.ack ? h('p', { class: 'ok small' }, 'Acknowledged without compensation' + (S.ack.note ? ': ' + S.ack.note : '') + '.') : null),
      h('div', { class: 'irr-right' },
        h('span', { class: 'eyebrow warn' }, 'Compensating action · not a reversal'),
        h('div', { class: 'vs' }, h('div', null, h('strong', null, icon('rotate-ccw', 13, 'var(--ok)'), 'Reversal'), h('span', null, 'Restores the earlier state. Not available here.')),
          h('div', { class: 'on' }, h('strong', null, icon('repeat', 13, 'var(--warn)'), 'Compensation'), h('span', null, 'A new action that offsets the effect. History keeps both.'))),
        proposal(),
        h('span', { class: 'eyebrow' }, 'Separate approval workflow'), workflow(),
        S.error ? h('p', { class: 'inline-error' }, S.error) : null));
  }

  const send = async () => {
    if (!S.draft.trim()) return false;
    S.busy = true; S.error = ''; render();
    try { await post('/api/ui/compensation/propose', { session: id, effect: eid, text: S.draft.trim(), expected: S.expected.trim() }); await reload(); } catch (e) { S.error = e.message; render(); }
    S.busy = false; refreshFoot();
    return false;
  };
  const actions = () => [
    { label: 'Close', kind: 'ghost' },
    { label: 'Acknowledge, no compensation', disabled: !!S.ack || S.busy, onClick: async () => {
      try { await post('/api/ui/irreversible/ack', { session: id, effect: eid, note: 'No compensation needed' }); await reload(); } catch (e) { S.error = e.message; render(); }
      refreshFoot(); return false;
    } },
    ...(S.comp ? [] : [{ label: 'Send request for approval', kind: 'primary', icon: 'send', disabled: !S.draft.trim() || S.busy, onClick: send }]),
  ];
  function refreshFoot() { if (dialog) dialog.setActions(actions()); }

  render();
  dialog = modal('This action can’t be undone', body, actions(), { width: 1000, head, tone: 'danger', flush: true,
    foot: h('span', { class: 'foot-note' }, icon('file-text', 13), h('span', null, 'Recorded in the audit log whichever you choose')), onClose: () => go('/s/' + id + '?a=' + eid) });
  const inner = backdrop.cleanup;
  backdrop.cleanup = () => { dialog.close(true); if (inner) inner(); };
  return backdrop;
}
