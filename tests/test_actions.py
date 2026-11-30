import unittest

import actions


class ActionTests(unittest.TestCase):
    def test_redacts_sensitive_keys_at_depth(self):
        value = {'to': 'a@example.com', 'auth': {'Authorization': 'Bearer x'}, 'items': [{'api_key': 'k', 'n': 1}]}
        self.assertEqual(actions.redact(value), {'to': 'a@example.com', 'auth': {'Authorization': '[redacted]'},
                                                 'items': [{'api_key': '[redacted]', 'n': 1}]})

    def test_truncates_long_strings_unless_asked_not_to(self):
        long = 'x' * 20000
        out = actions.redact({'body': long})['body']
        self.assertTrue(out.startswith('x' * 16384))
        self.assertTrue(out.endswith('…[truncated 3616 bytes]'))
        self.assertEqual(actions.redact(long, truncate=False), long)

    def test_hash_ignores_key_order_and_uses_raw_values(self):
        self.assertEqual(actions.args_hash('m', 't', {'a': 1, 'b': 2}), actions.args_hash('m', 't', {'b': 2, 'a': 1}))
        self.assertNotEqual(actions.args_hash('m', 't', {'password': 'p1'}), actions.args_hash('m', 't', {'password': 'p2'}))

    def test_normalize_shape(self):
        a = actions.normalize('mcp', 'maritime', 'write_file', {'path': '/data/a', 'token': 's'}, session='s1')
        self.assertEqual((a['channel'], a['server'], a['tool'], a['session']), ('mcp', 'maritime', 'write_file', 's1'))
        self.assertEqual(a['args_redacted'], {'path': '/data/a', 'token': '[redacted]'})
        self.assertEqual(a['args']['token'], 's')
        self.assertEqual(actions.normalize('mcp', 'm', 't', {}, idempotency_key='abc')['args_hash'], 'tm:abc')

    def test_normalize_rejects_non_object(self):
        with self.assertRaises(ValueError):
            actions.normalize('mcp', 'm', 't', ['x'])


if __name__ == '__main__':
    unittest.main()
