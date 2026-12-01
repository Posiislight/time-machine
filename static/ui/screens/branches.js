// Screen 04: branches. Left list, centre checkpoint graph + original history, right "New branch from Cn" panel.
import { h, s, mount } from '../dom.js';
import { icon } from '../icons.js';
import { get, post } from '../api.js';
import { setTop } from '../shell.js';
import { go } from '../router.js';
import { button, chip, iconButton, tabs, reversibility, timelineNode, nodeKind, nowIndex, positionIndex, emptyState, UNDO_MARKS } from '../components.js';
import { pad, plural, callout } from './common.js';

const NAME = /^[a-z0-9][a-z0-9-]{0,39}$/;
const STATUS = { active: ['info', 'ACTIVE'], live: ['info', 'ACTIVE'], draft: ['warn', 'DRAFT'], historical: ['neutral', 'HISTORICAL'] };
const sentences = text => (text.match(/[^.!?]+[.!?]*/g) || []).filter(x => x.trim()).length;

export async function branchesScreen({ params, query }) {
  const id = params.id;
  const S = { data: await get('/api/ui/session', { id }), tab: 'graph', checkpoint: query.checkpoint || null, name: '', prompt: '', mode: 'restore', error: '', busy: false };
  const first = S.data.checkpoints;
  if (!S.data.checkpoints.some(c => c.id === S.checkpoint)) S.checkpoint = first.length ? first[first.length - 1].id : null;
  const left = h('aside', { class: 'br-left', 'aria-label': 'Branches' });
  const centre = h('div', { class: 'br-centre' });
  const right = h('aside', { class: 'br-new', 'aria-label': 'New branch' });

  const effects = () => S.data.effects;
  const mark = () => S.data.checkpoints.find(c => c.id === S.checkpoint) || null;
  const effectAt = position => (position ? effects()[position - 1] : null);
  const site = () => S.data.host || 'The site';

  function header() {
    setTop({ title: S.data.title, status: S.data.status, mode: S.data.title.startsWith('[Demo]') ? 'Recorded demo' : null, sessionId: id, branches: S.data.branches.length });
  }

  // ---- left -----------------------------------------------------------------------------------------------------------------------
  function renderLeft() {
    const now = nowIndex(effects());
    const paused = S.data.control.state === 'paused';
    const card = b => {
      const [tone, label] = STATUS[b.status] || ['neutral', String(b.status).toUpperCase()];
      const cp = S.data.checkpoints.find(c => c.id === b.checkpoint);
      const own = cp ? Math.max(b.actions - cp.position, 0) : 0;
      const isMain = b.name === 'main';
      return h('div', { class: ['br-card', isMain && 'main', b.status === 'historical' && 'hist'] },
        h('div', { class: 'br-card-head' }, icon('git-branch', 14, isMain ? 'var(--info)' : null), h('strong', { class: 'mono' }, b.name), h('span', { class: 'grow' }), chip(label, tone)),
        h('p', { class: 'muted' }, isMain ? `${site()} is at main @ #${pad(now + 1)}. ${paused ? 'Paused' : 'At'} ${effects()[now] ? effects()[now].description.toLowerCase() : 'the start'}.`
          : b.status === 'historical' ? `From C${cp ? cp.ordinal : '?'} · ${b.prompt || 'abandoned'}`
            : `From C${cp ? cp.ordinal : '?'} · instructions ${b.prompt ? 'edited' : 'not set'} · ${own ? 'running' : 'not started'}. ${own ? '' : 'Nothing has run on this branch.'}`),
        h('div', { class: 'br-counts' }, h('span', null, icon('list', 12), isMain ? plural(b.actions, 'action') : own ? plural(own, 'action') : plural(b.actions, 'inherited', 'inherited')),
          isMain ? h('span', null, h('span', { class: 'ckpt-diamond' }), plural(S.data.checkpoints.length, 'checkpoint')) : (b.prompt ? h('span', null, icon('file-text', 12), 'edited prompt') : null),
          isMain && b.failed ? h('span', { class: 'bad' }, icon('circle-x', 12, 'var(--bad)'), `${b.failed} failed`) : null),
        h('div', { class: 'row' }, isMain ? [button('Inspect', { size: 'sm', onClick: () => go('/s/' + id) }), S.data.branches.length > 1 ? button('Compare…', { size: 'sm', onClick: () => go('/s/' + id + '/compare/main/' + encodeURIComponent(S.data.branches[1].name)) }) : null]
          : [b.status === 'draft' ? button('Edit', { size: 'sm', onClick: () => { S.checkpoint = b.checkpoint; S.name = b.name; S.prompt = b.prompt || ''; renderAll(); } }) : null,
            button('Compare…', { size: 'sm', onClick: () => go('/s/' + id + '/compare/main/' + encodeURIComponent(b.name)) })]));
    };
    mount(left, h('div', { class: 'hist-head' }, h('div', { class: 't' }, 'Branches', h('span', null, String(S.data.branches.length))),
      iconButton('git-branch-plus', { box: 26, size: 14, title: 'New branch from the selected checkpoint', onClick: () => document.getElementById('branch-name') && document.getElementById('branch-name').focus() })),
    h('div', { class: 'br-list' }, S.data.branches.map(card)),
    h('div', { class: 'br-foot' }, h('div', { class: 'br-foot-t' }, icon('info', 13), h('strong', null, 'Switching is a view change')),
      h('p', { class: 'muted' }, 'Selecting another branch shows its history. It never changes the website — restoring external state always asks first.')));
  }

  // ---- centre -----------------------------------------------------------------------------------------------------------------------
  function graph() {
    const list = effects();
    const n = Math.max(list.length, 1), step = 62, x0 = 70, W = x0 + n * step + 130, yMain = 150;
    const X = i => x0 + i * step;
    const svg = s('svg', { viewBox: `0 0 ${W} 300`, width: W, height: 300, class: 'tl-svg br-graph', role: 'img', 'aria-label': 'Checkpoint graph' });
    const now = nowIndex(list);
    const here = S.data.position ? S.data.position.seq - 1 : positionIndex(list);
    const hereX = here >= 0 ? X(here) : 40;
    if (here < list.length - 1) {
      svg.appendChild(s('rect', { x: hereX + step / 2, y: 0, width: Math.max(W - hereX - step / 2, 0), height: 300, fill: 'rgba(0,0,0,.38)', class: 'tl-shade' }));
    }
    svg.appendChild(s('path', { d: `M 40 ${yMain} L ${hereX} ${yMain}`, stroke: 'var(--info)', 'stroke-width': 2, fill: 'none' }));
    svg.appendChild(s('path', { d: `M ${hereX} ${yMain} L ${X(list.length - 1) + 20} ${yMain}`, stroke: 'var(--line-2)', 'stroke-width': 2, 'stroke-dasharray': '3 3', fill: 'none' }));
    const text = (x, y, t, cls, anchor = 'start') => { const el = s('text', { x, y, class: 'tl-text ' + cls, 'text-anchor': anchor }); el.textContent = t; return el; };
    S.data.branches.filter(b => b.name !== 'main').forEach((b, k) => {
      const cp = S.data.checkpoints.find(c => c.id === b.checkpoint);
      if (!cp) return;
      const fork = Math.max(cp.position - 1, 0), historical = b.status === 'historical';
      const y = historical ? 60 - k * 0 : 245;
      const end = X(fork + (historical ? 3.4 : 3.6));
      svg.appendChild(s('path', { d: `M ${X(fork)} ${yMain} C ${X(fork) + 30} ${yMain} ${X(fork) + 14} ${y} ${X(fork) + 60} ${y} L ${end} ${y}`, fill: 'none',
        stroke: historical ? 'var(--branch-hist)' : 'var(--info)', 'stroke-width': historical ? 2 : 1.5, 'stroke-dasharray': historical ? '' : '4 3' }));
      if (historical) { [1.4, 2.2].forEach(o => svg.appendChild(s('circle', { cx: X(fork + o), cy: y, r: 5, fill: 'var(--branch-hist)' }))); svg.appendChild(s('circle', { cx: end, cy: y, r: 5, fill: 'var(--bad)' })); }
      svg.appendChild(text(end + 14, y + 4, b.name + (historical ? ' · abandoned' : ''), historical ? 'tl-faint' : 'tl-strong'));
      if (!historical) svg.appendChild(s('g', { transform: `translate(${end + 14 + b.name.length * 7 + 14} ${y - 10})` }, s('rect', { width: 52, height: 20, rx: 4, fill: 'var(--bg-2)', stroke: 'var(--line-2)' }), text(8, 14, 'draft', 'tl-muted tl-sans')));
    });
    list.forEach((e, i) => {
      const cp = S.data.checkpoints.find(c => c.position - 1 === i);
      const kind = nodeKind(e, i, now);
      const dot = timelineNode(kind, X(i), yMain, {});
      dot.appendChild(s('title', {}, `#${pad(i + 1)} · ${e.title || e.description} — ${UNDO_MARKS[kind].label}`));
      if (i > here) dot.setAttribute('opacity', '.5');
      svg.appendChild(dot);
      svg.appendChild(text(X(i) - 8, yMain + 26, pad(i + 1), 'tl-faint'));
      if (cp) {
        const picked = cp.id === S.checkpoint;
        const g = s('g', { class: 'tl-flag', style: 'cursor:pointer', tabindex: 0, role: 'button', 'aria-label': 'Branch from checkpoint C' + cp.ordinal });
        g.append(s('circle', { cx: X(i), cy: yMain, r: 15, fill: 'transparent' }), timelineNode('checkpoint', X(i), yMain, {}),
          text(X(i), yMain - 24, 'C' + cp.ordinal, 'tl-info', 'middle'));
        if (picked) g.appendChild(s('circle', { cx: X(i), cy: yMain, r: 12, fill: 'none', stroke: 'var(--info)', 'stroke-dasharray': '3 3' }));
        const pick = () => { S.checkpoint = cp.id; renderAll(); };
        g.addEventListener('click', pick); g.addEventListener('keydown', ev => { if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); pick(); } });
        svg.appendChild(g);
      }
    });
    svg.appendChild(text(X(list.length - 1) + 22, yMain + 4, 'main', 'tl-strong'));
    if (list.length) {
      const label = here === now ? 'NOW · you are here' : 'YOU ARE HERE', w = here === now ? 124 : 96;
      svg.appendChild(s('rect', { x: hereX - 1.5, y: 70, width: 3, height: 160, fill: 'var(--info)' }));
      svg.appendChild(s('rect', { x: hereX - w / 2, y: 52, width: w, height: 18, rx: 3, fill: 'var(--info)' }));
      svg.appendChild(text(hereX, 65, label, 'tl-inv', 'middle'));
    }
    const where = h('div', { class: 'tl-where' }, !list.length ? 'Nothing has happened yet.' : here < 0 ? 'You are at the start: no step is in effect.'
      : `You are at step #${pad(here + 1)}: ${list[here].title || list[here].description}` + (here < list.length - 1 ? ` · ${list.length - 1 - here} later step${list.length - 1 - here === 1 ? '' : 's'} not in effect (undone)` : ''));
    const cp = mark(), at = cp && effectAt(cp.position);
    const tip = cp && at ? h('div', { class: 'br-tip' }, h('div', null, h('span', { class: 'ckpt-diamond' }), h('strong', null, 'Branch point · C' + cp.ordinal)),
      h('span', { class: 'muted' }, `After #${pad(cp.position)}${at.time ? ' · ' + at.time : ''} · ${at.tool}`), h('span', { class: 'muted' }, at.description)) : null;
    return h('div', { class: 'br-graph-wrap' }, h('div', { class: 'tl-track' }, svg), where, tip);
  }

  function checkpointList() {
    if (!S.data.checkpoints.length) return emptyState('This session has no checkpoints yet.', 'git-branch');
    return h('div', { class: 'cp-table' }, S.data.checkpoints.map(c => { const at = effectAt(c.position);
      return h('div', { class: ['cp-row', c.id === S.checkpoint && 'on'] }, h('span', { class: 'ckpt' }, h('span', { class: 'ckpt-diamond' }), 'C' + c.ordinal), h('strong', null, c.label),
        h('span', { class: 'muted grow' }, `after #${pad(c.position)}${at && at.time ? ' · ' + at.time : ''}`), h('span', { class: 'faint' }, plural(Math.max(effects().length - c.position, 0), 'action') + ' after'),
        button(c.id === S.checkpoint ? 'Selected' : 'Branch from here', { size: 'sm', disabled: c.id === S.checkpoint, onClick: () => { S.checkpoint = c.id; renderAll(); } })); }));
  }

  function history() {
    const cp = mark();
    if (!cp) return null;
    const rows = effects().slice(cp.position);
    return h('section', { class: 'br-hist' }, h('div', { class: 'rb-sec-head pad' }, h('div', null, h('strong', null, 'Original history after C' + cp.ordinal), h('span', { class: 'faint' }, ' main · stays intact on its branch')),
      h('a', { class: 'link', href: '#/s/' + id }, 'Open full history')),
    rows.length ? rows.map((e, i) => h('div', { class: 'hist-row' }, icon(e.status === 'not_completed' ? 'circle-x' : e.status === 'pending' ? 'loader-circle' : e.flagged ? 'circle-alert' : 'circle-check', 15,
      e.status === 'not_completed' ? 'var(--bad)' : e.flagged ? 'var(--warn)' : 'var(--tx-2)'), h('span', { class: 'mono faint' }, '#' + pad(cp.position + i + 1)), h('span', { class: 'grow' }, e.description),
    h('span', { class: 'mono faint' }, e.tool), reversibility(e.reversibility), h('span', { class: 'mono faint' }, e.time || ''))) : h('div', { class: 'pad' }, emptyState('Nothing happened after this checkpoint.')));
  }

  function renderCentre() {
    mount(centre, h('div', { class: 'br-tabs' }, tabs([{ key: 'graph', label: 'Graph' }, { key: 'list', label: 'List' }], S.tab, k => { S.tab = k; renderCentre(); }),
      h('span', { class: 'faint' }, 'Select a checkpoint to branch from')),
    S.tab === 'graph' ? graph() : checkpointList(), history());
  }

  // ---- right: the new branch panel --------------------------------------------------------------------------------------------------
  function renderRight() {
    const cp = mark();
    if (!cp) { mount(right, h('div', { class: 'hist-head' }, h('div', { class: 't' }, 'New branch')), emptyState('Create a checkpoint first: a branch starts from one.', 'git-branch')); return; }
    const valid = NAME.test(S.name) && S.name !== 'main';
    const exists = S.data.branches.some(b => b.name === S.name);
    const after = effects().slice(cp.position).filter(e => e.status !== 'undone');
    const off = after.length > 0;
    const nameInput = h('input', { id: 'branch-name', type: 'text', class: 'mono', value: S.name, placeholder: 'fix-paper-qty', maxlength: '40', 'aria-label': 'Branch name', 'aria-invalid': S.name && !valid ? 'true' : null,
      on: { input: e => { S.name = e.target.value; S.error = ''; update(); } } });
    const count = h('p', { class: 'faint small' });
    const prompt = h('textarea', { rows: 5, placeholder: 'What should the agent do differently from here?', 'aria-label': 'Agent instructions', on: { input: e => { S.prompt = e.target.value; update(); } } }, S.prompt);
    const nameNote = h('p', { class: 'small' });
    const primary = button('Review restore', { kind: 'primary', icon: 'eye', onClick: () => create('restore') });
    const only = button('Create only', { onClick: () => create('only') });
    const errorEl = h('p', { class: 'inline-error' });
    function update() {
      const ok = NAME.test(S.name) && S.name !== 'main' && !S.data.branches.some(b => b.name === S.name);
      nameNote.textContent = !S.name ? '' : !NAME.test(S.name) ? 'Use lowercase letters, digits and dashes (up to 40 characters).' : S.name === 'main' ? 'main is taken.' : S.data.branches.some(b => b.name === S.name) ? 'A branch with that name already exists.' : '';
      nameNote.className = 'small bad';
      const n = sentences(S.prompt);
      count.textContent = `${n ? '+' + plural(n, 'sentence') : 'No instructions'} · the agent resumes from C${cp.ordinal} with this prompt`;
      primary.disabled = only.disabled = !ok || S.busy;
      errorEl.textContent = S.error;
    }
    async function create(mode) {
      S.busy = true; S.error = ''; update();
      try {
        await post('/api/ui/branch', { session: id, name: S.name, checkpoint: cp.id, prompt: S.prompt, mode });
        if (mode === 'restore') { go('/s/' + id + '/rollback?checkpoint=' + cp.id + '&onto=' + encodeURIComponent(S.name)); return; }
        S.data = await get('/api/ui/session', { id }); S.name = ''; S.prompt = '';
        renderAll();
      } catch (e) { S.error = e.message; }
      S.busy = false; update();
    }
    const radio = (value, title, text) => h('button', { type: 'button', role: 'radio', 'aria-checked': String(S.mode === value), class: ['radio-card', S.mode === value && 'on'], on: { click: () => { S.mode = value; renderRight(); } } },
      h('span', { class: 'radio' }), h('div', null, h('strong', null, title), h('span', { class: 'muted' }, text)));
    mount(right, h('div', { class: 'hist-head' }, h('div', { class: 't' }, icon('git-branch-plus', 15), 'New branch from C' + cp.ordinal), iconButton('x', { box: 24, size: 14, title: 'Close', onClick: () => go('/s/' + id) })),
      h('div', { class: 'br-form' },
        h('label', { class: 'field' }, h('span', null, 'Branch name'), nameInput, nameNote),
        h('label', { class: 'field' }, h('span', null, 'Agent instructions'), prompt, count),
        h('span', { class: 'strong' }, 'External state'),
        off ? callout('warn', `${site()} is not on C${cp.ordinal} right now.`, `The live state is at main @ #${pad(nowIndex(effects()) + 1)} — ${plural(after.length, 'action')} after C${cp.ordinal}. Creating a branch doesn’t move it.`, 'globe')
          : callout('ok', `${site()} is at C${cp.ordinal}.`, 'Nothing has happened after this checkpoint, so there is nothing to restore.', 'globe'),
        h('div', { class: 'radios', role: 'radiogroup', 'aria-label': 'What to do with the site' },
          radio('restore', `Restore ${site()} to C${cp.ordinal}, then continue`, 'Runs the inverse operations from the rollback preview first. You’ll review them before anything executes.'),
          radio('only', 'Create branch only', 'Saves history and instructions. The website and agent are left untouched.')),
        errorEl),
      h('div', { class: 'br-new-foot' }, button('Cancel', { kind: 'ghost', onClick: () => go('/s/' + id) }), only, primary));
    update();
  }

  function renderAll() { header(); renderLeft(); renderCentre(); renderRight(); }
  renderAll();
  return h('div', { class: 'ws br' }, left, centre, right);
}
