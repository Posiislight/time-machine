# Time Machine: Independent Architecture Audit

Date: 2026-12-02 · Branch: `feature/recovery-runtime-v2` (HEAD `0054166` plus uncommitted UI, forward and refresh work) · Scope: architecture, recovery correctness and generalisability. The implementation was not modified.

## Verdict

**Readiness score: 49 / 100. Verdict: NOT READY.**

The core design is good. It writes the intent before dispatch, fails closed, protects plans with receipts, uses a template grammar that never invents values, never claims agent memory was restored, and has a strict vocabulary of eight outcome states. The 485 unit tests pass. But targeted tests found three P0 defects. Each one either breaks the system's strongest promise or misrepresents what happened during a realistic Maritime session:

1. **The system can report *Confirmed restored* while leaving the wrong content in place** (stale before-state reused from the Observed State Store).
2. **A single unrecoverable step stops the whole rollback.** On Maritime, a `computer` click after a `write_file` means the file is never restored.
3. **The live auto-run path, which is the likely live demo, bypasses the Gate and probes every step against the Northwind cart.** Archiving an email or turning on mail forwarding is recorded as *"Looked at the page / navigated"*, classified read-only, with nothing to undo.

The generalisation claim is the weakest part. The *architecture* is generic: an MCP proxy, categories and templates. But *recovery* of an unfamiliar tool is limited to a `create_X`→`delete_X` sibling inverse that a person must approve and that can only ever be *Reported successful*. Classification of unfamiliar tools rests on substring matching of tool names, which misfires in both directions.

**Path to CONDITIONALLY READY (estimated 68–72):** fix P0-1 and P0-2 (both are small, local changes), restrict auto-run's cart probe to the store host, and keep the demo to the scenarios listed in §9.

---

## 1. Method

- Read every execution-plane and recovery-plane module, against `docs/superpowers/specs/2026-11-30-recovery-runtime-v2-design.md` (the latest architecture decision) and `2026-12-01-ui-design.md`.
- Ran the full suite: `python -m unittest discover -s tests` → **485 tests, OK** (102 s).
- Wrote four probe scripts that drive the real modules: `McpProxy`, `Gate`, `Planner`, `Executor`, `Undo`, `AutoRun`, `ObservedStore` and `FileProbe`. They run against the in-process `FakeMcp` upstream and fakes from `tests/`, with no mocks of the code under test. 17 checks were run; 15 confirmed a defect, and P14 confirmed that the native `write_file` path works (§2). The evidence quoted below is verbatim output. The scripts are summarised in Appendix A.
- Not done: live runs against `mcp.maritime.sh`, Google or a hosted store. No credentials were used.

## 2. End-to-end execution flow (as built)

There are **five** independent ways an action gets recorded and **five** ways it gets reversed. Only one pair follows the v2 design.

```
CAPTURE                                                   RECOVERY
───────                                                   ────────
A. MCP proxy (v2 design)                                   1. Planner → Executor        /api/recovery/*, /api/ui/recovery/start
   agent ─► POST /mcp ─► McpProxy._call                       planner.py:59  executor.py:19
     actions.normalize   actions.py:31                          ├─ native tier → Undo.reverse_one (adapter.restore, NOT via Gate)
     classifier.classify classifier.py:21                       └─ template tier → Gate.begin(channel=recovery) → upstream
     Gate.begin          gate.py:63 → policy.decide             outcomes.run_state → Continuation.publish → next tools/call
       observed/probe before-state, intent row written       2. Workspace.undo / rewind   /api/session/undo|rewind (legacy Undo engine)
     upstream call_tool  mcp_proxy.py:113                      3. demo.Recovery            simulated, demo sessions only
     Gate.settle         gate.py:133 → Recorder.settle         4. Forward (roll forward)   forward.py, service probes only
     checkpoint after each non-read call                       5. Sandbox snapshot rewind  session_runner.rewind_and_restore
B. AutoRun (live Maritime GUI)   autorun.py:132  ── bypasses Gate and policy; hardcoded Northwind cart probe
C. /api/live/action              server.py:183   ── pending effect that is never settled
D. Workspace.do / run / publish  workspace.py    ── recipe or probe, no Gate
E. demo.play                     demo.py:24      ── synthetic rows
```

