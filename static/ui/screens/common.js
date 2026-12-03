// Pieces shared by the rewind, recovery and branch screens.
import { h, mount } from '../dom.js';
import { icon } from '../icons.js';
import { chip, reversibility, checkpointTag, emptyState, iconButton } from '../components.js';

export const pad = n => String(n).padStart(2, '0');
export const show = v => (v === undefined || v === null || v === '' ? '—' : String(v));

export function duration(total) {
  const n = Number(total) || 0;
  if (n >= 60) return Math.floor(n / 60) + 'm ' + pad(Math.round(n % 60)) + 's';
  return (Math.round(n * 10) / 10) + ' s';
}

export function clock(iso) {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? '' : [d.getHours(), d.getMinutes(), d.getSeconds()].map(pad).join(':');
}

/** Pluralises a count: plural(3, 'action') -> '3 actions'. */
export const plural = (n, word, many = word + 's') => n + ' ' + (n === 1 ? word : many);

/** Accessible on/off switch. */
export function toggle(label, on, onChange) {
  let value = on;
  const el = h('button', { type: 'button', role: 'switch', 'aria-checked': String(value), class: ['switch', value && 'on'], title: label, on: { click: () => {
    value = !value; el.setAttribute('aria-checked', String(value)); el.classList.toggle('on', value); onChange(value);
  } } }, h('span', { class: 'knob' }));
  return el;
}

/** Square checkbox that is a real button (keyboard and screen reader friendly); it keeps its own state. */
export function checkbox(checked, label, onChange, opts = {}) {
  let on = !!checked;
  const el = h('button', { type: 'button', role: 'checkbox', 'aria-label': label, disabled: !!opts.disabled, class: 'cbx' });
  const paint = () => { el.classList.toggle('on', on); el.setAttribute('aria-checked', String(on)); el.replaceChildren(...(on ? [icon('check', 11)] : [])); };
  el.addEventListener('click', e => { e.stopPropagation(); on = !on; paint(); onChange(on); });
  paint();
  return el;
}

export function callout(tone, title, text, glyph = 'info') {
  return h('div', { class: 'callout tone-' + tone }, icon(glyph, 15), h('div', { class: 'callout-text' }, h('strong', null, title), text ? h('span', null, text) : null));
}

export function statTile(value, label, tone = null) {
  return h('div', { class: ['stat', tone && 'tone-' + tone] }, h('strong', null, String(value)), h('span', null, label));
}

export function rowGlyph(effect, tag) {
  if (tag && tag.glyph) return [tag.glyph, tag.color];
  if (effect.status === 'undone') return ['undo-2', 'var(--tx-3)'];
  if (effect.status === 'not_completed') return ['circle-x', 'var(--bad)'];
  if (['awaiting_approval', 'held'].includes(effect.status)) return ['octagon-pause', 'var(--warn)'];
  if (effect.status === 'pending') return ['loader-circle', 'var(--info)'];
  if (effect.status === 'unknown') return ['circle-dashed', 'var(--tx-3)'];
  if (effect.flagged) return ['circle-alert', 'var(--warn)'];
  return ['circle-check', 'var(--tx-2)'];
}

/**
 * Execution-history column used by the selective and recovery screens.
 * opts: {title, effects, checked:Set|null, onToggle, tags:{effectId:{label,tone,glyph,color}}, selected, onSelect, foot, head}
 */
export function historyColumn(opts) {
  const { title, effects, checked = null, onToggle = null, tags = {}, selected = null, onSelect = null, foot = null } = opts;
  const rows = effects.map((e, i) => {
    const tag = tags[e.id];
    const [glyph, color] = rowGlyph(e, tag);
    const dim = e.status === 'undone' || (tag && tag.dim);
    const on = checked && checked.has(e.id);
    return h('button', { type: 'button', role: 'listitem', 'data-effect': e.id, class: ['act-row', selected === e.id && 'sel', dim && 'dim'],
      on: { click: () => { if (onToggle) onToggle(e.id); else if (onSelect) onSelect(e.id); } } },
    checked ? h('span', { class: ['act-check', on && 'on'] }, on ? icon('check', 11) : null) : null,
    h('span', { class: 'act-ico' }, icon(glyph, 15, color)),
    h('span', { class: 'act-main' },
      h('span', { class: 'act-line' }, h('span', { class: 'act-title', title: e.description }, e.title || e.description), h('span', { class: 'act-time' }, e.time === 'queued' || !e.time ? (['awaiting_approval', 'held', 'pending', 'unknown'].includes(e.status) ? 'queued' : '') : e.time)),
      h('span', { class: 'act-meta' }, h('span', null, '#' + pad(i + 1)), h('span', { class: 'tool' }, e.tool), reversibility(e.reversibility),
        e.checkpoint ? checkpointTag(e.checkpoint) : null, tag ? chip(tag.label, tag.tone || 'neutral', tag.icon || null) : null)));
  });
  const list = h('div', { class: 'hist-list', role: 'list' }, rows.length ? rows : emptyState('The agent has not done anything yet.'));
  return h('aside', { class: 'hist', 'aria-label': title }, h('div', { class: 'hist-head' }, h('div', { class: 't' }, title, h('span', null, String(effects.length)))), list,
    foot ? h('div', { class: 'hist-foot' }, foot) : null);
}

/** Browser-like frame around a live screenshot, or the "not connected" state. */
export function liveFrame(frame, urlText = 'live view') {
  if (!frame) return h('div', { class: 'not-connected' }, icon('loader-circle', 18), h('span', null, 'Connecting…'));
  if (!frame.connected) {
    return h('div', { class: 'not-connected' }, icon('plug-zap', 20), h('strong', null, 'Not connected'), h('span', null, frame.reason || 'No connection available'));
  }
  return h('div', { class: 'browser' }, h('div', { class: 'chrome' }, h('div', { class: 'url' }, icon('lock', 12), h('span', null, urlText), h('span', { class: 'grow' }), chip('live', 'ok', 'radio'))),
    h('div', { class: 'viewport dark' }, h('img', { alt: 'Live view of the agent computer', src: 'data:' + frame.mime + ';base64,' + frame.image })));
}

export { mount, iconButton };
