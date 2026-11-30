# Recovery runtime v2: universal capture, on-demand recovery, honest outcomes

Status: draft for review · 2026-11-30
Supersedes: `2026-11-30-universal-rewind-design.md` (v1 draft, never built)
Builds on: `2026-11-30-tiered-probes-design.md` (built: `probes.py`, `recorder.py`, `undo.py`, Google, store and page probes)

## Why

Time Machine can record, verify and selectively undo actions, but only for actions someone wired up by hand. Agents run open-ended tasks, so coverage can't depend on per-task scripting. This spec adopts the **Universal Agent Recovery Runtime, System Design v2** as the architecture. It details the first two of its five phases (Foundation and Recovery), delivered through one channel: an **MCP proxy** running locally.

The v2 principles that drive the decisions below:
- universal architecture, not universal recovery guarantees;
- deterministic execution before AI reasoning;
- capture state before it's lost;
- reuse information before asking for more;
- recovery planned on demand;
- uncertainty is stated, never hidden;
- minimal interference with the agent;
- no mandatory test accounts or certification.

## What changed from the v1 draft

| v1 draft | v2 (this spec) |
|---|---|
| Profiles researched ahead of time, proven on test accounts (Proving Ground) | No test accounts. Recovery is planned at rewind time. Patterns come from native code, development, and recoveries a person approved that were then confirmed |
| A probe on every action | Observed State Store first; probe only when needed |
| A verify step after every undo | Deterministic checks where a probe exists; otherwise the state says *Reported successful* |
| Nine free-standing labels | Eight outcome states (section 8), with the source line kept as evidence |
| Agent memory: one sentence | Continuation Manager (section 7) |
| Five entry points at once | MCP proxy first; SDK and hooks in Phase 3 |
| Coverage target: 30 appendix actions | A scenario benchmark (Phase 4, separate spec) |

Kept from v1: one Gate owning every decision; intent written before dispatch; operation keys and duplicate refusal; redaction; fail closed; approval by refuse-then-retry; staging (holding) sends.

## Decisions taken with the user

1. **First channel:** an MCP proxy in front of Maritime's MCP (`https://mcp.maritime.sh/mcp`) and any other MCP server.
2. **Where it runs:** locally, inside the existing server (`127.0.0.1`). Agents hosted on Maritime can't reach it yet; that comes with hosting or a sidecar.
3. **Sends:** held for 20 s by default, so a rewind or cancel can still stop them.
4. **Inferred and AI-proposed recovery steps:** always need a person's approval. Once approved and confirmed restored, a step is saved as a pattern.
5. **Scope:** the full v2 architecture, with Phases 1 and 2 detailed. Phases 3–5 get their own specs.
6. **Approach A:** build inside the existing server, with module boundaries along v2's two planes. The alternatives were a separate proxy process with its own ledger, and building on the official MCP Python SDK; both were rejected.

## Goals

1. Every `tools/call` through `/mcp` is normalized, classified, checked against policy, recorded before it's forwarded, and settled after.
2. Routine calls need no model call, and the Gate adds less than 20 ms at p95.
3. Rewind or undo builds a recovery plan on demand, from the best available source. The plan shows exactly what it will do and what it can't do.
4. Recovery runs through the Gate, so it's recorded and idempotent. It stops on conflicts and reports one of eight outcome states truthfully.
5. The agent is told what was reversed and what wasn't. Its memory is never claimed to be restored.

## Non-goals

- Guaranteed reversal of every external action; reversing completed payments; recalling delivered messages.
- Reconstructing state that was never captured.
- Test accounts, certification, or a background AI monitor.
- Hosting, multi-user sign-in, encryption at rest, and the Maritime-hosted (sidecar) deployment.
- Framework hooks and the SDK (Phase 3); the benchmark suite (Phase 4).
- Dashboard UI. This spec provides the API and data the UI needs.

## Anti-goals (failure even if it works)

- **A *Confirmed restored* state without a stored matching read.** The target rate is zero.
- **An inferred or AI-proposed step running on a real account without approval,** except through a saved pattern that meets section 6's trust rule.
- **An irreversible action happening twice** because of a retry, a rewind or a recovery.
- **A recovery plan containing values that weren't recorded.**
- **AI output or upstream content executing anything,** or being trusted because of what it says.
- **The proxy slowing or breaking routine agent work,** or blocking reads.
- **Secrets in the session database or in saved patterns.**

