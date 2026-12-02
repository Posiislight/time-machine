// Roll forward: put back actions a rollback undid. A dry-run preview in a dialog over the workspace; nothing runs until
// Confirm. The same dialog then shows each step as it is put back and checked, and the result.
import { h, mount } from '../dom.js';
import { icon } from '../icons.js';
import { get, post } from '../api.js';
import { go } from '../router.js';
import { chip, modal } from '../components.js';
import { workspaceScreen } from './workspace.js';
import { pad, plural, callout } from './common.js';

const RESTORED = ['Confirmed restored', 'Reported successful'];

function badge(step) {
  if (step.source === 'unsupported') return chip('Ask the agent', 'neutral', 'message-square');
  if (step.source === 'demo') return chip('Simulated', 'info', 'play');
  return chip('Put back & check', 'ok', 'shield-check');
}

function stateIcon(state) {
  if (!state) return icon('circle-dashed', 16, 'var(--tx-3)');
  if (state === 'running') return h('span', { class: 'spin' }, icon('loader-circle', 16, 'var(--info)'));
  if (RESTORED.includes(state)) return icon('circle-check', 16, 'var(--ok)');
  if (state === 'Unsupported') return icon('message-square', 16, 'var(--tx-2)');
  return icon('circle-x', 16, 'var(--bad)');
}

const stateWord = state => (!state ? 'waiting' : state === 'running' ? 'putting back…' : state === 'Confirmed restored' ? 'back · verified'
  : state === 'Reported successful' ? 'back · reported' : state === 'Unsupported' ? 'left for the agent' : state.toLowerCase());

