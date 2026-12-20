// Screen 01: main agent workspace (history, live/historical/compare view, chat, timeline) with the inspector panel (screen 02).
import { h, mount, clear } from '../dom.js';
import { icon } from '../icons.js';
import { get, post } from '../api.js';
import { setTop } from '../shell.js';
import { go, setQuery } from '../router.js';
import { chip, reversibility, checkpointTag, button, iconButton, segmented, kbd, emptyState, notConnected, timeline, nowIndex, diffRows, rewindText } from '../components.js';
import { inspector } from './inspector.js';
import { rewindOffer } from '../rewind.js';
import { panelLayout } from '../splitter.js';

const pad = n => String(n).padStart(2, '0');
const clip = (text, n) => { const s = String(text || '').replace(/\s+/g, ' ').trim(); return s.length > n ? s.slice(0, n - 1) + '…' : s; };

/** Plain words for a computer action: {action:'left_click', coordinate:[x,y]} -> 'click at (812, 440)'. */
function describeAction(a) {
  if (!a) return 'take one step';
  const at = Array.isArray(a.coordinate) ? ` at (${a.coordinate.join(', ')})` : '';
  switch (a.action) {
    case 'left_click': return 'click' + (a.label ? ` “${clip(a.label, 40)}”` : at);
    case 'double_click': return 'double-click' + at;
    case 'type': return `type “${clip(a.text, 60)}”`;
    case 'key': return `press ${a.text}`;
    case 'scroll': return 'scroll ' + (a.scroll_direction || '');
    case 'navigate': return 'open ' + (a.url || 'a page');
    default: return a.action || 'take one step';
  }
}
const MODES = [{ key: 'live', label: 'Live browser', icon: 'radio' }, { key: 'hist', label: 'Historical state', icon: 'history' }, { key: 'cmp', label: 'Compare', icon: 'columns-2' }];

function statusGlyph(effect) {
  if (effect.status === 'not_completed') return ['circle-x', 'var(--bad)'];
  if (effect.status === 'awaiting_approval' || effect.status === 'held') return ['octagon-pause', 'var(--warn)'];
  if (effect.status === 'pending') return ['loader-circle', 'var(--info)'];
  if (effect.status === 'unknown') return ['circle-dashed', 'var(--tx-3)'];
  if (effect.flagged) return ['circle-alert', 'var(--warn)'];
  return ['circle-check', 'var(--tx-2)'];
}

const queued = e => !e.time && ['awaiting_approval', 'held', 'pending', 'unknown'].includes(e.status);

/** The agent's held step, from the auto-run status (new servers say state 'awaiting_approval'; older ones only send a suggestion). */
function suggestionFrom(auto) {
  if (!auto || auto.running) return null;
  const sug = auto.suggestion;
  if (!sug || !sug.action) return null;
  if (auto.state && auto.state !== 'awaiting_approval') return null;
  return sug;
}

/** Live runs are mostly clicks and page reads. Runs of 3+ consecutive steps that changed nothing fold into one row. */
const GROUP_MIN = 3;
function groupRows(rows, keepOpen) {
  const out = [];
  let run = [];
  const flush = () => {
    if (run.length >= GROUP_MIN && !run.some(r => keepOpen(r.e))) out.push({ group: run });
    else out.push(...run);
    run = [];
  };
  for (const r of rows) {
    if (r.e.significant === false) run.push(r); else { flush(); out.push(r); }
  }
  flush();
  return out;
}

