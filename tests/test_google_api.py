import unittest
from unittest import mock
from urllib.parse import parse_qs, quote, urlparse

import google_api
import probes
from google_api import CalendarProbe, GmailProbe, GoogleAuth, SheetsProbe


class FakeGoogle:
    """Transport double: routes is a list of (method, url-substring, status, payload)."""
    def __init__(self, routes=()):
        self.routes, self.calls = list(routes), []

    def __call__(self, method, url, body=None, headers=None):
        self.calls.append((method, url, body, headers or {}))
        for m, part, status, payload in self.routes:
            if m == method and part in url:
                return status, payload
        return 404, {'error': {'message': 'no route ' + url}}


TOKEN_OK = ('POST', 'oauth2.googleapis.com/token', 200, {'access_token': 'at-1', 'expires_in': 3600})


def make(probe_cls, *routes):
    fake = FakeGoogle([TOKEN_OK, *routes])
    auth = GoogleAuth('cid', 'sec', 'rt', request=fake, now=lambda: 1000.0)
    return fake, probe_cls(auth, request=fake)


class AuthTests(unittest.TestCase):
    def test_token_is_cached_until_expiry(self):
        clock = [1000.0]
        fake = FakeGoogle([TOKEN_OK])
        auth = GoogleAuth('cid', 'sec', 'rt', request=fake, now=lambda: clock[0])
        self.assertEqual(auth.token(), 'at-1')
        clock[0] += 3000
        self.assertEqual(auth.token(), 'at-1')
        self.assertEqual(len(fake.calls), 1)
        body = parse_qs(fake.calls[0][2])
        self.assertEqual(body['grant_type'], ['refresh_token'])
        self.assertEqual(body['refresh_token'], ['rt'])
        clock[0] += 600   # inside the 60 s margin before expiry
        auth.token()
        self.assertEqual(len(fake.calls), 2)

    def test_bad_refresh_token_names_the_fix(self):
        fake = FakeGoogle([('POST', 'oauth2.googleapis.com/token', 400, {'error': 'invalid_grant'})])
        with self.assertRaises(ValueError) as ctx:
            GoogleAuth('cid', 'sec', 'secret-refresh', request=fake).token()
        self.assertEqual(str(ctx.exception), 'Google sign-in failed; run scripts/google_auth.py again')


