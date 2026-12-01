"""Recorded demo scenarios. Recovery plane: replays saved runs into ordinary sessions; no network, no Maritime."""
import json
from pathlib import Path

import probes

FILE = Path(__file__).resolve().parent / 'demo' / 'scenarios.json'
SUMMARY = ('id', 'title', 'subtitle', 'steps', 'reversibility', 'minutes', 'timeline')


def load():
    return json.loads(FILE.read_text(encoding='utf-8'))


def summaries():
    return [{k: s[k] for k in SUMMARY} for s in load()]


def play(sessions, branches, scenario_id, compensations=None):
    scenario = next((s for s in load() if s['id'] == scenario_id), None)
    if not scenario:
        raise ValueError('Demo scenario not found')
    sid = sessions.create('[Demo] ' + scenario['title'], {'agent': {'recovery': 'logical', 'state': {'demo': True}}})
    marks = scenario['checkpoints']

    def checkpoints_after(count):
        for mark in marks:
            if mark['after'] == count:
                sessions.checkpoint(sid, mark['label'])

    ids = []
    for i, e in enumerate(scenario['effects']):
        checkpoints_after(i)
        source = e.get('source')
        meta = {'category': e['category'], 'channel': 'demo', 'server': source or 'demo', 'tool': e['tool'],
                'args_redacted': e.get('args') or {}, 'args_hash': f'demo-{i + 1}', 'resources': e.get('resources') or [],
                'confidence': 'native', 'response': {'demo_time': e.get('at'), 'seconds': e.get('seconds')}}
        eid = sessions.effect(sid, f'demo-{i + 1}', e['kind'], e['status'], e['title'],
                              probe={'source': source, 'target': {}} if source else None, before=e.get('before') or None,
                              inverse=e.get('inverse'), meta=meta)
        sessions.observe(sid, eid, e.get('after') or {}, e.get('changed') or {}, e.get('inverse'))
        if e.get('verify'):
            sessions.verify(sid, eid, source, probes.SOURCE_TIER.get(source, 'none'), 'match', e['verify'])
        ids.append(eid)
    checkpoints_after(len(scenario['effects']))
    marked = branches.checkpoints(sid)
    for b in scenario['branches']:
        branches.create(sid, b['name'], marked[b['checkpoint'] - 1]['id'], b.get('prompt', ''), b.get('mode', 'only'))
        if b['status'] != 'draft':
            branches.set_status(sid, b['name'], b['status'])
    proposal = scenario.get('compensation')
    if proposal and compensations is not None:
        compensations.propose(sid, ids[proposal['effect'] - 1], proposal['text'], proposal['expected'])
    return sid