Traced happy path (probe P14, fake Maritime upstream): `write_file` through `/mcp` → `FileProbe.read` before-state → intent → forward → settle reads after-state → rewind plan `native / Confirmed restored` → `FileProbe.restore` → read back → **Confirmed restored, file contents correct**. The flagship path works when nothing else happens in between.

---

## 3. Findings summary

| ID | Sev | Title | Primary files |
|---|---|---|---|
| P0-1 | P0 | Stale observed before-state produces a false *Confirmed restored* | `gate.py`, `observed.py`, `executor.py`, `undo.py`, `forward.py` |
| P0-2 | P0 | One *Unsupported* step halts the entire rollback | `executor.py`, `planner.py` |
| P0-3 | P0 | AutoRun bypasses the Gate and misattributes every step to the Northwind cart | `autorun.py`, `uiapi.py` |
| P1-1 | P1 | Name-substring classifier: reads held as sends, spending tools unguarded | `classifier.py`, `policy.py` |
| P1-2 | P1 | Exact-duplicate rule on `unknown` stalls computer-use agents | `policy.py`, `native_maritime.py` |
| P1-3 | P1 | Recovery can replay the original action and then mark it *undone* | `planner.py`, `policy.py`, `executor.py`, `templates.py` |
| P1-4 | P1 | Template steps skip the precondition and conflict read the spec requires | `executor.py` |
| P1-5 | P1 | Dependencies between unfamiliar tools are invisible | `planner.py`, `undo.py` |
| P1-6 | P1 | Native restores have no intent row; a retry reports a false *Conflict* | `executor.py`, `undo.py` |
| P1-7 | P1 | Any rejected or errored call blocks rewinds lineage-wide | `gate.py`, `mcp_proxy.py`, `sessions.py` |
| P1-8 | P1 | AutoRun safety stops depend on the model's own description of its step | `autorun.py`, `live.py` |
| P1-9 | P1 | The v2 live path has never run against real Maritime | `README.md`, `native_maritime.py` |
| P1-10 | P1 | Production integration blockers (tenancy, sessions, hosting) | `mcp_proxy.py`, `server.py`, `connections.py` |
| P2-1 | P2 | Redaction over-matches argument names and under-matches secret values | `actions.py`, `templates.py` |
| P2-2 | P2 | The pattern-learning loop never produces automation for unfamiliar tools | `executor.py`, `patterns.py`, `planner.py` |
| P2-3 | P2 | Five parallel recovery engines with different semantics | `workspace.py`, `undo.py`, `demo.py`, `forward.py`, `server.py` |
| P2-4 | P2 | The demo simulator writes synthetic "Confirmed by …" verifications | `demo.py`, `forward.py` |
| P2-5 | P2 | Recorded data and screenshots are sent to a third-party model | `ai_planner.py`, `live.py` |
| P2-6 | P2 | MCP protocol coverage gaps | `mcp_proxy.py`, `mcp_client.py` |
| P2-7 | P2 | Compensation "execute" executes nothing | `compensations.py` |
| P3-* | P3 | Smaller spec deviations and documentation drift | various |

---

## 4. P0 findings

### P0-1: Stale observed before-state produces a false *Confirmed restored*

**Files:** `gate.py:81-88` (`_before`), `observed.py:36-44`, `executor.py:80` → `undo.py:175-221`, `forward.py:176`, `native_maritime.py:67-87`.

**What happens.** For a probed action, `Gate._before` reuses a value from the Observed State Store if it is under 30 s old and not invalidated. A value is invalidated only when a Gate effect lists the *same resource*. Three things change files without doing that:
- (a) `run_shell` and `computer` calls, which have no resources;
- (b) native recovery restores and roll-forwards, which call `adapter.restore` directly and never pass through the Gate;
- (c) anything outside Time Machine.

The next `write_file` then records the wrong before-state. Undo "restores" that wrong value, reads it back, gets a match against the wrong baseline, and reports **Confirmed restored**.

