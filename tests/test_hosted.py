import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import hosted
import server
from core import Store

PASSWORD = 'correct horse battery staple'


class RulesTests(unittest.TestCase):
    def test_hosting_without_a_long_password_is_refused(self):
        for value in ('', '   ', 'short'):
            with self.assertRaises(ValueError):
                hosted.password({'TIME_MACHINE_PASSWORD': value})
        self.assertFalse(hosted.enabled({}))

    def test_cookie_expires_and_cannot_be_altered_or_reused_after_a_password_change(self):
        value = hosted.cookie(PASSWORD, now=1000).split(';')[0]
        self.assertTrue(hosted.signed_in(value, PASSWORD, now=1001))
        self.assertFalse(hosted.signed_in(value, PASSWORD, now=1000 + hosted.LIFETIME))
        self.assertFalse(hosted.signed_in(value, PASSWORD + 'x', now=1001))
        self.assertFalse(hosted.signed_in(value.replace('=6', '=9', 1), PASSWORD, now=1001))
        for bad in (None, '', 'tm_login=', 'tm_login=1.', 'tm_login=²²²²²²²²²².x', 'tm_login=9999999999', 'tm_login=99999999999999999999.x'):
            self.assertFalse(hosted.signed_in(bad, PASSWORD), bad)

    def test_maritime_connection_comes_from_the_key_only_when_none_is_configured(self):
        made = hosted.default_upstreams({'upstreams': {}}, {'MARITIME_API_KEY': 'k'})
        self.assertEqual(made['upstreams']['maritime']['headers'], {'Authorization': 'Bearer k'})
        own = {'upstreams': {'other': {'url': 'https://x'}}}
        self.assertEqual(list(hosted.default_upstreams(own, {'MARITIME_API_KEY': 'k'})['upstreams']), ['other'])
        self.assertEqual(hosted.default_upstreams({'upstreams': {}}, {})['upstreams'], {})


class HostedServerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.saved = Path(self.temp.name) / 'settings.json'
        for p in (patch.multiple(server, HOSTED=True, PASSWORD=PASSWORD, SAVED=self.saved, store=Store(self.temp.name)), patch.object(hosted, 'WRONG_DELAY', 0)):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.temp.cleanup)

    def ask(self, method, path, body=b'', signed=False, **headers):
        head = {'Host': 'time-machine.example', 'Content-Length': str(len(body)), **{k.replace('_', '-'): v for k, v in headers.items()}}
        if signed:
            head['Cookie'] = hosted.cookie(PASSWORD).split(';')[0]
        raw = f'{method} {path} HTTP/1.0\r\n'.encode() + ''.join(f'{k}: {v}\r\n' for k, v in head.items()).encode() + b'\r\n' + body
        out = bytearray()

        class Connection:
            def makefile(self, *a): return io.BytesIO(raw)
            def sendall(self, value): out.extend(value)
        server.Handler(Connection(), ('10.0.0.1', 1), None)
        top, payload = bytes(out).split(b'\r\n\r\n', 1)
        return int(top.split()[1]), top.decode(), payload

    def test_nothing_is_readable_without_signing_in(self):
        for path in ('/api/state', '/api/sessions', '/api/connections', '/api/ui/sessions', '/api/fs/overview', '//api/state'):
            status, _, body = self.ask('GET', path)
            self.assertEqual(status, 401, path)
            self.assertNotIn(server.token.encode(), body)
        for path in ('/', '/classic', '/static/ui/main.js'):
            status, head, _ = self.ask('GET', path)
            self.assertEqual(status, 303, path)
            self.assertIn('Location: /login', head)

    def test_the_token_alone_opens_mcp_and_nothing_else(self):
        ping = b'{"jsonrpc":"2.0","id":1,"method":"ping"}'
        self.assertEqual(self.ask('POST', '/api/settings', b'{}', X_Local_Token=server.token)[0], 401)
        self.assertEqual(self.ask('POST', '/mcp', ping)[0], 401)
        self.assertEqual(self.ask('POST', '/mcp', ping, X_Local_Token='wrong')[0], 401)
        with patch.object(server, 'runtime', return_value={'proxy': type('P', (), {'handle': lambda *a: (200, {}, {'ok': 1})})()}):
            self.assertEqual(self.ask('POST', '/mcp', ping, X_Local_Token=server.token)[0], 200)

    def test_signing_in_sets_a_protected_cookie_and_a_wrong_password_does_not(self):
        status, head, _ = self.ask('POST', '/login', b'password=wrong')
        self.assertEqual(status, 401)
        self.assertNotIn('Set-Cookie', head)
        status, head, _ = self.ask('POST', '/login', b'password=' + PASSWORD.replace(' ', '+').encode())
        self.assertEqual(status, 303)
        for part in ('HttpOnly', 'Secure', 'SameSite=Lax'):
            self.assertIn(part, head)
        for bad in (b'', b'x' * 5000):
            self.assertEqual(self.ask('POST', '/login', bad)[0], 400)

    def test_signed_in_requests_work_but_writes_still_need_the_token(self):
        self.assertEqual(self.ask('GET', '/api/state', signed=True)[0], 200)
        self.assertEqual(self.ask('GET', '/', signed=True)[0], 200)
        self.assertEqual(self.ask('POST', '/api/sample', b'{}', signed=True)[0], 403)
        self.assertEqual(self.ask('POST', '/api/sample', b'{}', signed=True, X_Local_Token=server.token)[0], 200)

    def test_settings_are_kept_on_the_disk_and_env_is_left_alone(self):
        with patch.dict(os.environ), patch.object(server, 'BASE', Path(self.temp.name)):
            body = json.dumps({'OPENROUTER_MODEL': 'new/model', 'MARITIME_API_KEY': ''}).encode()
            self.assertEqual(self.ask('POST', '/api/settings', body, signed=True, X_Local_Token=server.token)[0], 200)
            self.assertEqual(os.environ['OPENROUTER_MODEL'], 'new/model')
            self.assertFalse((Path(self.temp.name) / '.env').exists())
        self.assertEqual(json.loads(self.saved.read_text()), {'OPENROUTER_MODEL': 'new/model'})

    def test_health_check_is_open_and_says_nothing(self):
        status, _, body = self.ask('GET', '/healthz')
        self.assertEqual((status, json.loads(body)), (200, {'ok': True}))


if __name__ == '__main__':
    unittest.main()
