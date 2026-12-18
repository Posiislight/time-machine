# Undo any reversible action: design

Status: draft for review · 2026-12-16
Branch: `feature/any-action-undo`, from `feature/shopify-demo` at `1811522`
Builds on: `2026-11-30-recovery-runtime-v2-design.md`

## Goal

Whatever an agent does through Time Machine, one of two things is true afterwards:

1. it can be undone, and the result is checked; or
2. Time Machine says plainly that it can't be undone, and why.

Nothing is skipped silently, and nothing is called restored without reading it back.

## What "reversible" means here

An action is reversible when all three hold:

1. **The old state can be read** before the action runs.
2. **The old state can be written back** afterwards.
3. **Nobody has changed it since.** If they have, undo stops and reports a conflict.

No software can reverse a delivered email, a completed payment, a secret that has leaked, or data that was destroyed before anyone read it. Those stay on the record as *Irreversible*.

## Where things stand

Measured on `1811522` by sending calls to a made-up ticket app through the proxy:

| Action | Today | After this work |
|---|---|---|
| Edit (`update_ticket`) | Unsupported: the old value was never saved | Exact undo, read back |
| Create (`create_ticket`) | Offered with approval, result unchecked | Deleted, then confirmed gone |
| Delete (`delete_ticket`) | Unsupported | Restored if the app has a restore tool. Otherwise recreated as a new item, reported as *Partially restored* |
| Paired action (add/remove a label, archive/unarchive) | Offered with approval, result unchecked | Same, checked where the app can be read |
| Shell command on a Maritime computer | Kept as irreversible | File changes undone. Anything else is listed as not undone |
| Click or typing in an app with no connection | Kept as "outcome not observed" | Guided undo (Part 4, only if Parts 1 to 3 are solid) |
| Email, payment | Irreversible | No change. That is correct |

## Design

### Part 1: Connected apps (any MCP server)

**New file `tool_probe.py`.** A `ToolProbe` plugs into the existing `ProbeAdapter` interface, so drift checks, read-back, dependencies and outcome states all work as they do for the hand-built apps.

**Finding the read tool.** For an edit or delete, look for a read tool on the same server for the same kind of object: `update_ticket` pairs with `get_ticket`. The reader qualifies only if every argument it requires is already in the agent's call. If nothing pairs, the action runs as it does today and is labelled as having no saved earlier value.

**Declaring it by hand.** Some servers use names that don't pair up, such as one `issue_write` tool that both creates and edits. For these, `connections.json` takes a short entry using the existing template grammar:

```json
"recover": {
  "issue_write": {
    "read":  {"tool": "issue_read",  "args": {"id": "{{args.id}}"}},
    "write": {"tool": "issue_write", "args": {"id": "{{args.id}}", "title": "{{before.title}}"}}
  }
}
```

**What is saved.** The fields the read returns, before and after. A changed field counts as *state* if the edit tool can write it, and as *derived* if it can't (for example `updated_at`). Undo writes back only the state fields that changed, so a later edit to a different field survives. Any other argument the edit tool requires is filled from the agent's original call or the saved values. If one is missing, the undo is *Unsupported*, with that reason.

**Creates.** The new item's id comes from the response. Undo calls the matching delete tool, then reads again. "Not found" counts as confirmed.

**Deletes.** In order of preference:
1. A restore tool (`restore_`, `undelete_`, `untrash_`, `unarchive_`): exact.
2. The matching create tool, filled from the saved fields. The outcome is *Partially restored*, and the report says the item has a new id and that its comments and history are gone.

A rewind that also covers earlier edits to a recreated item must apply them to the new id. The executor keeps an old-to-new id map for the length of the run.

### Part 2: Shell commands on Maritime computers

**New file `shell_probe.py`.** Before each `run_shell` it takes a snapshot of the files under `/data` and `/home/desk`, and another one after. The difference is what the command changed.

- File contents stay on that computer, in a private folder. Time Machine's database holds only paths and content hashes.
- Undo checks that each changed file is still as the command left it. It then puts back the earlier contents and removes any files the command created.
- File keys match the ones `write_file` uses, so a file edit followed by a shell command on the same file is treated as dependent.
- Commands that only read (`ls`, `cat`, `grep` or similar, with no redirection or substitution) skip the snapshots.
- **Off by default** (`shell_undo` in `connections.json`). Measured on a live Maritime computer on 2026-12-16: about 3 seconds extra per command.
- Maritime limits a command to 8,192 characters, so the snapshot script is sent compressed.
- Browser profiles, caches and `node_modules` are left out, and so are files over a size limit. The report names what was left out.

**What it claims.** A command made only of known file operations (`rm`, `mv`, `cp`, `mkdir`, `touch`, `sed -i`, or `echo` into a file) can be *Confirmed restored*. Any other command is at best *Partially restored*: its file changes are undone, and the report says that network calls, installed packages and running processes were not.

### Part 3: Undo tools for agents

