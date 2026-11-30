# Tiered Probes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Record before/after values for every probed action. Undo one action plus its dependents, verify every undo against stored values, and label all evidence with its source tier. Cover Gmail, Calendar and Sheets, a new Northwind Supply store, and page reads.

**Architecture:**
- **Probes:** a probe adapter (`read`, `restore`, `role`, `reversibility`, `matches`) exists per source.
- **Recording:** `recorder.py` wraps every recorded action. It reads before, writes the ledger, reads after, then diffs and reconciles.
- **Undo:** `undo.py` holds pure functions that derive class, tier, dependency edges and the undo set from stored effects. It also holds the `Undo` engine used by both selective undo and whole-session rewind.
- **Storage:** everything new is stored as additive columns and one new table in the existing SQLite ledger.

**Tech Stack:** Python 3.11 standard library only (`urllib`, `sqlite3`, `http.server`, `unittest`). Playwright stays limited to `scripts/`.

**Spec:** `docs/superpowers/specs/2026-11-30-tiered-probes-design.md`. Read it first; this plan argues from it.

## Global Constraints

- No new runtime dependencies. Google and store calls use `urllib`.
- Schema changes are additive only, using the `ALTER TABLE … ADD COLUMN` try/except pattern already in `Sessions.__init__`.
- Secrets stay in `.env` and process memory only, never in the session database. This covers Google tokens, `STORE_ADMIN_TOKEN` and sandbox secrets.
- Each probe read is capped at **200 keys** and **256 KB** of JSON (`json.dumps(snapshot)` encoded as UTF-8). Larger reads raise `ValueError` naming the limit.
- Source tiers:
  - `gmail`, `calendar`, `sheets` and `store` are `service`;
  - `page` is `page`;
  - no probe is `none`;
  - a person's reconcile is `manual`.
- Evidence labels are exact:
  - service: `Confirmed by Google Gmail`, `Confirmed by Google Calendar`, `Confirmed by Google Sheets`, `Confirmed by Northwind Supply`;
  - page: `Shown on the page`, never "verified".
- A verification that compares zero keys has the result `not_checked`, never `match`.
- Existing guarantees stay intact:
  - the ledger is written before dispatch;
  - `pending`/`unknown` effects block;
  - stale receipts are refused;
  - effects belong to the lineage.
- The full suite stays green after every task: `python -m unittest discover -s tests -v`.
- Work happens on the branch `feature/tiered-probes`, created from `main` before Task 1. Commit `docs/superpowers/` together with Task 1.

## Review Focus

1. **A probe read fails before the action** (Google 401, store unreachable). `do()` raises. Nothing is written to the ledger and nothing is dispatched. *Test: Task 3, `test_before_read_failure_dispatches_nothing`.*
2. **A probe read fails during settle.** The effect stays `pending`, never `unknown` or `completed`, and the error is recorded as an event. *Test: Task 3, `test_settle_read_failure_leaves_pending`.*
3. **A read fails after an inverse has already been applied mid-undo.** The walk stops, a `not_checked` verification and an `undo_failed` event are recorded, and the effect stays `completed`, never `undone`. *Test: Task 4, `test_read_failure_after_restore_is_not_marked_undone`.*
4. **A probe query matches more than 200 keys,** for example a broad Gmail search. The read is refused before anything runs, with a message that names the limit. *Test: Task 2, `test_snapshot_over_200_keys_is_refused`.*
5. **Undo is asked for an effect that is already undone, `not_completed`, or from another lineage.** It's refused with a clear reason, and no inverse runs. *Test: Task 4, `test_undo_refuses_undone_and_foreign_effects`.*

---

### Task 1: Ledger columns, verifications and ordering in `Sessions`

**Files:**
- Modify: `sessions.py` (schema in `__init__`, `effect`, `state`, `mark_undone`, `_plan`)
- Test: `tests/test_sessions.py`

**Interfaces:**
- Produces, in `sessions.py`:
  - `Sessions.effect(sid, key, kind, status, detail, undo=None, probe=None, before=None, depends_on=None, inverse=None) -> str`. `source` is stored from `probe['source']`.
  - `Sessions.observe(sid, eid, after: dict, changed: dict[str, str], inverse: str | None = None) -> None`. `changed` maps key → role (`state` | `derived` | `append_only`). `inverse`, when given, replaces the stored inverse.
  - `Sessions.mark_unknown(sid, eid, reason: str) -> None`. Moves `pending` → `unknown` and writes an event `unconfirmed`.
  - `Sessions.verify(sid, eid, source, tier, result, detail: list[dict]) -> str`. Inserts into `session_verifications` and writes an event `verified`.
  - `Sessions.effects_since(sid, cid) -> list[dict]`. Returns the lineage effects whose `external_action` event comes after the checkpoint's event.
  - `Sessions.state(sid)`:
    - effects are ordered by insertion, and each includes `seq` (the SQLite `rowid`);
    - the JSON columns `probe`, `before`, `after`, `changed` and `depends_on` are decoded;
    - a new key, `verifications`, holds the lineage's rows with `detail` decoded.
  - `inverse` values: `'restore'`, `'restore_conditional'`, `'recipe'`, or `None`.

- [ ] **Step 1: Write the failing tests** in `tests/test_sessions.py`

```python
def test_probed_effect_round_trips_before_after_and_changed(self):
    sid = self.engine.create('t', {'agent': {'recovery': 'logical', 'state': {}}})
    probe = {'source': 'store', 'target': {'paths': ['cart']}}
    eid = self.engine.effect(sid, 'k1', 'change', 'pending', 'Set qty', probe=probe,
                             before={'store:cart:item:paper:qty': 10}, depends_on=['k0'], inverse='restore')
    self.engine.observe(sid, eid, {'store:cart:item:paper:qty': 100}, {'store:cart:item:paper:qty': 'state'})
    e = self.engine.state(sid)['effects'][0]
    self.assertEqual((e['source'], e['probe'], e['before'], e['after']), ('store', probe, {'store:cart:item:paper:qty': 10}, {'store:cart:item:paper:qty': 100}))
    self.assertEqual((e['changed'], e['depends_on'], e['inverse']), ({'store:cart:item:paper:qty': 'state'}, ['k0'], 'restore'))
    self.assertIsInstance(e['seq'], int)

def test_legacy_effect_rows_decode_as_none(self):
    sid, cp = self.demo()
    e = self.engine.state(sid)['effects'][0]
    self.assertEqual((e['probe'], e['before'], e['changed'], e['source']), (None, None, None, None))

def test_verifications_and_unknown_are_recorded(self):
    sid = self.engine.create('t', {'agent': {'recovery': 'logical', 'state': {}}})
    eid = self.engine.effect(sid, 'k1', 'change', 'pending', 'x')
    self.engine.mark_unknown(sid, eid, 'no change seen')
    self.assertEqual(self.engine.state(sid)['effects'][0]['status'], 'unknown')
    self.engine.verify(sid, eid, 'store', 'service', 'match', [{'key': 'a', 'expected': 1, 'actual': 1, 'ok': True}])
    v = self.engine.state(sid)['verifications'][0]
    self.assertEqual((v['result'], v['tier'], v['detail'][0]['ok']), ('match', 'service', True))

def test_effects_since_excludes_effects_before_the_checkpoint(self):
    sid = self.engine.create('t', {'agent': {'recovery': 'logical', 'state': {}}})
    self.engine.effect(sid, 'early', 'change', 'completed', 'early')
    cp = self.engine.checkpoint(sid, 'cp')
    self.engine.effect(sid, 'late', 'change', 'completed', 'late')
    self.assertEqual([e['operation_key'] for e in self.engine.effects_since(sid, cp)], ['late'])

def test_mark_undone_accepts_restore_inverse(self):
    sid = self.engine.create('t', {'agent': {'recovery': 'logical', 'state': {}}})
    eid = self.engine.effect(sid, 'k', 'change', 'completed', 'x', inverse='restore')
    self.engine.mark_undone(sid, eid, 'Confirmed by Northwind Supply: 1 of 1 values match')
    self.assertEqual(self.engine.state(sid)['effects'][0]['status'], 'undone')
```

