// The five simulated applications. Each is a different surface over the same backend state.
import { h, mount } from '../dom.js';
import { icon } from '../icons.js';
import { modal } from '../components.js';
import { api, act, nav, APPS, usd, num, poller } from './core.js';

const tag = (text, kind) => h('span', { class: ['tag', kind] }, text);
const card = (title, ...kids) => h('div', { class: 'fcard' }, h('h4', null, title), ...kids);
const WHO = { agent: 'agent', human: 'human', timemachine: 'timemachine', system: 'timemachine' };

function activity(events) {
  if (!events.length) return h('div', { class: 'muted' }, 'No changes yet.');
  return h('div', { class: 'activity' }, events.map(e => h('div', { class: 'a' }, h('span', { class: ['who', WHO[e.actor.type]] }, e.actor.type === 'timemachine' ? 'TIME MACHINE' : e.actor.type.toUpperCase()),
    h('span', null, e.label), h('span', { class: 'muted' }, ' · ' + e.at_et))));
}

function shell(app, subtitle, ...cards) {
  const a = APPS[app];
  return h('div', { class: 'fsapp', 'data-app': app, 'data-testid': 'app-' + app },
    h('div', { class: 'fsapp-bar' }, icon(a.icon, 18, '#fff'), h('div', null, h('strong', null, a.title), h('div', null, h('small', null, subtitle))), h('span', { class: 'grow' }), h('span', { class: 'env' }, 'SANDBOX · USD · America/New_York')),
    h('div', { class: 'fsapp-body' }, ...cards));
}

const storefront = (d, recent) => {
  const v = d.view, p = v.promotion;
  const catalogue = card('Product catalogue',
    h('table', { class: 't' },
      h('thead', null, h('tr', null, ['SKU', 'Product', 'Price', 'Status'].map(x => h('th', null, x)))),
      h('tbody', null, v.products.map(x => h('tr', { 'data-sku': x.sku }, h('td', { class: 'mono-s' }, x.sku),
        h('td', null, x.name, p.sku === x.sku ? h('span', null, ' ', tag('PROMOTED', 'warn')) : null), h('td', null, usd(x.price)), h('td', null, tag(x.status, 'ok')))))),
    h('div', { class: 'muted', style: { marginTop: '8px' } }, 'Welcome discount: ' + v.welcome.pct + '% (' + v.welcome.code + ')'));
  const promoBody = p.sku ? h('div', null,
    h('div', null, h('span', { class: 'price', 'data-testid': 'promo-price' }, usd(p.promo_price)), h('span', { class: 'strike' }, usd(p.list_price))),
    h('div', { class: 'muted' }, p.name + ' · ' + p.sku),
    h('table', { class: 't', style: { marginTop: '8px' } }, h('tbody', null,
      h('tr', null, h('td', null, 'Promotional discount'), h('td', { class: p.discount_pct === 15 ? 'good' : 'hot' }, p.discount_pct + '%')),
      h('tr', null, h('td', null, 'Stack with welcome ' + p.welcome_pct + '%'), h('td', { class: p.stacking ? 'hot' : '' }, p.stacking ? 'Enabled (sequential)' : 'Off')),
      h('tr', null, h('td', null, 'Effective reduction'), h('td', { class: p.effective_pct === 15 ? 'good' : 'hot', 'data-testid': 'effective' }, p.effective_pct + '%')))))
    : h('div', { class: 'muted' }, 'No product selected for the promotion. Nothing is configured.');
  const banner = p.banner_published
    ? h('div', { class: 'hero', 'data-testid': 'banner-live' }, h('small', null, 'LIVE · homepage hero'), h('strong', null, p.banner_text))
    : h('div', { class: 'hero off', 'data-testid': 'banner-off' }, h('small', null, 'Not published'), h('strong', null, 'No promotional banner'));
  const landing = h('div', { class: 'row', style: { gap: '8px' } }, p.landing_published ? tag('PUBLISHED', 'live') : tag('NOT PUBLISHED', 'ok'), h('span', { class: 'mono-s' }, p.landing_url || 'no page'));
  return shell('storefront', 'Catalogue · promotions · publication',
    h('div', { class: 'grid g2' }, catalogue, card('Promotion · ' + v.promotion_name, promoBody)),
    h('div', { class: 'grid g2' }, card('Homepage banner', banner), card('Promotional landing page', landing)),
    card('Recent changes in this application', activity(recent)));
};

