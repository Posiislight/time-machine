import tempfile
import time
import unittest

from core import Store
from gate import Gate
from mcp_proxy import McpProxy
from sessions import Sessions


class InstantClient:
    server_info = {'version': '1'}

    def list_tools(self):
        return [{'name': 'write_note', 'inputSchema': {'type': 'object'}}]

    def call_tool(self, name, args):
        return {'content': [{'type': 'text', 'text': '{"ok": true}'}], 'isError': False}


class LatencyTests(unittest.TestCase):
    def test_gate_overhead_p95_under_20ms(self):
        with tempfile.TemporaryDirectory() as temp:
            store = Store(temp)
            store.open_anchor()
            try:
                s = Sessions(store)
                sid = s.create('Latency', {'agent': {'recovery': 'logical', 'state': {}}})
                proxy = McpProxy(Gate(s), s, {'notes': InstantClient()})
                times = []
                for i in range(200):
                    start = time.perf_counter()
                    proxy.call(sid, 'write_note', {'n': i}, {})
                    times.append(time.perf_counter() - start)
                p95 = sorted(times)[int(len(times) * 0.95)]
            finally:
                store.close()
            self.assertLess(p95, 0.020, f'Gate overhead p95 is {p95 * 1000:.1f} ms')


if __name__ == '__main__':
    unittest.main()