- [ ] **Step 2: Run the tests and confirm they fail**

Run: `python -m unittest discover -s tests -p test_sessions.py -v`
Expected: FAIL with `TypeError: effect() got an unexpected keyword argument 'probe'`.

- [ ] **Step 3: Implement**
  - **Schema:** add the columns `probe`, `source`, `before`, `after`, `changed`, `depends_on` and `inverse` to `session_effects`, one `ALTER` per column, each in its own try/except. Create the `session_verifications` table exactly as in spec section 6.
  - **Ordering:** `state()` and `_plan()` select `rowid AS seq, *` and `ORDER BY rowid`. The current `ORDER BY id` sorts random UUIDs.
  - **Rewind warnings:** `_plan` warns "Rewind will undo this action." when `undo` or `inverse` is set.
  - **`effects_since`:** compare the event `seq` of the checkpoint's `checkpoint` event with each effect's `external_action` event. The event detail carries the effect `id`.

- [ ] **Step 4: Run the full suite and confirm it passes**

Run: `python -m unittest discover -s tests -v`
Expected: all tests pass, old and new.

- [ ] **Step 5: Commit**

```bash
git add sessions.py tests/test_sessions.py docs/superpowers
git commit -m "feat: store probe data, verifications and insertion order in the ledger"
```

---

### Task 2: Probe core and the test fake

**Files:**
- Create: `probes.py`, `tests/fakes.py`
- Test: `tests/test_probes.py`

**Interfaces:**
- Produces, in `probes.py`:
  - `SOURCE_TIER = {'gmail': 'service', 'calendar': 'service', 'sheets': 'service', 'store': 'service', 'page': 'page'}`
  - `SOURCE_LABEL = {'gmail': 'Google Gmail', 'calendar': 'Google Calendar', 'sheets': 'Google Sheets', 'store': 'Northwind Supply', 'page': 'the page'}`
  - `MAX_KEYS = 200`, `MAX_BYTES = 256_000`
  - `check_size(snapshot: dict) -> dict`: returns the snapshot, or raises `ValueError`.
  - `changed_keys(before: dict, after: dict) -> list[str]`: sorted keys whose values differ, including keys that appeared or disappeared.
  - `evidence(source: str, detail: list[dict]) -> str`:
    - service: `"Confirmed by <label>: <ok> of <n> values match"`;
    - page: `"Shown on the page: <ok> of <n> values match"`.
  - `observed(source: str, changed: list[str], before: dict, after: dict) -> str`: settle-time evidence. For example: `"Confirmed by Northwind Supply: store:cart:item:paper:qty 10 → 100"`, listing at most 3 keys and then `"and N more"`.
  - `class ProbeAdapter`: the base class with defaults.
    - `source = ''`
    - `read(target) -> dict`: abstract.
    - `restore(target, before, current) -> dict | None`: returns `None`.
    - `reversibility(before, after) -> str`: returns `'reversible'`.
    - `role(key, before_value, after_value) -> str`: returns `'state'`.
    - `appended_kind() -> str`: returns `'external'`.
    - `matches(before, actual, keys) -> list[dict]`: key-by-key `[{'key', 'expected', 'actual', 'ok'}]`.
  - `registry() -> dict[str, ProbeAdapter]`: builds adapters from the environment. It is lazy, and a source whose settings are missing is absent. Later tasks add their adapters to it.
- Produces, in `tests/fakes.py`:
  - `FakeProbe(source='store', world=None, roles=None, conditional=False, fail_reads=0)`.
  - `world` is a dict; `read(target)` returns the items whose key starts with `target.get('prefix', '')`.
  - `restore` writes `before` values back into `world`.
  - `roles` maps a key prefix to a role.
  - `fail_reads=N` makes the next N reads raise `OSError`.
  - `reads` counts reads.

- [ ] **Step 1: Write the failing tests** in `tests/test_probes.py`

```python
def test_changed_keys_include_added_and_removed(self):
    self.assertEqual(probes.changed_keys({'a': 1, 'b': 2}, {'a': 1, 'b': 3, 'c': 4}), ['b', 'c'])
    self.assertEqual(probes.changed_keys({'a': 1}, {}), ['a'])

def test_snapshot_over_200_keys_is_refused(self):
    with self.assertRaisesRegex(ValueError, '200'):
        probes.check_size({str(i): i for i in range(201)})

def test_snapshot_over_256kb_is_refused(self):
    with self.assertRaisesRegex(ValueError, '256'):
        probes.check_size({'a': 'x' * 260_000})

def test_evidence_labels_never_say_verified_for_page(self):
    detail = [{'key': 'k', 'expected': 1, 'actual': 1, 'ok': True}]
    self.assertEqual(probes.evidence('store', detail), 'Confirmed by Northwind Supply: 1 of 1 values match')
    self.assertEqual(probes.evidence('page', detail), 'Shown on the page: 1 of 1 values match')

def test_fake_probe_restores_and_fails_on_demand(self):
    p = FakeProbe(world={'store:a': 1}, fail_reads=1)
    with self.assertRaises(OSError): p.read({})
    p.world['store:a'] = 2
    p.restore({}, {'store:a': 1}, p.read({}))
    self.assertEqual(p.read({}), {'store:a': 1})
```

- [ ] **Step 2: Run and confirm they fail**

Run: `python -m unittest discover -s tests -p test_probes.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'probes'`.

- [ ] **Step 3: Implement `probes.py` and `tests/fakes.py`** to the interfaces above. `registry()` returns `{}` for now.

- [ ] **Step 4: Run and confirm they pass**

Run: `python -m unittest discover -s tests -v`
Expected: all tests pass.

- [ ] **Step 5: Commit**: `git add probes.py tests/fakes.py tests/test_probes.py && git commit -m "feat: probe core, size limits and evidence labels"`

---

### Task 3: Recorder (before, settle, child effects, reconcile) wired into `Workspace` and `SessionRunner`

