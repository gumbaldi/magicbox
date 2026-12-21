# Plan Park: Batch Allocation and the Final Report

Read in Group B of pfq's **Language and Cut Phases**; applies at the **Security and Park** and
**Close and Report** steps.

## Park Mechanics

Topic slug (`codeLanguage`, lowercase, hyphen-separated, ASCII only) plus today's date
(`YYYY-MM-DD`) go to `bin/cfq planning open`. Never compute/pad the batch number by hand — the
command allocates it through `batch allocate`, which derives the number from the changelog and
the queue directories and creates the batch directory; the changelog is not touched. It returns
the final `batch` name.
`BATCH_WIDTH_MIGRATION_BLOCKED` → surface `action` and stop, nothing parked. Number
phase files ascending against the cut from **Self-Critique of the Phase Cut** — a phase it dropped
leaves no gap in the numbering. All phase files go out as `Write` calls in one response, once the cut
and every decision are final; look up anchors before that turn, not between the writes. Each `NN-<slug>.md` starts as a copy of
`<plugin-root>/references/phase-template.md`.

A phase-file `Write` denied by a `PreToolUse` hook ends the session. Print `❌ Park`, then
quote the hook's `stopReason` verbatim on a `   └ ` sub-line (paraphrasing it loses the path
it names) and add the reserved batch directory's path on another sub-line. Never work around
the denial: no `Bash` fallback for phase files, no unlock marker of any kind. Both would
defeat the guard the user configured. What a guard hook has to allow: **Hook contract** in
the plugin's `README.md`.

`bin/cfq park` writes `status.json` (every phase `open`); after renaming, adding or removing a phase
file, re-run `bin/cfq park` so a `status:` lint finding clears.

A lean batch (`planningPolicy.planStyle` is `lean`) passes `--plan-style lean` to `bin/cfq park`; the
phase files then follow `<plugin-root>/references/plan-lean.md`.

`bin/cfq park` writes `.priority`/`.dependsOn` (**Queue Check**'s dependencies, if any; `.priority`
only when **Start Block**'s flag answer was high), ensures the git-exclude entry, registers the
repo — idempotent. `--from-plan` may repeat, once per chosen inbox entry (**Inbox**) and once per entry the
plan covers and the user did not strike (**Closing Question**) — every one of them goes in the same
`park` call.

`.planning` is born at `batch allocate`, not at `park` — the marker exists from the moment the
batch directory does. `park` only refreshes it (a heartbeat, safe to re-run any number of times
during this session). `bin/cfq planning close` runs lint, then `batch ready`, which removes the
marker. Once it has, a later `park` call — a correction after that point — leaves it absent and
prints an `already ready` warning on stderr instead of resurrecting it: call `planning close`
(idempotent) again afterwards.

Print four status lines: `Park` (file count and batch dir, the number of inbox entries consumed, also covers the security
snapshot of `planning open`), `Batch Context` (sections written; Goal, Background and Approach at
least), `Git Exclude`, `Registry`.

## Final Report Fields

`RESULT · plan-for-queue` header, then one line per field under the `Output Format` padding rule, in
this order:

- `Batch`: the batch directory's name, not its path.
- `Phases`: the phase count; then one `   └ NN <slug> (<size>)` sub-line per phase, in order.
- `Priority`: `high`; only when **Start Block**'s flag answer was high.
- `Waiting on`: the `.dependsOn` edge and its reason; only when there is one.
- `Security`: the detail of the `Security` line printed at **Park**; only when it names findings. A
  result of "no findings" or an unavailable check prints no line here.
- `Cost`: `<interview depth> · <n> turns · <m> out`, for example `thorough grilling · 76 turns · 98k out`.
- `Handoff`: `/clear` → `/model <first implModels>` → `/ifq`; for a lean batch
  `/model <first leanOrchestratorModels>` instead.

There is no `Portal` or `Edit` line: `planning close` already printed the portal link, and
`docs/usage.md` ("Editing the plan") says the plan files are plain Markdown that the user may edit by
hand until `/ifq` starts the phase. A maintenance `plan/` entry from **Maintenance** is still named in
one extra `Inbox` line, not a second `RESULT` block.

`Cost`'s numbers are never a model estimate. They come from the `cost` object of `bin/cfq planning
close`: field `turns` and field `output`, the whole session's own sum (sub-agents included). An
`output` below 1000 is written as is; from 1000 on it is written as `<n>k`, rounded to the nearest
thousand. Interview depth stays prose, because it is a fact about the session. Cache reads, models,
efforts and the Explore share are not listed; the portal's batch page shows them. If `cost` is null or
unusable, the whole line reads `⚠️ unavailable`, never a guessed number.

A correction asked for after the report is made in the plan files, then `bin/cfq park` if a phase
file was added, renamed or removed, then `bin/cfq planning close` again (idempotent).