The proxy adds three tools next to the app's own:

| Tool | What it does |
|---|---|
| `time_machine_list_actions` | What this agent has done in this session, and whether each action can be undone |
| `time_machine_preview_undo` | What an undo would change and what would stay. Changes nothing |
| `time_machine_request_undo` | Asks for the undo. A person approves it in the dashboard, and the agent then repeats the call |

An agent sees only its own session. It can't approve its own request.

### Part 4: On-screen actions (only if Parts 1 to 3 are solid)

Where an app has no connection, Time Machine can't write the old value back itself. If the old value was visible on screen and was recorded, a person can approve a *guided undo*: the agent gets the recorded step and value and puts it back on screen. The best outcome is *Reported successful*, with "shown on the page" as the evidence. It is never called confirmed.

### Changes to existing code

- **One new hook on `ProbeAdapter`**, called by `Recorder.settle`, which returns the before values, after values and field roles together. Creates need it because the id is known only from the response, and shell commands need it because the changed files are known only afterwards. Existing adapters don't change.
- **`mcp_proxy.py`**: choose a probe for tools with no native entry, and serve the three new tools.
- **`planner.py`, `executor.py`**: recreated items and the id map, "not found" as proof that a create was undone, and partial outcomes for a single step.
- **`inference.py`**: more verb pairs (assign/unassign, close/reopen, mute/unmute, follow/unfollow) and names in camelCase or kebab-case.

## Safety rules

1. **Saving the old value must not break the agent.** If a guessed read fails or is slow, the action still goes ahead, marked "earlier value not saved". If a *declared* read fails, the action is refused, as native ones are today.
2. **Time Machine only makes reads it has reason to trust.** A tool qualifies if the server marks it read-only, if it is declared in `connections.json`, or if its name starts with a read verb and the server doesn't mark it destructive. Today only the first counts, and only for servers listed as trusted, so this is a deliberate loosening. `"capture": false` turns guessed reads off for a server.
3. **Guessed undos need a person's approval.** Declared ones don't.
4. **Secrets aren't saved.** A field that looks like a secret is redacted, and an undo that needs it is *Unsupported*, with that reason.
5. **An undo never sends a message or moves money.** This rule already exists and doesn't change.

## Proving it: the scenario suite

`tests/scenario_apps.py` holds small fake apps and `tests/test_scenarios.py` one table of scenarios. Each scenario runs the same way: the agent acts, sometimes another person also changes something, undo runs, and the test compares the app's own data with what it should be. Time Machine's own report is checked against that data and is never taken as proof.

| Group | Scenarios |
|---|---|
| Edits | one field; several fields; the same field twice; a list; a field that was empty; a nested field |
| Creates and deletes | create; delete with a restore tool; delete without one; edit then delete, both undone |
| Paired actions | label added; item archived; item assigned |
| Bulk | twenty edits in a row, one undone; twenty edits, all undone |
| Other people | same field changed since (must stop); different field changed since (must survive) |
| Files | file overwritten, deleted, moved and created by a shell command; a whole folder deleted; a script that changes files and calls the network |
| Mixed | edit, email, then edit: both edits undone, email kept and listed |
| Failures | app down during undo; timeout during the action; the read tool errors; read and write tools that don't pair |
| Irreversible | email, payment: never replayed, always listed |

The suite prints a coverage table (scenario, outcome, matched or not). That table is the evidence for any claim about breadth.

**Live checks before relying on it in a demo:** Part 1 against one real third-party MCP server, and Part 2 on a real Maritime computer.

## Order of work

| Step | Part | Why here |
|---|---|---|
| 1 | Scenario suite, with today's results recorded | Shows the gaps, and proves each later step |
| 2 | Connected apps: edits | The biggest gap |
| 3 | Connected apps: creates, deletes, pairs | Completes Part 1 |
| 4 | Shell commands | Starts by checking what tools a real Maritime computer has and how long a snapshot takes |
| 5 | Undo tools for agents | Small, and uses everything above |
| 6 | Guided undo on screen | Only if the rest is solid |

Each step is usable on its own, so work can stop after any of them. Only finished steps are merged into the demo branch, and nothing is merged after Friday 18 December.

## Risks

- **Snapshots may be slow.** Each shell command gains two extra calls to the computer. If that costs more than about two seconds, Part 2 becomes opt-in per computer.
- **The read tool may return something other than JSON.** Then there are no fields to save, and the action is labelled as having no saved earlier value.
- **Programs in the background may change files during a command.** Those changes would be attributed to the command. The preview lists every file, so a person can see this before approving.
- **Two sessions are editing related files.** The Shopify work touches `probes.py` and `uiapi.py`. New behaviour goes in new files where possible, and merging happens after that work is committed.

## Not included

- A developer SDK.
- Undoing on-screen actions in apps where the old value was never visible.
- Undoing installed packages, running processes or network calls made by a shell command.
- Hosting Time Machine for other people.
