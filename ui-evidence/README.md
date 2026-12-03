# UI honesty pass and founder demo

Branch `fix/ui-demo`. It sits on base `b49c251`, which is the baseline of uncommitted work on `feature/recovery-runtime-v2`.
The screenshots in `after/` come from a throwaway merge of three branches: `fix/ui-demo`, `fix/live-agent` and `fix/recovery-correctness`. That merge is the `tmp/ui-integration` worktree. It has not been merged into the feature branch.

## Commits

| Commit | What changed |
|---|---|
| `9deb77a` | ui-api: scripted sessions and their checks are labelled simulated. Outcome text lists each field once. Statuses are accurate. |
| `cd86548` | ui: Simulated and Real pills, approve and decline wired to `/api/ui/autorun/*`, quiet steps grouped, error pages with back and retry, first-run cards |
| `d0ada3c` | ui: observed side effects are titled by what left the system. Held-back steps show as "left in place". Irreversible steps no longer offer "Undo only". |
| `d0f720e` | ui: Start live task sends `reuse:true` and shows the reused-computer note and any agent start errors |
| `0e866e2` | ui: steps that were never checked read "Outcome not observed" instead of "Irreversible" |
| `bacb1dd` | `scripts/founder_demo.py`: checks keys, resets the store, makes a clean data folder, takes independent store snapshots and diffs them |
| `df08717` | simulator: keeps going after a refused step, as the real executor does, and holds back only the steps that depend on it |
| `2a28b36` | `ui-evidence/`: capture scripts, before and after screenshots, facts files, this document |
| `9070bb6` | live `computer.*` steps are titled by the change the store read showed, or by the recorded click — not by the model's sentence (found on real runs) |
| next three | ended live runs disable Pause/Stop with a reason; the long toolbar status clips to one line; an empty preview no longer prints "null" |

## Test evidence

- `fix/ui-demo`: `python -m unittest discover -s tests` ran 500 tests, all OK. New: `tests/test_ui_honesty.py`, which covers the simulated tier, the C2 rewind succeeding, the rewritten evidence wording, simulator parity, banner dedupe, statuses, titles, side effects, unobserved steps and grouping.
- Merged build (`tmp/ui-integration` @ `b0e0d4b`): ran 568 tests, all OK.
- Playwright (Chromium, 1440×900): `capture.py` exercises the simulated workflows. `capture_live.py` exercises approvals and grouping. Page text is saved to `before/facts.json`, `after/facts.json` and `after/facts-live.json`. No page errors were seen.

## Screenshots (before → after)

| # | Screen | Before | After |
|---|---|---|---|
| 01 | Empty sessions list | blank table | first-run cards: "Simulated scenarios" or "Start a live task" |
| 02 | Demo page | said the scenarios were real agent sessions | every card is chipped "Simulated"; the intro says they are scripted |
| 03 | Shopping workspace | looked like a live session | top bar shows "SIMULATED · NO REAL SITE"; live controls are disabled with a reason |
| 04–05 | Inspector #07 | "STORE · SERVICE Match", which looked like a real API check | "Verification evidence (simulated)": the script's values, nothing was contacted |
| 06–09 | Rewind to C2 (the recommended path) | **failed**: the banner read "Not undone: Deliver to is back to Head office; … Cart total is back to —" | succeeds: "Simulated restore of C2 — simulated checks match"; each field appears once; #07 is undone |
| 10–12 | Selective rollback | toolbar wording was the same as a checkpoint rewind | "Selective rollback · undid #…"; the timeline pill reads "↶ UNDID #…" |
| 13 | Irreversible preview | — | "Cannot be undone automatically" / "Left in place" |
| 13b | New conflict scenario | — | refused step → Partially restored; only the address is still in effect, and the independent paper fix is undone |
| 14 | Sessions list | stale "running" and "queued" | finished / interrupted / needs approval / simulated |
| 15 | Unknown session | raw error | "Session not found", with Back to sessions and Try again |
| L01–L02 | Live-shaped history | one row per click and scroll; reasoning used as titles | "4 steps with no change to the app" groups (they expand); titles state the action |
| L03 | Decline | not wired | POST reaches the real server, and its refusal is shown ("no longer waiting for you") |
| L04 | Approve | not wired | step approved, agent resumes |
| L05 | Email side effect | "only read from the page" | "Side effect: Email to …" — Irreversible, "reached the outside world" |

**Caveats on L01–L05.** The session is a UI test fixture written by `seed_ui_fixture.py`. Its title starts with "[UI test fixture]". No Maritime computer ran it. The held step is injected by intercepting `GET /api/ui/autorun/status`. Because of that, the toolbar says "waiting for your approval" while the status pill, which is computed on the server where nothing is running, says INTERRUPTED. That mismatch comes from the interception, not from the product. Decline was sent to the real server. Approve was intercepted.

## Real Maritime runs (read-only)

The live agent ran five real S1 runs. Each used a real Maritime computer, the `z-ai/glm-5.3-flash` model and an isolated Northwind store reached through a tunnel. All five made the 4/4 requested cart changes. Each produced one procurement email, recorded as irreversible. None placed an order or a payment.
`real/` holds screenshots of run r5 (`1860fc32…`). They were taken from a **sqlite backup copy** of that data, on a server started with no Maritime, OpenRouter or store keys. Nothing in these screenshots touched the computer or the store.

