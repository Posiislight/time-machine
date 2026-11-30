"""One-time Google consent: prints a refresh token to paste into .env (never written to disk by this script).

python scripts/google_auth.py     needs GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in .env
"""
import json, os, secrets, sys, threading, urllib.error, urllib.parse, urllib.request, webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
env_file = ROOT / '.env'
if env_file.exists():
    for l in env_file.read_text(encoding='utf-8-sig').splitlines():
        if '=' in l and not l.lstrip().startswith('#'):
            k, v = l.split('=', 1); os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
from google_api import SCOPES, TOKEN_URL

AUTH_URL = 'https://accounts.google.com/o/oauth2/v2/auth'


def main():
    cid, secret = os.environ.get('GOOGLE_CLIENT_ID', ''), os.environ.get('GOOGLE_CLIENT_SECRET', '')
    if not cid or not secret:
        sys.exit('Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in .env first (OAuth client of type Desktop app).')
    state, result, done = secrets.token_urlsafe(24), {}, threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            parsed = urllib.parse.urlparse(self.path)
            q = {k: v[0] for k, v in urllib.parse.parse_qs(parsed.query).items()}
            if parsed.path != '/' or not ({'code', 'error'} & set(q)):
                self.send_response(404); self.end_headers(); return
            if q.get('state') != state:   # not our redirect: refuse it and keep waiting for the real one
                self.send_response(400); self.send_header('Content-Type', 'text/plain; charset=utf-8'); self.end_headers()
                self.wfile.write(b'Unexpected request (state mismatch); ignored.'); return
            ok = 'code' in q
            result.update(code=q.get('code'), error=None if ok else q.get('error'))
            self.send_response(200); self.send_header('Content-Type', 'text/plain; charset=utf-8'); self.end_headers()
            self.wfile.write(b'Done - you can close this tab and return to the terminal.' if ok else b'Sign-in failed; see the terminal.')
            done.set()

        def log_message(self, *args):
            pass

    server = HTTPServer(('127.0.0.1', 0), Handler)
    redirect = f'http://127.0.0.1:{server.server_address[1]}'
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = AUTH_URL + '?' + urllib.parse.urlencode({'client_id': cid, 'redirect_uri': redirect, 'response_type': 'code', 'scope': ' '.join(SCOPES),
                                                   'access_type': 'offline', 'prompt': 'consent', 'state': state})
    print('Opening your browser to sign in with the TEST Google account. If nothing opens, visit:\n' + url)
    webbrowser.open(url)
    if not done.wait(300) or not result.get('code'):
        server.shutdown(); sys.exit('Sign-in did not complete: ' + str(result.get('error') or 'timed out'))
    server.shutdown()
    form = urllib.parse.urlencode({'code': result['code'], 'client_id': cid, 'client_secret': secret, 'redirect_uri': redirect, 'grant_type': 'authorization_code'}).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(TOKEN_URL, data=form, method='POST'), timeout=15) as r:
            token = json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            reason = json.loads(e.read() or b'{}').get('error_description', e.code)
        except (ValueError, AttributeError):
            reason = e.code
        sys.exit('Google refused the code: ' + str(reason))
    if not token.get('refresh_token'):
        sys.exit('Google returned no refresh token; revoke the app at myaccount.google.com/permissions and run again.')
    print('\nPaste this line into .env (it is not saved anywhere else):\n\nGOOGLE_REFRESH_TOKEN=' + token['refresh_token'])


if __name__ == '__main__':
    main()
