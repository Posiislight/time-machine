// Component library. Every status pairs a glyph or shape with colour so it never relies on colour alone.
import { h, s, clear, mount } from './dom.js';
import { icon } from './icons.js';

const TONES = ['ok', 'warn', 'bad', 'info', 'neutral'];
const tone = t => (t === 'muted' ? 'neutral' : TONES.includes(t) ? t : 'neutral');

export const eyebrow = text => h('span', { class: 'eyebrow' }, text);
export const kbd = text => h('span', { class: 'kbd' }, text);

/** Uppercase status pill with a dot glyph. tone: ok | warn | bad | info | muted */
export function pill(label, t = 'neutral') {
  return h('span', { class: 'pill tone-' + tone(t) }, h('span', { class: 'pill-dot' }), h('span', { class: 'pill-label' }, label));
}

/** Small rounded chip, optionally with an icon. */
export function chip(label, t = 'neutral', iconName = null, opts = {}) {
  return h('span', { class: ['chip', 'tone-' + tone(t), opts.mono && 'mono'] }, iconName ? icon(iconName, 11) : null, h('span', null, label));
}

export function checkpointTag(id) {
  return h('span', { class: 'ckpt' }, h('span', { class: 'ckpt-diamond' }), h('span', null, id));
}

const REVERSIBILITY = {
  reversible: ['ok', 'rotate-ccw', 'Reversible'], conditional: ['warn', 'triangle-alert', 'Conditional'],
  'read-only': ['neutral', 'eye', 'Read-only'], irreversible: ['bad', 'lock', 'Irreversible'],
  selective: ['info', 'rotate-ccw', 'Selective'], compensable: ['warn', 'repeat', 'Compensable'],
  'not-run': ['neutral', 'circle-minus', 'Did not run'],
  unresolved: ['warn', 'circle-help', 'Unresolved'], unobserved: ['warn', 'circle-help', 'Outcome not observed'], recovery: ['info', 'undo-2', 'Recovery step'],
};
export function reversibility(kind) {
  const [t, glyph, label] = REVERSIBILITY[String(kind || '').toLowerCase()] || ['neutral', 'circle-help', String(kind || 'Unknown')];
  return chip(label, t, glyph);
}

const STATUS = {
  running: ['ok', 'Running'], paused: ['warn', 'Paused'], recovering: ['info', 'Recovering'], 'awaiting review': ['warn', 'Awaiting review'],
  idle: ['neutral', 'Idle'], completed: ['neutral', 'Completed'], failed: ['bad', 'Failed'],
  simulated: ['warn', 'Simulated'], finished: ['neutral', 'Finished'], incomplete: ['warn', 'Incomplete'], stopped: ['neutral', 'Stopped'],
  interrupted: ['bad', 'Interrupted'], 'awaiting approval': ['warn', 'Needs approval'], 'not started': ['neutral', 'Not started'],
};
export function statusBadge(state) {
  const [t, label] = STATUS[String(state || '').toLowerCase()] || ['neutral', String(state || 'Unknown')];
  return pill(label, t);
}

const RECOVERY = {
  'confirmed restored': ['ok', 'Restored · verified'], 'reported successful': ['ok', 'Restored · reported'], 'partially restored': ['warn', 'Partially restored'],
  failed: ['bad', 'Restoration failed'], 'conflict detected': ['warn', 'Conflict detected'], uncertain: ['warn', 'Unable to verify'],
  'not needed': ['neutral', 'Not needed'],
};
export function recoveryChip(text) {
  const [t, label] = RECOVERY[String(text || '').toLowerCase()] || ['neutral', String(text || 'Not needed')];
  return chip(label, t);
}

/** Button. kind: primary | secondary | ghost | danger. size: md | sm. */
export function button(label, opts = {}) {
  const { kind = 'secondary', size = 'md', icon: glyph = null, onClick = null, disabled = false, title = null, block = false } = opts;
  const el = h('button', { type: 'button', class: ['btn', 'btn-' + kind, 'btn-' + size, block && 'btn-block'], disabled, title,
    on: onClick ? { click: onClick } : {} }, glyph ? icon(glyph, size === 'sm' ? 12 : 14) : null, label ? h('span', null, label) : null);
  return el;
}

