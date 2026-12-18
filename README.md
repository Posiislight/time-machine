# Time Machine for Maritime

**Rewind an AI agent's work safely. Undo what can be undone, keep what can't, and never repeat an action that already happened.**

Agents don't just think, they act: they archive emails, send messages, move meetings. When one fails halfway, "just restore a snapshot" is not enough. A snapshot can bring back a machine, but it cannot unsend an email. Time Machine records every step an agent takes on a Maritime computer, shows exactly what a rewind would change *before* you do it, and keeps a ledger of everything that reached the outside world.

▶ **Demo:** a 73-second video, shared separately. It shows both scenarios below on a real Maritime computer.

## What it does

1. **Snapshots every step.** Each step an agent takes on a Maritime computer or sandbox becomes a checkpoint.
2. **Previews a rewind.** Pick a moment on the timeline and see *Comes back* and *Stays as it is* before committing.
3. **Rewinds what can be undone.** Archived emails return to the inbox, calendar events are removed.
4. **Keeps what can't be undone.** Sent emails stay sent. They stay on the record in every later branch, and re-running the same operation is refused, so nothing is sent twice.
5. **Refuses to guess.** If an action's outcome is uncertain (the call timed out, the response was lost), rewinding is blocked until it is reconciled with evidence.
6. **Leaves a receipt.** After a rewind you get a new, recovered branch showing each action as *undone* or *done (kept)*.
7. **Reads before and after.** A *probe* reads exactly what an action will change before it runs, and again afterwards. Undo writes the stored "before" back through the app's own API, then reads again and records, per value, whether it matches.
8. **Undoes one action at a time.** Selective undo takes one action plus the later actions that depend on it, newest first, without rewinding the whole session. If a value has drifted since it was recorded, the undo stops and asks.
9. **Says how sure it is.** Every piece of evidence names its source: *Confirmed by Google Gmail / Calendar / Sheets* or *Confirmed by Northwind Supply* (read through the app's API), *Shown on the page* (read from the screen, never called verified), or nothing (no probe).

## Demonstrated on real apps

Both ran on a Maritime computer (remote desktop) with a real Google account, with results checked independently of the screen recording:

- **Gmail:** the agent archives 10 promotional emails and sends 2 follow-ups, then fails. Rewind returns all 10 to the inbox; the 2 sent follow-ups stay in Sent and are not re-sent.
- **Google Calendar:** the agent books 3 meetings and emails a notification. Rewind removes all 3 meetings; the notification stays sent.

The failure in the Gmail scenario is staged, and is labelled as such in the video.

## Flash-sale demo (the main demo)

An agent makes 17 mistakes across five American commerce apps that share one backend; Time Machine shows the history, previews the rewind, reverses the work while keeping a warehouse worker's independent change, verifies it, then runs a corrected branch. Everything is simulated: no email, payment, supplier order or storefront is ever contacted, and the agent is a fixed script, not a model.

**Run:** `python server.py`, then open `http://127.0.0.1:8765/#/lab`.

**Reset:** the red **Reset demo** button in the left rail. State lives in `flashsale.sqlite3` in the data folder; no manual cleanup is needed.

**Show it:**

1. *Objective*: read the instruction, press **Start disaster scenario**.
2. *Agent execution*: watch 17 mutations commit (one human change, 5 Newark units damaged, lands after #8).
3. *Operations dashboard* and the five application views: 13 deviations, $41,600 exposure.
4. *Execution history*: open event #7, choose the initial checkpoint, **Preview rewind to this checkpoint**.
5. *Rewind*: check the plan and the preserved human change, **Confirm rewind**. The optional "inject a failure" list shows an honest halt and a safe retry.
6. After **Recovery verified**: Newark 195 available and 5 damaged, Los Angeles 300.
7. *Alternative branch*: create it, run it.
8. *Comparison*: 13 deviations against 0.

**Presentation mode** (left rail) walks the same eight phases.

**Tests:** `python -m unittest discover -s tests`, and `python tests/e2e_flashsale.py --runs 3` for the browser run (needs `pip install playwright && playwright install chromium`).

The flash-sale lab has its own ledger in `flashsale/`; it does not yet share the session/gate ledger used for live agents.

## Run it

No third-party packages. Python 3.11+.

```bash
cp .env.example .env     # add MARITIME_API_KEY for live Maritime sessions
python server.py         # http://127.0.0.1:8765   (Windows: double-click start.bat)
python -m unittest discover -s tests -v
```

`OPENROUTER_API_KEY` is only needed for the older GLM file-agent demo. Everything about sessions, the ledger and rewind works without a model key.

To reproduce the Gmail and Calendar scenarios on your own Maritime computer, set `TM_COMPUTER` (computer id) and `TM_EMAIL` (the Google account signed in on it) and see `scripts/film.py`. Test emails go only to that account.

### Google (Gmail, Calendar and Sheets probes)

1. In Google Cloud, for your **test** Google account, enable the Gmail, Calendar and Sheets APIs and create an OAuth client of type **Desktop app**.
2. Put `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` in `.env`, then run `python scripts/google_auth.py` and paste the refresh token it prints into `.env` as `GOOGLE_REFRESH_TOKEN`.
3. For the spreadsheet scenario, also set `TM_SHEET_URL`.

### Northwind Supply (demo store)

```bash
python -m store.app      # set STORE_ADMIN_TOKEN first; STORE_DATA chooses where the cart is saved
```

Set `STORE_URL` and `STORE_ADMIN_TOKEN` in `.env` so Time Machine can probe it. The agent's browser runs on a remote Maritime computer, so the store must be reachable from the internet for the live story. Then run `python scripts/store_demo.py store1`, `store2` and `store3`.

### Page tier

`python scripts/page_demo.py page1` then `page2` adds and selectively undoes a todo on a site with no integration. It needs an **Android** Maritime computer, because `ui_tree` is Android-only.

### Agent recovery runtime (MCP proxy)

Time Machine can sit between an agent and its MCP servers. Every tool call is classified, checked against policy, recorded *before* it is forwarded, and settled after.

1. `python connections.py init`, then edit `connections.json` (kept out of git; owner-only where the OS allows): put your Maritime key in the `Authorization` header and add any other MCP servers under `upstreams`.
2. Set `TIME_MACHINE_TOKEN` in `.env` to a long random string so agent configs survive restarts, then run `python server.py`.
3. Point the agent at Time Machine instead of the server. `POST /mcp` requires the `X-Local-Token` header. For Claude Code:

```bash
claude mcp add --transport http time-machine http://127.0.0.1:8765/mcp --header "X-Local-Token: <your TIME_MACHINE_TOKEN>"
```

What happens to each call:
- **Reads** pass straight through.
- **Sends** wait 20 s by default (`policy.hold_seconds` in `connections.json`) before they are forwarded; cancel them in that window.
- **Payments**, **exact repeats of irreversible actions**, and **actions on something with an uncertain outcome** return "Waiting for approval" until you approve them in the dashboard (open the session; the request is at the top).

#### Undo for any connected app

For a tool it has no built-in knowledge of, Time Machine looks at the app's own tool list. It finds the read that matches the action (`update_ticket` → `get_ticket`), reads the object before and after, and works out the way back:

- **Edits** put back only the fields that changed.
- **Pairs** use the opposite tool: label/unlabel, archive/unarchive, close/reopen, assign/unassign.
- **Creates** are deleted, unless someone has changed the object since.
- **Deletes** are restored with the app's restore tool. Without one the object is recreated, and the result is *Partially restored* (new id; comments and history are lost).

Every undo is read back. Someone else's later change is never overwritten. A way back that was worked out like this needs a person's approval. An undo never sends, publishes or pays.

What it can't do: an action whose app offers no matching read, or no tool that puts the value back, is reported *Unsupported*. `python tests/test_scenarios.py` prints every scenario it is tested on.

Optional settings for each server in `connections.json`:

```json
"tracker": {"url": "https://example.com/mcp",
  "capture": true,
  "recover": {"issue_write": {
    "read":  {"tool": "issue_read",  "args": {"id": "{{args.id}}"}},
    "write": {"tool": "issue_write", "args": {"id": "{{args.id}}", "title": "{{before.title}}"}}}}}
```

- `recover` declares the read and the way back when names don't give them away. A declared undo needs no approval, and the action is refused if its earlier value can't be read.
- `capture: false` turns off the extra reads (two per changing call).

#### Undo for shell commands on a Maritime computer

Add `"shell_undo": true` to the `maritime` entry. Files under `/data` and `/home/desk` are then recorded around each `run_shell`, and a person can put them back. It is off by default because it adds about 3 seconds to each command (measured on a live computer).

- Earlier contents stay on that computer, in `/data/.time-machine`. Time Machine stores only paths, sizes, modes and a short hash.
- Plain file commands (`rm`, `mv`, `cp`, `mkdir`, `sed -i`, `echo > file`) can be *Confirmed restored*. Anything else is at best *Partially restored*: network calls, installs and running programs are not undone, and the report says so.
- Caches, browser profiles, `node_modules`, virtual environments and files over 50 MB are not kept. If one changes, the report names it (caches and browser profiles change by themselves and are ignored).

#### Undo tools for the agent

The agent also gets `time_machine_list_actions`, `time_machine_preview_undo` and `time_machine_request_undo`. It sees only its own session and can't approve its own request: a person presses **Approve** in the dashboard, the agent repeats the call, and the undo runs only if it is still exactly what was approved.

The server answers only on 127.0.0.1:8765. Every POST (including `/mcp`) needs the `X-Local-Token` header; GETs are limited to local requests by Host check.

| Method and path | Body or query | What it does |
|---|---|---|
| `POST /mcp` | MCP JSON-RPC | The proxy endpoint the agent connects to |
| `POST /api/effect/approve` | `{session, effect, decision: "approve" or "deny"}` | Approve or deny an action that is waiting |
| `POST /api/effect/cancel` | `{session, effect}` | Cancel a held send before it is forwarded |
| `POST /api/recovery/plan` | `{session, checkpoint}` or `{session, effects}` | Build the recovery steps and a receipt |
| `POST /api/recovery/run` | `{session, receipt, approvals?, checkpoint}` or `{..., effects}` | Run the planned steps; steps from inference or an AI model need their approval listed in `approvals` |
| `GET /api/session/continuation` | `?id=<session>` | The summary note the agent receives after a recovery |
| `GET /api/patterns` | none | Learned recovery patterns |
| `GET /api/patterns/export` | none | Export the patterns |
| `POST /api/patterns/import` | `{items}` | Import patterns |
| `GET /api/connections` | none | Configured upstreams (without secrets) |

| `GET /api/ui/session`, `/api/ui/action`, `/api/ui/compare` | `id`, `effect`, `a`, `b` | Read models for the dashboard |
| `GET /api/ui/rollback/preview` | `id`, `checkpoint` or `effects=a,b` | Rollback plan and view |
| `GET /api/ui/audit` | `id` | Audit log for a session |
| `POST /api/ui/recovery/accept`, `/handoff` | session, note | Accept a discrepancy or hand a failed step to a person |
| `POST /api/ui/irreversible/ack` | `{session, effect, note}` | Acknowledge an irreversible action without compensation |
| `POST /api/ui/branch/activate` | `{session, name}` | Make a branch active and queue its instructions |

### Dashboard and demo mode

Open `http://127.0.0.1:8765/`. `#/demo` replays recorded scenarios (workplace, email) as sessions marked "[Demo]". Rollbacks on demo sessions run in a local simulator: no network calls and no real accounts are touched. Compensation approval is only ever a named person typing their name and pressing a button.

To undo, call `/api/recovery/plan`, review the steps, then `/api/recovery/run` with the receipt.

Each step ends in exactly one state:

| State | Means |
|---|---|
| Confirmed restored | read back from the app and matched |
| Reported successful | the app said it worked; nothing could be read back |
| Partially restored | some things reversed, others not |
| Conflict detected | someone changed it since; nothing was touched |
| Failed | the app refused or the values didn't match |
| Uncertain | no way to tell (timeout, unreadable) |
| Irreversible | sends, payments and similar: kept on record |
| Unsupported | no way back was found, or the earlier state wasn't kept |

After a recovery, the agent's next tool result starts with a short note saying what was reversed. **The agent's own memory is never rewound.**

Gate overhead measured on the dev machine (Windows): p95 about 3 to 4 ms against a 20 ms target.

### Live checks (to run by hand)

- [ ] A Claude Code agent through `/mcp` in front of Maritime: one `write_file` then undo (expect *Confirmed restored*), one `computer` action kept as unknown, one staged send cancelled.
- [ ] One Google action through a Google MCP server, undone with approval.

## How it works

```
agent / script ──► SessionRunner ──► resource adapters (Maritime computer, sandbox, logical state)
                       │
                       ▼
         SQLite: immutable checkpoints · append-only events · lineage-wide action ledger
                       │
                       ▼
       rewind preview + receipt ──► new recovered branch (originals untouched)
```

- `sessions.py`: checkpoints, event log, external-action ledger (pending / unknown / completed / not completed / undone), rewind preview and receipt, acknowledgement, blocking on uncertain effects.
- `session_runner.py`: wraps caller-provided adapters; an action is written to the ledger *before* it is attempted, with a unique operation key.
- `workspace.py`: records actions on a Maritime computer, with a probe and/or an undo recipe, and runs recipes in short batches (long ones can time out).
- `probes.py`, `google_api.py`, `store_probe.py`, `page_probe.py`: probe adapters. Each one reads a flat `{key: value}` snapshot (capped at 200 keys and 256 KB) and, where the app allows, restores it.
- `recorder.py`: reads before, writes the ledger before dispatch, reads after, then records what changed.
- `undo.py`: classifies each action (reversible, conditional, irreversible, unresolved), links dependent actions, previews an undo with a receipt, runs it newest first and verifies every value against the stored "before".
- `sandboxes.py`: Maritime sandbox adapter; a checkpoint saves a real snapshot and a rewind starts a new sandbox from it.
- `static/ui/`: the dashboard at `/` (plain ES modules, no build step): sessions, workspace, rollback preview, selective rollback, recovery progress and outcome, irreversible actions, branches and comparison. `static/index.html` (v1) stays at `/index.html` and `static/classic.html` at `/classic`. `extension/`: a small Chrome/Edge launcher.
- `video/` and `scripts/film.py`: how the demo video was filmed and cut.

## Honest limits

- **Page-tier undo still replays clicks; Google and store undo use their APIs.** Click replay depends on page layout and screen coordinates. A native snapshot/restore of a whole computer from Maritime would remove most of that fragility.
- **The page probe works on Android computers only** (`ui_tree` is Android-only). Maritime doesn't document the `ui_tree` response, so the parser was built against a fixture written from the docs, not a captured response.
- **Not yet run live:** the probe-based `film.py` steps, `store_demo.py` and `page_demo.py` compile and their engine paths are tested, but they have not been run against a real computer since probes were added.
- **The MCP proxy only sees calls that go through it.** An agent that also talks to a server directly bypasses Time Machine.
- **Maritime-hosted agents can't reach the proxy yet.** It listens on 127.0.0.1 only.
- **Not yet run live:** the proxy against a real Claude Code agent and Maritime, the staged-send cancel, and approved recovery through a real Google MCP server. The checks are listed above and haven't been done.
- The ledger uses SQLite WAL with synchronous=NORMAL for speed: it survives app crashes, but a power loss can drop the last few writes.
- A recovery attempt that ended "not started" (for example connection refused), or that was reconciled as not completed, can simply be retried: the next run calls the tool again under a fresh operation key. An attempt whose outcome is still uncertain (for example a timeout) blocks retries for that action until it is reconciled.
- Unverified: whether a restored sandbox resumes memory or only disk, snapshot limits and rate limits. Snapshots accumulate and may be billed until removed.
- Reconciling an uncertain action *by hand* uses evidence the user supplies. Probed actions settle from a stored read instead.
- The server is built for one person on one computer (loopback only, per-run token, one shared SQLite file). The local database is not encrypted; don't capture passwords or payment credentials into session state. Do not expose it on a public network.
- 343 tests cover persistence, corruption rejection, path boundaries, the ledger, rewind rules, probes, selective undo, verification, the store and the HTTP layer, mostly against simulated transports. Live behaviour was verified by hand on a real Maritime computer and sandbox in November 2026. The browser extension has not been tested in Chrome.

## Proposal

Make "rewind with a ledger" a first-class Maritime feature: native computer snapshot/restore, an action ledger that agents write to before acting, and a rewind preview and receipt in the product. This repository is a working prototype of the part that matters: the recovery engine, which keeps its guarantees regardless of how restoration is done.

### If this were hosted

It would need real sign-in and per-user data, per-user Maritime keys stored encrypted instead of in `.env`, proper sessions instead of the loopback check and local token, snapshot clean-up and cost limits, and rate limiting. None of that changes the recovery engine.
