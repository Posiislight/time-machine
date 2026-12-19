"""Hosted mode: lets Time Machine run on a public host behind one password. Off unless TIME_MACHINE_HOSTED=1.

Locally the server answers only this computer. Hosted, it listens on every interface, so every request needs a signed
login cookie; the two exceptions are the login page with its health check, and POST /mcp, which agents call with the token."""
import base64
import hashlib
import hmac
import html
import os
import time
from http.cookies import CookieError, SimpleCookie

COOKIE = 'tm_login'
LIFETIME = 7 * 24 * 3600
MIN_PASSWORD = 16
MAX_FORM = 4096
WRONG_DELAY = 1.0   # seconds a wrong guess waits


def enabled(env=os.environ):
    return env.get('TIME_MACHINE_HOSTED', '').strip() == '1'


def password(env=os.environ):
    """The hosted password. Raises rather than ever serving a public address without one."""
    value = env.get('TIME_MACHINE_PASSWORD', '').strip()
    if len(value) < MIN_PASSWORD:
        raise ValueError(f'Hosted mode needs TIME_MACHINE_PASSWORD with at least {MIN_PASSWORD} characters')
    return value


def same(a, b):
    return hmac.compare_digest(str(a or '').encode(), str(b or '').encode())


def _sign(secret, expires):
    key = hashlib.sha256(b'time-machine-login:' + secret.encode()).digest()
    return base64.urlsafe_b64encode(hmac.new(key, str(expires).encode(), hashlib.sha256).digest()).decode().rstrip('=')


def cookie(secret, now=None):
    """A Set-Cookie value. Changing the password signs everyone out."""
    expires = int(time.time() if now is None else now) + LIFETIME
    return f'{COOKIE}={expires}.{_sign(secret, expires)}; Path=/; Max-Age={LIFETIME}; HttpOnly; Secure; SameSite=Lax'


def signed_in(header, secret, now=None):
    try:
        jar = SimpleCookie(header or '')
    except CookieError:
        return False
    expires, _, signature = (jar[COOKIE].value if COOKIE in jar else '').partition('.')
    if not (expires.isascii() and expires.isdigit() and len(expires) < 13):
        return False
    return same(signature, _sign(secret, int(expires))) and int(expires) > (time.time() if now is None else now)


def page(error=''):
    note = f'<p role="alert">{html.escape(error)}</p>' if error else ''
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Sign in · Time Machine</title><style>body{{font:16px system-ui,sans-serif;background:#f6f6f7;color:#1a1a1a;display:grid;place-items:center;min-height:100vh;margin:0}}
form{{background:#fff;border:1px solid #ddd;border-radius:10px;padding:28px;width:min(320px,80vw);display:grid;gap:12px}}h1{{font-size:20px;margin:0}}
input,button{{font:inherit;padding:10px;border-radius:6px;border:1px solid #bbb}}button{{background:#1a1a1a;color:#fff;cursor:pointer}}p{{color:#b00020;margin:0}}</style></head>
<body><form method="post" action="/login"><h1>Time Machine</h1>{note}<label for="password">Password</label>
<input id="password" name="password" type="password" autocomplete="current-password" required autofocus><button type="submit">Sign in</button></form></body></html>'''.encode()


def default_upstreams(conn, env=os.environ):
    """A host has no connections.json unless one is added, so the Maritime connection is built from its key."""
    key = env.get('MARITIME_API_KEY', '').strip()
    if key and not conn['upstreams']:
        conn['upstreams']['maritime'] = {'url': 'https://mcp.maritime.sh/mcp', 'headers': {'Authorization': 'Bearer ' + key}}
    return conn
