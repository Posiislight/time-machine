"""The scenario harness: pretend apps behind the real proxy, Gate, planner and executor, wired as server.py wires them."""
import json
import tempfile

import native_maritime
import outcomes
import probes
import shell_probe
import undo
from agent_tools import AgentTools
from continuation import Continuation
from core import Store
from executor import Executor
from gate import Gate
from mcp_proxy import McpProxy
from observed import ObservedStore
from patterns import Patterns
from planner import Planner
from scenario_apps import Board, Catalog, Computer, Mailbox, Outbox, Records, Tracker, Wiki
from sessions import Sessions

try:
    import tool_probe
except ImportError:   # before the generic probe existed: lets the suite record what was possible then
    tool_probe = None


class World:
    def __init__(self, capture=True, ai=None, shell_undo=True, **extra):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(self.tmp.name)
        self.tracker, self.wiki, self.catalog, self.records, self.outbox = Tracker(), Wiki(), Catalog(), Records(), Outbox()
        self.mail, self.board, self.computer = Mailbox(), Board(), Computer()
        apps = {'maritime': self.computer, 'mail': self.mail, 'board': self.board, 'tracker': self.tracker, 'wiki': self.wiki, 'catalog': self.catalog, 'records': self.records, 'outbox': self.outbox, **extra}
        self.apps = apps
        self.s, self.observed = Sessions(self.store), ObservedStore(self.store)
        native = native_maritime.table('maritime', shell_undo)
        self.adapters = {shell_probe.SOURCE: shell_probe.ShellProbe(self.computer, [str(self.computer.root)])}
        self.gate = Gate(self.s, self.adapters, {'hold_seconds': 0}, self.observed)
        patterns, self.continuation = Patterns(self.store), Continuation(self.s)
        self.proxy = McpProxy(self.gate, self.s, apps, native, (), self.observed, patterns, self.continuation)
        more = {}
        if tool_probe:
            conf = {n: {'capture': capture, 'recover': getattr(a, 'RECOVER', {})} for n, a in apps.items()}
            self.objects = tool_probe.Objects(apps, self.proxy.tool_meta, conf, skip=tuple(native))
            self.adapters.update(self.objects.adapters())
            self.proxy.objects = more['objects'] = self.objects
        self.planner = Planner(self.s, self.adapters, self.proxy.tool_meta, patterns, ai, native, (), **more)
        self.engine = undo.Undo(self.s, self.adapters, lambda recipe: None, self.observed)
        self.executor = Executor(self.s, self.gate, self.planner, self.engine, apps, native, patterns, self.continuation)
        self.proxy.undo_tools = AgentTools(self.s, self.planner, self.executor)
        _, headers, _ = self._rpc('initialize', {})
        self.agent = headers['Mcp-Session-Id']
        self.sid = self.proxy.agents[self.agent]
        self.start = self.s.state(self.sid)['checkpoints'][0]['id']

    def close(self):
        self.store.close()
        self.tmp.cleanup()
        self.computer.tmp.cleanup()

    def _rpc(self, method, params, agent=None):
        body = json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params}).encode()
        return self.proxy.handle(body, {'mcp-session-id': agent} if agent else {})

    def do(self, app, tool, **args):
        """The agent calls a tool. Returns (effect id or None, the result it was given)."""
        before = {e['id'] for e in self.s.effects(self.sid)}
        result = self._rpc('tools/call', {'name': f'{app}__{tool}', 'arguments': args}, self.agent)[2]['result']
        new = [e['id'] for e in self.s.effects(self.sid) if e['id'] not in before]
        return (new[0] if new else None), result

    def ask(self, tool, **args):
        """The agent calls one of Time Machine's own tools. Returns (its reply as data or text, whether it was an error)."""
        result = self._rpc('tools/call', {'name': 'time_machine_' + tool, 'arguments': args}, self.agent)[2]['result']
        text = result['content'][-1]['text']
        return (json.loads(text) if text.startswith('{') else text), result['isError']

    def shell(self, command, does=None):
        """The agent runs a shell command; does(root) is what it changes on the computer."""
        self.computer.does[command] = does or (lambda root: None)
        return self.do('maritime', 'run_shell', computer_id='cmp-1', command=command)

    def effect(self, eid):
        return next(e for e in self.s.effects(self.sid) if e['id'] == eid)

    def preview(self, *effects):
        return self.planner.plan(self.sid, None if effects else self.start, list(effects) or None)

    def undo(self, *effects, approve=True):
        """A person reviews the plan, approves its steps and runs it. No effects: rewind to the start of the session."""
        plan = self.preview(*effects)
        if plan['blocked']:
            return Outcome({}, plan, {'state': 'Blocked'})
        approvals = [s['id'] for s in plan['steps'] if s['needs_approval']] if approve else []
        run = self.executor.run(self.sid, plan['receipt'], approvals, None if effects else self.start, list(effects) or None)
        states = {r['effect']: r['state'] for r in run['steps']}
        states.update({h['effect']: 'Held back' for h in run['held_back']})
        states.update({k['effect']: outcomes.IRREVERSIBLE for k in run['kept']})
        states.update({s['effect']: 'Nothing to undo' for s in run['skipped']})
        return Outcome(states, plan, run)

    def label(self, source):
        return probes.evidence(source, [])


class Outcome:
    def __init__(self, states, plan, run):
        self.states, self.plan, self.run = states, plan, run

    def __getitem__(self, eid):
        return self.states.get(eid)

    def evidence(self, eid):
        return next((r['evidence'] for r in self.run.get('steps', []) if r['effect'] == eid), None)
