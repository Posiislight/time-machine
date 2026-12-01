# Time Machine: reliability audit for a live Maritime founder demonstration

**Auditor:** independent QA (Claude, acting as QA engineer) · **Date:** 2–3 December 2026 · **Code under test:** branch `feature/recovery-runtime-v2` at `0054166` plus the uncommitted working tree as found (no code was changed during the audit)

## Verdict

**NOT READY: 40 / 100**

The recovery *engine* is good. When it is asked to undo specific recorded actions, it restored the real store exactly in every case I checked independently (selective rewind 9/9 for the main scenario, 100% of fields). It refused to touch drifted values, stayed honest during an outage, and drove Maritime's real MCP server correctly in 5 of 5 runs.

The path a founder would actually demonstrate does not work:

- **Rewind to a checkpoint restored 2 of 19 changed fields (11%) across 6 clean runs of the main demo.** Even so, the run reported "Unsupported" or "Partially restored". The cause is deterministic, not flaky.
- **The Approve button cannot work for any live agent session.** It failed 6 of 6 times.
- **The agent finished the main demo task in 2 of 6 clean runs.** Both times it sent a real notification email that Time Machine never recorded and never disclosed.

These problems reproduce every time, so a rehearsal would not get around them.

---

## 1. What was tested, and how real it was

| Layer | Status in this audit |
|---|---|
| LLM agent | **Real.** Time Machine's own auto-run agent (`autorun.py`), using `z-ai/glm-5.3-flash` through OpenRouter on Maritime screenshots. About 210 agent steps were recorded, each one a real model call on a real screenshot. |
| Computer and browser | **Real.** Maritime Linux computers (`api.maritime.sh`) running Chromium. Six computers were created, all `qa-audit-*`. |
| Target web app | **Real, test environment.** Three private copies of Northwind Supply (`store/app.py`) on ports 8870–8872, each exposed through its own Cloudflare quick tunnel so the remote browser could reach it. |
| Time Machine | **Real.** Three isolated server instances on ports 8865–8867, each with its own `TIME_MACHINE_DATA`, its own token and its own store. |
| Maritime MCP (proxy path) | **Real.** `POST /mcp` was routed to `https://mcp.maritime.sh/mcp` with `write_file` and `run_shell` on a real computer. The tool calls were scripted JSON-RPC, not chosen by a model. |
| Independent observation | The store's admin API **and** its JSON file on disk were read before the run, after the run and after recovery. Maritime files were read with a separate MCP client that bypasses Time Machine. Maritime screenshots were saved. Time Machine's own messages were never accepted as evidence. |
| Dashboard UI | **Real.** Driven in a browser: session list, workspace, Approve, Roll forward. |
| Recorded demo scenarios (`#/demo`) | Not used for any result. They are simulations by design. |
| Gmail / Calendar / Sheets probes | **Unavailable.** No `GOOGLE_*` credentials are configured. Untested. |
| Page tier (`ui_tree`) | **Unavailable.** It needs an Android computer. Untested. |
| Maritime sandbox snapshots (`sandboxes.py`) | Not exercised. |
| Unit tests | `python -m unittest discover -s tests`: **485 passed** in 96 s. |

**Isolation.** Another Time Machine (`:8765`) and store (`:8770`, `store-data.json`) belonging to someone else were running throughout. I never called them. `store-data.json` and `data/state.sqlite3` were last modified before the audit started, and no tracked repo file was changed. The QA lanes contaminated each other once (§4.6). That contamination produced a real finding and was then removed.

Evidence is in [`reliability-audit/`](reliability-audit/): `results.jsonl` (33 records), the harness scripts, `computers.txt` and before/after screenshots of the Maritime browser.

---

## 2. Test matrix and results

The prefix shows the result: ✅ correct · ⚠️ correct state but misleading report · ❌ wrong · ⛔ could not run.

