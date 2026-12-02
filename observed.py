"""Observed State Store: recent values seen through Time Machine, reused instead of extra reads when safe.

Every scope (an upstream server) carries a generation. Anything that may have changed the scope, whether or not it names
a resource (a shell command, a GUI click, a recovery restore, a roll forward), bumps it, and a value is reusable only while
the generation it was observed at is still current. Execution plane."""
import json
import time

import actions
import probes

QUALITY = {'screen': 0, 'page': 1, 'reported': 2, 'service': 3}
REUSABLE = ('reported', 'service')


class ObservedStore:
    def __init__(self, store, clock=time.time):
        self.store, self.clock = store, clock
        with store.db() as db:
            db.execute('CREATE TABLE IF NOT EXISTS observed_state(scope TEXT, resource TEXT, key TEXT, value TEXT, observed_at REAL, '
                       'version TEXT, source TEXT, quality TEXT, invalidated INTEGER DEFAULT 0, PRIMARY KEY(scope, resource, key))')
            if 'generation' not in {r[1] for r in db.execute('PRAGMA table_info(observed_state)')}:
                db.execute('ALTER TABLE observed_state ADD COLUMN generation INTEGER DEFAULT 0')
            db.execute('CREATE TABLE IF NOT EXISTS observed_generation(scope TEXT PRIMARY KEY, generation INTEGER NOT NULL)')

    @staticmethod
    def _generation(db, scope):
        row = db.execute('SELECT generation FROM observed_generation WHERE scope=?', (scope,)).fetchone()
        return row[0] if row else 0

    def generation(self, scope):
        with self.store.db() as db:
            return self._generation(db, scope)

    def bump(self, scope):
        """Something may have changed this scope in ways no resource names: earlier observations stop being reusable."""
        with self.store.db() as db:
            db.execute('INSERT INTO observed_generation VALUES(?, 1) ON CONFLICT(scope) DO UPDATE SET generation=generation+1',
                       (scope,))

    def touch(self, scope, resources=()):
        """A write is about to happen outside the Gate's own bookkeeping (a restore, a roll forward)."""
        self.bump(scope)
        if resources:
            self.invalidate(scope, resources)

    def put(self, scope, resource, values, source, quality, version=None):
        if quality not in QUALITY:
            raise ValueError('Unknown evidence quality')
        # top-level keys are resource keys such as file paths, so only nested values are redacted; nothing is truncated
        values = probes.check_size({k: actions.redact(v, truncate=False) for k, v in dict(values).items()})
        now = self.clock()
        with self.store.db() as db:
            db.execute('BEGIN IMMEDIATE')
            generation = self._generation(db, scope)
            db.execute('DELETE FROM observed_state WHERE scope=? AND resource=?', (scope, resource))
            db.executemany('INSERT INTO observed_state(scope, resource, key, value, observed_at, version, source, quality, '
                           'invalidated, generation) VALUES(?,?,?,?,?,?,?,?,0,?)',
                           [(scope, resource, k, json.dumps(v), now, version, source, quality, generation) for k, v in values.items()])

    def _rows(self, scope, resource):
        """Rows still current: not invalidated and observed at the scope's present generation."""
        with self.store.db() as db:
            generation = self._generation(db, scope)
            rows = db.execute('SELECT * FROM observed_state WHERE scope=? AND resource=?', (scope, resource)).fetchall()
        return [r for r in rows if (r['generation'] or 0) == generation]

    def get(self, scope, resource, max_age, min_quality='reported'):
        rows, now = self._rows(scope, resource), self.clock()
        if not rows:
            return None
        for r in rows:
            if (r['invalidated'] or now - r['observed_at'] > max_age or r['quality'] not in REUSABLE
                    or QUALITY[r['quality']] < QUALITY[min_quality]):
                return None
        return {r['key']: json.loads(r['value']) for r in rows}

    def latest(self, scope, resource):
        rows = [r for r in self._rows(scope, resource) if not r['invalidated']]
        if not rows:
            return None
        return {'values': {r['key']: json.loads(r['value']) for r in rows},
                'age': self.clock() - min(r['observed_at'] for r in rows),
                'quality': min((r['quality'] for r in rows), key=QUALITY.get)}

    def invalidate(self, scope, resources):
        with self.store.db() as db:
            db.executemany('UPDATE observed_state SET invalidated=1 WHERE scope=? AND resource=?', [(scope, r) for r in resources])
