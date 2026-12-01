"""Named branches off checkpoints; effects are attributed to a branch by activation order."""
import json
import re
import uuid

import undo

NAME = re.compile(r'^[a-z0-9][a-z0-9-]{0,39}$')


class Branches:
    def __init__(self, store, sessions):
        self.store, self.sessions = store, sessions
        with store.db() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS branches(id TEXT PRIMARY KEY, session TEXT, name TEXT, checkpoint TEXT, prompt TEXT, status TEXT, mode TEXT, created TEXT, activated_at INTEGER, UNIQUE(session, name));
                CREATE TABLE IF NOT EXISTS branch_effects(branch TEXT, effect TEXT, PRIMARY KEY(branch, effect));
                CREATE TABLE IF NOT EXISTS checkpoint_marks(checkpoint TEXT PRIMARY KEY, ordinal INTEGER, position INTEGER);
            ''')

    @staticmethod
    def _positions(events):
        """Effects recorded before each checkpoint, read from the event order (not from when it was first viewed)."""
        seen, out = 0, {}
        for e in events:
            if e['kind'] == 'external_action':
                seen += 1
            elif e['kind'] == 'checkpoint':
                out[json.loads(e['detail'])['id']] = seen
        return out

    def checkpoints(self, sid):
        state = self.sessions.state(sid)
        positions, out = self._positions(state['events']), []
        with self.store.db() as db:
            for cp in state['checkpoints']:
                mark = db.execute('SELECT * FROM checkpoint_marks WHERE checkpoint=?', (cp['id'],)).fetchone()
                if not mark:
                    ordinal = db.execute('SELECT COUNT(*) FROM checkpoint_marks').fetchone()[0] + 1
                    position = positions.get(cp['id'], len(state['effects']))
                    db.execute('INSERT INTO checkpoint_marks VALUES(?,?,?)', (cp['id'], ordinal, position))
                    mark = {'ordinal': ordinal, 'position': position}
                out.append({'id': cp['id'], 'label': cp['label'], 'ordinal': mark['ordinal'], 'position': mark['position']})
        return out

    def create(self, sid, name, checkpoint, prompt='', mode='only'):
        if not isinstance(name, str) or not NAME.match(name) or name == 'main':
            raise ValueError('Branch name: lowercase letters, digits and dashes, up to 40 characters')
        if mode not in ('only', 'restore'):
            raise ValueError('Mode must be only or restore')
        if checkpoint not in {c['id'] for c in self.checkpoints(sid)}:
            raise ValueError('Checkpoint not found')
        bid = uuid.uuid4().hex
        with self.store.db() as db:
            if db.execute('SELECT 1 FROM branches WHERE session=? AND name=?', (sid, name)).fetchone():
                raise ValueError('A branch with that name already exists')
            db.execute('INSERT INTO branches VALUES(?,?,?,?,?,?,?,?,?)',
                       (bid, sid, name, checkpoint, str(prompt)[:4000], 'draft', mode, self.store.now(), None))
        return {'id': bid, 'name': name, 'checkpoint': checkpoint, 'status': 'draft', 'mode': mode, 'prompt': prompt}

    def activate(self, sid, name):
        """Effects recorded from now on belong to this branch. 'main' deactivates any branch."""
        with self.store.db() as db:
            if name != 'main' and not db.execute('SELECT 1 FROM branches WHERE session=? AND name=?', (sid, name)).fetchone():
                raise ValueError('Branch not found')
        self.assign_new_effects(sid)
        with self.store.db() as db:
            db.execute("UPDATE branches SET status='draft' WHERE session=? AND status='active'", (sid,))
            if name != 'main':
                db.execute("UPDATE branches SET status='active', activated_at=? WHERE session=? AND name=?",
                           (len(self.sessions.effects(sid)), sid, name))

    def assign_new_effects(self, sid):
        with self.store.db() as db:
            row = db.execute("SELECT id, activated_at FROM branches WHERE session=? AND status='active'", (sid,)).fetchone()
            if not row:
                return 0
            fresh = self.sessions.effects(sid)[row['activated_at']:]
            for e in fresh:
                db.execute('INSERT OR IGNORE INTO branch_effects VALUES(?,?)', (row['id'], e['id']))
            return len(fresh)

    def _owned(self, sid):
        with self.store.db() as db:
            rows = [dict(r) for r in db.execute('SELECT * FROM branches WHERE session=? ORDER BY created', (sid,))]
            owned = {r['id']: {x['effect'] for x in db.execute('SELECT effect FROM branch_effects WHERE branch=?', (r['id'],))} for r in rows}
        return rows, owned

    def list(self, sid):
        self.assign_new_effects(sid)
        effects = self.sessions.effects(sid)
        rows, owned = self._owned(sid)
        claimed = set().union(*owned.values()) if owned else set()
        marks = {c['id']: c for c in self.checkpoints(sid)}
        main_effects = [e for e in effects if e['id'] not in claimed]
        main = {'name': 'main', 'status': 'live' if any(r['status'] == 'active' for r in rows) else 'active',
                'actions': len(main_effects), 'failed': len([e for e in main_effects if e['status'] == 'not_completed'])}
        return [main] + [{**r, 'actions': marks[r['checkpoint']]['position'] + len(owned[r['id']])} for r in rows]

    def _side(self, name, effects, rows, owned, marks):
        if name == 'main':
            claimed = set().union(*owned.values()) if owned else set()
            chosen = [e for e in effects if e['id'] not in claimed]
        else:
            row = next((r for r in rows if r['name'] == name), None)
            if not row:
                raise ValueError('Branch not found')
            head = effects[:marks[row['checkpoint']]['position']]
            chosen = head + [e for e in effects if e['id'] in owned[row['id']] and e not in head]
        return {'name': name, 'actions': len(chosen),
                'failed': len([e for e in chosen if e['status'] == 'not_completed']),
                'irreversible': len([e for e in chosen if undo.classify(e) == 'irreversible']),
                'effects': [{'id': e['id'], 'description': e.get('detail'), 'status': e['status']} for e in chosen]}

    def compare(self, sid, a, b):
        self.assign_new_effects(sid)
        effects = self.sessions.effects(sid)
        rows, owned = self._owned(sid)
        marks = {c['id']: c for c in self.checkpoints(sid)}
        side_a, side_b = (self._side(n, effects, rows, owned, marks) for n in (a, b))
        ids_a, ids_b = [e['id'] for e in side_a['effects']], [e['id'] for e in side_b['effects']]
        return {'a': side_a, 'b': side_b, 'only_a': [i for i in ids_a if i not in set(ids_b)],
                'only_b': [i for i in ids_b if i not in set(ids_a)]}
