// What can be rewound, and how the screens say when nothing can. No DOM here, so it can be tested on its own.
export const NOTHING_TO_UNDO = 'This rollback would reverse 0 changes';

const UNDOABLE = ['reversible', 'conditional'];
const MAY_HAVE_CHANGED = ['irreversible', 'unobserved', 'unresolved', 'conditional', 'reversible'];
const ENDED = ['finished', 'incomplete', 'stopped', 'failed', 'interrupted'];

/** For a task that has ended: {ids} of the steps one click rewinds, {ids: [], text} when there are none, else null. */
export function rewindOffer(data) {
  if (data.simulated || data.recovering || data.forwarding || !ENDED.includes(data.status)) return null;
  const effects = data.effects || [];
  if (!effects.length) return null;
  const can = effects.filter(e => e.status === 'completed' && UNDOABLE.includes(e.reversibility));
  const ids = can.map(e => e.id);
  if (ids.length) return { ids, text: offerText(can.filter(e => !e.page).length, can.filter(e => e.page).length) };
  if (effects.some(e => MAY_HAVE_CHANGED.includes(e.reversibility) && !['undone', 'not_completed'].includes(e.status))) {
    return { ids, text: 'Nothing here can be rewound. Steps that Time Machine cannot reverse stay as they are.' };
  }
  if (effects.some(e => e.status === 'undone')) return { ids, text: 'Nothing left to rewind: the steps that could be undone already are.' };
  return { ids, text: 'Nothing to rewind: no step in this task changed anything.' };
}

/** Opening another page changed nothing, so it is never counted as a change. */
function offerText(changes, pages) {
  const visits = `${pages} page ${pages === 1 ? 'visit' : 'visits'} can be retraced.`;
  if (!changes) return 'No change to put back. ' + visits;
  return `${changes} ${changes === 1 ? 'change' : 'changes'} can be put back${pages ? ', and ' + visits : changes > 1 ? ', newest first.' : '.'}`;
}

/** A rollback preview split into what will really be reversed (`steps`) and what will not (`left`). */
export function reversal(preview) {
  const all = (preview.view || {}).steps || [];
  const runs = all.filter(s => s.runnable !== false && !['unsupported', 'held_back'].includes(s.source));
  const given = [preview.reverses, (preview.view || {}).reverses, (preview.plan || {}).reverses].find(Number.isInteger);
  const count = given === undefined ? runs.length : given;
  const steps = count ? runs : [];
  return { count, steps, left: all.filter(s => !steps.includes(s)) };
}
