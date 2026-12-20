// Screen 02: action inspector (right panel of the workspace).
import { h } from '../dom.js';
import { icon } from '../icons.js';
import { chip, pill, reversibility, tabs, stateTable, diffRows, section, emptyState, iconButton, readableKey } from '../components.js';

const INVERSE = {
  restore: 'Restore the recorded before-state through the service that owns it',
  restore_conditional: 'Restore the before-state, only while the current state is unchanged',
  recipe: 'Run the recorded recipe to undo this change',
};

const pad = n => String(n).padStart(2, '0');

function hostAndPath(resource) {
  try { const u = new URL(resource); return [u.host, u.pathname + (u.search || '')]; } catch (_) { return [String(resource || ''), '']; }
}

/** What "roll forward" would put back from the chosen step: that step if it was undone, otherwise every undone step
 *  before it. null when there is none. */
export function rollForwardOffer(effects, index) {
  const undone = effects.map((e, i) => ({ id: e.id, i })).filter(x => effects[x.i].status === 'undone');
  const own = undone.find(x => x.i === index);
  if (own) return { ids: [own.id], label: `Put back #${pad(index + 1)} (roll forward)` };
  const before = undone.filter(x => x.i < index);
  if (!before.length) return null;
  const what = before.length > 2 ? `${before.length} steps` : before.map(x => '#' + pad(x.i + 1)).join(' and ');
  return { ids: before.map(x => x.id), label: 'Roll forward: put back ' + what };
}

/** Evidence rows from a verification record: [{key, expected, actual, ok}] or a plain object. */
function checks(record, labels) {
  const detail = record.detail;
  const name = k => (labels && labels[k]) || readableKey(k);
  if (Array.isArray(detail)) return detail.map(d => ({ label: d.key, text: d.ok === false ? `${name(d.key)} expected ${d.expected}, got ${d.actual}` : `${name(d.key)} ${d.actual}`, ok: d.ok !== false }));
  if (detail && typeof detail === 'object') return Object.entries(detail).map(([k, v]) => ({ label: k, text: `${k} ${typeof v === 'object' ? JSON.stringify(v) : v}`, ok: record.result === 'match' }));
  return [];
}

/**
 * ctx: {effects, index, detail, tab, setTab, close, step(delta), nav: {rollback, checkpoint, compare, rewind, undo, forward, select}, checkpointFor}
 */