**Files:**
- Create: `recorder.py`
- Modify: `workspace.py` (`__init__`, `do`, new `settle` and `reconcile`), `session_runner.py` (`act`)
- Test: `tests/test_recorder.py`

**Interfaces:**
- Consumes:
  - Task 1: `Sessions.effect/observe/mark_unknown/reconcile`.
  - Task 2: `check_size`, `changed_keys`, `observed` and adapters.
- Produces, in `recorder.py`:
  - `Recorder(sessions, adapters: dict, sleep=time.sleep)`
  - `Recorder.begin(sid, key, kind, description, probe=None, depends_on=None, undo=None) -> str`. It reads before (when probed), checks the size, and writes a `pending` effect. Inverse: `'recipe'` if `undo` is given; else `'restore'` if the adapter's tier is `service`; else `None`. An unknown source raises `ValueError('No probe adapter for <source>')`.
  - `Recorder.settle(sid, eid, attempts=3, wait=2.0) -> dict`: returns the effect row.
  - `Recorder.reconcile(sid, eid, status, evidence) -> None`. For a probed effect with status `completed`, it re-reads first and calls `observe` before `Sessions.reconcile`.
- Produces, in `workspace.py`:
  - `Workspace(sessions, client=None, probes=None)`. `probes` defaults to `probes.registry()`.
  - `Workspace.do(sid, description, actions, undo=None, kind='change', key=None, probe=None, depends_on=None) -> str`. When `actions` is given, it runs them in `segments()` and then calls `settle`.
  - `Workspace.settle(sid, eid) -> dict`
  - `Workspace.reconcile(sid, eid, status, evidence) -> None`
  - `Workspace.run_recipe(recipe: dict) -> None`: `segments()` plus `Live().batch`, extracted from `undo_recorded`.
- Produces, in `session_runner.py`: `SessionRunner(sessions, session, adapters, probes=None)`. `act(..., probe=None, depends_on=None)` uses `Recorder.begin` and `settle` when `probe` is given; otherwise it behaves exactly as today.

**Settle algorithm:**

1. Read up to `attempts` times, `sleep(wait)` between reads, until `changed_keys` is non-empty.
2. If a read raises: record an event `settle_failed` with the error, leave the effect `pending`, and re-raise.
3. If no change is seen: call `mark_unknown(sid, eid, 'No change seen by <source> after <attempts> reads')`.
4. Otherwise, set `role = adapter.role(k, before.get(k), after.get(k))` for each key.
5. Split the keys: `appended` are the `append_only` keys, and `rest` are the others.
6. If `appended` and `rest` are both non-empty, and the parent's kind isn't `message`/`payment`, record a child effect:
   - key `<parent_key>:appended`, kind `adapter.appended_kind()`, status `completed`;
   - detail `"<parent description>: <n> new entries"`;
   - the same probe, `before` limited to its keys, `depends_on=[parent_key]`, inverse `None`;
   - `observe` with only the appended keys.
   The parent's `changed` is then `rest`.
7. Set the parent's inverse to `'restore_conditional'` if `adapter.reversibility(before, after) == 'conditional'` and the inverse was `'restore'`.
8. Call `observe`, then `Sessions.reconcile(sid, eid, 'completed', observed(...))`.

- [ ] **Step 1: Write the failing tests** in `tests/test_recorder.py`

  Setup: use the `Sessions` from Task 1 and `FakeProbe` from Task 2, and pass `sleep=lambda s: None`.

```python
def test_settle_stores_before_after_and_completes_with_service_evidence(self):
    p = FakeProbe(world={'store:cart:item:paper:qty': 10})
    r = Recorder(self.engine, {'store': p}, sleep=lambda s: None)
    eid = r.begin(self.sid, 'qty', 'change', 'Set paper to 100', probe={'source': 'store', 'target': {}})
    p.world['store:cart:item:paper:qty'] = 100
    e = r.settle(self.sid, eid)
    self.assertEqual((e['status'], e['before'], e['after']), ('completed', {'store:cart:item:paper:qty': 10}, {'store:cart:item:paper:qty': 100}))
    self.assertEqual(e['inverse'], 'restore')
    self.assertIn('Confirmed by Northwind Supply', self.engine.state(self.sid)['events'][-1]['detail'])

def test_no_change_after_three_reads_is_unknown(self):
    p = FakeProbe(world={'store:a': 1})
    r = Recorder(self.engine, {'store': p}, sleep=lambda s: None)
    eid = r.begin(self.sid, 'k', 'change', 'x', probe={'source': 'store', 'target': {}})
    self.assertEqual(r.settle(self.sid, eid)['status'], 'unknown')
    self.assertEqual(p.reads, 4)  # 1 before + 3 settle reads

def test_appended_keys_become_an_irreversible_child(self):
    p = FakeProbe(world={'store:cart:address': 'HQ'}, roles={'store:outbox:': 'append_only'})
    r = Recorder(self.engine, {'store': p}, sleep=lambda s: None)
    eid = r.begin(self.sid, 'addr', 'change', 'Address to Warehouse B', probe={'source': 'store', 'target': {}})
    p.world.update({'store:cart:address': 'Warehouse B', 'store:outbox:1': 'Address changed'})
    r.settle(self.sid, eid)
    effects = {e['operation_key']: e for e in self.engine.state(self.sid)['effects']}
    self.assertEqual(effects['addr']['changed'], {'store:cart:address': 'state'})
    child = effects['addr:appended']
    self.assertEqual((child['kind'], child['status'], child['depends_on'], child['inverse']), ('message', 'completed', ['addr'], None))

def test_message_effect_keeps_its_appended_keys(self):
    p = FakeProbe(source='gmail', world={}, roles={'gmail:': 'append_only'})
    r = Recorder(self.engine, {'gmail': p}, sleep=lambda s: None)
    eid = r.begin(self.sid, 'send', 'message', 'Sent 2 follow-ups', probe={'source': 'gmail', 'target': {}})
    p.world['gmail:msg:1:labels'] = ['SENT']
    self.assertEqual(r.settle(self.sid, eid)['status'], 'completed')
    self.assertEqual(len(self.engine.state(self.sid)['effects']), 1)

def test_before_read_failure_dispatches_nothing(self):
    r = Recorder(self.engine, {'store': FakeProbe(fail_reads=1)}, sleep=lambda s: None)
    with self.assertRaises(OSError):
        r.begin(self.sid, 'k', 'change', 'x', probe={'source': 'store', 'target': {}})
    self.assertEqual(self.engine.state(self.sid)['effects'], [])

def test_settle_read_failure_leaves_pending(self):
    p = FakeProbe(world={'store:a': 1})
    r = Recorder(self.engine, {'store': p}, sleep=lambda s: None)
    eid = r.begin(self.sid, 'k', 'change', 'x', probe={'source': 'store', 'target': {}})
    p.fail_reads = 1
    with self.assertRaises(OSError): r.settle(self.sid, eid)
    self.assertEqual(self.engine.state(self.sid)['effects'][0]['status'], 'pending')
    self.assertIn('settle_failed', [e['kind'] for e in self.engine.state(self.sid)['events']])

def test_conditional_reversibility_marks_inverse(self):
    p = FakeProbe(world={'store:a': 1}, conditional=True)
    r = Recorder(self.engine, {'store': p}, sleep=lambda s: None)
    eid = r.begin(self.sid, 'k', 'change', 'x', probe={'source': 'store', 'target': {}})
    p.world['store:a'] = 2
    self.assertEqual(r.settle(self.sid, eid)['inverse'], 'restore_conditional')
```

  Also add to `tests/test_workspace.py`:
  - `test_do_with_probe_and_actions_settles`: patch `workspace.Live`, and pass `probes={'store': p}` where the fake's world changes inside a `batch` side effect.
  - `test_reconcile_completed_rereads_probe`.

