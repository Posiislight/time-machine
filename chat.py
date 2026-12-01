"""Agent chat log: what the person told the agent, what it said back. Recovery plane."""
import uuid

ROLES = ('user', 'agent', 'system')


class Chat:
    def __init__(self, store):
        self.store = store
        with store.db() as db:
            db.execute('CREATE TABLE IF NOT EXISTS chat(id TEXT PRIMARY KEY, session TEXT, role TEXT, text TEXT, created TEXT, delivered INTEGER DEFAULT 0)')

    def add(self, sid, role, text):
        if role not in ROLES:
            raise ValueError('Role must be user, agent or system')
        if not isinstance(text, str) or not text.strip() or len(text) > 4000:
            raise ValueError('Message must be 1 to 4000 characters')
        cid = uuid.uuid4().hex
        with self.store.db() as db:
            db.execute('INSERT INTO chat(id,session,role,text,created,delivered) VALUES(?,?,?,?,?,0)',
                       (cid, sid, role, text, self.store.now()))
        return cid

    def list(self, sid, limit=100):
        with self.store.db() as db:
            rows = db.execute('SELECT id,session,role,text,created,delivered FROM chat WHERE session=? ORDER BY rowid DESC LIMIT ?',
                              (sid, int(limit))).fetchall()
        return [dict(r) for r in reversed(rows)]

    def pending_instructions(self, sid):
        with self.store.db() as db:
            return [r['text'] for r in db.execute(
                "SELECT text FROM chat WHERE session=? AND role='user' AND delivered=0 ORDER BY rowid", (sid,))]

    def mark_delivered(self, sid):
        with self.store.db() as db:
            db.execute("UPDATE chat SET delivered=1 WHERE session=? AND role='user' AND delivered=0", (sid,))