**Evidence (probe 4):**
```
P17a run_shell changes the file between two write_file calls
  recorded before: {'file:/home/desk/report.txt': 'draft'} | true content before this write was: final
  undo result    : Confirmed restored ['Confirmed by the Maritime computer: 1 of 1 values match']
  file now       : draft (should be "final")
P17b a rewind restores v1, then the agent writes v5 within 30 s
  recorded before: {'file:/home/desk/report.txt': 'v2'} | true content before this write was: v1
  undo result    : Confirmed restored ['Confirmed by the Maritime computer: 1 of 1 values match'] | file now: v2
```

This violates the spec's first anti-goal: *"A Confirmed restored state without a stored matching read. The target rate is zero."* The read is stored, but it was checked against a before-state that was never true.

**Recommendation.**
1. For probed writes, always take a fresh before-read. One read per write is cheap compared with a false confirmation. Alternatively, keep a **scope-wide generation counter**: any non-read Gate effect on the server scope (including `machine`/`unknown`), and any restore or roll-forward, bumps it, and an observed value is reusable only while the generation is unchanged.
2. Route native restores through the Gate (see P1-6) so they invalidate like everything else.
3. When the before-state came from the observed store, cap the step's best outcome at *Reported successful*, or re-verify it against a fresh read at undo time.

### P0-2: One *Unsupported* step halts the entire rollback

**Files:** `executor.py:32-46` (`if state not in outcomes.RESTORED: break`), `planner.py:62-72`.

**What happens.** The planner puts every effect without a recovery source into `steps` as `source: unsupported`, rather than into `kept`. The executor walks steps newest first and stops at the first state that isn't *Confirmed* or *Reported*, and *Unsupported* counts as a stop. On Maritime, `computer` and `computer_batch` (GUI actions) are the most common calls, and they are always Unsupported. So any click made after a file write stops that write from being restored.

**Evidence (probes 2 and 3):**
```
P7  plan steps : [('computer', 'unsupported', 'Unsupported'), ('Set qty to 5', 'native', 'Confirmed restored')]
    run state  : Unsupported | steps run: [('computer', 'Unsupported')] | remaining: 1
    store qty after rewind: 5 (was 1 before the task)
P15 (real proxy, fake Maritime) write_file v3, then one computer click, then rewind:
    run : Unsupported [('computer on maritime', 'Unsupported')] remaining 1
    files now : {'/home/desk/notes.txt': 'v3'}
```

**Recommendation.** Treat *Unsupported* (and *Irreversible*) as non-blocking rows: record them, continue the walk, and let `run_state` produce *Partially restored*. Stop only on *Failed*, *Conflict detected* or *Uncertain*. If an unsupported step really must block, that should come from a dependency edge, not from position in the timeline. The UI's partial-recovery screen already exists for this outcome.

### P0-3: AutoRun bypasses the Gate and misattributes every step to the Northwind cart

**Files:** `autorun.py:26, 192-251`, `uiapi.py:67, 93-103, 141-145`, `probes.py:59-72`.

**What happens.**
- When `STORE_URL` and `STORE_ADMIN_TOKEN` are set, `AutoRun._execute` wraps **every** live step in `CART_PROBE`, whatever site is on screen.
- A step that doesn't change the cart is reconciled as *"Northwind Supply: the cart did not change"*. `undo.classify` returns `read-only` and the UI titles it *"Looked at the page / navigated"*.
- No step passes through `Gate` or `policy`: the `category` column is `None`, and there's no hold, no duplicate check and no damage limits.
- The UI spec (§Backend 3) says a suggested action *"the person must approve (existing safety rule: never auto-submit)"*. AutoRun runs steps without per-step approval.

**Evidence (probe 3):**
```
Click the Archive button on the first conversation  status=completed class=read-only  evidence=Northwind Supply: the cart did not change
Toggle auto-forwarding on in the settings page      status=completed class=read-only  evidence=Northwind Supply: the cart did not change
went through the Gate/policy? category column: {None}
```

Without the store adapter configured, every step becomes `external`, completed, with no inverse. That is honest, but it means nothing can be recovered. Either way, live GUI work on any site other than the demo store gets no meaningful recovery and, with the store configured, a misleading record.