- [ ] **Step 2: Run and confirm they fail**

Run: `python -m unittest discover -s tests -p test_recorder.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'recorder'`.

- [ ] **Step 3: Implement `recorder.py`** following the algorithm above. Wire it into `Workspace` and `SessionRunner` to the interfaces above, and take `Workspace.lock` around `do`, `settle` and `reconcile`.

- [ ] **Step 4: Run the full suite and confirm it passes**

Run: `python -m unittest discover -s tests -v`
Expected: all tests pass, including the existing `test_rewind_runs_undo_recipes_and_keeps_the_rest`.

- [ ] **Step 5: Commit**: `git add recorder.py workspace.py session_runner.py tests/test_recorder.py tests/test_workspace.py && git commit -m "feat: record before/after values and settle probed actions"`

---

### Task 4: Classification, dependencies and the undo engine (selective undo and rewind)

**Files:**
- Create: `undo.py`
- Modify: `workspace.py` (new `preview_undo` and `undo`; `rewind` uses the engine; delete `undo_recorded`), `sessions.py` (only if a helper is needed)
- Test: `tests/test_undo.py`; update `tests/test_workspace.py`

**Interfaces:**
- Consumes:
  - Task 1: state with `seq` and decoded columns; `verify`, `mark_undone`, `effects_since`.
  - Task 2: `evidence`, `SOURCE_TIER` and adapters.
  - Task 3: `Workspace.run_recipe`.
- Produces, in `undo.py`:
  - `tier_of(effect) -> str`:
    - `SOURCE_TIER[source]` if `source` is set;
    - else `'manual'` if the status is `completed`/`not_completed`/`undone`;
    - else `'none'`.
  - `classify(effect) -> str`, which returns one of `'reversible' | 'conditional' | 'irreversible' | 'read-only' | 'unresolved'`, checked in this order:
    1. `unresolved` if the status is `pending`/`unknown`;
    2. `irreversible` if the kind is `message`/`payment`;
    3. `read-only` if a probe is set and `changed` is empty;
    4. `reversible` if the inverse is `'restore'` and the tier is `service`;
    5. `conditional` if the inverse is `'restore_conditional'`/`'recipe'`, or the tier is `page` with an inverse;
    6. `irreversible` otherwise.
  - `edges(effects) -> list[tuple[str, str]]`, as `(earlier_id, later_id)`.
    - `not_completed` effects are excluded.
    - B depends on an earlier A (by `seq`) if their `changed` keys with role `state` overlap, or if `B.depends_on` contains `A.operation_key`.
  - `closure(effects, target_id) -> list[dict]`: the target plus its transitive dependents, newest first by `seq`.
  - `Undo(sessions, adapters, run_recipe)`
  - `Undo.preview(sid, eid) -> dict`, with the keys:
    - `session`, `target`;
    - `effects`: each with `id`, `seq`, `detail`, `kind`, `class`, `tier`, `source`, `changed`, `before`, `after`, `current` and `drift`;
    - `order`: ids to undo, newest first;
    - `kept`: irreversible ids;
    - `blocked`, `reasons`, `revision` and `receipt`. The receipt is the sha256 of `sessions.encoded(plan)`, computed without the receipt key.
  - `Undo.run(sid, eid, receipt, acknowledge) -> dict`, returning `{'undone': [ids], 'kept': [ids], 'verifications': [ids], 'stopped': None | {'effect': id, 'reason': 'drift' | 'mismatch' | 'read_failed'}}`.
  - `Undo.run_all(sid, effects) -> dict`: the same walk over every reversible or conditional effect in `effects`. There is no receipt or acknowledge, because rewind already had both.
- Produces, in `workspace.py`:
  - `Workspace.preview_undo(sid, eid) -> dict`
  - `Workspace.undo(sid, eid, receipt, acknowledge) -> dict`. After a run, it checkpoints `"After undoing <detail>"`.
  - `Workspace.rewind(...) -> dict`, which now returns `{'id': branch, 'undo': result}`. It calls `run_all(branch, sessions.effects_since(sid, checkpoint))`. That fixes today's behaviour of undoing effects from before the checkpoint.

**Preview rules:**
- Refuse with `ValueError` in these cases:
  - the target isn't in this session's lineage: `'Action not found in this session'`;
  - its status is `undone`: `'This action is already undone'`;
  - its status is `not_completed`: `'This action never happened'`.
- Blocked when:
  - the target's class is `read-only` or `irreversible`, with the reason "Nothing to undo" or "This action can't be undone";
  - any effect in the set is `unresolved`;
  - any effect has drift. Drift means `current` differs from `after` on `changed` keys whose role is `state`. `current` comes from one `adapter.read(probe['target'])` per effect.
- Irreversible effects in the set go in `kept` and don't block.
- `undone` effects in the set are skipped and don't appear in `order`.

**Walk, for each id in `order`:**
1. Re-read. On drift: `verify(…, 'drift', detail)`, event `undo_drift`, stop.
2. Apply the inverse: `adapter.restore(target, before_subset, current)` for `restore*`, or `run_recipe(json.loads(undo))` for `recipe`.
3. Re-read, then `detail = adapter.matches(before, actual, keys)`, where `keys` are the `changed` keys with role `state` or `derived`.
   - If the read raises: `verify(…, 'not_checked', [])`, event `undo_failed`, stop with `read_failed`.
4. Record the result:
   - Empty `detail` gives `not_checked`.
   - All `ok`: `verify(…, 'match')` and `mark_undone(sid, id, evidence(source, detail))`.
   - Otherwise: `verify(…, 'mismatch')`, event `undo_mismatch`, stop.

**Legacy recipe effects without a probe** keep today's behaviour: they're marked `undone` with the evidence "Ran the recorded undo steps on the computer". They also get a `not_checked` verification with tier `none`. Their status is "undone" and their verification says not checked. This preserves `test_rewind_runs_undo_recipes_and_keeps_the_rest`.

