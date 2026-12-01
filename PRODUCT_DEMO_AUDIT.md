# Time Machine: Product Demo Audit

*Reviewed as a sceptical founder and senior product engineer ahead of the Maritime founders' demo. 2 December 2026, branch `feature/recovery-runtime-v2` with uncommitted working-tree changes.*

**Readiness: 67 / 100. Verdict: CONDITIONALLY READY.**

The core idea is sound and the engine shows real depth. The rollback preview, the per-action inspector, selective undo with dependencies and the honest outcome states are the best parts of the product, and they would hold up in front of technical founders. The demo is not safe to run unscripted, though. The most obvious path through the flagship scenario ("Rewind to C2") always ends in a failed or partial recovery that leaves the agent's mistake in place. Recorded demos show evidence wording such as *"Confirmed by Northwind Supply"* and *"Confirmed by Google Sheets"* for runs that are simulated. And several status and summary texts contradict each other. Every one of these can be avoided by sticking to the script in §6 and by the fixes in §10.

---

## 1. How this was tested

| Item | Detail |
|---|---|
| Instances | Two isolated copies of the server, so nothing touched your live app on :8765 or your accounts: **fresh** (empty data dir, :8768) and **copy** (a SQLite backup of `data/`, :8767). In both, `MARITIME_API_KEY`, `OPENROUTER_API_KEY`, `STORE_URL` and `STORE_ADMIN_TOKEN` were blanked, and an empty MCP connections file was used. |
| Tools | Python Playwright (Chromium 159) at 1440×900 for scripted passes, plus the in-app browser pane for exploration. 65 screenshots are in [`demo-audit-screenshots/`](demo-audit-screenshots/). |
| Flows exercised | First run; demo page; all three recorded scenarios; inspector tabs; historical state; rewind-to-checkpoint; selective undo; roll forward; retry after failure; accept discrepancy; irreversible dialog and compensation workflow; branches; compare; chat; Settings; bad IDs; injected HTTP 500; API unreachable; `/` search; 1280, 768 and 375 widths. |
| Real-run evidence | The copied data has 8 real Northwind store runs on a Maritime computer (1–2 Dec). 5 ended **Confirmed restored**, 1 **Uncertain**, 2 **Not needed**. I reviewed them read-only. |
| Not exercised | A live Maritime auto-run, Google probes, the MCP proxy with a real agent, and the Chrome extension. This was deliberate: they need real keys, credit or accounts. |
| Tests | `python -m unittest discover -s tests`: **485 tests, OK, 98.7 s**. The README still says 343. |
| Implementation changes | None. I only added two launch configurations (`tm-audit-copy`, `tm-audit-fresh`) to `.claude/launch.json` to run the isolated instances. |

---

## 2. What works, and is genuinely good

