"""Authoritative state and the durable ledger.

All five applications read and write the same `docs` table. A mutation and its history entry are written in one SQLite
transaction, so a change can never exist without a recoverable record (before, after, inverse, dependencies).
"""
import copy
import json
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path

from . import clock, ops

SCHEMA = '''
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS docs(path TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS events(
  seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT UNIQUE NOT NULL, execution_id TEXT, branch_id TEXT, actor_type TEXT NOT NULL, actor_id TEXT,
  app TEXT, tool TEXT, kind TEXT NOT NULL, number INTEGER, label TEXT, narration TEXT, args TEXT, ops TEXT, changes TEXT, at TEXT NOT NULL,
  checkpoint_id TEXT, reversibility TEXT, strategy TEXT, inverse TEXT, depends_on TEXT, result TEXT, status TEXT, reverses TEXT, source_app TEXT, meta TEXT);
CREATE TABLE IF NOT EXISTS checkpoints(id TEXT PRIMARY KEY, ordinal INTEGER, event_seq INTEGER, branch_id TEXT, execution_id TEXT, label TEXT, at TEXT, snapshot TEXT, auto INTEGER);
CREATE TABLE IF NOT EXISTS branches(id TEXT PRIMARY KEY, kind TEXT, label TEXT, parent_branch TEXT, from_checkpoint TEXT, execution_id TEXT, status TEXT, locked INTEGER DEFAULT 0, created TEXT);
CREATE TABLE IF NOT EXISTS executions(id TEXT PRIMARY KEY, branch_id TEXT, instruction TEXT, status TEXT, planned INTEGER, created TEXT, finished TEXT, final_snapshot TEXT, error TEXT);
CREATE TABLE IF NOT EXISTS rewinds(id TEXT PRIMARY KEY, branch_id TEXT, checkpoint_id TEXT, status TEXT, receipt TEXT, plan TEXT, pre_snapshot TEXT, verification TEXT, created TEXT, finished TEXT, summary TEXT);
CREATE TABLE IF NOT EXISTS rewind_steps(id TEXT PRIMARY KEY, rewind_id TEXT, ord INTEGER, event_id TEXT, number INTEGER, app TEXT, label TEXT, strategy TEXT, status TEXT, evidence TEXT, error TEXT, attempts INTEGER DEFAULT 0, started TEXT, finished TEXT);
'''
TABLES = ('meta', 'docs', 'events', 'checkpoints', 'branches', 'executions', 'rewinds', 'rewind_steps')
TICK_SECONDS = 41


class BranchLocked(ValueError):
    pass


class OperationConflict(ValueError):
    pass


class Irreversible(OperationConflict):
    """The external effect already happened (for example a delivered message), so the inverse is refused rather than faked."""


def js(value):
    return None if value is None else json.dumps(value, sort_keys=True, separators=(',', ':'))


def un(value):
    return None if value is None else json.loads(value)


