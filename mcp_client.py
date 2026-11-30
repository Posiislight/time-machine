"""A small MCP client over streamable HTTP (JSON or SSE replies). Execution plane."""
import http.client
import itertools
import json
import urllib.error
import urllib.request

PROTOCOL = '2025-06-18'


class McpError(Exception):
    pass


def default_request(method, url, body, headers, timeout):
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, {k.lower(): v for k, v in r.headers.items()}, r.read(20_000_001)
    except urllib.error.HTTPError as e:
        return e.code, {k.lower(): v for k, v in e.headers.items()}, e.read(2_000_001)
    except urllib.error.URLError as e:
        if isinstance(e.reason, (TimeoutError, ConnectionRefusedError)):
            raise e.reason from None
        raise OSError(str(e.reason)) from None
    except http.client.HTTPException as e:   # IncompleteRead, BadStatusLine...: a broken reply is a transport error
        raise OSError(str(e) or type(e).__name__) from None


def parse_sse(raw, want):
    data = []
    for line in raw.decode('utf-8', 'replace').splitlines() + ['']:
        if line.startswith('data:'):
            data.append(line[5:].lstrip())
        elif line == '' and data:
            msg, data = json.loads('\n'.join(data)), []
            if isinstance(msg, dict) and msg.get('id') == want and ('result' in msg or 'error' in msg):
                return msg
    raise McpError('The upstream stream ended without a result')


class McpClient:
    def __init__(self, url, headers=None, request=None, timeout=60):
        self.url, self.headers, self.request, self.timeout = url, dict(headers or {}), request or default_request, timeout
        self.session_id = self.protocol = None
        self.server_info, self.ready, self.ids = {}, False, itertools.count(1)

    def _send(self, message):
        headers = {'Content-Type': 'application/json', 'Accept': 'application/json, text/event-stream', **self.headers}
        if self.session_id:
            headers['Mcp-Session-Id'] = self.session_id
        if self.protocol:
            headers['MCP-Protocol-Version'] = self.protocol
        status, rh, raw = self.request('POST', self.url, json.dumps(message).encode(), headers, self.timeout)
        if rh.get('mcp-session-id'):
            self.session_id = rh['mcp-session-id']
        return status, rh, raw

    def _rpc(self, method, params=None):
        mid = next(self.ids)
        status, rh, raw = self._send({'jsonrpc': '2.0', 'id': mid, 'method': method, 'params': params or {}})
        if not 200 <= status < 300:
            raise McpError(f'Upstream MCP returned HTTP {status}')
        try:
            msg = parse_sse(raw, mid) if rh.get('content-type', '').startswith('text/event-stream') else json.loads(raw)
        except ValueError:
            raise McpError('Upstream MCP returned an unreadable response') from None
        if not isinstance(msg, dict):
            raise McpError('Upstream MCP returned an unreadable response')
        if msg.get('error'):
            err = msg['error']
            if isinstance(err, dict):
                raise McpError(str(err.get('message') or 'Upstream MCP error'))
            raise McpError(str(err))
        if msg.get('id') != mid or 'result' not in msg:
            raise McpError('Upstream MCP returned no result')
        return msg['result'] or {}

    def initialize(self):
        result = self._rpc('initialize', {'protocolVersion': PROTOCOL, 'capabilities': {},
                                          'clientInfo': {'name': 'time-machine', 'version': '2'}})
        self.protocol = result.get('protocolVersion') or PROTOCOL
        self.server_info = result.get('serverInfo') or {}
        self._send({'jsonrpc': '2.0', 'method': 'notifications/initialized'})
        self.ready = True
        return result

    def _ready(self):
        if not self.ready:
            self.initialize()

    def list_tools(self):
        self._ready()
        tools, cursor = [], None
        while True:
            result = self._rpc('tools/list', {'cursor': cursor} if cursor else {})
            tools += result.get('tools') or []
            cursor = result.get('nextCursor')
            if not cursor:
                return tools

    def call_tool(self, name, arguments):
        self._ready()
        return self._rpc('tools/call', {'name': name, 'arguments': arguments})