export function iconButton(name, opts = {}) {
  const { box = 28, size = 15, outline = false, title = null, onClick = null, color = null, disabled = false } = opts;
  return h('button', { type: 'button', class: ['icon-btn', outline && 'outline'], title, 'aria-label': title || name, disabled,
    style: { width: box + 'px', height: box + 'px' }, on: onClick ? { click: onClick } : {} }, icon(name, size, color));
}

/** Underline tabs. items: [{key, label, count?}]. */
export function tabs(items, active, onChange) {
  return h('div', { class: 'tabs', role: 'tablist' }, items.map(item => h('button', { type: 'button', role: 'tab', 'aria-selected': item.key === active ? 'true' : 'false',
    class: ['tab', item.key === active && 'active'], on: { click: () => onChange(item.key) } }, item.label)));
}

/** Segmented control. items: [{key, label, icon}] */
export function segmented(items, active, onChange) {
  return h('div', { class: 'segmented', role: 'tablist' }, items.map(item => h('button', { type: 'button', role: 'tab', 'aria-selected': item.key === active ? 'true' : 'false',
    class: ['seg', item.key === active && 'active', item.key === 'hist' && item.key === active && 'seg-info'], on: { click: () => onChange(item.key) } },
  icon(item.icon, 13), h('span', null, item.label))));
}

/** Before/after rows. rows: [{field, before, after, tone}]. tone: ok | warn | bad | info | neutral */
export function stateTable(rows) {
  return h('div', { class: 'state-table' }, rows.map(row => {
    const t = tone(row.tone || 'neutral');
    return h('div', { class: 'state-row tone-' + t },
      h('span', { class: 'state-bar' }), h('span', { class: 'state-field' }, row.field),
      h('span', { class: ['state-before', t !== 'neutral' && 'struck'] }, row.before === undefined || row.before === null ? '—' : String(row.before)),
      h('span', { class: 'state-arrow' }, icon('arrow-right', 12)),
      h('span', { class: 'state-after' }, row.after === undefined || row.after === null ? '—' : String(row.after)));
  }));
}

const capital = text => text.charAt(0).toUpperCase() + text.slice(1);

/** A recorded key as a name a person can read: 'shopify:variant:1:2:burr-grinder:price' -> 'Burr grinder price'. */
export function readableKey(key) {
  const parts = String(key).split(':');
  if (parts[0] === 'shopify') {
    if (parts.length < 5) return 'Order';
    const field = parts[parts.length - 1];
    return capital(parts[parts.length - 2].replace(/[/-]/g, ' ')) + ' ' + (field === 'compare_at' ? 'compare-at price' : field);
  }
  if (parts[0] === 'store' && parts.length > 1) {
    const rest = parts.slice(parts[1] === 'cart' ? 2 : 1);
    if (rest[0] === 'item' && rest.length >= 3) return capital(rest[1].replace(/[_-]/g, ' ')) + ' ' + (rest[rest.length - 1] === 'qty' ? 'quantity' : rest[rest.length - 1]);
    return capital(rest.join(' ').replace(/[_-]/g, ' '));
  }
  return String(key);
}

const readableValue = (key, value) => (/:status$/.test(key) && typeof value === 'string' ? capital(value.toLowerCase()) : value);

/** Pairs two flat objects into stateTable rows. labels: {key: name} from the server, used before the key itself. */
export function diffRows(before, after, rowTone = 'info', order = null, labels = null) {
  const keys = [...new Set([...Object.keys(before || {}), ...Object.keys(after || {})])];
  if (order && order.length) keys.sort((a, b) => (order.indexOf(a) + 1 || 999) - (order.indexOf(b) + 1 || 999));
  return keys.map(k => {
    const a = (before || {})[k], b = (after || {})[k];
    return { field: (labels && labels[k]) || readableKey(k), before: readableValue(k, a), after: readableValue(k, b), tone: String(a) === String(b) ? 'neutral' : rowTone };
  });
}

export function section(title, right, ...children) {
  return h('section', { class: 'section' }, h('div', { class: 'section-head' }, eyebrow(title), right || null), ...children);
}

export function emptyState(text, glyph = 'info') {
  return h('div', { class: 'empty-state' }, icon(glyph, 16), h('span', null, text));
}

export function notConnected(reason) {
  return h('div', { class: 'not-connected' }, icon('plug-zap', 20),
    h('strong', null, 'Not connected'), h('span', null, reason || 'No connection available'));
}