## Architecture

```
agent (MCP client) ──► /mcp  ─┐
                              ▼
   EXECUTION PLANE   actions → classifier → policy → observed/probe → gate(intent) → upstream MCP
   (no dashboard          ▲                                               │
    imports)              └──────────── settle ◄── response ◄────────────┘
                              │
                     SQLite ledger (session_effects, observed_state, recovery_patterns, …)
                              │
   RECOVERY          planner → preview/receipt → executor (through the gate) → outcome states
                              │
                     continuation summary → agent (next tool result) and /api
   CONTROL PLANE     dashboard, approvals, patterns, connections, metrics (existing server + static/)
```

New modules:
- Execution plane: `actions.py`, `classifier.py`, `policy.py`, `observed.py`, `gate.py`, `mcp_proxy.py`, `mcp_client.py`, `connections.py`, `native_maritime.py`.
- Recovery: `planner.py`, `executor.py`, `patterns.py`, `continuation.py`, `outcomes.py`.

Execution-plane modules may import `sessions`, `recorder`, `probes` and each other. They must not import `server`, `workspace` or `static`. A test checks this, so a later sidecar is a packaging change rather than a redesign.

Existing code is reused as follows:
- probe adapters are the planner's native tier;
- `Recorder.begin`/`settle` capture state for probed actions;
- `undo.edges`/`closure` give dependency ordering;
- `Undo`'s drift check becomes the executor's conflict precondition;
- the receipt hash protects plans.

## Design

### 1. Action format

`actions.normalize(channel, server, tool, args, call_id, session, lineage)` returns:

```
{channel, server, tool, args, args_redacted, args_hash, call_id, session, lineage,
 category, resources, confidence, source_of_class}
```

- **Redaction:** values under keys matching `password|secret|token|key|authorization|card|cvv|iban|ssn` (case-insensitive, at any depth) become `"[redacted]"`. Strings over 16 KB are truncated with the marker `…[truncated N bytes]`.
- **`args_hash`:** `sha256(canonical_json(server, tool, args))` over the **unredacted** arguments. Only the hash is stored.
- **`resources`:** a list of resource identifiers taken from the arguments by the native table or pattern (for example `file:/home/desk/a.txt`, `gmail:msg:<id>`). It's empty when unknown.
- **Ledger:** additive columns on `session_effects`: `category`, `channel`, `server`, `tool`, `args_redacted`, `args_hash`, `resources`, `confidence`, `pattern_id`, `parent`, `hold_until`, `outcome`.
- **`kind`** stays and is derived from `category`, so `undo.classify` and the dashboard keep working:
  - send → `message`;
  - financial → `payment`;
  - everything else that changes state → `change`;
  - unknown → `external`.

New effect statuses:
- `awaiting_approval`, which does not block rewind;
- `held`, which does block rewind until it's released or cancelled.

### 2. Classification

Categories: `read`, `create`, `update`, `delete`, `publish`, `send`, `financial`, `machine`, `composite`, `unknown`.

