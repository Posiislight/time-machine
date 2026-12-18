"""Time Machine's MCP endpoint: every tool call goes through the Gate on its way to the real server. Execution plane."""
import json
import logging
import threading
import uuid

import actions
import agent_tools
import classifier
import tool_probe
from mcp_client import McpError


log = logging.getLogger(__name__)
NOT_RECORDED = "Time Machine could not record this call's outcome; it stays marked uncertain."


def tool_error(message):
    return {'content': [{'type': 'text', 'text': message}], 'isError': True}


def rpc_error(mid, code, message):
    return {'jsonrpc': '2.0', 'id': mid, 'error': {'code': code, 'message': message}}


class McpProxy:
    def __init__(self, gate, sessions, upstreams, native=None, trusted=(), observed=None, patterns=None, continuation=None):
        self.gate, self.sessions, self.upstreams = gate, sessions, upstreams
        self.native, self.trusted, self.observed = native or {}, tuple(trusted), observed
        self.patterns, self.continuation = patterns, continuation
        self.tools, self.agents, self.lock = None, {}, threading.Lock()
        self.undo_tools = None   # agent_tools.AgentTools: lets the agent list its actions and ask for an undo
        self.objects = None   # tool_probe.Objects: before and after reads for tools with no native entry

    def _load_tools(self):
        with self.lock:
            if self.tools is None:
                tools, single = {}, len(self.upstreams) == 1
                for server, client in self.upstreams.items():
                    for meta in client.list_tools():
                        tools[meta['name'] if single else f"{server}__{meta['name']}"] = (server, meta['name'], meta)
                self.tools = tools
            return self.tools

    def tool_meta(self, server):
        return {tool: meta for s, tool, meta in self._load_tools().values() if s == server}

    def server_version(self, server):
        return (getattr(self.upstreams[server], 'server_info', None) or {}).get('version')

    def handle(self, body, headers):
        try:
            msg = json.loads(body)
        except ValueError:
            return 400, {}, rpc_error(None, -32700, 'Parse error')
        if not isinstance(msg, dict):
            return 400, {}, rpc_error(None, -32600, 'Send one JSON-RPC message per request')
        mid, method, params = msg.get('id'), msg.get('method'), msg.get('params') or {}
        if mid is None:
            return 202, {}, None
        if method == 'initialize':
            sid = self.sessions.create('MCP agent', {'agent': {'recovery': 'logical', 'state': {'channel': 'mcp'}}},
                                       lineage=headers.get('x-tm-lineage') or None)
            agent = uuid.uuid4().hex
            self.agents[agent] = sid
            self.sessions.checkpoint(sid, 'Agent connected')
            return 200, {'Mcp-Session-Id': agent}, {'jsonrpc': '2.0', 'id': mid, 'result': {
                'protocolVersion': params.get('protocolVersion') or '2025-06-18',
                'capabilities': {'tools': {'listChanged': False}},
                'serverInfo': {'name': 'time-machine', 'version': '2'}}}
        sid = self.agents.get(headers.get('mcp-session-id', ''))
        if not sid:
            return 404, {}, rpc_error(mid, -32001, 'Unknown session; initialize again')
        try:
            if method == 'ping':
                return 200, {}, {'jsonrpc': '2.0', 'id': mid, 'result': {}}
            if method == 'tools/list':
                tools = [{**meta, 'name': name} for name, (_, _, meta) in self._load_tools().items()] + (agent_tools.TOOLS if self.undo_tools else [])
                return 200, {}, {'jsonrpc': '2.0', 'id': mid, 'result': {'tools': tools}}
            if method == 'tools/call':
                result = self.call(sid, params.get('name'), params.get('arguments') or {}, params.get('_meta') or {})
                return 200, {}, {'jsonrpc': '2.0', 'id': mid, 'result': result}
        except (McpError, OSError) as error:
            return 200, {}, rpc_error(mid, -32002, f'Upstream unavailable: {error}')
        return 200, {}, rpc_error(mid, -32601, 'Method not found')

    def call(self, sid, name, args, meta):
        with self.sessions.store.reuse():
            return self._deliver(sid, self._call(sid, name, args, meta))

    def _call(self, sid, name, args, meta):
        if self.undo_tools and name in agent_tools.NAMES:
            return self.undo_tools.call(sid, name, args) if isinstance(args, dict) else tool_error('Tool arguments must be an object')
        found = self._load_tools().get(name)
        if not found:
            return tool_error(f'Unknown tool: {name}')
        if not isinstance(args, dict):
            return tool_error('Tool arguments must be an object')
        server, tool, tmeta = found
        version = self.server_version(server)
        entry = (self.native.get(server) or {}).get(tool) or {}
        try:
            pattern = self.patterns.lookup(server, tool, version) if self.patterns else None
            found_class = classifier.classify(server, tool, args, tmeta, self.native, pattern, self.trusted)
            probe = (entry['probe'](args) if entry.get('probe') else
                     self.objects.probe(server, tool, args, found_class['category']) if self.objects and not entry else None)
            action = {**actions.normalize('mcp', server, tool, args, session=sid, idempotency_key=meta.get('tm_key')),
                      **found_class, 'server_version': version}
            if entry.get('describe'):
                action['description'] = entry['describe'](args)
            elif probe and tool_probe.is_app({'source': probe['source'], 'probe': probe}):   # name the object, so a person knows what they approve
                action['description'] = f"{tool} on {server} ({' '.join(probe['target']['prefix'].split('/')[1:])})"
        except Exception as error:
            return tool_error(f'Time Machine could not classify this call: {error}')
        d = self.gate.begin(sid, action, probe)
        eid = d.get('effect')
        if d['decision'] == 'refuse':
            return tool_error(d['reason'])
        if d['decision'] == 'require_approval':
            return tool_error(f"Waiting for approval: {d['reason']} Retry the same call after approval.")
        if d['decision'] == 'stage' and not self.gate.wait_for_release(sid, eid, d['until']):
            return tool_error('Cancelled before release')
        try:
            result = self.upstreams[server].call_tool(tool, args)
        except TimeoutError:
            self._record(sid, eid, tool, error='timeout')
            return tool_error('The call timed out; Time Machine marked its outcome uncertain')
        except ConnectionRefusedError:
            self._record(sid, eid, tool, error='not_started')
            return tool_error('The upstream server refused the connection; nothing ran')
        except (McpError, OSError) as error:
            self._record(sid, eid, tool, error=str(error))
            return tool_error(f'Upstream error: {error}')
        if eid:
            if not self._record(sid, eid, tool, result=result):
                note = {'type': 'text', 'text': NOT_RECORDED}
                result = {**result, 'content': [note] + list(result.get('content') or [])}
        elif self.observed and entry.get('reads'):
            seen = entry['reads'](args, result)
            if seen:
                self.observed.put(server, seen[0], seen[1], server, 'reported')
        return result

    def _record(self, sid, eid, tool, **outcome):
        """Settle and checkpoint after forwarding; a failure is logged and never changes what the agent gets."""
        if not eid:
            return True
        try:
            self.gate.settle(sid, eid, **outcome)
            self.sessions.checkpoint(sid, 'After ' + tool)
            return True
        except Exception:
            log.exception('Could not record the outcome of %s', tool)
            return False

    def _deliver(self, sid, result):
        try:
            block = self.continuation.take(sid) if self.continuation else None
        except Exception:
            log.exception('Could not deliver the continuation block')
            return result
        if block:
            result = {**result, 'content': [{'type': 'text', 'text': block}] + list(result.get('content') or [])}
        return result