- **The rollback preview is the product's best screen.** It is labelled as a dry run and has five count tiles. It lists the inverse operations newest first, each with its exact write (`Cart total ← $454.65 · Paper qty ← 10`). It shows a "Now (live) → After rollback" table, warns about conditional reversals, and shows a red "Irreversible external side effect" callout that says the action is "never replayed". The preview took 150 ms. ([A08](demo-audit-screenshots/A08-rollback-preview-C2.png), [B01](demo-audit-screenshots/B01-preview-undo-07-and-dependents.png), [B19](demo-audit-screenshots/B19-rewind-preview-with-irreversible.png))
- **The inspector explains itself.** It shows before → after values, the inverse operation, and dependencies tagged *depends on*, *affected* or *independent*. It also explains a disabled action: *"Undo only #07 is unavailable: #09 and #11 depend on this action and would be left inconsistent."* That one sentence shows technical depth. ([A04](demo-audit-screenshots/A04-historical-state-step07-inspector.png))
- **Selective rollback with a dependency graph.** Pick PRJ-114 and its dependent #05 is added automatically; five other edits are shown as *safe to leave unchanged*. The run finished verified in about 3 s. This is the clearest visual proof that the product is more than a checkpoint. ([B12](demo-audit-screenshots/B12-selective-rollback-PRJ114.png), [B13](demo-audit-screenshots/B13-selective-report.png))
- **Honest outcome states.** A failed inverse produces *Partially restored — needs attention* with *2 match · 1 mismatch · 4 unverified*. Fields that were not reached are marked *Unverified*, never *restored*. The available responses are *Retry*, *Fix it yourself* and *Accept discrepancy*, and accepting requires an audit note. ([A12](demo-audit-screenshots/A12-recovery-report.png), [B10](demo-audit-screenshots/B10-accept-discrepancy-dialog.png))
- **Irreversible actions are handled carefully.** The dialog separates *Reversal* from *Compensation*, lists "what stays true even after a compensating action", and requires a named person to approve, with the copy "not the agent, not this page". ([B17](demo-audit-screenshots/B17-irreversible-order-dialog.png))
- **Real evidence exists.** In a live run, step #12's Evidence tab shows `store:cart:item:paper:qty 10`, `subtotal 711.8` and `total 613.03`, read back from the store API after the undo. The report reads *"Restored to the earlier state — verified"*, 3 of 3. ([C04](demo-audit-screenshots/C04-live-step12-evidence.png), [C06](demo-audit-screenshots/C06-live-recovery-report-verified.png))
- **Speed and stability.** The page loads in under 1 s, a demo replay starts in about 0.4 s, and a 3-step recovery takes about 4 s. No JavaScript page errors occurred across all passes.
- **Visual quality.** The dark theme, monospace data, semantic colour chips and the timeline with a "YOU ARE HERE / ROLLED BACK TO HERE" overlay all look like a credible developer-tools product.

---

## 3. Findings by area

Severity: **P0** can break or discredit the demo · **P1** visible and confusing, which a founder will notice · **P2** polish.

### 3.1 Rewind selection and previews

| # | Sev | Finding | Evidence |
|---|---|---|---|
| R1 | **P0** | **The Shopping scenario's own suggested path fails every time.** The demo card says *"Verify the cart matches checkpoint C2"*. Rewinding to C2 runs #11 and #09, then hits #08, which `demo/scenarios.json` scripts to fail with a 409. The run stops there, so **#07, the actual mistake (paper 10 → 100), is never undone.** "Retry step 3 as is" fails the same way every time and goes from *Partially restored* to *Recovery failed*. A founder clicking the obvious button reaches a dead end. | [A08](demo-audit-screenshots/A08-rollback-preview-C2.png) → [A12](demo-audit-screenshots/A12-recovery-report.png) → [B09](demo-audit-screenshots/B09-retry-result.png) |
| R2 | P1 | After one failed inverse, the remaining independent inverses are also abandoned. #07 and #06 do not depend on #08, but they become "not reached". There is no "skip this step and continue". Expect the question: *"why does a conflict on the address block undoing the quantity?"* | [A12](demo-audit-screenshots/A12-recovery-report.png) |
| R3 | P1 | **The dependency model misses consumption by irreversible actions.** In the Irreversible scenario, rewinding to C1 undoes *Apply coupon OFFICE15* ("Verified inverse", Coupon → none) **after** order #NW-48213 was placed with that coupon. The report says *"Coupon is back to none (checked in the store)"*. Any founder will see that this is semantically wrong. | [B19](demo-audit-screenshots/B19-rewind-preview-with-irreversible.png), [B20](demo-audit-screenshots/B20-irreversible-rewind-report.png) |
| R4 | P1 | The dependency inference also gives false positives on real data. In a live run, *"Undo only #12 is unavailable: #19 depends on this action"*. #19 is the agent re-doing the same change after the undo. | [C04](demo-audit-screenshots/C04-live-step12-evidence.png) |
| R5 | P2 | The preview says *"the agent stays paused either way"*, but the session pill says **RUNNING** and nothing paused it. | [A08](demo-audit-screenshots/A08-rollback-preview-C2.png) |
| R6 | P2 | In the retry preview, already-undone #09 and #11 are listed as *"independent · replayed onto C2"*, which contradicts them being dependents a minute earlier. | [B08](demo-audit-screenshots/B08-after-retry-click.png) |