- [ ] **Step 1: Write the failing tests** in `tests/test_undo.py`

  Fixture: a helper `record(key, world_change, kind='change', depends_on=None)` that uses `Recorder` with a shared `FakeProbe(world={'store:cart:item:paper:qty': 10, 'store:cart:address': 'HQ', 'store:cart:shipping': 'Standard', 'store:cart:total': 454.65}, roles={'store:outbox:': 'append_only', 'store:cart:total': 'derived'})`.

```python
def test_derived_keys_do_not_create_edges(self):
    qty = self.record('qty', {'store:cart:item:paper:qty': 100, 'store:cart:total': 2000})
    ship = self.record('ship', {'store:cart:shipping': 'Next-day', 'store:cart:total': 2100})
    self.assertEqual(undo.edges(self.effects()), [])

def test_declared_dependency_and_child_join_the_closure_newest_first(self):
    qty = self.record('qty', {'store:cart:item:paper:qty': 100})
    addr = self.record('addr', {'store:cart:address': 'Warehouse B', 'store:outbox:1': 'Address changed'}, depends_on=['qty'])
    order = [e['operation_key'] for e in undo.closure(self.effects(), qty)]
    self.assertEqual(order, ['addr:appended', 'addr', 'qty'])

def test_store_story_undoes_address_and_qty_keeps_email(self):
    qty = self.record('qty', {'store:cart:item:paper:qty': 100})
    self.record('addr', {'store:cart:address': 'Warehouse B', 'store:outbox:1': 'Address changed'}, depends_on=['qty'])
    plan = self.engine_undo.preview(self.sid, qty)
    self.assertFalse(plan['blocked'])
    self.assertEqual(len(plan['kept']), 1)
    with self.assertRaisesRegex(ValueError, 'acknowledge'):
        self.engine_undo.run(self.sid, qty, plan['receipt'], False)
    result = self.engine_undo.run(self.sid, qty, plan['receipt'], True)
    self.assertEqual(len(result['undone']), 2)
    self.assertEqual(self.probe.world['store:cart:item:paper:qty'], 10)
    self.assertEqual(self.probe.world['store:cart:address'], 'HQ')
    self.assertIn('store:outbox:1', self.probe.world)
    statuses = {e['operation_key']: e['status'] for e in self.effects()}
    self.assertEqual(statuses, {'qty': 'undone', 'addr': 'undone', 'addr:appended': 'completed'})
    self.assertTrue(all(v['tier'] == 'service' and v['result'] == 'match' for v in self.engine.state(self.sid)['verifications']))

def test_drift_blocks_preview_and_stops_run(self):
    qty = self.record('qty', {'store:cart:item:paper:qty': 100})
    self.probe.world['store:cart:item:paper:qty'] = 50
    self.assertTrue(self.engine_undo.preview(self.sid, qty)['blocked'])

def test_mismatch_stops_and_leaves_completed(self):
    qty = self.record('qty', {'store:cart:item:paper:qty': 100})
    self.probe.restore = lambda target, before, current: None  # inverse silently does nothing
    plan = self.engine_undo.preview(self.sid, qty)
    result = self.engine_undo.run(self.sid, qty, plan['receipt'], True)
    self.assertEqual(result['stopped']['reason'], 'mismatch')
    self.assertEqual(self.effects()[0]['status'], 'completed')

def test_read_failure_after_restore_is_not_marked_undone(self):
    qty = self.record('qty', {'store:cart:item:paper:qty': 100})
    plan = self.engine_undo.preview(self.sid, qty)
    original = self.probe.restore
    def restore_then_break(*a):
        original(*a); self.probe.fail_reads = 1
    self.probe.restore = restore_then_break
    result = self.engine_undo.run(self.sid, qty, plan['receipt'], True)
    self.assertEqual(result['stopped']['reason'], 'read_failed')
    self.assertEqual(self.effects()[0]['status'], 'completed')
    self.assertEqual(self.engine.state(self.sid)['verifications'][-1]['result'], 'not_checked')

def test_stale_receipt_is_refused(self):
    qty = self.record('qty', {'store:cart:item:paper:qty': 100})
    plan = self.engine_undo.preview(self.sid, qty)
    self.record('ship', {'store:cart:shipping': 'Next-day'})
    with self.assertRaisesRegex(ValueError, 'changed'):
        self.engine_undo.run(self.sid, qty, plan['receipt'], True)

def test_undo_refuses_undone_and_foreign_effects(self):
    qty = self.record('qty', {'store:cart:item:paper:qty': 100})
    plan = self.engine_undo.preview(self.sid, qty)
    self.engine_undo.run(self.sid, qty, plan['receipt'], True)
    with self.assertRaisesRegex(ValueError, 'already undone'):
        self.engine_undo.preview(self.sid, qty)
    other = self.engine.create('other', {'agent': {'recovery': 'logical', 'state': {}}})
    with self.assertRaises(ValueError):
        self.engine_undo.preview(other, qty)

def test_page_tier_undo_is_labelled_shown_on_the_page(self):
    # A FakeProbe with source 'page' and an undo recipe that changes its world through run_recipe.
    # Assert: the verification tier is 'page', and the event evidence starts with 'Shown on the page'.
    ...
```

  Write the body of the last test the same way as the others; its assertions are in the comment. Update `tests/test_workspace.py` so `ws.rewind(...)['id']` is used wherever the branch id is needed.

- [ ] **Step 2: Run and confirm they fail**

Run: `python -m unittest discover -s tests -p test_undo.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'undo'`.

- [ ] **Step 3: Implement `undo.py`** to the interfaces and rules above, then wire `Workspace.preview_undo`, `undo` and `rewind`. The preview's `revision` is `MAX(seq)` of the lineage's events, as in `Sessions._plan`.

- [ ] **Step 4: Run the full suite and confirm it passes**

Run: `python -m unittest discover -s tests -v`
Expected: all tests pass.

- [ ] **Step 5: Commit**: `git add undo.py workspace.py sessions.py tests/test_undo.py tests/test_workspace.py && git commit -m "feat: dependency-aware selective undo with verification"`

---

### Task 5: HTTP surface and settings

**Files:**
- Modify: `server.py`, `.env.example`
- Test: `tests/test_http.py`

**Interfaces:**
- Consumes: Tasks 3–4, the `Workspace` methods.
- Produces these routes:
  - `POST /api/session/do`: also accepts `probe` and `depends_on`.
  - `POST /api/session/settle` with `{session, effect}`: returns the effect.
  - `POST /api/session/reconcile`: now goes through `Workspace.reconcile`.
  - `POST /api/session/undo/preview` with `{session, effect}`: returns the plan.
  - `POST /api/session/undo` with `{session, effect, receipt, acknowledge}`: returns the run result.
  - `POST /api/session/rewind`: returns `{'id', 'undo'}`.
  - `GET /api/session?id=`: the existing state, plus `dependencies` (`undo.edges`), and `class` and `tier` on each effect.
- Settings: `/api/settings` gains the allowed keys `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REFRESH_TOKEN`, `STORE_URL` and `STORE_ADMIN_TOKEN`.
  - Fix in passing: the `.env` rewrite currently keeps only the allowed keys, which drops `TM_COMPUTER`, `TM_EMAIL` and `TM_SHEET_URL`. Rewrite it so unknown existing lines are preserved.