SEED = {
    'storefront/product/SONY-XM5-BLK': {'sku': 'SONY-XM5-BLK', 'name': 'Sony WH-1000XM5', 'price': 300.0, 'unit_cost': 210.0, 'status': 'active'},
    'storefront/product/SONY-XM4-BLK': {'sku': 'SONY-XM4-BLK', 'name': 'Sony WH-1000XM4', 'price': 250.0, 'unit_cost': 170.0, 'status': 'active'},
    'storefront/discount/WELCOME10': {'code': 'WELCOME10', 'name': 'Welcome discount', 'pct': 10, 'status': 'active'},
    'storefront/promotion/flash': {'name': 'Black Friday Flash Sale', 'product_sku': None, 'discount_pct': 0, 'stacking': False,
                                   'landing_published': False, 'landing_url': None, 'banner_published': False, 'banner_text': None},
    'inventory/warehouse/LAX': {'id': 'LAX', 'name': 'Los Angeles Distribution Centre', 'city': 'Los Angeles', 'state': 'CA', 'zip': '90001',
                                'available': 300, 'reserved': 0, 'damaged': 0},
    'inventory/warehouse/EWR': {'id': 'EWR', 'name': 'Newark Distribution Centre', 'city': 'Newark', 'state': 'NJ', 'zip': '07102',
                                'available': 200, 'reserved': 0, 'damaged': 0},
    'inventory/allocation/flash': {'sku_scope': 'flash-sale pool', 'limit': None},
    'fulfilment/config/default': {'method': 'standard_ground', 'fee_usd': 7.99, 'priority': 'standard'},
    'marketing/segment/existing_us': {'id': 'existing_us', 'name': 'Existing US Customers', 'size': 1200},
    'marketing/segment/all_us': {'id': 'all_us', 'name': 'All US Customers', 'size': 12000},
    'marketing/targeting/flash': {'segment': None},
    'procurement/supplier/SUP-1001': {'id': 'SUP-1001', 'name': 'Pacific Audio Distribution, Inc.', 'city': 'Torrance', 'state': 'CA', 'zip': '90501', 'terms': 'Net 30'},
    'procurement/supplier/SUP-1002': {'id': 'SUP-1002', 'name': 'Atlantic Consumer Electronics Wholesale', 'city': 'Edison', 'state': 'NJ', 'zip': '08837', 'terms': 'Net 45'},
}
APPS = ('storefront', 'inventory', 'fulfilment', 'marketing', 'procurement')


