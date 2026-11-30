"""Recovery patterns: reusable inverse templates, scoped to server, tool and server version. Never argument values."""
import json
import uuid

import templates


class Patterns:
    def __init__(self, store):
        self.store = store
        with store.db() as db:
            db.execute('CREATE TABLE IF NOT EXISTS recovery_patterns(id TEXT PRIMARY KEY, version INTEGER, server TEXT, tool TEXT, '
                       'server_version TEXT, category TEXT, inverse TEXT, verify TEXT, preconditions TEXT, limitations TEXT, '
                       'source TEXT, confirmed INTEGER DEFAULT 0, failed INTEGER DEFAULT 0, created TEXT)')

    def save(self, server, tool, server_version, category, template, source='approved', confirmed=False, schema=None, check_schema=None):
        check = template.get('check')
        if check is not None and not (isinstance(check, dict) and isinstance(check.get('tool'), str)
                                      and isinstance(check.get('args'), dict)):
            raise ValueError('Pattern rejected: a check needs a tool name and an args object')
        problems = templates.validate(template['args'], schema)
        if check:
            problems += templates.validate(check['args'], check_schema)
        if problems:
            raise ValueError('Pattern rejected: ' + '; '.join(problems))
        pid = uuid.uuid4().hex
        with self.store.db() as db:
            db.execute('BEGIN IMMEDIATE')
            version = 1 + (db.execute('SELECT MAX(version) FROM recovery_patterns WHERE server=? AND tool=?', (server, tool)).fetchone()[0] or 0)
            db.execute('INSERT INTO recovery_patterns VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                       (pid, version, server, tool, server_version, category,
                        json.dumps({'tool': template['tool'], 'args': template['args']}), json.dumps(check),
                        '[]', '[]', source, 1 if confirmed else 0, 0, self.store.now()))
        return pid

    def _shape(self, row):
        inverse = json.loads(row['inverse'])
        return {'id': row['id'], 'tool': inverse['tool'], 'args': inverse['args'], 'check': json.loads(row['verify']),
                'category': row['category'], 'server_version': row['server_version'], 'confirmed': row['confirmed'],
                'failed': row['failed'], 'source': row['source'], 'rationale': f"Saved recovery pattern ({row['source']})"}

    def lookup(self, server, tool, server_version):
        with self.store.db() as db:
            rows = db.execute('SELECT * FROM recovery_patterns WHERE server=? AND tool=? ORDER BY version DESC', (server, tool)).fetchall()
        exact = [r for r in rows if r['server_version'] == server_version]
        row = (exact or rows or [None])[0]
        return self._shape(row) if row else None

    def trusted(self, pattern, live_version):
        return bool(pattern.get('check')) and pattern.get('server_version') == live_version and \
            pattern.get('failed') == 0 and (pattern.get('confirmed') or 0) > 0

    def record(self, pid, ok, confirmed=False):
        column = 'confirmed' if ok and confirmed else ('failed' if not ok else None)
        if column:
            with self.store.db() as db:
                db.execute(f'UPDATE recovery_patterns SET {column}={column}+1 WHERE id=?', (pid,))

    def export(self):
        with self.store.db() as db:
            rows = db.execute('SELECT * FROM recovery_patterns ORDER BY server, tool, version').fetchall()
        return [{'server': r['server'], 'tool': r['tool'], 'server_version': r['server_version'], 'category': r['category'],
                 'inverse': json.loads(r['inverse']), 'check': json.loads(r['verify']), 'source': r['source']} for r in rows]

    def import_(self, items):
        count = 0
        for item in items:
            self.save(item['server'], item['tool'], item.get('server_version'), item.get('category', 'unknown'),
                      {**item['inverse'], 'check': item.get('check')}, source=item.get('source') or 'dev')
            count += 1
        return count
