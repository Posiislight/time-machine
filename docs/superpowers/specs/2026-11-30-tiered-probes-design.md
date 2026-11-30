# Tiered probes: before/after capture, selective undo and labelled verification

Status: draft for review · 2026-11-30

## Why

Time Machine will be shown to Maritime's CEO and CTO. The Time Machine 2.0 designs (`design/time-machine-2.fig`) show before/after values, undo of a single action with its dependents, and "verified" results. The backend can't back any of those claims today:

- Undo replays recorded clicks at fixed screen positions (`scripts/film.py`, `workspace.undo_recorded`).
- Nothing reads state before an action.
- Evidence is a sentence written by a person or script after the fact (`Sessions.reconcile`).
- Rewind undoes every completed effect that has a recipe, all at once. Effects aren't linked to each other.

This work makes those claims true. It also makes them honest about how sure they are. Every value shown must come from a stored read, and every "verified" label must name where the check came from. The pitch to Maritime is: *we tell you how sure we are, and why.*

## Goals

1. **Before/after capture.** Before an action runs, Time Machine reads exactly what the action will change and stores the result as the "before" value. It reads the same thing again afterwards and stores the "after" value.
2. **Evidence source on every claim.** Each read has a source tier, and that tier becomes the label shown with any evidence.
3. **Dependency-aware selective undo.** Undo one action plus the later actions that depend on it, newest first, without rewinding the whole session.
4. **Verified undo.** After undoing, re-read and compare against the stored "before" value. Record the result, per value, with its source.
5. **Real undo for Google.** Gmail, Calendar and Sheets undo goes through Google's APIs, computed from the stored "before" value instead of replaying clicks.
6. **Three demo scenarios:**
   - the existing Gmail, Calendar and Sheets runs on a Maritime computer;
   - a new shopping store ("Northwind Supply") that matches the story in the designs;
   - any other site, through page reads.

## Non-goals

- UI work. The screens are a separate project that consumes this API.
- Understanding arbitrary sites semantically. Page probes read what a narrow target shows; they don't infer meaning.
- Automatic compensation for irreversible actions, such as sending an apology email. This work flags these actions and blocks on them; it doesn't fix them.
- Multi-user sign-in, encrypted per-user keys, or production hosting of Time Machine itself.
- Selective restore of a VM or sandbox snapshot. Whole-machine snapshot rewind stays as it is.

## Anti-goals (failure even if it works)

- Showing an undo as verified when the check didn't run, or when it only ran against the page while the label implies more.
- Generating evidence text that doesn't come from a stored read.
- Undoing something whose current value has drifted from the recorded "after" value, meaning someone or something changed it since. Drift must stop the undo and ask a human.
- Breaking the current guarantees:
  - the ledger is written before dispatch;
  - pending or unknown effects block rewind;
  - stale receipts are refused;
  - external effects belong to the lineage and survive branching.

## Constraints

- Python standard library only, matching the existing code. Use `urllib` for Google and the store. No new runtime dependencies; Playwright stays limited to scripts.
- Existing storage: SQLite through `core.Store.db()`. Schema changes are additive, using the existing `ALTER TABLE … ADD COLUMN` migration pattern in `Sessions.__init__`.
- Secrets live only in `.env` and process memory, never in the session database.
- Snapshots must stay small, because they sit inside SQLite rows. Each probe read is capped at 200 keys and 256 KB of JSON; larger reads are refused with a clear error.
- The agent's browser runs on a remote Maritime computer. The store must therefore be reachable from the public internet, not from `127.0.0.1`.
- Maritime computers expose `ui_tree` and `screenshot` through `/api/v1/computers/{id}/actions` (`live.py`). That is the only page-reading channel.

## Approaches considered

