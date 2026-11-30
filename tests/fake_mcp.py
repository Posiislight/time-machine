"""Test-only MCP server over streamable HTTP, running in-process."""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def text(value, error=False):
    return {'content': [{'type': 'text', 'text': value if isinstance(value, str) else json.dumps(value)}], 'isError': error}


class FakeMcp:
    def __init__(self, tools=None, handlers=None, sse=False, version='1.0.0'):
        self.tools, self.handlers = tools or [], handlers or {}
        self.sse, self.version, self.calls, self.delay = sse, version, [], 0
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                msg = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                if 'id' not in msg:
                    self.send_response(202)
                    self.send_header('Content-Length', '0')
                    self.end_headers()
                    return
                payload = {'jsonrpc': '2.0', 'id': msg['id'], **fake.dispatch(msg, dict(self.headers))}
                if fake.sse:
                    note = {'jsonrpc': '2.0', 'method': 'notifications/progress', 'params': {}}
                    body = ('event: message\ndata: ' + json.dumps(note) + '\n\nevent: message\ndata: ' + json.dumps(payload) + '\n\n').encode()
                    kind = 'text/event-stream'
                else:
                    body, kind = json.dumps(payload).encode(), 'application/json'
                self.send_response(200)
                self.send_header('Content-Type', kind)
                self.send_header('Content-Length', str(len(body)))
                if msg.get('method') == 'initialize':
                    self.send_header('Mcp-Session-Id', 'up-1')
                self.end_headers()
                self.wfile.write(body)

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.url = f'http://127.0.0.1:{self.server.server_address[1]}/mcp'
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def dispatch(self, msg, headers):
        method = msg['method']
        if method == 'initialize':
            return {'result': {'protocolVersion': '2025-06-18', 'capabilities': {'tools': {}},
                               'serverInfo': {'name': 'fake', 'version': self.version}}}
        if method == 'tools/list':
            return {'result': {'tools': self.tools}}
        if method == 'tools/call':
            name, args = msg['params']['name'], msg['params'].get('arguments', {})
            self.calls.append({'name': name, 'args': args, 'session': headers.get('Mcp-Session-Id')})
            if self.delay:
                time.sleep(self.delay)
            if name not in self.handlers:
                return {'error': {'code': -32602, 'message': 'Unknown tool ' + name}}
            return {'result': self.handlers[name](args)}
        return {'error': {'code': -32601, 'message': 'Method not found'}}
