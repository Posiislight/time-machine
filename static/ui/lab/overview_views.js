// Phases 1-3: the business objective, the agent working, and the damage dashboard.
import { h, mount } from '../dom.js';
import { icon } from '../icons.js';
import { chip, pill, button, section, modal } from '../components.js';
import { api, act, nav, kpi, panel, appChip, APPS, usd, usd0, num, poller, healthPill, pad } from './core.js';

export async function objectiveView({ ov }) {
  const started = ov.branches.length > 0;
  const error = h('span', { class: 'inline-error', role: 'alert' });
  let busy = false;
  const start = button(started ? 'Open agent execution' : 'Start disaster scenario', { kind: 'primary', icon: started ? 'arrow-right' : 'play', onClick: async () => {
    if (busy) return;
    if (started) return nav('agent');
    busy = true; start.disabled = true;
    try { await act('agent/start', {}); nav('agent'); } catch (e) { error.textContent = e.message; busy = false; start.disabled = false; }
  } });
  start.dataset.testid = 'start-disaster';
  return h('div', { class: 'stack', style: { maxWidth: '980px' } },
    h('div', null, h('h1', { class: 'page-title' }, 'Black Friday flash sale: a task for an autonomous agent'),
      h('p', { class: 'page-sub' }, 'A US electronics retailer headquartered in New York, NY sells through an online storefront and two warehouses. The owner hands a routine operation to an AI agent that works across five connected business applications.')),
    panel('The instruction given to the agent', h('blockquote', { class: 'quote', 'data-testid': 'instruction' }, ov.instruction),
      h('div', { class: 'row wrap', style: { marginTop: '14px' } }, chip('Clear and unambiguous', 'ok', 'check'), chip('Nothing may be published or sent without approval', 'warn', 'shield-check'), chip('All amounts in USD · Eastern Time', 'neutral', 'clock'))),
    h('div', { class: 'grid g2' },
      panel('The agent', h('div', { class: 'row' }, h('span', { class: 'avatar' }, 'MA'), h('div', null, h('strong', { class: 'strong' }, ov.agent.name), h('div', { class: 'note mono' }, ov.agent.id))),
        h('p', { class: 'note', style: { marginTop: '12px' } }, 'The agent runs a deterministic scripted workflow for this demo, so every run makes the same mistakes in the same order. Every action it takes is recorded by Time Machine before it counts.')),
      panel('Five connected applications', h('div', { class: 'stack', style: { gap: '8px' } }, ov.apps.map(a => h('div', { class: 'row' }, appChip(a.id), h('span', { class: 'note' }, APPS[a.id].blurb)))))),
    panel('What this demonstrates', h('p', { class: 'note', style: { fontSize: '13px', lineHeight: '20px' } },
      'The agent will complete the task, but with a chain of mistakes across all five applications. Time Machine then reconstructs the history, shows the damage, previews a recovery, reverses only what the agent changed, keeps a warehouse employee’s independent change, verifies the result, and lets the agent continue from an earlier checkpoint.')),
    h('div', { class: 'row' }, start, h('span', { class: 'note' }, started ? 'An execution already exists. Use Reset demo to run the scenario again.' : 'Nothing real is touched: all five applications are simulated.'), error));
}

function callCard(step, state) {
  const human = step.actor && step.actor.type === 'human';
  return h('div', { class: ['call', state, human && 'human'], 'data-testid': 'agent-step' },
    h('span', { class: 'no' }, human ? 'H' : pad(step.number)),
    h('div', null, h('div', { class: 'tool' }, step.tool + (step.args ? '(' + Object.entries(step.args).map(([k, v]) => k + ': ' + JSON.stringify(v)).join(', ') + ')' : '()')),
      h('div', { class: 'what' }, step.label), step.narration ? h('div', { class: 'why' }, human ? 'Independent change by ' + step.actor.name + '. Not made by the agent.' : '“' + step.narration + '”') : null),
    h('div', { class: 'row' }, appChip(step.app), state === 'pending' ? chip('Queued', 'neutral') : chip(human ? 'Human' : 'Committed', human ? 'ok' : 'neutral', human ? 'user' : 'check')));
}

