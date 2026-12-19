// Where a live task starts. Only well-known endings count as a bare address, so "save.Then" is not read as a site.
const FULL = /\bhttps?:\/\/[^\s"'<>)]+/i;
const BARE = /(?<![@\w.\/-])(?:[a-z0-9-]+\.)+(?:com|org|net|io|dev|app|ai|co|sh|uk|edu|gov)\b(?:\/[^\s"'<>)]*)?/i;

/** The address the task names, else the connected shop's page, else null. */
export function taskTarget(task, shop) {
  const full = FULL.exec(task), bare = full ? null : BARE.exec(task);
  const url = full ? full[0] : bare ? 'https://' + bare[0] : null;
  return url ? url.replace(/[.,;:]+$/, '') : shop || null;
}