**Recommendation.**
1. Attach `CART_PROBE` only when the current URL's host is the store host. Otherwise record the step as `unknown`, with evidence such as *"No probe for this site; outcome not verified"*, so it blocks rewind until a person reviews it, rather than silently passing as read-only.
2. Send AutoRun steps through `Gate.begin`/`settle` (channel `autorun`) so policy and the ledger columns apply.
3. Either restore per-step approval, or record the departure from the UI spec as an explicit design decision and label sessions *Autonomous*.

---

## 5. P1 findings

### P1-1: Name-substring classifier: reads held as sends, spending tools unguarded
**Files:** `classifier.py:7-12, 35-37`, `policy.py:40-58`.

`NAME_HINTS` matches substrings anywhere in the tool name. Evidence (probe 1):
```
list_messages/get_message/read_email/search_emails -> send      archive_message/label_message -> send
transfer_file -> financial    get_payment_status/list_transfers -> financial
place_order/checkout_cart/buy_item/submit_order/book_flight/post_tweet/drop_table/execute_sql -> unknown
```
Through the real proxy, `list_messages` (a read) was held for the full hold window on every call and was refused once the send limit was reached. The probe set `hold_seconds=1` and `max_sends=3`; calls 4 and 5 returned *"Waiting for approval: Send limit of 3 for this session reached"*. With the defaults (20 s, 20 sends), every inbox read costs 20 s and the 21st needs approval. Meanwhile `place_order` charged an order with no approval and no hold (`ledger: unknown completed external`). **"Payments always need approval" holds only if the tool's name contains pay, refund, charge, purchase or transfer.**

**Recommendation.** Tokenise names into verb and noun parts. Treat a leading read verb (`get`, `list`, `search`, `read`, `fetch`, `describe`) as *probably read*: no hold, still recorded. Add `buy`, `order`, `checkout`, `book`, `subscribe` and `invoice` to the financial words. Use `openWorldHint`, which the spec lists but the code ignores. Most importantly for Maritime, add a **per-server classification override table in `connections.json`** so an operator can declare categories for their own tools, rather than relying on heuristics.

### P1-2: Exact-duplicate rule on `unknown` stalls computer-use agents
**Files:** `policy.py:5, 36-39`, `native_maritime.py:85-86`.

`unknown` is in `DUPLICATE_SENSITIVE`, and Maritime's `computer` tool is `unknown`. A second identical call, such as `{"action": "screenshot"}`, `key Return` or `scroll down`, requires approval:
```
P5 call 1: False screenshot taken
   call 2: True Waiting for approval: This exact action already happened Retry the same call after approval.
```
A Claude Code agent driving a Maritime computer through `/mcp` stalls within a few steps.

**Recommendation.** Classify `computer` and `computer_batch` by sub-action in the native table: `screenshot`, `ui_tree` and `cursor_position` → read; navigation keys and scroll → unknown, but not duplicate-sensitive. For the remaining `unknown` duplicates, flag them in the timeline rather than requiring approval, or apply the rule only within a short time window.

### P1-3: Recovery can replay the original action and then mark it *undone*
**Files:** `policy.py:29-30` (the recovery channel is pre-approved, which skips rule 2), `executor.py:118-120, 141-165`, `templates.py`, `planner.py:113-149`.

The template grammar accepts `{{args.*}}` passed back into the *same* tool. An AI proposal (or an imported pattern) can therefore replay the original call. The recovery channel runs with `approved=True`, so the duplicate-irreversible rule doesn't apply. After it runs, the original is marked `undone`, and the continuation tells the agent *"Reversed: post_tweet"*. Evidence (probe 2, AI tier stubbed):
```
P10 step : ai {'server': 'crm', 'tool': 'post_tweet', 'args': {'text': 'Prices cut 50% today!'}}
    run  : Reported successful | upstream calls: [('post_tweet', {'text': 'Prices cut 50% today!'})]
```
Human approval is the only safeguard. The UI shows a plausible step labelled *"proposed by an AI model"*. This violates the anti-goal *"An irreversible action happening twice because of … a recovery"*.

**Recommendation.**
- Reject any template that calls the original tool unless at least one argument references `before.*`.
- Run the duplicate check on the recovery channel against the original effect's `args_hash`.
- For `unknown`-category originals, finish in a distinct state, such as *Compensating action ran (not verified)*, instead of `undone`.