| | Approach | Trade-off |
|---|---|---|
| **A (chosen)** | **Tiered probes.** Each action declares a probe with a source: service (Google APIs, the store's API) or page (Maritime `ui_tree`). Before/after values, dependencies, undo and verification all derive from probe reads. | Most work. Every claim on screen is backed by a stored value and a named source, and Google undo stops depending on screen coordinates. |
| B | **Page only.** Every probe reads the screen through `ui_tree`. No Google OAuth. | Cheaper and works anywhere, but nothing can honestly say "confirmed by Google". Undo stays click replay. |
| C | **Service only.** Google and store APIs, no page probes. | Strongest evidence, but other sites get nothing. That loses the tiered story, which is the main argument to Maritime. |

The user chose A.

## Design

### 1. Probes

A **probe spec** is JSON that the caller attaches to an action:

```json
{"source": "gmail", "target": {"query": "label:TM-test"}}
{"source": "calendar", "target": {"calendar": "primary", "from": "2026-11-16T00:00:00Z", "to": "2026-11-17T00:00:00Z", "q": "TM-test"}}
{"source": "sheets", "target": {"spreadsheet": "<id>", "range": "Sheet1!C2:C51"}}
{"source": "store", "target": {"paths": ["cart", "outbox"]}}
{"source": "page", "target": {"computer": "<uuid>", "url": "https://…", "match": {"role": "row", "name_contains": "Paper"}}}
```

A **probe read** returns a flat snapshot `{key: value}`. Keys are stable strings, so snapshots can be diffed and compared across actions. Examples:

- `gmail:msg:<id>:labels` → `["INBOX","TM-test"]`
- `calendar:event:<id>` → `{"summary": "...", "start": "...", "end": "..."}`
- `sheets:<spreadsheet>!C2` → `"Trial"`
- `store:cart:item:paper:qty` → `10`
- `store:outbox:count` → `3`
- `page:<url-host><path>#<role>/<name>` → the element's text or state

Each source has a fixed **tier**:

| Source | Tier | Label |
|---|---|---|
| gmail, calendar, sheets | `service` | "Confirmed by Google <Gmail/Calendar/Sheets>" |
| store | `service` | "Confirmed by Northwind Supply" |
| page | `page` | "Shown on the page" (never "verified") |
| *(no probe)* | `none` | "Not checked" |
| reconcile by a person or script | `manual` | "Reported by <who>" (the existing reconcile path) |

The probe adapter interface lives in a new module, `probes.py`:

- `read(target) -> dict`
- `restore(target, before, current) -> dict | None`: applies an inverse that moves `current` back to `before`. It returns `None` when the source can't restore, as with page probes.
- `reversibility(before, after) -> 'reversible' | 'conditional'`. For example, re-creating a deleted Calendar event gives it a new ID, so that restore is `conditional`.
- `role(key) -> 'state' | 'derived' | 'append_only'` *(builder-check addition; my call)*:
  - **`derived`** keys, such as the store's totals and counts, are recomputed by the service. They are verified after an undo but ignored when inferring dependencies; otherwise every cart action would depend on every other one.
  - **`append_only`** keys, such as store outbox entries, Gmail Sent messages, or anything a service can't delete, can't be restored. See section 2, step 6.

**Page probes never navigate** *(my call)*. `ui_tree` reads whatever is on screen. `target.url` is a guard: if the computer isn't showing that URL, the read fails, and the effect stays `pending` or `unknown`. The caller navigates first, and the URL is also part of the key name.

### 2. Recording an action

`Workspace.do()` and `SessionRunner.act()` gain two optional arguments:

- `probe`: the probe spec described in section 1.
- `depends_on`: a list of operation keys, for links a probe can't see. For example, an email that is sent *because* the address changed.

Flow, which keeps the record-before-dispatch rule:

1. If a probe is given, read it and store the result as `before`.
2. Write the effect as `pending`, together with `probe`, `source`, `before`, `depends_on` and the inverse kind. The inverse kind is `restore` for service sources and `recipe` when an `undo` click list is supplied.
3. Execute the action.
4. Read the probe again and store `after`. Compute `changed` as the keys whose values differ, plus keys that appeared or disappeared.
5. Set the outcome:
   - **Service source with non-empty `changed`:** reconcile to `completed`. Generate the evidence from the diff, for example "Google Gmail: 10 messages lost label INBOX". Its tier is `service`.
   - **Page source with non-empty `changed`:** reconcile to `completed` with tier `page`.
   - **Empty `changed`:** leave the effect `unknown`. The action may not have taken effect yet, so it needs a manual reconcile or a re-check.
   - **No probe:** behave as today, with tier `none` until someone reconciles it manually.

6. **Appended keys become their own effect** *(my call)*. If `changed` contains `append_only` keys, Time Machine records a separate child effect:
   - It has kind `message` when the key is in an outbox or Sent namespace, and `external` otherwise.
   - Its status is `completed`, its tier is the source's tier, and it carries `depends_on` set to the parent's operation key.
   - Its `changed` holds only those keys, and the parent's `changed` drops them.
   - The child is irreversible. The parent stays undoable. For example, the store's address change can be undone, while the "address changed" email it triggered can't.

If the action fails partway, the effect stays `pending`, as it does today. The stored `before` still makes a later undo possible once a human confirms the outcome.

**Caller-run actions** *(my call)*. The scenarios run their own clicks, often over several batches, and call `do` with `actions: None`. For these, steps 4 to 6 run later, in a new operation:

- `settle(session, effect)` → `POST /api/session/settle`.
- When `do` runs the actions itself, it calls `settle` at the end.
- `settle` re-reads the probe up to three times, two seconds apart, until `changed` is non-empty, because Google can lag the UI. If `changed` is still empty, the effect goes to `unknown`.
- Calling `settle` again on an `unknown` effect is the "re-check".

**Manual reconcile of a probed effect** *(my call)* re-reads the probe first, to fill in `after` and `changed`:

- If `changed` is still empty, the effect is `read-only` with tier `manual`, and it can't be selectively undone because there's nothing to restore.
- An effect reconciled as `not_completed` is ignored by dependency inference and by blocking.

### 3. Reversibility class

The class is derived for each effect and returned in the session state:

- **reversible:** the effect was completed with a service source and has a `restore` inverse, and the adapter says `reversible`.
- **conditional:** one of these applies:
  - the inverse is a page recipe, since click replay can't be guaranteed;
  - the adapter says `conditional`;
  - the source is `page`.
- **irreversible:** the kind is `message` or `payment`, or the effect has no inverse. The store's `POST /api/order` and the outbox are irreversible by construction.
- **read-only:** completed, but `changed` is empty.

### 4. Dependencies

These are computed at query time from stored data and never stored separately. Only `completed` and `undone` effects take part; `not_completed` effects are ignored. Effect B depends on an earlier effect A in the same lineage if either of these is true:

- B's `changed` `state` keys overlap A's `changed` `state` keys, meaning B wrote over A. `derived` keys don't count.
- B's `depends_on` names A's operation key. This also covers the child effects from section 2, step 6.

*(My call, after the builder check.)* A read overlap ("B read something A wrote") was dropped. Probes read wide, for example the whole cart, so read overlap would make almost every action depend on every earlier one. Causal links that no write shows, such as "changed the address *because* the quantity was 100", are declared with `depends_on`.

Dependencies are transitive. Session state returns the dependency edges so the UI can draw the graph for screen 06.

### 5. Selective undo

There are two new operations on `Sessions` and `Workspace`, plus HTTP endpoints:

- `preview_undo(session, effect)` returns:
  - `target`;
  - `dependents`: the transitive closure, ordered newest first, each with its class, source, `changed` keys and `before`/`after` values;
  - `drift`: for each effect, the current re-read compared with the recorded `after`;
  - `kept`: the `irreversible` effects in the set. They're never undone. They stay `completed` in the ledger and are listed so the person sees them before acknowledging. *(Decided by the user: acknowledge and continue, the way rewind works. The person must pass `acknowledge: true`, which confirms "these stay as they are"; without it, `undo` is refused.)*
  - `blocked`: true with reasons when any effect in the set is `pending`/`unknown` or has drifted. Irreversible effects don't block;
  - `receipt`: a hash of the plan, the same pattern as `rewind`.
- `undo(session, effect, receipt, acknowledge)` refuses a stale receipt, a blocked plan, or a missing `acknowledge`. Otherwise it walks the set newest first, skips the `kept` effects, and records a `kept` event for each one. For each other effect:
  1. Re-read the probe. If the current value differs from the recorded `after` on the `changed` keys, stop, record `undo_drift`, and leave the remaining effects untouched.
  2. Apply the inverse: the adapter's `restore` for service sources, or the existing click recipe in short segments.
  3. Re-read the probe and compare it with `before` on the `changed` keys, `derived` keys included. Write a verification record, described in section 6.
     - **Zero keys compared** gives the result `not_checked`, never `match`. The effect isn't marked `undone`.
     - **Calendar events re-inserted with a new ID** are matched on summary, start and end instead of on the key. The old-to-new ID mapping is stored in the verification detail.
  4. If every key matches:
     - mark the effect `undone`, with the evidence tier taken from its source;
     - for page tier, the label stays "Shown on the page".
  5. If any key doesn't match:
     - leave the effect `completed`;
     - record `undo_mismatch`;
     - stop the walk.

Selective undo changes the live world in place; it doesn't create a branch. It appends events and a checkpoint labelled "After undoing <description>" to the current session. Every effect still belongs to the lineage.

The whole-session `rewind` reuses the same engine for the reversible effects since the checkpoint, replacing the body of `undo_recorded`. Rewind therefore gains drift checks and verification too. The existing blocking rules stay: pending or unknown effects block, and irreversible effects are warned about and kept.

### 6. Verification records

A new table:

```
session_verifications(
  id TEXT PRIMARY KEY, lineage TEXT, effect TEXT, created TEXT,
  source TEXT, tier TEXT,          -- service | page | none | manual
  result TEXT,                     -- match | mismatch | drift | not_checked
  detail TEXT                      -- JSON: [{key, expected, actual, ok}]
)
```

`Sessions.state()` returns these records with the effects. The UI must render `result` and `tier` as stored. Screen 08's "7 of 7 checks match" becomes a count of `ok` keys, with each key labelled by its tier.

### 7. Schema changes

The changes are additive:

- New columns on `session_effects`: `probe`, `source`, `before`, `after`, `changed`, `depends_on`, `inverse`. All are JSON text and nullable.
  - Existing rows have nulls, and their behaviour is unchanged.
- The new `session_verifications` table.
- The migration follows the existing `ALTER TABLE` try/except pattern.

### 8. Google adapters

A new module, `google.py`, uses only the standard library. It gets an OAuth access token from the refresh token in `.env`, using `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` and `GOOGLE_REFRESH_TOKEN`.

A one-time helper, `scripts/google_auth.py`, runs the loopback consent flow and prints the refresh token. The user creates the OAuth client in Google Cloud. The scopes are `gmail.modify`, `calendar.events` and `spreadsheets`, and only the test account is used.

| Source | Read | Restore |
|---|---|---|
| gmail | `messages.list` (query) plus `messages.get` (labelIds) | `messages.modify` to add and remove labels until they equal `before` |
| calendar | `events.list` (window and query) | delete events missing from `before`; patch changed ones; re-insert deleted ones (`conditional`, because they get a new ID) |
| sheets | `values.get` (range) | `values.update` with `before` values |

`.env.example` gains the three Google variables, and `/api/settings` gains them as allowed keys.

### 9. Northwind Supply store

A new, small store app goes in `store/`, using the standard library and its own SQLite or JSON state. It has two faces.

- **HTML pages for the agent's browser:** product list, cart, address, shipping, coupon and checkout.
- **A JSON API for Time Machine,** behind an admin token (`STORE_ADMIN_TOKEN`):

| Endpoint | Behaviour |
|---|---|
| `GET /api/cart` | Items with quantities, plus shipping, address, coupon and totals. |
| `PATCH /api/cart/items/{id}` | Set the quantity. |
| `PUT /api/cart/shipping` | Set the shipping method. |
| `PUT /api/cart/address` | Set the address. Also appends an "address changed" notification to the outbox. This is the hidden side effect from the designs. |
| `POST /api/cart/coupon` | Apply a coupon. |
| `GET /api/outbox` | Notifications sent so far. Append-only, so irreversible. |
| `POST /api/cart/pay` | Validate a card. A published test number is always declined with a definite "not charged" response. The store adapter raises that as `definitely_not_started`, so the existing runner path reconciles the effect as `not_completed`. This is the design's "failed card step". |
| `POST /api/order` | Place the order. Irreversible. |
| `POST /api/reset` | Reset the demo state. |

The store probe reads `GET /api/cart` and `GET /api/outbox`. Its restore uses the setter endpoints and never touches the outbox or orders.

Hosting is open; see the open questions.

### 10. HTTP surface

- `POST /api/session/do`: gains `probe` and `depends_on`.
- `POST /api/session/settle` with `{session, effect}`: runs the after read, the diff and the reconcile from section 2.
- `POST /api/session/undo/preview` with `{session, effect}`: returns the plan from section 5.
- `POST /api/session/undo` with `{session, effect, receipt, acknowledge}`: returns the undone effects and their verification records.
- `GET /api/session?id=…`: effects now include `source`, `tier`, `before`, `after`, `changed`, `class` and `depends_on`. The response also adds `dependencies` (edges) and `verifications`.

### 11. Scripts and demo

- `scripts/film.py` scenarios attach Gmail, Calendar and Sheets probes, and drop their click recipes in favour of `restore`. The hand-typed `reconcile` calls go away for probed actions.
- A new store scenario script follows the design's story:
  - quantity 10 → 100;
  - address change, which sends the outbox email;
  - shipping change;
  - a failed card step;
  - selective undo of the quantity change. It pulls in the address change, which is declared with `depends_on`. It lists the "address changed" email as kept. After the person acknowledges, it undoes the address and then the quantity, verifies both against the store, and leaves the email in the ledger.
- One page-probe scenario on a site with no integration, to show the "Shown on the page" tier.

### 12. Testing

- Use `unittest`, as the existing tests do.
- Fakes:
  - a fake probe adapter with an in-memory world;
  - a fake Google transport, injected the same way `Sandboxes(request=…)` is;
  - the store app run in-process on an ephemeral port.
- Required cases:
  - before and after are stored, and `changed` is correct;
  - an empty diff leaves the effect `unknown`;
  - a dependency edge is inferred from keys, and also from `depends_on`;
  - the selective undo set and its order are correct;
  - an irreversible dependent is listed as kept, undo is refused without `acknowledge`, and with it the dependent stays `completed`;
  - drift stops the undo;
  - a mismatch stops the walk and leaves the effect `completed`;
  - verification records carry the right tier;
  - a page-tier undo is never labelled confirmed by a service;
  - a stale receipt is refused;
  - existing tests still pass, and rows without probes behave as before.
- Live behaviour against Google, the hosted store and a Maritime computer is checked by hand. The README records that check.

## Left to the builder

- How exactly `ui_tree` output is parsed for page probes, and how page keys are named, within the shape in section 1.
- Module boundaries beyond `probes.py`, `google.py` and `store/`.
- The wording of generated evidence strings. They must state the source and the counts.
- Whether the store's HTML is server-rendered or static plus fetch.
- The order of work, as long as each step keeps the existing tests green.

## Open questions (for the user)

1. ~~Hard stop or acknowledge for irreversible dependents?~~ Decided: acknowledge and continue (section 5).
2. **Where the store is hosted** so the Maritime computer's browser can reach it.
   - My pick is Render's free plan, but this isn't confirmed.
   - The store is built so the host doesn't matter: its base URL and admin token come from `.env` (`STORE_URL`, `STORE_ADMIN_TOKEN`).
   - So this only blocks the deploy step, not the build.
