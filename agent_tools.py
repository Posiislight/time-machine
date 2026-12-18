"""Undo tools the agent itself can call over MCP: list, preview, and ask. Execution plane.

An agent sees only its own session and can never approve its own request: a person does that in the dashboard, the agent
repeats the call, and the undo runs only if it is still exactly what the person approved."""
import hashlib
import json
import threading

import outcomes
import undo
from planner import Planner
from sessions import encoded

LIST, PREVIEW, REQUEST = 'time_machine_list_actions', 'time_machine_preview_undo', 'time_machine_request_undo'
SERVER = 'time-machine'
SHOWN = 25
IDS = {'type': 'object', 'required': ['actions'], 'properties': {'actions': {
    'type': 'array', 'items': {'type': 'string'}, 'minItems': 1, 'description': f'Action ids from {LIST}'}}}
TOOLS = [
    {'name': LIST, 'description': 'List what you have done in this session, newest first, and whether each action can be undone. Changes nothing.',
     'inputSchema': {'type': 'object', 'properties': {}}, 'annotations': {'readOnlyHint': True}},
    {'name': PREVIEW, 'description': 'Show what undoing these actions would put back, what would stay, and why. Changes nothing.',
     'inputSchema': IDS, 'annotations': {'readOnlyHint': True}},
    {'name': REQUEST, 'description': 'Ask to undo these actions. A person approves it in Time Machine; call again with the same actions '
                                     'after that, and the undo runs. You cannot approve it yourself.',
     'inputSchema': IDS, 'annotations': {'readOnlyHint': False}},
]
NAMES = {t['name'] for t in TOOLS}
CAN = {outcomes.CONFIRMED: 'yes', outcomes.REPORTED: 'yes, but the result cannot be checked', outcomes.PARTIAL: 'partly'}
ASKED = {'completed': 'done', 'undone': 'already undone', 'pending': 'outcome uncertain', 'unknown': 'outcome uncertain', 'held': 'not sent yet'}


def reply(value, error=False):
    return {'content': [{'type': 'text', 'text': value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=1)}], 'isError': error}