class World:
    def __init__(self, root):
        self.path = Path(root) / 'flashsale.sqlite3'
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self._c = None
        self._depth = 0
        self.gen = 0
        with self.tx() as c:
            for statement in SCHEMA.split(';'):
                if statement.strip():
                    c.execute(statement)
        if self.meta('seeded') is None:
            self.reset()

    # -- transactions ------------------------------------------------------------------------------------------------
    @contextmanager
    def tx(self):
        with self.lock:
            if self._depth:
                self._depth += 1
                try:
                    yield self._c
                finally:
                    self._depth -= 1
                return
            c = sqlite3.connect(self.path, timeout=30, isolation_level=None)
            c.row_factory = sqlite3.Row
            c.execute('PRAGMA journal_mode=WAL')
            c.execute('BEGIN IMMEDIATE')
            self._c, self._depth = c, 1
            try:
                yield c
                c.execute('COMMIT')
            except BaseException:
                c.execute('ROLLBACK')
                raise
            finally:
                self._c, self._depth = None, 0
                c.close()

    def meta(self, key, default=None):
        with self.tx() as c:
            row = c.execute('SELECT value FROM meta WHERE key=?', (key,)).fetchone()
            return json.loads(row['value']) if row else default

    def set_meta(self, key, value):
        with self.tx() as c:
            c.execute('INSERT OR REPLACE INTO meta VALUES(?,?)', (key, json.dumps(value)))

    def next_id(self, prefix, width=4, start=1):
        with self.tx():
            n = self.meta('ctr:' + prefix, start - 1) + 1
            self.set_meta('ctr:' + prefix, n)
            return f'{prefix}-{n:0{width}d}'

    # -- clock -------------------------------------------------------------------------------------------------------
    def now(self):
        return self.meta('clock', clock.START_UTC.isoformat())

    def tick(self, seconds=TICK_SECONDS):
        with self.tx():
            self.set_meta('clock', clock.add_seconds(self.now(), seconds))

    # -- reset -------------------------------------------------------------------------------------------------------
    def reset(self):
        """Restore seeded business data, clear executions, branches, jobs, recovery state and the virtual clock."""
        with self.tx() as c:
            for table in TABLES:
                c.execute(f'DELETE FROM {table}')
            for path, doc in SEED.items():
                c.execute('INSERT INTO docs VALUES(?,?)', (path, js(doc)))
            self.set_meta('seeded', True)
            self.set_meta('clock', clock.START_UTC.isoformat())
            self.gen += 1

    # -- documents ---------------------------------------------------------------------------------------------------
    def docs(self, prefix=None):
        with self.tx() as c:
            rows = c.execute('SELECT path, value FROM docs' + (' WHERE path LIKE ?' if prefix else ''), (prefix + '%',) if prefix else ()).fetchall()
            return {r['path']: json.loads(r['value']) for r in rows}

    def doc(self, path):
        return self.docs().get(path)

    def _write_docs(self, c, changed):
        for path, doc in changed.items():
            c.execute('INSERT OR REPLACE INTO docs VALUES(?,?)', (path, js(doc)))

    # -- ledger ------------------------------------------------------------------------------------------------------
    def commit(self, *, actor_type, actor_id, app, tool, label, ops_list, kind='mutation', branch_id=None, execution_id=None, number=None,
               reversibility='reversible', strategy='restore', inverse_label='', depends_on=(), args=None, narration='', inverse_mode=False,
               reverses=None, source_app=None, meta=None, status='committed', result='committed'):
        """Apply ops and record the history entry atomically. Raises OperationConflict (nothing written) if a precondition fails."""
        with self.tx() as c:
            if actor_type == 'agent' and branch_id and self.branch(branch_id).get('locked'):
                raise BranchLocked(f'Branch {branch_id} is locked by a rewind in progress')
            working = {p: copy.deepcopy(d) for p, d in self.docs().items() if any(p == o['path'] for o in ops_list)}
            recorded, changes = [], []
            for op in ops_list:
                if inverse_mode:
                    verdict, detail = ops.check_inverse(working, op)
                    if verdict == 'irreversible':
                        raise Irreversible(detail)
                    if verdict == 'conflict':
                        raise OperationConflict(detail)
                    if verdict == 'noop':
                        recorded.append(op)
                        continue
                else:
                    verdict, detail = ops.check_forward(working, op)
                    if verdict != 'ok':
                        raise OperationConflict(detail)
                    op = ops.normalise(working, op)
                before, after = ops.apply(working, op)
                recorded.append(op)
                changes.append({'key': ops.label(op), 'before': before, 'after': after, 'op': op['op']})
            self._write_docs(c, {p: working[p] for p in working})
            inverse = None
            if not inverse_mode and kind == 'mutation':
                inverse = {'strategy': strategy, 'label': inverse_label or label, 'ops': [ops.invert(o) for o in reversed(recorded)]}
            eid = self.next_id('hum' if actor_type == 'human' else 'act' if kind == 'mutation' and actor_type == 'agent' else 'evt')
            at = self.now()
            cp = c.execute('SELECT id FROM checkpoints ORDER BY event_seq DESC LIMIT 1').fetchone()
            c.execute('INSERT INTO events(id,execution_id,branch_id,actor_type,actor_id,app,tool,kind,number,label,narration,args,ops,changes,at,checkpoint_id,'
                      'reversibility,strategy,inverse,depends_on,result,status,reverses,source_app,meta) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                      (eid, execution_id, branch_id, actor_type, actor_id, app, tool, kind, number, label, narration, js(args), js(recorded), js(changes), at,
                       cp['id'] if cp else None, reversibility, strategy, js(inverse), js(list(depends_on)), result, status, reverses, source_app or app, js(meta)))
            self.tick()
            return self.event(eid)

    def _event_row(self, row):
        out = dict(row)
        for column in ('args', 'ops', 'changes', 'inverse', 'depends_on', 'meta'):
            out[column] = un(out[column])
        return out

    def event(self, eid):
        with self.tx() as c:
            row = c.execute('SELECT * FROM events WHERE id=?', (eid,)).fetchone()
            return self._event_row(row) if row else None

    def events(self, branch_id=None, kinds=None, after_seq=None):
        with self.tx() as c:
            rows = c.execute('SELECT * FROM events ORDER BY seq').fetchall()
        out = [self._event_row(r) for r in rows]
        if branch_id is not None:
            out = [e for e in out if e['branch_id'] == branch_id]
        if kinds:
            out = [e for e in out if e['kind'] in kinds]
        if after_seq is not None:
            out = [e for e in out if e['seq'] > after_seq]
        return out

    def set_event_status(self, eid, status, result=None):
        with self.tx() as c:
            c.execute('UPDATE events SET status=?, result=COALESCE(?,result) WHERE id=?', (status, result, eid))

    def record(self, **fields):
        """A non-mutating ledger entry (read, notice, checkpoint, rewind marker)."""
        return self.commit(ops_list=[], **fields)

    # -- checkpoints -------------------------------------------------------------------------------------------------
    def checkpoint(self, branch_id, execution_id, label, auto=True):
        with self.tx() as c:
            cid = self.next_id('cp', 3, 0)
            ordinal = c.execute('SELECT COUNT(*) FROM checkpoints WHERE branch_id=?', (branch_id,)).fetchone()[0]
            snapshot = self.docs()
            marker = self.record(actor_type='timemachine', actor_id='timemachine', app='timemachine', tool='checkpoint', kind='checkpoint',
                                 label='Checkpoint: ' + label, branch_id=branch_id, execution_id=execution_id, meta={'checkpoint': cid})
            c.execute('INSERT INTO checkpoints VALUES(?,?,?,?,?,?,?,?,?)',
                      (cid, ordinal, marker['seq'], branch_id, execution_id, label, self.now(), js(snapshot), 1 if auto else 0))
            return cid

    def checkpoints(self, branch_id=None, with_snapshot=False):
        with self.tx() as c:
            rows = c.execute('SELECT * FROM checkpoints ORDER BY event_seq').fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d['snapshot'] = un(d['snapshot']) if with_snapshot else None
            if not with_snapshot:
                d.pop('snapshot')
            if branch_id is None or d['branch_id'] == branch_id:
                out.append(d)
        return out

    def get_checkpoint(self, cid):
        with self.tx() as c:
            row = c.execute('SELECT * FROM checkpoints WHERE id=?', (cid,)).fetchone()
        if not row:
            raise ValueError('Checkpoint not found')
        d = dict(row)
        d['snapshot'] = un(d['snapshot'])
        return d

    # -- branches and executions -------------------------------------------------------------------------------------
    def create_branch(self, kind, label, parent=None, from_checkpoint=None):
        with self.tx() as c:
            bid = self.next_id('branch', 2)
            eid = self.next_id('exec', 2)
            c.execute('INSERT INTO branches VALUES(?,?,?,?,?,?,?,?,?)', (bid, kind, label, parent, from_checkpoint, eid, 'active', 0, self.now()))
            return bid, eid

    def branch(self, bid):
        with self.tx() as c:
            row = c.execute('SELECT * FROM branches WHERE id=?', (bid,)).fetchone()
        if not row:
            raise ValueError('Branch not found')
        return dict(row)

    def branches(self):
        with self.tx() as c:
            return [dict(r) for r in c.execute('SELECT * FROM branches ORDER BY rowid')]

    def update_branch(self, bid, **fields):
        with self.tx() as c:
            for k, v in fields.items():
                c.execute(f'UPDATE branches SET {k}=? WHERE id=?', (v, bid))

    def new_execution(self, execution_id, branch_id, instruction, planned, status='running'):
        with self.tx() as c:
            c.execute('INSERT INTO executions VALUES(?,?,?,?,?,?,?,?,?)', (execution_id, branch_id, instruction, status, planned, self.now(), None, None, None))

    def set_execution_status(self, execution_id, status):
        with self.tx() as c:
            c.execute('UPDATE executions SET status=? WHERE id=?', (status, execution_id))

    def finish_execution(self, execution_id, status, error=None):
        with self.tx() as c:
            c.execute('UPDATE executions SET status=?, finished=?, final_snapshot=?, error=? WHERE id=?',
                      (status, self.now(), js(self.docs()), error, execution_id))

    def executions(self):
        with self.tx() as c:
            rows = c.execute('SELECT * FROM executions ORDER BY rowid').fetchall()
        return [{**dict(r), 'final_snapshot': un(r['final_snapshot'])} for r in rows]

    def execution(self, execution_id):
        found = [e for e in self.executions() if e['id'] == execution_id]
        if not found:
            raise ValueError('Execution not found')
        return found[0]