/**
 * Modal dialog. actions: [{label, kind, onClick, disabled}]; onClick may return false to keep it open, or 'quiet' to close without opts.onClose.
 * opts: {width, head (element replacing the title row), foot (element on the left of the footer), tone ('danger'), flush (no body padding), onClose}.
 * Returns {close(quiet), el, setActions(actions)}.
 */
export function modal(title, body, actions = [], opts = {}) {
  const previous = document.activeElement;
  let closed = false;
  const close = quiet => {
    if (closed) return;
    closed = true;
    overlay.remove(); document.removeEventListener('keydown', onKey);
    if (previous && previous.focus && document.contains(previous)) previous.focus();
    if (!quiet && opts.onClose) opts.onClose();
  };
  const onKey = e => { if (e.key === 'Escape') close(); };
  const foot = h('div', { class: 'modal-foot' });
  const setActions = list => mount(foot, opts.foot ? h('div', { class: 'modal-foot-note' }, opts.foot) : null, h('span', { class: 'grow' }),
    list.map(a => button(a.label, { kind: a.kind || 'secondary', disabled: !!a.disabled, icon: a.icon || null, onClick: async () => {
      const result = await a.onClick?.();
      if (result !== false) close(result === 'quiet');
    } })));
  const dialog = h('div', { class: ['modal', opts.tone && 'modal-' + opts.tone], role: 'dialog', 'aria-modal': 'true', 'aria-label': title, style: { width: (opts.width || 520) + 'px' } },
    h('div', { class: 'modal-head' }, opts.head || h('span', { class: 'modal-title' }, title), iconButton('x', { box: 24, size: 14, title: 'Close', onClick: () => close() })),
    h('div', { class: ['modal-body', opts.flush && 'flush'] }, body),
    foot);
  setActions(actions);
  const overlay = h('div', { class: 'scrim', on: { mousedown: e => { if (e.target === overlay) close(); } } }, dialog);
  document.body.appendChild(overlay);
  document.addEventListener('keydown', onKey);
  const first = dialog.querySelector('.modal-foot button.btn-primary, .modal-foot button.btn');
  if (first) first.focus();
  return { close, el: dialog, setActions };
}

// ---- timeline ---------------------------------------------------------------------------------------------------
const X0 = 132, Y_MAIN = 92, Y_HIST = [40, 18], Y_ALT = [150, 168], TRACK_H = 168;

/** Index (0-based) of the action the agent is at now: just before the first one still waiting, else the last one. */
export function nowIndex(effects) {
  const waiting = effects.findIndex(e => ['pending', 'awaiting_approval', 'held', 'unknown'].includes(e.status));
  if (waiting === 0) return 0;
  if (waiting > 0) return waiting - 1;
  let last = effects.length - 1;
  while (last > 0 && effects[last].reversibility === 'recovery') last--;   // the recovery's own restore calls are not agent steps
  return Math.max(last, 0);
}

/**
 * What each timeline node means, by reversibility. Colour is never the only signal: every state has its own shape.
 * key -> {label (plain words), color, shape}
 */
export const UNDO_MARKS = {
  reversible: { label: 'Can be undone', color: 'var(--ok)', shape: 'filled dot' },
  'read-only': { label: 'Nothing to undo', color: 'var(--tx-3)', shape: 'small grey dot' },
  conditional: { label: 'Maybe', color: 'var(--warn)', shape: 'triangle' },
  irreversible: { label: 'Cannot be undone', color: 'var(--bad)', shape: 'square' },
  undone: { label: 'Already undone', color: 'var(--ok)', shape: 'ring with undo mark' },
  failed: { label: 'Did not complete', color: 'var(--bad)', shape: 'circle with cross' },
  'not-run': { label: 'Did not run', color: 'var(--tx-3)', shape: 'hollow grey circle' },
};

export function nodeKind(effect, index, now, reverted = []) {
  if (effect.reversibility === 'not-run') return 'not-run';
  if (effect.status === 'not_completed') return 'failed';
  if (effect.status === 'undone' || reverted.includes(effect.id)) return 'undone';
  return ['reversible', 'read-only', 'irreversible'].includes(effect.reversibility) ? effect.reversibility : 'conditional';
}