export function inspector(ctx) {
  const { effects, index, detail, tab, setTab, close, step, nav, checkpoint } = ctx;
  const effect = effects[index];
  const number = pad(index + 1);
  const [host, path] = hostAndPath((detail.raw.resources || [])[0]);
  const response = detail.raw.response || {};
  const dependents = detail.dependencies.filter(d => d.relation === 'dependent');
  const byId = new Map(effects.map((e, i) => [e.id, { e, n: pad(i + 1) }]));
  const sim = !!detail.simulated;
  const verified = !sim && detail.evidence.some(v => v.result === 'match' && v.tier !== 'simulated');

  const head = h('div', { class: 'insp-head' },
    h('div', { class: 'insp-top' }, h('div', { class: 'insp-id' }, h('span', { class: 'eyebrow' }, 'Action'), h('span', { class: 'mono' }, `#${number} · act_${effect.id.slice(0, 5)}`)),
      h('div', { style: 'display:flex;gap:2px' }, iconButton('chevron-up', { box: 24, size: 14, title: 'Previous action', onClick: () => step(-1), disabled: index === 0 }),
        iconButton('chevron-down', { box: 24, size: 14, title: 'Next action', onClick: () => step(1), disabled: index === effects.length - 1 }),
        iconButton('x', { box: 24, size: 14, title: 'Close inspector', onClick: close }))),
    h('h2', { class: 'insp-title' }, detail.title || detail.what),
    h('div', { class: 'insp-row' }, chip(effect.tool, 'neutral', null, { mono: true }), reversibility(detail.reversibility), effect.flagged ? h('span', { title: detail.flag || '' }, pill('Flagged', 'warn')) : null),
    h('div', { class: 'insp-row' }, host ? [icon('globe', 12, 'var(--tx-3)'), h('span', null, host)] : null,
      h('span', { class: 'mono' }, [path, response.demo_time, response.seconds ? response.seconds + ' s' : null].filter(Boolean).join(' · '))),
    h('div', { class: 'insp-tabs' }, tabs([{ key: 'overview', label: 'Overview' }, { key: 'evidence', label: 'Evidence' }, { key: 'raw', label: 'Raw event' }], tab, setTab)));

  const overview = () => {
    const rows = diffRows(detail.before, detail.after, effect.flagged ? 'warn' : 'info', detail.order, detail.labels);
    const evidenceChecks = detail.evidence.flatMap(v => checks(v, detail.labels));
    const others = effects.map((e, i) => ({ e, n: pad(i + 1) })).filter(x => x.e.id !== effect.id && !detail.dependencies.some(d => d.effect === x.e.id));
    return [
      section('What happened', null, h('p', null, detail.narrative || detail.what)),
      detail.reasoning && detail.title && detail.reasoning !== detail.title ? section('Agent’s reasoning (written before the action, not verified)', null, h('p', { class: 'muted' }, detail.reasoning))
        : detail.description && detail.title && detail.description !== detail.title ? section('Recorded description', null, h('p', { class: 'muted' }, detail.description)) : null,
      section('State before → after', rows.length ? h('button', { type: 'button', class: 'link', on: { click: nav.compare } }, 'Compare states') : null,
        rows.length ? stateTable(rows) : h('p', { class: 'muted' }, 'No state was recorded for this action.')),
      section('Reversibility · inverse operation', verified ? h('span', { class: 'ok-note', title: 'A later read of the app matched the expected values' }, icon('shield-check', 12), 'checked by reading the app')
        : sim ? h('span', { class: 'faint' }, icon('film', 12), ' simulated — not checked against a real app') : null,
        h('div', { class: 'inset' }, h('span', { class: 'm' }, detail.inverse ? `${detail.inverse}${detail.before && Object.keys(detail.before).length ? '  ' + Object.entries(detail.before).map(([k, v]) => `${(detail.labels && detail.labels[k]) || readableKey(k)} ← ${v}`).join(' · ') : ''}` : 'No inverse operation'),
          h('span', { class: 's' }, INVERSE[detail.inverse] || (detail.reversibility === 'irreversible' ? 'This action cannot be taken back; a compensating action can be proposed.' : 'No recorded way to undo this action.')))),
      section('Dependencies', null, h('div', null,
        detail.dependencies.map(d => {
          const target = byId.get(d.effect);
          return h('div', { class: 'dep' }, h('span', { class: 'n' }, target ? '#' + target.n : '—'),
            h('button', { type: 'button', class: 't', title: target ? target.e.description : '', on: { click: () => nav.select(d.effect) } }, target ? target.e.description : d.effect),
            d.relation === 'dependent' ? chip('affected', 'warn') : chip('depends on', 'neutral'));
        }),
        others.length ? h('div', { class: 'dep' }, h('span', { class: 'n' }, '—'),
          h('span', { class: 't' }, others.slice(0, 4).map(x => '#' + x.n).join(' · ') + (others.length > 4 ? ` · +${others.length - 4}` : '')), chip('independent', 'ok')) : null,
        !detail.dependencies.length && !others.length ? h('p', { class: 'muted' }, 'No other actions.') : null)),
      section(sim ? 'Verification evidence (simulated)' : 'Verification evidence', detail.evidence.length ? h('button', { type: 'button', class: 'link', on: { click: () => setTab('evidence') } }, 'Open evidence') : null,
        evidenceChecks.length ? h('div', { class: 'evidence' }, evidenceChecks.slice(0, 4).map(c => h('div', { class: 'e' }, icon(c.ok ? 'check' : 'x', 12, c.ok ? 'var(--ok)' : 'var(--bad)'), h('span', null, c.text))))
          : h('p', { class: 'muted' }, 'Not verified yet.')),
    ];
  };

  const simulatedCheck = v => sim || v.tier === 'simulated';
  const evidence = () => (detail.evidence.length ? [sim ? h('div', { class: 'callout tone-warn', style: 'margin:12px' }, icon('film', 14), h('div', { class: 'callout-text' }, h('strong', null, 'Simulated evidence'),
      h('span', null, 'These values come from the scenario script. No API or page was read; nothing here proves a real restore.'))) : null,
    ...detail.evidence.map(v => h('div', { class: 'section' },
    h('div', { class: 'section-head' }, h('span', { class: 'eyebrow' }, simulatedCheck(v) ? `${v.source || 'script'} · simulated, not contacted` : `${v.source} · ${v.tier === 'service' ? 'read from the API' : v.tier === 'page' ? 'read from the page' : v.tier}`),
      simulatedCheck(v) ? chip(v.result === 'match' ? 'Simulated match' : 'Simulated ' + v.result, 'warn', 'film') : chip(v.result === 'match' ? 'Match' : v.result, v.result === 'match' ? 'ok' : 'warn', v.result === 'match' ? 'shield-check' : 'triangle-alert')),
    h('div', { class: 'evidence' }, checks(v, detail.labels).map(c => h('div', { class: 'e' }, icon(c.ok ? 'check' : 'x', 12, c.ok ? 'var(--ok)' : 'var(--bad)'), h('span', null, c.text)))),
    h('span', { class: 'faint mono', style: 'font-size:11px' }, v.created || '')))] : [emptyState('No verification evidence recorded for this action.')]);

  const raw = () => [h('div', { class: 'section' }, h('pre', { class: 'raw' }, JSON.stringify(detail.raw, null, 2)))];

  const dependentSeqs = dependents.map(d => '#' + (byId.get(d.effect) || { n: '?' }).n);
  const reason = dependents.length
    ? `“Undo only #${number}” is unavailable: ${dependentSeqs.join(' and ')} depend${dependents.length === 1 ? 's' : ''} on this action and would be left inconsistent.` : null;
  const act = (glyph, label, onClick, opts = {}) => h('button', { type: 'button', class: ['act-btn', opts.primary && 'primary'], disabled: !!opts.disabled, on: { click: onClick }, title: opts.title || null },
    glyph === 'diamond' ? h('span', { class: 'ckpt-diamond', style: 'width:9px;height:9px' }) : icon(glyph, opts.primary ? 14 : 13, opts.disabled ? 'var(--tx-3)' : null), h('span', null, label));
  const notRun = detail.reversibility === 'not-run';
  const readOnly = notRun || detail.reversibility === 'read-only';
  const undone = effect.status === 'undone';
  const ahead = nav.forward ? rollForwardOffer(effects, index) : null;
  const foot = h('div', { class: 'insp-foot' },
    ahead ? act('redo-2', ahead.label, () => nav.forward(ahead.ids), { primary: true }) : null,
    undone && nav.forward ? null
    : readOnly ? h('div', { class: 'why nothing-to-undo' }, icon('eye', 13), h('span', null, notRun ? 'This step never ran, so there is nothing to undo.' : 'This step changed nothing itself, so there is nothing to undo.'))
      : detail.reversibility === 'irreversible'
        ? act('lock', 'Compensation options for #' + number, nav.irreversible, { primary: !ahead })
        : act('eye', `Preview rollback of #${number}${dependents.length ? ` and ${dependents.length} dependent${dependents.length === 1 ? '' : 's'}` : ''}`, nav.rollback, { primary: !ahead }),
    h('div', { class: 'pair' }, act('diamond', checkpoint ? `Inspect checkpoint C${checkpoint.ordinal}` : 'No checkpoint before this', nav.checkpoint, { disabled: !checkpoint }),
      act('columns-2', 'Compare states', nav.compare)),
    h('div', { class: 'pair' }, act('git-branch-plus', 'Rewind & branch', nav.rewind, { disabled: !checkpoint, title: checkpoint ? '' : 'Needs a checkpoint before this action' }),
      readOnly || undone || detail.reversibility === 'irreversible' ? null : act('ban', `Undo only #${number}`, nav.undo, { disabled: dependents.length > 0, title: reason || '' })),
    reason && !readOnly ? h('div', { class: 'why' }, icon('info', 12), h('span', null, reason)) : null);

  const body = h('div', { class: 'insp-body' }, tab === 'evidence' ? evidence() : tab === 'raw' ? raw() : overview());
  return h('aside', { class: 'inspector', 'aria-label': 'Action inspector' }, head, body, foot);
}
