# Time Machine: pre-demo and independent-user audit

19 December 2026. Private: the repo is public, so do not commit this file.

**What was audited:** commit `7879fa3` on `feature/hosted`, which is what Maria would open at https://time-machine-rewind.vercel.app (Vercel in front of the Render service `time-machine-uac5`). The live front-end files match that commit. The main checkout is on an older branch (`feature/recovery-runtime-v2`) and was not audited.

**How:** I read the code, ran the 768 existing tests (all pass), and walked through the app in a browser. Probes ran on keyless copies and checked the stored state, not the screen messages. No application code was changed.

---

## A. Overall readiness

### CONDITIONALLY READY

Do not send the link and password as they are tonight. The fixes are specific and small.

| Level | Today | Why |
|---|---|---|
| Controlled demo, you driving | **Yes, on one path** | The flash-sale lab, rewound to the first checkpoint, is correct from start to finish. Avoid the later checkpoints (H1). |
| Safe to share | **No** | The one password also opens your Maritime account, your model credit and your Shopify store (C1). |
| Independent exploration | **No** | Needs the P0 fixes and most of P1. |

**The core holds up.** Across every rewind, kill and failure tested, recovery never overwrote a person's change, never re-sent or re-paid anything, and never marked an irreversible action as undone. The problems are in access, in a few untrue messages, and in guidance.

---

## B. Findings

### Critical

**C1. The login is all or nothing: Maria's password gives her control of your accounts**
- **Component:** `hosted.py`, `server.py` (`gate`, `/api/live/*`, `/api/settings`, `/mcp`), `uiapi.py`
- **Problem:** there is one role. Anyone signed in can:
  - list your Maritime computers, take a screenshot of any of them, get a control link to one, and click on it. This includes the computer signed in to Shopify.
  - create computers without limit, and start agent runs on your OpenRouter credit with no overall cap.
  - overwrite your saved API keys and model.
  - receive the permanent `/mcp` token from `/api/state`. It works without a login, and changing the password does not cancel it.
- **Evidence:** I ran the hosted server with a fake Maritime connection. All of the computer calls returned 200, and 25 of 25 create requests went through. Render has the Maritime, OpenRouter and Shopify keys set. I did not try this on the live site.
- **Impact on Maria:** an ordinary click ("Start live task") spends your money. A curious one reaches your store admin.
- **Fix:** a showcase mode on the shared host that allows only the simulated features and refuses everything else, with no real keys on that host. Run live tasks from your own machine.
- **Trap:** keys saved through Settings are stored on the Render disk in `/var/data/settings.json` and **override** Render's environment page. Deleting a key in Render is not enough if it was also saved there (tested).

### High

**H1. Rewinding the lab to any checkpoint except the first reports success while the damage remains**
- **Component:** `flashsale/service.py:97-100`, `flashsale/scenario.py:120-148`, `static/ui/lab/branch.js:43,68`
- **Problem:** the restore itself is right. "Marketing staged" really was a damaged state. The messages are wrong:
  - the dashboard shows a green "Operations restored".
  - the corrected run assumes a clean start, so it finishes with faults.
  - "Nothing was published, queued or sent" is fixed text.
- **Evidence (reproduced twice):** after rewinding to `cp-004`, the health says "restored" with 12 failing checks on the same screen. The corrected run then ends with 7 faults, including a 23.5% discount, 440 units reserved and the old banner still live.
- **Also:** after delivering the 12,000 emails and rewinding, the same "nothing was sent" text appears.
- **Impact on Maria:** the lab offers six checkpoints. Picking another one shows a recovery product claiming a recovery that did not happen.
- **Fix:** work these messages out from the actual checks. Only offer the corrected run from the first checkpoint, and say why for the others.

**H2. The live-task card promises undo that most sites do not have**
- **Component:** `static/ui/screens/demo.js` (`customTask`), `probes.py`
- **Problem:** the card says it "records every action so you can rewind it". That is true only for sites with a connected probe. On the hosted copy that means Shopify only, because the Northwind store is not configured there. The example task names `northwind-supply.com`, which has no working site.
- **Evidence:** I ran a task on an ordinary site with a fake computer and model. Recorded steps: 2. Steps that could be undone: 0.
- **Impact on Maria:** she tries her own task, presses rewind, and nothing can be undone.
- **Fix:** hide the card in showcase mode. Elsewhere, name the supported sites and change the example.

**H3. Every visitor shares one world**
- **Component:** `server.py` (`flash()`, one session store per data folder)
- **Evidence:** visitor B's reset wiped visitor A's run. A's screen then stayed on "Rewinding… 5 of 17". All sessions are visible to everyone.
- **Impact on Maria:** you or a colleague of hers opening the link can destroy her run halfway through.
- **Fix:** give each browser its own data folder through a visitor cookie. Until then, nobody else should use the link while she might be on it.