- `.env.example`: add those five keys, empty, with a one-line comment each.

- [ ] **Step 1: Write the failing tests** in `tests/test_http.py`, patching `server.Workspace`'s probes with a `FakeProbe` registry via `patch('probes.registry', return_value={'store': p})`:
  - `test_session_state_includes_class_tier_and_dependencies`: create a session, record a probed effect through `/api/session/do` with `actions: None`, then `/api/session/settle`. `GET /api/session` returns `effects[0]['class'] == 'reversible'`, `effects[0]['tier'] == 'service'` and `'dependencies' in body`.
  - `test_undo_preview_and_run_round_trip`: `/api/session/undo/preview` then `/api/session/undo` with `acknowledge: True` gives status 200, and `result['undone']` has length 1.
  - `test_settings_keep_unknown_env_lines`: write `.env` with `TM_COMPUTER=x` into a temporary `BASE` (patch `server.BASE`), post the settings, and check that `TM_COMPUTER=x` survives.

- [ ] **Step 2: Run and confirm they fail**

Run: `python -m unittest discover -s tests -p test_http.py -v`
Expected: FAIL with 404 `Not found` on `/api/session/settle`.

- [ ] **Step 3: Implement the routes and settings** to the interfaces above.

- [ ] **Step 4: Run the full suite and confirm it passes**

Run: `python -m unittest discover -s tests -v`
Expected: all tests pass.

- [ ] **Step 5: Commit**: `git add server.py .env.example tests/test_http.py && git commit -m "feat: HTTP routes for settle and selective undo; keep unknown .env lines"`

---

### Task 6: Northwind Supply store app

**Files:**
- Create: `store/__init__.py`, `store/model.py`, `store/app.py`
- Test: `tests/test_store.py`

**Interfaces:**
- Produces, in `store/model.py`:
  - `Store(path)`: JSON-file state. A new file is seeded by `reset()`.
  - Methods: `cart() -> dict`, `set_qty(item_id, qty)`, `set_shipping(method)`, `set_address(name)`, `apply_coupon(code)`, `pay(card) -> dict`, `place_order() -> dict`, `outbox() -> list`, `reset()`.
  - Seed data:
    - items `paper` ("Copy paper, A4, box of 5 reams", qty 10), `toner` (qty 2) and `pens` (qty 5);
    - shipping `Standard` (the alternative is `Next-day`);
    - address `HQ` (the alternative is `Warehouse B`);
    - coupon `OFFICE15` applied (15% off the subtotal).
  - `cart()` includes `subtotal` and `total`, computed and rounded to 2 decimal places.
  - `set_address` appends `{'id': n, 'to': 'procurement@acme.example', 'subject': 'Delivery address changed to <name>'}` to the outbox.
  - `pay('4000000000000002')` returns `{'charged': False, 'code': 'card_declined'}`. That is the published generic decline test number. Any other card returns `{'charged': True}`. Every attempt is appended to `payments`.
  - `place_order()` appends to `orders` and empties the cart.
  - Validation errors raise `ValueError`. They cover an unknown item, `qty` outside 0–1000, an unknown shipping method or address, and an unknown coupon.
- Produces, in `store/app.py`:
  - `make_server(model, token, host='0.0.0.0', port=int(os.environ.get('PORT', 8080))) -> ThreadingHTTPServer`
  - `python -m store.app` reads `STORE_DATA` (default `store-data.json`), `STORE_ADMIN_TOKEN` (required; it refuses to start without one) and `PORT`.
  - **The JSON API**, which requires the header `X-Store-Token: <token>` (otherwise 401). These are the spec section 9 routes:
    - `GET /api/cart`
    - `PATCH /api/cart/items/{id}` with `{qty}`
    - `PUT /api/cart/shipping` with `{method}`
    - `PUT /api/cart/address` with `{name}`
    - `POST /api/cart/coupon` with `{code}`
    - `POST /api/cart/pay` with `{card}`. A declined card returns 402 `{'charged': false, 'code': 'card_declined'}`.
    - `GET /api/outbox`
    - `GET /api/payments`
    - `POST /api/order`
    - `POST /api/reset`
    - Errors return 400 `{'error'}`.
  - **The shopper HTML,** with no token:
    - `GET /` is the cart page, with a quantity form per item, shipping and address selects, a coupon field and a card field. Every form posts to `/shop/<action>` and redirects to `/`.
    - The page uses plain `<form>`s with visible labels, so `ui_tree` and screen clicks find them.
    - Escape every value with `html.escape`.

- [ ] **Step 1: Write the failing tests** in `tests/test_store.py`. Run `make_server(model, 't', '127.0.0.1', 0)` in a thread, and use `http.client`.
  - `test_api_requires_token`: `GET /api/cart` without the header returns 401.
  - `test_address_change_appends_outbox_entry`: `PUT /api/cart/address` with `{'name': 'Warehouse B'}`, then `GET /api/outbox` has length 1 and its subject is `'Delivery address changed to Warehouse B'`.
  - `test_decline_card_is_402_and_not_charged`.
  - `test_qty_out_of_range_is_400`: qty `1001` returns 400.
  - `test_totals_follow_quantity`: set paper qty to 100, and `total` increases.
  - `test_shopper_form_post_redirects_and_escapes`: posting `qty` for `paper` through `/shop/qty` returns 303. The cart page doesn't echo raw `<script>` from an invalid coupon code.

- [ ] **Step 2: Run and confirm they fail**

Run: `python -m unittest discover -s tests -p test_store.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'store'`.

- [ ] **Step 3: Implement the model and the app** to the interfaces above. Write to the JSON file atomically: write a temp file in the same directory, then `os.replace`.

- [ ] **Step 4: Run the full suite and confirm it passes**

Run: `python -m unittest discover -s tests -v`
Expected: all tests pass.

- [ ] **Step 5: Commit**: `git add store tests/test_store.py && git commit -m "feat: Northwind Supply demo store with admin API and shopper pages"`

---

### Task 7: Store probe and the end-to-end store story

**Files:**
- Create: `store_probe.py`
- Modify: `probes.py` (`registry()` adds `store` when `STORE_URL` and `STORE_ADMIN_TOKEN` are set)
- Test: `tests/test_store_probe.py`

**Interfaces:**
- Consumes: Task 6's API, Task 2's `ProbeAdapter`, Tasks 3–4's `Recorder` and `Undo`.
- Produces, in `store_probe.py`:
  - `StoreProbe(base_url, token, request=None)`, with `source = 'store'`.
  - `read({'paths': [...]})` reads `cart` and/or `outbox`. The keys are:
    - `store:cart:item:<id>:qty`, `store:cart:shipping`, `store:cart:address`, `store:cart:coupon`, `store:cart:subtotal`, `store:cart:total`;
    - `store:outbox:<id>`, whose value is the subject.
  - `role(key, before_value, after_value)`:
    - `subtotal` and `total` are `derived`;
    - `store:outbox:*` is `append_only`;
    - everything else is `state`.
  - `appended_kind()` returns `'message'`.
  - `restore` issues one setter call per changed `state` key, using the `before` value. It never touches the outbox.