### P1-4: Template steps skip the precondition and conflict read the spec requires
**File:** `executor.py:102-139`.

Spec §6, Executor step 1 says to read the current value and stop on difference before calling anything. `_template` has no precondition read. Only the native tier detects drift. Evidence (probe 2, P9): the inferred `delete_ticket` ran without reading the ticket first (`calls: [('delete_ticket', {'id': 'T-1'})]`, *Reported successful*), even though a colleague's later edit would be destroyed. Approval mitigates this, but the reviewer cannot see the current state.

**Recommendation.** Before dispatch, run the step's `check` read when one exists. With no check available, show *"Current state not read"* in the approval prompt and cap the outcome.

### P1-5: Dependencies between unfamiliar tools are invisible
**Files:** `planner.py:36-57`, `undo.py:47-54`.

Dependency edges come only from probe `changed` keys and from `resources`, and only the native table fills `resources`. IDs returned in a response are never linked to later calls that use them:
```
P8 affected set: ['create_ticket'] (update_ticket depends on T-1 but is not included)
```
The README's promise to undo *"one action plus the later actions that depend on it"* holds only for probed state.

**Recommendation.** When an effect settles, register the identifiers in its response (`id`, `*_id`) as resources (`<server>:<id>`). Treat any later call whose arguments contain one of those values as dependent.

### P1-6: Native restores have no intent row; a retry reports a false *Conflict*
**Files:** `executor.py:79-80`, `undo.py:142-152, 175-221`.

Spec §6 says every step dispatches *through the Gate as a new effect*. Native-tier restores call `adapter.restore` directly. If a restore lands but its read-back fails, the step is *Uncertain*. A retry then sees its own restore as drift and reports **Conflict detected: "Changed since it was recorded"**:
```
P12 first run : Uncertain ['Could not read the result'] | actual qty: 1
    retry     : Conflict detected ['Changed since it was recorded; nothing was touched']
    recovery intents written for the native restore: 0
```
This is the safe direction, but the cause it states is wrong, and it also feeds P0-1(b).

**Recommendation.** Write a `channel=recovery` intent with the op key `sha256(effect, 'recovery')` before `adapter.restore`, and settle it afterwards. On retry, if the current value equals the recorded `before` and an own intent exists, report *Confirmed restored* after a read.

### P1-7: Any rejected or errored call blocks rewinds lineage-wide
**Files:** `mcp_proxy.py:120-122`, `gate.py:141-143, 163-164`, `sessions.py:316-333`.

A JSON-RPC error from upstream (invalid params, unknown tool), which means the call was rejected and did not run, is recorded as `unknown`. `Sessions._plan` then blocks **every** rewind in the lineage until someone reconciles it by hand:
```
P6 agent sees : "Upstream error: Unknown tool update_ticket"  ledger: unknown  rewind preview blocked: True
```
Agents produce validation errors routinely, so in practice rewinds will often be blocked at the moment of a demo.

**Recommendation.** Map JSON-RPC protocol errors (-32600, -32601, -32602) to `not_completed` ("rejected before it ran"). Keep `isError: true` results as `unknown` only for non-read categories. Add a "reconcile all rejected calls" action to the UI.

### P1-8: AutoRun safety stops depend on the model's own description of its step
**Files:** `autorun.py:20-43, 161-165`, `live.py:54`.

Risk detection runs regexes over the **model-written** `explanation` and typed text, not over what is actually on screen. A click described as *"Continue"* on a "Place order" button passes. On-screen prompt injection can shape the explanation. The system prompt also tells the model *"The person reviews every suggestion before execution"*, which is false in auto-run and can make the model less cautious.

**Recommendation.** Fix the prompt text. Before clicking, check the target element's label from `ui_tree` (Android) or OCR of the screenshot region, and require approval for submit-like labels. Pair this with P0-3.

### P1-9: The v2 live path has never run against real Maritime
**Files:** `README.md:124-127, 155-158`, `native_maritime.py:11, 97-107`.