export async function workspaceScreen({ params, query }) {
  const id = params.id;
  const S = { data: await get('/api/ui/session', { id }), mode: 'live', selected: query.a || null, detail: null, tab: 'overview', checked: new Set(), filter: '', type: '',
    suggestion: null, help: null, reloadMsg: null, reloading: false, auto: { running: false, steps: 0, done: false, reason: null }, chatBusy: false, frameTimer: null, pollTimer: null, frame: null, lastJson: '' };
  try { S.auto = await get('/api/ui/autorun/status', { id }); } catch (_) { /* older server */ }
  // A simulated session has no computer to watch, and a session without a computer has no live view: open on the recorded state.
  if (S.data.simulated || S.data.computer === false) S.mode = 'hist';
  S.suggestion = suggestionFrom(S.auto);
  S.expanded = new Set();   // groups of look/navigate steps the person opened
  try {   // what happened while the live task was being started (a reused computer, an agent that did not start)
    const note = sessionStorage.getItem('tm-start-note-' + id);
    if (note) { S.notice = note; sessionStorage.removeItem('tm-start-note-' + id); }
  } catch (_) { /* private mode */ }
  S.lastJson = JSON.stringify([S.data, S.auto]);
  if (!S.data.effects.some(e => e.id === S.selected)) S.selected = null;

  const effects = () => S.data.effects;
  const indexOf = eid => effects().findIndex(e => e.id === eid);
  const demo = () => !!S.data.simulated;
  const ckptBefore = index => S.data.checkpoints.filter(c => c.position <= index + 1).pop() || null;
  const path = (suffix, q) => '/s/' + id + suffix + (q ? '?' + new URLSearchParams(q).toString() : '');

  // ---- left: execution history -------------------------------------------------------------------------------
  const types = () => [...new Set(effects().map(e => e.tool))].sort();
  const filter = h('input', { type: 'search', placeholder: 'Filter actions', 'aria-label': 'Filter actions', on: { input: e => { S.filter = e.target.value.toLowerCase(); renderRows(); } } });
  const typeSelect = h('select', { class: 'type-select', 'aria-label': 'Filter by type', on: { change: e => { S.type = e.target.value; renderRows(); } } });
  const list = h('div', { class: 'hist-list', role: 'list' });
  const countLabel = h('span', null);
  const undoable = ids => ids.filter(x => { const e = effects().find(f => f.id === x); return e && !['read-only', 'not-run'].includes(e.reversibility); });
  const selectiveButton = button('Selective rollback…', { size: 'sm', onClick: () => {
    const picked = S.checked.size ? [...S.checked] : (S.selected ? [S.selected] : []);
    const ids = undoable(picked);
    if (picked.length && !ids.length) return;   // only read-only steps: nothing to undo
    go(path('/selective', ids.length ? { effects: ids.join(',') } : null));
  } });
  const readOnlyHint = h('div', { class: 'faint ro-hint', hidden: true });
  const shiftHint = h('div', { class: 'hint' }, kbd('Shift'), h('span', null, 'click to select several'));
  const undoneIds = () => effects().filter(e => e.status === 'undone').map(e => e.id);
  const forwardButton = button('Roll forward…', { size: 'sm', icon: 'redo-2', onClick: () => {
    const picked = (S.checked.size ? [...S.checked] : []).filter(x => undoneIds().includes(x));
    go(path('/forward', picked.length ? { effects: picked.join(',') } : null));
  } });

  function renderTypes() {
    const keep = S.type;
    mount(typeSelect, h('option', { value: '' }, 'All types'), types().map(t => h('option', { value: t, selected: t === keep }, t)));
    typeSelect.value = keep;
  }

  function row(e, i) {
    const [glyph, color] = statusGlyph(e);
    const checked = S.checked.has(e.id);
    const el = h('button', { type: 'button', role: 'listitem', class: ['act-row', S.selected === e.id && 'sel'], 'data-effect': e.id, on: {
      click: ev => {
        if (ev.shiftKey) { checked ? S.checked.delete(e.id) : S.checked.add(e.id); renderRows(); return; }
        select(e.id);
      } } },
    S.checked.size ? h('span', { class: ['act-check', checked && 'on'] }, checked ? icon('check', 11) : null) : null,
    h('span', { class: 'act-ico' }, icon(glyph, 15, color)),
    h('span', { class: 'act-main' },
      h('span', { class: 'act-line' }, h('span', { class: 'act-title', title: e.description }, e.title || e.description),
        h('span', { class: 'act-hover' },
          iconButton('scan-search', { box: 22, size: 13, outline: true, title: 'Inspect', onClick: ev => { ev.stopPropagation(); layout.expand('insp'); select(e.id); } }),
          ['read-only', 'not-run'].includes(e.reversibility) ? null : iconButton('undo-2', { box: 22, size: 13, outline: true, title: 'Preview rollback', onClick: ev => { ev.stopPropagation(); go(path('/rollback', { effects: e.id })); } })),
        h('span', { class: 'act-time' }, queued(e) ? 'queued' : e.time)),
      h('span', { class: 'act-meta' }, h('span', null, '#' + pad(i + 1)), h('span', { class: 'tool' }, e.tool), reversibility(e.reversibility), e.status === 'undone' ? chip('rolled back', 'warn', 'undo-2') : null, e.checkpoint ? checkpointTag(e.checkpoint) : null)));
    return el;
  }

  function groupRow(members) {
    const key = members[0].e.id;
    const open = S.expanded.has(key);
    const first = members[0].i + 1, last = members[members.length - 1].i + 1;
    const head = h('button', { type: 'button', class: 'act-row act-group', 'aria-expanded': String(open), title: 'Steps that only clicked, typed, scrolled or read the page. The app state did not change.',
      on: { click: () => { open ? S.expanded.delete(key) : S.expanded.add(key); renderRows(); } } },
      h('span', { class: 'act-ico' }, icon(open ? 'chevron-down' : 'chevron-right', 15, 'var(--tx-3)')),
      h('span', { class: 'act-main' },
        h('span', { class: 'act-line' }, h('span', { class: 'act-title muted' }, `${members.length} steps with no change to the app`)),
        h('span', { class: 'act-meta' }, h('span', null, `#${pad(first)}–#${pad(last)}`), h('span', { class: 'tool' }, 'look · click · type'), reversibility('read-only'))));
    return open ? [head, ...members.map(({ e, i }) => { const el = row(e, i); el.classList.add('in-group'); return el; })] : head;
  }

  function renderRows() {
    const rows = effects().map((e, i) => ({ e, i })).filter(({ e }) => (!S.type || e.tool === S.type)
      && (!S.filter || ((e.title || '') + ' ' + e.description + ' ' + e.tool).toLowerCase().includes(S.filter)));
    const grouped = S.filter || S.type ? rows : groupRows(rows, e => S.selected === e.id || S.checked.has(e.id));
    mount(list, rows.length ? grouped.map(r => r.group ? groupRow(r.group) : row(r.e, r.i)) : emptyState(effects().length ? 'No actions match the filter.' : 'The agent has not done anything yet.'));
    countLabel.textContent = String(effects().length);
    const picked = S.checked.size ? [...S.checked] : (S.selected ? [S.selected] : []);
    const skipped = picked.length - undoable(picked).length;
    selectiveButton.disabled = picked.length > 0 && skipped === picked.length;
    readOnlyHint.hidden = !skipped;
    readOnlyHint.textContent = skipped === picked.length ? 'These steps only looked at the page; there is nothing to undo.' : `${skipped} read-only ${skipped === 1 ? 'step is' : 'steps are'} left out: nothing to undo.`;
    selectiveButton.title = S.checked.size ? S.checked.size + ' selected' : 'Shift-click actions to select several';
    forwardButton.hidden = !undoneIds().length;
    shiftHint.hidden = !forwardButton.hidden;   // the footer has room for the hint or the extra button
    forwardButton.title = undoneIds().length ? `Put back undone steps (${undoneIds().length})` : '';
  }

  const history = h('aside', { class: 'hist', 'aria-label': 'Execution history' },
    h('div', { class: 'hist-head' }, h('div', { class: 't' }, 'Execution history', countLabel), h('div', { style: 'display:flex;gap:2px' }, iconButton('list-filter', { box: 26, size: 14, title: 'Focus filter', onClick: () => filter.focus() }))),
    h('div', { class: 'hist-filter' }, h('label', { class: 'search-box' }, icon('search', 13), filter), typeSelect),
    list,
    h('div', { class: 'hist-foot' }, shiftHint, readOnlyHint, forwardButton, selectiveButton));

  // ---- centre: toolbar, stage, chat, timeline --------------------------------------------------------------------
  const modeSlot = h('div');
  const stateSlot = h('div', { class: 'ws-status' });
  const stage = h('div', { class: 'ws-stage' });
  const askSlot = h('div', { class: 'outcome-slot' });
  const bannerSlot = h('div', { class: 'outcome-slot' });
  const rewindSlot = h('div', { class: 'outcome-slot' });
  const stageBody = h('div', { class: 'stage-body' });
  const chatSlot = h('div', { class: 'chat' });
  const tlSlot = h('div', { class: 'tl-wrap' });
  const inspectorSlot = h('div', { style: 'display:contents' });
  const focusSlot = h('div', { style: 'display:flex' });
  const layout = panelLayout({ hist: () => history, insp: () => inspectorSlot.firstElementChild, tl: () => tlSlot, chat: () => chatSlot }, { onChange: () => renderFocus() });
  function renderFocus() {
    const on = layout.focused();
    mount(focusSlot, iconButton(on ? 'minimize-2' : 'maximize-2', { box: 26, size: 14, outline: true, title: on ? 'Restore the panels' : 'Expand live view', onClick: layout.toggleFocus }));
  }

  async function control(kind) {
    try { await post('/api/ui/session/' + kind, { session: id }); await refresh(true); } catch (e) { window.alert(e.message); }
  }

  function renderToolbar() {
    const { control: c, status } = S.data;
    const now = nowIndex(effects());
    const at = effects()[now];
    let text = null;
    if (c.state === 'paused') text = [icon('pause', 14, 'var(--warn)'), h('span', null, 'Agent paused at step ' + (now + 1))];
    else if (c.state === 'stopped') text = [icon('square', 13, 'var(--bad)'), h('span', null, 'Agent stopped')];
    else if (status === 'recovering') text = [icon('loader-circle', 14, 'var(--info)'), h('span', null, 'Agent paused · recovery running')];
    else if (status === 'awaiting review') text = [icon('triangle-alert', 14, 'var(--warn)'), h('span', null, 'Recovery needs review')];
    else if (S.data.forwarding) text = [icon('loader-circle', 14, 'var(--info)'), h('span', null, 'Rolling forward…')];
    else if (currentRewind() && currentRewind().kind !== 'forward' && !currentRewind().checkpoint) text = [icon('undo-2', 14, 'var(--warn)'), h('span', null,
      `Selective rollback · undid ${currentRewind().steps.map(n => '#' + pad(n)).join(', ')} · other steps still in effect`)];
    else if (currentRewind() && currentRewind().kind !== 'forward' && S.data.position && (S.data.position.seq !== now + 1 || currentRewind().checkpoint)) text = [icon('history', 14, 'var(--warn)'), h('span', null,
      `Rewound to ${currentRewind().checkpoint || 'a checkpoint'} · ` + (S.data.position.seq ? `at step ${S.data.position.seq} · ${S.data.position.title}` : 'at the start'))];
    else if (S.data.recovering) text = [icon('loader-circle', 14, 'var(--info)'), h('span', null, 'Rolling back…')];
    else if (at) { text = [icon('circle-check', 14, 'var(--ok)'), h('span', null, `Step ${now + 1} · ${at.title || at.description}`)]; text.simDefault = true; }
    const running = c.state === 'running';
    const sim = demo();
    if (sim) { if (!text || text.simDefault) text = [icon('film', 14, 'var(--warn)'), h('span', null, `Simulated · ${effects().length} scripted steps · no agent is running`)]; }
    else if (text && !text.simDefault) { /* a recovery, review or rewind state above says more than the agent run */ }
    else if (running && S.auto.running) text = [icon('loader-circle', 14, 'var(--info)'), h('span', null, 'Agent is working, step ' + (S.auto.steps + 1))];
    else if (S.suggestion) text = [icon('octagon-pause', 14, 'var(--warn)'), h('span', null, 'Agent stopped · waiting for your approval')];
    else if (S.auto.state === 'interrupted') text = [icon('circle-alert', 14, 'var(--bad)'), h('span', null, 'Agent interrupted: the server restarted during the run. Nothing is running now.')];
    else if (['completed', 'finished'].includes(S.auto.state) || (S.auto.done && !S.auto.state)) text = [icon('circle-check', 14, 'var(--ok)'), h('span', null, 'Agent finished' + (S.auto.reason ? ': ' + S.auto.reason : ''))];
    else if (S.auto.reason && effects().length) text = [icon('circle-alert', 14, 'var(--warn)'), h('span', null, 'Agent ended: ' + S.auto.reason)];
    if (S.data.status === 'not started') text = [icon('circle-minus', 14, 'var(--warn)'), h('span', null, 'Not started' + (S.data.blocked_reason ? ': ' + S.data.blocked_reason : ''))];
    const ended = ['finished', 'incomplete', 'stopped', 'failed', 'interrupted', 'not started'].includes(S.data.status);   // the server's status; the session control flag can still read 'running'
    const noControl = sim ? 'Simulated session: there is no agent to pause or stop' : ended ? 'The agent run has ended: there is nothing to pause or stop' : null;
    const full = text ? text.map(n => n && n.textContent || '').join(' ').trim() : '';
    mount(stateSlot, h('div', { class: 'agent-state', title: full || null }, text),
      h('span', { class: 'tb-sep' }),
      focusSlot,
      h('div', { class: 'ctl' },
        button(running ? 'Pause' : 'Resume', { size: 'sm', icon: running ? 'pause' : 'play', disabled: !!noControl, title: noControl, onClick: () => control(running ? 'pause' : 'resume') }),
        button('Stop', { size: 'sm', icon: 'square', disabled: !!noControl || c.state === 'stopped', title: noControl, onClick: () => control('stop') })));
    mount(modeSlot, segmented(MODES, S.mode, setMode));
    setTop({ title: S.data.title, status: S.data.status, simulated: demo(), branch: 'main', branches: S.data.branches.length, sessionId: id });
  }

  const toolbar = h('div', { class: 'ws-toolbar' }, modeSlot, stateSlot);

  function browserFrame({ hist, banner, url, rest, chipEl, body, dark, tools }) {
    return h('div', { class: ['browser', hist && 'hist', tools && 'live'] },
      banner || null,
      h('div', { class: 'chrome' },
        tools || h('div', { class: 'nav' }, iconButton('arrow-left', { box: 24, size: 14, disabled: true }), iconButton('arrow-right', { box: 24, size: 14, disabled: true }), iconButton('rotate-cw', { box: 24, size: 13, disabled: true })),
        h('div', { class: 'url' }, icon(hist ? 'history' : 'lock', 12, hist ? 'var(--info)' : null), h('span', null, url, h('span', { class: 'rest' }, rest || '')), h('span', { class: 'grow' }), chipEl),
        h('div', { class: 'vm' }, h('span', null, 'Maritime VM'))),
      h('div', { class: ['viewport', dark && 'dark'] }, body));
  }

  function reconstruction() {
    const index = S.selected ? indexOf(S.selected) : -1;
    if (index < 0 || !S.detail) return h('div', { class: 'viewport dark', style: 'flex:1' }, emptyState('Select an action in the execution history to see its state before and after.'));
    const d = S.detail, e = effects()[index];
    const rows = diffRows(d.before, d.after, 'info', d.order, d.labels);
    const resource = (d.raw.resources || [])[0] || '';
    let host = '', rest = '';
    try { const u = new URL(resource); host = u.host; rest = u.pathname; } catch (_) { host = 'recorded state'; }
    const col = (title, values, mark) => h('div', { class: 'recon-col' }, h('h3', null, title),
      rows.length ? rows.map(r => h('div', { class: ['recon-field', mark && r.tone !== 'neutral' && 'changed'] }, h('span', null, r.field), h('span', null, String(values(r) ?? '—')))) : h('span', { style: 'color:#6b7280' }, 'No state recorded.'));
    return browserFrame({ hist: true, url: host, rest, chipEl: chip('snapshot', 'info'),
      banner: h('div', { class: 'snap-banner' }, icon('history', 13, 'var(--info)'), h('strong', null, `Historical snapshot · after #${pad(index + 1)}${e.time ? ' · ' + e.time : ''}`),
        h('span', null, 'Read-only reconstruction — not the live site. Interactions are disabled.')),
      body: h('div', { class: 'recon' }, h('h2', null, d.what), h('div', { class: 'sub' }, demo() ? 'Scripted state around this action (simulated)' : 'Recorded state around this action'),
        h('div', { class: 'recon-cols' }, col('Before', r => r.before, false), col('After', r => r.after, true))) });
  }

  function comparePane() {
    const names = S.data.branches.map(b => b.name);
    const a = h('select', { 'aria-label': 'First branch' }, names.map(n => h('option', { value: n }, n)));
    const b = h('select', { 'aria-label': 'Second branch' }, names.map((n, i) => h('option', { value: n, selected: i === Math.min(1, names.length - 1) }, n)));
    if (names.length > 1) b.value = names[1];
    return h('div', { class: 'browser', style: 'align-items:center;justify-content:center' }, names.length < 2 ? emptyState('Create a branch to compare it with main.', 'git-branch')
      : h('div', { class: 'cmp-pick' }, h('strong', { class: 'strong' }, 'Compare two branches'), h('label', null, 'From', a), h('label', null, 'To', b),
        button('Compare branches', { kind: 'primary', icon: 'columns-2', onClick: () => { if (a.value === b.value) return; go(path('/compare/' + encodeURIComponent(a.value) + '/' + encodeURIComponent(b.value))); } })));
  }

  async function pollFrame() {
    if (S.mode !== 'live' || document.hidden || demo()) return;
    try { S.frame = await get('/api/ui/live/frame', { id }); } catch (e) { S.frame = { connected: false, reason: e.message }; }
    if (S.mode === 'live') renderStage();
  }

  async function reload() {
    S.reloading = true; S.reloadMsg = null; renderStage();
    try {
      const out = await post('/api/ui/live/refresh', { session: id });
      S.reloadMsg = out.ok ? { tone: 'ok', text: 'The page on the computer was reloaded.' } : { tone: 'warn', text: 'Could not reload the page: ' + (out.reason || 'unknown reason') };
    } catch (e) { S.reloadMsg = { tone: 'warn', text: 'Could not reload the page: ' + e.message }; }
    S.reloading = false;
    await pollFrame();
    renderStage(); refresh(true);
  }

  const currentRewind = () => (S.data.rewinds || []).find(r => r.latest && r.current) || null;

  /** Over the live view: a rollback in progress, or the point the session was rewound to. */
  function liveRibbon() {
    if (S.data.recovering) return h('div', { class: 'rewind-ribbon rolling-now', role: 'status' }, h('span', { class: 'spin' }, icon('loader-circle', 13, 'var(--info)')),
      h('strong', { style: 'color:var(--info)' }, 'Rolling back…'), h('span', null, 'the page will change while steps are reversed'), h('span', { class: 'grow' }),
      button('Watch progress', { size: 'sm', onClick: () => go('/s/' + id + '/recovery') }));
    if (S.data.forwarding) return h('div', { class: 'rewind-ribbon rolling-now', role: 'status' }, h('span', { class: 'spin' }, icon('loader-circle', 13, 'var(--info)')),
      h('strong', { style: 'color:var(--info)' }, 'Rolling forward…'), h('span', null, 'the page will change while undone steps are put back'), h('span', { class: 'grow' }),
      button('Watch progress', { size: 'sm', onClick: () => go(path('/forward')) }));
    const r = currentRewind();
    if (!r) return null;
    const n = r.steps.length, names = r.titles.slice(0, 2).map(x => '“' + x + '”').join(', ') + (n > 2 ? ` and ${n - 2} more` : '');
    const forward = r.kind === 'forward';
    const stillUndone = forward ? [] : r.undone.filter(x => undoneIds().includes(x));
    return h('div', { class: ['rewind-ribbon', forward && 'forward'], role: 'status' }, icon(forward ? 'redo-2' : 'history', 13, forward ? 'var(--ok)' : 'var(--warn)'),
      h('strong', null, rewindText(r)),
      h('span', { class: 'grow', title: r.titles.join(' · ') }, `${r.checkpoint ? n + ' step' + (n === 1 ? '' : 's') + (forward ? ' put back' : ' undone') : names} · `
        + (forward ? `the page shows ${n === 1 ? 'it' : 'them'} in effect again` : `the page now shows the state without ${n === 1 ? 'it' : 'them'}`)),
      r.time ? h('span', { class: 'faint' }, new Date(r.time).toLocaleTimeString()) : null,
      stillUndone.length ? button('Roll forward', { size: 'sm', icon: 'redo-2', title: 'Put back what this rollback undid',
        onClick: () => go(path('/forward', { effects: stillUndone.join(',') })) }) : null);
  }

  function livePane() {
    if (demo()) return h('div', { class: 'live-wrap' }, h('div', { class: 'browser' }, liveRibbon(), h('div', { class: 'not-connected' }, icon('film', 18, 'var(--warn)'),
      h('strong', null, 'Simulated session: there is no computer or browser'), h('span', { class: 'muted' }, 'This scenario is scripted. Use Historical state to see each step’s recorded before and after.'),
      button('Show historical state', { size: 'sm', icon: 'history', onClick: () => setMode('hist') }))));
    const f = S.frame;
    const r = currentRewind();
    const liveChip = S.data.recovering ? chip('rolling back', 'info', 'loader-circle') : S.data.forwarding ? chip('rolling forward', 'info', 'loader-circle')
      : r && r.kind === 'forward' ? chip(r.checkpoint ? 'forward to ' + r.checkpoint : 'rolled forward', 'ok', 'redo-2')
        : r ? chip(r.checkpoint ? 'rewound to ' + r.checkpoint : 'rolled back', 'warn', 'history') : chip('live', 'ok', 'radio');
    // Reload sits in the browser's own bar, so it costs the computer screen no height.
    const reloadTools = () => h('div', { class: 'live-bar' }, button(S.reloading ? 'Reloading…' : 'Reload live view', { size: 'sm', icon: 'rotate-cw', disabled: S.reloading || S.data.computer === false, onClick: reload,
      title: 'Reloads the page in the agent browser so it shows the current state of the site' }),
      S.reloadMsg ? h('span', { class: 'live-msg tone-' + S.reloadMsg.tone }, S.reloadMsg.text) : null);
    const inner = !f ? h('div', { class: 'browser' }, liveRibbon(), h('div', { class: 'not-connected' }, icon('loader-circle', 18), h('span', null, 'Connecting…')))
      : !f.connected ? h('div', { class: 'browser' }, liveRibbon(), notConnected(f.reason))
        : browserFrame({ url: f.stale ? 'live view (computer idle, last picture)' : 'live view', chipEl: f.stale ? chip('computer idle', 'warn', 'history') : liveChip, banner: liveRibbon(), dark: true, tools: reloadTools(),
          body: h('img', { alt: 'Live view of the agent computer', src: 'data:' + f.mime + ';base64,' + f.image }) });
    return h('div', { class: 'live-wrap' }, f && f.connected ? null : reloadTools(), inner);
  }

  function renderStage() {
    mount(stageBody, S.mode === 'live' ? livePane() : S.mode === 'hist' ? reconstruction() : comparePane());
  }

  function setMode(mode) {
    S.mode = mode;
    renderToolbar();
    renderStage();
    if (mode === 'live') pollFrame();
  }

  // chat
  const input = h('input', { type: 'text', placeholder: 'Tell the agent what to do next, then press Enter', 'aria-label': 'Instruction for the agent',
    on: { keydown: e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); } } } });
  const sendButton = h('button', { type: 'button', class: 'send', title: 'Send (Enter)', 'aria-label': 'Send instruction', on: { click: () => send() } }, icon('arrow-up', 14));
  if (S.data.simulated) {
    input.disabled = true; sendButton.disabled = true;
    input.placeholder = 'Simulated session — there is no agent to instruct. Start a live task from Demonstration mode.';
  }

  async function send() {
    const text = input.value.trim();
    if (!text || S.chatBusy) return;
    S.chatBusy = true; sendButton.disabled = true;
    try {
      const out = await post('/api/ui/chat', { session: id, text });
      input.value = '';
      S.chatError = null;
      S.suggestion = out.suggestion && out.suggestion.action ? out.suggestion : null;
      S.help = out.suggestion && out.suggestion.status === 'blocked' && !out.suggestion.action ? out.suggestion.explanation || 'The agent needs you to do this step.' : null;
      if (out.started === false && out.queued === false) S.chatError = 'The agent did not start: ' + (out.reason || 'no reason was given');
      await refresh(true);
      renderChat();
    } catch (e) { S.chatError = e.message; renderChat(); }
    S.chatBusy = false; sendButton.disabled = false;
  }

  /** Approve or decline the agent's held step. The server runs an approved step once, through the ledger, then the agent resumes. */
  async function decide(kind) {
    const s = S.suggestion;
    if (!s || S.deciding) return;
    S.deciding = kind; S.chatError = null; renderChat();
    try {
      if (!s.id) throw new Error('This server cannot run approved steps yet (no suggestion id). Update Time Machine, or do the step yourself in the live view.');
      const status = await post('/api/ui/autorun/' + kind, { session: id, suggestion: s.id });
      S.auto = status || S.auto;
      S.suggestion = null;
      S.notice = kind === 'approve' ? 'Approved. The step runs once and is recorded (a message is held for 20 s first); the agent then continues.' : 'Declined. Nothing ran and the agent stopped.';
      await refresh(true);
    } catch (e) {
      S.chatError = (kind === 'approve' ? 'Could not approve: ' : 'Could not decline: ') + (/not found|404/i.test(e.message) ? 'this server has no approval route yet.' : e.message);
    }
    S.deciding = null; renderChat(); renderToolbar();
  }

  /** The person did the step by hand on the computer: the agent carries on from the current screen. */
  async function handback() {
    if (S.deciding) return;
    S.deciding = 'handback'; S.chatError = null; renderChat();
    try {
      S.auto = await post('/api/ui/autorun/handback', { session: id });
      S.suggestion = null; S.help = null; S.notice = null;
      await refresh(true);
    } catch (e) { S.chatError = 'Could not continue: ' + e.message; }
    S.deciding = null; renderChat(); renderToolbar();
  }
  const handbackButton = () => button(S.deciding === 'handback' ? 'Continuing…' : 'I did it, continue', { size: 'sm', disabled: !!S.deciding, onClick: handback,
    title: 'Use this after doing the step yourself on the computer' });

  /** A connected agent's call that waits for a person: exactly what it asks for, and the only place to allow it. */
  async function answer(effect, decision) {
    if (S.answering) return;
    S.answering = effect.id; S.askError = null; renderAsks();
    try { await post('/api/effect/approve', { session: id, effect: effect.id, decision }); } catch (e) { S.askError = e.message; }
    S.answering = null;
    await refresh(true);
  }

  function renderAsks() {
    const asks = effects().filter(e => e.waiting);
    const shown = JSON.stringify([asks, S.answering, S.askError]);
    if (S.asksShown === shown) return;   // redrawing on every refresh could swallow a click
    S.asksShown = shown;
    mount(askSlot, asks.slice(0, 3).map(e => h('div', { class: 'outcome tone-warn ask', role: 'alert' }, icon('octagon-pause', 16),
      h('div', { class: 'outcome-text' }, h('strong', null, (e.waiting.approved ? 'Approved: ' : e.waiting.undo ? 'The agent asks to undo its own work: ' : 'The agent needs your approval: ') + (e.title || e.description)),
        e.waiting.approved ? h('span', null, 'It runs when the agent repeats the call.') : e.waiting.lines.map(t => h('span', null, t)),
        e.waiting.more && !e.waiting.approved ? h('span', null, `and ${e.waiting.more} more; select the action to see everything`) : null),
      e.waiting.approved ? null : [
        button('Approve', { size: 'sm', kind: 'primary', disabled: !!S.answering, onClick: () => answer(e, 'approve') }),
        button('Decline', { size: 'sm', disabled: !!S.answering, onClick: () => answer(e, 'deny') })])),
      asks.length > 3 ? h('span', { class: 'faint small' }, `${asks.length - 3} more waiting`) : null,
      S.askError ? h('div', { class: 'inline-error' }, 'Could not save your answer: ' + S.askError) : null);
  }

  async function openComputer() {
    const tab = window.open('', '_blank');   // opened during the click so it is not blocked as a popup
    try {
      if (!tab) throw new Error('Allow pop-ups for this page to open the computer');
      tab.opener = null;
      const { url } = await post('/api/live/viewer', { session: id });
      tab.location.replace(url);
      S.chatError = null;
    } catch (e) { if (tab) tab.close(); S.chatError = e.message; }
    renderChat();
  }
  const computerButton = () => button('Open Maritime computer', { size: 'sm', icon: 'link', onClick: openComputer });

  const dismissed = run => { try { return localStorage.getItem('tm-outcome-' + id) === run; } catch (_) { return false; } };
  /** The task has ended: one button that rewinds everything it changed, or a plain statement that there is nothing to rewind. */
  function renderRewind() {
    const offer = rewindOffer(S.data);
    if (S.data.status === 'not started') {
      mount(rewindSlot, h('div', { class: 'outcome tone-warn', role: 'status' }, icon('circle-minus', 16),
        h('div', { class: 'outcome-text' }, h('strong', null, 'This task has not started'), h('span', null, S.data.blocked_reason || 'Nothing has run on the computer.'))));
    } else if (!offer) clear(rewindSlot);
    else if (!offer.ids.length) mount(rewindSlot, h('div', { class: 'rewind-cta none', role: 'status' }, icon('info', 15), h('span', null, offer.text)));
    else {
      mount(rewindSlot, h('div', { class: 'rewind-cta', role: 'status' },
        h('div', { class: 'outcome-text' }, h('strong', null, 'This task has ended'),
          h('span', null, `${offer.ids.length} ${offer.ids.length === 1 ? 'change' : 'changes'} can be rewound. You see the plan first; nothing runs until you confirm.`)),
        button('Rewind', { kind: 'primary', icon: 'history', onClick: () => go(path('/rollback', { effects: offer.ids.join(','), rewind: '1' })) })));
    }
  }

  function renderBanner() {
    renderAsks();
    renderRewind();
    if (S.data.recovering) {
      mount(bannerSlot, h('div', { class: 'rolling', role: 'status', 'aria-live': 'polite' }, h('span', { class: 'spin' }, icon('loader-circle', 16, 'var(--info)')),
        h('div', { class: 'outcome-text' }, h('strong', null, 'Rolling back…'), h('span', null, 'Steps are being reversed and checked. The history and timeline update as each one finishes.')),
        h('span', { class: 'bar', 'aria-hidden': 'true' }), button('Watch progress', { size: 'sm', onClick: () => go('/s/' + id + '/recovery') })));
      return;
    }
    if (S.data.forwarding) {
      mount(bannerSlot, h('div', { class: 'rolling', role: 'status', 'aria-live': 'polite' }, h('span', { class: 'spin' }, icon('loader-circle', 16, 'var(--info)')),
        h('div', { class: 'outcome-text' }, h('strong', null, 'Rolling forward…'), h('span', null, 'Undone steps are being put back and checked. The history and timeline update as each one finishes.')),
        h('span', { class: 'bar', 'aria-hidden': 'true' }), button('Watch progress', { size: 'sm', onClick: () => go(path('/forward')) })));
      return;
    }
    const o = S.data.outcome, latest = (S.data.rewinds || []).find(x => x.latest);
    if (!o || dismissed(o.run) || o.superseded || (latest && latest.kind === 'forward')) { clear(bannerSlot); return; }   // a later roll forward or agent step replaced that result
    const note = o.simulated ? 'Simulated: no website was contacted.' : o.refreshed === true ? 'The page in the agent browser was reloaded.' : o.refreshed === false ? 'The page could not be reloaded; use Reload live view.' : null;
    mount(bannerSlot, h('div', { class: 'outcome tone-' + o.tone, role: 'status' }, icon(o.tone === 'ok' ? 'shield-check' : 'triangle-alert', 16),
      h('div', { class: 'outcome-text' }, h('strong', null, o.text), note ? h('span', null, note) : null),
      button('Open report', { size: 'sm', icon: 'file-text', onClick: () => go('/s/' + id + '/recovery') }),
      demo() ? null : button('Reload live view', { size: 'sm', icon: 'rotate-cw', onClick: () => { setMode('live'); reload(); } }),
      iconButton('x', { box: 24, size: 13, title: 'Dismiss', onClick: () => { try { localStorage.setItem('tm-outcome-' + id, o.run); } catch (_) { /* private mode */ } renderBanner(); } })));
  }

  function renderChat() {
    const log = S.data.chat.slice(-50);
    const old = chatSlot.querySelector('.chat-log');
    const keep = old && old.scrollTop + old.clientHeight < old.scrollHeight - 4 ? old.scrollTop : null;   // the reader scrolled up
    const help = S.help || (S.auto.needs_human && !S.auto.running ? S.auto.reason : null);
    mount(chatSlot,
      log.length ? h('div', { class: 'chat-log' }, log.map(m => h('div', { class: 'chat-msg' }, h('span', { class: 'who' }, m.role === 'user' ? 'You' : m.role === 'system' ? 'Time Machine' : 'Agent'), h('span', null, m.text)))) : null,
      S.suggestion ? h('div', { class: 'suggest', role: 'alert' }, icon('octagon-pause', 14, 'var(--warn)'),
        h('div', { class: 'grow suggest-text' }, h('strong', null, S.suggestion.approvable === false ? 'The agent needs you to do this step' : 'The agent wants to: ' + describeAction(S.suggestion.action)),
          S.suggestion.why ? h('span', null, 'Why it stopped: ' + S.suggestion.why) : null,
          S.suggestion.explanation ? h('span', { class: 'muted', title: S.suggestion.explanation }, 'Agent’s note: ' + clip(S.suggestion.explanation, 140)) : null),
        S.suggestion.approvable === false ? null :
        button(S.deciding === 'approve' ? 'Approving…' : 'Approve step', { size: 'sm', kind: 'primary', disabled: !!S.deciding, onClick: () => decide('approve'),
          title: 'Runs this one step, records it, then lets the agent continue' }),
        button(S.deciding === 'dismiss' ? 'Declining…' : 'Decline', { size: 'sm', disabled: !!S.deciding, onClick: () => decide('dismiss'), title: 'Nothing runs; the agent stops' }), computerButton(), S.suggestion.id ? handbackButton() : null) : null,
      help && !S.suggestion ? h('div', { class: 'suggest' }, icon('triangle-alert', 14, 'var(--warn)'), h('span', { class: 'grow' }, help), computerButton(), S.auto.needs_human ? handbackButton() : null) : null,
      S.notice && !S.suggestion ? h('div', { class: 'chat-notice' }, icon('info', 12), h('span', null, S.notice)) : null,
      S.chatError ? h('div', { class: 'inline-error' }, S.chatError) : null,
      h('div', { class: 'instruct' }, icon('sparkles', 14), input, kbd('↵'), sendButton));
    const box = chatSlot.querySelector('.chat-log');
    if (box) box.scrollTop = keep === null ? box.scrollHeight : keep;
  }

  function renderTimeline() {
    mount(tlSlot, timeline(S.data.checkpoints, effects(), S.data.branches, null, { selected: S.selected, position: S.data.position && S.data.position.seq, rewinds: S.data.rewinds, onSelect: e => select(e.id),
      onCheckpoint: cp => go(path('/rollback', { checkpoint: cp.id })), onBranch: () => go(path('/branches')) }));
  }

  // ---- inspector -----------------------------------------------------------------------------------------------
  function renderInspector() {
    const index = S.selected ? indexOf(S.selected) : -1;
    if (index < 0 || !S.detail) { clear(inspectorSlot); layout.apply(); renderFocus(); return; }
    const e = effects()[index];
    const cp = ckptBefore(index);
    const effectAtCheckpoint = cp ? effects()[Math.max(cp.position - 1, 0)] : null;
    mount(inspectorSlot, inspector({ effects: effects(), index, detail: S.detail, tab: S.tab, setTab: t => { S.tab = t; renderInspector(); },
      close: () => select(null), step: d => { const next = effects()[index + d]; if (next) select(next.id); }, checkpoint: cp,
      nav: {
        select: eid => select(eid),
        rollback: () => go(path('/rollback', { effects: e.id })),
        irreversible: () => go(path('/irreversible', { effect: e.id })),
        compare: () => { S.mode = 'hist'; renderToolbar(); renderStage(); },
        checkpoint: () => { if (effectAtCheckpoint) { S.mode = 'hist'; select(effectAtCheckpoint.id); renderToolbar(); } },
        rewind: () => cp && go(path('/rollback', { checkpoint: cp.id, branch: '1' })),
        undo: () => go(path('/rollback', { effects: e.id, only: '1' })),
        forward: ids => go(path('/forward', { effects: ids.join(',') })),
      } }));
    layout.apply(); renderFocus();
  }

  async function select(eid, tab = 'overview') {
    S.selected = eid; S.detail = null; S.tab = tab;
    setQuery({ a: eid });
    renderRows(); renderTimeline();
    if (!eid) { renderInspector(); if (S.mode === 'hist') renderStage(); return; }
    try { S.detail = await get('/api/ui/action', { id, effect: eid }); } catch (e) { S.detail = null; }
    if (S.selected !== eid) return;   // another action was chosen meanwhile
    renderInspector();
    if (S.mode === 'hist') renderStage();
    const row = list.querySelector(`[data-effect="${eid}"]`);
    if (row && row.scrollIntoView) row.scrollIntoView({ block: 'nearest' });
  }

  async function refresh(force = false) {
    let next, auto;
    try { [next, auto] = await Promise.all([get('/api/ui/session', { id }), get('/api/ui/autorun/status', { id }).catch(() => S.auto)]); } catch (_) { return; }
    const json = JSON.stringify([next, auto]);
    if (!force && json === S.lastJson) return;
    const statuses = () => effects().map(e => e.status).join();
    const before = statuses();
    S.lastJson = json; S.data = next; S.auto = auto;
    if (S.selected && statuses() !== before) select(S.selected, S.tab);   // a rollback or roll forward changed what the inspector offers
    const held = suggestionFrom(auto);
    if (!held) S.suggestion = null;
    else if (!S.suggestion || S.suggestion.id !== held.id) { S.suggestion = held; S.notice = null; }
    renderTypes(); renderRows(); renderToolbar(); renderChat(); renderTimeline(); renderBanner();
    if (S.mode === 'live') renderStage();   // the rolling-back / rewound ribbon on the live view
  }

  const onKey = e => {
    if (e.target && ['INPUT', 'SELECT', 'TEXTAREA'].includes(e.target.tagName)) return;
    if (e.key === 'Escape' && S.selected) select(null);
  };
  document.addEventListener('keydown', onKey);

  renderTypes(); renderRows(); renderToolbar(); renderStage(); renderChat(); renderTimeline(); renderBanner();
  const screen = h('div', { class: 'ws' }, history, layout.handles.hist,
    h('div', { class: 'ws-main' }, toolbar, h('div', { class: 'ws-stage' }, askSlot, rewindSlot, bannerSlot, stageBody, layout.handles.chat, chatSlot), layout.handles.tl, tlSlot),
    layout.handles.insp, inspectorSlot);
  layout.apply(); renderFocus();
  requestAnimationFrame(() => { layout.apply(); const box = chatSlot.querySelector('.chat-log'); if (box) box.scrollTop = box.scrollHeight; });   // once on the page, sizes can be measured
  S.pollTimer = setInterval(() => { if (!document.hidden) refresh(); }, 3000);
  S.frameTimer = setInterval(pollFrame, 4000);
  screen.cleanup = () => { layout.destroy(); clearInterval(S.pollTimer); clearInterval(S.frameTimer); document.removeEventListener('keydown', onKey); };
  pollFrame();
  if (S.selected) select(S.selected);
  return screen;
}
