# ifq: Per-Phase Mechanics

## Contents

- Phase Announcement
- Context Gate Reason Semantics
- Phase Summary
- Phase Object Fields
- File-Scope Deviation
- Stop Rule
- Skipping a Phase
- Commit Result Rendering
- Phase Commit Trailers
- Research and Verification Delegation
- Reusing a Warm Explore Agent

## Phase Announcement

Runs after `<plugin-root>/references/ifq-classic.md`'s **Size Gate**, before any code is written, every phase. The announcement is
`bin/cfq brief "<batch-dir>" --phase <NN>`'s output, rendered as returned, no rewording —
deterministic, extracted from the phase file, so it cannot drift in wording between phases. This
is the classic-mode announcement specifically: the call refuses (`MODE_MISMATCH`, exit 2) while
`orchestratorMode` is on for the repo, since that mode's own phase announcement goes through
`bin/cfq worker brief` instead — see `<plugin-root>/references/orchestrator.md` section 6 for the
one documented `--classic-fallback` override.

```
PHASE 02 · ifq-per-phase-go-gate · Size L
  Goal     <## Summary, or the first two ## Context lines when there is none; wrapped word-boundary to width 68, up to 6 lines for a Summary, 4 for Context>
           <each continuation line indented to align under the first>
  Files    bin/cfq, implement-for-queue/SKILL.md, ifq-phase.md, test-settings.sh
  Steps    1. <opening sentence of the first numbered ## Changes step, up to 2 lines>
           2. <next step, aligned under the first>
  Check    <first command line from ## Verification>
```

The steps are the opening sentence of each numbered `## Changes` step, at most 10, each at most
two lines (`… +N more steps` closes a longer list); a phase file without numbered steps prints no
`Steps` label.

A `## Context` that wraps past 4 lines ends the block in `…` rather than being cut mid-word; a
short one stays a single `Goal` line, and no `## Context` at all omits the `Goal` line entirely
rather than printing it empty.

Implementation starts right after — there is no per-phase go-ahead beyond this announcement. What
still stops a session: the Size Gate's `HANDOFF` verdict (before this step runs), `stopUsed` after
the phase (the Context Check), and `onePhasePerSession` ending the session after exactly one phase
regardless. The `WARN` variant below is the one case that still asks before proceeding.

**`WARN` variant.** When `contextGate.verdict` is `WARN`, one warning line precedes the
announcement, naming the reason and the concrete numbers from `contextGate.note` in the user's
language — e.g.:

```
⚠️ Five-hour budget at 89% (threshold 70%) — this is a warning, not a blocker; the phase runs
normally if you start it.

PHASE 02 · ifq-per-phase-go-gate · Size L
  Goal     <## Summary, or the first two ## Context lines when there is none; wrapped word-boundary to width 68, up to 6 lines for a Summary, 4 for Context>
           <each continuation line indented to align under the first>
  Files    bin/cfq, implement-for-queue/SKILL.md, ifq-phase.md, test-settings.sh
  Steps    1. <opening sentence of the first numbered ## Changes step, up to 2 lines>
           2. <next step, aligned under the first>
  Check    <first command line from ## Verification>
```

The steps are the opening sentence of each numbered `## Changes` step, at most 10, each at most
two lines (`… +N more steps` closes a longer list); a phase file without numbered steps prints no
`Steps` label.

