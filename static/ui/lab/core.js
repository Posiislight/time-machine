// Shared helpers for the Flash Sale Lab: API calls, formatting, chips, selection and polling.
import { h } from '../dom.js';
import { icon } from '../icons.js';
import { get, post } from '../api.js';
import { chip, pill } from '../components.js';

export const api = (name, params) => get('/api/fs/' + name, params);
export const act = (name, body) => post('/api/fs/' + name, body || {});

export const APPS = {
  storefront: { title: 'Storefront Admin', color: '#0f766e', icon: 'store', blurb: 'Catalogue, promotions, publication' },
  inventory: { title: 'Inventory Management', color: '#b45309', icon: 'warehouse', blurb: 'Warehouses, stock, reservations' },
  fulfilment: { title: 'Fulfilment Management', color: '#1d4ed8', icon: 'truck', blurb: 'Delivery methods, fees, carriers' },
  marketing: { title: 'Marketing Management', color: '#7e22ce', icon: 'megaphone', blurb: 'Segments, campaigns, jobs' },
  procurement: { title: 'Procurement Management', color: '#c2410c', icon: 'receipt', blurb: 'Suppliers and purchase orders' },
  timemachine: { title: 'Time Machine', color: '#7dd3fc', icon: 'history', blurb: '' },
};

export const usd = n => (n === null || n === undefined ? '—' : '$' + Number(n).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 }));
export const usd0 = n => (n === null || n === undefined ? '—' : '$' + Number(n).toLocaleString('en-US', { maximumFractionDigits: 0 }));
export const num = n => (n === null || n === undefined ? '—' : Number(n).toLocaleString('en-US'));
export const pad = n => String(n).padStart(2, '0');

const store = window.sessionStorage;
export const pick = {
  get checkpoint() { return store.getItem('lab.checkpoint') || ''; }, set checkpoint(v) { store.setItem('lab.checkpoint', v || ''); },
  get event() { return store.getItem('lab.event') || ''; }, set event(v) { store.setItem('lab.event', v || ''); },
};
export const presenting = () => window.localStorage.getItem('lab.present') === '1';
export const setPresenting = on => window.localStorage.setItem('lab.present', on ? '1' : '0');

export function nav(view, query) {
  const q = query ? '?' + new URLSearchParams(query).toString() : '';
  location.hash = '#/lab/' + view + q;
}

export const dot = app => h('span', { class: 'appdot', style: { background: (APPS[app] || APPS.timemachine).color }, title: (APPS[app] || {}).title || app });

export function appChip(app) {
  const a = APPS[app] || APPS.timemachine;
  return h('span', { class: 'chip tone-neutral' }, h('span', { class: 'appdot', style: { background: a.color, margin: 0, width: '7px', height: '7px' } }), a.title.split(' ')[0]);
}

const EVENT_STATUS = {
  committed: ['neutral', 'Committed'], undone: ['ok', 'Reversed'], compensated: ['info', 'Compensated'], retained: ['warn', 'Retained'],
  completed: ['neutral', 'Done'], failed: ['bad', 'Failed'],
};
export function eventStatus(status) {
  const [t, label] = EVENT_STATUS[status] || ['neutral', status];
  return chip(label, t, status === 'undone' ? 'rotate-ccw' : status === 'compensated' ? 'repeat' : status === 'retained' ? 'lock' : 'check');
}

const REV = {
  reversible: ['ok', 'rotate-ccw', 'Reversible'], conditional: ['warn', 'triangle-alert', 'Reversible if no conflict'], compensable: ['info', 'repeat', 'Compensable'],
  irreversible: ['bad', 'lock', 'Irreversible'], independent: ['ok', 'user', 'Independent change'], 'read-only': ['neutral', 'eye', 'Read only'], 'n/a': ['neutral', 'repeat', 'Compensating'],
};
export function revChip(kind) {
  const [t, glyph, label] = REV[kind] || ['neutral', 'circle-help', kind || 'Unknown'];
  return chip(label, t, glyph);
}

const STEP = {
  pending: ['neutral', 'circle-dashed', 'Pending'], running: ['info', 'loader-circle', 'Running'], completed: ['ok', 'circle-check', 'Completed'],
  failed: ['bad', 'circle-x', 'Failed'], conflict: ['warn', 'triangle-alert', 'Conflict detected'], compensated: ['info', 'repeat', 'Compensated'],
  retained: ['warn', 'lock', 'Retained · irreversible'],
};
export function stepChip(status) {
  const [t, glyph, label] = STEP[status] || ['neutral', 'circle-help', status];
  return chip(label, t, glyph);
}

export const actorChip = actor => chip(actor.name, actor.type === 'human' ? 'ok' : actor.type === 'agent' ? 'info' : 'neutral', actor.type === 'human' ? 'user' : actor.type === 'agent' ? 'sparkles' : 'history');

export function kpi(label, value, sub, tone, markIcon) {
  return h('div', { class: ['kpi', tone] }, h('span', { class: 'k' }, label), h('span', { class: 'v' }, value), sub ? h('span', { class: 's' }, sub) : null,
    markIcon ? h('span', { class: 'mark' }, icon(markIcon, 14, tone === 'bad' ? 'var(--bad)' : tone === 'ok' ? 'var(--ok)' : 'var(--tx-2)')) : null);
}

export const panel = (title, ...kids) => h('section', { class: 'panel' }, title ? h('h3', null, title) : null, ...kids);

export function healthPill(health, failing) {
  if (health === 'restored') return pill('Restored to checkpoint', 'ok');
  if (health === 'idle') return pill('Awaiting execution', 'neutral');
  return health === 'healthy' ? pill('Matches the instruction', 'ok') : pill((health === 'critical' ? 'Critical' : 'Degraded') + ' · ' + failing + ' deviations', health === 'critical' ? 'bad' : 'warn');
}

/** Re-run load()+render() every ms while keep() says so. Returns a stop function. */
export function poller(fn, ms) {
  let stopped = false;
  let timer = null;
  const tick = async () => {
    if (stopped) return;
    try { const again = await fn(); if (again === false) return; } catch (_) { /* transient: try again */ }
    if (!stopped) timer = setTimeout(tick, ms);
  };
  timer = setTimeout(tick, ms);
  return () => { stopped = true; clearTimeout(timer); };
}

export function errorNote(el, error) {
  el.textContent = error && error.message ? error.message : String(error);
}