**H4. A server restart during recovery leaves a session stuck on "Recovering"**
- **Component:** `uiapi.py:322-326`
- **Evidence (reproduced):** I killed and restarted the real server mid-rewind. The session still said "Recovering", with no job and no report. The data itself was correct. Starting another rewind usually clears it, but not if every step had already been undone.
- **Impact on Maria:** only if the host restarts or you deploy while she is using it.
- **Fix:** at startup, close unfinished recoveries as "interrupted". The lab already handles this properly.

### Medium

| # | Problem | Evidence | Impact on Maria | Fix |
|---|---|---|---|---|
| M1 | **No orientation.** The login page is a bare white password box. The first screen is a Black Friday brief that never says what Time Machine is. | Walkthrough | She has to work out the product herself | One-line explanation on both, plus "start here" |
| M2 | **The guided path is hidden.** "Presentation mode" is off by default. At 1280 px wide its Back and Next buttons run off the right edge. | Screenshot at 1280×720 | She misses the guided route | On by default, let the bar wrap |
| M3 | **The main demo skips two headline features.** It has no selective rollback, and the irreversible email only happens if she finds "Release dispatcher" in Marketing. | Walkthrough, lab code | She may finish without seeing either | A "what to try next" panel after Comparison, linking the two scenarios that show them |
| M4 | **Scenarios open without a story.** A dense workspace appears with an empty centre, and nothing says what the agent did wrong. | Walkthrough | She does not know what to fix | A short "what went wrong, try this" banner per scenario |
| M5 | **The agent's step list redraws itself 2 to 3 times a second**, replaying a fade-in each time. | Same row rebuilt 11 times in 5 s; rows nearly invisible in my screenshots | Likely flicker on the first live moment. My browser pane was in the background, so check it by eye. | Animate only new rows |
| M6 | **The lab menu goes stale.** After a verified recovery, all five apps keep red dots and step 7 still looks locked. | Screenshot; `frame.js` never refreshes the menu | Looks as if recovery failed | Refresh the menu with the top bar |
| M7 | **Settings opens the old dashboard**, with a "LOCAL" badge, API-key form and older demos. | `/classic` | Looks unfinished and exposes key editing | Remove it in showcase mode |
| M8 | **Abort or Pause on the last step breaks the next rewind.** | Reproduced: the next rewind aborts at 0 of 6 | An unexplained failure | Clear the flags when a run starts |
| M9 | **An out-of-date lab preview cannot be confirmed**, and nothing on screen refreshes it. | Probe | Confirm keeps failing | Reload the preview automatically |
| M10 | **"Now (live)" in the preview is not live.** It shows the last recorded value. | Probe: the preview ignored a person's later change. The run itself caught it and left the change alone. | The preview can be wrong | Relabel "Last recorded" |
| M11 | **One unconfirmed action blocks every rewind across it**, and the new screens cannot resolve it. | Probe (`planner.py:115`) | Live sessions only | Add "It happened / It did not" buttons |
| M12 | **The layout does not work on a phone.** | Screenshot at 375 px | Bad if she opens the link from a message | A "best on a computer" notice |

### Low

- **Untrue or leftover text:**
  - "Restored · verified" in the sessions list for simulated runs.
  - "Four scripted stories" when there are three.
  - "Check that it is still running (python server.py)" on the hosted site.
  - The warehouse note always says Newark.
  - "Google Sheets was not contacted" in a ticket-board scenario.
  - "Maritime · connected" only means a key exists.
- **Controls that do nothing:** Archive, the Archived filter, and "Resume agent on main" in simulated sessions.
- **"Fix it yourself" says it keeps the agent paused**, but it does not pause it (`uiapi.py:948`).
- **Live-session issues:**
  - Rewinds add a duplicate "recovered" session.
  - There is no way back to main after activating a branch.
  - Compare leaves out an email that still stands.
  - A rollback can start during a roll forward.
  - The AI-proposed undo fails if the model rewords its answer.
- **Malformed requests drop the connection** instead of returning an error (`server.py:198,311`). No normal screen sends one.
- **Login hardening:** no lockout (12 guesses in 1 second) and no anti-framing header. The 16-character minimum makes guessing impractical.
- **Bright white scrollbars** on the dark screens.
- **Public repo:** no secrets in any pushed commit I scanned. It does include Maritime computer IDs and internal test evidence.

---

## C. Feature verification matrix

