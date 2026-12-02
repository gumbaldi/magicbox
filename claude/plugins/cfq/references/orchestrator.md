# Orchestrator Mode

`implement-for-queue`'s second mode: the session spawns one `cfq-phase-worker` sub-agent per phase
instead of implementing in-session, and decides between phases whether the next one starts. Loaded
only when `policy.orchestratorMode` is `true` — on by default. Everything the worker itself does
or returns is defined in `<plugin-root>/agents/cfq-phase-worker.md`; this file is the
orchestrator's own loop around it.

## Contents

- 1. Per phase, before spawning
- 2. Spawn
- 3. On return
- 3a. Tester
- 4. Resuming after an answer
- Left-out `CLAUDE.md` edit
- 5. Phase summary and batch end
- 6. Fallback to classic
- Sub-agent type

## 1. Per phase, before spawning

Re-run `bin/cfq preflight-impl "<repo-root>" --select "<batch>"` to resolve the next open phase,
then `bin/cfq ctx` — before spawning is the right point for this call, because the phase that just
returned is fully accounted for in the orchestrator's own transcript and no worker is interrupted
mid-run. `nextPhase: null` (every phase already moved to `done/`, `bin/cfq finish` never ran) →
skip straight to step 5's batch end, never spawn a worker for a phase that doesn't exist.

A skip request from the user ("skip phase 04") is carried out here, between phases, before the next
spawn — `<plugin-root>/references/ifq-phase.md`'s **Skipping a Phase** — and the preflight above is
re-run afterwards. The orchestrator never skips on its own.

This one call carries both verdicts, and capacity always wins when both fire:

- `STOP` (`REASON=capacity`) is about the **orchestrator's own** session, not the worker's — it
  ends the batch right here, without asking: the next worker is not spawned, `POSTCHECKS` runs
  exactly as `<plugin-root>/references/ifq-classic.md`'s **Context Check After Every Phase** describes its
  `STOP` branch, and the session prints the `HANDOFF · implement-for-queue` short format. The batch resumes in a fresh `/ifq` session with the
  remaining phases untouched in `impl/`. A call that returns `STOP` never also asks the `WARN`
  question below.
- `WARN` (a rate-limit reason) carries the same three-option question as classic mode's
  `<plugin-root>/references/ifq-phase.md`'s **Phase Announcement** — identical wording, identical
  options, no second variant. The question's text states the phase number, its title and the
  rate-limit reason itself.

The Size Gate itself does not run for the worker, and `onePhasePerSession` has no effect on this
loop at all: every worker starts on an empty context window, so neither applies to it. Both are
about the *worker's* session specifically — the `bin/cfq ctx` call above is about the
*orchestrator's own* session and is the only capacity check this loop has.

## 2. Spawn

`bin/cfq worker brief "<batch-dir>" --phase <NN>` for the resolved phase. The call writes the
briefing to `<batch-dir>/.worker-brief.json` and prints `announcement`, `prompt`, `briefFile`, the
worker's `model`, `effort` and `escalation`. Print `announcement` verbatim, no rewording — the text is copied
into the assistant's own reply, never only extracted by a script inside a Bash call, because tool
output is not reliably shown to the user. It is the same rendering
classic mode's own phase announcement uses (`<plugin-root>/references/ifq-phase.md`'s **Phase
Announcement**), just carried in this JSON instead of printed by `bin/cfq brief` directly, since
that call refuses while `orchestratorMode` is on. Then spawn one `cfq-phase-worker` sub-agent with
`prompt` as its prompt, unchanged, `model` as its model and `effort` as its effort. The briefing
file's content never goes into the prompt.

When `policy.testerModel` is not `off`, every `worker brief` call of the phase — this one, an
escalation's and a respawn's — carries `--defer-commit`: the worker stops at "staged", and this
session commits after the tester (section 3a).

## 3. On return

Run `bin/cfq worker verdict "<batch-dir>" --from-file`, which judges the report the worker stored —
the JSON object `<plugin-root>/agents/cfq-phase-worker.md`'s **Report** section defines. The
result's `report` is the source for the phase summary. `NO_REPORT` → pipe the returned report into
`bin/cfq worker verdict "<batch-dir>"` on stdin and take the summary from that returned report
(after a resume, section 4 applies instead). The result also carries `statusLines` — for `green`
and `red` always the phase's `Cost` line, read from the ledger entry the worker's own closing call
wrote: either the cost or `⚠️ Cost unavailable`, already composed by the script (never write a
fallback line yourself); empty for a `question` report. Under `--defer-commit` a `TEST` result
carries none: the `Cost` line comes from `worker commit` (section 3a).

- `TEST` → follow section **3a. Tester**. Under `--defer-commit`, while the phase is still open, a
  `green` report reaches the verdict only this way: `NO_REPORT`, or `CONTINUE` / `ASK` on a `green`
  report, means no handover is stored. Never pipe the report on stdin then; resume the worker
  (section 4) to store it with `--message-file`. A non-empty `askBeforeCommit` is asked first, at
  step 0 of section 3a.
