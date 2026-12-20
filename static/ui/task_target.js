// Where a live task starts. Only well-known endings count as a bare address, so "save.Then" is not read as a site.
const FULL = /\bhttps?:\/\/[^\s"'<>)]+/i;
const BARE = /(?<![@\w.\/-])(?:[a-z0-9-]+\.)+(?:com|org|net|io|dev|app|ai|co|sh|uk|edu|gov)\b(?:\/[^\s"'<>)]*)?/i;

// The connected shop is used only when the task is about it; anything else browses freely.
const SHOP_NAMED = /\bshopify\b|\b(?:my|our)\s+(?:(?:online|web)\s+)?(?:shop|store|products?|listings?|catalogu?e|inventory)\b/i;
const ELSEWHERE = /\b(?:amazon|ebay|jumia|etsy|google|wikipedia|youtube)\b/i;
const CHANGE = /\b(?:make|set|change|update|edit|rename|raise|lower|reduce|increase|cut|drop|discount|mark|put|archive|unpublish|publish|activate)\b/i;
const GOODS = /\b(?:espresso machine|burr grinder|pour[- ]over kettle|grinder|kettle)\b/i;
const PRODUCT_FIELD = /\bproducts?\b[^.]*\b(?:prices?|titles?|status)\b|\b(?:prices?|titles?|status)\b[^.]*\bproducts?\b/i;

function aboutShop(task) {
  if (SHOP_NAMED.test(task)) return true;
  if (ELSEWHERE.test(task) || !CHANGE.test(task)) return false;
  return GOODS.test(task) || PRODUCT_FIELD.test(task);
}

/** The address the task names, else the connected shop's page if the task is about the shop, else null. */
export function taskTarget(task, shop) {
  const full = FULL.exec(task), bare = full ? null : BARE.exec(task);
  const url = full ? full[0] : bare ? 'https://' + bare[0] : null;
  if (url) return url.replace(/[.,;:]+$/, '');
  return shop && aboutShop(task) ? shop : null;
}
