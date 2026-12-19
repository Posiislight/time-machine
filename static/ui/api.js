// JSON helpers. Mutations carry the local token served by /api/state.
let tokenPromise = null;

async function parse(response) {
  let body = null;
  try { body = await response.json(); } catch (_) { /* not JSON */ }
  if (response.status === 401) location.assign('/login');   // hosted only: the sign-in expired
  if (!response.ok) throw new Error((body && body.error) || ('Request failed (' + response.status + ')'));
  return body;
}

function token(fresh = false) {
  if (!tokenPromise || fresh) tokenPromise = call('/api/state').then(parse).then(state => state.token).catch(e => { tokenPromise = null; throw e; });
  return tokenPromise;
}

function query(params) {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params || {})) if (v !== undefined && v !== null && v !== '') q.set(k, v);
  const text = q.toString();
  return text ? '?' + text : '';
}

/** fetch, with a plain explanation instead of the browser's bare "Failed to fetch" when the server cannot be reached. */
async function call(url, init) {
  try { return await fetch(url, init); } catch (_) {
    throw new Error(`Cannot reach the Time Machine server at ${location.host}. Check that it is still running (python server.py), then try again.`);
  }
}

export async function get(path, params) {
  return parse(await call(path + query(params), { headers: { Accept: 'application/json' } }));
}

export async function post(path, body) {
  const send = async fresh => call(path, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Local-Token': await token(fresh) },
    body: JSON.stringify(body || {}) });
  let response = await send(false);
  if (response.status === 403) response = await send(true);   // the server restarted and issued a new token
  return parse(response);
}

export const appState = () => get('/api/state');
