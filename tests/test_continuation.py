import json
import tempfile
import unittest

from continuation import Continuation
from core import Store
from fake_mcp import FakeMcp, text
from gate import Gate
from mcp_client import McpClient
from mcp_proxy import McpProxy
from sessions import Sessions


class ContinuationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.s = Sessions(Store(self.temp.name))
        self.sid = self.s.create('C', {'agent': {'recovery': 'logical', 'state': {}}})
        self.made = self.s.effect(self.sid, 'c', 'external', 'completed', 'create_contact on crm', before={'name': 'old'},
                                  meta={'category': 'create', 'resources': ['contact:c9']})
        self.c = Continuation(self.s)
        self.run = {'state': 'Partially restored',
                    'steps': [{'effect': self.made, 'detail': 'create_contact on crm', 'state': 'Reported successful'},
                              {'effect': 'x', 'detail': 'update_deal on crm', 'state': 'Conflict detected'}],
                    'kept': [{'effect': 'm', 'detail': 'send_email on mail', 'state': 'Irreversible'}]}

    def test_summary_fields(self):
        summary = self.c.publish(self.sid, self.run)
        self.assertEqual(summary['reversed'], ['create_contact on crm'])
        self.assertEqual(summary['removed_resources'], ['contact:c9'])
        self.assertEqual(summary['irreversible'], ['send_email on mail'])
        self.assertEqual(summary['unresolved_conflicts'], ['update_deal on crm'])
        self.assertEqual(summary['remaining_obligations'], ['Redo or reconsider: create_contact on crm'])
        self.assertFalse(summary['memory_restored'])
        self.assertEqual(self.c.latest(self.sid)['state'], 'Partially restored')

    def test_take_delivers_once(self):
        self.c.publish(self.sid, self.run)
        block = self.c.take(self.sid)
        self.assertIn('Time Machine rewound part of this task', block)
        self.assertIn('memory of the task was not changed', block)
        self.assertIsNone(self.c.take(self.sid))
        self.assertIn('continuation_delivered', [e['kind'] for e in self.s.state(self.sid)['events']])

    def test_proxy_prepends_the_block_once(self):
        fake = FakeMcp([{'name': 'echo', 'inputSchema': {'type': 'object'}}], {'echo': lambda a: text('hi')})
        self.addCleanup(fake.close)
        proxy = McpProxy(Gate(self.s), self.s, {'x': McpClient(fake.url)}, continuation=self.c)
        self.c.publish(self.sid, self.run)
        first = proxy.call(self.sid, 'echo', {}, {})
        self.assertIn('Time Machine rewound', first['content'][0]['text'])
        self.assertEqual(first['content'][1]['text'], 'hi')
        self.assertEqual(len(proxy.call(self.sid, 'echo', {'n': 2}, {})['content']), 1)


if __name__ == '__main__':
    unittest.main()