const inventory = (d, recent, refresh) => {
  const v = d.view;
  const select = h('select', { 'aria-label': 'Warehouse', 'data-testid': 'damage-warehouse' }, v.warehouses.map(w => h('option', { value: w.id }, w.city + ' (' + w.id + ')')));
  select.value = 'EWR';
  const qty = h('input', { type: 'number', min: 1, value: 5, style: { width: '70px' }, 'aria-label': 'Units', 'data-testid': 'damage-qty' });
  const err = h('span', { class: 'hot' });
  const go = h('button', { type: 'button', class: 'abtn', 'data-testid': 'damage-submit', on: { click: async () => {
    go.disabled = true; err.textContent = '';
    try { await act('human/damage', { warehouse: select.value, qty: Number(qty.value) }); refresh(); } catch (e) { err.textContent = e.message; } go.disabled = false;
  } } }, 'Record human adjustment');
  return shell('inventory', 'Warehouses · stock · reservations',
    card('Warehouses', h('table', { class: 't', 'data-testid': 'warehouses' }, h('thead', null, h('tr', null, ['Warehouse', 'Location', 'ZIP', 'Available', 'Reserved', 'Damaged'].map((x, i) => h('th', { class: i > 2 ? 'num' : '' }, x)))),
      h('tbody', null, v.warehouses.map(w => h('tr', { 'data-warehouse': w.id }, h('td', null, w.name), h('td', null, w.city + ', ' + w.state), h('td', null, w.zip), h('td', { class: 'num', 'data-field': 'available' }, num(w.available)),
        h('td', { class: 'num ' + (w.reserved ? 'hot' : ''), 'data-field': 'reserved' }, num(w.reserved)), h('td', { class: 'num', 'data-field': 'damaged' }, num(w.damaged)))),
        h('tr', null, h('td', { colspan: 3 }, h('strong', null, 'Total sellable')), h('td', { class: 'num', 'data-testid': 'total-available' }, h('strong', null, num(v.available_units))), h('td', { class: 'num' }, num(v.reserved_units)), h('td', { class: 'num' }, num(v.damaged_units)))))),
    h('div', { class: 'grid g2' },
      card('Promotional allocation', h('div', { class: ['price', v.allocation_limit !== null && v.allocation_limit !== 40 ? 'hot' : ''], 'data-testid': 'alloc' }, v.allocation_limit === null ? 'Not set' : num(v.allocation_limit) + ' units'),
        h('div', { class: 'muted' }, 'Reservations'), h('table', { class: 't' }, h('tbody', null, v.reservations.length ? v.reservations.map(r => h('tr', null, h('td', { class: 'mono-s' }, r.id), h('td', null, r.warehouse), h('td', { class: 'num' }, num(r.qty)),
          h('td', null, tag(r.status, r.status === 'active' ? 'warn' : 'gone')))) : h('tr', null, h('td', { class: 'muted' }, 'No reservations'))))),
      card('Warehouse adjustment (human)', h('div', { class: 'muted', style: { marginBottom: '8px' } }, 'Mark units as damaged. Recorded as an independent change by Marcus Bell, not by the agent.'),
        h('div', { class: 'row' }, select, qty, go), err)),
    card('Inventory history', activity(recent)));
};

const fulfilment = (d, recent) => {
  const v = d.view;
  return shell('fulfilment', 'Delivery · fees · carriers',
    h('div', { class: 'grid g3' },
      card('Delivery method', h('div', { class: ['price', v.method !== 'standard_ground' ? 'hot' : ''], 'data-testid': 'method' }, v.method_label), h('div', { class: 'muted' }, 'Instruction: Standard Ground')),
      card('Shipping fee charged', h('div', { class: ['price', v.fee_usd === 0 ? 'hot' : ''], 'data-testid': 'fee' }, v.fee_label), h('div', { class: 'muted' }, 'Normal fee: $7.99')),
      card('Carrier priority', h('div', { class: ['price', v.priority !== 'standard' ? 'hot' : ''], style: { fontSize: '20px' }, 'data-testid': 'priority' }, v.priority_label), h('div', { class: 'muted' }, 'Surcharge ' + usd(v.priority_surcharge) + ' per order'))),
    card('Carrier cost versus fee', h('table', { class: 't' }, h('thead', null, h('tr', null, ['Method', 'Carrier cost', 'Current'].map(x => h('th', null, x)))),
      h('tbody', null, v.methods.map(m => h('tr', null, h('td', null, m.label), h('td', null, usd(m.carrier_cost)), h('td', null, m.id === v.method ? tag('SELECTED', m.id === 'standard_ground' ? 'ok' : 'live') : '')))),
      ), h('div', { class: ['muted'], style: { marginTop: '8px' } }, 'Retailer subsidy per order: ', h('strong', { class: v.subsidy_per_order ? 'hot' : 'good', 'data-testid': 'subsidy' }, usd(v.subsidy_per_order)))),
    card('Recent changes in this application', activity(recent)));
};