Then one `AskUserQuestion`, whose question text repeats the phase number and title and the budget
note, so the question does not depend on the announcement block above it. Three options: **Go** — "proceed, implement this phase now", its
description naming the budget state so the user sees what they are accepting — and **must not**
claim the attempt will fail. **Handoff** — "end the session cleanly instead of implementing",
reusing `<plugin-root>/references/ifq-classic.md`'s **Context Check After Every Phase** `STOP` sequence (telemetry sync, lock release, the `HANDOFF ·
implement-for-queue` short report). **Cancel** — "release the lock and end the session, nothing
touched", runs `bin/cfq lock release "<repo-root>" --batch "<batch>"`, reports "cancelled before implementation,
nothing touched", and ends; it never leaves the lock held. No option may be phrased as futile —
every option offered here must actually do what it says. This same warning line is reused verbatim
at the Batch Briefing step, above the batch briefing — one wording, two call sites, never two
drifting variants.

## Context Gate Reason Semantics

`stopUsed: 0` is deliberate, not a misconfiguration — `STOP` fires after every phase for the
capacity reason, one context window each. A rate limit produces a `WARN`, which never overrides a
capacity `STOP` and never ends a session on its own — a rate-limit stop never wins over the
`stopUsed: 0` bypass. In orchestrator mode, the same `stopUsed: 0` means the orchestrator hands off
after every phase, one phase per context window — the same deliberate configuration this bullet
already describes for classic mode, just evaluated against the orchestrator's own session
(`<plugin-root>/references/orchestrator.md` step 1) rather than the worker's, which never
accumulates enough to trip it. `stopUsed: -1` is equally deliberate — `STOP` never fires **for the
capacity reason**; the rate-limit reason has its own switches. In orchestrator mode, `stopUsed: -1`
means the capacity stop never fires there either, and the rate-limit thresholds below are then the
only thing that ends a batch. `stopFiveHourPct: -1` and `stopSevenDayPct: -1` are each just as
deliberate — warns for nothing for that reason either; a payload without `rate_limits` (API-level
billing) means the check simply doesn't apply. `onePhasePerSession: true` (the default) means every
session implements exactly one phase after the batch starts — it outranks `WARN`: with
one-phase-per-session on, the session ends after a phase either way, and the budget warning changes
nothing. `onePhasePerSession` has no effect on the orchestrator loop, in either `stopUsed` state —
see `<plugin-root>/references/orchestrator.md` step 1.

Print the `Size Gate` status line as `USED=<contextGate.used|?>
LIMIT=<contextGate.limit> <contextGate.verdict> <contextGate.reason> (<contextGate.note>)`, icon
`✅` for `START`, `⚠️` for `WARN`, `❌` for `HANDOFF` — `contextGate.reason` names which threshold
fired structurally, the report repeats that token rather than a paraphrase of the note.

`WARN` (at **Context Check After Every Phase**) → **do not end, do not advance silently.** Go to
**Earlier Failed Attempt** (`<plugin-root>/references/ifq-classic.md`) for the next phase (re-running the preflight with `--select <batch>` as
that step already requires for any phase past the first), so the Size Gate resolves `WARN` again
and the Phase Announcement carries the warning and its three options. If there is no next open
phase, `implement-for-queue/SKILL.md`'s **Batch Done** runs normally — a finished batch is not held back by a budget warning. An
unresolvable context reading arrives as `WARN REASON=unknown` and follows this same path — the user
decides, rather than the session ending on a missing measurement.

## Phase Summary

Printed after implementation, before the closing `bin/cfq phase commit` (green) or `phase record`
(red) call:

```
PHASE 02 DONE
✅ Implemented     <one clause: what was built>
✅ Verification    <command, and its result>
⚠️ Check Skipped   <check> — <reason, one line>
⚠️ Deviation       <one line per deviation>
⚠️ Observation     <one line per observation>
```

`Implemented` and `Verification` are the model's own prose — no script can know what actually
happened. `Deviation` repeats, verbatim, whatever goes into that phase's `report.json`
`deviations` entry: one source, two renderings, never worded differently for the two audiences. No
deviations → the `Deviation` line is omitted entirely, not printed empty. `Observation` repeats the
phase object's `observations` verbatim and is omitted entirely when the list is empty.

`Check Skipped` is printed once per planned check that was not run, only when there is one. In
orchestrator mode its lines come from the verdict's `statusLines`; in classic mode the session
writes the line itself, after one real attempt to run the check. A skipped check never asks and
never stops the batch.

What the phase cost is not part of this model-written block — it follows as the script-rendered
`Cost` status line, after `Commit` in classic mode and from `bin/cfq worker verdict` in
orchestrator mode; classic mode's red path prints none.

## Phase Object Fields

Write the phase object (`phase`, `status`, `deviations`, on red `errors`) to a temp file. `phase` is
the full slug (e.g. `02-gate-rate-limits-and-cache-display`, never the bare number) — the value
that ends up in the `report.json` entry and the commit's `CFQ-Phase` trailer alike, and both
`phase record` and `phase commit` reject anything else. `deviations` is not optional padding — name
what the plan said, what was built, and why; the file-scope comparison in the **File-Scope
Deviation** section below runs before every green phase closes and its result feeds this array —
an empty array is fine only when that comparison came back empty, a glossed-over deviation is not;
`errors` carries the actual failure output, trimmed to what identifies it. `observations`
(optional): zero to three one-clause entries for what a reader should know that is neither a
deviation nor an error and needs no action — a flaky test, a plan assumption that proved false
without changing the work. Nothing stood out → leave the field out; never pad it. A finding to act
on later, such as a pre-existing defect left untouched, is not an observation: it goes into
`outOfScope` (`{"title", "body"}` entries) and `bin/cfq worker verdict` parks it as a plan entry.
`preflight` (optional): `injected` when the session used the preflight object the command loaded,
`fallback` when it made its own preflight call; the field is absent in orchestrator mode, where the
worker composes the object and does not know the path. Any other value is refused by `phase record`
and `phase commit` before anything changes.

## File-Scope Deviation

Mandatory, every phase, on green — not conditional on suspicion, not skippable when the phase
"obviously" stayed in scope.

The phase's changes aren't committed yet at this point (commits happen in the following Commit &
Push step), so this compares the working tree, never a prior commit. Pipeline: take the changed and
untracked paths from `git status --porcelain` (covers files the phase created, not only modified
ones), resolve them to absolute paths against the repo root, and subtract the phase's `## Affected
Files` entries, extracted the same way `cfq_queue_overlap.py`'s `extract_affected_files` does (a
port of `sed -n '/^## Affected Files/,/^## /p' "<phase-file>" | sed -n 's/^- \`\([^\`]*\)\`.*/\1/p'`).
Ignore anything under `<repo-root>/.claude/cfq/` — the queue's own bookkeeping is not a code
deviation and is git-excluded anyway.

A non-empty difference becomes one `deviations` entry naming the file(s) and why they had to be
touched — plan said X, the change also required Y, because Z. This is the same `deviations` array
already passed to `bin/cfq phase commit` — no new field, no new call. An empty array is correct
only when the comparison actually came back empty; omitting a difference the comparison found is a
defect, not brevity.

Nothing new is shown: `## Phase Summary`'s existing `⚠️ Deviation` line already repeats the
`report.json` entry verbatim, one source and two renderings — no second rendering here.