| Shot | Shows |
|---|---|
| R01 | sessions list: five runs marked "finished" and "Real session" |
| R02 | 19 real steps. Three groups of no-change steps are collapsed. Four rows show the observed cart changes (Pens 5 → 12, Paper 10 → 6, Shipping → Next-day, Address → Warehouse B), and the email row is **Irreversible**. Pause/Stop are disabled because the run ended. |
| R03 | step #06 inspector: the before and after values read from the store; the model's sentence is under "Agent's reasoning (not verified)" |
| R04 | the email: "An earlier step caused this … ", no inverse operation, compensation options only |
| R05 | recovery preview to "Before the task". **Not representative.** My offline copy has no store connector, so it says the four changes "cannot be undone automatically". It is honest about that, but on the real server the same four steps can be restored. The live agent will run the real rewind on r5; that report replaces R05. |

Running the UI against real data exposed problems that the fixtures did not, and they are fixed above. Raw reasoning was being used as step titles on `computer.*` steps. Pause/Stop stayed enabled after a run had finished. A long toolbar status covered the tabs.

## What is still simulated (and labelled so)

- All four demo scenarios (`shopping`, `workplace`, `irreversible`, `conflict`). They are hand-written fixtures in `demo/scenarios.json`, run by `demo.Recovery`. Every check they produce is stored with tier `simulated` and shown as "Sim. match" / "Simulated: …". No website, API or account is contacted.
- The "Approved by a person (Dana Reyes)" note in the irreversible scenario is scripted, and the UI says so.
- The approve path in the screenshots (see the L-series caveat above).

## Remaining limitations

1. **Real recovery not yet captured.** The real runs are in `real/` (read-only). No rewind has been run on a real session yet. The live agent will run one on r5. Until then, the restore step of the demo has only been run against the simulated scenarios.
2. The demo scenarios still run on Time Machine's own simulator, not the real executor. Parity was improved: the simulator now continues past a refused step and holds back only the steps that depend on it.
3. The approve and decline UI has only been checked against an intercepted held step. No real held step has been tested yet.
4. "Outcome not observed" needs the `unobserved` class from `undo.py`, which is on `fix/recovery-correctness`. Until that branch is merged, unprobed steps fall back to the UI-side check.
5. The live agent does not finish every task. A run can end "incomplete" or "interrupted". The UI now says so instead of showing "running".
6. Not addressed (out of scope or owned elsewhere): the draft-branch issue in compare (T5), responsive layout (E4), Settings still opening `/classic`, and the coupon → order dependency (R3).
7. **Branches are not merged into `feature/recovery-runtime-v2`.** `tmp/ui-integration` is a throwaway worktree.

## Five-minute founder demo

**Before the meeting (about 10 min):**

```powershell
python scripts/founder_demo.py check
```
```powershell
python scripts/founder_demo.py prepare C:\tm-demo
```
```powershell
$env:TIME_MACHINE_DATA="C:\tm-demo"; $env:NO_BROWSER="1"; python server.py
```

`prepare` resets the Northwind store to its seed cart, saves `film/evidence-0-seed.json` (read directly from the store's admin API), and adds two backup sessions that are clearly marked **Simulated**.

**0:00 — The real task.** Open the dashboard; the first-run cards appear. Click **Start live task** with the restock task (pens 5 → 12, paper 10 → 6, next-day shipping, delivery to Warehouse B). Point out the **REAL SESSION** pill and the Maritime computer in the live pane.

**1:00 — Recorded actions and their consequences.** As it runs, the history fills. The clicks and scrolls that change nothing collapse into "N steps with no change to the app". Each step that changes the cart gets a Reversible row with its before and after values. Open one step in the inspector: the values were read back from the store, not taken from what the agent said.

**2:00 — An unwanted change, and an irreversible one.** The address change to Warehouse B also emails procurement. That shows up as its own row: "Side effect: Email to procurement@…", **Irreversible**. Say plainly: we observed it, and it cannot be taken back. (If the agent stops for approval, show the approval card here and Decline it, then Approve it.)

**2:45 — Independent "before".**
```powershell
python scripts/founder_demo.py snapshot 1-after-task
```
```powershell
python scripts/founder_demo.py diff 0-seed 1-after-task
```
The diff shows the changed cart fields and one new outbox entry, read directly from the store. Time Machine's own records are not involved.

**3:15 — Recovery preview.** Click **Rewind** to the "Before the task" checkpoint, or Shift-click the quantity and address rows for **Selective rollback**. The preview lists "Can be restored" for each step and puts the email under **Left in place / Cannot be undone automatically**. Nothing is promised for it.

**3:45 — Run it.** Progress runs step by step. The report says "Restored to …, except 1 irreversible action that stays", and the expected-vs-actual table shows source **STORE** (a real read), not SIM.

**4:15 — Independent "after".**
```powershell
python scripts/founder_demo.py snapshot 2-after-recovery
```
```powershell
python scripts/founder_demo.py diff 0-seed 2-after-recovery
```
The cart fields match the seed. The one remaining difference is the outbox email. It was already sent, and the UI already said so.

**4:45 — Close.** Show the sessions list: the live run with its real status, next to two sessions tagged **Simulated**. Optionally open the *conflict* scenario report: when a step is refused, the UI says "Partially restored" and does not claim success.

**If the live agent fails on the day:** go straight to the simulated shopping scenario, rewind to C2 and selective rollback. Say out loud that it is simulated; the UI also says so on every screen. Do not run the snapshot steps against it, because the store was never touched.
