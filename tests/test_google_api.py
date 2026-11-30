import unittest
from unittest import mock
from urllib.parse import parse_qs, quote

import google_api
import probes
from google_api import GmailProbe, GoogleAuth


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


class RegistryTests(unittest.TestCase):
    ENV = {'STORE_URL': '', 'STORE_ADMIN_TOKEN': ''}

    def test_google_probes_need_all_three_settings(self):
        for missing in ('GOOGLE_CLIENT_ID', 'GOOGLE_CLIENT_SECRET', 'GOOGLE_REFRESH_TOKEN'):
            env = {**self.ENV, 'GOOGLE_CLIENT_ID': 'a', 'GOOGLE_CLIENT_SECRET': 'b', 'GOOGLE_REFRESH_TOKEN': 'c', missing: ''}
            with mock.patch.dict('os.environ', env):
                self.assertFalse({'gmail', 'calendar', 'sheets'} & set(probes.registry()))

    def test_registry_builds_google_probes_without_network(self):
        env = dict(self.ENV, GOOGLE_CLIENT_ID='a', GOOGLE_CLIENT_SECRET='b', GOOGLE_REFRESH_TOKEN='c')
        with mock.patch.dict('os.environ', env), mock.patch.object(google_api, 'request_json', side_effect=AssertionError('network')):
            reg = probes.registry()
        self.assertIn('gmail', reg)
        self.assertEqual({a.auth for a in reg.values() if hasattr(a, 'auth')}, {reg['gmail'].auth})


if __name__ == '__main__':
    unittest.main()