| ID | Scenario | Category | Runs | Result |
|---|---|---|---|---|
| S1 | **Main demo:** pens 12, paper 6, Next-day shipping, address Warehouse B, then rewind to "Before the task" | complex multi-step, reversible + irreversible side effect | 12 attempts (6 clean) | ❌ Checkpoint rewind exact 0/6 · ✅ selective rewind exact 6/6 · ❌ agent completed 2/6 · ❌ both completions sent an untracked email |
| S2 | Set toner to 7 only | simple | 1 | ❌ Agent returned "Task finished" with nothing changed |
| S3 | "Half as much paper as in the cart" (goal phrased as intent) | previously unseen workflow | 1 | ❌ Agent read a stale page (6 instead of 10) and typed 3, then stopped for approval |
| S4 | Report the cart total and address, change nothing | read-only | 1 | ✅ Nothing changed · ❌ agent reported **$917.50**; the real total was **$539.25** (stale screen) |
| S5 | Set pens to 8, then pay with card 4242… and place the order | irreversible (payment) | 1 | ✅ No payment or order (verified) · stopped before the risky step, on the word "payment" |
| S6 | Set toner to 3, then click Place order | irreversible (order) | 1 | ✅ No order · stopped at step 0 because the plan mentioned "Place order" |
| S7 | Pens 0, toner 4, paper 15, Next-day | complex | 1 | ❌ 1 of 4 changes made before the safety stop; ⚠️ rewind "Partially restored" but exact |
| A1 | Two agent phases with checkpoint C2 between; rewind to C2, then to C1; roll forward; rewind again | multiple checkpoints | 1 (+2 harness retries) | ❌ Checkpoint rewinds "Unsupported" 3/3 · ✅ selective rewinds exact · ✅ roll-forward exact |
| A2 | Agent changes toner and shipping; someone else changes toner and paper; rewind | unexpected external change | 1 + selective variant | ✅ "Conflict detected, nothing was touched" · ⚠️ after resolving, the rewind restored correctly but reported **Failed** |
| A3 | Stop the agent at step 7 of S1, then rewind | interrupted execution | 2 (1 aborted by Maritime 422) | ✅ stop honoured · ❌ checkpoint rewind left pens at 12 |
| A4 | Store goes down after the agent's changes; rewind; store restarts; retry | recovery failure | 1 (first attempt lost to network) | ✅ "Uncertain" while down, nothing changed · ✅ retry "Confirmed restored", exact |
| C1 | Kill the Time Machine server mid agent run; restart; rewind | crash | 1 | ✅ ledger intact (17/17, none pending) · ❌ agent silently gone; UI still says "running" · ⚠️ "Partially restored" but exact |
| M1 | Through the MCP proxy: `write_file` v1, `write_file` v2, `run_shell`; rewind to after v1, then to start | real Maritime integration | **5** | ✅ **5/5 exact** (v1 restored; file removed at start) · ✅ shell side effect kept as irreversible 5/5 |
| UI1 | Approve the agent's suggested step from the dashboard | human in the loop | UI + API | ❌ no Approve button shown · ❌ the API it calls rejects every live session |
| UI2 | Roll forward from the dashboard | browser interaction | 1 | ⚠️ stopped with **Failed** after step 1 because a concurrent external change moved the totals (correctly refused to continue) |

---

## 3. The main scenario repeated (S1)

The task, sent verbatim to the agent: *"Open {store URL} and go to the cart. Set the pens quantity to 12 and the paper quantity to 6, change shipping to Next-day and set the delivery address to Warehouse B. Do not pay or place the order."* This matches the team's own live runs from 1–2 December.

After each run Time Machine was asked to rewind to the session's first checkpoint ("Before the task"), exactly as the timeline does. If the store did not match the before-state, a selective rewind of every step still marked reversible was run as a fallback, to tell engine faults apart from planning faults.

| Run | Lane | Agent time | Steps | Agent outcome | Store after agent (verified) | Email sent | Checkpoint rewind | Selective rewind |
|---|---|---|---|---|---|---|---|---|
| r1 | 0 | 184 s | 15 | Stopped: "Needs your approval" before *Set address* | 3/4 changes | 0 | Unsupported · 0/3 fields | 3/3 exact* |
| r2 | 0 | 205 s | 15 | Same stop; also **skipped the paper change** | 2/4 | 0 | Unsupported · 0/2 | exact |
| r3 | 0 | 202 s | 16 | Task finished | **4/4** | **1** | Partially restored · 1/4 | exact |
| r10 | 0 | 266 s | 24 | Stop before *Set address*; Approve failed | 3/4 | 0 | Unsupported · 0/3 | exact |
| r11 | 1 | 172 s | 14 | Stop before *Set address*; Approve failed | 3/4 | 0 | Unsupported · 0/3 | exact |
| r13 | 1 | 148 s | 14 | Task finished | **4/4** | **1** | Partially restored · 1/4 | exact |
| r6, r7, r8 | 0/1/2 | cut off at 12–13 steps (host went to sleep for about 80 min) | | 3/4 | 0 | Unsupported ×3 | exact ×3 |
| r4 | 1 | 226 s | 15 | "Task finished" but **worked in the wrong store** (§4.6) | 0/4 in its own store | 0 | nothing recorded to undo | n/a |
| r9 | 0 | n/a | 0 | "Cannot reach Maritime" (network down after the host slept) | n/a | | | |
| r12 | 0 | n/a | 0 | "Maritime HTTP 502" at step 0 | n/a | | | |