/** Index (0-based) of the last action still in effect, -1 when nothing is. Undone and failed actions are not in effect. */
export function positionIndex(effects, reverted = []) {
  for (let i = effects.length - 1; i >= 0; i--) if (!['undone', 'not_completed'].includes(effects[i].status) && effects[i].reversibility !== 'not-run' && !reverted.includes(effects[i].id)) return i;
  return -1;
}

function node(kind, x, y, extra = {}) {
  const g = s('g', { transform: `translate(${x} ${y})`, class: 'tl-node tl-' + kind });
  if (kind === 'reversible') g.appendChild(s('circle', { r: 5.5, fill: 'var(--ok)' }));
  else if (kind === 'read-only') g.appendChild(s('circle', { r: 3, fill: 'var(--tx-3)' }));
  else if (kind === 'not-run') g.appendChild(s('circle', { r: 4.5, fill: 'var(--bg-0)', stroke: 'var(--tx-3)', 'stroke-width': 1.4 }));
  else if (kind === 'conditional') g.appendChild(s('path', { d: 'M0 -7 L7 5.5 L-7 5.5 Z', fill: 'var(--warn)', stroke: 'var(--bg-0)', 'stroke-width': 1, 'stroke-linejoin': 'round' }));
  else if (kind === 'irreversible') g.appendChild(s('rect', { x: -5.5, y: -5.5, width: 11, height: 11, rx: 1.5, fill: 'var(--bad)' }));
  else if (kind === 'undone' || kind === 'reverted') g.append(s('circle', { r: 6.5, fill: 'var(--bg-0)', stroke: 'var(--ok)', 'stroke-width': 1.8 }),
    s('path', { d: 'M-2.5 0.5 L-2.5 -2.5 L0.5 -2.5 M-2.5 -2.5 C0.5 -4 3.5 -1.5 2.5 1.5', fill: 'none', stroke: 'var(--ok)', 'stroke-width': 1.3, 'stroke-linecap': 'round', 'stroke-linejoin': 'round' }));
  else if (kind === 'checkpoint') g.appendChild(s('rect', { x: -5.5, y: -5.5, width: 11, height: 11, transform: 'rotate(45)', fill: 'var(--bg-0)', stroke: 'var(--info)', 'stroke-width': 2 }));
  else if (kind === 'failed') g.append(s('circle', { r: 7, fill: 'var(--bad)' }), s('path', { d: 'M-3 -3 L3 3 M3 -3 L-3 3', stroke: '#000', 'stroke-width': 1.6, 'stroke-linecap': 'round' }));
  if (extra.selected) g.appendChild(s('circle', { r: 10, fill: 'none', stroke: '#fff', 'stroke-width': 1.5 }));
  return g;
}

export const timelineNode = node;

const label = (x, y, text, cls = '', anchor = 'start') => {
  const el = s('text', { x, y, class: 'tl-text ' + cls, 'text-anchor': anchor });
  el.textContent = text;
  return el;
};

const two = n => String(n).padStart(2, '0');
const hhmm = iso => { const d = new Date(iso); return Number.isNaN(d.getTime()) ? '' : [d.getHours(), d.getMinutes(), d.getSeconds()].map(two).join(':'); };

/** Plain words for a move: "Rewound to C1", "Rolled back #06, #09", "Rolled forward to C2", "Rolled forward #10, #11". */
export function rewindText(r) {
  const forward = r.kind === 'forward';
  if (r.checkpoint) return (forward ? 'Rolled forward to ' : 'Rewound to ') + r.checkpoint;
  const list = r.steps.slice(0, 4).map(n => '#' + two(n)).join(', ') + (r.steps.length > 4 ? ` +${r.steps.length - 4}` : '');
  return (forward ? 'Rolled forward ' : 'Selectively undid ') + list;
}

function whereText(effects, here, rewind) {
  if (!effects.length) return 'Nothing has happened yet.';
  const back = rewind ? `${rewindText(rewind)}${rewind.time ? ' at ' + hhmm(rewind.time) : ''} · ` : '';
  if (here < 0) return back + 'You are at the start: no step is in effect.';
  const e = effects[here], undone = effects.filter(x => x.status === 'undone').length;   // restore calls are not undone steps
  return back + `You are at step #${two(here + 1)}: ${e.title || e.description}` + (undone > 0 ? ` · ${undone} step${undone === 1 ? '' : 's'} not in effect (undone)` : '');
}

/** A curved arrow below the main line: back from where a rollback started to the point it went back to, or forward from
 *  just before the first step a roll forward put back to the last one. */
