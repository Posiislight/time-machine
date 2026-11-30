import json
import os
import tempfile
import unittest
from pathlib import Path

import connections


class ConnectionsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'connections.json'

    def tearDown(self):
        self.temp.cleanup()

    def write(self, data):
        self.path.write_text(json.dumps(data), encoding='utf-8')

    def test_missing_file_gives_defaults(self):
        conn = connections.load(self.path)
        self.assertEqual((conn['upstreams'], conn['observed_ttl']), ({}, 30))

    def test_valid_file(self):
        self.write({'upstreams': {'maritime': {'url': 'https://mcp.maritime.sh/mcp', 'headers': {'Authorization': 'Bearer mk_1'}}},
                    'trusted': ['maritime']})
        conn = connections.load(self.path)
        self.assertEqual(connections.public(conn), [{'name': 'maritime', 'url': 'https://mcp.maritime.sh/mcp'}])
        self.assertEqual(conn['trusted'], ['maritime'])

    def test_plain_http_to_other_hosts_is_refused(self):
        self.write({'upstreams': {'x': {'url': 'http://example.com/mcp'}}})
        with self.assertRaisesRegex(ValueError, 'https'):
            connections.load(self.path)

    def test_url_rules(self):
        ok = ['https://mcp.maritime.sh/mcp', 'http://127.0.0.1:8080/mcp']
        bad = ['http://127.0.0.1.evil.example/mcp', 'http://127.0.0.1:80@attacker.example/mcp',
               'https://user:pw@host.example/mcp', 'http://example.com/mcp']
        for url in ok:
            self.write({'upstreams': {'x': {'url': url}}})
            connections.load(self.path)
        for url in bad:
            self.write({'upstreams': {'x': {'url': url}}})
            with self.assertRaisesRegex(ValueError, 'url must be https'):
                connections.load(self.path)

    def test_template_placeholders_must_be_replaced(self):
        self.assertTrue(connections.write_template(self.path))
        self.assertFalse(connections.write_template(self.path))
        with self.assertRaisesRegex(ValueError, 'placeholder'):
            connections.load(self.path)
        if os.name != 'nt':
            self.assertEqual(self.path.stat().st_mode & 0o077, 0)


if __name__ == '__main__':
    unittest.main()