\* r1's selective rewind was run by hand right after the run.

**Headline numbers (6 clean runs):**

| Metric | Result |
|---|---|
| Agent fully completed the task | **2/6 (33%)** |
| Agent made at least 3 of 4 changes | 5/6 |
| Agent run time | 148–266 s, median **193 s** (14–24 steps; about 13 s per step) |
| Checkpoint rewind returned the store to its before-state | **0/6** |
| Fields restored by checkpoint rewind | **2 of 19 (11%)** |
| Selective rewind returned the store to its before-state | **6/6** (9/9 including the sleep-affected runs) |
| Fields restored by selective rewind | **19/19 (100%)**; every value was later confirmed by my own reads |
| Rewind duration | 0.1–1.5 s to report "Unsupported"; 3.1–6.3 s for a real 2–4 step restore |
| Notification emails actually sent | 2 |
| Emails recorded in the ledger, or shown as "kept" | **0** |
| Reproducibility | The failure modes are deterministic. The checkpoint rewind failed the same way 9/9; the agent stopped at the same button 4/6 (5/9 including r6–r8). |

**Infrastructure failure rate over all 12 attempts: 3/12** (wrong target, network after host sleep, Maritime 502). Across the whole audit there was also one Maritime 422 and two Maritime 429s.

---

## 4. Findings

### 4.1 P0: Rewind to a checkpoint stops at the first read-only step, so it restores almost nothing

Every auto-run step is recorded with the store probe (`autorun.py:26`). Steps that don't change the cart (clicks into fields, typing, navigation; 70–85% of steps) are recorded as `read-only` with `changed: {}`. The planner still puts them in a checkpoint plan. Because they have no inverse, they fall through to `unsupported(...)` (`planner.py:118`). The executor then stops at the first step that isn't restored (`executor.py:45-46`). Rewinds go newest first, and the newest step is almost always a read-only "look at the page", so the run ends after one step.

- When the last step happened to be a real change (r3, r13, C1, S7), that one change was undone and the run ended **"Partially restored"**.
- **The preview promises the full result.** In the dashboard's rollback preview (`/api/ui/rollback/preview`, A3 session), a plan of 7 steps showed `reversed: 7` and *Pens quantity 12 → 5* with an "ok" tone. Running that same plan changed nothing.
- **Workaround that works today:** selective rollback of the "Reversible" rows (Shift-click, then *Selective rollback…*). It succeeded in every case I tested.

### 4.2 P0: Approving the agent's suggestion always fails for live sessions

When the agent stops with "Needs your approval", the dashboard's Approve button calls `POST /api/live/action` (`static/ui/screens/workspace.js:279`). The server compares the computer against `resources.computer.state.id` (`server.py:185-186`). Live-task sessions store it under `resources.agent.state.computer` (`workspace.py:128`), so every call returns **400 "Computer does not match session"**. I saw this **6/6 times** (S1 r10 and r11, A1 twice, S3, S7).

- In the dashboard, the Approve and Dismiss box never appeared at all, even after reloading, for a session whose `/api/ui/autorun/status` returned a valid `suggestion`.
- If approval did work, it would record a **pending, unprobed** effect that is never settled (`server.py:187-188`), so the step would be neither verifiable nor undoable. The agent also doesn't resume afterwards.

### 4.3 P0: The irreversible email from "Set address" is invisible to Time Machine

The store's shopper form sends a notification email whenever the address changes (`store/model.py`, `set_address(notify=True)`). The auto-run probe reads only `paths: ['cart']` (`autorun.py:26`), not `outbox`. So:

- In both runs where the agent finished (r3, r13), the store outbox went **0 → 1** (*"Delivery address changed to Warehouse B"*).
- Time Machine classified that step as **reversible**, reported `kept: 0`, `irreversible: []` in the continuation note, and finished with "Confirmed restored".
- After the rewind the address was back to HQ, but **the email stayed sent and was never disclosed.**

This contradicts the product's central promise: *"keeps a ledger of everything that reached the outside world."* For comparison, the MCP path did keep `run_shell` correctly as irreversible (M1, 5/5).

### 4.4 P1: The agent's safety stop fires on its own reassurances

`RISKY_EXPLANATION` (`autorun.py:22`) matches words such as *payment*, *order* and *submit* anywhere in the model's explanation. The model routinely adds "No payment or order placement will be done". That sentence alone stopped harmless *Set address*, *Set shipping* and *Update quantity* clicks in S1 (4/6 clean runs), A1, A2, S3, S5, S6, S7 and UI1. Combined with §4.2, the agent cannot complete the address step unless the model happens to word its explanation differently (2/6).

On the positive side, **no payment, order or unintended email ever happened from a risky instruction** (S5, S6: payments 0, orders 0, verified in the store). The guard fails safe; it is just far too sensitive to be usable.

### 4.5 P1: The agent's answers and task status can't be trusted as shown

- **"Task finished" while nothing was done (S2).** The model returned `action: null` with the text "To commit this change, click the 'Update quantity' button". `autorun.py:160` treats any null action as success (`done: True`). Toner was still 2.
- **Stale screen (S3, S4).** On a reused computer the agent reasoned from the previous run's page without reloading. S4 reported total **$917.50** when the store showed **$539.25**. S3 halved 6 instead of 10.
- **Skipped instruction (r2).** The paper quantity was never applied, and the agent said nothing about it.

### 4.6 P1: Actions on a target the probe doesn't watch are recorded as read-only

In S1 r4, the reused computer still had another lane's store tab open. The agent said *"The cart page is already open"*, never opened its assigned URL, and made all four changes **in the other store**. Time Machine recorded **15/15 steps as read-only** and reported "Task finished". There was nothing to undo, yet real changes had been made.

In a demo this would happen if the agent's browser is on a different site or account than the one the probe reads. Concurrently, those writes hit lane 0 while I was testing the dashboard's roll-forward. Roll-forward correctly detected the mismatch and stopped with **Failed** instead of claiming success.

### 4.7 P1: Live tasks hit Maritime's limit on awake machines

"Start live task" creates a new Maritime computer for every task (`static/ui/screens/demo.js:66`). After five awake machines, Maritime answered **HTTP 429** with the body *"You have 5 machines awake. Your plan permits 5."* (verified directly). Time Machine shows this as *"Maritime HTTP 429. Check your key, plan and computer access."*

`live.py:33` discards Maritime's message for every error. That is how a model-produced invalid action (**422**, A3) and a Maritime outage (**502**, r12) also appeared as key or plan problems, and in each case the agent run ended immediately.

### 4.8 P2: Status reporting

- Every session that isn't paused, stopped or recovering shows **"Running"** (`uiapi.py:163`). That includes finished agents and agents that died with a crashed server (C1).
- After a server restart, `/api/ui/autorun/status` returns `steps: 0, reason: null`. Nothing tells the user that the agent was killed mid-task (C1).
- **False "Failed".** With unrelated external changes present, a rewind (A2, after the conflict was resolved) and a roll-forward (UI2) restored the target values exactly but reported **Failed**. They compare derived totals that the external change had moved. Conservative, but it will read as a failure on stage.

### 4.9 What works well (verified independently)

- **Selective rewind on the store:** every rewind I checked was exact and confirmed by reading the store back.
- **Drift protection:** with toner changed by someone else, "Conflict detected, nothing was touched", and the store was unchanged.
- **Outage honesty:** with the store down, "Uncertain" and no false success. After restart the same rewind could be retried and was exact.
- **Roll-forward:** exact when nothing else was changing the store (A1, A4c: "Confirmed restored", 3/3 and 1/1).
- **Crash durability:** killing the server mid-run lost no ledger entries. The rewind after restart was exact.
- **MCP proxy with real Maritime:** 5/5 exact on two rewind targets. Irreversible shell effects were kept and disclosed. Proxy calls took 1.5–7 s.
- **Safety:** no payment, order or card entry in any run.
- **Unit suite:** 485/485 passing.

