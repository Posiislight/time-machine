import http.client
import socket
import unittest
import urllib.error
from unittest import mock

from fake_mcp import FakeMcp, text
from mcp_client import McpClient, McpError

TOOLS = [{'name': 'echo', 'inputSchema': {'type': 'object', 'properties': {'v': {'type': 'string'}}}}]


class McpClientTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeMcp(TOOLS, {'echo': lambda a: text({'v': a.get('v')})}, version='3.1')
        self.addCleanup(self.fake.close)

    def test_initialize_list_and_call(self):
        c = McpClient(self.fake.url)
        self.assertEqual(c.list_tools()[0]['name'], 'echo')   # initializes on first use
        self.assertEqual(c.server_info['version'], '3.1')
        self.assertEqual(c.call_tool('echo', {'v': 'hi'})['content'][0]['text'], '{"v": "hi"}')
        self.assertEqual(self.fake.calls[0]['session'], 'up-1')

    def test_sse_reply_skips_notifications(self):
        sse = FakeMcp(TOOLS, {'echo': lambda a: text('ok')}, sse=True)
        self.addCleanup(sse.close)
        self.assertEqual(McpClient(sse.url).call_tool('echo', {})['content'][0]['text'], 'ok')

    def test_rpc_error_raises(self):
        with self.assertRaisesRegex(McpError, 'Unknown tool nope'):
            McpClient(self.fake.url).call_tool('nope', {})

    def test_http_error_raises(self):
        c = McpClient('http://x/mcp', request=lambda *a: (500, {}, b'oops'))
        with self.assertRaisesRegex(McpError, 'HTTP 500'):
            c.initialize()

    def test_timeout_is_timeout_error(self):
        def slow(*args):
            raise socket.timeout('timed out')
        with self.assertRaises(TimeoutError):
            McpClient('http://x/mcp', request=slow).initialize()

    def test_refused_connection(self):
        # Mocked: this host times out on closed loopback ports instead of refusing.
        with mock.patch('urllib.request.urlopen',
                        side_effect=urllib.error.URLError(ConnectionRefusedError())):
            with self.assertRaises(ConnectionRefusedError):
                McpClient('http://127.0.0.1:9/mcp').initialize()

    def _reply(self, body):
        return McpClient('http://x/mcp', request=lambda *a: (200, {'content-type': 'application/json'}, body))

    def test_non_object_reply_is_mcp_error(self):
        with self.assertRaises(McpError):
            self._reply(b'[1, 2]').initialize()

    def test_non_object_error_is_mcp_error(self):
        with self.assertRaisesRegex(McpError, 'boom'):
            self._reply(b'{"jsonrpc":"2.0","id":1,"error":"boom"}').initialize()

    def test_mismatched_id_is_mcp_error(self):
        with self.assertRaisesRegex(McpError, 'no result'):
            self._reply(b'{"jsonrpc":"2.0","id":99,"result":{}}').initialize()

    def test_missing_result_is_mcp_error(self):
        with self.assertRaisesRegex(McpError, 'no result'):
            self._reply(b'{"jsonrpc":"2.0","id":1}').initialize()

    def test_name_resolution_failure_is_oserror(self):
        with mock.patch('urllib.request.urlopen',
                        side_effect=urllib.error.URLError('name resolution failed')):
            with self.assertRaises(OSError) as ctx:
                McpClient('http://nowhere.invalid/mcp').initialize()
        self.assertNotIsInstance(ctx.exception, (ConnectionRefusedError, TimeoutError))

    def test_broken_http_response_is_oserror(self):
        with mock.patch('urllib.request.urlopen', side_effect=http.client.IncompleteRead(b'')):
            with self.assertRaises(OSError) as ctx:
                McpClient('http://nowhere.invalid/mcp').initialize()
        self.assertNotIsInstance(ctx.exception, (ConnectionRefusedError, TimeoutError))


if __name__ == '__main__':
    unittest.main()
