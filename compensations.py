"""Compensation workflow for actions that cannot be reversed: propose, human approval, execute, verify.

Recovery plane. Nothing here calls an external service: execute() hands the approved text back to the caller.
"""
import uuid

NEXT = {'proposed': ('approved', 'declined'), 'approved': ('executed',), 'executed': ('verified', 'not_verified')}


class Compensations:
    def __init__(self, store, sessions):
        self.store, self.sessions = store, sessions
        with store.db() as db:
            db.execute('CREATE TABLE IF NOT EXISTS compensations(id TEXT PRIMARY KEY, session TEXT, effect TEXT, text TEXT, expected TEXT, status TEXT, approver TEXT, result TEXT, created TEXT, updated TEXT)')

    def _move(self, cid, status, **fields):
        found = self.get(cid)
        if not found:
            raise ValueError('Compensation not found')
        if status not in NEXT.get(found['status'], ()):
            raise ValueError(f"Cannot move a {found['status']} compensation to {status}")
        cols = {'status': status, 'updated': self.store.now(), **fields}
        with self.store.db() as db:
            db.execute(f"UPDATE compensations SET {', '.join(c + '=?' for c in cols)} WHERE id=?", [*cols.values(), cid])
        return found

    def propose(self, sid, effect, text, expected):
        if not isinstance(text, str) or not text.strip() or len(text) > 4000:
            raise ValueError('Compensation text must be 1 to 4000 characters')
        if not self.sessions.get_effect(sid, effect):
            raise ValueError('Action not found')
        cid, now = uuid.uuid4().hex, self.store.now()
        with self.store.db() as db:
            db.execute('INSERT INTO compensations VALUES(?,?,?,?,?,?,?,?,?,?)',
                       (cid, sid, effect, text, str(expected or ''), 'proposed', None, None, now, now))
        return cid

    def approve(self, cid, approver, decision):
        if not isinstance(approver, str) or not approver.strip():
            raise ValueError('A named approver is required')
        if decision not in ('approve', 'decline'):
            raise ValueError('Decision must be approve or decline')
        self._move(cid, 'approved' if decision == 'approve' else 'declined', approver=approver.strip())

    def execute(self, cid):
        found = self._move(cid, 'executed')
        self.sessions.record(found['session'], 'compensation_executed', {'id': cid, 'effect': found['effect']})
        return found['text']

    def verify(self, cid, result):
        if result not in (True, False, 'verified', 'not_verified'):
            raise ValueError('Result must be verified or not_verified')
        ok = result is True or result == 'verified'
        self._move(cid, 'verified' if ok else 'not_verified', result='verified' if ok else 'not_verified')

    def get(self, cid):
        with self.store.db() as db:
            row = db.execute('SELECT * FROM compensations WHERE id=?', (cid,)).fetchone()
        return dict(row) if row else None

    def for_effect(self, sid, effect):
        with self.store.db() as db:
            return [dict(r) for r in db.execute('SELECT * FROM compensations WHERE session=? AND effect=? ORDER BY rowid', (sid, effect))]
