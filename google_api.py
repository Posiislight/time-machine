"""Google adapters (Gmail, Calendar, Sheets) over plain urllib: OAuth refresh-token auth and a transport that can be faked."""
import json
import re
import time
import urllib.error
import urllib.request
from urllib.parse import quote, urlencode

import probes

TIMEOUT = 15
TOKEN_URL = 'https://oauth2.googleapis.com/token'
CALENDAR = 'https://www.googleapis.com/calendar/v3/calendars'
SHEETS = 'https://sheets.googleapis.com/v4/spreadsheets'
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
        if 200 <= status < 300 and isinstance(payload, dict) and 'error' in payload:   # request_json's non-JSON fallback
            raise ValueError(f'{probes.SOURCE_LABEL[self.source]} returned an unreadable response')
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

    def appended_kind(self, keys=None):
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


def _when(value):
    return {'date': value} if re.fullmatch(r'\d{4}-\d{2}-\d{2}', value or '') else {'dateTime': value}


def _event_body(event):
    return {'summary': event['summary'], 'start': _when(event['start']), 'end': _when(event['end'])}


class CalendarProbe(GoogleProbe):
    source = 'calendar'
    PREFIX = 'calendar:event:'

    def _base(self, target):
        return f"{CALENDAR}/{quote((target or {}).get('calendar') or 'primary', safe='')}/events"

    def read(self, target):
        target = target or {}
        params = {'singleEvents': 'true', 'maxResults': 200}
        for param, name in (('timeMin', 'from'), ('timeMax', 'to'), ('q', 'q')):
            if target.get(name):
                params[param] = target[name]
        listing = self._call('GET', self._base(target) + '?' + urlencode(params))
        if listing.get('nextPageToken'):
            raise ValueError('Calendar window matches more than the 200-key limit; narrow the window or query')
        out = {}
        for item in listing.get('items', []):
            span = lambda part: part.get('dateTime') or part.get('date')
            out[self.PREFIX + item['id']] = {'summary': item.get('summary', ''), 'start': span(item.get('start', {})), 'end': span(item.get('end', {}))}
        return probes.check_size(out)

    def reversibility(self, before, after):
        return 'conditional' if any(v is not None and k not in after for k, v in before.items()) else 'reversible'   # a re-inserted event gets a new ID

    def restore(self, target, before, current):
        base, calls = self._base(target), []
        for key in sorted(before):   # only the changed keys: anything else in `current` is not ours to touch
            if before[key] is None and current.get(key) is not None:
                calls.append(('DELETE', f'{base}/{quote(key[len(self.PREFIX):], safe="")}', None))
        for key in sorted(before):
            want, have, event_id = before[key], current.get(key), key[len(self.PREFIX):]
            if want is not None and have is not None and want != have:
                calls.append(('PATCH', f'{base}/{quote(event_id, safe="")}', _event_body(want)))
        for key in sorted(before):
            if before[key] is not None and current.get(key) is None:
                calls.append(('POST', base, _event_body(before[key])))
        for method, url, body in calls:
            self._call(method, url, body)
        return {'calls': [f'{m} {u[len(CALENDAR):]}' for m, u, _ in calls]}

    def matches(self, before, actual, keys):
        taken, detail = set(), []
        for key in keys:
            want, got = before.get(key), actual.get(key)
            row = {'key': key, 'expected': want, 'actual': got, 'ok': want == got}
            if key not in actual and want is not None:
                for other in sorted(actual):
                    if other not in before and other not in taken and actual[other] == want:
                        taken.add(other)
                        row.update(ok=True, actual=actual[other], matched_id=other[len(self.PREFIX):])
                        break
            detail.append(row)
        return detail


_CELL = re.compile(r'^(?:(.+)!)?\$?([A-Za-z]+)\$?(\d+)(?::\$?([A-Za-z]+)\$?(\d+))?$')


def _col_number(letters):
    n = 0
    for ch in letters.upper():
        n = n * 26 + ord(ch) - 64
    return n


def _col_letters(n):
    out = ''
    while n:
        n, r = divmod(n - 1, 26)
        out = chr(65 + r) + out
    return out


def _parse_range(text):
    m = _CELL.match(text or '')
    if not m:
        raise ValueError(f'Sheets range {text!r} must be A1 cells like Sheet1!C2:C4')
    sheet, c1, r1, c2, r2 = m.groups()
    col, row = _col_number(c1), int(r1)
    return sheet, col, row, (_col_number(c2) if c2 else col), (int(r2) if r2 else row)


class SheetsProbe(GoogleProbe):
    source = 'sheets'

    def _url(self, target, cells=None):
        return f"{SHEETS}/{quote(target['spreadsheet'], safe='')}/values/{quote(cells or target['range'], safe='')}"

    def read(self, target):
        _, col, row, col2, row2 = _parse_range(target['range'])
        grid = self._call('GET', self._url(target)).get('values', [])
        out = {}
        for r in range(row, row2 + 1):
            cells = grid[r - row] if r - row < len(grid) else []
            for c in range(col, col2 + 1):
                value = cells[c - col] if c - col < len(cells) else ''   # Google omits empty cells
                out[f"sheets:{target['spreadsheet']}!{_col_letters(c)}{r}"] = value
        return probes.check_size(out)

    def restore(self, target, before, current):
        sheet, col, row, col2, row2 = _parse_range(target['range'])
        prefix, prefix_sheet = f"sheets:{target['spreadsheet']}!", (sheet + '!') if sheet else ''
        cell = lambda c, r: f'{prefix}{_col_letters(c)}{r}'
        rows = range(row, row2 + 1)
        cols = range(col, col2 + 1)
        puts = []
        if all(before.get(cell(c, r)) is not None for r in rows for c in cols):   # the whole range is known: one write
            puts.append((target['range'], [[before[cell(c, r)] for c in cols] for r in rows]))
        else:   # a changed subset: write only those cells so the rest of the range is untouched
            for key in sorted(before):
                if key.startswith(prefix) and before[key] is not None:
                    puts.append((prefix_sheet + key[len(prefix):], [[before[key]]]))
        for cells, values in puts:
            self._call('PUT', self._url(target, cells) + '?valueInputOption=RAW', {'range': cells, 'majorDimension': 'ROWS', 'values': values})
        return {'calls': [f'PUT values/{cells}' for cells, _ in puts]}
