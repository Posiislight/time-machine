# Universal rewind: recording, undo and fault prevention for any agent action

Status: **superseded** by `2026-11-30-recovery-runtime-v2-design.md` (kept for its research notes) · 2026-11-30
Builds on: `docs/superpowers/specs/2026-11-30-tiered-probes-design.md` (tasks 1–4 built: `probes.py`, `recorder.py`, `undo.py`, ledger columns)

## Why

Time Machine works today only for actions someone has scripted by hand. `scripts/film.py` hard-codes, for each demo:

- the clicks to perform;
- the undo recipe;
- the evidence sentence.

The engine underneath is general: the ledger, record-before-dispatch, blocking on uncertainty, receipts, branches, and now probes, verification and selective undo. But nothing feeds it on its own, and nothing knows how to undo an action no one has written an adapter for.

The goal is a public feature. Any AI agent (a Maritime agent first) should get, for any action, with no per-task scripting:

- a guarantee that the action is recorded and never repeated by accident;
- a rewind that undoes what can be undone and checks the result;
- an honest label on everything else.

Agents take an open-ended variety of tasks, so coverage cannot depend on anyone foreseeing tasks or hand-building apps.

The idea: **tasks are endless, but actions come in six shapes.** The shape decides what a rewind can do. The app only decides how. Time Machine learns the "how" per (app, action) by itself, proves it on test accounts, and shares what it learns with every user.

## Goals

1. **Automatic capture.** Every tool call an agent makes passes through Time Machine before it runs: MCP tools, API calls, shell commands, computer clicks. No per-task script.
2. **Classify every action** into one of six shapes, with a conservative default for anything not understood.
3. **Self-built action profiles.** For an action with no profile, Time Machine researches the app and proposes:
   - how to read the state the action touches (the probe);
   - how to reverse it (the inverse).
4. **Rehearsal before trust.** A proposed profile is proven on a test account before it can undo anything on a real user's account without a person approving.
5. **Fault prevention, not just recovery.**
   - Hold outgoing messages for a short window, so they can still be cancelled.
   - Gate money and unknown risky actions behind approval and limits.
   - Refuse duplicates of irreversible actions.
6. **Honest labels everywhere.** Every action and every undo carries how sure Time Machine is and why.
7. **Coverage target.** The 30 representative actions in the appendix:
   - all 30 recorded;
   - every one marked ✅ undone and verified once its app has a rehearsed profile;
   - every ⚠️ one partly undone with a warning;
   - every ❌ one kept and never repeated.

## Non-goals

- Undoing money movement or unsending messages after release. These are held, gated or kept, never "undone".
- Automatic compensation, such as sending an apology email. A person decides that.
- Understanding arbitrary screens well enough to undo clicks automatically. Clicks are recorded with screenshots and labelled; their undo always needs a person.
- Hosting, multi-user sign-in and billing for the public service. That is a separate project. Constraints it imposes on this design are listed under Constraints.
- UI design. The dashboard consumes the API described here.

## Anti-goals (failure even if it works)

- **An undo labelled verified that wasn't checked against the app.** This is the trust-ending failure. Its target rate is zero.
- **Running a never-rehearsed inverse on a real account without a person approving it.**
- **Any irreversible action happening twice** because of a retry, a rewind or a replayed branch.
- **Research output executing anything.** Web pages and API docs the Researcher reads are untrusted. A proposed profile is data. It can only act after it passes the rehearsal and trust rules.
- **Time Machine making the agent noticeably worse** at its job: slow, flaky, or blocking safe read-only work.
- **Secrets or personal data ending up in the shared profile catalog.**

## What the research established

