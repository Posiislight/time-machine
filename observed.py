"""Observed State Store: recent values seen through Time Machine, reused instead of extra reads when safe.
Execution plane."""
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

    def put(self, scope, resource, values, source, quality, version=None):
        if quality not in QUALITY:
            raise ValueError('Unknown evidence quality')
        # top-level keys are resource keys such as file paths, so only nested values are redacted; nothing is truncated
        values = probes.check_size({k: actions.redact(v, truncate=False) for k, v in dict(values).items()})
        now = self.clock()
        with self.store.db() as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('DELETE FROM observed_state WHERE scope=? AND resource=?', (scope, resource))
            db.executemany('INSERT INTO observed_state VALUES(?,?,?,?,?,?,?,?,0)',
                           [(scope, resource, k, json.dumps(v), now, version, source, quality) for k, v in values.items()])

    def _rows(self, scope, resource):
        with self.store.db() as db:
            return db.execute('SELECT * FROM observed_state WHERE scope=? AND resource=?', (scope, resource)).fetchall()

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