class GmailTests(unittest.TestCase):
    def test_gmail_read_keys_sorted_labels(self):
        fake, probe = make(GmailProbe,
                           ('GET', 'messages?q=', 200, {'messages': [{'id': 'm1'}, {'id': 'm2'}]}),
                           ('GET', 'messages/m1', 200, {'id': 'm1', 'labelIds': ['TM-test', 'INBOX']}),
                           ('GET', 'messages/m2', 200, {'id': 'm2'}))
        snap = probe.read({'query': 'label:TM-test in:inbox'})
        self.assertEqual(snap, {'gmail:msg:m1:labels': ['INBOX', 'TM-test'], 'gmail:msg:m2:labels': []})
        listing = [c for c in fake.calls if 'messages?q=' in c[1]][0]
        self.assertEqual(listing[1], 'https://gmail.googleapis.com/gmail/v1/users/me/messages?q=' + quote('label:TM-test in:inbox') + '&maxResults=200')
        self.assertTrue(all(c[3].get('Authorization') == 'Bearer at-1' for c in fake.calls if 'gmail' in c[1]))
        self.assertTrue(any(c[1].endswith('messages/m1?format=minimal') for c in fake.calls))

    def test_gmail_read_refuses_a_second_page(self):
        _, probe = make(GmailProbe, ('GET', 'messages?q=', 200, {'messages': [{'id': 'm1'}], 'nextPageToken': 'x'}))
        with self.assertRaises(ValueError) as ctx:
            probe.read({'query': 'in:anywhere'})
        self.assertIn('200', str(ctx.exception))

    def test_gmail_error_never_leaks_the_token(self):
        _, probe = make(GmailProbe, ('GET', 'messages?q=', 403, {'error': {'message': 'Insufficient Permission'}}))
        with self.assertRaises(ValueError) as ctx:
            probe.read({'query': 'x'})
        self.assertIn('Insufficient Permission', str(ctx.exception))
        self.assertNotIn('at-1', str(ctx.exception))

    def test_non_json_success_is_an_error_not_data(self):
        _, probe = make(GmailProbe, ('GET', 'messages?q=', 200, {'error': {'message': 'Google returned a non-JSON response'}}))
        with self.assertRaises(ValueError):
            probe.read({'query': 'x'})

    def test_gmail_restore_readds_inbox(self):
        fake, probe = make(GmailProbe, ('POST', 'messages/m1/modify', 200, {}))
        done = probe.restore({'query': 'x'}, {'gmail:msg:m1:labels': ['INBOX', 'TM-test']}, {'gmail:msg:m1:labels': ['TM-test']})
        modify = [c for c in fake.calls if c[0] == 'POST' and 'modify' in c[1]]
        self.assertEqual(len(modify), 1)
        self.assertEqual(modify[0][1], 'https://gmail.googleapis.com/gmail/v1/users/me/messages/m1/modify')
        self.assertEqual(modify[0][2], {'addLabelIds': ['INBOX'], 'removeLabelIds': []})
        self.assertEqual(len(done['calls']), 1)

    def test_gmail_restore_skips_keys_missing_on_either_side(self):
        fake, probe = make(GmailProbe)
        probe.restore({}, {'gmail:msg:m1:labels': None, 'gmail:msg:m2:labels': ['A']}, {'gmail:msg:m1:labels': ['A']})
        self.assertFalse([c for c in fake.calls if 'modify' in c[1]])

    def test_new_sent_message_is_append_only(self):
        _, probe = make(GmailProbe)
        self.assertEqual(probe.role('gmail:msg:m9:labels', None, ['SENT']), 'append_only')
        self.assertEqual(probe.role('gmail:msg:m9:labels', ['INBOX'], ['INBOX', 'SENT']), 'state')
        self.assertEqual(probe.role('gmail:msg:m9:labels', None, ['INBOX']), 'state')
        self.assertEqual(probe.appended_kind(), 'message')


