# Orchestrator Mode

`implement-for-queue`'s second mode: the session spawns one `cfq-phase-worker` sub-agent per phase
instead of implementing in-session, and decides between phases whether the next one starts. Loaded
only when `policy.orchestratorMode` is `true` — on by default. Everything the worker itself does
or returns is defined in `<plugin-root>/agents/cfq-phase-worker.md`; this file is the
orchestrator's own loop around it.

## Contents

- 1. Per phase, before spawning
- 1b. Lean phase: fill it in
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
  `STOP` branch, and the session ends on `bin/cfq brief "<batch-dir>" --banner`. The batch resumes in a
  fresh `/ifq` session with the remaining phases untouched in `impl/`. A call that returns `STOP` never also asks the `WARN`
  question below.
- `WARN` (a rate-limit reason) carries the same three-option question as classic mode's
  `<plugin-root>/references/ifq-phase.md`'s **Phase Announcement** — identical wording, identical
  options, no second variant. The question's text states the phase number, its title and the
  rate-limit reason itself.

The Size Gate itself does not run for the worker, and `onePhasePerSession` has no effect on this
loop at all: every worker starts on an empty context window, so neither applies to it. Both are
about the *worker's* session specifically — the `bin/cfq ctx` call above is about the
*orchestrator's own* session and is the only capacity check this loop has.

## 1b. Lean phase: fill it in

Applies when the preflight's `planStyle.style` is `lean` and the open phase file has no `## Changes`
heading. A respawn or an escalation of the same phase finds `## Changes` present and does not fill
again. The session fills the phase file in before section 2's `worker brief`, so worker, tester and
lint read an ordinary phase file.

1. Read the phase file and `.batch-context.md`, then the code the phase touches, and only as much of
   it as the phase needs. Locate tasks go to Explore agents per
   `<plugin-root>/references/explore-escalation.md`; a question that needs judgement is read by the
   session itself.
2. With the `Edit` tool, add `## Context`, `## Affected Files`, `## Changes` (numbered steps),
   `## Verification` and `## Model` to the phase file, following rules 4, 6, 7, 10 and 13 of
   `<plugin-root>/references/phase-quality.md`. Every `## Acceptance` bullet, the failure case
   included, is covered by at least one check; a phase that changes no behaviour writes
   `No behaviour change: <reason>` on its own line in `## Verification`. `## Model` names the cheapest entry of
   `policy.workerModels` the session trusts with the phase, with `Effort:` and `Reason:`.
3. Never edit `## Summary`, `## Goal`, `## Acceptance`, `## Risk` or `## Out of Scope`, and never edit
   code or tests.
4. Run `bin/cfq lint "<batch-dir>"`. Findings → fix them once and run it again; findings still
   there → handled like section 3's `STOP`, with the findings as `errors`.
5. Print `✅ Fill-In  <NN> · <n> steps · <m> checks · <model>`, with the number of numbered steps,
   the number of checks in `## Verification` and the model `## Model` names.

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
(after a resume, section 4 applies instead). The result's `statusLines` are printed as returned;
the array is often empty. The text of a `Check Skipped` line and every question put to the user
follow **Plain Messages** in `<plugin-root>/references/output-format.md`.

- `TEST` → follow section **3a. Tester**. Under `--defer-commit`, while the phase is still open, a
  `green` report reaches the verdict only this way: `NO_REPORT`, or `CONTINUE` / `ASK` on a `green`
  report, means no handover is stored. Never pipe the report on stdin then; resume the worker
  (section 4) to store it with `--message-file`.
- `CONTINUE` → render the phase summary (step 5 below), then back to step 1 for the next phase.
- `ASK` → resolve what can be resolved from `.batch-context.md`, the phase file and settings;
  relay only what genuinely can't be resolved as one `AskUserQuestion`, worded per **Plain
  Messages**. This covers both the
  self-reported `triggers` (`omitted`/`dependency`) and a `status: "question"` report — `verdict`
  already tells them apart, the orchestrator doesn't re-classify. A planned check the worker
  reported as `skipped` is no trigger and no question: the verdict lists it in `skippedChecks` and
  as one `Check Skipped` line in `statusLines`, printed with the others, and the phase goes on.
  A deviation starting `CLAUDE.md edit left out:` is not resolved this way; it follows
  **Left-out `CLAUDE.md` edit** below, before any other question of the same report. A skipped check
  whose `reason` starts `depends on the left-out CLAUDE.md edit` is part of that path.
