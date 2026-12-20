"""Transactional session history and conservative recovery planning.

Resource documents are logical snapshots, never claims of VM restoration.
External effects belong to a lineage and survive every branch.
"""
import hashlib
import json
import re
import uuid


JSON_COLUMNS = ('probe', 'before', 'after', 'changed', 'depends_on', 'args_redacted', 'resources', 'response')
STATUSES = ('pending', 'unknown', 'completed', 'not_completed', 'held', 'awaiting_approval')
META_COLUMNS = ('category', 'channel', 'server', 'tool', 'server_version', 'args_redacted', 'args_hash', 'resources',
                'response', 'confidence', 'pattern_id', 'parent', 'hold_until', 'outcome', 'approval')
ANNOTATABLE = ('category', 'response', 'outcome', 'approval', 'hold_until', 'pattern_id', 'inverse', 'probe', 'source', 'before', 'after', 'changed')
UNRESOLVED = ('pending', 'unknown', 'held')
UNRESOLVED_OR_WAITING = ('pending', 'unknown', 'held', 'awaiting_approval')


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'))


class Sessions:
    def __init__(self, store):
        self.store = store
        with store.db() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS sessions(id TEXT PRIMARY KEY, lineage TEXT, parent TEXT, document TEXT);
                CREATE TABLE IF NOT EXISTS session_checkpoints(id TEXT PRIMARY KEY, session TEXT, label TEXT, document TEXT);
                CREATE TABLE IF NOT EXISTS session_effects(id TEXT PRIMARY KEY, lineage TEXT, operation_key TEXT, kind TEXT, status TEXT, detail TEXT, UNIQUE(lineage, operation_key));
                CREATE TABLE IF NOT EXISTS session_events(seq INTEGER PRIMARY KEY AUTOINCREMENT, lineage TEXT, session TEXT, kind TEXT, detail TEXT, created TEXT);
                CREATE TABLE IF NOT EXISTS session_verifications(id TEXT PRIMARY KEY, lineage TEXT, effect TEXT, created TEXT, source TEXT, tier TEXT, result TEXT, detail TEXT);
            ''')
            # databases made before undo recipes and probes existed
            for column in ('undo', 'probe', 'source', 'before', 'after', 'changed', 'depends_on', 'inverse') + META_COLUMNS:
                try:
                    db.execute(f'ALTER TABLE session_effects ADD COLUMN {column} TEXT')
                except Exception:
                    pass

    def _row(self, db, session):
        row = db.execute('SELECT * FROM sessions WHERE id=?', (session,)).fetchone()
        if not row:
            raise ValueError('Session not found')
        return dict(row)

    def _event(self, db, row, kind, detail):
        db.execute('INSERT INTO session_events(lineage,session,kind,detail,created) VALUES(?,?,?,?,?)',
                   (row['lineage'], row['id'], kind, encoded(detail), self.store.now()))

    @staticmethod
    def _decoded(row, columns):
        out = dict(row)
        for column in columns:
            if out.get(column) is not None:
                out[column] = json.loads(out[column])
        return out

    def _effects(self, db, lineage):
        return [self._decoded(r, JSON_COLUMNS) for r in db.execute('SELECT rowid AS seq, * FROM session_effects WHERE lineage=? ORDER BY rowid', (lineage,))]

    def create(self, title, resources, lineage=None):
        if not isinstance(title, str) or not title.strip() or not isinstance(resources, dict):
            raise ValueError('Title and resource object required')
        if lineage is not None and (not isinstance(lineage, str) or not lineage.strip() or len(lineage) > 200):
            raise ValueError('Lineage must be a short text')
        for name, resource in resources.items():
            if not isinstance(resource, dict) or resource.get('recovery') not in ('logical', 'snapshot', 'unavailable'):
                raise ValueError('Each resource needs logical, snapshot or unavailable recovery capability')
        sid = uuid.uuid4().hex
        line = lineage or sid
        document = {'title': title, 'resources': resources}
        with self.store.db() as db:
            db.execute('INSERT INTO sessions VALUES(?,?,?,?)', (sid, line, None, encoded(document)))
            self._event(db, {'id': sid, 'lineage': line}, 'created', {'title': title})
        return sid

    def list(self):
        with self.store.db() as db:
            return [{'id': r['id'], 'parent': r['parent'], 'title': json.loads(r['document'])['title']}
                    for r in db.execute('SELECT * FROM sessions ORDER BY rowid DESC')]

    def state(self, sid):
        with self.store.db() as db:
            row = self._row(db, sid)
            return {**row, 'document': json.loads(row['document']),
                    'checkpoints': [dict(r) for r in db.execute('SELECT id,label FROM session_checkpoints WHERE session=?', (sid,))],
                    'effects': self._effects(db, row['lineage']),
                    'verifications': [self._decoded(r, ('detail',)) for r in db.execute('SELECT rowid AS seq, * FROM session_verifications WHERE lineage=? ORDER BY rowid', (row['lineage'],))],
                    'events': [dict(r) for r in db.execute('SELECT * FROM session_events WHERE lineage=? ORDER BY seq', (row['lineage'],))]}

    def effects(self, sid):
        """Lineage effects in insertion order, without events or verifications (fast path for the Gate)."""
        with self.store.db() as db:
            return self._effects(db, self._row(db, sid)['lineage'])

    def revision(self, sid):
        """The lineage's latest event sequence number: a cheap stamp to read before reading data."""
        with self.store.db() as db:
            row = self._row(db, sid)
            return db.execute('SELECT MAX(seq) FROM session_events WHERE lineage=?', (row['lineage'],)).fetchone()[0]

    def get_effect(self, sid, eid):
        """One lineage effect by id, decoded like effects(), or None."""
        with self.store.db() as db:
            row = self._row(db, sid)
            found = db.execute('SELECT rowid AS seq, * FROM session_effects WHERE id=? AND lineage=?', (eid, row['lineage'])).fetchone()
            return self._decoded(found, JSON_COLUMNS) if found else None

    def policy_effects(self, sid, args_hash, server, tool):
        """The lineage effects that can change a policy or gate decision, in insertion order.

        Plus one row of the same server and tool, if any: policy only asks whether one exists.
        """
        with self.store.db() as db:
            row = self._row(db, sid)
            marks = ','.join('?' * len(UNRESOLVED_OR_WAITING))
            found = db.execute(
                f"SELECT rowid AS seq, * FROM session_effects WHERE lineage=? AND (status IN ({marks}) OR args_hash=? "
                "OR category IN ('send','financial','delete')) ORDER BY rowid",
                (row['lineage'], *UNRESOLVED_OR_WAITING, args_hash)).fetchall()
            same = db.execute('SELECT rowid AS seq, * FROM session_effects WHERE lineage=? AND server=? AND tool=? ORDER BY rowid LIMIT 1',
                              (row['lineage'], server, tool)).fetchone()
            rows = list(found) + ([same] if same and same['id'] not in {r['id'] for r in found} else [])
            return [self._decoded(r, JSON_COLUMNS) for r in sorted(rows, key=lambda r: r['seq'])]

    def complete(self, sid, eid, evidence, response=None):
        """Settle a successful call in one transaction: optional response, pending/unknown to completed, one reconciled event."""
        if not isinstance(evidence, str) or not evidence.strip():
            raise ValueError('A definite outcome and verification evidence are required')
        with self.store.db() as db:
            db.execute('BEGIN IMMEDIATE')
            row = self._row(db, sid)
            effect = db.execute('SELECT * FROM session_effects WHERE id=? AND lineage=?', (eid, row['lineage'])).fetchone()
            if not effect or effect['status'] not in ('unknown', 'pending'):
                raise ValueError('Only unresolved actions can be reconciled')
            if response is not None:
                db.execute('UPDATE session_effects SET response=? WHERE id=?', (encoded(response), eid))
            db.execute('UPDATE session_effects SET status=? WHERE id=?', ('completed', eid))
            self._event(db, row, 'reconciled', {'id': eid, 'status': 'completed', 'evidence': evidence})

    def checkpoint(self, sid, label):
        cid = uuid.uuid4().hex
        with self.store.db() as db:
            db.execute('BEGIN IMMEDIATE')
            row = self._row(db, sid)
            db.execute('INSERT INTO session_checkpoints VALUES(?,?,?,?)', (cid, sid, label, row['document']))
            self._event(db, row, 'checkpoint', {'id': cid, 'label': label})
        return cid

    def update(self, sid, resources):
        with self.store.db() as db:
            db.execute('BEGIN IMMEDIATE')
            row = self._row(db, sid)
            doc = json.loads(row['document'])
            if set(resources) != set(doc['resources']):
                raise ValueError('Update must contain all session resources')
            for name, resource in resources.items():
                if resource.get('recovery') != doc['resources'][name]['recovery']:
                    raise ValueError('Recovery capabilities cannot be changed during update')
            doc['resources'] = resources
            db.execute('UPDATE sessions SET document=? WHERE id=?', (encoded(doc), sid))
            self._event(db, row, 'resources_updated', {'resources': list(resources)})

    def record(self, sid, kind, detail):
        """Append an audit event, for outcomes that happen outside this database."""
        with self.store.db() as db:
            db.execute('BEGIN IMMEDIATE')
            self._event(db, self._row(db, sid), kind, detail)

    def effect(self, sid, key, kind, status, detail, undo=None, probe=None, before=None, depends_on=None, inverse=None, meta=None):
        if not key or kind not in ('payment', 'message', 'booking', 'external', 'change') or status not in STATUSES:
            raise ValueError('Invalid external action')
        meta = meta or {}
        unknown = set(meta) - set(META_COLUMNS)
        if unknown:
            raise ValueError('Unknown effect fields: ' + ', '.join(sorted(unknown)))
        def js(value):
            return None if value is None else encoded(value)
        with self.store.db() as db:
            db.execute('BEGIN IMMEDIATE')
            row = self._row(db, sid)
            existing = db.execute('SELECT * FROM session_effects WHERE lineage=? AND operation_key=?', (row['lineage'], key)).fetchone()
            if existing:
                raise ValueError('Operation already recorded; reconcile its outcome before retrying')
            eid = uuid.uuid4().hex
            db.execute('INSERT INTO session_effects(id,lineage,operation_key,kind,status,detail,undo,probe,source,before,depends_on,inverse) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                       (eid, row['lineage'], key, kind, status, detail, js(undo), js(probe), probe['source'] if probe else None,
                        js(before), js(depends_on), inverse))
            if meta:
                cols = sorted(meta)
                db.execute(f"UPDATE session_effects SET {', '.join(c + '=?' for c in cols)} WHERE id=?",
                           [js(meta[c]) if c in JSON_COLUMNS else meta[c] for c in cols] + [eid])
            extra = {'category': meta['category']} if meta.get('category') else {}
            self._event(db, row, 'external_action', {'id': eid, 'kind': kind, 'status': status, 'detail': detail, **extra})
        return eid

    def transition(self, sid, eid, allowed, status, kind, detail):
        """Move an effect between statuses, only from the statuses given; records an event."""
        if status not in STATUSES:
            raise ValueError('Invalid status')
        with self.store.db() as db:
            db.execute('BEGIN IMMEDIATE')
            row = self._row(db, sid)
            effect = db.execute('SELECT status FROM session_effects WHERE id=? AND lineage=?', (eid, row['lineage'])).fetchone()
            if not effect or effect['status'] not in allowed:
                raise ValueError('This action is not ' + ' or '.join(a.replace('_', ' ') for a in allowed))
            db.execute('UPDATE session_effects SET status=? WHERE id=?', (status, eid))
            self._event(db, row, kind, {'id': eid, 'status': status, **detail})

    def annotate(self, sid, eid, **fields):
        bad = set(fields) - set(ANNOTATABLE)
        if bad or not fields:
            raise ValueError('Cannot annotate ' + ', '.join(sorted(bad) or ['nothing']))
        cols = sorted(fields)
        with self.store.db() as db:
            db.execute('BEGIN IMMEDIATE')
            row = self._row(db, sid)
            if not db.execute('SELECT 1 FROM session_effects WHERE id=? AND lineage=?', (eid, row['lineage'])).fetchone():
                raise ValueError('Action not found')
            db.execute(f"UPDATE session_effects SET {', '.join(c + '=?' for c in cols)} WHERE id=?",
                       [(None if fields[c] is None else encoded(fields[c])) if c in JSON_COLUMNS else fields[c] for c in cols] + [eid])

    def cancel_held(self, evidence):
        """Startup: a send held when Time Machine stopped is never released."""
        with self.store.db() as db:
            db.execute('BEGIN IMMEDIATE')
            rows = db.execute("SELECT id, lineage FROM session_effects WHERE status='held'").fetchall()
            for r in rows:
                db.execute("UPDATE session_effects SET status='not_completed' WHERE id=?", (r['id'],))
                db.execute('INSERT INTO session_events(lineage,session,kind,detail,created) VALUES(?,?,?,?,?)',
                           (r['lineage'], r['lineage'], 'cancelled', encoded({'id': r['id'], 'evidence': evidence}), self.store.now()))
            return len(rows)

    def observe(self, sid, eid, after, changed, inverse=None):
        """Store the after-state and the classified changed keys the probe saw."""
        with self.store.db() as db:
            db.execute('BEGIN IMMEDIATE')
            row = self._row(db, sid)
            if not db.execute('SELECT 1 FROM session_effects WHERE id=? AND lineage=?', (eid, row['lineage'])).fetchone():
                raise ValueError('Action not found')
            db.execute('UPDATE session_effects SET after=?, changed=? WHERE id=?', (encoded(after), encoded(changed), eid))
            if inverse is not None:
                db.execute('UPDATE session_effects SET inverse=? WHERE id=?', (inverse, eid))
            self._event(db, row, 'observed', {'id': eid, 'changed': changed})

    def mark_unknown(self, sid, eid, reason):
        with self.store.db() as db:
            db.execute('BEGIN IMMEDIATE')
            row = self._row(db, sid)
            effect = db.execute('SELECT * FROM session_effects WHERE id=? AND lineage=?', (eid, row['lineage'])).fetchone()
            if not effect or effect['status'] != 'pending':
                raise ValueError('Only pending actions can become unknown')
            db.execute('UPDATE session_effects SET status=? WHERE id=?', ('unknown', eid))
            self._event(db, row, 'unconfirmed', {'id': eid, 'reason': reason})

    def verify(self, sid, eid, source, tier, result, detail):
        vid = uuid.uuid4().hex
        with self.store.db() as db:
            db.execute('BEGIN IMMEDIATE')
            row = self._row(db, sid)
            if not db.execute('SELECT 1 FROM session_effects WHERE id=? AND lineage=?', (eid, row['lineage'])).fetchone():
                raise ValueError('Action not found')
            db.execute('INSERT INTO session_verifications(id,lineage,effect,created,source,tier,result,detail) VALUES(?,?,?,?,?,?,?,?)',
                       (vid, row['lineage'], eid, self.store.now(), source, tier, result, encoded(detail)))
            self._event(db, row, 'verified', {'id': eid, 'source': source, 'tier': tier, 'result': result})
        return vid

    def effects_since(self, sid, cid):
        """Lineage effects recorded after the checkpoint, in insertion order."""
        with self.store.db() as db:
            row = self._row(db, sid)
            if not db.execute('SELECT 1 FROM session_checkpoints WHERE id=? AND session=?', (cid, sid)).fetchone():
                raise ValueError('Checkpoint does not belong to session')
            later = self._since(db, row['lineage'], cid)
            return [e for e in self._effects(db, row['lineage']) if e['id'] in later]

    def _since(self, db, lineage, cid):
        """Ids of the lineage's effects recorded after the checkpoint."""
        events = db.execute('SELECT seq, kind, detail FROM session_events WHERE lineage=? AND kind IN (?,?)', (lineage, 'checkpoint', 'external_action')).fetchall()
        marker = next(e['seq'] for e in events if e['kind'] == 'checkpoint' and json.loads(e['detail'])['id'] == cid)
        return {json.loads(e['detail'])['id'] for e in events if e['kind'] == 'external_action' and e['seq'] > marker}

    def reconcile(self, sid, eid, status, evidence):
        if status not in ('completed', 'not_completed') or not isinstance(evidence, str) or not evidence.strip():
            raise ValueError('A definite outcome and verification evidence are required')
        with self.store.db() as db:
            db.execute('BEGIN IMMEDIATE')
            row = self._row(db, sid)
            effect = db.execute('SELECT * FROM session_effects WHERE id=? AND lineage=?', (eid, row['lineage'])).fetchone()
            if not effect or effect['status'] not in ('unknown', 'pending'):
                raise ValueError('Only unresolved actions can be reconciled')
            db.execute('UPDATE session_effects SET status=? WHERE id=?', (status, eid))
            self._event(db, row, 'reconciled', {'id': eid, 'status': status, 'evidence': evidence})

    def mark_undone(self, sid, eid, evidence):
        """Record that a rewind really reversed a completed action that carried an undo recipe."""
        if not isinstance(evidence, str) or not evidence.strip():
            raise ValueError('Evidence is required')
        with self.store.db() as db:
            db.execute('BEGIN IMMEDIATE')
            row = self._row(db, sid)
            effect = db.execute('SELECT * FROM session_effects WHERE id=? AND lineage=?', (eid, row['lineage'])).fetchone()
            if not effect or effect['status'] != 'completed' or not (effect['undo'] or effect['inverse']):
                raise ValueError('Only completed actions with an undo recipe or inverse can be marked undone')
            db.execute('UPDATE session_effects SET status=? WHERE id=?', ('undone', eid))
            self._event(db, row, 'undone', {'id': eid, 'evidence': evidence})

    def mark_redone(self, sid, eid, evidence):
        """Record that a roll forward put an undone action back in effect, checked against its recorded after-state."""
        if not isinstance(evidence, str) or not evidence.strip():
            raise ValueError('Evidence is required')
        with self.store.db() as db:
            db.execute('BEGIN IMMEDIATE')
            row = self._row(db, sid)
            effect = db.execute('SELECT * FROM session_effects WHERE id=? AND lineage=?', (eid, row['lineage'])).fetchone()
            if not effect or effect['status'] != 'undone':
                raise ValueError('Only undone actions can be put back')
            db.execute('UPDATE session_effects SET status=? WHERE id=?', ('completed', eid))
            self._event(db, row, 'redone', {'id': eid, 'evidence': evidence})

    def _plan(self, db, sid, cid):
        row = self._row(db, sid)
        cp = db.execute('SELECT * FROM session_checkpoints WHERE id=? AND session=?', (cid, sid)).fetchone()
        if not cp:
            raise ValueError('Checkpoint does not belong to session')
        document = json.loads(cp['document'])
        effects = self._effects(db, row['lineage'])
        revision = db.execute('SELECT MAX(seq) FROM session_events WHERE lineage=?', (row['lineage'],)).fetchone()[0]
        from undo import classify   # undo imports this module
        since = self._since(db, row['lineage'], cid)
        warnings = []
        for e in effects:
            if e['status'] in UNRESOLVED:
                warnings.append(f"{e['kind']}: {e['detail']}. Outcome uncertain; verify with the service before resuming."
                                if e['status'] != 'held' else f"{e['kind']}: {e['detail']}. Held before release; cancel it first.")
            elif e['status'] != 'completed' or e['id'] not in since:
                continue   # rewind only reverses actions taken after the checkpoint
            elif classify(e) in ('reversible', 'conditional'):
                warnings.append(f"{e['kind']}: {e['detail']}. Rewind will undo this action.")
            elif classify(e) == 'irreversible':
                warnings.append(f"{e['kind']}: {e['detail']}. Rewind cannot undo this action. It remains in the shared action ledger.")
            elif classify(e) == 'unobserved':
                warnings.append(f"{e['kind']}: {e['detail']}. Nothing observed what this action changed, so rewind cannot undo "
                                "it. It remains in the shared action ledger.")
        resources = []
        for name, value in document['resources'].items():
            mode = value['recovery']
            description = {'logical': 'The agent picks up from this point',
                           'snapshot': 'Start a new machine from the saved snapshot; the current machine is left untouched'}.get(
                               mode, 'Observation only; live machine or network restoration is unavailable')
            resources.append({'name': name, 'mode': mode, 'description': description})
            if mode == 'snapshot':
                warnings.append(name + ': a new machine will be started from the snapshot. The current machine keeps running and billing until you end it.')
            elif mode != 'logical':
                warnings.append(name + ': historical observation only; live state cannot be restored by this adapter.')
        plan = {'session': sid, 'checkpoint': cid, 'revision': revision, 'resources': resources,
                'effects': effects, 'warnings': warnings,
                'blocked': any(e['status'] in UNRESOLVED for e in effects)}
        plan['receipt'] = hashlib.sha256(encoded(plan).encode()).hexdigest()
        return plan

    def preview(self, sid, cid):
        with self.store.db() as db:
            db.execute('BEGIN')
            return self._plan(db, sid, cid)

    def rewind(self, sid, cid, receipt, acknowledge=False):
        with self.store.db() as db:
            db.execute('BEGIN IMMEDIATE')
            plan = self._plan(db, sid, cid)
            if receipt != plan['receipt']:
                raise ValueError('Session changed. Review a fresh rewind preview.')
            if plan['blocked']:
                raise ValueError('Rewind blocked until uncertain external actions are reconciled')
            if acknowledge is not True:
                raise ValueError('Review and acknowledge rewind consequences first')
            row = self._row(db, sid)
            original = json.loads(db.execute('SELECT document FROM session_checkpoints WHERE id=?', (cid,)).fetchone()[0])
            # Only supported state enters the restored branch; observations are not live state.
            observations = {k: v for k, v in original['resources'].items() if v['recovery'] == 'unavailable'}
            kept = {k: v for k, v in original['resources'].items() if v['recovery'] in ('logical', 'snapshot')}
            for value in kept.values():
                if value['recovery'] == 'snapshot':
                    # Not live until a machine is started from the snapshot; never point at the old machine.
                    value['state'] = {'snapshot': value['state']['snapshot'], 'sandbox': None, 'restore': 'pending'}
            original['resources'] = kept
            original['historical_observations'] = observations
            # a copy is made for every rewind, even one that reverses nothing: never call it recovered
            original['title'] = re.sub(r'(?: / (?:recovered|rewind copy))+$', '', original['title']) + ' / rewind copy'
            branch = uuid.uuid4().hex
            db.execute('INSERT INTO sessions VALUES(?,?,?,?)', (branch, row['lineage'], cid, encoded(original)))
            self._event(db, {'id': branch, 'lineage': row['lineage']}, 'rewound', {'checkpoint': cid, 'receipt': receipt})
            return branch
