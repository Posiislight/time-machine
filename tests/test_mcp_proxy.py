import json
import sqlite3
import tempfile
import unittest
from unittest import mock

from core import Store
from fake_mcp import FakeMcp, text
from gate import Gate
from mcp_client import McpClient
from mcp_proxy import McpProxy
from sessions import Sessions

TOOLS = [
    {'name': 'write_note', 'inputSchema': {'type': 'object', 'properties': {'id': {'type': 'string'}, 'body': {'type': 'string'}}}},
    {'name': 'list_notes', 'annotations': {'readOnlyHint': True}, 'inputSchema': {'type': 'object'}},
    {'name': 'send_email', 'inputSchema': {'type': 'object'}},
    {'name': 'pay_invoice', 'inputSchema': {'type': 'object'}},
]


class Clock:
    def __init__(self):
        self.t, self.on_sleep = 0.0, None

    def now(self):
        return self.t

    def sleep(self, s):
        if self.on_sleep:
            self.on_sleep()
        self.t += s


class ProxyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.s = Sessions(Store(self.temp.name))
        self.clock = Clock()
        self.gate = Gate(self.s, {}, {}, clock=self.clock.now, sleep=self.clock.sleep)
        self.seen = []
        handlers = {'write_note': self.write_note, 'list_notes': lambda a: text([]),
                    'send_email': lambda a: text('sent'), 'pay_invoice': lambda a: text('paid')}
        self.fake = FakeMcp(TOOLS, handlers)
        self.addCleanup(self.fake.close)
        self.proxy = McpProxy(self.gate, self.s, {'notes': McpClient(self.fake.url)}, trusted=('notes',))
        status, headers, _ = self.rpc('initialize', {'protocolVersion': '2025-06-18'})
        self.agent = headers['Mcp-Session-Id']
        self.sid = self.proxy.agents[self.agent]

    def write_note(self, args):
        self.seen.append([(e['tool'], e['status']) for e in self.s.effects(self.sid)])
        return text({'id': args.get('id')})

    def rpc(self, method, params=None, session=None, mid=1):
        headers = {'mcp-session-id': session} if session else {}
        return self.proxy.handle(json.dumps({'jsonrpc': '2.0', 'id': mid, 'method': method, 'params': params or {}}).encode(), headers)

    def call(self, name, args=None, meta=None):
        params = {'name': name, 'arguments': args or {}}
        if meta:
            params['_meta'] = meta
        return self.rpc('tools/call', params, self.agent)[2]['result']

    def test_initialize_creates_session_and_checkpoint(self):
        self.assertIn(self.sid, [x['id'] for x in self.s.list()])
        self.assertEqual(self.s.state(self.sid)['checkpoints'][0]['label'], 'Agent connected')

    def test_unknown_session_is_404(self):
        self.assertEqual(self.rpc('tools/list', session='nope')[0], 404)

    def test_notifications_return_202(self):
        status, _, payload = self.proxy.handle(json.dumps({'jsonrpc': '2.0', 'method': 'notifications/initialized'}).encode(), {})
        self.assertEqual((status, payload), (202, None))

    def test_tools_list_passthrough(self):
        names = [t['name'] for t in self.rpc('tools/list', session=self.agent)[2]['result']['tools']]
        self.assertEqual(names, ['write_note', 'list_notes', 'send_email', 'pay_invoice'])

    def test_intent_exists_when_upstream_runs(self):
        result = self.call('write_note', {'id': 'n1', 'body': 'x'})
        self.assertFalse(result['isError'])
        self.assertEqual(self.seen, [[('write_note', 'pending')]])
        e = self.s.effects(self.sid)[0]
        self.assertEqual((e['status'], e['category'], e['response']), ('completed', 'unknown', {'id': 'n1'}))
        self.assertEqual(self.s.state(self.sid)['checkpoints'][-1]['label'], 'After write_note')

    def test_trusted_read_writes_nothing(self):
        self.call('list_notes')
        self.assertEqual(self.s.effects(self.sid), [])

    def test_refused_call_never_reaches_upstream(self):
        with mock.patch.object(self.s, 'effect', side_effect=sqlite3.OperationalError('locked')), \
                self.assertLogs('gate', level='ERROR'):
            result = self.call('write_note', {'id': 'n1'})
        self.assertTrue(result['isError'])
        self.assertIn('unavailable', result['content'][0]['text'])
        self.assertEqual(self.fake.calls, [])

    def test_approval_then_retry_runs_once(self):
        first = self.call('pay_invoice', {'amount': 5})
        self.assertIn('Waiting for approval', first['content'][0]['text'])
        self.assertEqual(self.fake.calls, [])
        self.gate.approve(self.sid, self.s.effects(self.sid)[0]['id'], 'approve')
        self.assertFalse(self.call('pay_invoice', {'amount': 5})['isError'])
        self.assertEqual(len(self.fake.calls), 1)

    def test_staged_send_cancelled_in_window(self):
        def cancel():
            held = [e for e in self.s.effects(self.sid) if e['status'] == 'held']
            if held:
                self.gate.cancel(self.sid, held[0]['id'])
        self.clock.on_sleep = cancel
        result = self.call('send_email', {'to': 'me'})
        self.assertEqual(result['content'][0]['text'], 'Cancelled before release')
        self.assertEqual(self.fake.calls, [])

    def test_staged_send_released_after_window(self):
        self.assertFalse(self.call('send_email', {'to': 'me'})['isError'])
        self.assertEqual(self.clock.t, 20.0)
        self.assertEqual(self.s.effects(self.sid)[0]['status'], 'completed')

    def test_two_upstreams_prefix_names(self):
        other = FakeMcp([{'name': 'ping_it', 'inputSchema': {'type': 'object'}}], {'ping_it': lambda a: text('pong')}, sse=True)
        self.addCleanup(other.close)
        proxy = McpProxy(self.gate, self.s, {'notes': McpClient(self.fake.url), 'other': McpClient(other.url)})
        names = [m for m in proxy._load_tools()]
        self.assertIn('other__ping_it', names)
        self.assertEqual(proxy.call(self.sid, 'other__ping_it', {}, {})['content'][0]['text'], 'pong')

    def test_unknown_tool_is_an_error_result(self):
        self.assertTrue(self.call('nope')['isError'])

    def test_recording_failure_still_returns_the_upstream_result(self):
        with mock.patch.object(self.gate, 'settle', side_effect=sqlite3.OperationalError('locked')), \
                self.assertLogs('mcp_proxy', level='ERROR'):
            result = self.call('write_note', {'id': 'n1'})
        self.assertFalse(result['isError'])
        self.assertIn('could not record', result['content'][0]['text'])
        self.assertEqual(result['content'][1]['text'], '{"id": "n1"}')
        self.assertEqual(len(self.fake.calls), 1)
        self.assertEqual(self.s.effects(self.sid)[0]['status'], 'pending')

    def test_upstream_error_still_returns_its_error_when_recording_fails(self):
        with mock.patch.object(self.proxy.upstreams['notes'], 'call_tool', side_effect=ConnectionRefusedError()), \
                mock.patch.object(self.gate, 'settle', side_effect=sqlite3.OperationalError('locked')), \
                self.assertLogs('mcp_proxy', level='ERROR'):
            result = self.call('write_note', {'id': 'n2'})
        self.assertTrue(result['isError'])
        self.assertIn('nothing ran', result['content'][0]['text'])

    def test_failed_upstream_call_is_settled_and_checkpointed(self):
        with mock.patch.object(self.proxy.upstreams['notes'], 'call_tool', side_effect=ConnectionRefusedError()):
            result = self.call('write_note', {'id': 'n3'})
        self.assertTrue(result['isError'])
        self.assertEqual(self.s.effects(self.sid)[0]['status'], 'not_completed')
        self.assertEqual(self.s.state(self.sid)['checkpoints'][-1]['label'], 'After write_note')

    def test_normalize_failure_is_an_error_result_not_forwarded(self):
        with mock.patch('actions.normalize', side_effect=ValueError('bad args')):
            result = self.call('write_note', {'id': 'n1'})
        self.assertTrue(result['isError'])
        self.assertIn('could not classify', result['content'][0]['text'])
        self.assertEqual(self.fake.calls, [])

    def test_classification_failure_is_an_error_result_not_forwarded(self):
        def boom(args):
            raise ValueError('bad table')
        native = {'notes': {'write_note': {'category': boom}}}
        proxy = McpProxy(self.gate, self.s, {'notes': McpClient(self.fake.url)}, native=native)
        result = proxy.call(self.sid, 'write_note', {'id': 'n1'}, {})
        self.assertTrue(result['isError'])
        self.assertIn('could not classify', result['content'][0]['text'])
        self.assertEqual(self.fake.calls, [])


if __name__ == '__main__':
    unittest.main()