class AgentTools:
    def __init__(self, sessions, planner, executor, control=None):
        self.sessions, self.planner, self.executor, self.control = sessions, planner, executor, control
        # listing must stay quick and free, so it never asks a model
        self.quick = Planner(sessions, planner.adapters, planner.tools, planner.patterns, None, planner.native, planner.trusted, planner.objects)
        self.lock = threading.Lock()

    def call(self, sid, name, args):
        try:
            if name == LIST:
                return reply(self.list(sid))
            ids = self._ids(sid, args)
            if name == PREVIEW:
                return reply(self.describe(sid, self.planner.plan(sid, effects=ids)))
            with self.lock:
                return self.request(sid, ids)
        except ValueError as error:
            return reply(str(error), True)

    def _mine(self, sid):
        return [e for e in self.sessions.effects(sid) if e.get('channel') != 'recovery' and e.get('server') != SERVER
                and e['status'] not in ('not_completed', 'awaiting_approval')]

    def _ids(self, sid, args):
        ids, known = args.get('actions'), {e['id'] for e in self._mine(sid)}
        if not isinstance(ids, list) or not ids or not all(isinstance(i, str) for i in ids):
            raise ValueError(f'Give actions: a list of action ids from {LIST}')
        missing = [i for i in ids if i not in known]
        if missing:
            raise ValueError('Not an action of this session: ' + ', '.join(missing[:5]))
        return sorted(set(ids))

    # -- list and preview --------------------------------------------------------------------------------------------------
    def list(self, sid):
        mine = [e for e in self._mine(sid) if undo.classify(e) != 'read-only']
        rows = []
        for e in reversed(mine[-SHOWN:]):
            row = {'id': e['id'], 'action': e['detail'], 'status': ASKED.get(e['status'], e['status'])}
            if e['status'] == 'completed':
                row.update(self._can(sid, e))
            rows.append(row)
        return {'actions': rows, 'older_not_shown': max(0, len(mine) - SHOWN)}

    def _can(self, sid, e):
        plan = self.quick.plan(sid, effects=[e['id']])
        step = next((s for s in plan['steps'] if s['effect'] == e['id']), None)
        if step is None:
            return {'can_undo': 'no', 'why': 'It cannot be taken back once it has happened'}
        also = [s['detail'] for s in plan['steps'] if s['effect'] != e['id']]
        out = {'can_undo': CAN.get(step['best_outcome'], 'no')}
        if step.get('note'):
            out['why' if out['can_undo'] == 'no' else 'note'] = step['note']
        if also:
            out['also_undoes'] = also
        return out

    @staticmethod
    def describe(sid, plan):
        back = [{'action': s['detail'], 'puts_back': s.get('expected_changes') or {}, 'best_result': s['best_outcome'],
                 **({'note': s['note']} if s.get('note') else {})} for s in plan['steps'] if s['source'] not in ('unsupported', 'held_back')]
        stays = [{'action': s['detail'], 'why': s.get('note')} for s in plan['steps'] if s['source'] in ('unsupported', 'held_back')]
        stays += [{'action': k['detail'], 'why': 'It cannot be taken back once it has happened'} for k in plan['kept']]
        return {'would_undo': back, 'would_stay': stays, **({'blocked': plan['reasons']} if plan['blocked'] else {})}

    # -- request -----------------------------------------------------------------------------------------------------------
    @staticmethod
    def _mark(plan):
        """What a person approves: every step and everything that stays. Only the position in the ledger is left out."""
        return 'undo:' + hashlib.sha256(encoded({k: v for k, v in plan.items() if k not in ('revision', 'receipt')}).encode()).hexdigest()

    def request(self, sid, ids):
        if self.control is not None and not self.control.allows(sid):
            raise ValueError('Session is paused')
        plan = self.planner.plan(sid, effects=ids)
        shown = self.describe(sid, plan)
        if plan['blocked']:
            return reply({'state': 'blocked', **shown}, True)
        if not shown['would_undo']:
            return reply({'state': 'nothing can be undone', **shown}, True)
        mark = self._mark(plan)
        asked = [e for e in self.sessions.effects(sid) if e.get('args_hash') == mark]
        last = asked[-1] if asked else None
        if last and last.get('approval') == 'denied':
            return reply({'state': 'declined', 'message': 'A person declined this undo. Nothing was changed.'}, True)
        if last and last['status'] == 'awaiting_approval' and last.get('approval') == 'approved':
            return self._run(sid, ids, last, mark)
        if not last or last['status'] != 'awaiting_approval':
            names = [s['action'] for s in shown['would_undo']]
            title = f"Undo {names[0]}" + (f' and {len(names) - 1} more' if len(names) > 1 else '')
            self.sessions.effect(sid, f'{mark}:{len(asked)}', 'change', 'awaiting_approval', title, meta={
                'category': 'read', 'channel': 'mcp', 'server': SERVER, 'tool': REQUEST, 'args_hash': mark, 'args_redacted': shown, 'resources': []})
        return reply({'state': 'waiting for approval', 'message': 'A person must approve this in Time Machine. Nothing has changed yet. '
                      'Call again with the same actions after they approve.', **shown})

    def _run(self, sid, ids, ticket, mark):
        # the approval is used up first, so two calls at once can never run it twice
        self.sessions.transition(sid, ticket['id'], ('awaiting_approval',), 'completed', 'approval_used',
                                 {'evidence': 'A person approved this undo; its steps are recorded on the actions it reversed'})
        plan = self.planner.plan(sid, effects=ids)
        if self._mark(plan) != mark:
            raise ValueError('Something changed since this was approved, so nothing was undone. Ask again.')
        run = self.executor.run(sid, plan['receipt'], [s['id'] for s in plan['steps'] if s['needs_approval']], effects=ids)
        return reply({'state': run['state'], 'results': [{'action': s['detail'], 'result': s['state'], 'evidence': s['evidence']} for s in run['steps']],
                      'left_in_place': [{'action': h['detail'], 'why': h['reason']} for h in run['held_back']]
                      + [{'action': k['detail'], 'why': 'It cannot be taken back once it has happened'} for k in run['kept']]})