function rewindArc(svg, r, X, strong, depth) {
  const forward = r.kind === 'forward', at = n => (n > 0 ? X(n - 1) : 100);
  const fromX = forward ? at(Math.min(r.from, r.steps[0] - 1)) : at(r.from), toX = at(r.target);
  const top = Y_MAIN + 28, low = Y_MAIN + 34 + depth, w = strong ? 2 : 1.25;
  const colour = !strong ? 'var(--tx-3)' : forward ? 'var(--ok)' : 'var(--warn)';
  const n = r.steps.length;
  const text = `${forward ? '↷' : '↶'} ${rewindText(r)}${r.checkpoint ? ` · ${n} step${n === 1 ? '' : 's'} ${forward ? 'put back' : 'undone'}` : ''}${r.time ? ' · ' + hhmm(r.time) : ''}`;
  const g = s('g', { class: 'tl-rewind' + (strong ? ' current' : ''), role: 'img', 'aria-label': text },
    s('title', null, text),
    s('path', { d: `M ${fromX} ${top} C ${fromX} ${low} ${toX} ${low} ${toX} ${top + 6}`, fill: 'none', stroke: colour, 'stroke-width': w, 'stroke-dasharray': strong ? '' : '4 3' }),
    s('path', { d: `M ${toX - 5} ${top + 10} L ${toX} ${top + 2} L ${toX + 5} ${top + 10}`, fill: 'none', stroke: colour, 'stroke-width': w, 'stroke-linecap': 'round', 'stroke-linejoin': 'round' }));
  if (strong) g.appendChild(label(forward ? Math.max((fromX + toX) / 2, fromX + 90) : Math.max((fromX + toX) / 2, toX + 80), low + 6, text,
    (forward ? 'tl-ok' : 'tl-warn') + ' tl-sans', 'middle'));
  svg.appendChild(g);
}

/** A graph `full` pixels tall, whose drawing ends at `bottom`, in a panel with `room`: first crop the blank space, then shrink. */
export function fitHeight(room, full, bottom) {
  const view = Math.round(Math.max(bottom, Math.min(full, room)));
  return { view, scale: Math.max(0.4, Math.min(1, room / view)) };
}

/**
 * Timeline of every action with checkpoints, branches and a NOW playhead (built with createElementNS).
 * checkpoints: [{id,label,ordinal,position}], effects: [{id,seq,status,reversibility,checkpoint,time}], branches: [{name,status,checkpoint,actions,prompt}]
 */