### 3.2 Recovery execution and feedback

| # | Sev | Finding | Evidence |
|---|---|---|---|
| F1 | **P0** | **The outcome banner text is garbled.** It appears at the top of every report and on the workspace. Examples: *"Not undone: Deliver to is back to Head office; …"*. *"Undone: Cart total is back to —; … Cart total is back to $2,672.38; … Cart total is back to $454.65"* (the same field three times, including intermediate values and an em dash). *"Not undone: Delivery address is back to HQ"*. This is the first sentence a viewer reads after every recovery. | [A12](demo-audit-screenshots/A12-recovery-report.png), [B02](demo-audit-screenshots/B02-happy-recovery-report.png), [C07](demo-audit-screenshots/C07-live-round2-partial-report.png) |
| F2 | **P0** | **Raw agent reasoning is used as a step title.** In the live "Restock office supplies (round 2)" report, the failed operation is titled *"Step 1 · The dropdown now shows 'Warehouse B', but the summary still reads… I'll click 'Set address'…"*. | [C07](demo-audit-screenshots/C07-live-round2-partial-report.png) |
| F3 | P1 | The execution history keeps stale **"queued"** chips on steps that were never reached, after the run has finished (#06 and #07 in Shopping; #06 and #09 in the live round 2). | [A12](demo-audit-screenshots/A12-recovery-report.png), [C07](demo-audit-screenshots/C07-live-round2-partial-report.png) |
| F4 | P1 | After a **selective** undo, the toolbar reads *"Rewound · at step 12 · Place order"* and the timeline puts *"ROLLED BACK TO HERE"* on the earliest undone step. Both suggest a rewind to a point in time, not the removal of 2–3 actions. | [B03](demo-audit-screenshots/B03-workspace-after-happy-undo.png), [B13](demo-audit-screenshots/B13-selective-report.png) |
| F5 | P1 | The live session banner is stale. It still says *"Undone: Paper quantity is back to 10 (checked in the store)"* after the agent changed it back to 6 at #19. | [C02](demo-audit-screenshots/C02-live-session-workspace.png) |
| F6 | P2 | The recovery progress live panel says *"Time Machine is driving this browser · input locked"* next to *"Not connected"*. | [A11b](demo-audit-screenshots/A11b-recovery-progress-2s.png) |
| F7 | P2 | The Irreversible scenario report says *Partially restored — needs attention* even though every in-scope check matched (1/1). The kept irreversible effects are listed as "not counted as a discrepancy", so the headline contradicts its own body. | [B20](demo-audit-screenshots/B20-irreversible-rewind-report.png) |

### 3.3 Demo honesty (claims the product makes on screen)

| # | Sev | Finding | Evidence |
|---|---|---|---|
| H1 | **P0** | **Simulated runs show real-sounding evidence.** Recorded-demo reports say *"Confirmed by Northwind Supply: 3 of 3 values match"* and *"Confirmed by Google Sheets"*, with Source = **API**, *"(checked in the store)"*, and a 409 response with `DELETE /account/addresses/5521`. The only disclaimer is one grey line at the bottom right. If a founder asks "did that just call Google Sheets?", the honest answer is no, and that undermines everything that follows. | [B02](demo-audit-screenshots/B02-happy-recovery-report.png), [B13](demo-audit-screenshots/B13-selective-report.png), [A12](demo-audit-screenshots/A12-recovery-report.png) |
| H2 | **P0** | The demo page says *"Each scenario replays a real agent session."* The scenarios are hand-authored fixtures in `demo/scenarios.json`; `demo.py` calls them "recorded demo scenarios", but no real run produced them. | [A02](demo-audit-screenshots/A02-demo-page.png) |
| H3 | P1 | The inspector badge reads *"verified on this site"* and the preview chips read *"Verified inverse"* on recorded data, before anything has run. | [A04](demo-audit-screenshots/A04-historical-state-step07-inspector.png) |
| H4 | P1 | The Irreversible scenario shows an order placed for **$2,696.38** with no approval step, and its dialog says *"The agent is not paused."* The demo page and README promise that payments wait for approval. Expect: *"so why did this one go through?"* | [B17](demo-audit-screenshots/B17-irreversible-order-dialog.png) |

### 3.4 Agent action history and timeline

| # | Sev | Finding | Evidence |
|---|---|---|---|
| T1 | P1 | **Live runs are hard to read.** 20 of 25 history rows are *"Looked at the page / navigated"* with tool `external`. The 5 real changes are buried, the timeline shows only steps 1–14, and nothing marks which dots matter. | [C02](demo-audit-screenshots/C02-live-session-workspace.png) |
| T2 | P1 | **Session status never ends.** 30 of 33 sessions say **RUNNING**, including demo replays and live runs from 20+ hours ago. | [C01](demo-audit-screenshots/C01-sessions-real-data.png), [A01](demo-audit-screenshots/A01-sessions-after-one-demo-play.png) |
| T3 | P1 | The session list is cluttered with test runs: five "Open example.com…" sessions with 0 actions, eight "simulated devices" sessions, titles that are raw prompts with a `trycloudflare.com` URL, and an empty Website column for live runs. | [C01](demo-audit-screenshots/C01-sessions-real-data.png) |
| T4 | P2 | With the inspector open at 1440 px, the toolbar wraps ("Live / browser") and the timeline legend is clipped ("Did not comple"). The branch graph also clips "YOU ARE HERE" at the right edge. | [C04](demo-audit-screenshots/C04-live-step12-evidence.png), [B21](demo-audit-screenshots/B21-branches.png) |
| T5 | P2 | Compare shows a never-run **draft** branch as a green *"Outcome: 5 actions, 0 failed"* with *"5.3 s duration"* and *"1 of 1 checks match"*. | [B23](demo-audit-screenshots/B23-compare-main-vs-fix.png) |

### 3.5 First-time understanding

| # | Sev | Finding | Evidence |
|---|---|---|---|
| U1 | P1 | **On a first run** the user sees only "No sessions match.", with no explanation and no pointer to the demo. "New session" quietly navigates to the demo page. | [A00](demo-audit-screenshots/A00-first-run-empty-state.png) |
| U2 | P1 | Every demo workspace opens on **Live browser**, so a large "Not connected — No computer is attached" box takes about 60% of the screen. Historical state is the useful tab. | [A03](demo-audit-screenshots/A03-shopping-workspace-default-live-tab.png) |
| U3 | P1 | **Chat on a recorded demo goes nowhere.** Typing *"Keep paper at 10 boxes, then check out"* is accepted and echoed, and nothing happens. Pause and Stop are also active on recordings. | [C31](demo-audit-screenshots/C31-demo-chat-instruction-no-response.png) |
| U4 | P1 | **The Settings gear opens the old `/classic` UI**, which has different branding, a different layout and its own demo list. Its key form writes `.env`. | [C30](demo-audit-screenshots/C30-settings-opens-classic-ui.png) |

### 3.6 Loading states, error handling and responsiveness

| # | Sev | Finding | Evidence |
|---|---|---|---|
| E1 | P1 | An unknown session shows a bare *"Something went wrong / Session not found"* with an empty header and no way back. | [C10](demo-audit-screenshots/C10-error-unknown-session.png) |
| E2 | P1 | When the server is unreachable, the page shows a single red *"Failed to fetch"*, with no retry or explanation. | [C16](demo-audit-screenshots/C16-error-server-unreachable.png) |
| E3 | P2 | There is no loading state between screens. `router.js` awaits the next screen's data while the old screen stays on display, so a slow call looks like a dead click. Locally this is invisible because everything takes under 200 ms; on a remote or slow machine it will show. | `static/ui/router.js` `render()` |
| E4 | P2 | The layout is desktop-only. At 768 px and 375 px the page is 960 px wide and scrolls horizontally. This is fine for a laptop demo; do not open it on a phone or tablet. | [C21 mobile](demo-audit-screenshots/C21-mobile-375-workspace.png), [C20 tablet](demo-audit-screenshots/C20-tablet-768-sessions.png) |
| E5 | — | An injected HTTP 500 on the preview, a bad checkpoint and a bad effect ID each show a contained error message without crashing ([C12](demo-audit-screenshots/C12-error-bad-checkpoint.png), [C15](demo-audit-screenshots/C15-error-preview-500.png)). This is acceptable. | |

---

## 4. Does it solve a meaningful problem for Maritime?

**Yes, and the problem is sharp.** Maritime sells computers that agents operate. Its customers' biggest fear is an agent doing something wrong in the outside world: changing a cart, archiving mail, sending a message. A Maritime snapshot can restore the *machine*, but not the *world*: the cart lives on the store's server and the sent email lives in the recipient's inbox. Time Machine targets exactly that gap, and the README's one-liner ("Undo what can be undone, keep what can't, and never repeat an action that already happened") is a good pitch.

**How it differs from what founders already know:**

| They will say | What is genuinely different | Where it is weak |
|---|---|---|
| "That's action logging." | The ledger entry is written **before** dispatch with an operation key, then the state is read before and after through the app's API. Undo writes the stored "before" back and **reads it again** to verify. A log cannot do any of that. | It only works where a probe exists: Gmail, Calendar, Sheets and the Northwind store. On other websites every step is "Looked at the page" (T1). |
| "That's VM checkpointing." | Restoring a checkpoint does not unsend anything. Time Machine keeps an append-only ledger of external effects across branches and refuses to replay irreversible ones. | Full-machine restore still needs Maritime-native snapshots; the README already lists this as the ask. |
| "That's retry with idempotency." | Uncertain outcomes (a timeout or a lost response) **block** further action until they are reconciled with evidence, instead of retrying blindly. | This is not visible in the new UI's demos. The "Uncertain payment demo" exists only in `/classic`. |
| "LangGraph/agent frameworks have time travel." | Those rewind the agent's **state and memory**. Time Machine rewinds the **world** and explicitly does not touch memory. | The agent can redo an undone change (live #19 re-applied paper 10 → 6). |
| "Temporal/Sagas already do compensation." | Agents improvise their tool calls, so there is no pre-written compensation. Time Machine infers the inverse per action at runtime, previews it and verifies it. | For deterministic workflows a workflow engine is more mature. Say so. |

Expect a comparison with commercial "agent rewind" offerings. Rubrik announced one in 2025; check its current scope before the meeting rather than characterising it from memory.

**The honest commercial framing:** this is a working prototype of the recovery **engine and UX** for a Maritime platform feature: snapshot plus action ledger plus rewind preview and receipt. It is not a standalone product today. Coverage depends on per-app probes and on Maritime providing native snapshot and restore.

---

## 5. Strongest demo scenario (built only from what works)

**"A shopping agent fat-fingers a quantity. We find it, see exactly what depends on it, undo only that, prove it, and show what we refuse to touch."**

1. **Recorded Shopping:** inspect the flagged #07 → **"Preview rollback of #07 and 2 dependents"** → confirm → *verified*. This path works every time (about 4 s). **Do not use "Rewind to C2"** (R1).
2. **Recorded Workplace:** a selective rollback dependency graph for PRJ-114. This is the strongest visual answer to "isn't this just a checkpoint?"
3. **Recorded Irreversible:** **preview only**: two red "never replayed" callouts, then the compensation workflow with a named approver. **Do not confirm** (R3).
4. **Real proof:** a real Northwind run on a Maritime computer. The Evidence tab shows the store API read-back, and the report is *Restored, verified, 3 of 3*. Use a **pre-recorded** session such as `ses_d8f37444` (Dec 2, 20:25) rather than running live, unless the tunnel, keys and credit have been rehearsed the same day.

---

## 6. Demo script (about 6½ minutes)

**Before you start:** a fresh data dir with three freshly played scenarios plus the one real Northwind session (§9). Use a 1440 px browser window at 100% zoom, with `NO_BROWSER=1`. Dismiss the outcome banner (✕) on every report before you share the screen (F1).

| Time | On screen | Say (talk track) |
|---|---|---|
| **0:00–0:40** | Sessions page, clean | "Maritime gives agents real computers. The scary part isn't the agent crashing; it's the agent *succeeding* at the wrong thing in the outside world. A snapshot brings back the machine. It can't bring back a cart that lives on someone else's server, or unsend an email. Time Machine is the missing piece: undo what can be undone, keep what can't, and never do anything twice." |
| **0:40–1:00** | Demo page → **Play** Shopping | "These three are **scripted recordings**: same engine, same screens, simulated store. Nothing real is touched. Afterwards I'll show a real run on a Maritime computer." *(Say this out loud. It defuses H1 and H2.)* |
| **1:00–2:00** | Switch to **Historical state**, click **#07 Change paper quantity 10 → 100** (amber flag) | "Every step is recorded with what it changed: paper 10 → 100, total from $454 to $2,672. It's flagged because the order grew 6×. Each action carries its inverse, here *restore paper ← 10*. Now the interesting bit: *Undo only #07 is unavailable* because shipping (#09) and checkout (#11) were computed from it. Undoing just #07 would leave the cart inconsistent, so Time Machine won't let you." |
| **2:00–3:00** | **Preview rollback of #07 and 2 dependents** | "This is a dry run; nothing has happened yet. Three inverse operations, newest first, each with its exact write. On the right: now versus after. And step #12, *Place order*, is not in scope: it never ran, and if it had, it would sit in a red box marked *never replayed*." → **Confirm rollback** → wait about 4 s → "Restored only when every value is **read back** and matches. Here the read-back is simulated; in the real run I'll show you, it's the store's own API." |
| **3:00–3:50** | Play **Workplace** → *Selective rollback…* → tick **#03 Reassign PRJ-114** | "Here's the difference from a checkpoint. The agent made eight edits; one was wrong. A rewind would throw away the other seven. Selective rollback takes the bad edit and *only* what was computed from it (#05) and leaves everything else alone." → Confirm → verified in about 2 s. |
| **3:50–4:50** | Play **Irreversible** → open the C1 checkpoint preview (timeline diamond) | "This agent sent an email and placed an order. Those two red boxes are the point: a rollback **cannot** undo them, so it says so, keeps them on the record in every branch, and will never replay them." → **Compensation options** → "What it offers instead is a *compensation*, a new action that offsets the effect, like asking for a refund. It needs a named human to approve, not the agent and not this page." **Close. Don't confirm.** |
| **4:50–5:50** | Open the real Northwind session → **#12 Changed Paper quantity 10 → 6** → **Evidence** tab → recovery report | "This is a real run, two days ago: an agent on a Maritime computer working a real web store. Before the agent's click, Time Machine read the cart through the store's API. After the undo it wrote the old value back and read it again: paper 10, subtotal 711.80, total 613.03, all matching. That's what 'verified' means: never 'the click succeeded', always 'we read it back'." *(Optional, about 15 s: the round-2 run, "Unable to verify": "when it can't read it back, it says so rather than guessing.")* |
| **5:50–6:30** | Back to the README Proposal or a single slide | "What exists: the recovery engine, ledger, preview, selective undo and verification. 485 tests pass. What it needs from Maritime: native computer snapshot and restore, and an action ledger that agents write to *before* acting. Then every Maritime customer gets this as a platform feature, not something each agent team rebuilds." |

**Buffer (about 30 s):** if time allows, show **Roll forward** on the Shopping session (put the three steps back, verified) to show that undo is not one-way.

---

## 7. Founder objections and how to answer them

1. **"You built the Northwind store yourself, including its restore endpoint. Real sites don't give you that."** *That's correct.* Coverage is tiered: app APIs (Google and the store) are restored and verified; the page tier replays clicks and is Android-only; everything else is recorded and honestly marked *unsupported*. This is exactly why native snapshot and restore inside Maritime is the ask.
2. **"Isn't this an audit log with an undo button?"** No. The ledger is written before dispatch, reads happen before and after, dependency closure decides what else must be undone, uncertain outcomes block, and irreversible effects are never replayed. Show the "Undo only #07 is unavailable" sentence.
3. **"Why not just snapshot the VM?"** A snapshot restores the machine, not the world, and the email stays sent. Use both: snapshots for the box, the ledger for the world.
4. **"Who pays for this?"** Enterprises letting agents touch production systems. The audit log, the named-person approvals and the "accepted discrepancy" notes speak to compliance and trust. Admit that there are no customer conversations yet, if that is true.
5. **"What happens when someone else changed the value since the agent did?"** The inverse is conditional. It stops and reports *Conflict detected* instead of overwriting (#08 in Shopping).
6. **"Why did the order in your Irreversible demo go through without approval?"** (H4) Have an answer ready: the recording represents an agent running *without* the proxy's approval policy, or fix the scenario.
7. **"Your agent re-did the change you just undid"** (live #19). The agent's memory is deliberately not rewound. A continuation note is queued to tell it what was reversed, and you pause the agent first if you don't want it to continue.

## 8. Difficult technical questions to prepare for

- **How are dependencies inferred, and how wrong can they be?** Be ready for both the false negative (coupon → order, R3) and the false positive (#19 depends on #12, R4).
- **How do you decide what is irreversible?** It is tool-name and category classification, and for auto-run there are also regex heuristics over the model's own explanation (`autorun.py` `RISKY_EXPLANATION`). What if the agent clicks "Place order" while describing it as "continue"? Answer honestly: heuristics plus the store probe, with no guarantee for unknown sites.
- **Is the verification independent?** It reads back through the same API the inverse wrote through. What about caches and eventual consistency (Gmail labels)?
- **Crash between dispatch and settle?** The ledger entry is *pending → unknown*, which blocks until it is reconciled with evidence.
- **Time of check versus time of write** on conditional inverses: is there a window where a human edit is overwritten?
- **Why stop the whole recovery on the first failure** instead of continuing with independent steps? (R2)
- **Scale and security.** It is a single user on loopback, SQLite with WAL and `synchronous=NORMAL` (the last writes can be lost on power loss), an unencrypted local database, and snapshot caps of 200 keys and 256 KB per probe.
- **Overhead.** The gate p95 is 3–4 ms on the dev machine, but probes add reads per action. The real per-action cost with probes has not been measured, so don't quote one.
- **MCP proxy bypass.** It only sees calls routed through it, and it listens on 127.0.0.1, so Maritime-hosted agents can't reach it yet.

## 9. Claims to avoid, and safer wording

| Avoid | Say instead |
|---|---|
| "These replay real agent sessions." | "These are scripted recordings that run through the same engine." |
| "Confirmed by Google Sheets / Northwind" (about the demos) | "In the recording the read-back is simulated; here's a real one." |
| "Undo anything an agent does." | "Undo what we can read and write back; mark everything else honestly." |
| "Works on any website." | "Works on apps with an API probe today; the page tier is Android-only and fragile." |
| "Never sends anything twice." | "Never replays an action that went through the ledger or the proxy." |
| "Every irreversible action needs approval." | "Irreversible actions routed through the proxy wait for approval; auto-run stops on risky-looking steps." |
| "Maritime agents can use this today." | "The proxy is localhost-only; hosted agents need the platform integration." |
| "It rewinds the agent." | "It rewinds the world; the agent's memory is deliberately not rewound." |
| "Production-ready / multi-user / secure." | "A single-user prototype of the engine." |
| "343 tests" | "485 tests, run today" (re-run them on the demo build). |
| "Tested end to end with Claude Code through the proxy." | The README lists this as *not yet run live*. Don't claim it. |
| Any Gmail or Calendar claim beyond the video | The README says the probe-based steps "have not been run against a real computer since probes were added." |

**Pre-demo checklist:** commit and tag the demo build (15 files are currently modified and `forward.py` is untracked). Run on a fresh data dir. Archive the test sessions. Play the three scenarios fresh. Keep exactly one real Northwind session. Close the inspector before switching screens. Don't click Settings, chat or Compare. Have a fallback screen recording of the whole script.

---

## 10. Readiness score

| Area | Weight | Score | Why |
|---|---:|---:|---|
| Problem and commercial story | 15 | 11 | A clear, real gap for Maritime; it depends on a platform ask that is not yet validated. |
| Technical depth that actually works | 20 | 16 | Ledger, preview, dependencies, verification, honest states; 485 tests pass; 5 verified live restores. |
| Reliability of the demo path | 15 | 10 | The happy path is solid, but the most obvious path (R1) fails every time. |
| Visual quality and polish | 15 | 11 | Strong design system; garbled banners, stale chips and clipping. |
| Clarity for a first-time user | 10 | 6 | A blank first run, an empty live panel on demos, chat that goes nowhere, a different Settings UI. |
| Errors, loading, responsiveness | 10 | 5 | Bare error pages, no loading state, desktop-only. |
| Honesty and claim risk | 15 | 8 | The engine is honest; the demo-mode copy is not (H1, H2). |
| **Total** | **100** | **67** | |

### Prioritised improvements

**P0: before the demo (about a day of work, or avoid by following the script):**
1. Label demo evidence as simulated *in place*: "Simulated · Northwind" instead of "Confirmed by Northwind", Source "SIM" instead of "API", and drop "(checked in the store)" for demo runs (H1).
2. Change "Each scenario replays a real agent session" to "scripted recording" (H2).
3. Fix the outcome-banner summary: one line per field with its final value, correct "Undone"/"Not undone" grouping, and no em-dash values (F1).
4. Use the action's title, not the agent's reasoning, as the step label in reports (F2).
5. Either make the Shopping C2 rewind succeed (move the scripted 409 to a scenario of its own) or change the demo card's step 3 so the obvious path isn't a dead end (R1).
6. Commit and tag the build; seed a clean demo data dir.

**P1: before showing it to anyone unsupervised:**
7. Clear the "queued" chips when a run ends (F3); add selective-undo wording to the toolbar and timeline (F4).
8. Link reversible effects consumed by a later irreversible one, such as coupon → order (R3); offer "skip and continue" for independent steps after a failure (R2).
9. Give sessions an end state (completed, stopped) instead of RUNNING forever (T2); collapse "Looked at the page" runs in live histories (T1).
10. A first-run empty state that points to the demo (U1); default demo sessions to Historical state (U2); disable chat, Pause and Stop on recordings (U3); keep Settings inside the new UI (U4).
11. Make error screens keep the shell and offer a "Back to sessions" link (E1, E2); add a navigation loading indicator (E3).

**P2: polish:**
12. Toolbar wrapping and legend clipping with the inspector open; branch graph overflow (T4); Compare on draft branches (T5); headline logic for kept irreversible effects (F7); a correct icon for non-email irreversible effects; a responsive layout (E4); update the README test count.

### Verdict: **CONDITIONALLY READY**

The product is ready to demo **if** the presenter follows the §6 script, says out loud that the scenarios are simulated recordings, and uses the pre-recorded real Northwind session as the proof point. Before the meeting, ideally fix P0 items 1–4 and at minimum do 5 and 6. Run unscripted or live, it is not ready: the obvious rewind path ends in failure, and the simulated "Confirmed by …" evidence would cost credibility with exactly the audience you need to convince.