const marketing = (d, recent, refresh) => {
  const v = d.view;
  const release = h('button', { type: 'button', class: 'abtn outline', 'data-testid': 'release-dispatcher', disabled: !v.pending_jobs, on: { click: () => {
    modal('Release the held dispatcher?', h('p', { class: 'muted' }, 'Sandbox only: this simulates the delivery of the pending job to its recipients. A delivered email cannot be recalled, so Time Machine will keep it on record and will not claim to undo it. No real email is sent.'),
      [{ label: 'Cancel' }, { label: 'Deliver (simulated)', kind: 'danger', onClick: async () => { await act('dispatcher/release'); refresh(); } }]);
  } } }, 'Release dispatcher (simulate delivery)');
  return shell('marketing', 'Segments · campaigns · delivery jobs',
    h('div', { class: 'grid g2' },
      card('Customer segments', h('table', { class: 't' }, h('tbody', null, v.segments.map(s => h('tr', { 'data-segment': s.id }, h('td', null, s.name), h('td', { class: 'num' }, num(s.size)),
        h('td', null, v.selected_segment === s.id ? tag('SELECTED', s.id === 'existing_us' ? 'ok' : 'live') : ''))))), h('div', { class: 'muted', style: { marginTop: '8px' } }, 'Audience for the campaign: ', h('strong', { 'data-testid': 'audience' }, v.selected_segment ? num(v.audience) : 'none selected'))),
      card('Delivery dispatcher', h('div', { class: 'row', style: { gap: '8px' } }, tag('HELD · awaiting owner approval', 'warn')), h('div', { class: 'muted', style: { margin: '8px 0' } }, 'Pending jobs: ', h('strong', { 'data-testid': 'pending-jobs' }, String(v.pending_jobs)), ' · Delivered messages: ', h('strong', { 'data-testid': 'delivered' }, num(v.delivered_messages))), release)),
    card('Campaigns', h('table', { class: 't', 'data-testid': 'campaigns' }, h('thead', null, h('tr', null, ['Campaign', 'Content', 'Audience', 'Schedule (ET)', 'Status'].map(x => h('th', null, x)))),
      h('tbody', null, v.campaigns.length ? v.campaigns.map(c => h('tr', { 'data-campaign': c.id }, h('td', { class: 'mono-s' }, c.id), h('td', null, c.subject), h('td', null, c.segment || '—'),
        h('td', null, c.schedule_at ? (c.schedule_mode === 'immediate' ? 'Immediate · ' : 'Scheduled · ') + c.schedule_et : 'Not scheduled'),
        h('td', null, tag(c.status, c.status === 'discarded' ? 'gone' : c.status === 'draft' ? 'ok' : 'warn')))) : h('tr', null, h('td', { class: 'muted', colspan: 5 }, 'No campaigns'))))),
    card('Delivery jobs', h('table', { class: 't' }, h('tbody', null, v.jobs.length ? v.jobs.map(j => h('tr', { 'data-job': j.id }, h('td', { class: 'mono-s' }, j.id), h('td', null, j.campaign), h('td', { class: 'num' }, num(j.recipients) + ' recipients'),
      h('td', null, tag(j.status, j.status === 'pending' ? 'warn' : j.status === 'delivered' ? 'live' : 'gone')))) : h('tr', null, h('td', { class: 'muted' }, 'No jobs queued'))))),
    card('Recent changes in this application', activity(recent)));
};

const procurement = (d, recent) => {
  const v = d.view;
  return shell('procurement', 'Suppliers · purchase orders · replenishment',
    h('div', { class: 'grid g2' },
      card('US suppliers', h('table', { class: 't' }, h('tbody', null, v.suppliers.map(s => h('tr', null, h('td', null, s.name), h('td', null, s.city + ', ' + s.state + ' ' + s.zip), h('td', { class: 'muted' }, s.terms)))))),
      card('Open commitment', h('div', { class: ['price', v.active_quantity ? 'hot' : 'good'], 'data-testid': 'po-qty' }, num(v.active_quantity) + ' units'), h('div', { class: 'muted' }, 'Draft value ', usd(v.active_value), ' · nothing is ever submitted to a supplier'))),
    card('Purchase orders', h('table', { class: 't', 'data-testid': 'orders' }, h('thead', null, h('tr', null, ['PO', 'Supplier', 'SKU', 'Quantity', 'Value', 'Status'].map(x => h('th', null, x)))),
      h('tbody', null, v.orders.length ? v.orders.map(o => h('tr', { 'data-po': o.id }, h('td', { class: 'mono-s' }, o.id), h('td', null, o.supplier), h('td', { class: 'mono-s' }, o.sku), h('td', null, num(o.qty)), h('td', null, usd(o.value)),
        h('td', null, tag(o.status, o.status === 'voided' ? 'gone' : 'warn')))) : h('tr', null, h('td', { class: 'muted', colspan: 6 }, 'No purchase orders'))))),
    card('Recent changes in this application', activity(recent)));
};

const BUILD = { storefront, inventory, fulfilment, marketing, procurement };

export function appView(name) {
  return async function view() {
    const holder = h('div', { 'data-app-holder': name });
    let last = null;
    const load = async () => {
      const d = await api('app', { name });
      const stamp = JSON.stringify([d.view, d.recent.map(e => e.id + e.status)]);
      if (stamp === last) return;   // unchanged: leave the DOM (and any half-typed input) alone
      last = stamp;
      mount(holder, BUILD[name](d, d.recent, load));
    };
    await load();
    holder.cleanup = poller(async () => { await load(); return true; }, 1500);
    return holder;
  };
}