This does not stop the session, does not ask, and does not block the commit. If the deviation
reveals that the plan itself was wrong rather than merely incomplete, that's scope creep and goes
through the existing parking question (`plan/<YYYY-MM-DD>-<slug>.md`), unchanged.

## Stop Rule

A gate, not a status line — checked after a phase goes green, before auto-advancing to the next
open phase in the same session. Exactly three triggers, nothing else:

- (a) verification came back red
- (b) a change the plan specifies was deliberately left out
- (c) a new dependency or a new script was introduced that the plan does not name

Any of the three firing → do not auto-advance; state which trigger fired and ask once
(`AskUserQuestion`) whether to continue anyway; the question text names the trigger that fired.
None firing → continue, no question.
Everything that is not one of the three is a note in the report, never a stop — do not add a fourth
trigger by interpretation.
A planned check that was not run is no trigger. In orchestrator mode the verdict lists it as
`skippedChecks`; in classic mode the session lists it itself. Both show one `⚠️ Check Skipped` line
in the phase summary and go on. Red arrives in orchestrator mode as status `red`; no fourth trigger
is added.

## Skipping a Phase

Only the user skips. A skip is never the session's own answer to a failed, large or seemingly
obsolete phase, and a worker never skips.

An explicit request in the middle of a session ("skip phase 04") is carried out between phases with
`bin/cfq phase skip "<batch-dir>" <NN> [--reason "<reason>"]`, for a phase that is `open` or `error`
and not the one currently being implemented; `bin/cfq phase unskip "<batch-dir>" <NN>` the same way.
`/ifq skip <NN>` and the start gate's **Skip this phase** option are the other entry points, see
`<plugin-root>/references/ifq-batch-start.md`.