The README states that the proxy with a real agent, the staged-send cancel and recovery through a real Google MCP server have not been run live. The native `write_file` recovery depends on assumptions nobody has verified:
- that `read_file` returns raw file text (no headers or line numbers);
- the `MISSING` wording (*"no such file|ENOENT|…"*);
- the identity arguments (`computer_id`/`user_id`).

If `read_file` decorates its output, every restore writes the decorated text back.

**Recommendation.** Before the demo, run the README's three live checks and capture the raw `read_file` and error responses as test fixtures.

### P1-10: Production integration blockers (tenancy, sessions, hosting)
**Files:** `server.py:49-73`, `mcp_proxy.py:29, 58-69`, `mcp_client.py:42-104`, `connections.py`.

- **One shared upstream MCP session for all agents** (`agent_side` is one `McpClient` per upstream) and one fixed `X-Maritime-User`, so there is no per-tenant isolation. `McpClient` initialisation is not thread-safe.
- **Agent sessions are in memory** (`McpProxy.agents`, `Continuation.pending`). After a restart, agents get "Unknown session", start a fresh lineage (duplicate protection resets unless `X-TM-Lineage` is sent), and continuation notes that haven't been delivered are lost.
- **Loopback only**, so Maritime-hosted agents can't reach the proxy. One SQLite file, unencrypted, holding full file contents in `before`/`after`/`observed_state`. Secrets in plaintext `connections.json`. A process-wide Gate lock. A local token returned by `GET /api/state`.
- **Bypass:** an agent with a direct upstream connection isn't seen (documented).

**Integration difficulty: high.** The recovery engine itself is portable: the plane boundaries are enforced by `test_boundaries`. A Maritime-side deployment would need per-tenant upstream sessions, durable agent-session mapping, a server-side database, secret storage, auth in place of the local token, and ideally Maritime's activity API as a capture backstop (spec Phase 3). Estimate: 4–8 engineer-weeks for a hosted pilot, mostly work outside the recovery engine.

---

## 6. P2 and P3 findings

**P2-1: Redaction over-matches names and under-matches values** (`actions.py:6-20`, `templates.py:69-85`). The `key` and `token` patterns match `keyword`, `issue_key`, `primary_key` and `tokens_used`, and `card` matches `discard_draft` (probe 1). Inverses that need those values become Unsupported (P11: `create_issue(project_key)` → *"redacted or truncated"*), so Jira-style tools can't be recovered. Meanwhile secrets typed into free text (`text`, file `content`) are stored verbatim. *Fix:* match whole key segments (`api_key`, `access_token`, `password`); add value detectors for card numbers and tokens; keep raw arguments needed for inverses in an encrypted side table.

**P2-2: The pattern-learning loop never produces automation for unfamiliar tools** (`executor.py:167-182`, `patterns.py:42-51`, `planner.py:141-148`).
- Patterns are saved after *Reported successful*, although the spec says only after *Confirmed restored* (P9 output).
- Trust requires `confirmed > 0`, which needs a before-state, which unfamiliar tools never have. So learned patterns always need approval.
- `lookup` falls back to any server version when there's no exact match.

The "learns from approved recoveries" story therefore adds labels, not autonomy. *Fix:* align the save rule with the spec, and state the limitation in the UI.

**P2-3: Five parallel recovery engines** (§2). `/api/session/undo|rewind` still run the legacy `Undo`/`Workspace` path. The spec said they would move onto the planner and executor once step 2a landed. The engines differ in when they stop, in outcome vocabulary and in branching. *Fix:* route the legacy routes through `Planner`/`Executor`, and keep `demo.Recovery` and `Forward` behind the same interface.

**P2-4: The demo simulator writes synthetic "Confirmed by …" verifications** (`demo.py:150-170`, `forward.py:198-207`). Demo sessions store `result='match'`, `tier='service'` and evidence *"Confirmed by Northwind Supply: n of n values match"* without any read. The UI shows a "simulated" note, but the stored audit log can't be told apart from real data. *Fix:* use tier `simulated` and evidence prefixed *"Simulated:"*.