- `ESCALATE` → the worker judged the phase harder than planned. Read `handover.remaining` and
  choose one of three moves. More effort fits when the remaining work is hard thinking on code the
  worker already understands (a race that still reproduces, a design choice whose options the plan
  names). A stronger model fits when the work is beyond what this model can do even with more
  effort (the code differs from the plan in many places, the same file is misread repeatedly).
  Asking the user fits when the remaining question is missing information or a decision only the
  user can give.
  The brief call's `escalation` object names what is possible: a move whose value is `null` is not
  available (`nextEffort` for more effort, `next` for a stronger model). With both `null`, or when
  neither retry fits, handle it exactly as `ASK`, with the worker's `handover.remaining` as the
  question.
  - Effort retry: write the verdict's `handover` object to a temp file, re-run `bin/cfq worker
    brief "<batch-dir>" --phase <NN> --effort-override next --handover-file <file>` (plus
    `--defer-commit` when section 2 requires it), print `⚠️ Escalation` with the phase and
    `effort <from> → <to>` and `handover.remaining` on a `   └ ` sub-line, and spawn a new worker
    with the new call's `prompt`, `model` and `effort`; the handover reaches it through the
    rewritten briefing file. No question.
  - Model retry: the same, with `--model-override <escalation.next>` instead, printing
    `<from> → <to>` of the model; the effort is the base value (`workerEffort`), not the raised
    one. No question.
  - At most two retries per phase and session, one of each kind; `escalation.used` of the next
    brief call enforces it, so no memory of the session is needed.
- `STOP` → the batch ends. `errors` prints unmodified, exactly as `<plugin-root>/references/ifq-classic.md`'s **Implementation** red case does, and those `statusLines`
  are printed right after `errors`; run `POSTCHECKS` and end on
  `bin/cfq brief "<batch-dir>" --banner --failed <NN>`.

## 3a. Tester

Runs on a `TEST` verdict: the phase is staged and not committed. Keep that result's
`parkedPlanEntries`; section 5 lists those of every `TEST` result of the phase. Tester findings shown
to the user follow **Plain Messages** in `<plugin-root>/references/output-format.md`.

1. Run `bin/cfq tester brief "<batch-dir>"`. On `TESTER_OFF`, continue at step 4 directly.
2. Spawn one `cfq:cfq-phase-tester` sub-agent with the call's `prompt` as its prompt, `model` as its
   model and `effort` as its effort.
3. When it returns, run `bin/cfq tester verdict "<batch-dir>"`, print its `statusLines` and follow
   its `verdict`: `COMMIT` (step 4), `FIX` (5), `ESCALATE` (6), `RETRY` (7) or `ASK` (8).
4. `COMMIT` → `bin/cfq worker commit "<batch-dir>"`. Its `statusLines` are
   printed where section 5 prints the verdict's. Its `verdict` is handled like section 3's
   `CONTINUE` / `ASK`, with its `report` as the phase-summary source. `STOP`, `TREE_CHANGED`,
   `TESTER_NOT_PASSED` or `NO_HANDOVER` → handled like section 3's `STOP`, with the result's
   `detail`; the phase is still `open`, so only `--failed <NN>` makes the banner report it.
   `TESTER_NOT_PASSED` means the tester has not passed the phase: go back to the matching step (1
   when no tester ran, 5 to 8 for the open verdict) and never repeat the commit unchanged. A
   `COMMIT` whose result carries `planErrors` is committed like any other `COMMIT`, with no question.

   `bin/cfq worker commit "<batch-dir>" --accept-findings "<reason>"` has two uses only: the user
   accepted the phase in step 8, or the orchestrator ran the failed check itself, without its output
   filter or otherwise, and proved every finding false, the reason naming that command and its
   result in one sentence. It never replaces a tester run and never covers a finding not checked by
   hand; the returned `Tester` line is printed like any other.
5. `FIX` → send the `findings` to the same worker per section 4 (`SendMessage`, a follow-up that
   stores the report again). After its completion, run section 3's `--from-file` verdict call again;
   it returns `TEST` again.
6. `ESCALATE` → like section 3's `ESCALATE`. The handover is `{"done": report.implemented,
   "remaining": <findings joined>, "filesTouched": report.filesTouched}`, `report` being the last
   `TEST` result's. With neither `escalation.next` nor `escalation.nextEffort` available, run one
   decision round instead: send the findings to the same worker per section 4
   (`SendMessage`) with the instruction to fix them and store the report again, or, only when a fix
   needs a decision from the user that `.batch-context.md`, the phase file and the settings cannot
   give, to end with a `question` report. The worker never discards a finding. After its
   completion, run section 3's `--from-file` verdict call again: `TEST` continues at the tester,
   `ASK` is relayed as the worker's question.
7. `RETRY` → from step 1 again. A `COMMIT` that follows two tester failures carries a `Tester`
   warning line (`unavailable twice · committing unchecked`); it is committed like any other
   `COMMIT`, with no question.
8. `ASK` → the tester failed again after the decision round. Relay the `findings` as one
   `AskUserQuestion` per section 3's `ASK` rules, framed with the findings (per **Plain Messages**)
   and the question whether to accept the phase, send it back or stop the batch. A phase the user
   accepts despite the findings also runs `bin/cfq note followup "<repo-root>" --batch <batch-name>`
   with those findings and the result's `planErrors`, one item each (**Batch Follow-Ups** in
   `<plugin-root>/references/queue-entries.md`). The commit of an accepted phase passes
   `--accept-findings` with the user's decision as the reason.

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
- **Leave it out** → no file changes, the deviation stays in the ledger and the batch continues. Run
  `bin/cfq note followup "<repo-root>" --batch <batch-name>` with one item naming the file and the
  missing text in one line (**Batch Follow-Ups** in `<plugin-root>/references/queue-entries.md`). A
  check skipped for this reason needs no further question.

Other triggers of the report get their question from section 3 afterwards; skipped checks never do.

## 5. Phase summary and batch end

Render the worker's report as `<plugin-root>/references/ifq-phase.md`'s existing **Phase Summary**
block (`implemented`/`verification`/`deviations`/`observations` map onto
`Implemented`/`Verification`/`Deviation`/`Observation` directly), adding one line per path in `parkedPlanEntries` — the verdict's (the worker's `outOfScope` findings it parked) and the worker's own framework entries, and one `Deviation` line per entry of the `tester verdict` result's `planErrors`, written `plan error: <item> — <proof>` — then print the verdict's `statusLines` entries
below the block, each `text` exactly as returned. The block's lines, the `plan error:` lines and the
text of a `Check Skipped` line follow **Plain Messages** in
`<plugin-root>/references/output-format.md`.

The banner comes after those status lines (the verdict's or `worker commit`'s), because it reads
`status.json`, and is the only "done" statement: `bin/cfq brief "<batch-dir>" --banner --continue`
while the session goes on to the next phase (**Closing Reports** in `implement-for-queue/SKILL.md`
lists the other forms). After the batch's last phase the only banner is the one of `bin/cfq finish`:
batch end — `nextPhase: null` — follows `implement-for-queue/SKILL.md`'s **Batch Done** in full.

**Lean batch: goal check.** For a lean batch, after the batch review (when it runs) and before
**Batch Done**'s `bin/cfq finish`, run each command of `.batch-context.md`'s `## Goal Check` as
written, with filtered output, and print `Goal Check` as `✅` or, for a failure, `❌` with the
failing command on a `   └ ` sub-line.

- All commands pass → `bin/cfq finish "<repo-root>" "<batch-dir>" "<branch>" --goal-check pass`.
- A command fails → one `AskUserQuestion`, worded per **Plain Messages** in
  `<plugin-root>/references/output-format.md`, with three options:
  - **Add a fix phase** → write a lean phase file numbered after the last phase, whose
    `## Acceptance` is the failing check, and run `bin/cfq park "<repo-root>" "<batch>" <high|normal>`
    with the batch's own priority and no other arguments, which adopts it; continue at section 1.
  - **Finish anyway** → `bin/cfq finish … --goal-check fail`.
  - **Stop** → end on `bin/cfq brief "<batch-dir>" --banner`; the batch stays open.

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

A lean batch has no classic fallback: a failure of that kind is handled like section 3's `STOP`.

## Sub-agent type

A plugin agent at `agents/cfq-phase-worker.md` in plugin `cfq` resolves as `cfq:cfq-phase-worker`
(plugin-namespaced) when spawned via the `Agent` tool — the documented Claude Code convention for
plugin-provided sub-agents, and the form recorded here.
