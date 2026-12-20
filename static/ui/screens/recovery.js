// Screens 07, 08 and 09: one screen with three states. 07 while the run is going, 08 when every check matched, 09 otherwise.
import { h, mount } from '../dom.js';
import { icon } from '../icons.js';
import { get, post } from '../api.js';
import { setTop } from '../shell.js';
import { go } from '../router.js';
import { button, chip, pill, modal, timeline, emptyState } from '../components.js';
import { historyColumn, pad, plural, duration, clock, liveFrame, callout } from './common.js';

const RESTORED = ['Confirmed restored', 'Reported successful'];
const OUTCOME_PILL = { 'Confirmed restored': 'Successfully restored', 'Reported successful': 'Reported successful', 'Partially restored': 'Partially restored', Failed: 'Failed',
  'Conflict detected': 'Conflict detected', Uncertain: 'Unable to verify' };

const stepIcon = state => RESTORED.includes(state) ? icon('circle-check', 17, 'var(--ok)') : state === 'running' ? h('span', { class: 'spin' }, icon('loader-circle', 17, 'var(--info)'))
  : state === 'queued' ? icon('circle-dashed', 17, 'var(--tx-3)') : state === 'not run' ? icon('circle-minus', 17, 'var(--tx-3)')
  : state === 'held_back' ? icon('circle-pause', 17, 'var(--warn)') : icon('circle-x', 17, 'var(--bad)');
const stateText = (state, sim) => RESTORED.includes(state) ? (sim ? 'simulated' : state === 'Confirmed restored' ? 'verified' : 'checked on the page') : state === 'running' ? 'running' : state === 'queued' ? 'queued' : state === 'not run' ? 'not run' : state === 'held_back' ? 'left in place' : state.toLowerCase();

function auditText(e) {
  const d = e.detail || {};
  const bits = Object.entries(d).filter(([, v]) => ['string', 'number', 'boolean'].includes(typeof v)).map(([k, v]) => `${k}: ${v}`);
  return bits.join(' · ');
}