A skip moves the plan file into `skipped/`, passes the phase over (the next phase is the lowest
`open` or `error` one that remains), lets the batch finish once nothing is left, and writes one
inbox entry per skipped phase at batch end.

## Commit Result Rendering

`bin/cfq phase commit` composes the commit message (adding the `CFQ-*` trailers the way
`changelog commit-message` composes them — Claude never hand-writes or hand-formats one), commits, moves
the plan file into `done/` and appends the ledger entry in one transaction, backfills the commit
SHA, pushes (`-u origin <branch>` on this session's first push, a plain `git push` after), and
registers the repo (`bin/cfq registry add`) — all from its own JSON result, so `bin/cfq resume`'s
commit fields are never left empty by a forgotten follow-up call.

Print every `statusLines` entry of the JSON in array order, each `text` exactly as returned:
`Commit` first — the branch/push state (`status: "OK"`, `⚠️` with `pushError` when `pushed:
false` — the phase still closed, just not pushed, a later `git push` catches it up) is
already resolved in its `text` — then `Cost`, present whenever the phase's telemetry was
recorded: turns and tokens summed over the session and every sub-agent, the duration, and as
sub-lines the split by layer, the models and the commit's diffstat. It is the state at commit
time and is never re-worded, re-computed or estimated; no `Cost` entry in the array → print
nothing in its place. Two statuses still
drive what happens next, beyond just printing the line: `status: "NOTHING_STAGED"` → `git add` the
phase's changes and retry the same call once; `status: "COMMIT_FAILED"` or `"RECORD_FAILED"` →
treat as a red phase, don't move on — a `RECORD_FAILED` result still carries the commit `sha` for
`bin/cfq batch verify` to reconcile later, since the commit itself succeeded and is never undone.
`status: "HOOK_FAILED"` → treat as a red phase too: the repository's `phaseCommitCommand` exited
non-zero before the commit, so no commit exists and the phase stays open; its `detail` (the last
20 output lines) names the cause. `status: "HOOK_UNTRUSTED"` → also a red phase: the person has not
approved the current `phaseCommitCommand`, so it never ran, no commit exists and the phase stays
open; the report names the approval command from `detail` (`settings trust-hook`, which needs a
terminal). The session never approves the hook itself and looks for no workaround.

## Phase Commit Trailers

Write the human-written subject/body (plus `Co-Authored-By`) to a temp message file and
hand it, unmodified, to `bin/cfq phase commit "<batch-dir>" "<phase-json-file>" "<message-file>"` —
the trailers are added internally, the model never calls `changelog commit-message` itself and
never hand-writes or hand-formats a `CFQ-*` trailer. For a numbered batch (`batchNumber` from the
Batch Briefing/Resume Snapshot data is non-null) `phase commit` appends `CFQ-Batch-Number`,
`CFQ-Batch`, `CFQ-Phase`, `CFQ-Phase-Status` to the existing trailer block via `git
interpret-trailers`, leaving the human-written subject/body untouched. A legacy (unnumbered) batch
passes the message through unchanged — never invent a `CFQ-Batch-Number` for one.

The phase JSON's `phase` field is the full phase slug — the same value that ends up in the trailer,
in the `report.json` entry, and in `bin/cfq report last-failure`'s lookup — one identifier
everywhere, never the bare number.

## Research and Verification Delegation

In orchestrator mode both delegations below happen inside the spawned `cfq-phase-worker`, on the
same rules — not dropped, just relocated; see `<plugin-root>/agents/cfq-phase-worker.md`.

Two places in phase implementation run on an Explore subagent instead of the implementing
session's own model: code search **must** (first bullet), filtering a green verification run
**may** (second bullet) — never a blanket "delegate whatever seems slow". Model choice is a rule,
not a mood — cheap model to locate, expensive to judge; read
`<plugin-root>/references/explore-escalation.md` and follow it. Both keys
(`implExploreModel`/`.implExploreModelComplex`) come from the preflight's `policy` object, no
`bin/cfq settings get` call here:

- **Code search, always delegated.** The implementing session never searches files itself.
  Before the first edit, one Explore subagent on `implExploreModel` (`effort: policy.exploreEffort`)
  returns, for each step of the phase's `## Changes`, the absolute file path and line range to edit,
  plus any callers or existing patterns a step asks for. Format: one line per hit,
  `<path>:<start>-<end> — <what is there>`, at most one quoted source line per hit, no file dumps.
  The implementing session then
  reads the phase file and only those ranges (`Read` with `offset`/`limit`), never whole files to
  orient itself. The one search it may run itself: a single `grep -n` for an anchor the phase file
  names literally, when the phase touches one file apart from its tests. A question that comes up
  later goes to another Explore call, not to ad-hoc `grep`/`find` or a whole-file read; a question
  that needs judgement (compare two implementations, establish that something is absent) goes to
  `implExploreModelComplex` (`effort: policy.exploreEffortComplex`), per `explore-escalation.md`.
  Implementation, tests and documentation are never delegated.
- **Verification output filtering, green case only.** Running the phase's verification command
  (tests, build, lint) can itself be delegated to an `implExploreModel` subagent
  (`effort: policy.exploreEffort`) when the raw output
  would be long — it runs the command and reports back pass/fail plus which command ran, nothing
  more. This is a locate-shaped task (pass/fail, which command), so it always stays on the cheap
  model even where the pre-implementation research above escalated.

**Never delegate a red result.** The moment verification fails, the subagent (if one was used for
that run) returns the complete, unfiltered failure output — full stack trace, full diff, everything
— because the implementing model needs the whole picture to fix the bug. A red phase is exactly the
case where summarizing loses the detail that matters; this is the one asymmetry in the rule, not an
oversight. If verification wasn't delegated at all, this doesn't apply — the failure is already in
context.

**Never delegate implementation, test writing, or documentation.** Writing or editing any file
under the phase's scope always happens in the implementing session itself — a subagent producing
code the parent must then read back in full to verify or commit is strictly more expensive than the
parent writing it directly. See the plugin `CLAUDE.md`'s "Subagents are for exploration and
mechanical test execution" section for the full reasoning and the measurement anyone changing this
should re-run first.

## Reusing a Warm Explore Agent

Only applies when a second phase runs in the same session, i.e. when `onePhasePerSession` is
`false`. Under the default (`true`) this never applies and nothing below happens.

When the next phase's `## Affected Files` overlaps the files an Explore agent of this session has
already read, continue that agent with `SendMessage` instead of starting a new one — its context
still holds those files. Continue it only if nothing has changed underneath it:

```bash
git diff --name-only <sha-when-the-agent-started>..HEAD
```

If that output intersects the files the agent read, its knowledge is stale — start a fresh agent.
One `git` call decides this; do not reason about what an agent "probably still knows".

This never applies to implementation, test writing or documentation, which stay off subagents
entirely.