**P2-5: Data sent to a third-party model** (`ai_planner.py:38-43`, `live.py:50-56`). The AI tier sends recorded arguments, before/after state and responses to OpenRouter (default model `z-ai/glm-5.3-flash`). Auto-run sends screenshots there too. For Maritime production this needs a data-processing decision. *Fix:* make the AI tier opt-in per server and allow a self-hosted model.

**P2-6: MCP protocol coverage** (`mcp_proxy.py:47-81`). Only `initialize`, `ping`, `tools/list` and `tools/call` are handled. Spec §5 says other methods are relayed, but resources and prompts return *Method not found*. The tool list is cached forever (`listChanged: false`), and progress notifications are dropped. These are acceptable for a demo; MCP clients that rely on resources will break.

**P2-7: Compensation "execute" executes nothing** (`compensations.py:45-48`). It moves the status to `executed` and returns the text, with no call and no evidence link. *Fix:* rename it to *"Marked as done by a person"*, or require evidence at `verify`.

**P3 (minor):**
- The README says 343 tests; there are 485.
- A `write_file` that changes nothing shows as *Unsupported* instead of *Nothing to undo*.
- `MAX_FILE` is 200,000 characters, against the spec's 256 KB.
- `run_shell` is shown as *Irreversible*, where the spec says *Unsupported on computers*.
- The spend cap reads only a top-level numeric `amount`.
- With a live agent, the plan receipt goes stale after every agent call (a checkpoint after each non-read call bumps the revision), so recovery needs a pause first. The UI offers one.
- `/api/live/action` creates `pending` effects that are never settled, so each one blocks rewinds.

---

## 7. Design-decision conformance (v2 spec vs code)

| Spec decision | Status | Note |
|---|---|---|
| Every `/mcp` call normalised, classified, intent before dispatch, settled | ✅ | Verified via proxy; fail-closed tested |
| Gate p95 < 20 ms | ✅ | Latency test passes |
| Hints only move toward more cautious; strict read | ✅ | But substring hints misfire (P1-1) |
| Sends held 20 s, cancel, restart cancels held | ✅ | Name-dependent (P1-1) |
| Financial always needs approval | ⚠️ | Only for matching names (P1-1) |
| Observed reuse: TTL, invalidation, quality | ❌ | Invalidation incomplete → false Confirmed (P0-1) |
| Executor precondition read before every step | ❌ | Native only (P1-4) |
| Every recovery step dispatched through the Gate | ❌ | Native tier bypasses it (P1-6) |
| A recovery call classified as send/financial is refused | ✅ | Name-based; replay of `unknown` not caught (P1-3) |
| Stop on first non-success → *Partially restored* | ⚠️ | Unsupported counted as non-success (P0-2) |
| Patterns saved only after approved + Confirmed | ❌ | Saved after Reported (P2-2) |
| Trust rule (probe check, version, failed==0) | ✅ | Plus `confirmed>0` |
| Continuation once; memory never claimed restored | ✅ | In-memory queue (P1-10) |
| Legacy undo and rewind routes on planner/executor | ❌ | Not migrated (P2-3) |
| Other MCP methods relayed | ❌ | Method not found (P2-6) |
| Execution plane doesn't import dashboard | ✅ | `test_boundaries` |
| UI spec: chat suggestion needs a person's approval | ❌ | AutoRun auto-executes (P0-3) |

## 8. Guarantees vs what the system can deliver

| Claim (README, spec, UI) | Holds? | Where it breaks |
|---|---|---|
| *Confirmed restored* only with a stored matching read | **No** | P0-1 (stale baseline), P2-4 (demo) |
| Never repeat an action that already happened | Partly | Within one lineage, same exact arguments, Gate path only; broken by recovery replay (P1-3), AutoRun (P0-3), restarts (P1-10), changed arguments |
| Refuses to guess | Partly | AutoRun records guesses as read-only (P0-3) |
| Undo one action and its dependents | Probed state only | P1-5 |
| Payments always need approval | Name-dependent | P1-1 |
| Rewinds what can be undone | Partly | P0-2 stops at the first Unsupported step |
| Agent memory never claimed restored | **Yes** | |
| Fail closed when the intent can't be written | **Yes** | |
| Irreversible actions shown, not undone | **Yes** | For classified categories |

## 9. Generalisability assessment