export async function recoveryScreen({ params, query }) {
  const id = params.id;
  const S = { session: null, progress: null, result: null, audit: [], frame: null, mode: 'none', json: '', timers: [], pausing: false, note: '', accepting: false, error: '', busy: false };
  const main = h('div', { class: 'rec-main' });
  const left = h('div', { style: 'display:contents' });
  const tl = h('div', { class: 'tl-wrap' });

  async function load() {
    const [session, progress, result, audit] = await Promise.all([get('/api/ui/session', { id }), get('/api/ui/progress', { id }), get('/api/ui/recovery/result', { id }), get('/api/ui/audit', { id })]);
    S.session = session; S.progress = progress; S.result = result; S.audit = audit.events;
    // a run opened from the preview shows only that run: never the result of an earlier one
    const mine = !query.run || result.run_id === query.run || (!result.running && !!result.report && result.report.run === query.run);
    if (!mine) S.mode = result.running ? 'progress' : 'none';
    else if (result.error && !result.running) S.mode = 'error';
    else S.mode = result.running || (progress.steps.length && !progress.finished && !result.report) ? 'progress' : result.report ? 'report' : 'none';
  }

  const effects = () => S.session.effects;
  const undone = () => effects().filter(e => e.status === 'undone').map(e => e.id);

  function tags() {
    const out = {};
    const p = S.progress;
    for (const st of p.steps) {
      if (!st.effect) continue;
      if (st.state === 'running') out[st.effect] = { label: 'reverting', tone: 'info', icon: 'rotate-ccw', glyph: 'loader-circle', color: 'var(--info)' };
      else if (st.state === 'queued') out[st.effect] = { label: 'queued', tone: 'neutral', icon: 'clock' };
      else if (st.state === 'not run') out[st.effect] = { label: 'not run', tone: 'neutral', icon: 'circle-minus' };
      else if (st.state === 'held_back') out[st.effect] = { label: 'left in place', tone: 'warn', icon: 'circle-pause' };
      else if (RESTORED.includes(st.state)) out[st.effect] = { label: 'reverted', tone: 'ok', icon: 'check', dim: true };
      else out[st.effect] = { label: 'inverse failed', tone: 'bad', icon: 'x', glyph: 'circle-x', color: 'var(--bad)' };
    }
    return out;
  }

  // ---- 07: in progress --------------------------------------------------------------------------------------------------------
  function progressView() {
    const p = S.progress;
    const sim = !!S.session.simulated;
    const target = p.target;
    const current = p.steps.findIndex(x => x.state === 'running');
    const stepNo = current >= 0 ? current + 1 : Math.min(p.done + p.failed + 1, p.total || 1);
    const verified = p.fields.filter(f => f.state === 'verified').length;
    const stopped = p.interrupted;
    const head = h('div', { class: 'rec-head' },
      h('div', { class: 'grow' },
        h('div', { class: 'rec-title' }, S.result && S.result.running ? h('span', { class: 'spin' }, icon('loader-circle', 20)) : icon('history', 20),
          h('h1', null, 'Restoring ' + (target ? 'main to ' + target : 'your selection')), chip(`step ${stepNo} of ${p.total || p.steps.length}`, 'info')),
        h('p', null, [`Started ${clock(p.started)}`, `${duration(p.elapsed)} elapsed`, sim ? 'simulated — no website is contacted' : S.session.control.state === 'paused' ? 'agent paused' : null,
          sim ? null : 'nothing is marked restored until it is read back'].filter(Boolean).join(' · '))),
      button(S.pausing ? 'Pausing after this step…' : 'Pause after this step', { icon: 'pause', disabled: S.pausing || !(S.result && S.result.running), onClick: async () => {
        S.pausing = true; render(); try { await post('/api/ui/session/pause-step', { session: id }); } catch (e) { S.error = e.message; }
      } }),
      button('Abort', { kind: 'danger', icon: 'circle-x', disabled: !(S.result && S.result.running), onClick: async () => { try { await post('/api/ui/session/abort', { session: id }); } catch (e) { S.error = e.message; render(); } } }));
    const segs = h('div', { class: 'segs', role: 'img', 'aria-label': `${p.done} of ${p.steps.length} steps completed` },
      p.steps.map(st => h('span', { class: ['segbar', RESTORED.includes(st.state) ? 'done' : st.state === 'running' ? 'run' : st.state === 'queued' || st.state === 'not run' ? 'wait' : 'fail'] })));
    const legend = h('div', { class: 'seg-legend' },
      h('span', { class: 'lg ok' }, `${p.done} completed`), h('span', { class: 'lg info' }, `${p.running} running`), h('span', { class: 'lg' }, `${p.queued} pending`),
      h('span', { class: 'lg bad' }, `${p.failed} failed`), p.not_run ? h('span', { class: 'lg' }, `${p.not_run} not run`) : null,
      h('span', { class: 'lg shield' }, icon(sim ? 'film' : 'shield-check', 12), `${verified} / ${p.fields.length} checks ${sim ? 'simulated' : p.page_checked ? 'checked on the page' : 'verified'}`));
    const list = h('div', { class: 'ops' }, p.steps.map((st, i) => h('div', { class: ['op', st.state === 'running' && 'on'] },
      h('span', { class: 'op-ico' }, stepIcon(st.state)),
      h('div', { class: 'op-body' },
        h('div', { class: 'op-line' }, h('span', { class: 'faint mono' }, String(i + 1)), h('strong', { title: st.detail }, st.title || st.detail || st.step), h('span', { class: 'grow' }),
          h('span', { class: ['mono', 'op-state', RESTORED.includes(st.state) ? 'ok' : ['queued', 'running', 'not run', 'held_back'].includes(st.state) ? '' : 'bad'] }, (st.seconds ? st.seconds + ' s · ' : '') + stateText(st.state, sim))),
        st.how || st.seq ? h('div', { class: 'op-how mono' }, icon('corner-down-right', 11), h('span', null, [st.how, st.seq ? 'undoes #' + st.seq : null].filter(Boolean).join(' · '))) : null))));
    const chips = p.fields.length ? h('div', { class: 'vp' }, h('span', { class: 'eyebrow' }, p.page_checked ? 'Checks on the page' : 'Verification progress'),
      h('div', { class: 'vp-chips' }, p.fields.map(f => chip(f.field, f.state === 'verified' ? 'ok' : f.state === 'running' ? 'info' : f.state === 'failed' ? 'bad' : 'neutral',
        f.state === 'verified' ? 'check' : f.state === 'running' ? 'loader-circle' : f.state === 'failed' ? 'x' : 'circle-dashed')))) : null;
    const connected = !!(S.frame && S.frame.connected);
    const frame = sim ? h('div', { class: 'rec-frame' }, h('div', { class: 'rec-frame-head' }, chip('simulated', 'warn', 'film'), h('span', { class: 'mono' }, 'no computer')),
      h('div', { class: 'not-connected' }, icon('film', 18, 'var(--warn)'), h('span', null, 'Simulated session: reversals are played from the script. There is no browser to show.')))
      : h('div', { class: 'rec-frame' }, h('div', { class: 'rec-frame-head' }, connected ? chip('live', 'ok', 'radio') : chip('no live view', 'neutral', 'circle-dashed'), h('span', { class: 'mono' }, connected ? 'live view' : 'not connected'),
      h('span', { class: 'grow' }), connected ? h('span', { class: 'faint' }, 'Time Machine is restoring through the app’s API; the page may change') : null), liveFrame(S.frame));
    return [head, segs, legend, S.error ? h('p', { class: 'inline-error pad' }, S.error) : null,
      stopped ? h('div', { class: 'pad' }, callout('warn', stopped === 'paused' ? 'Recovery paused after a step' : 'Recovery aborted', 'Steps that did not run are not marked restored.', 'triangle-alert')) : null,
      h('div', { class: 'rec-split' }, h('div', { class: 'rec-ops' }, h('div', { class: 'rb-sec-head pad' }, h('span', { class: 'eyebrow' }, 'Inverse operations'), h('span', { class: 'faint' }, 'runs newest → oldest')), list, chips), frame)];
  }

  // ---- 08 / 09: finished ------------------------------------------------------------------------------------------------------
  const RESULT = {
    match: ['ok', 'circle-check', 'Match'], mismatch: ['bad', 'circle-x', 'Mismatch'], unverified: ['warn', 'circle-help', 'Unverified'],
  };

  function reportView() {
    const rep = S.result.report;
    const tone = rep.tone;
    const accepted = S.audit.some(e => e.kind === 'discrepancy_accepted');
    const branchName = query.branch || (S.session.branches.find(b => b.status === 'draft' && rep.args && b.checkpoint === rep.args.checkpoint) || {}).name;
    const verifiedAll = tone === 'ok' && !rep.counts.mismatch && !rep.counts.unverified && !rep.simulated && !rep.page_checked;
    const summary = [
      rep.checks ? `${rep.counts.match} of ${rep.checks} ${rep.simulated ? 'simulated checks' : 'checks'} match ${rep.target}` : `No values were compared`,
      rep.counts.mismatch ? plural(rep.counts.mismatch, 'mismatch', 'mismatches') : null, rep.counts.unverified ? `${rep.counts.unverified} unverified` : null,
      `${rep.operations.done} of ${rep.operations.total} inverse operations succeeded`, `finished ${clock(rep.finished)}`, duration(rep.duration), rep.run,
      rep.paused ? 'agent stays paused' : null].filter(Boolean).join(' · ');
    const resume = async name => {
      S.busy = true; S.error = ''; render();
      try {
        if (name) await post('/api/ui/branch/activate', { session: id, name });
        // unpausing alone does nothing for a live agent: continue unpauses it and puts it back to work on the task
        if (S.session.simulated) await post('/api/ui/session/resume', { session: id });
        else {
          const out = await post('/api/ui/autorun/continue', { session: id });
          if (!out.started && !out.queued) throw new Error(out.reason || 'no reason was given');
        }
        go('/s/' + id);
      } catch (e) { S.error = 'The agent did not continue: ' + e.message; S.busy = false; render(); }
    };
    const outcome = rep.outcome ? h('div', { class: 'outcome tone-' + rep.outcome.tone, role: 'status' }, icon(rep.outcome.tone === 'ok' ? 'shield-check' : 'triangle-alert', 16),
      h('div', { class: 'outcome-text' }, h('strong', null, rep.outcome.text), rep.simulated ? h('span', null, 'Simulated: no website was contacted.') : null,
        rep.outcome.refreshed === true ? h('span', null, 'The page in the agent browser was reloaded.') : rep.outcome.refreshed === false ? h('span', null, 'The page could not be reloaded; use Reload live view on the workspace.') : null)) : null;
    const head = h('div', { class: ['rec-head', 'banner', 'tone-' + tone] },
      h('span', { class: 'shield' }, icon(verifiedAll ? 'shield-check' : 'shield-alert', 22)),
      h('div', { class: 'grow' }, h('div', { class: 'rec-title' }, h('h1', null, rep.headline), rep.simulated ? pill('Simulated', 'warn') : null,
        pill(rep.nothing_reversed ? 'Nothing reversed' : rep.only_kept ? 'Restored · irreversible kept' : (rep.simulated && RESTORED.includes(rep.state) ? 'Simulated restore' : rep.page_checked && RESTORED.includes(rep.state) ? 'Put back, checked on the page' : OUTCOME_PILL[rep.state] || rep.state), tone)), h('p', null, summary)),
      button('Audit log', { icon: 'file-text', onClick: openAudit }),
      ...(tone === 'ok' || accepted || rep.nothing_reversed ? [
        branchName ? button('Continue on ' + branchName, { icon: 'git-branch', disabled: S.busy, onClick: () => resume(branchName) }) : null,
        button('Resume agent on main', { kind: 'primary', icon: 'play', disabled: S.busy, onClick: () => resume(null) })] : []));
    const rows = h('div', { class: 'evat' }, h('div', { class: 'evat-head' }, h('span', null, 'Field'), h('span', null, 'Expected · ' + rep.target), h('span', null, rep.simulated ? 'Actual · simulated' : 'Actual · read back after each restore'), h('span', null, 'Source'), h('span', null, 'Result')),
      rep.rows.map(r => { const [t, g, base] = RESULT[r.result]; const label = rep.simulated && r.result !== 'unverified' ? 'Sim. ' + base.toLowerCase() : base; return h('div', { class: 'evat-row' }, h('span', null, r.field), h('span', { class: 'mono' }, String(r.expected ?? '—')),
        h('span', { class: ['mono', r.result !== 'match' && 'tone-' + t, r.result !== 'match' && 'tinted'] }, String(r.actual ?? '—')), h('span', { class: 'mono faint' }, r.source),
        h('span', { class: 'res tone-' + t }, icon(g, 13), label)); }));
    const tallies = h('div', { class: 'tallies' }, chip(rep.counts.match + ' match', 'ok', 'check'), rep.counts.mismatch ? chip(rep.counts.mismatch + ' mismatch', 'bad', 'x') : null,
      rep.counts.unverified ? chip(rep.counts.unverified + ' unverified', 'warn', 'circle-help') : null);
    const failed = rep.failed.map(f => h('div', { class: 'failcard' },
      h('div', { class: 'fail-head' }, icon('circle-x', 15, 'var(--bad)'), h('strong', { title: f.detail || '' }, `Step ${f.order} · ${f.title || f.detail}${f.seq ? ' (undoes #' + f.seq + ')' : ''}`), h('span', { class: 'grow' }), f.http ? h('span', { class: 'mono bad' }, (rep.simulated ? 'scripted ' : '') + f.http) : chip(f.state, 'bad')),
      f.request ? h('pre', { class: 'raw' }, (rep.simulated ? '# scripted response — no request was sent\n' : '') + f.request + (f.response ? '\n' + f.response : '')) : null,
      f.evidence ? h('p', null, f.evidence) : null));
    const leftInPlace = (rep.held_back || []).length ? h('section', { class: 'rb-sec' }, h('span', { class: 'eyebrow' }, 'Left in place on purpose'),
      rep.held_back.map(k => h('div', { class: 'stay-row boxed' }, icon('circle-pause', 14, 'var(--warn)'), h('span', { class: 'mono faint' }, k.seq ? '#' + pad(k.seq) : ''),
        h('span', { class: 'grow' }, k.detail), h('span', { class: 'faint' }, k.reason)))) : null;
    const outside = rep.kept.length ? h('section', { class: 'rb-sec' }, h('span', { class: 'eyebrow' }, 'Outside the restore scope'),
      rep.kept.map(k => h('div', { class: 'stay-row boxed' }, icon(k.icon || 'lock', 14), h('span', { class: 'grow' }, k.detail), h('span', { class: 'faint' }, 'Irreversible — kept, never replayed; not counted as a discrepancy')))) : null;
    const interrupted = rep.interrupted ? callout('warn', rep.interrupted === 'paused' ? 'Recovery paused after a step' : 'Recovery aborted', 'Steps that did not run are not marked restored.', 'triangle-alert') : null;
    const bodyLeft = h('div', { class: 'rec-col' }, interrupted, h('div', { class: 'rb-sec-head' }, h('span', { class: 'eyebrow' }, 'Expected vs actual state'), tallies),
      rep.rows.length ? rows : emptyState('No values were compared for this recovery.'),
      failed.length ? h('span', { class: 'eyebrow bad' }, failed.length === 1 ? 'Failed operation' : 'Failed operations') : null, failed, leftInPlace, outside);

    const optionCard = o => h('button', { type: 'button', class: 'opt', on: { click: () => choose(o.key) } },
      h('div', { class: 'opt-t' }, icon({ retry: 'rotate-cw', handoff: 'wrench', accept: 'check' }[o.key] || 'info', 15), h('strong', null, o.title)), h('span', { class: 'muted' }, o.text));
    const acceptForm = S.accepting ? h('div', { class: 'opt accept' }, h('label', { class: 'field' }, h('span', { class: 'eyebrow' }, 'Audit note'),
      h('textarea', { rows: 3, placeholder: 'Why is this difference acceptable?', 'aria-label': 'Audit note', on: { input: e => { S.note = e.target.value; } } }, S.note)),
    h('div', { class: 'row' }, button('Cancel', { kind: 'ghost', size: 'sm', onClick: () => { S.accepting = false; render(); } }),
      button('Record accepted discrepancy', { kind: 'primary', size: 'sm', onClick: async () => {
        try { await post('/api/ui/recovery/accept', { session: id, note: S.note }); S.accepting = false; S.error = ''; await load(); render(); } catch (e) { S.error = e.message; render(); }
      } }))) : null;
    const bodyRight = h('div', { class: 'rec-side' },
      rep.options.length ? [h('span', { class: 'eyebrow' }, 'Recovery options'), rep.options.map(optionCard), acceptForm, S.error ? h('p', { class: 'inline-error' }, S.error) : null]
        : [h('div', { class: 'rb-sec-head' }, h('span', { class: 'eyebrow' }, 'Evidence')),
          h('div', { class: 'ev-steps' }, rep.evidence.map(ev => h('div', { class: 'e' }, icon(RESTORED.includes(ev.state) ? 'check' : 'x', 12, RESTORED.includes(ev.state) ? 'var(--ok)' : 'var(--bad)'),
            h('span', null, ev.detail + (ev.text ? ' — ' + ev.text : ''))))),
          h('p', { class: 'muted small' }, rep.simulated ? 'Simulated: these checks come from the scenario script, not from a read of any app. In a real session each value is read back from the app’s API.'
            : rep.page_checked ? 'On this site the page was opened again and read back. That is weaker than reading an app’s API: only the values listed here were checked, not everything the site holds.'
            : 'A rollback is only labelled restored when every check was read back from the app. Checks that can’t be read are reported as unverified.')],
      rep.unverified_note ? h('div', { class: 'callout tone-warn note-end' }, icon('circle-help', 14), h('div', { class: 'callout-text' }, h('span', null, rep.unverified_note))) : null);
    const simNote = rep.simulated ? h('div', { class: 'pad' }, callout('warn', 'Simulated recovery', 'This scenario is scripted. Every value and check below comes from the script; no website, API or account was contacted.', 'film')) : null;
    return [simNote, outcome ? h('div', { class: 'pad' }, outcome) : null, S.error && !rep.options.length ? h('p', { class: 'inline-error pad' }, S.error) : null, head, h('div', { class: 'rec-split report' }, bodyLeft, bodyRight)];
  }

  function choose(key) {
    const rep = S.result.report;
    if (key === 'retry') {
      const a = rep.args || {};
      go('/s/' + id + '/rollback' + (a.checkpoint ? '?checkpoint=' + a.checkpoint : a.effects && a.effects.length ? '?effects=' + a.effects.join(',') : ''));
    } else if (key === 'handoff') {
      post('/api/ui/recovery/handoff', { session: id }).then(() => { S.error = ''; return load(); }).then(render).catch(e => { S.error = e.message; render(); });
    } else if (key === 'accept') { S.accepting = true; render(); }
  }

  function openAudit() {
    const rows = S.audit.length ? S.audit.map(e => h('div', { class: 'audit-row' }, h('span', { class: 'mono faint' }, clock(e.created)), h('strong', null, e.kind.replace(/_/g, ' ')), h('span', { class: 'muted' }, auditText(e))))
      : [emptyState('Nothing has been recorded yet.')];
    modal('Audit log', h('div', { class: 'audit' }, rows), [{ label: 'Close' }], { width: 640 });
  }

  // ---- shell ----------------------------------------------------------------------------------------------------------------
  function render() {
    const s = S.session;
    setTop({ title: s.title, status: s.status, simulated: s.simulated, sessionId: id, branches: s.branches.length });
    mount(left, historyColumn({ title: 'Execution history', effects: effects(), tags: tags(), selected: null }));
    const body = S.mode === 'progress' ? progressView() : S.mode === 'report' ? reportView()
      : S.mode === 'error' ? [h('div', { class: 'rec-empty' }, callout('bad', 'The recovery did not run', S.result.error, 'triangle-alert'), button('Back to the workspace', { onClick: () => go('/s/' + id) }))]
      : [h('div', { class: 'rec-empty' }, emptyState('No recovery has run for this session yet.', 'history'), button('Back to the workspace', { onClick: () => go('/s/' + id) }))];
    mount(main, body);
    mount(tl, timeline(s.checkpoints, effects(), s.branches, null, { reverted: undone(), position: s.position && s.position.seq, rewinds: s.rewinds, onSelect: e => go('/s/' + id + '?a=' + e.id) }));
    S.json = JSON.stringify([S.mode, s, S.progress, S.result && S.result.report, S.frame, S.audit.length]);
  }

  async function pollFrame() {
    if (S.mode !== 'progress' || document.hidden) return;
    try { S.frame = await get('/api/ui/live/frame', { id }); } catch (e) { S.frame = { connected: false, reason: e.message }; }
  }

  async function tick() {
    try {
      await load();
      if (S.mode === 'progress') await pollFrame();
      const json = JSON.stringify([S.mode, S.session, S.progress, S.result && S.result.report, S.frame, S.audit.length]);
      if (json !== S.json) render();
    } catch (e) { S.error = e.message; }
  }

  // Show that the rollback is under way at once; the first read (and a live frame) can take a few seconds.
  mount(main, h('div', { class: 'rec-empty' }, h('div', { class: 'rolling', role: 'status', 'aria-live': 'polite' },
    h('span', { class: 'spin' }, icon('loader-circle', 18, 'var(--info)')),
    h('div', { class: 'outcome-text' }, h('strong', null, query.run ? 'Rolling back…' : 'Loading the recovery…'),
      h('span', null, query.run ? 'Preparing the steps. This page updates as each one is reversed and checked.' : 'Reading the latest recovery run.')),
    h('span', { class: 'bar', 'aria-hidden': 'true' }))));
  let loaded = false;
  const first = (async () => {
    try { await load(); if (S.mode === 'progress') await pollFrame(); render(); }
    catch (e) { mount(main, h('div', { class: 'rec-empty' }, callout('bad', 'Could not read the recovery', e.message, 'triangle-alert'), button('Back to the workspace', { onClick: () => go('/s/' + id) }))); }
    loaded = true;
  })();
  const timer = setInterval(() => { if (loaded && !document.hidden && !S.accepting) tick(); }, 1000);
  const screen = h('div', { class: 'ws rec' }, left, h('div', { class: 'ws-main' }, main, tl));
  screen.cleanup = () => clearInterval(timer);
  void first;
  return screen;
}
