// Workspace panel sizes: drag handles between the parts, retract/extend, and an "expand live view" toggle. Saved in this browser.
import { h, mount } from './dom.js';
import { icon } from './icons.js';

const KEY = 'tm-layout';
const RETRACT = 60;   // dragging this far below the minimum retracts the panel
const STEP = 16;      // one arrow key press
const MAIN_WIDTH = 420, STAGE_HEIGHT = 220, LIVE_HEIGHT = 140;   // what the live view always keeps

// grow: which pointer direction makes the panel larger. close: the chevron that retracts it (null: cannot be retracted).
const PANELS = {
  hist: { label: 'Execution history', axis: 'x', grow: 1, min: 260, max: 520, close: 'chevron-left', open: 'chevron-right' },
  insp: { label: 'Inspector', axis: 'x', grow: -1, min: 300, max: 640, close: 'chevron-right', open: 'chevron-left' },
  tl: { label: 'Timeline', axis: 'y', grow: -1, min: 150, max: 2000, close: 'chevron-down', open: 'chevron-up' },
  chat: { label: 'Agent activity', axis: 'y', grow: -1, min: 96, max: 2000, close: null, open: null },
};
const RETRACTABLE = Object.keys(PANELS).filter(k => PANELS[k].close);

/** What a panel dragged to `raw` pixels becomes, when the window has `room` pixels for it. */
export function resolveSize(key, raw, room) {
  const p = PANELS[key];
  if (p.close && raw < p.min - RETRACT) return { size: null, collapsed: true };
  return { size: Math.round(Math.max(p.min, Math.min(raw, p.max, room))), collapsed: false };
}

function load() {
  let saved = {};
  try { saved = JSON.parse(localStorage.getItem(KEY)) || {}; } catch (_) { /* private mode or damaged value */ }
  return Object.fromEntries(Object.keys(PANELS).map(k => [k, { size: Number(saved[k] && saved[k].size) || null, collapsed: !!(saved[k] && saved[k].collapsed && PANELS[k].close) }]));
}

/** elements: key -> () => the panel element, or null while it does not exist. Returns the handles to place next to them. */
export function panelLayout(elements, { onChange = () => {} } = {}) {
  const state = load();
  let beforeFocus = null;
  const handles = {};
  const save = () => { try { localStorage.setItem(KEY, JSON.stringify(state)); } catch (_) { /* private mode */ } };
  const measure = (key, el = elements[key]()) => el ? el.getBoundingClientRect()[PANELS[key].axis === 'x' ? 'width' : 'height'] : 0;

  function room(key) {
    if (key === 'hist') return window.innerWidth - measure('insp') - MAIN_WIDTH;
    if (key === 'insp') return window.innerWidth - measure('hist') - MAIN_WIDTH;
    if (key === 'tl') return window.innerHeight - 92 - STAGE_HEIGHT;   // 92: top bar and toolbar
    const stage = elements.chat() && elements.chat().parentElement;
    return stage && stage.clientHeight ? stage.clientHeight - LIVE_HEIGHT : PANELS.chat.max;
  }

  function apply() {
    for (const key of Object.keys(PANELS)) {
      const p = PANELS[key], el = elements[key](), handle = handles[key], { size, collapsed } = state[key];
      handle.hidden = !el;
      if (!el) continue;
      const prop = p.axis === 'x' ? 'width' : 'height';
      el.style.display = collapsed ? 'none' : '';
      el.style[prop] = size ? resolveSize(key, Math.max(size, p.min), room(key)).size + 'px' : '';
      el.classList.toggle('sized', !!size);
      handle.classList.toggle('collapsed', collapsed);
      handle.title = collapsed ? 'Show ' + p.label.toLowerCase() : 'Drag to resize · double-click to reset';
      if (p.close) mount(handle.firstChild, icon(collapsed ? p.open : p.close, 12));
      if (p.close) handle.firstChild.setAttribute('aria-label', (collapsed ? 'Show ' : 'Hide ') + p.label.toLowerCase());
    }
  }

  function set(key, next) {
    state[key] = next.collapsed ? { size: state[key].size, collapsed: true } : next;
    apply(); save(); onChange();
  }
  const toggle = key => set(key, { size: state[key].size, collapsed: !state[key].collapsed });
  const drag = (key, raw) => set(key, resolveSize(key, raw, room(key)));

  function makeHandle(key) {
    const p = PANELS[key];
    let start = null;
    const at = e => p.axis === 'x' ? e.clientX : e.clientY;
    const end = () => { start = null; document.body.classList.remove('resizing-x', 'resizing-y'); };
    const button = p.close ? h('button', { type: 'button', class: 'split-btn', on: { click: () => toggle(key) } }) : null;
    return h('div', { class: ['split', 'split-' + p.axis, 'split-' + key], role: 'separator', tabindex: '0', 'aria-label': 'Resize ' + p.label.toLowerCase(),
      'aria-orientation': p.axis === 'x' ? 'vertical' : 'horizontal',
      on: {
        pointerdown: e => {
          if (e.button !== 0 || (button && button.contains(e.target))) return;
          e.preventDefault();
          e.currentTarget.setPointerCapture(e.pointerId);
          start = { at: at(e), size: state[key].collapsed ? 0 : measure(key), moved: false };
          document.body.classList.add('resizing-' + p.axis);
        },
        pointermove: e => {
          if (!start) return;
          const delta = (at(e) - start.at) * p.grow;
          if (!start.moved && Math.abs(delta) < 3) return;
          start.moved = true;
          drag(key, start.size + delta);
        },
        pointerup: () => { if (start && !start.moved && state[key].collapsed) toggle(key); end(); },
        pointercancel: end,
        dblclick: e => { if (!button || !button.contains(e.target)) set(key, { size: null, collapsed: false }); },
        keydown: e => {
          if (e.target !== e.currentTarget) return;   // the chevron button handles its own keys
          const keys = p.axis === 'x' ? { ArrowRight: 1, ArrowLeft: -1 } : { ArrowDown: 1, ArrowUp: -1 };
          if (keys[e.key]) { e.preventDefault(); drag(key, (state[key].collapsed ? 0 : measure(key)) + keys[e.key] * p.grow * STEP); }
          else if (p.close && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); toggle(key); }
        },
      } }, button, h('span', { class: 'split-label' }, p.label));
  }
  Object.keys(PANELS).forEach(k => { handles[k] = makeHandle(k); });

  const focused = () => RETRACTABLE.every(k => state[k].collapsed || !elements[k]());
  function toggleFocus() {
    const restore = focused();
    if (!restore) beforeFocus = Object.fromEntries(RETRACTABLE.map(k => [k, state[k].collapsed]));
    for (const k of RETRACTABLE) state[k].collapsed = restore ? !!(beforeFocus && beforeFocus[k]) : true;
    if (restore && focused()) for (const k of RETRACTABLE) state[k].collapsed = false;
    apply(); save(); onChange();
  }

  window.addEventListener('resize', apply);
  return { handles, apply, focused, toggleFocus, expand: key => { if (state[key].collapsed) toggle(key); }, destroy: () => window.removeEventListener('resize', apply) };
}