**Card step decision** (it replaces the spec's "adapter raises `definitely_not_started`"; the outcome is the same): the card attempt is made by the agent in the browser, not by an adapter. The scenario script therefore reconciles that effect as `not_completed`. The evidence is read from `GET /api/payments` (`"Northwind Supply: card declined, nothing charged"`), and `not_completed` effects are already excluded from edges and blocking.

- [ ] **Step 1: Write the failing tests** in `tests/test_store_probe.py`, against an in-process store server from Task 6.
  - `test_keys_and_roles`
  - `test_restore_sets_state_and_leaves_outbox`
  - `test_full_store_story`, which follows spec section 11 through `Recorder` and `Undo`:
    1. qty 10 → 100;
    2. address → Warehouse B, with `depends_on=['qty']`;
    3. shipping → Next-day;
    4. a declined card, reconciled `not_completed`;
    5. a selective undo of qty.

    Assert:
    - the plan's `kept` lists the address-change email;
    - shipping isn't in the closure;
    - after `acknowledge`, the store's API shows paper qty `10` and address `HQ`;
    - the outbox still has 1 entry;
    - both verifications are `match` with tier `service`.

- [ ] **Step 2: Run and confirm they fail**

Run: `python -m unittest discover -s tests -p test_store_probe.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'store_probe'`.

- [ ] **Step 3: Implement `StoreProbe`** and add it to `registry()`.

- [ ] **Step 4: Run the full suite and confirm it passes**

Run: `python -m unittest discover -s tests -v`
Expected: all tests pass.

- [ ] **Step 5: Commit**: `git add store_probe.py probes.py tests/test_store_probe.py && git commit -m "feat: store probe and end-to-end selective undo story"`

---

### Task 8: Google auth and the Gmail probe

**Files:**
- Create: `google_api.py`. Use this name, not `google.py`, which would shadow the `google` namespace package. `scripts/google_auth.py`
- Modify: `probes.py` (`registry()` adds `gmail`, `calendar` and `sheets` when the three `GOOGLE_*` settings are present; `calendar` and `sheets` arrive in Task 9)
- Test: `tests/test_google_api.py`

**Interfaces:**
- Produces, in `google_api.py`:
  - `request_json(method, url, body=None, headers=None) -> tuple[int, dict]`: the default transport, which is injectable.
  - `GoogleAuth(client_id, secret, refresh_token, request=request_json)`:
    - `token() -> str` posts to `https://oauth2.googleapis.com/token` with `grant_type=refresh_token`;
    - it caches the token until 60 s before `expires_in`;
    - a non-200 response raises `ValueError('Google sign-in failed; run scripts/google_auth.py again')`.
  - `GmailProbe(auth, request=request_json)`, with `source = 'gmail'`.
    - `read({'query'})` calls `users/me/messages?q=<query>&maxResults=200`, then for each message `users/me/messages/<id>?format=minimal`. The keys are `gmail:msg:<id>:labels` → sorted `labelIds`.
    - `role(key, before, after)` is `append_only` when `before is None` and `'SENT' in after`; otherwise `state`.
    - `appended_kind()` returns `'message'`.
    - `restore` calls `users/me/messages/<id>/modify` with `addLabelIds = before − current` and `removeLabelIds = current − before`, for each changed key present in both.
  - `SCOPES = ['https://www.googleapis.com/auth/gmail.modify', 'https://www.googleapis.com/auth/calendar.events', 'https://www.googleapis.com/auth/spreadsheets']`
- Produces `scripts/google_auth.py`:
  - It runs a loopback consent flow on `http://127.0.0.1:<free port>` using `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` from `.env`, with `access_type=offline` and `prompt=consent`.
  - It prints the refresh token, telling the user to paste it into `.env`. It never writes it anywhere itself.

- [ ] **Step 1: Write the failing tests** in `tests/test_google_api.py`, using a `FakeGoogle(method, url, body, headers)` callable in the style of `FakeMaritime`.
  - `test_token_is_cached_until_expiry`: two `token()` calls make one POST.
  - `test_bad_refresh_token_names_the_fix`
  - `test_gmail_read_keys_sorted_labels`
  - `test_gmail_restore_readds_inbox`: `before ['INBOX','TM-test']` and `current ['TM-test']` give one modify call with `addLabelIds == ['INBOX']`.
  - `test_new_sent_message_is_append_only`

- [ ] **Step 2: Run and confirm they fail**

Run: `python -m unittest discover -s tests -p test_google_api.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'google_api'`.

- [ ] **Step 3: Implement** to the interfaces above. Send the bearer token on every Gmail call, and URL-encode the `q` parameter with `urllib.parse.quote`.

- [ ] **Step 4: Run the full suite and confirm it passes**

Run: `python -m unittest discover -s tests -v`
Expected: all tests pass.

- [ ] **Step 5: Commit**: `git add google_api.py scripts/google_auth.py probes.py tests/test_google_api.py && git commit -m "feat: Google auth and Gmail probe with label restore"`

---

### Task 9: Calendar and Sheets probes

**Files:**
- Modify: `google_api.py`, `probes.py`
- Test: `tests/test_google_api.py`

**Interfaces:**
- Consumes: Task 8's `GoogleAuth` and `request_json`.
- Produces `CalendarProbe(auth, request=request_json)`, with `source = 'calendar'`.
  - `read({'calendar', 'from', 'to', 'q'})` calls `calendars/<cal>/events?timeMin&timeMax&q&singleEvents=true`. The keys are `calendar:event:<id>` → `{'summary', 'start', 'end'}`. `start` and `end` take `dateTime` or `date`.
  - `restore`:
    - delete keys that are in `current` but not in `before`;
    - `PATCH` changed keys to their `before` values;
    - `POST` (insert) keys that are in `before` but not in `current`.
  - `reversibility(before, after)` is `'conditional'` if any `before` key is missing from `after`, meaning re-insertion would get a new ID.
  - `matches(before, actual, keys)`: a key missing from `actual` is `ok` if an `actual` event that isn't among `before`'s keys has equal `summary`/`start`/`end`. Such detail rows carry `'matched_id'`.
- Produces `SheetsProbe(auth, request=request_json)`, with `source = 'sheets'`.
  - `read({'spreadsheet', 'range'})` calls `values/<range>`. The keys are `sheets:<spreadsheet>!<A1>` per cell. A1 addresses are computed from the range's top-left cell plus row and column offsets.
  - `restore` calls `values/<range>?valueInputOption=RAW` (`PUT`) with the `before` grid rebuilt over the same range.

- [ ] **Step 1: Write the failing tests**
  - `test_calendar_restore_deletes_placed_events`
  - `test_calendar_reinserted_event_matches_by_content`
  - `test_calendar_deleted_event_is_conditional`
  - `test_sheets_keys_use_a1_offsets`: the range `Sheet1!C2:C4` gives the keys `…!C2`, `…!C3` and `…!C4`.
  - `test_sheets_restore_writes_before_grid`

- [ ] **Step 2: Run and confirm they fail.** Expected: `AttributeError: module 'google_api' has no attribute 'CalendarProbe'`.

- [ ] **Step 3: Implement** both probes to the interfaces above, and register them.

- [ ] **Step 4: Run the full suite and confirm it passes**

Run: `python -m unittest discover -s tests -v`
Expected: all tests pass.

- [ ] **Step 5: Commit**: `git add google_api.py probes.py tests/test_google_api.py && git commit -m "feat: Calendar and Sheets probes"`

---

### Task 10: Page probe

**Files:**
- Create: `page_probe.py`, `tests/fixtures_ui_tree.json`
- Modify: `probes.py` (`registry()` always includes `page`)
- Test: `tests/test_page_probe.py`

**Interfaces:**
- Consumes: `Live().action(computer, {'action': 'ui_tree'})` from `live.py`.
- Produces `PageProbe(live=None)`, with `source = 'page'`.
  - `parse(tree, target) -> dict` is a pure function.
  - `read({'computer', 'url', 'match': {'role', 'name_contains'}})` fetches the tree and calls `parse`.
  - **The guard:** if the tree's current URL doesn't start with `target['url']`, raise `ValueError('The computer is not showing <url>')`. Never navigate.
  - Keys are `page:<host><path>#<role>/<name>`, and values are the element's text or state.
  - `restore` returns `None`, because page effects undo only through recipes.
- **Fixture:** capture one real `ui_tree` response from a Maritime computer showing the store's cart page, using `Live().action(cid, {'action': 'ui_tree'})` with `TM_COMPUTER` set, and save it as `tests/fixtures_ui_tree.json`.
  - If no live key is available, build the fixture from Maritime's documented `ui_tree` shape and mark it at the top of the file: `"_source": "hand-built from docs"`.
  - Parsing details are left to the implementer, per the spec's "left to the builder" section.

- [ ] **Step 1: Write the failing tests**
  - `test_parse_finds_matching_rows`: from the fixture, a `match` with role `row` and `name_contains: 'Copy paper'` gives exactly one key whose value contains `10`.
  - `test_wrong_page_is_refused_without_navigation`: the fake `Live` records its calls; the guard raises; and only the `ui_tree` action was sent.
  - `test_restore_returns_none`

- [ ] **Step 2: Run and confirm they fail.** Expected: `ModuleNotFoundError: No module named 'page_probe'`.

- [ ] **Step 3: Implement** `PageProbe` and register it.

- [ ] **Step 4: Run the full suite and confirm it passes**

Run: `python -m unittest discover -s tests -v`
Expected: all tests pass.

- [ ] **Step 5: Commit**: `git add page_probe.py tests/test_page_probe.py tests/fixtures_ui_tree.json probes.py && git commit -m "feat: page probe over Maritime ui_tree, never navigates"`

---

### Task 11: Demo scripts and README

**Files:**
- Modify: `scripts/film.py`, `README.md`
- Create: `scripts/store_demo.py`, `scripts/page_demo.py`

**Interfaces:**
- Consumes: the HTTP routes from Task 5, through `scripts/tm.call`.

**What to change:**
- **`film.py`:**
  - Each `do(...)` call passes a probe:
    - archive: `{'source': 'gmail', 'target': {'query': 'label:TM-test'}}`;
    - follow-ups: `{'source': 'gmail', 'target': {'query': 'in:sent subject:"Time Machine test"'}}`;
    - meetings: `{'source': 'calendar', 'target': {'calendar': 'primary', 'from': '2026-11-16T00:00:00Z', 'to': '2026-11-17T00:00:00Z', 'q': 'TM-test'}}`;
    - rows: `{'source': 'sheets', 'target': {'spreadsheet': <id from TM_SHEET_URL>, 'range': 'Sheet1!C2:C51'}}`.
  - Drop the `undo=` click recipes for the probed changes; restore replaces them.
  - Replace each `reconcile(...)` with a call to `/api/session/settle`.
  - Keep the `unarchive()`/`unplace()` helpers as an unused fallback only if `segments` tests reference them; otherwise delete them.
- **`scripts/store_demo.py`:**
  - Steps `store1`, `store2` and `store3` mirror the `film.py` pattern. Step 1 runs the spec section 11 story on the Maritime computer's browser against `STORE_URL`, using `/shop/*` forms by keyboard and click.
  - Step 3 calls `/api/session/undo/preview` and then `/api/session/undo` with `acknowledge: True`, and prints the verifications.
- **`scripts/page_demo.py`:**
  - On `https://demo.playwright.dev/todomvc/`, add a todo under a page probe matching role `listitem`, with an undo recipe that hovers and clicks the destroy button.
  - Settle, then selectively undo it, and print the `Shown on the page` evidence.
- **`README.md`:**
  - Update the test count and the "How it works" list (probes, tiers, selective undo).
  - Add Google setup: create an OAuth client of type Desktop in Google Cloud for the test account, then run `python scripts/google_auth.py`.
  - Add the store: `STORE_URL`, `STORE_ADMIN_TOKEN` and `python -m store.app`.
  - Replace the limitation about fragile click replay with "page-tier undo still replays clicks; Google and store undo use their APIs".

- [ ] **Step 1: Make the edits** described above.

- [ ] **Step 2: Check that the scripts compile**

Run: `python -m py_compile scripts/film.py scripts/store_demo.py scripts/page_demo.py scripts/google_auth.py`
Expected: no output.

- [ ] **Step 3: Run the full suite**

Run: `python -m unittest discover -s tests -v`
Expected: all tests pass.

- [ ] **Step 4: Commit**: `git add scripts README.md && git commit -m "docs: probe-based demo scripts and setup steps"`

---

### Task 12: Deploy the store and verify live (blocked on the hosting decision)

**Files:**
- Create: whatever the chosen host needs. For Render, that's `render.yaml` with a Python web service running `python -m store.app`, plus env vars `STORE_ADMIN_TOKEN` (generated in Render) and `STORE_DATA=/tmp/store-data.json`.

- [ ] **Step 1: Confirm the host with the user.** Render free tier is the default pick. Don't deploy until they answer.
- [ ] **Step 2: Deploy.** Put `STORE_URL` and `STORE_ADMIN_TOKEN` into the local `.env`.
- [ ] **Step 3: Live checks, by hand.** Record each outcome in the README's "Live behaviour" line:
  - run `scripts/store_demo.py`, steps `store1` to `store3`;
  - run the `inbox`, `cal` and `sheet` steps of `film.py` against the user's test Google account. This needs the user to have run `scripts/google_auth.py`;
  - run `scripts/page_demo.py`.

  Expected: each selective undo prints `match` verifications labelled with the right tier, and the store email is listed as kept.
- [ ] **Step 4: Commit**: `git add render.yaml README.md && git commit -m "chore: deploy config for the demo store; record live verification"`