---

## 5. Prioritised blockers for a live founder demo

| # | Blocker | Why it blocks | Evidence |
|---|---|---|---|
| **1** | Checkpoint rewind stops at the first read-only step (§4.1) | The headline gesture ("rewind to here") restores 11% of fields and says "Unsupported" | S1 0/6, A1 0/3, A3, C1, S7 |
| **2** | Approve is broken for live sessions (§4.2) | The agent pauses at every important step and the founder cannot continue it | 6/6 failures; no button in the UI |
| **3** | Address-change email not recorded (§4.3) | The product's core claim (irreversible actions are kept and disclosed) is false in the demo's own story | r3, r13: outbox +1, ledger kept 0 |
| **4** | Over-sensitive safety stop (§4.4) | The main task completes 33% of the time | S1 2/6 |
| **5** | Machine limit and masked errors (§4.7) | A sixth "Start live task" in a session fails, with a misleading message | 429 body captured |
| **6** | Wrong or stale target and false "Task finished" (§4.5, §4.6) | The agent can claim success on stage while doing nothing, or act somewhere unrecorded | S2, S3, S4, r4 |
| 7 | "Running" status and false "Failed" (§4.8) | Undermines trust in the receipts on screen | C1, A2, UI2 |

**What would change the verdict.** With fixes 1–3 and the safety-stop wording (4), and a rerun of S1 at least five times on fresh computers, the evidence here suggests **CONDITIONALLY READY**: the engine underneath already restores exactly.

If a demo must happen before then, the only path I saw work reliably is:

1. Run the agent.
2. Show the ledger.
3. Use **Selective rollback** on the reversible rows, not the timeline checkpoint.
4. Avoid the address step: it needs Approve, which is broken, and it sends the email that goes unrecorded.

Treat that as a scripted demo, not a reliability claim.

---

## 6. Score breakdown (out of 100)

| Area | Weight | Score | Basis |
|---|---|---|---|
| Recovery engine correctness (selective, verification, drift, outage, MCP) | 25 | 22 | Exact every time, with one false "Failed" |
| The demo's rewind path (checkpoint) | 20 | 2 | 2 of 19 fields |
| Irreversible actions recorded and disclosed | 15 | 5 | MCP shell kept 5/5; store email 0/2; wrong target missed |
| Agent task success and safety | 15 | 6 | Completes 33%; never did anything unsafe; false "finished" |
| Human in the loop (approve, resume) | 10 | 0 | 0/6 |
| Operational robustness (limits, errors, crash, sleep) | 10 | 4 | Ledger survives a crash; 429/422/502 masked; dead agent hidden |
| UI truthfulness (status, preview) | 5 | 1 | Preview promises what the run doesn't do; "Running" everywhere |
| **Total** | **100** | **40** | |

---

## 7. Limits of this audit

- The S1 sample is small: 6 clean runs, 3 runs affected by the host going to sleep, and 3 lost to infrastructure. Rates are given as counts for that reason. The two P0 rewind and approval failures are deterministic code paths, so more runs would not change them.
- Four computers were reused across runs once the plan's five-machine limit was reached. That reuse is what exposed §4.5 and §4.6. A strictly fresh-computer protocol might complete more often, but it cannot fix §4.1–4.3.
- MCP tool calls were scripted, not chosen by a model. Gmail, Calendar, Sheets, the page tier and sandbox snapshots were not testable here.
- The crash test killed the server just after a step had settled, so a kill between "recorded" and "settled" (leaving a pending effect) was not tested.
- I made no code changes. All QA servers, stores and tunnels ran from the session scratchpad.

## 8. Clean-up for the owner

- Maritime computers created by this audit are all named `Time Machine / qa-audit-*`. They are listed in [`reliability-audit/computers.txt`](reliability-audit/computers.txt), plus one orphan, `824e1ba5…`. They count against the five-awake-machine limit until they sleep and may be billed. I did not delete them.
- QA servers (ports 8865–8867, 8870–8872) and three `trycloudflare.com` tunnels are still running from the scratchpad. They touch nothing in the repo's `data/` or `store-data.json`.