| Finding | Source | Consequence |
|---|---|---|
| Maritime agents get their model via `OPENAI_BASE_URL` / `OPENAI_API_KEY` env vars. A custom base URL pointing at a user's own proxy is **not documented**. Anthropic clients use their own `ANTHROPIC_API_KEY`. | maritime.sh/docs/llm.md | A model-call proxy can't be the primary channel; at most a best-effort one. |
| Custom framework containers are the user's own image. Any code can run in them, and tools are whatever the image provides. | maritime.sh/docs/frameworks/custom.md | Framework hooks and an SDK inside the container are fully under our control. |
| Maritime is itself an MCP server (`computer`, `computer_batch`, `run_shell`, `read_file`, `write_file`, …). | maritime.sh/docs/computers.md | A Time Machine MCP proxy in front of Maritime's MCP captures every computer action. |
| `ui_tree` is **Android-only**. Linux desktops expose screenshots, not an accessibility tree. | maritime.sh/docs/computers.md | The tiered-probes "page" probe can't read desktops through `ui_tree`; `live.py` allows it. Page tier on desktops becomes screenshot evidence only (see section 9). |
| No user-facing snapshot/restore for Maritime **computers**. Sandboxes do snapshot (`sandboxes.py`). | maritime.sh/docs/computers.md, api.md | Machine-shape undo works on sandboxes only. On computers it is limited to file writes (section 9). |
| No per-tool-call webhook. `GET /api/agents/{id}/activity?type=tool_call` exists, but its fields are undocumented. | maritime.sh/docs/api.md, sdk/webhooks.md | Usable as an after-the-fact backstop to detect missed calls, pending verification of its shape. |
| MCP tools may carry `readOnlyHint`, `destructiveHint`, `idempotentHint` and `openWorldHint`. These are hints, untrusted unless the server is trusted. | MCP spec 2025-06-18, SDK docs | Useful first-guess input to classification, never sufficient alone. |
| Prior art: the GoEx runtime (Berkeley, 2024) pairs actions with LLM-generated undo plus "damage confinement" where undo is impossible. Saga-style compensation is the common baseline. Recent work stresses classifying actions as compensable, partly compensable or non-compensable, and keeping recovery in the harness, not the model. | arXiv 2404.06921; arXiv 2606.12320; arXiv 2611.13254 | Confirms the shape model and the harness-owned ledger. Our additions over prior art are rehearsal before trust and verified undo against stored before-state. |

## Approaches considered

