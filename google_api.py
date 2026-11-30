"""Google adapters (Gmail) over plain urllib: OAuth refresh-token auth and a transport that can be faked."""
import json
import time
import urllib.error
import urllib.request
from urllib.parse import quote, urlencode

import probes

TIMEOUT = 15
TOKEN_URL = 'https://oauth2.googleapis.com/token'
GMAIL = 'https://gmail.googleapis.com/gmail/v1/users/me'
SCOPES = ['https://www.googleapis.com/auth/gmail.modify', 'https://www.googleapis.com/auth/calendar.events', 'https://www.googleapis.com/auth/spreadsheets']


def request_json(method, url, body=None, headers=None):
    """Default transport. A str body is sent as-is (form posts); anything else as JSON. Network failure raises OSError."""
    data = body.encode() if isinstance(body, str) else None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as response:
            raw, status = response.read(2_000_001), response.status
    except urllib.error.HTTPError as error:
        raw, status = error.read(2_000_001), error.code
    try:
        return status, (json.loads(raw) if raw else {})
    except ValueError:
        return status, {'error': {'message': 'Google returned a non-JSON response'}}


class GoogleAuth:
    def __init__(self, client_id, secret, refresh_token, request=request_json, now=time.time):
        self.client_id, self.secret, self.refresh_token, self.request, self.now = client_id, secret, refresh_token, request, now
        self._token, self._expires = None, 0.0

    def token(self):
        if self._token and self.now() < self._expires - 60:
            return self._token
        form = urlencode({'client_id': self.client_id, 'client_secret': self.secret, 'refresh_token': self.refresh_token, 'grant_type': 'refresh_token'})
        status, payload = self.request('POST', TOKEN_URL, form, {'Content-Type': 'application/x-www-form-urlencoded'})
        if status != 200 or not isinstance(payload, dict) or not payload.get('access_token'):
            raise ValueError('Google sign-in failed; run scripts/google_auth.py again')
        self._token, self._expires = payload['access_token'], self.now() + float(payload.get('expires_in', 3600))
        return self._token


class GoogleProbe(probes.ProbeAdapter):
    def __init__(self, auth, request=request_json):
        self.auth, self.request = auth, request

    def _call(self, method, url, body=None):
        headers = {'Authorization': 'Bearer ' + self.auth.token()}
        if body is not None:
            headers['Content-Type'] = 'application/json'
        status, payload = self.request(method, url, body, headers)   # network failure raises OSError
        if not 200 <= status < 300:
            error = payload.get('error') if isinstance(payload, dict) else None
            message = error.get('message') if isinstance(error, dict) else error
            raise ValueError(str(message or f'{probes.SOURCE_LABEL[self.source]} returned HTTP {status}'))
        return payload


class GmailProbe(GoogleProbe):
    source = 'gmail'

    def read(self, target):
        listing = self._call('GET', f"{GMAIL}/messages?q={quote((target or {}).get('query', ''))}&maxResults=200")
        if listing.get('nextPageToken'):
            raise ValueError('Gmail query matches more than the 200-key limit; narrow the query')
        out = {}
        for message in listing.get('messages', []):
            detail = self._call('GET', f"{GMAIL}/messages/{message['id']}?format=minimal")
            out[f"gmail:msg:{message['id']}:labels"] = sorted(detail.get('labelIds', []))
        return probes.check_size(out)

    def role(self, key, before_value, after_value):
        return 'append_only' if before_value is None and 'SENT' in (after_value or []) else 'state'

    def appended_kind(self):
        return 'message'

    def restore(self, target, before, current):
        calls = []
        for key in sorted(before):
            want, have = before[key], current.get(key)
            if want is None or have is None:
                continue
            add, remove = sorted(set(want) - set(have)), sorted(set(have) - set(want))
            if add or remove:
                calls.append((key.split(':')[2], {'addLabelIds': add, 'removeLabelIds': remove}))
        for message_id, body in calls:
            self._call('POST', f'{GMAIL}/messages/{message_id}/modify', body)
        return {'calls': [f'POST messages/{m}/modify' for m, _ in calls]}
