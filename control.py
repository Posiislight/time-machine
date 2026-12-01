"""Pause/resume/stop state for a session. Execution plane: the Gate reads it before dispatch."""
STATES = ('running', 'paused', 'stopped')
FLAGS = ('pause_after_step', 'abort')


class Control:
    def __init__(self, store):
        self.store = store
        with store.db() as db:
            db.execute('CREATE TABLE IF NOT EXISTS session_control(session TEXT PRIMARY KEY, state TEXT NOT NULL, pause_after_step INTEGER NOT NULL DEFAULT 0, abort INTEGER NOT NULL DEFAULT 0, updated TEXT)')

    def get(self, sid):
        with self.store.db() as db:
            row = db.execute('SELECT * FROM session_control WHERE session=?', (sid,)).fetchone()
        if not row:
            return {'state': 'running', 'pause_after_step': False, 'abort': False}
        return {'state': row['state'], 'pause_after_step': bool(row['pause_after_step']), 'abort': bool(row['abort'])}

    def _write(self, sid, **fields):
        current = {**self.get(sid), **fields}
        with self.store.db() as db:
            db.execute('INSERT OR REPLACE INTO session_control VALUES(?,?,?,?,?)',
                       (sid, current['state'], int(current['pause_after_step']), int(current['abort']), self.store.now()))

    def set(self, sid, state):
        if state not in STATES:
            raise ValueError('State must be running, paused or stopped')
        self._write(sid, state=state)

    def flag(self, sid, name, on=True):
        if name not in FLAGS:
            raise ValueError('Unknown control flag')
        self._write(sid, **{name: bool(on)})

    def allows(self, sid):
        return self.get(sid)['state'] == 'running'