| | Approach | Trade-off |
|---|---|---|
| **A (chosen; my call, the user asked for a full design)** | **One gate, several thin entry points.** A single Gate API (`begin` before a call, `settle` after) owns every decision. Small adapters feed it: framework hooks, a language SDK, an MCP proxy (including in front of Maritime's own MCP), a best-effort model-call proxy, and an after-the-fact activity backstop. | Several adapters to maintain, but each is thin and all share one engine. It works today for any agent whose code or MCP config we can touch, and doesn't depend on undocumented Maritime features. |
| B | **Model-call proxy only.** Sit in front of the model. Every tool call appears in a model response before the framework runs it. | Zero agent code changes, but it depends on an undocumented base-URL override. It misses Anthropic-native clients. It can't hold a call longer than the framework's timeout (custom frameworks must reply to `/chat` within 30 s), and it only sees results on the next model call. |
| C | **Per-app adapters, hand-written** (the tiered-probes path extended). | Strongest evidence per app, but coverage grows only as fast as people write code. That is the exact problem this design exists to remove. |

A keeps C's native adapters as the highest-trust profiles and treats B as one optional entry point.

## Design

### 1. Shapes

Every action is classified into exactly one shape. The shape fixes the best possible rewind outcome.

| Shape | Examples | Best rewind | Class |
|---|---|---|---|
| **create** | schedule a post, create an event, add a CRM contact | delete what was created | reversible |
| **change** | edit a price, move a deal, change a budget, edit a cell | write the before-value back | reversible |
| **delete** | delete a file, remove a contact | restore from trash, or re-create from the saved before-state (new ID → conditional) | reversible / conditional |
| **publish** | post publicly, unshare/share, invite, comment | take it down; people may have seen it | partial |
| **send** | email, DM, newsletter, SMS | cancel only while held (section 6); after release, keep | irreversible after release |
| **money** | pay, refund, buy, ad spend | never automatic; keep, flag, and offer a person the provider's own refund/cancel path | irreversible |
| **machine** | shell command, install, file write on a VM | sandbox: snapshot restore; computer: file-level restore only (section 9) | reversible (sandbox) / conditional / irreversible |
| **read** | list, get, search, screenshot | nothing to undo | read-only |

`read` is a seventh label for calls that change nothing. It never needs undo, but it must be proven, not assumed (section 2).

Composite actions, like "book a meeting" (create + send invite), are recorded as a parent effect plus child effects. This uses the mechanism `recorder.py` already has for appended keys. Each part is undone or kept according to its own shape.

This extends `undo.classify`. It adds the classes `partial` and `held`, and it derives `irreversible` from shape (`send` after release, `money`) instead of from `kind` alone. The existing `kind` values map as: `message` → send, `payment` → money, `booking` → create + send, `change` → change, `external` → unknown.

### 2. Classification, and the conservative default

For each tool call, the Classifier decides shape, target resource and trust. It uses the first source available, in this order:

1. **Native adapter** (hand-written, e.g. the Google probes from tiered-probes): trust `native`.
2. **Rehearsed profile** from the catalog (section 4) for this exact (app, tool, profile version): trust `rehearsed`.
3. **Inferred profile** (proposed by the Researcher, not yet rehearsed): trust `inferred`.
4. **Hints only.** MCP annotations, HTTP method, tool name and description. Trust `hinted`. Used only to pick a *more cautious* shape, never a less cautious one.
5. **Nothing known:** shape `unknown`.

**Conservative default.** `unknown` is treated as **irreversible**. Specifically:

- it's recorded before it runs;
- an exact repeat in the lineage needs approval (section 3);
- rewind keeps it and lists it.

It is **not** held (section 6). Holding is for known sends only. Holding every unknown call would put a delay on every click and every built-in tool (anti-goal).

A call is only treated as `read` when one of these holds:
- a native or rehearsed profile says so; or
- the HTTP method is GET/HEAD and the app is on an allowlist of well-behaved APIs; or
- the MCP server is on a trusted list and declares `readOnlyHint: true`.

A wrong "read" label is the most dangerous classification error, because nothing is recorded for undo. Hence the strict rule.

### 3. Capture: the Gate and its entry points

**The Gate** is one in-process API that every entry point calls. It wraps the existing `Recorder`:

- `gate.begin(session, call) -> decision`, where `call` is `{channel, app, tool, args, call_id, agent}`. It:
  1. classifies the call;
  2. applies policy (section 6);
  3. reads the probe if a profile has one (`Recorder.begin`; a failed before-read for a profiled reversible call dispatches nothing, as today);
  4. writes the pending effect;
  5. returns `allow`, `hold(until)`, `needs_approval(reason)` or `refuse(reason)`.
- `gate.settle(session, effect, result)` runs after the call returns. *(Builder-check addition; my call.)*
  - **With a probe:** it runs `Recorder.settle`, as today.
  - **Without a probe, successful result** (no MCP `isError`, exit code 0, HTTP 2xx): the effect becomes `completed` with tier `reported` and the label "Reported by the tool". This is deliberately weaker than "Verified".
    - It loosens `SessionRunner.act`'s verify-before-complete rule for unprobed calls only.
    - The alternative, leaving every unprobed call `pending`, would block every rewind in Phase 1.
  - **Explicit error result** (`isError`, non-zero exit, HTTP 4xx/5xx): `unknown`. The call may have done part of its work. The dashboard offers a one-click "this didn't happen" reconcile.
  - **Thrown error with an explicit "did not start" signal:** `not_completed`, the same rule as `SessionRunner.act`.
  - **Anything else** (timeout, lost connection): stays `pending`.

**What `needs_approval` does to the waiting call** *(builder-check addition; my call)*:
- The call is **refused immediately**, with a message the agent can read: "Waiting for approval: <reason>. Retry after approval."
- The effect is written with the new status `awaiting_approval`. Nothing happened yet, so it does **not** block rewind and does not trigger policy rule 1.
- `POST /api/effect/approve` ties the decision to the operation key.
  - **Approved:** the agent's retry with the same key passes once.
  - **Denied:** the effect becomes `not_completed` with evidence "Denied by <person>".
- Blocking the call until someone answers was rejected: entry-point timeouts (20–60 s) are too short for a person.

**When the Gate is unreachable** *(my call)*:
- Entry points **fail closed** for every non-read call: refused with "Time Machine unavailable".
- They **fail open** for strict reads (section 2).
- Goal 1 outranks availability. The Gate is local and in-process with the server, so outages should be rare. A circuit message in the timeline records each refusal.

**Sessions, lineages and checkpoints for attached agents** *(my call)*:
- **Session.** A session is one agent run:
  - the Claude Code `session_id` from the hook input;
  - an SDK run ID;
  - an MCP connection, plus an optional `X-TM-Session` header.
  - It is created on first contact with one resource, `agent`, with recovery `logical`.
- **Lineage.** By default, the lineage is the session. An entry point may pass a durable `lineage` (for a Maritime agent: agent ID + conversation ID) so that duplicate detection survives agent restarts.
- **Checkpoints.** A checkpoint is taken automatically after every non-read call.
- **Rewind** for an attached agent means: undo the effects since the checkpoint (`Undo.run_all`), plus a branch in the ledger. It does **not** rewind the agent's own memory or conversation. The receipt says so.

**Operation key.** It's `sha256(lineage, app, tool, canonical_json(args))` plus a per-lineage occurrence counter, which the agent can override with its own idempotency key. A second identical **irreversible** call in the same lineage returns `needs_approval("This exact action already happened")` instead of running. Identical reversible or read calls are allowed.

**Entry points** (each one thin; none makes decisions):

| Entry point | How it attaches | Can hold/block? | Sees result? | Priority |
|---|---|---|---|---|
| **Claude Code hooks** | `PreToolUse` / `PostToolUse` hooks call the Gate over local HTTP | yes, synchronously, within the hook timeout | yes | 1 |
| **SDK** (Python first, TypeScript second) | a `guard(tool_fn)` wrapper or a LangGraph/CrewAI tool middleware | yes | yes | 1 |
| **MCP proxy** | Time Machine serves an MCP endpoint that forwards to one or more real MCP servers, **including `mcp.maritime.sh`**. The agent's MCP config points at it. | yes | yes | 1 |
| **Model-call proxy** | OpenAI-compatible endpoint. It reads `tool_calls` from model responses and can delay a response to hold. | only up to the framework's own timeout | on the next model call | 3 (best effort; only if the base-URL override works on Maritime) |
| **Activity backstop** | polls `GET /api/agents/{id}/activity?type=tool_call` | no | after the fact | 2 (detects bypass) |

The backstop compares Maritime's record of tool calls with the ledger. Any call with no ledger entry becomes an effect with status `unknown` and the event `unrecorded`. It blocks rewind until a person reconciles it. This turns "an agent bypassed Time Machine" from a silent gap into a visible one.

The existing `/api/session/do` path (`Workspace.do`) stays as a manual entry point, and the demo scripts keep working.

### 4. Action profiles and the catalog

An **action profile** is data, not code. It describes one (app, tool) pair:

```json
{
  "id": "gmail.messages.modify@1",
  "app": "gmail", "tool": "messages.modify", "match": {"channel": ["mcp", "sdk"], "tool_name": "gmail_modify_labels"},
  "shape": "change",
  "probe":   {"call": "gmail_get_message", "args": {"id": "{{args.id}}"}, "keys": {"msg:{{args.id}}:labels": "$.labelIds"}},
  "inverse": {"call": "gmail_modify_labels", "args": {"id": "{{args.id}}", "addLabelIds": "{{before_minus_after}}", "removeLabelIds": "{{after_minus_before}}"}},
  "roles": {"msg:*:labels": "state"},
  "reversibility": "reversible",
  "trust": "rehearsed", "rehearsals": 3, "last_rehearsed": "2026-11-30", "production_ok": 41, "production_fail": 0
}
```

- **`probe`** is a read call made through the same app connection the agent uses (section 5), with a mapping from the response to flat keys. That's the format `probes.py` already uses: up to 200 keys and 256 KB.
- **`inverse`** is a call template computed from `before`, `after` and `args`. The template language is deliberately small: field paths, set difference and literal values. It has no loops and no code.
- A **generic `ProfileAdapter`** implements the existing `probes.ProbeAdapter` interface (`read`, `restore`, `role`, `reversibility`, `matches`) by executing a profile. The `Undo` engine needs no changes to use it.
- **Native adapters** (Google, the Northwind store) remain plain `ProbeAdapter` subclasses. They count as trust `native`.

**The catalog** is meant to be shared across all users. *In this work it is a local table* (`profiles`) with a JSON export/import, so profiles can move between installs. A central, shared catalog comes with hosting. "Demote for all users" means for all sessions on this install until then. Profiles contain only tool names, argument templates and response paths. They never contain argument values, account IDs or user data. A check at write time rejects any literal that isn't part of the template grammar.

The catalog is versioned:
- a changed profile gets a new version;
- effects store the profile ID and version they were recorded with;
- undo uses the stored version.

### 5. App connections

Probes and inverses must run **as the same identity the agent acts as**, through the same app. They often run later, from the dashboard, after the agent has disconnected. So Time Machine always uses **its own connection** per app, never the agent's live one. *(Builder-check addition; my call.)*

- A **connection** is either:
  - an MCP server config (command or URL plus its credentials), where Time Machine opens its own MCP client session; or
  - REST credentials for a native adapter.
- Profiles name tools on that connection (`"call": "gmail_get_message"`). REST-described profiles are a later extension; native adapters already cover REST.
- **MCP proxy channel:** the proxied server's config *is* the connection, so the user sets it up once and both the agent and Time Machine use it.
- **SDK and hook channels:** the user connects each app to Time Machine once.
- **Where credentials live:** in a Connections store that is **separate from the session database**.
  - In the local prototype, that's a file next to the database, readable only by the user's OS account. `.env` stays for single keys.
  - Once hosted, it's encrypted per user.
  - This keeps the "no secrets in the session DB" rule.
- If no connection exists for an app, its actions get no probe. They're recorded at trust `hinted`/`unknown` and kept on rewind. The dashboard shows "Connect <app> to make these undoable."

### 6. Policy: preventing faults before they happen

The Gate applies these rules in `begin`, in order. The defaults are listed; each is a per-user setting.

1. **Unresolved first.** If this lineage has a `pending` or `unknown` effect for the *same app and target*, a new write to that target needs approval. Acting on top of an uncertain state is how duplicates and drift begin.
2. **Duplicate irreversible:** `needs_approval` (section 3).
3. **Money:** always `needs_approval`, with a per-session spend cap. A recipient or merchant must be on the user's allowlist or be approved.
4. **Send (known sends only):** **hold window.** Time Machine holds the call for *N* seconds before letting it run, so a rewind or a person can still cancel it.
   - The hold is a wait inside `gate.begin`. The entry point (hook, SDK or MCP proxy) is blocked until the window ends. Time Machine never sends the call out itself.
   - The default *N* is 20 s. That fits inside Claude Code's default hook timeout and Maritime's 30 s `/chat` limit.
   - Users can raise it for channels that allow longer.
   - While held, the effect has status `held`.
   - A rewind or undo during the window cancels it: `begin` returns `refuse`, the status becomes `not_completed`, and the evidence is "Cancelled before release".
   - **If Time Machine restarts during a hold,** the waiting entry point loses its connection and fails closed (section 3). The call is never released. On startup, any `held` effect becomes `not_completed` with evidence "Cancelled: Time Machine restarted during hold".
   - Where the app itself offers delayed send or scheduling, a profile may use that instead, so the window can be minutes long.
5. **Unknown shape:** `allow`, not held, flagged in the timeline the first time it's seen in the lineage. Blocking or delaying every new tool would make agents useless (anti-goal). The conservative default already keeps rewind safe.
6. **Read:** always `allow`, with no effect written. A count of read calls is kept per step for the timeline.

**Damage limits** apply per session: max sends, max spend, max deletes. Hitting a limit turns further calls of that shape into `needs_approval`.

### 7. The Researcher: proposing profiles

When a non-read call has no rehearsed or native profile, the Researcher is queued for that (app, tool). It runs in the background and never blocks the agent's call.

**Inputs:**
- the tool's name, description and input schema;
- its MCP annotations;
- the app's other tools on the same server (the candidates for probe and inverse);
- the app's public API docs (fetched).

**Output:** a profile in the section 4 format, plus a short rationale. It's validated against the schema and the template grammar.

**Rules:**
- Researcher output is data. It runs nothing.
- Fetched docs are untrusted. A profile is never trusted because of what a page says, only because of rehearsal.
- The proposed probe must itself be a `read` by the strict rule of section 2, or rehearsal must prove it changes nothing.
- When there's no plausible inverse, the profile says so: shape `publish`/`send`/`money`, or `irreversible`. That's a valid, useful result.
- The new profile is stored with trust `inferred`.

**What `inferred` allows on a real account:**
- recording before/after with its probe, labelled "Suggested check";
- an undo **only with a person's approval of that specific undo**, after seeing the exact inverse call and the before/after values.

It never runs unattended.

The model provider is configurable. The existing code calls OpenRouter; use the most capable available model, since the volume is low (once per new tool, not per call).

### 8. Rehearsal: proving a profile on test accounts

**The Proving Ground** holds test accounts or tenants per app, plus Maritime sandboxes for machine-shape actions.

Rehearsal of a profile:
1. Generate synthetic arguments from the tool schema. Fixtures are created in the test account as needed: a test email to archive, a test product to re-price.
2. Probe → action → probe. Check that the changed keys are the ones the profile predicts. This confirms the probe sees the action.
3. Inverse → probe. Compare with the before-state on all changed keys, using the same `matches` logic as `undo.py`.
4. Run the inverse a second time and confirm nothing changes. Compensations must be safe to retry.
5. Repeat with three different argument sets.

**Pass** promotes the profile to `rehearsed` and stores the evidence: a run log of keys and values from the test account only.

**Fail** keeps it at `inferred` with the failure reason, and the Researcher may propose a revision (at most 3 attempts).

**Re-rehearsal:**
- every 30 days;
- whenever an app's tool schema changes;
- immediately after any production mismatch.

**Production feedback:** each real undo writes a verification record, as today. A `mismatch` on a rehearsed profile demotes it to `inferred` for all users at once (a circuit breaker) and queues a re-rehearsal.

**Apps with no test account** (banks, internal tools) can't be rehearsed. Their profiles stay `inferred`, and undo always needs approval. The catalog marks these so the UI can say why.

### 9. Machine actions and the screen

- **Sandboxes:** unchanged. A snapshot is taken per step; rewind starts a new sandbox (`sandboxes.py`, `rewind_and_restore`).
- **Maritime computers:**
  - **`write_file`** has a native profile: probe = `read_file` of the same path (size-capped), inverse = `write_file` of the before content, or delete if the file didn't exist. Reversible.
  - **`run_shell`** has shape `machine`, class `irreversible` on computers, unless the command matches a rehearsed profile.
  - **`computer` (clicks, typing):**
    - shape `unknown`;
    - a screenshot is stored before and after as evidence, with tier `screen`, labelled "Shown on screen";
    - never auto-undone;
    - a person can attach a recipe and approve it, the existing path.
  - The tiered-probes page probe via `ui_tree` is **not** available on desktops (Android only). *Re-scope of tiered-probes task 10 (my call):*
    - keep the `page` probe for **Android** computers only;
    - for desktops, add a `screen` tier: before/after screenshots stored as evidence, labelled "Shown on screen";
    - the screen tier is never comparable and never undoable;
    - the demo's "any other site" scenario becomes a desktop run recorded with screen evidence.
- When an agent clicks through a web app that has an API profile, Time Machine can't link the click to the API. The guidance to agent builders: give agents the app's MCP/API tools; clicks are the low-trust fallback.

### 10. Labels

Every effect and every undo shows exactly one label. Labels are computed from stored data and never written as free text.

| Label | When |
|---|---|
| **Verified by <app>** | undone with a native or rehearsed profile, and the post-undo read matched `before` |
| **Suggested undo, approved by <person>** | an inferred profile, a person approved it, and the post-undo read matched |
| **Partly undone** | publish shape taken down; "people may have seen it" |
| **Cancelled before release** | held send or unknown, cancelled in the window |
| **Kept: can't be undone** | send after release, money, irreversible, unknown |
| **Shown on screen** | screenshot evidence only |
| **Reported by the tool** | no probe; the tool returned success (section 3) |
| **Waiting for approval** | `awaiting_approval` |
| **Not checked** | no probe, or zero keys compared |

### 11. Ledger changes

These are additive columns on `session_effects`, following the existing pattern:

- `shape`, `channel`, `app`, `tool`;
- `profile_id`, `profile_version`, `trust`;
- `args_hash`, `args_redacted` (JSON);
- `hold_until`.

New statuses:
- `held`;
- `awaiting_approval`, which doesn't block rewind;
- a cancellation is recorded as `not_completed` with evidence.

New tier: `reported`. New source tier: `screen`.

**Redaction:** before storing args or results, values under keys matching `password|secret|token|key|authorization|card|cvv|iban|ssn` are replaced with `"[redacted]"`. Bodies over 16 KB are truncated with a marker. Probes keep their existing caps.

New tables:
- `profiles(id, version, app, tool, body, trust, created, evidence)`;
- `rehearsals(id, profile, version, result, detail, created)`;
- `connections(app, kind, created)` (secrets live elsewhere).

### 12. HTTP surface (additions)

- `POST /api/gate/begin`, `POST /api/gate/settle`: for hook and SDK adapters. Local-only, with the per-run token, as today.
- `GET /api/profiles?app=` and `GET /api/profiles/{id}`.
- `POST /api/profiles/{id}/rehearse`.
- `POST /api/effect/approve` with `{session, effect, decision}`: for `needs_approval` and for approving an inferred undo.
- `POST /api/effect/cancel`: cancels a held effect.
- MCP endpoint `/mcp`: the MCP proxy.

### 13. Build phases

Each phase ships on its own and keeps the full test suite green.

| Phase | Delivers | Coverage of the 30 |
|---|---|---|
| 0 | Finish tiered-probes tasks 5–9 and 11. Re-scope task 10 (page probe) per section 9. | 3 apps verified, by hand |
| 1 | Gate + Claude Code hooks + Python SDK + MCP proxy (with Maritime MCP) + conservative classifier + operation keys + redaction + activity backstop | **all 30 recorded**; irreversible ones never repeated |
| 2 | Policy: hold window, money gate, damage limits, approval endpoint | sends cancellable in window; money gated |
| 3 | Profile format + `ProfileAdapter` + catalog + `write_file` native profile. Hand-write profiles for 3 apps from the appendix to prove the format (suggested: HubSpot, GitHub, Shopify). | ~12 rows verified |
| 4 | Researcher + inferred tier + approved-undo path | most ✅ rows undoable with approval |
| 5 | Proving Ground + rehearsal + promotion/demotion + re-rehearsal | ✅ rows verified automatically as apps get test accounts |
| 6 | Model-call proxy, only if Maritime confirms the base-URL override | adds agents we can't modify |

### 14. Testing

- Use `unittest`, matching the existing tests, with fakes injected as `Sandboxes(request=…)` does.
- **Gate:**
  - an unknown call is recorded before dispatch;
  - a duplicate irreversible call needs approval;
  - a read on an untrusted server is not treated as read.
- **Hold:**
  - a rewind during the window cancels, and `begin` refuses;
  - after the window, `begin` allows exactly once;
  - a restart during a hold leaves the effect `not_completed` and never allows the call.
- **Approval:**
  - a refused call is written as `awaiting_approval` and doesn't block rewind;
  - an approved retry with the same key passes once;
  - a denied one becomes `not_completed`.
- **Settle without a probe:**
  - success → `completed`/`reported`;
  - `isError` → `unknown`.
- **Gate down:** non-read calls are refused; reads pass.
- **Classifier:** hints can make a shape more cautious and never less cautious.
- **ProfileAdapter:** template rendering, the set-difference inverse, and rejection of literals in the catalog.
- **Rehearsal:**
  - a profile whose probe doesn't see the action fails;
  - a non-idempotent inverse fails;
  - a production mismatch demotes the profile for all users.
- **Labels:** "Verified" never appears without a stored `match` verification from a native or rehearsed profile.
- **Backstop:** an unrecorded call blocks rewind.
- **Regression:** all existing tests, unchanged.
- **Live checks by hand,** recorded in the README:
  - a Claude Code agent and an SDK agent each run one appendix row per shape against real test accounts;
  - one Maritime agent goes through the MCP proxy.

## Constraints

- Python standard library only for the server, matching the existing code. The TypeScript SDK and the Claude Code hook script are separate small packages.
- Schema changes are additive.
- Secrets never go in the session database or the catalog.
- The hold window must fit the strictest timeout of the entry point in use.
- **For public hosting (separate project):** per-user encrypted connections; a catalog shared read-only with users and writable only by the Researcher/Proving Ground service; test accounts owned by the operator, not by users.

## Left to the builder

- The exact template grammar for profile inverses, within the "paths, set difference, literals; no code" rule.
- Hook script language, and SDK packaging and naming.
- How synthetic arguments and fixtures are generated per app in rehearsal.
- The Researcher's prompt wording.
- Exact keys for the backstop once the activity event shape is known.

## Open questions (for the user)

0. **Agents running in Maritime's cloud.** The server accepts only local connections (127.0.0.1, per-run token). So as written, Phase 1 covers:
   - agents running on the user's own machine, such as Claude Code;
   - those agents driving Maritime computers through Time Machine's MCP proxy in front of `mcp.maritime.sh`.

   Agents hosted *on* Maritime (the "chat using APIs and MCPs" case) can't reach a local Gate. Covering them means pulling an authenticated, reachable Gate into this work. That's the first piece of the hosting project. The alternative is running a Gate inside the agent's container with its ledger synced back.

1. **Default hold window for sends.** My call is 20 s on by default. It delays every outgoing message by that much. Is that acceptable for the public default, or should holding be opt-in?
2. **Who runs the Proving Ground.** My call: the operator (you) owns the test accounts and the shared catalog, and every user benefits from every rehearsal. The alternative, users bringing their own test accounts, is slower to grow but keeps everything inside each user's tenancy.
3. **Approval of inferred undos.** My call is a person approves each one (section 7), per your concern about experimenting on real accounts. Confirm.
4. **Test accounts.** Phase 3's live check and all of Phase 5 need test accounts for the first apps (suggested: HubSpot, GitHub, Shopify). Do these exist, or should other apps be picked?

## Calls made after the builder check

These are my calls; check them while reading:
- unprobed success → `completed` with the "Reported by the tool" label (section 3);
- approval refuses now and lets the retry through (section 3);
- entry points fail closed when the Gate is down (section 3);
- a session is one agent run, with an optional durable lineage, and rewind doesn't touch agent memory (section 3);
- only known sends are held, and a restart cancels the hold (section 6);
- Time Machine uses its own connection per app (section 5);
- the catalog is local for now (section 4);
- page probes are Android-only, with a new screen tier for desktops (section 9).

## Appendix: the 30 representative actions

| # | Action | Shape | Target outcome |
|---|---|---|---|
| 1 | Schedule social posts | create | ✅ delete scheduled posts |
| 2 | Publish a post on LinkedIn/X | publish | ⚠️ take down |
| 3 | Launch an ad campaign | create + money | ✅ pause; ❌ spend kept |
| 4 | Change an ad budget | change | ✅ |
| 5 | Upload an audience list | create | ✅ |
| 6 | Send a newsletter | send | held, then ❌ |
| 7 | Publish a blog post | publish | ⚠️ unpublish |
| 8 | Edit landing-page text | change | ✅ |
| 9 | Reply to comments/reviews | publish | ⚠️ delete reply |
| 10 | Create designs | create | ✅ |
| 11 | Add/update CRM contacts | create / change | ✅ |
| 12 | Move deals between stages | change | ✅ |
| 13 | Send outreach emails/DMs | send | held, then ❌ |
| 14 | Book meetings | create + send | ✅ event; ⚠️ invite seen |
| 15 | Issue a refund or discount | money | gated, ❌ |
| 16 | Change product prices | change | ✅ |
| 17 | Edit stock levels | change | ✅ |
| 18 | Place a supplier order | money | gated; ⚠️ cancel if provider allows |
| 19 | Pay an invoice | money | gated, ❌ |
| 20 | Buy a domain/subscription | money | gated, ❌ |
| 21 | Edit a doc or spreadsheet | change | ✅ |
| 22 | Delete or move files | delete / change | ✅ |
| 23 | Share a file | publish | ✅ unshare; ⚠️ notified |
| 24 | Import data into a database | create / change | ✅ |
| 25 | Run commands/install on a machine | machine | ✅ sandbox; ❌ computer |
| 26 | Push code / merge a PR | change | ✅ revert |
| 27 | Deploy a website | change | ✅ roll back |
| 28 | Change DNS/settings | change | ✅ |
| 29 | Invite/remove team members | change + send | ✅; ⚠️ email sent |
| 30 | Create tasks/tickets | create | ✅ |

## Sources

- Maritime docs: maritime.sh/docs/llm.md, /frameworks/custom.md, /computers.md, /api.md, /sdk/webhooks.md, /networks.md (read 2026-11-30)
- GoEx: arxiv.org/abs/2404.06921
- Runtime governance reference architecture: arxiv.org/pdf/2606.12320
- Long-horizon agent dependability study: arxiv.org/pdf/2611.13254
- MCP tool annotations: MCP specification 2025-06-18 (tools); SDK references