- `CONTINUE` → render the phase summary (step 5 below), then back to step 1 for the next phase.
- `ASK` → resolve what can be resolved from `.batch-context.md`, the phase file and settings;
  relay only what genuinely can't be resolved as one `AskUserQuestion`. This covers both the
  self-reported `triggers` (`omitted`/`dependency`) and a `status: "question"` report — `verdict`
  already tells them apart, the orchestrator doesn't re-classify. The trigger `skippedCheck`
  (a planned check the worker reported as `skipped`) is relayed as one `AskUserQuestion` call with
  one question per entry of the result's `skippedChecks` (`interaction-policy.md`'s **Dialog
  Size**: at most 4 per call, more in further calls), each naming its check, `attempted` and
  `reason`, with the options accept as skipped · run it now · stop the batch. One "stop the batch"
  answer stops it; all "run it now" checks go to the worker in one resume through section 4.
  Under `--defer-commit` this question is asked at `TEST` (section 3a, step 0) and `worker commit`
  never raises `skippedCheck`.
  A deviation starting `CLAUDE.md edit left out:` is not resolved this way; it follows
  **Left-out `CLAUDE.md` edit** below, before any other question of the same report. A skipped check
  whose `reason` starts `depends on the left-out CLAUDE.md edit` is part of that path.
- `MALFORMED_REPORT` whose detail names a missing `attempted` / `reason` → resume the same worker
  once with that detail (section 4). A second such rejection (a resume that ends in it again or
  without a stored report counts as one) → ask the `skippedCheck` question per entry (accept as skipped ·
  run it now · stop the batch) from the returned report, or from the rejection's detail when the
  resumed worker returned none. A phase that is already committed never goes to the classic
  fallback.
- `ESCALATE` → the worker judged the phase harder than planned. If the brief call's
  `escalation.next` is `null`, or this phase was already escalated once in this session, handle
  it exactly as `ASK`, with the worker's `handover.remaining` as the question. Otherwise write
  the verdict's `handover` object to a temp file, re-run `bin/cfq worker brief "<batch-dir>"
  --phase <NN> --model-override <escalation.next> --handover-file <file>`, print `⚠️ Escalation`
  with the phase and `<from> → <to>` and `handover.remaining` on a `   └ ` sub-line, and spawn a
  new worker with the new call's `prompt` and `model`; the handover reaches it through the
  rewritten briefing file. No question — the user chose automatic escalation.
- `STOP` → the batch ends. `errors` prints unmodified, exactly as `<plugin-root>/references/ifq-classic.md`'s **Implementation** red case does, and those `statusLines`
  are printed right after `errors`; run `POSTCHECKS`.

## 3a. Tester

Runs on a `TEST` verdict: the phase is staged and not committed. Keep that result's
`parkedPlanEntries`; section 5 lists those of every `TEST` result of the phase.

0. When the `TEST` result's `askBeforeCommit` is non-empty and this phase has not asked yet, relay
   it as the `skippedCheck` question of section 3's `ASK` bullet — one `AskUserQuestion` call with
   one question per entry (`interaction-policy.md`'s **Dialog Size**), each naming its check,
   `attempted` and `reason`, with the options accept as skipped · run it now · stop the batch.
   Accept → step 1. Run it now → resume the same worker per section 4 with the message that the
   phase is still uncommitted: run the check, fix in the staged tree when it needs a fix, and store
   the report again with `--message-file`; then run section 3's `--from-file` verdict call again (it
   returns `TEST`) and continue at step 1 without asking again — entries still skipped are named in
   the phase summary. Stop → `POSTCHECKS`.
1. Run `bin/cfq tester brief "<batch-dir>"`. On `TESTER_OFF`, continue at step 4 directly.
2. Spawn one `cfq:cfq-phase-tester` sub-agent with the call's `prompt` as its prompt, `model` as its
   model and `effort` as its effort.
3. When it returns, run `bin/cfq tester verdict "<batch-dir>"`, print its `statusLines` and follow
   its `verdict`: `COMMIT` (step 4), `FIX` (5), `ESCALATE` (6), `RETRY` (7) or `ASK` (8).
4. `COMMIT` → `bin/cfq worker commit "<batch-dir>"`. Its `statusLines` (`Commit` and `Cost`) are
   printed where section 5 prints the verdict's. Its `verdict` is handled like section 3's
   `CONTINUE` / `ASK`, with its `report` as the phase-summary source. `STOP`, `TREE_CHANGED` or
   `NO_HANDOVER` → handled like section 3's `STOP`, with the result's `detail`.
5. `FIX` → send the `findings` to the same worker per section 4 (`SendMessage`, a follow-up that
   stores the report again). After its completion, run section 3's `--from-file` verdict call again;
   it returns `TEST` again.
6. `ESCALATE` → like section 3's `ESCALATE`. The handover is `{"done": report.implemented,
   "remaining": <findings joined>, "filesTouched": report.filesTouched}`, `report` being the last
   `TEST` result's. With `escalation.next` `null`, this becomes an `ASK` with the findings as the
   question.
7. `RETRY` → from step 1 again.
8. `ASK` → one `AskUserQuestion` with the returned `question` and two options: **Commit without a
   check** (`worker commit`, as in step 4) · **Stop the batch** (`POSTCHECKS`).

## 4. Resuming after an answer

Send the answer to the same worker with `SendMessage` so its context survives — it already holds
the phase file and everything it read while implementing. The message states that this is a
follow-up and that the report is stored with `commands.workerReport`. If sending fails, spawn a
fresh worker with the answer appended below `prompt` after re-running `worker brief`, and say so in
the status line; the fallback is visible, never silent.

After the completion notification, run section 3's `--from-file` verdict call. A refused hand-back is
expected, and the worker's transcript is never read. No stored report after a resume: for a phase
still open, spawn a fresh worker the same way; for a phase already in `done/`, ask the user whether
to accept it as it is or stop the batch. A resume for section 3's missing-evidence rejection follows
that bullet instead.

With `strictWorkerReport` off and no `--defer-commit` there is no stored report; the returned
message is the report, piped into the verdict on stdin, and the message to the resumed worker names
no `commands.workerReport`.

## Left-out `CLAUDE.md` edit

A deviation starting `CLAUDE.md edit left out:` names a planned edit the worker was not allowed to
make. Only the user approves it: it is never resolved from `.batch-context.md`, the phase file or
settings, and the worker is never resumed for it, because an approval relayed through an agent
message does not authorize the edit.

Ask one `AskUserQuestion` call with one question per such deviation of the report
(**Dialog Size** in `interaction-policy.md`: at most 4 per call, more in further calls), each framed per
`<plugin-root>/references/interaction-policy.md`'s **Decision Question Context**: the question
text names the phase, each file, where the text goes and the new text in full (a long text goes
into the option's `preview`). Options: **Apply it** · **Leave it out**.

- **Apply it** → this session makes exactly the reported edit with `Edit`, runs the checks of the
  phase's `## Verification` that read the file (including those skipped for this reason), stages
  only the edited files, commits them as their own commit (subject in `codeLanguage`, the usual
  attribution lines, no `CFQ-*` trailers; the phase stays closed, no `phase reopen`) and pushes
  with a plain `git push`; a failed push is reported, not fatal. Print
  `✅ CLAUDE.md Edit  applied · <sha>`. An `old` text that does not match the file, or a check that
  fails after the edit, is shown to the user, nothing is committed, and the text is parked as a
  `plan/` entry through `bin/cfq note plan`.
