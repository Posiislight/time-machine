"""Agent Continuation Manager: tells the agent what a recovery changed. Agent memory is never claimed restored."""
import json
import logging
import threading

from outcomes import CONFLICT, PARTIAL, RESTORED

LIMIT = 10
log = logging.getLogger(__name__)


def _list(items):
    items = list(items)
    more = f' (and {len(items) - LIMIT} more)' if len(items) > LIMIT else ''
    return '; '.join(items[:LIMIT]) + more


def text(summary):
    parts = [f"Time Machine rewound part of this task ({summary['state']})."]
    if summary['reversed']:
        parts.append('Reversed: ' + _list(summary['reversed']) + '.')
    if summary['irreversible']:
        parts.append("Kept, can't be undone: " + _list(summary['irreversible']) + '.')
    if summary['not_reversed']:
        parts.append('Not reversed: ' + _list(summary['not_reversed']) + '.')
    if summary['unresolved_conflicts']:
        parts.append('Changed by someone else since: ' + _list(summary['unresolved_conflicts']) + '.')
    parts.append('Your own memory of the task was not changed: re-check the current state before you continue.')
    return ' '.join(parts)


class Continuation:
    def __init__(self, sessions):
        self.sessions, self.pending, self.lock = sessions, {}, threading.Lock()

    def publish(self, sid, run):
        effects = {e['id']: e for e in self.sessions.effects(sid)}
        restored = [s for s in run['steps'] if s['state'] in RESTORED]
        values = {}
        for s in restored:
            e = effects.get(s['effect']) or {}
            for k in sorted(k for k, role in (e.get('changed') or {}).items() if role in ('state', 'derived')):
                if len(values) < 20:
                    values[k] = (e.get('before') or {}).get(k)
        summary = {
            'reversed': [s['detail'] for s in restored] + [f"{s['detail']} (partly: {s['evidence']})" for s in run['steps'] if s['state'] == PARTIAL],
            'removed_resources': sorted({r for s in restored for r in (effects.get(s['effect']) or {}).get('resources') or []
                                         if (effects.get(s['effect']) or {}).get('category') == 'create'}),
            'restored_values': values,
            'irreversible': [k['detail'] for k in run['kept']],
            'not_reversed': [s['detail'] for s in run['steps'] if s['state'] not in RESTORED and s['state'] not in (CONFLICT, PARTIAL)],
            'unresolved_conflicts': [s['detail'] for s in run['steps'] if s['state'] == CONFLICT],
            'remaining_obligations': [f"Redo or reconsider: {s['detail']}" for s in restored],
            'memory_restored': False,
            'state': run['state'],
        }
        self.sessions.record(sid, 'continuation', summary)
        with self.lock:
            self.pending.setdefault(sid, []).append(text(summary))
        return summary

    def queue(self, sid, block):
        """Hold a message for the agent; it is delivered once, with the next tool result."""
        with self.lock:
            self.pending.setdefault(sid, []).append(block)

    def take(self, sid):
        with self.lock:
            blocks = self.pending.pop(sid, None)
        block = '\n\n'.join(blocks) if blocks else None
        if block:
            try:
                self.sessions.record(sid, 'continuation_delivered', {'channel': 'mcp'})
            except Exception:
                log.exception('Could not record continuation delivery')
        return block

    def latest(self, sid):
        events = [e for e in self.sessions.state(sid)['events'] if e['kind'] == 'continuation']
        return json.loads(events[-1]['detail']) if events else None