class CalendarTests(unittest.TestCase):
    EV = {'summary': 'Sync', 'start': '2026-12-01T10:00:00Z', 'end': '2026-12-01T11:00:00Z'}

    def test_calendar_read_shapes_events(self):
        fake, probe = make(CalendarProbe, ('GET', '/events?', 200, {'items': [
            {'id': 'e1', 'summary': 'Sync', 'start': {'dateTime': '2026-12-01T10:00:00Z'}, 'end': {'dateTime': '2026-12-01T11:00:00Z'}},
            {'id': 'e2', 'summary': 'Holiday', 'start': {'date': '2026-12-25'}, 'end': {'date': '2026-12-26'}}]}))
        snap = probe.read({'calendar': 'me@x.com', 'from': '2026-12-01T00:00:00Z', 'to': '2026-12-31T00:00:00Z', 'q': 'TM'})
        self.assertEqual(snap['calendar:event:e1'], self.EV)
        self.assertEqual(snap['calendar:event:e2'], {'summary': 'Holiday', 'start': '2026-12-25', 'end': '2026-12-26'})
        url = [c[1] for c in fake.calls if '/events' in c[1]][0]
        self.assertTrue(url.startswith('https://www.googleapis.com/calendar/v3/calendars/me%40x.com/events?'))
        q = parse_qs(urlparse(url).query)
        self.assertEqual((q['singleEvents'], q['q'], q['timeMin'], q['timeMax']), (['true'], ['TM'], ['2026-12-01T00:00:00Z'], ['2026-12-31T00:00:00Z']))

    def test_calendar_restore_deletes_placed_events(self):
        fake, probe = make(CalendarProbe, ('DELETE', '/events/new1', 204, {}))
        done = probe.restore({'calendar': 'primary'}, {'calendar:event:new1': None}, {'calendar:event:new1': self.EV})
        deletes = [c[1] for c in fake.calls if c[0] == 'DELETE']
        self.assertEqual(deletes, ['https://www.googleapis.com/calendar/v3/calendars/primary/events/new1'])
        self.assertEqual(len(done['calls']), 1)

    def test_calendar_restore_leaves_unrelated_events_alone(self):
        fake, probe = make(CalendarProbe, ('DELETE', '/events/new1', 204, {}))
        other = dict(self.EV, summary='Other')
        probe.restore({'calendar': 'primary'}, {'calendar:event:new1': None},
                      {'calendar:event:new1': self.EV, 'calendar:event:other1': other, 'calendar:event:other2': other})
        writes = [(c[0], c[1]) for c in fake.calls if c[0] != 'POST' or 'oauth2' not in c[1]]
        self.assertEqual(writes, [('DELETE', 'https://www.googleapis.com/calendar/v3/calendars/primary/events/new1')])

    def test_calendar_restore_patches_and_reinserts(self):
        fake, probe = make(CalendarProbe, ('PATCH', '/events/e1', 200, {}), ('POST', '/events', 200, {'id': 'fresh'}))
        day = {'summary': 'Holiday', 'start': '2026-12-25', 'end': '2026-12-26'}
        probe.restore({'calendar': 'primary'}, {'calendar:event:e1': self.EV, 'calendar:event:e2': day},
                      {'calendar:event:e1': dict(self.EV, summary='Moved')})
        patch = [c for c in fake.calls if c[0] == 'PATCH'][0]
        self.assertEqual(patch[2], {'summary': 'Sync', 'start': {'dateTime': self.EV['start']}, 'end': {'dateTime': self.EV['end']}})
        insert = [c for c in fake.calls if c[0] == 'POST' and c[1].endswith('/events')][0]
        self.assertEqual(insert[2], {'summary': 'Holiday', 'start': {'date': '2026-12-25'}, 'end': {'date': '2026-12-26'}})

    def test_calendar_reinserted_event_matches_by_content(self):
        probe = CalendarProbe(None)
        ev = self.EV
        detail = probe.matches({'calendar:event:e1': ev}, {'calendar:event:e7': dict(ev)}, ['calendar:event:e1'])
        self.assertEqual(len(detail), 1)
        self.assertTrue(detail[0]['ok'])
        self.assertEqual(detail[0]['matched_id'], 'e7')
        other = probe.matches({'calendar:event:e1': ev}, {'calendar:event:e7': dict(ev, summary='Else')}, ['calendar:event:e1'])
        self.assertFalse(other[0]['ok'])
        self.assertNotIn('matched_id', other[0])
        # an event that is itself a before key is never a stand-in
        self.assertFalse(probe.matches({'calendar:event:e1': ev, 'calendar:event:e2': ev}, {'calendar:event:e2': ev}, ['calendar:event:e1'])[0]['ok'])
        # a placed event that was deleted compares None with None
        self.assertTrue(probe.matches({'calendar:event:n': None}, {}, ['calendar:event:n'])[0]['ok'])

    def test_calendar_deleted_event_is_conditional(self):
        probe = CalendarProbe(None)
        self.assertEqual(probe.reversibility({'calendar:event:e1': self.EV}, {}), 'conditional')
        self.assertEqual(probe.reversibility({'calendar:event:e1': self.EV}, {'calendar:event:e1': dict(self.EV, summary='b')}), 'reversible')
        self.assertEqual(probe.reversibility({}, {'calendar:event:e1': self.EV}), 'reversible')
        self.assertEqual(probe.reversibility({'calendar:event:placed': None}, {}), 'reversible')