| Feature | Status | Evidence |
|---|---|---|
| Recording actions, inputs and outputs | **Verified working** | Completed, failed, pending and unknown stay distinct; arguments and replies kept |
| Side effects | **Partially working** | Right where a probe exists. Elsewhere marked "outcome not observed", which is honest. |
| Timeline order and refresh | **Verified working** | 1,280 writes from 16 threads, order kept. State is read from the database. |
| Checkpoints | **Verified working** | Invalid or foreign checkpoints are refused |
| Rewind, session engine | **Verified working** | Fake-app state matched the preview, through three rewind and forward cycles |
| Rewind, lab, first checkpoint | **Verified working** | 17 of 17 reversed, the person's change kept, all 22 previewed values matched |
| Rewind, lab, later checkpoints | **Partially working** | State correct, success messages false (H1) |
| Recovery preview | **Partially working** | Right unless something changed afterwards (M9, M10) |
| Irreversible actions | **Verified working** | Never marked undone; an identical repeat needs approval |
| Partial failure and retry | **Verified working** | Reported as "2 of 3"; retry runs only what is left |
| A person's later change | **Verified working** | Reported as a conflict, never overwritten |
| Selective rollback | **Verified working** (sessions) | Two picked, two dependents added, the rest untouched |
| Selective rollback in the main demo | **Not implemented** | The lab only rewinds to a checkpoint |
| Branching, lab | **Verified working** from the first checkpoint | 13 faults against 0; original history kept |
| Branching, sessions | **Partially working** | Work continues after a restore, but there is no way back to main |
| Branching where the outside world cannot be restored | **Verified working** | The screen says a branch does not move the site |
| Duplicate or concurrent recovery | **Verified working** through the screens | 6 simultaneous starts gave 1 run; a reused confirmation is refused |
| Restart during recovery | **Partially working** | Data safe. Lab resumes; sessions show "Recovering" (H4). |
| Reset | **Verified working** (lab) | Clean even mid-run, but it resets everyone. Sessions cannot be deleted. |
| Session isolation | **Not implemented** | H3 |
| Login and blocking strangers | **Verified working** | Live site: data and app pages refuse visitors who are not signed in |
| Live agent on Maritime, Shopify undo | **Unable to verify** | Needs your keys and real credit. Your notes of 3 December record 5 of 5 clean runs on Northwind. |
| What is stored on the live site now | **Unable to verify** | I do not have the password |
| Cannot place a real order or payment | **Partially working** | Risky steps stop for approval, but a signed-in visitor can approve them |

**Demo story against your nine steps:** steps 1 to 5, 7 and 9 are strong. Step 6, what cannot be recovered, is optional and easy to miss. Step 8, selective recovery, is missing from the main demo. The preserved warehouse change is the best moment. The agent is scripted, and the first screen says so.

---

## D. Remediation plan

Times are for me doing the work in this session, tests included. They are estimates.

### P0: before sharing

| Task | Time | Why |
|---|---|---|
| **1. Showcase mode:** allow only the lab, scenarios and their recovery screens. Refuse live, Maritime, settings, old dashboard, MCP and raw session routes. Hide those controls. (C1, H2, M7) | 20 to 30 min | Closes every route to your accounts |
| **2. Take real keys off the shared host:** Render environment and `/var/data/settings.json`; new token and password | 10 min, mostly you | Still safe if showcase mode has a gap |
| **3. Truthful lab messages** (H1) | 10 to 15 min | A recovery product cannot claim a false recovery |

### P1: before sharing, in this order

| Task | Time | Why |
|---|---|---|
| 4. A separate world per visitor (H3) | 20 to 30 min | Nobody can wipe her run |
| 5. Orientation: login line, intro, guided path on and fitting, "what to try next", scenario banners (M1 to M4) | 20 to 30 min | Biggest gain for using it alone |
| 6. Step-list redraw and stale menu (M5, M6) | 10 min | Both undercut the key moments |
| 7. Recovery edge cases: stuck "Recovering", leftover abort, old preview, "Now (live)" label (H4, M8 to M10) | 15 to 20 min | Removes unexplained failures |
| 8. Phone notice (M12) | 5 min | She may open it from a message |

### P2: polish

Wrong text, controls that do nothing, scrollbars, anti-framing header, errors instead of dropped connections, computer IDs in the repo. About 20 min in total.

### P3: after the demo

Resolving unconfirmed actions (do this first if you plan to show a live run), returning to main, duplicate sessions, rollback during roll forward, AI-undo wording, a phone layout, and selective rollback inside the lab. No architecture rewrite is needed.

**If time runs short:** do P0 plus task 5, and keep everyone else off the link.

---

## E. Release checklist

**Access**
- [ ] Showcase mode is on for the shared host
- [ ] Maritime, OpenRouter and Shopify keys are gone from Render
- [ ] `/var/data/settings.json` is gone, or holds no keys
- [ ] `TIME_MACHINE_TOKEN` and `TIME_MACHINE_PASSWORD` are new
- [ ] Signed in, `/classic` and "Start live task" are unavailable
- [ ] No sessions of yours appear in the list

**Run it once on the live link, in a private window**
- [ ] Sign in, start the disaster, see the damage
- [ ] Rewind to the first checkpoint: verified, red dots clear
- [ ] Create the branch and run it: 0 deviations
- [ ] Rewind to a later checkpoint: the remaining damage is stated plainly
- [ ] Release the emails, then rewind: 12,000 kept on record
- [ ] Play all three scenarios through to their reports
- [ ] Two browsers at once do not affect each other
- [ ] Refresh halfway through the agent run and the rewind
- [ ] Watch the step list for flicker

**Before sending**
- [ ] Reset the demo; deploy nothing after this point
- [ ] Render shows the service as live
- [ ] Send the password separately from the link
- [ ] Tell her: use a computer, about 5 minutes, the agent and apps are simulated
- [ ] For the meeting: your own copy for any live task, and the 73-second video as a fallback