export async function forwardScreen({ params, query }) {
  const id = params.id;
  const backdrop = await workspaceScreen({ params, query: {} });
  const S = {
    checkpoint: query.checkpoint || null, effects: query.effects ? query.effects.split(',').filter(Boolean) : null,
    preview: null, error: '', phase: 'preview', busy: false, progress: null, timer: null, loadError: '',
  };
  const body = h('div', { class: 'fw' });
  const title = h('h2', null);
  const stage = h('span', null);
  const head = h('div', { class: 'rb-head' }, h('div', { class: 'rb-title' },
    h('div', { class: 'rb-eyebrow' }, h('span', { class: 'eyebrow' }, 'Roll forward'), stage), title));

  async function load() {
    S.loadError = '';
    try { S.preview = await get('/api/ui/forward/preview', { id, checkpoint: S.checkpoint, effects: S.effects ? S.effects.join(',') : null }); }
    catch (e) { S.preview = null; S.loadError = e.message; }
  }

  function heading() {
    const v = S.preview && S.preview.view;
    if (S.phase === 'running') return 'Rolling forward…';
    if (S.phase === 'done') return 'Roll forward finished';
    if (!v) return 'Roll forward';
    if (v.target) return `Roll forward to checkpoint C${v.target.ordinal}`;
    return `Put back ${plural(v.steps.length, 'undone step')}`;
  }

  function targetChips() {
    const v = S.preview && S.preview.view;
    if (!v || S.phase !== 'preview') return null;
    const pick = async (checkpoint, effects) => { S.checkpoint = checkpoint; S.effects = effects; await load(); render(); };
    const all = h('button', { type: 'button', class: ['fw-target', !S.checkpoint && !S.effects && 'on'], on: { click: () => pick(null, null) } },
      `Every undone step (${v.undone})`);
    const marks = v.targets.map(t => h('button', { type: 'button', class: ['fw-target', S.checkpoint === t.id && 'on'], title: t.label,
      on: { click: () => pick(t.id, null) } }, `Forward to C${t.ordinal} · ${t.label} (${t.count})`));
    const chosen = S.effects ? h('button', { type: 'button', class: 'fw-target on', disabled: true }, `The steps you picked (${S.effects.length})`) : null;
    return h('div', { class: 'fw-targets' }, h('span', { class: 'eyebrow' }, 'Go forward to'), chosen, all, marks);
  }

  function stepList() {
    const v = S.preview.view;
    const states = {};
    for (const st of (S.progress && S.progress.steps) || []) states[st.step] = st.state;
    for (const st of (S.progress && S.progress.result && S.progress.result.steps) || []) states[st.step] = st.state;
    return h('ol', { class: 'fw-steps' }, v.steps.map((s, i) => {
      const state = S.phase === 'preview' ? null : states[s.id] || (s.source === 'unsupported' && S.phase === 'done' ? 'Unsupported' : null);
      const tone = state === 'running' ? 'run' : RESTORED.includes(state) ? 'ok' : state && state !== 'Unsupported' ? 'bad' : null;
      return h('li', { class: ['fw-step', s.source === 'unsupported' && 'skip', tone] },
        S.phase === 'preview' ? h('span', { class: 'seq-n' }, String(i + 1)) : stateIcon(state),
        h('span', { class: 'mono faint' }, '#' + pad(s.seq)),
        h('strong', { title: s.detail }, s.title || s.detail),
        S.phase === 'preview' ? badge(s) : h('span', { class: 'faint' }, stateWord(state)),
        h('span', { class: 'how mono' }, s.source === 'unsupported' ? s.note : s.how || s.note || ''));
    }));
  }

  function outcome() {
    const p = S.progress || {};
    if (p.error) return callout('bad', 'The roll forward did not run', p.error, 'triangle-alert');
    const r = p.result;
    if (!r) return null;
    const back = r.steps.filter(s => RESTORED.includes(s.state)).length;
    const left = r.steps.filter(s => s.state === 'Unsupported').length;
    const stopped = r.steps.find(s => !RESTORED.includes(s.state) && s.state !== 'Unsupported');
    if (stopped) return callout('warn', `Stopped at #${pad(seqOf(stopped.effect))}: ${stopped.state}`, stopped.evidence + (back ? ` · ${plural(back, 'step')} put back before it.` : '') + ' The rest was not touched.', 'triangle-alert');
    return callout('ok', `Rolled forward: ${plural(back, 'step')} put back and checked`,
      (left ? `${plural(left, 'step')} could not be put back by Time Machine — ask the agent to do ${left === 1 ? 'it' : 'them'} again. ` : '')
      + (r.demo ? 'Simulated: the script was played back, no website was contacted.' : 'The timeline and live view now show the steps in effect again.'), 'shield-check');
  }

  const seqOf = eid => { const s = S.preview.view.steps.find(x => x.effect === eid); return s ? s.seq : '?'; };

  function render() {
    title.textContent = heading();
    mount(stage, S.phase === 'preview' ? chip('Dry run', 'info', 'eye') : S.phase === 'running' ? chip('Running', 'info', 'loader-circle') : chip('Finished', 'ok', 'check'));
    if (S.loadError) { mount(body, callout('bad', 'Nothing to roll forward', S.loadError, 'info')); refreshFoot(); return; }
    const v = S.preview.view, plan = S.preview.plan;
    const intro = S.phase === 'preview'
      ? callout('info', 'Nothing has been run yet.', v.demo ? 'Simulated session: putting steps back is played from the script. No website is contacted and checks are simulated.'
        : `For each step Time Machine checks the value is still what the rollback left, writes the recorded value back${v.host ? ' to ' + v.host : ''}, then reads it again. A step counts as back only when every value matches.`, 'eye')
      : S.phase === 'running'
        ? h('div', { class: 'rolling', role: 'status', 'aria-live': 'polite' }, h('span', { class: 'spin' }, icon('loader-circle', 16, 'var(--info)')),
          h('div', { class: 'outcome-text' }, h('strong', null, 'Rolling forward…'), h('span', null, 'Putting each step back and checking it. You can watch the timeline behind this dialog.')),
          h('span', { class: 'bar', 'aria-hidden': 'true' }))
        : outcome();
    const blocked = S.phase === 'preview' && plan.blocked ? callout('bad', 'This roll forward is blocked', plan.reasons.join(' '), 'triangle-alert') : null;
    const none = S.phase === 'preview' && !v.runnable ? callout('warn', 'Time Machine cannot put these back itself', 'They were done on the page or through a tool it cannot write back to. Ask the agent to do them again.', 'message-square') : null;
    mount(body, intro, blocked, none, targetChips(),
      h('div', { class: 'rb-sec-head' }, h('span', { class: 'eyebrow' }, S.phase === 'preview' ? 'Will be put back · runs in this order' : 'Steps'),
        h('span', { class: 'faint' }, 'oldest first')),
      stepList(), S.error ? h('p', { class: 'inline-error' }, S.error) : null);
    refreshFoot();
  }

  let dialog;
  const actions = () => {
    if (S.phase === 'running') return [{ label: 'Rolling forward…', kind: 'primary', icon: 'loader-circle', disabled: true }];
    if (S.phase === 'done') return [{ label: 'Done', kind: 'primary', icon: 'check', onClick: () => { go('/s/' + id); return 'quiet'; } }];
    const v = S.preview && S.preview.view, plan = S.preview && S.preview.plan;
    return [{ label: 'Cancel', kind: 'ghost' },
      { label: S.busy ? 'Starting roll forward…' : 'Confirm roll forward', kind: 'primary', icon: S.busy ? 'loader-circle' : 'redo-2',
        disabled: S.busy || !v || plan.blocked || !v.runnable, onClick: confirm }];
  };
  function refreshFoot() { if (dialog) dialog.setActions(actions()); }

  async function poll() {
    try { S.progress = await get('/api/ui/forward/result', { id }); } catch (e) { S.progress = { error: e.message, steps: [] }; }
    if (!S.progress.running && (S.progress.result || S.progress.error)) { S.phase = 'done'; clearInterval(S.timer); S.timer = null; }
    render();
  }

  async function confirm() {
    S.busy = true; S.error = ''; refreshFoot();
    try {
      await post('/api/ui/forward/start', { session: id, receipt: S.preview.plan.receipt, checkpoint: S.checkpoint, effects: S.effects });
      S.phase = 'running'; S.busy = false; S.progress = { steps: [] }; render();
      S.timer = setInterval(poll, 700);
      poll();
    } catch (e) { S.error = e.message; S.busy = false; render(); }
    return false;   // keep the dialog open: it shows the progress
  }

  await load();
  dialog = modal('Roll forward', body, actions(), { width: 860, head, flush: true, onClose: () => go('/s/' + id) });
  render();
  const inner = backdrop.cleanup;
  backdrop.cleanup = () => { if (S.timer) clearInterval(S.timer); dialog.close(true); if (inner) inner(); };
  return backdrop;
}