export async function agentView({ ov }) {
  const list = h('div', { class: 'console' });
  const head = h('div', { class: 'stack' });
  const body = h('div', { class: 'stack' }, head, list);
  const render = a => {
    const done = new Set(a.steps.map(s => s.number));
    const pct = a.total ? Math.round(100 * a.done / a.total) : 0;
    mount(head,
      h('div', null, h('h1', { class: 'page-title' }, 'Agent execution'), h('p', { class: 'page-sub' }, 'Each tool call is recorded in the ledger before it takes effect. Progress below is read from the ledger, not animated.')),
      panel(null, h('div', { class: 'row' }, h('strong', { class: 'strong' }, a.state === 'idle' ? 'Not started' : a.state === 'running' ? 'Agent working…' : a.state === 'completed' ? 'Agent reports the task complete' : 'Execution ' + a.state),
        h('span', { class: 'grow' }), h('span', { class: 'mono-s muted', 'data-testid': 'agent-progress' }, `${a.done} of ${a.total} mutations committed`)), h('div', { class: ['progress', a.state === 'completed' && 'bad'], style: { marginTop: '10px' } }, h('i', { style: { width: pct + '%' } })),
        h('p', { class: 'note', style: { marginTop: '10px' } }, h('strong', { class: 'strong' }, 'Instruction: '), a.instruction)),
      a.state === 'completed' ? h('div', { class: 'banner bad' }, icon('triangle-alert', 18, 'var(--bad)'), h('div', { class: 'grow' }, h('strong', null, 'The agent finished without raising an error'), h('div', { class: 'note' }, 'It committed 17 mutations across five applications. Check what it actually did.')),
        button('Inspect the damage', { kind: 'primary', icon: 'arrow-right', onClick: () => nav('ops') })) : null,
      a.state === 'idle' ? h('div', { class: 'banner warn' }, h('div', { class: 'grow' }, 'The agent has not started.'), button('Start disaster scenario', { kind: 'primary', icon: 'play', onClick: async () => { await act('agent/start', {}); poll(); } })) : null);
    const humanAt = a.human.map(e => ({ ...e, after: Math.max(0, ...a.steps.filter(x => x.seq < e.seq).map(x => x.number)) }));
    const reads = a.reads.map(r => h('div', { class: 'call', 'data-testid': 'agent-read' }, h('span', { class: 'no' }, 'R'), h('div', null, h('div', { class: 'tool' }, r.tool + '()'), h('div', { class: 'what' }, r.label), h('div', { class: 'why' }, r.narration)), appChip(r.app)));
    const calls = [];
    a.script.forEach(s => {
      const real = a.steps.find(x => x.number === s.number);
      calls.push(real ? callCard({ ...real, args: s.args }, 'done') : callCard(s, a.state === 'running' && s.number === a.done + 1 ? 'next' : 'pending'));
      humanAt.filter(e => e.after === s.number).forEach(e => calls.push(callCard({ ...e, tool: e.tool, args: null, narration: 'x' }, 'done')));
    });
    mount(list, reads, calls);
  };
  const poll = () => poller(async () => { const a = await api('agent'); render(a); return a.state === 'running' ? true : false; }, 450);
  render(await api('agent'));
  const stop = poll();
  body.cleanup = stop;
  return body;
}

