// Development gallery at #/_components: every component in every variant, to compare against design/previews/00-components.png.
import { h } from '../dom.js';
import { icon } from '../icons.js';
import { pill, chip, reversibility, checkpointTag, statusBadge, button, tabs, segmented, stateTable, emptyState, notConnected, modal, timeline, timelineNode, recoveryChip } from '../components.js';
import { s } from '../dom.js';
import { setTop } from '../shell.js';

const spec = (title, note, ...children) => h('section', { class: 'spec' }, h('h2', null, title), note ? h('p', { class: 'muted', style: 'margin:-6px 0 0;font-size:12px' }, note) : null, ...children);

function nodeSwatches() {
  const kinds = ['action', 'checkpoint', 'failed', 'irreversible', 'current', 'pending', 'reverted'];
  return h('div', { class: 'wrap' }, kinds.map(k => {
    const svg = s('svg', { width: 24, height: 24, viewBox: '-12 -12 24 24' });
    svg.appendChild(timelineNode(k, 0, 0));
    return h('span', { title: k }, svg);
  }));
}

export function gallery() {
  setTop({ title: 'Components', status: 'idle' });
  const effects = [
    { id: 'a', seq: 1, status: 'completed', reversibility: 'read-only', checkpoint: null, time: '09:41:02' },
    { id: 'b', seq: 2, status: 'completed', reversibility: 'reversible', checkpoint: 'C1', time: '09:41:09' },
    { id: 'c', seq: 3, status: 'completed', reversibility: 'reversible', checkpoint: null, time: '09:41:20' },
    { id: 'd', seq: 4, status: 'not_completed', reversibility: 'read-only', checkpoint: null, time: '09:41:34' },
    { id: 'e', seq: 5, status: 'completed', reversibility: 'reversible', checkpoint: null, time: '09:41:51' },
    { id: 'f', seq: 6, status: 'awaiting_approval', reversibility: 'irreversible', checkpoint: null, time: '' },
  ];
  const checkpoints = [{ id: 'cp1', label: 'Start', ordinal: 1, position: 2 }];
  const branches = [{ name: 'main', status: 'active' }, { name: 'fix', status: 'draft', checkpoint: 'cp1', actions: 2 }, { name: 'attempt-1', status: 'historical', checkpoint: 'cp1', actions: 2, prompt: 'Coupon rejected' }];
  const kinds = ['primary', 'secondary', 'ghost', 'danger'];
  return h('div', { class: 'gallery' },
    h('div', null, h('span', { class: 'eyebrow' }, 'Time Machine 2.0 · Design system'), h('h1', null, 'Components')),
    h('div', { class: 'spec-grid' },
      spec('Button', 'Kind × size', h('div', { class: 'wrap', style: 'width:420px' },
        ['md', 'sm'].flatMap(size => [...kinds.map(k => button('Button', { kind: k, size })), button('Button', { kind: 'secondary', size, disabled: true })]))),
      spec('Status', 'Uppercase, with a dot glyph', h('div', { class: 'wrap', style: 'flex-direction:column;align-items:flex-start' },
        [['Ok', 'ok'], ['Warn', 'warn'], ['Bad', 'bad'], ['Info', 'info'], ['Neutral', 'neutral']].map(([l, t]) => pill(l === 'Neutral' ? 'Status' : 'Status', t)))),
      spec('Timeline node', 'One shape per meaning', nodeSwatches()),
      spec('Tab', 'Underline tabs and segmented view mode', h('div', { class: 'wrap' }, tabs([{ key: 'a', label: 'Tab' }, { key: 'b', label: 'Tab' }], 'a', () => {}),
        segmented([{ key: 'live', label: 'Live browser', icon: 'radio' }, { key: 'hist', label: 'Historical state', icon: 'history' }, { key: 'cmp', label: 'Compare', icon: 'columns-2' }], 'hist', () => {}))),
      spec('Chips and badges', null, h('div', { class: 'wrap' },
        ['reversible', 'conditional', 'read-only', 'irreversible', 'selective', 'compensable'].map(reversibility), checkpointTag('C2'),
        statusBadge('running'), statusBadge('paused'), statusBadge('recovering'), statusBadge('failed'), statusBadge('idle'),
        recoveryChip('Partially restored'), recoveryChip('Confirmed restored'), recoveryChip('Not needed'), chip('cart.update', 'neutral', null, { mono: true }))),
      spec('State table', null, h('div', { style: 'width:420px' }, stateTable([{ field: 'Paper qty', before: '10', after: '100', tone: 'warn' }, { field: 'Cart total', before: '$454.65', after: '$2,672.38', tone: 'warn' }, { field: 'Coupon', before: 'OFFICE15', after: 'OFFICE15', tone: 'neutral' }]))),
      spec('States and dialogs', null, h('div', { class: 'wrap', style: 'width:420px;flex-direction:column;align-items:stretch' }, emptyState('Nothing to show yet'), notConnected('No computer is attached to this session'),
        button('Open dialog', { onClick: () => modal('Dialog', h('p', null, 'Dialogs trap Escape and return focus.'), [{ label: 'Cancel' }, { label: 'Confirm', kind: 'primary' }]) })))),
    spec('Timeline', 'Checkpoints, branches, failed, irreversible and the NOW playhead', h('div', { style: 'width:1100px;height:210px' }, timeline(checkpoints, effects, branches, 4, { selected: 'c' }))),
    h('p', { class: 'faint' }, icon('info', 12), ' Icons are inlined Lucide paths; no CDN.'));
}