export function timeline(checkpoints, effects, branches, now, opts = {}) {
  const { selected = null, onSelect = null, onCheckpoint = null, onBranch = null, compact = false, reverted = [] } = opts;
  const at = now === null || now === undefined ? nowIndex(effects) : now;
  let zoom = 1, drawn = null;   // drawn: the graph's natural size, and how far down it is used
  const track = h('div', { class: 'tl-track' });
  const tip = h('div', { class: 'tl-tip', role: 'tooltip', hidden: true });
  const where = h('div', { class: 'tl-where' });
  const zoomLabel = h('span', { class: 'tl-zoom' }, '1×');
  const fit = () => {
    if (!drawn || !track.offsetHeight) return;   // not on the page yet: the observer below calls again
    const { svg, width, full, bottom } = drawn;
    let room = track.offsetHeight, size = fitHeight(room, full, bottom);
    if (width * size.scale > track.clientWidth) size = fitHeight(room - 16, full, bottom);   // leave space for the sideways scrollbar
    svg.setAttribute('viewBox', `0 0 ${width} ${size.view}`);
    svg.setAttribute('width', Math.floor(width * size.scale));
    svg.setAttribute('height', Math.floor(size.view * size.scale));
  };
  if (typeof ResizeObserver === 'function') new ResizeObserver(fit).observe(track);
  const render = () => {
    const step = (compact ? 52 : 74) * zoom;
    const X = i => X0 + i * step;
    const marks = new Map(checkpoints.map(c => [Math.max(c.position - 1, 0), c]));
    const others = (branches || []).filter(b => b.name !== 'main');
    const lanes = { hist: 0, alt: 0 };
    const width = Math.max(X(effects.length) + 160, 600);
    const svg = s('svg', { width, height: TRACK_H, viewBox: `0 0 ${width} ${TRACK_H}`, class: 'tl-svg', role: 'img', 'aria-label': 'Action timeline' });
    for (let i = 0; i <= effects.length; i++) svg.appendChild(s('line', { x1: X(i) - step / 2, x2: X(i) - step / 2, y1: 0, y2: 168, stroke: '#141414' }));
    effects.forEach((e, i) => { if (i % 3 === 0 && /^\d\d:\d\d:\d\d$/.test(e.time || '')) svg.appendChild(label(X(i) - 50, 14, e.time, 'tl-faint')); });
    svg.appendChild(s('g', { class: 'tl-label', transform: `translate(12 ${Y_MAIN - 9})` }, icon('git-branch', 12, 'var(--info)')));
    svg.appendChild(label(30, Y_MAIN + 4, 'main', 'tl-strong'));
    // branches fork from their checkpoint: historical ones above the main line, drafts below it
    others.forEach(b => {
      const cp = checkpoints.find(c => c.id === b.checkpoint);
      const fork = cp ? Math.max(cp.position - 1, 0) : 0;
      const historical = b.status === 'historical';
      const y = historical ? Y_HIST[Math.min(lanes.hist++, 1)] : Y_ALT[Math.min(lanes.alt++, 1)];
      const owned = Math.max(b.actions - (cp ? cp.position : 0), 0);
      const end = X(fork + Math.max(3, owned));
      const stroke = historical ? 'var(--branch-hist)' : b.status === 'active' || b.status === 'live' ? 'var(--info)' : 'var(--tx-2)';
      svg.appendChild(s('path', { d: `M ${X(fork)} ${Y_MAIN} C ${X(fork) + 30} ${Y_MAIN} ${X(fork) + 20} ${y} ${X(fork) + 50} ${y} L ${end} ${y}`, fill: 'none', stroke,
        'stroke-width': historical ? 2 : 1.5, 'stroke-dasharray': historical ? '' : '4 3' }));
      svg.appendChild(s('g', { class: 'tl-label', transform: `translate(12 ${y - 9})` }, icon('git-branch', 12, historical ? 'var(--tx-3)' : 'var(--tx-2)')));
      svg.appendChild(label(30, y + 4, b.name, historical ? 'tl-faint' : 'tl-muted'));
      if (historical) {
        [1.2, 2.1, 3].forEach((o, k) => svg.appendChild(s('circle', { cx: X(fork + o), cy: y, r: 4, fill: k === 2 ? 'var(--bad-line)' : 'var(--branch-hist)' })));
        svg.appendChild(label(X(fork + 3) + 10, y + 4, compact || !b.prompt ? 'abandoned' : b.prompt.replace(/\.$/, '').slice(0, 40), 'tl-faint tl-sans'));
      } else {
        const pillX = end + 8, text = compact ? 'continue' : 'continue with new instructions';
        const g = s('g', { class: 'tl-pill', transform: `translate(${pillX} ${y - 10})`, style: onBranch ? 'cursor:pointer' : '' },
          s('rect', { width: compact ? 74 : 178, height: 20, rx: 4, fill: 'var(--bg-2)', stroke: 'var(--line-2)' }), label(10, 14, '+ ' + text, 'tl-muted tl-sans'));
        if (onBranch) g.addEventListener('click', () => onBranch(b));
        svg.appendChild(g);
      }
    });
    // main line: solid up to where the world is now, dashed and shaded after it (those steps are not in effect)
    const here = opts.position === undefined || opts.position === null ? positionIndex(effects, reverted) : opts.position - 1;
    const hereX = X(here), endX = X(Math.max(effects.length - 1, 0)) + 20;
    const rewinds = (opts.rewinds || []).filter(r => r.from <= effects.length && r.steps.every(n => n <= effects.length));
    const rewound = rewinds.find(r => r.latest && r.current) || null;   // the rollback or roll forward that put the world where it is now
    if (here < effects.length - 1) {
      const from = hereX + step / 2;
      svg.appendChild(s('rect', { x: from, y: 0, width: Math.max(width - from, 0), height: 168, fill: 'rgba(0,0,0,.38)', class: 'tl-shade' }));
      if (!rewound) svg.appendChild(label(from + 8, 160, 'after this point: not in effect', 'tl-faint tl-sans'));
    }
    rewinds.forEach((r, k) => rewindArc(svg, r, X, r === rewound, r === rewound ? 10 : Math.min(k, 3) * 3));
    if (here >= 0) svg.appendChild(s('path', { d: `M 100 ${Y_MAIN} L ${hereX} ${Y_MAIN}`, stroke: 'var(--info)', 'stroke-width': 2, fill: 'none' }));
    svg.appendChild(s('path', { d: `M ${Math.max(hereX, 100)} ${Y_MAIN} L ${Math.max(endX, hereX)} ${Y_MAIN}`, stroke: 'var(--line-2)', 'stroke-width': 2, 'stroke-dasharray': '3 3', fill: 'none' }));
    effects.forEach((e, i) => {
      const cp = marks.get(i);
      if (!e.checkpoint || !cp) return;
      const flag = s('g', { class: 'tl-flag', style: onCheckpoint ? 'cursor:pointer' : '' }, s('line', { x1: X(i) - 6, x2: X(i) - 6, y1: Y_MAIN - 46, y2: Y_MAIN - 30, stroke: 'var(--info)' }), label(X(i) - 2, Y_MAIN - 34, 'C' + cp.ordinal, 'tl-info'),
        node('checkpoint', X(i), Y_MAIN - 18));
      if (onCheckpoint) flag.addEventListener('click', () => onCheckpoint(cp));
      svg.appendChild(flag);
    });
    effects.forEach((e, i) => {
      const kind = nodeKind(e, i, at, reverted), mark = UNDO_MARKS[kind];
      const text = `#${String(i + 1).padStart(2, '0')} · ${e.title || e.description || e.tool} — ${mark.label}`;
      const g = s('g', { class: ['tl-hit', i > here && 'tl-after'].filter(Boolean).join(' '), style: 'cursor:pointer', tabindex: 0, role: 'button', 'aria-label': `Action ${i + 1}: ${text}` });
      g.append(s('circle', { cx: X(i), cy: Y_MAIN, r: 13, fill: 'transparent' }), node(kind, X(i), Y_MAIN, { selected: selected === e.id }));
      svg.append(g, label(X(i) - 8, Y_MAIN + 22, String(i + 1).padStart(2, '0'), selected === e.id ? 'tl-strong' : 'tl-faint'));
      const show = () => { const box = g.getBoundingClientRect(), host = el.getBoundingClientRect(); tip.textContent = text; tip.hidden = false;
        tip.style.left = Math.max(4, Math.min(box.left - host.left - 10, host.width - tip.offsetWidth - 4)) + 'px'; tip.style.top = (box.top - host.top - 30) + 'px'; };
      g.addEventListener('mouseenter', show); g.addEventListener('focus', show);
      g.addEventListener('mouseleave', () => { tip.hidden = true; }); g.addEventListener('blur', () => { tip.hidden = true; });
      if (onSelect) {
        g.addEventListener('click', () => onSelect(e));
        g.addEventListener('keydown', ev => { if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); onSelect(e); } });
      }
    });
    if (effects.length) {
      const pill = (x, y, w, text, fill) => { svg.appendChild(s('rect', { x: x - w / 2, y, width: w, height: 16, rx: 3, fill })); svg.appendChild(label(x, y + 12, text, 'tl-inv', 'middle')); };
      if (at === here) {
        svg.appendChild(s('rect', { x: hereX - 1.5, y: 20, width: 3, height: 148, fill: 'var(--info)' }));
        pill(hereX, 18, 124, 'NOW · you are here', 'var(--info)');
      } else if (rewound && rewound.kind !== 'forward' && rewound.from - 1 === at) {
        const fromX = X(rewound.from - 1);
        svg.appendChild(s('rect', { x: fromX - 1, y: 20, width: 2, height: 148, fill: '#fff', opacity: .3 }));   // the arc below starts here
        svg.appendChild(s('rect', { x: hereX - 1.5, y: 20, width: 3, height: 148, fill: 'var(--info)' }));
        pill(hereX, 18, 96, 'YOU ARE HERE', 'var(--info)');
      } else {
        svg.appendChild(s('rect', { x: X(at) - 1, y: 20, width: 2, height: 148, fill: '#fff', opacity: .55 }));
        pill(X(at), 36, 36, 'NOW', '#fff');
        svg.appendChild(s('rect', { x: hereX - 1.5, y: 20, width: 3, height: 148, fill: 'var(--info)' }));
        pill(hereX, 18, 96, 'YOU ARE HERE', 'var(--info)');
      }
      if (rewound) {   // where the rollback went back to, or where the roll forward reached
        const landX = rewound.target > 0 ? X(rewound.target - 1) : 100, forward = rewound.kind === 'forward';
        const colour = forward ? 'var(--ok)' : 'var(--warn)';
        const text = forward ? (rewound.checkpoint ? `↷ FORWARD TO ${rewound.checkpoint}` : '↷ ROLLED FORWARD TO HERE')
          : (rewound.checkpoint ? `↶ REWOUND TO ${rewound.checkpoint}` : `↶ UNDID ${rewound.steps.slice(0, 4).map(n => '#' + two(n)).join(', ')}${rewound.steps.length > 4 ? ` +${rewound.steps.length - 4}` : ''}`);
        // a selective undo removes single steps, it does not move the world back to a point: mark the first step it removed
        const markX = !forward && !rewound.checkpoint ? X(rewound.steps[0] - 1) : landX;
        svg.appendChild(s('rect', { x: markX - 1, y: 38, width: 2, height: 48, fill: colour }));
        pill(Math.max(markX, 82), 36, forward && !rewound.checkpoint ? 156 : Math.max(140, text.length * 7 + 20), text, colour);
      }
    } else svg.appendChild(label(X0, Y_MAIN, 'Nothing has happened yet', 'tl-faint tl-sans'));
    where.textContent = whereText(effects, here, rewound);
    where.classList.toggle('rewound', !!rewound && rewound.kind !== 'forward');
    where.classList.toggle('forwarded', !!rewound && rewound.kind === 'forward');
    if (lanes.alt > 1) { svg.setAttribute('height', 184); svg.setAttribute('viewBox', `0 0 ${width} 184`); }
    clear(track).appendChild(svg);
    drawn = { svg, width, full: Number(svg.getAttribute('height')), bottom: lanes.alt ? Number(svg.getAttribute('height')) : Y_MAIN + (rewinds.length ? 50 : 30) };
    fit();
    zoomLabel.textContent = (Math.round(zoom * 10) / 10) + '×';
  };
  const setZoom = value => { zoom = Math.min(2, Math.max(0.5, value)); render(); };
  const legend = [h('span', { class: 'tl-key' }, h('span', { class: 'tl-line', style: { background: 'var(--info)' } }), h('span', { class: 'mono' }, 'main'), h('span', { class: 'faint' }, 'active')),
    ...(branches || []).filter(b => b.name !== 'main').map(b => h('span', { class: 'tl-key' },
      h('span', { class: ['tl-line', b.status !== 'historical' && 'dashed'], style: b.status === 'historical' ? { background: 'var(--branch-hist)' } : {} }),
      h('span', { class: 'mono muted' }, b.name), h('span', { class: 'faint' }, b.status === 'live' ? 'active' : b.status)))];
  const mini = kind => s('svg', { width: 16, height: 16, viewBox: '-8 -8 16 16', 'aria-hidden': 'true' }, node(kind, 0, 0));
  const states = compact ? null : h('div', { class: 'tl-states', 'aria-label': 'What the markers mean' },
    ...['reversible', 'read-only', 'conditional', 'irreversible', 'undone'].map(k => h('span', { class: 'tl-key' }, mini(k), UNDO_MARKS[k].label)),
    h('span', { class: 'tl-sep' }), h('span', { class: 'tl-key' }, mini('checkpoint'), 'Checkpoint'), h('span', { class: 'tl-key' }, mini('failed'), 'Did not complete'));
  const el = h('div', { class: 'timeline' },
    h('div', { class: 'tl-head' }, h('div', { class: 'tl-title' }, h('strong', null, 'Timeline'), h('div', { class: 'tl-legend' }, legend)),
      h('div', { class: 'tl-tools' },
        iconButton('zoom-out', { box: 24, size: 13, title: 'Zoom out', onClick: () => setZoom(zoom - 0.25) }), zoomLabel,
        iconButton('zoom-in', { box: 24, size: 13, title: 'Zoom in', onClick: () => setZoom(zoom + 0.25) }),
        iconButton('scan', { box: 24, size: 13, title: 'Reset zoom', onClick: () => setZoom(1) }))),
    states, track, where, tip);
  render();
  el.rerender = render;
  return el;
}