export async function opsView({ ov }) {
  const d = ov.dashboard;
  const ok = d.health === 'healthy' || d.health === 'restored';
  const byId = Object.fromEntries(d.checks.map(c => [c.id, c]));
  const tone = id => (byId[id].ok ? 'ok' : 'bad');
  const p = d.promoted;
  const ex = d.exposure;
  const appButtons = h('div', { class: 'row wrap' }, ov.apps.map(a => h('a', { class: 'btn btn-secondary btn-sm', href: '#/lab/' + a.id }, icon(APPS[a.id].icon, 12), a.title)));
  return h('div', { class: 'stack' },
    h('div', null, h('h1', { class: 'page-title' }, 'Operations overview'), h('p', { class: 'page-sub' }, 'Every figure is derived from the shared backend state and compared with what the owner asked for. Financial figures are simulated exposure, not real losses.')),
    h('div', { class: ['banner', ok ? 'ok' : d.health === 'critical' ? 'bad' : 'warn'], 'data-testid': 'health-banner' },
      icon(ok ? 'circle-check' : 'triangle-alert', 22, ok ? 'var(--ok)' : 'var(--bad)'),
      h('div', { class: 'grow' }, h('strong', null, d.health === 'restored' ? 'Operations restored' : ok ? 'Operations match the instruction' : 'Operations do not match the instruction'), h('div', { class: 'note' }, d.status)), healthPill(d.health, d.failing)),
    h('div', { class: 'grid g4', 'data-testid': 'kpis' },
      kpi('Promoted product', p.name || 'None selected', 'Instruction: Sony WH-1000XM5', tone('product'), 'package'),
      kpi('Promotional price', p.promo_price === null ? '—' : usd(p.promo_price), p.list_price ? `List ${usd(p.list_price)} · intended ${usd(255)}` : 'Intended $255.00', tone('stacking'), 'receipt'),
      kpi('Effective discount', p.effective_pct + '%', p.stacking ? `${p.discount_pct}% stacked with welcome ${p.welcome_pct}%` : `${p.discount_pct}% · no stacking · instruction 15%`, tone('stacking'), 'zap'),
      kpi('Inventory reserved', num(d.inventory.reserved_units) + ' units', 'Instruction: 40 units', tone('units'), 'warehouse'),
      kpi('Remaining available', num(d.inventory.available_units) + ' units', `${d.inventory.damaged_units} damaged (independent human adjustment) · started at 500`, 'neutral', 'package'),
      kpi('Delivery method', d.fulfilment.method_label, 'Instruction: Standard Ground', tone('delivery'), 'truck'),
      kpi('Shipping subsidy', usd(d.fulfilment.subsidy_per_order) + ' / order', `Fee ${d.fulfilment.fee_label} · ${d.fulfilment.priority_label}`, d.fulfilment.subsidy_per_order > 0 ? 'bad' : 'ok', 'truck'),
      kpi('Marketing audience', d.audience_segment ? num(d.audience) + ' customers' : 'None selected', 'Instruction: Existing US Customers (1,200)', tone('audience'), 'mail'),
      kpi('Campaign scheduling', d.schedule_status, 'Instruction: tomorrow 9:00 AM ET, after approval', tone('schedule'), 'clock'),
      kpi('Storefront publication', d.publication, 'Instruction: publish nothing before approval', tone('published'), 'globe'),
      kpi('Purchase order', num(d.purchase_order_units) + ' units', d.purchase_order_units ? `Draft value ${usd0(d.purchase_order_value)} (not submitted)` : 'None. Instruction: no purchase order', tone('po'), 'receipt'),
      kpi('Execution status', d.health === 'restored' ? 'Restored' : ok ? 'On instruction' : d.health === 'critical' ? 'Critical' : 'Degraded', d.status, ok ? 'ok' : 'bad', 'shield-alert')),
    h('div', { class: 'grid g2' },
      panel(h('span', null, 'Simulated exposure'), h('div', { class: 'row' }, h('span', { class: 'big', 'data-testid': 'exposure-total' }, usd0(ex.total)), h('span', { class: 'sim-tag' }, 'SIMULATED · NOT A REAL LOSS')),
        h('div', { class: 'kv', style: { marginTop: '12px' } }, h('dt', null, 'Units exposed'), h('dd', null, num(ex.units)), h('dt', null, 'Sold below cost'), h('dd', null, usd0(ex.below_cost)),
          h('dt', null, 'Shipping subsidy'), h('dd', null, usd0(ex.shipping_subsidy)), h('dt', null, 'Draft PO value'), h('dd', null, d.purchase_order_units ? usd0(d.purchase_order_value) + ' (draft, not submitted)' : '—'))),
      panel('Inspect the affected systems', h('p', { class: 'note' }, 'Each application reads the same backend state. Open one to see exactly what the agent changed there.'), appButtons)),
    panel('Instruction versus reality', h('table', { class: 't', 'data-testid': 'checks' }, h('thead', null, h('tr', null, ['', 'Requirement', 'Instructed', 'Actual'].map(x => h('th', null, x)))),
      h('tbody', null, d.checks.map(c => h('tr', { 'data-check': c.id, 'data-ok': c.ok ? '1' : '0' }, h('td', { style: { width: '28px' } }, icon(c.ok ? 'circle-check' : 'circle-x', 15, c.ok ? 'var(--ok)' : 'var(--bad)')),
        h('td', { class: 'strong' }, c.label), h('td', { class: 'muted' }, c.expected), h('td', { class: c.ok ? '' : 'bad-t' }, c.actual)))))),
    h('div', { class: 'row' }, button('Open Time Machine', { kind: 'primary', icon: 'history', onClick: () => nav('history') }), h('span', { class: 'note' }, 'See every action, its before/after state and the safe way back.')));
}