- **Architecture: generic.** Channel-agnostic action format, a category model, a template grammar that can't invent values, and outcome states derived only from stored data. Adding an MCP server needs no code.
- **Classification: weak.** It relies on substring heuristics, and Maritime sends no annotations. Unfamiliar tools are mostly `unknown`, and many reads are treated as `send`.
- **Recovery of unfamiliar tools: narrow.**
  - The native tier covers Maritime `write_file` plus Google, the store and the page probes, which are hand-built and usable only through the legacy and auto-run paths.
  - The pattern tier never becomes trusted (P2-2).
  - The inferred tier covers sibling name pairs, and only `create_X`/`add_X` → `delete_X` with a returned `id` works in practice. `update_X` inference needs `before.<field>` values, which no unfamiliar tool ever records.
  - The AI tier needs OpenRouter and approval, and can propose replays (P1-3).
  - **Result:** for an unfamiliar tool, the best possible outcome is *Reported successful* with approval, or more often *Unsupported*. No unfamiliar action can reach *Confirmed restored*.
- **Environments:** Maritime computers through the MCP proxy (file writes only). GUI work through auto-run is recoverable only on the Northwind store. Sandboxes through snapshots work on the legacy path.

**Safe to demo today:**
1. Recorded demo mode, which is clearly labelled as simulated.
2. Northwind store auto-run that stays on the store site.
3. A `write_file` undo through `/mcp`, with no click and no shell command in between, and nothing else writing to the file. Run it live once beforehand (P1-9).

**Avoid:** live auto-run on Gmail or any other site, claims of "learns any tool", and "never sends twice" stated without the in-lineage, exact-arguments qualifier.

## 10. Readiness score

| Dimension | Weight | Score | Reason |
|---|---|---|---|
| Architecture and plane separation | 15 | 12 | Clean planes, intent-first, receipts, fail-closed |
| Recovery correctness | 25 | 10 | P0-1, P0-2, P1-4, P1-6 |
| Honesty of guarantees and outcome states | 15 | 8 | Good vocabulary, undermined by P0-1, P0-3, P1-3 |
| Generalisability | 20 | 7 | Generic shape, narrow real capability |
| Edge cases (dependencies, partial, external, irreversible) | 10 | 6 | Irreversible and uncertain handled well; dependencies and external changes weak |
| Validation evidence | 5 | 3 | 485 tests; none of the v2 path run live |
| Production integration readiness | 10 | 3 | Local, single-user, in-memory session map |
| **Total** | **100** | **49** | |

**Verdict: NOT READY.** Three P0s remain open. Fixing P0-1 (fresh before-reads, or a scope generation counter), P0-2 (Unsupported doesn't stop the walk) and P0-3 (store-host check, honest "unverified" rows), and running the P1-9 live checks, would move this to **CONDITIONALLY READY** for a demo limited to the scenarios in §9.

---

## Appendix A: Probe scripts

Four standalone scripts imported the repository modules and the `tests/` fakes (`FakeMcp`, `FakeProbe`, `FakeStore`, `FakeLive`) and wrote nothing to the repository:

- **probe 1:** classifier names, redaction, then `McpProxy`+`Gate` with `FakeMcp`. Checks: `list_messages` hold and limit, unguarded `place_order`, duplicate `computer` screenshot, JSON-RPC error blocking rewind.
- **probe 2:** `Planner`+`Executor`+`Undo`+`Patterns`. Checks: Unsupported halts the walk, dependency blindness, no precondition on template steps, AI replay, redacted `*_key` inverse, native retry reporting Conflict.
- **probe 3:** `AutoRun` with `StoreProbe`+`FakeStore` (misattribution), and the full `write_file` loop through the proxy with a fake Maritime (happy path, then with one click).
- **probe 4:** stale observed state after `run_shell`, and after a native rewind, producing a false *Confirmed restored*.

Minimal reproduction of P0-1: route `write_file(P,'draft')`, then `run_shell('echo final > P')`, then `write_file(P,'oops')` through `McpProxy` within 30 s. Then `Planner.plan(effects=[last])` and `Executor.run(...)`. The result is *Confirmed restored*, and the file contains `draft`.