class SheetsTests(unittest.TestCase):
    def test_sheets_keys_use_a1_offsets(self):
        fake, probe = make(SheetsProbe, ('GET', '/values/', 200, {'range': 'Sheet1!C2:C4', 'values': [['10'], ['20'], ['30']]}))
        snap = probe.read({'spreadsheet': 'S1', 'range': 'Sheet1!C2:C4'})
        self.assertEqual(snap, {'sheets:S1!C2': '10', 'sheets:S1!C3': '20', 'sheets:S1!C4': '30'})
        self.assertEqual(fake.calls[-1][1], 'https://sheets.googleapis.com/v4/spreadsheets/S1/values/' + quote('Sheet1!C2:C4', safe=''))

    def test_sheets_rectangle_and_empty_cells(self):
        _, probe = make(SheetsProbe, ('GET', '/values/', 200, {'values': [['a', 'b'], ['c']]}))
        snap = probe.read({'spreadsheet': 'S1', 'range': 'B2:D4'})
        self.assertEqual(len(snap), 9)
        self.assertEqual((snap['sheets:S1!B2'], snap['sheets:S1!C2'], snap['sheets:S1!D2']), ('a', 'b', ''))
        self.assertEqual((snap['sheets:S1!B3'], snap['sheets:S1!C3'], snap['sheets:S1!B4']), ('c', '', ''))

    def test_sheets_column_letters_roll_over(self):
        _, probe = make(SheetsProbe, ('GET', '/values/', 200, {'values': [['x', 'y']]}))
        self.assertEqual(sorted(probe.read({'spreadsheet': 'S', 'range': 'Z1:AA1'})), ['sheets:S!AA1', 'sheets:S!Z1'])

    def test_sheets_restore_writes_before_grid(self):
        fake, probe = make(SheetsProbe, ('PUT', '/values/', 200, {}))
        before = {'sheets:S1!B2': 'a', 'sheets:S1!C2': 'b', 'sheets:S1!B3': 'c', 'sheets:S1!C3': ''}
        done = probe.restore({'spreadsheet': 'S1', 'range': 'Sheet1!B2:C3'}, before, {k: 'x' for k in before})
        puts = [c for c in fake.calls if c[0] == 'PUT']
        self.assertEqual(len(puts), 1)
        self.assertTrue(puts[0][1].endswith('/values/' + quote('Sheet1!B2:C3', safe='') + '?valueInputOption=RAW'))
        self.assertEqual(puts[0][2]['values'], [['a', 'b'], ['c', '']])
        self.assertEqual(len(done['calls']), 1)

    def test_sheets_restore_of_a_subset_does_not_clobber_other_cells(self):
        fake, probe = make(SheetsProbe, ('PUT', '/values/', 200, {}))
        probe.restore({'spreadsheet': 'S1', 'range': 'Sheet1!B2:C3'}, {'sheets:S1!C3': 'z'}, {'sheets:S1!C3': 'x'})
        puts = [c for c in fake.calls if c[0] == 'PUT']
        self.assertEqual(len(puts), 1)
        self.assertIn('/values/' + quote('Sheet1!C3', safe=''), puts[0][1])
        self.assertEqual(puts[0][2]['values'], [['z']])


class RegistryTests(unittest.TestCase):
    ENV = {'STORE_URL': '', 'STORE_ADMIN_TOKEN': ''}

    def test_google_probes_need_all_three_settings(self):
        for missing in ('GOOGLE_CLIENT_ID', 'GOOGLE_CLIENT_SECRET', 'GOOGLE_REFRESH_TOKEN'):
            env = {**self.ENV, 'GOOGLE_CLIENT_ID': 'a', 'GOOGLE_CLIENT_SECRET': 'b', 'GOOGLE_REFRESH_TOKEN': 'c', missing: ''}
            with mock.patch.dict('os.environ', env):
                self.assertFalse({'gmail', 'calendar', 'sheets'} & set(probes.registry()))

    def test_registry_builds_google_probes_without_network(self):
        env = dict(self.ENV, GOOGLE_CLIENT_ID='a', GOOGLE_CLIENT_SECRET='b', GOOGLE_REFRESH_TOKEN='c', SHOPIFY_STORE='')   # a local .env must not leak in
        with mock.patch.dict('os.environ', env), mock.patch('urllib.request.urlopen', side_effect=AssertionError('network')) as urlopen:
            reg = probes.registry()
        urlopen.assert_not_called()
        self.assertEqual(set(reg), {'gmail', 'calendar', 'sheets', 'page'})
        self.assertEqual({a.auth for a in reg.values() if hasattr(a, 'auth')}, {reg['gmail'].auth})


if __name__ == '__main__':
    unittest.main()