The classifier uses the first source that answers:
1. **Native table** (`native_maritime.py`, plus the Google and store mappings if they're exposed over MCP later):

   | Maritime tool | Category | Recovery |
   |---|---|---|
   | `read_file`, `get_computer`, `takeover_status`, `request_takeover` | read | none needed |
   | `android` with `ui_tree` or app list | read | none needed |
   | `android`, other actions | unknown | none |
   | `write_file` | update | native (section 3) |
   | `run_shell`, `close_computer` | machine | Unsupported on computers |
   | `computer`, `computer_batch` | unknown | none; the screenshot in the response is kept as `screen` evidence |

2. **Saved pattern** for (server, tool, server version).
3. **Hints:**
   - MCP annotations (`readOnlyHint`, `destructiveHint`, `idempotentHint`, `openWorldHint`);
   - name patterns: `send|email|message|post_message` → send; `delete|remove|trash` → delete; `pay|refund|charge|purchase|transfer` → financial; `publish|share|invite` → publish.

   Hints may only move a category toward **more cautious**, in this order: read < create < update < delete < publish < send < financial; unknown counts as at least as cautious as delete. They never move it the other way.
4. Otherwise **unknown**.

**Strict read.** A call is `read` only when:
- the native table or a saved pattern says so; or
- the server is on the user's **trusted servers** list and declares `readOnlyHint: true`.

Every other read-looking call is treated as **unknown**.

`confidence` is `native`, `pattern`, `hinted` or `unknown`, and is shown in the timeline.

### 3. Observed State Store

A new table:
```
observed_state(scope, resource, key, value, observed_at, version, source, quality, invalidated)
```
- `scope` = server + account (the upstream's user pinning, or `default`).

**Feeds:**
- probe reads;
- settle after-states;
- responses of `read` calls whose native or pattern entry maps response paths to keys. Unmapped responses are not stored.

Values are redacted, and each write is capped at 200 keys and 256 KB, as with probes.

**Quality order:** `service` > `reported` > `page` > `screen`.

**Reuse as before-state.** An observed value may replace a fresh read only when:
1. it was observed through this proxy within `observed_ttl`, default 30 s;
2. it's not `invalidated`;
3. its quality is at least the quality the recovery needs: `service` restores accept `service` or `reported`, and `page`/`screen` values are never reused.

**Otherwise:**
- with a probe, run it; a failed probe read dispatches nothing;
- without a probe, record the best observed value with its age and quality, and cap the step's best possible outcome at *Reported successful*.

**Invalidation:** any non-read effect through the Gate on a resource sets `invalidated` on that resource's rows.

**Maritime `write_file` native recovery:**
- **before:** `read_file` of the same path through Time Machine's own connection. A missing file is stored as `{"file:<path>": null}`, meaning absent.
- **inverse:** `write_file` with the before content, or, when the file was absent, `run_shell rm -- <path>`. This is the one place a shell call is used as an inverse: it's fixed by native code and shell-quoted, and the path must lie under `/data` or `/home/desk`.
- **check:** `read_file` again and compare.
- A file over 256 KB is stored as `"[too large to keep]"`. Its recovery is **Unsupported**, and the preview says so.

### 4. Gate and policy

`gate.begin(action) -> decision` and `gate.settle(effect, response)`, both in-process.

**`begin`:**
1. look up observed or probe before-state (section 3);
2. apply the policy rules below;
3. write the effect: `pending`, `held` or `awaiting_approval`;
4. return `allow`, `stage(until)`, `require_approval(reason)` or `refuse(reason)`.

Reads write no effect; a per-step read counter is kept instead.

**Policy rules, checked in order** (defaults; each is a setting):
1. **Unresolved first.** If a `pending`/`unknown` effect in this lineage shares a resource with the new call → require approval.
2. **Duplicate irreversible.** If an effect in this lineage has the same `args_hash`, and its category is send, financial, publish or unknown → require approval: "This exact action already happened". The agent may pass its own idempotency key in `_meta.tm_key`, which replaces the hash.
3. **Financial** → always require approval. A per-session spend cap (default: none set) **refuses** calls past it even after approval. The amount is read from an `amount` argument when present; without one, the cap can't be checked and the approval prompt says so.
4. **Send** → **stage**:
   - status `held` with `hold_until = now + 20 s`;
   - the proxy waits, then forwards;
   - `POST /api/effect/cancel`, a rewind, or an undo during the window → the call returns an MCP error "Cancelled before release", and the effect becomes `not_completed` with that evidence;
   - on startup, every `held` effect becomes `not_completed`, "Cancelled: Time Machine restarted during hold", and is never released.
5. **Damage limits** per session (defaults: 20 sends, 50 deletes) → require approval once a limit is passed.
6. **Unknown** → allow, with a timeline flag the first time per (lineage, server, tool).
7. **Read** → allow.

**Approval:**
- The call returns immediately as an MCP tool error: "Waiting for approval: <reason>. Retry the same call after approval."
- The effect is `awaiting_approval`.
- `POST /api/effect/approve {session, effect, decision}`:
  - approve → the next call with the same `args_hash` (or `tm_key`) passes once;
  - deny → `not_completed`, with evidence "Denied by the user".

**Fail closed:** if the intent can't be written (database error), non-read calls return "Time Machine unavailable" and nothing is forwarded. Reads pass.

**`settle`:**
- probe present → `Recorder.settle`;
- no probe and a success response → `completed`, outcome evidence *Reported by the tool*;
- `isError: true` → `unknown`;
- timeout or lost connection → stays `pending`.

### 5. MCP proxy and connections

- **`POST /mcp`** implements the server side of MCP streamable HTTP:
  - `initialize`, `tools/list` and `tools/call`; other methods are relayed;
  - responses are JSON. An upstream SSE response is read to its final result and returned as JSON. Mid-call progress notifications are dropped in Phase 1.
- **Upstreams** are listed in the connections file:
  - for each, a name, URL and headers; for Maritime, `Authorization: Bearer <key>`, plus an optional `X-Maritime-User`;
  - one upstream → tool names unchanged; several → `server__tool`.
- **`mcp_client.py`** is a small streamable-HTTP client (JSON and SSE replies, `Mcp-Session-Id`). The proxy uses it to forward. The executor and probes use **separate** sessions on it, never the agent's.
- **Sessions:**
  - each agent `Mcp-Session-Id` maps to one Time Machine session (resource `agent`, recovery `logical`);
  - an optional `X-TM-Lineage` header names a durable lineage;
  - a checkpoint is taken after every non-read call.
- **Access:** loopback only, and the per-run local token is required as today, through the `X-Local-Token` header. The README shows the agent config.
- **Connections file:** `connections.json` beside the database.
  - It's created with owner-only permissions where the OS allows. It is never stored in SQLite.
  - `GET /api/connections` returns names and URLs only.
  - The trusted-servers list and the policy settings live in it too.

### 6. Recovery planner, executor and patterns

**Planner** (`planner.plan(session, checkpoint=None, effects=None) -> plan`):
- **Affected set:** the effects since the checkpoint (or the selected effects), plus their dependents, using `undo.edges` together with overlapping `resources`.
- **Recovery sources, per effect, in order:**
  1. **native**: a probe adapter's `restore`, or a native table inverse;
  2. **pattern**: a saved pattern for (server, tool, server version);
  3. **inferred**: a sibling tool on the same server found by name pairs (`create_X`/`delete_X`, `add_*`/`remove_*`, `*_label` add/remove, `update_X`/`set_X` with before-values), with arguments filled by schema field name from recorded `args`, response values or `before`;
  4. **ai**: the configured model receives the tool list with schemas, the redacted `args`, `before`, `after` and the response, and returns `{steps:[{tool, args_template}], rationale, irreversible_notes}`;
  5. **unsupported**: no source; the step carries a human note.
- **Template grammar** (inferred, AI and patterns):
  - string values may reference `{{args.path}}`, `{{before.key}}`, `{{after.key}}`, `{{response.path}}`, plus the set helpers `{{added}}`/`{{removed}}` (keys or values present after but not before, and the reverse);
  - literals are allowed only for the tool name and for enum values in that tool's input schema;
  - anything else fails validation and the step becomes **unsupported**. This is how "never invent state" is enforced.
- **Plan step fields:**
  - `effect`, `target_resources`, `source` (native/pattern/inferred/ai/unsupported), `call {server, tool, args}`;
  - `required_before`, `preconditions`, `expected_changes`, `order`;
  - `irreversible_notes`, `needs_approval`, `best_outcome`.
- **Approval:**
  - `needs_approval` is true for `inferred` and `ai`;
  - it's also true for a `pattern` that doesn't meet the trust rule below;
  - and for any step whose effect is a conflict risk (no probe and no fresh observed value).
- **Irreversible effects** (send after release, financial, appended entries, `machine` on computers) appear as kept rows with state **Irreversible**, never as steps.
- **Preview:** the plan plus `receipt = sha256(plan, last event seq)`, as today. A stale receipt is refused.
- **AI tier:** OpenRouter as today; the model is a setting. The call runs only when a plan is requested and tiers 1–3 found nothing. Its output is validated by the grammar. If the model can't be reached, the step becomes **unsupported**, with a note saying so.

**Executor** (`executor.run(session, receipt, approvals)`):
- Refuses when the receipt is stale, or when a `needs_approval` step has no approval in `approvals`.
- Walks the steps in order, newest effect first. For each step:
  1. **Precondition:** read the current value (probe, or an upstream read through Time Machine's own session). If it differs from the recorded `after` on the step's keys → **Conflict detected**; stop before calling anything.
  2. **Dispatch through the Gate** as a new effect: channel `recovery`, `parent` = the original effect, operation key `sha256(effect id, step index)`. A rerun after a crash therefore finds the existing intent and doesn't call twice; an existing `pending` recovery intent puts the step at **Uncertain** and stops the walk. A recovery call that classifies as send or financial is refused.
  3. **Check:**
     - with a probe, re-read and compare using `adapter.matches` → **Confirmed restored** if every compared key matches and at least one key was compared, otherwise **Failed**;
     - without a probe, a success response → **Reported successful**; `isError` → **Failed**; a timeout → **Uncertain**.
  4. **Stop on the first non-success.** The remaining steps are listed, and the overall result is **Partially restored** if anything was restored, otherwise the failing step's state.
- The original effect becomes `undone` only on **Confirmed restored** or **Reported successful**. Verifications are written to `session_verifications`, as today.
- Whole-checkpoint rewinds still create a recovered branch (`rewind_and_restore`). Selective undo does not.

**Patterns** (`recovery_patterns(id, version, server, tool, server_version, category, probe, inverse, preconditions, limitations, source, confirmed, failed, created)`):
- `source` is `native` (seeded from code), `dev` (written by hand), or `approved`.
- After an `inferred` or `ai` step that a person approved ends **Confirmed restored**, its template is saved as an `approved` pattern. Only templates are saved, never argument values. A write-time check rejects any literal outside the grammar.
- **Trust rule:** a pattern runs without approval only when all of these hold:
  - it has a probe that confirms results;
  - `server_version` equals the live server's;
  - `failed == 0`.
- Any **Failed** or **Conflict detected** result for a pattern increments `failed`, so the pattern needs approval from then on.
- Patterns are local to this install, with JSON export and import.

### 7. Agent Continuation Manager

- After any recovery run, `continuation.summary(session)` returns:
  - `reversed`, `removed_resources`, `restored_values`;
  - `irreversible`, `unresolved_conflicts`;
  - `remaining_obligations`: the reversed effects' descriptions, which the agent may need to redo or reconsider;
  - `memory_restored: false`.
- **Delivery:**
  1. `GET /api/session/continuation?id=`;
  2. the next `tools/call` result on that agent's MCP session gets one extra leading text content block: `"Time Machine rewound part of this task. <summary>"`. It's delivered once and recorded as an event.
- Receipts always include "Agent memory was not restored". Framework checkpoint restore is a Phase 3 addition.

### 8. Outcome states

`outcomes.py` computes exactly one state per step and per run, from stored data only:

| State | Rule |
|---|---|
| Confirmed restored | a stored verification with `result = match` and at least one compared key, from a `service`-tier or native probe |
| Reported successful | the recovery call succeeded with no comparable read, or the comparison was page-tier only |
| Partially restored | the run restored some steps or keys and not others; or a publish was taken down where "people may have seen it" |
| Conflict detected | the precondition read differed from the recorded `after` |
| Failed | the recovery call errored, or a comparison mismatched |
| Uncertain | a timeout, an unreadable result, or an existing pending recovery intent |
| Irreversible | send after release, financial, appended-only, machine on a computer |
| Unsupported | no recovery source, or the before-state wasn't kept |

- A run's state is the worst of its steps' states, in this order: Failed > Conflict > Uncertain > Partially > Unsupported > Irreversible > Reported > Confirmed. The one exception is a mix of restored and unrestored steps, which is **Partially restored**.
- The existing source lines ("Confirmed by Google Gmail", "Shown on the page", …) remain as each step's evidence line.

### 9. HTTP surface (additions)

All local-only and token-checked, like the existing routes:
- `POST /mcp`;
- `POST /api/effect/approve {session, effect, decision}`;
- `POST /api/effect/cancel {session, effect}`;
- `POST /api/recovery/plan {session, checkpoint? | effects?}` returns `{plan, receipt}`;
- `POST /api/recovery/run {session, receipt, approvals: [step ids]}` returns `{steps:[{state, evidence}], state, continuation}`;
- `GET /api/session/continuation?id=`;
- `GET /api/patterns`, `POST /api/patterns/import`, `GET /api/patterns/export`;
- `GET /api/connections`.

The existing `/api/session/undo*` and `/api/session/rewind` routes keep working and are implemented on top of the planner and executor once 2a lands.

### 10. Security and reliability

- Redaction (section 1); secrets only in `.env` and `connections.json`.
- Upstream content and AI output are data. They're validated by schema and grammar and never executed.
- Recovery runs with the same upstream credentials as configured, never wider. Native inverses are restricted to the paths and tools listed in this spec.
- Interrupted runs: `pending` intents block rewinds, as today. A recovery intent found `pending` is **Uncertain** until reconciled.
- **Known bypass:** an agent that also connects to upstream servers directly isn't seen. The README documents this. Maritime's activity API backstop is a Phase 3 item.
- No exactly-once claims. Duplicates are refused only within a lineage, and only for the categories in rule 2.

## Testing

`unittest`, standard library only. The fake upstream is an in-process HTTP server implementing `initialize`, `tools/list` and `tools/call`, with scripted results (JSON or SSE), errors and delays.

- **actions:** redaction at depth, truncation, a hash that is stable across key order, and a hash computed over the unredacted values.
- **classifier:**
  - the Maritime native table;
  - hints only ever move a category toward more cautious;
  - `readOnlyHint` from an untrusted server is unknown, and from a trusted server is read.
- **gate:**
  - the intent is written before the upstream sees the call (the fake asserts the ledger row exists);
  - fail closed for writes, while reads pass;
  - settle for success, `isError` and timeout;
  - a read writes no effect.
- **policy:**
  - unresolved-first;
  - duplicate irreversible;
  - financial always asks;
  - limits;
  - unknown is allowed and flagged once.
- **approval:**
  - `awaiting_approval` doesn't block rewind;
  - an approved retry passes once and a second retry asks again;
  - deny gives `not_completed`.
- **stage:**
  - forwarded after the window;
  - cancelled during the window → never forwarded;
  - a restart turns `held` into `not_completed`.
- **observed:**
  - reuse within the TTL;
  - a fresh read after invalidation or after the TTL;
  - page and screen values never reused;
  - the outcome cap without a probe.
- **write_file:**
  - existing → restore → Confirmed restored;
  - absent → removed;
  - too large → Unsupported;
  - a path outside the allowed roots is refused.
- **planner:**
  - each source tier;
  - inferred name pairs;
  - an AI step containing an invented literal is rejected;
  - an unreachable model → Unsupported;
  - irreversible rows are kept, not planned;
  - a stale receipt is refused.
- **executor:**
  - conflict stops before any call;
  - partial failure gives Partially restored with the remaining steps listed;
  - an idempotent rerun after a simulated crash;
  - a recovery that classifies as send is refused;
  - an unapproved step is refused.
- **patterns:**
  - saved after an approved confirmed step, with no values;
  - the trust rule;
  - demotion on failure;
  - export and import round-trip.
- **continuation:** the summary fields; delivery exactly once on the next tool result.
- **outcomes:** every row of section 8. In particular, Confirmed restored never appears without a stored match, and page evidence is never Confirmed.
- **boundaries:** execution-plane modules don't import `server`, `workspace` or `static`.
- **latency:** 200 calls through the Gate to the fake upstream with zero upstream delay; Gate overhead under 20 ms at p95. A slower result fails the test with the measured number.
- **regression:** all existing tests unchanged.
- **Live, by hand** (recorded in the README):
  - a Claude Code agent configured with `/mcp` in front of Maritime;
  - one `write_file` undo, one `computer` action kept as unknown, one staged send cancelled;
  - one Google action through a Google MCP server undone with approval.

## Build order

Each step keeps the suite green.

| Step | Delivers |
|---|---|
| 1a | `actions.py`, `classifier.py`, redaction, ledger columns and statuses |
| 1b | `gate.py` and `policy.py`: intent before dispatch, settle, fail closed, approval, staging, limits |
| 1c | `mcp_client.py`, `mcp_proxy.py`, `connections.py`, `native_maritime.py`, `/mcp` |
| 1d | `observed.py`, and the `write_file` native recovery |
| 2a | `planner.py` (native, pattern, inferred), `executor.py`, `outcomes.py`, plan and run routes; the old undo and rewind routes move onto them |
| 2b | `patterns.py` with save, trust and demotion, export and import |
| 2c | the AI tier of the planner |
| 2d | `continuation.py` and its delivery |
| live | the manual checks above |

## Constraints

- Python standard library only for the server; schema changes are additive.
- The hold window must fit the strictest client timeout in use. 20 s fits Claude Code's default and Maritime's 30 s limits.
- Loopback only until hosting exists.

## Left to the builder

- The exact name-pair table for inferred recovery, within section 6's list.
- The AI prompt wording.
- Response-path mappings for native read tools beyond Maritime's.
- How `resources` are taken from Maritime `computer_batch` arguments (they may stay empty).

## Open questions

1. **Google over MCP.** The live check assumes a Google MCP server is available to proxy. If none suits, the Google check runs through the existing probes and `/api/session/do` instead.
2. **Task 12 host** for the demo store (tiered probes). This is independent of this spec, but needed before any live store checks.