- **Leave it out** → nothing changes, the deviation stays in the ledger and the batch continues. A
  check skipped for this reason needs no further question.

A report with other triggers or other skipped checks gets their question from section 3 afterwards.

## 5. Phase summary and batch end

Render the worker's report as `<plugin-root>/references/ifq-phase.md`'s existing **Phase Summary**
block (`implemented`/`verification`/`deviations`/`observations` map onto
`Implemented`/`Verification`/`Deviation`/`Observation` directly), adding one line per path in `parkedPlanEntries` — the verdict's (the worker's `outOfScope` findings it parked) and the worker's own framework entries — then print the verdict's `statusLines` entries
below the block, each `text` exactly as returned. Batch end — `nextPhase: null` —
follows `implement-for-queue/SKILL.md`'s **Batch Done** in full.

## 6. Fallback to classic

This section applies only while the phase is still open. A spawn that fails outright, a `worker
brief` call that exits non-zero, or a worker that returns nothing usable (malformed report, no
report at all), does not end the batch: the orchestrator
implements that phase itself, in-session, exactly as `<plugin-root>/references/ifq-classic.md`'s **Implementation** step would, and prints one `⚠️` line naming what failed before
falling back. `<plugin-root>/references/ifq-classic.md`'s own phase announcement (`bin/cfq brief "<batch-dir>" --phase <NN>`)
refuses while `orchestratorMode` is still on, so this in-session fallback calls it with
`--classic-fallback` appended — the flag that is what makes this documented fallback pass the
gate. Its printed block is the same text step 2 already rendered from `announcement` for the
worker that failed to spawn, so it is not printed again here — the call is made only to satisfy
`ifq-classic.md`'s own **Implementation** step, never to show a second announcement for the same phase.
This fallback exists to keep a batch moving on an occasional spawn failure — a *repeated* fallback
within the same batch is worth investigating, not silently absorbing.

## Sub-agent type

A plugin agent at `agents/cfq-phase-worker.md` in plugin `cfq` resolves as `cfq:cfq-phase-worker`
(plugin-namespaced) when spawned via the `Agent` tool — the documented Claude Code convention for
plugin-provided sub-agents, and the form recorded here.
