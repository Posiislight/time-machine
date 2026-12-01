// JSON helpers. Mutations carry the local token served by /api/state.
let tokenPromise = null;

async function parse(response) {
  let body = null;
  try { body = await response.json(); } catch (_) { /* not JSON */ }
  if (!response.ok) throw new Error((body && body.error) || ('Request failed (' + response.status + ')'));
  return body;
}

function token(fresh = false) {
  if (!tokenPromise || fresh) tokenPromise = fetch('/api/state').then(parse).then(state => state.token);
  return tokenPromise;
}

function query(params) {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params || {})) if (v !== undefined && v !== null && v !== '') q.set(k, v);
  const text = q.toString();
  return text ? '?' + text : '';
}

export async function get(path, params) {
  return parse(await fetch(path + query(params), { headers: { Accept: 'application/json' } }));
}

export async function post(path, body) {
  const send = async fresh => fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Local-Token': await token(fresh) },
    body: JSON.stringify(body || {}) });
  let response = await send(false);
  if (response.status === 403) response = await send(true);   // the server restarted and issued a new token
  return parse(response);
}

export const appState = () => get('/api/state');
