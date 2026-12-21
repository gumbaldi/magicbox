# Design Notes

Why cfq's skills behave the way they do. Not loaded by any skill — history and rationale that used
to sit inline in skill/reference/agent prose, where every implementing session paid for it on every
turn. New rationale belongs here, not back in skill text.

## ifq: why a blocked-and-in-progress batch still waits

A batch that is both blocked and in-progress could in principle auto-resume, since it already has
work started. It doesn't: auto-resuming would restart work whose dependency reappeared after the
batch was started, so it waits like any other blocked batch instead.

## ifq: why the start gate was added

`SKILL.md` used to state plainly that invoking `/ifq` is itself the intent to start a batch, no
confirmation question — a deliberate choice, made to keep the session moving without an extra
round trip on every run. It was reversed on the user's request: the session now shows the batch
overview and the full queue and asks before touching anything, because "just start" gave no
chance to pick a different batch, or to notice a wrong one was about to be worked, before the lock
and branch were already committed to. A future reader finding the gate should not read it as
leftover caution to be trimmed back to the old behaviour — it replaced a decision that was tried
and explicitly walked back.

## ifq: why the WARN phase-announcement options changed

The three-option WARN prompt (Go/Handoff/Cancel) replaced an earlier version whose effective choice
was "start anyway, but it will hand off immediately without implementing" versus "cancel" — two
ways of not implementing, dressed up as a real choice. Handoff is the honest name for what used to
be the forced outcome of "start anyway".

## ifq: why the Stop Rule has only three triggers

A fourth trigger used to sit here — files changed that `## Affected Files` does not list. It fired
only after the phase had already gone green, which made the question it raised unanswerable in
practice: the work was done, the change was evidently necessary, and the only sensible answer was
"yes, continue". That made it a confirmation prompt, not a gate. **File-Scope Deviation** replaces
it: the same mechanical comparison, made mandatory and recorded instead of interrupted for.

## ifq: why cross-references are broken by step renumbering

Cross-references used to name steps by number (`Step 5`, `Step 9`). Every renumbering broke at
least one: Step 3 once claimed to have "resolved Steps 1, 2 and 3a"; Step 8 once pointed at "Step 5"
for a call that had moved to Step 9. Cross-references now name the step instead (`**Size Gate**`,
`**Batch Done**`), so a renumbering can't silently leave a stale reference behind. The `Section Map`
table is the one place step numbers still appear on purpose — it *is* the numbering.

## pfq: why Self-Critique of the Phase Cut exists

Observed in batch `009`: six phases were cut, the user said "write the plans", and only
afterwards, asked unprompted, did re-examining the cut within one turn produce a differentiated
answer — three phases clearly justified, one only a precondition, one delivering a different
benefit than assumed, one weak enough to drop. The batch went from six phases to five. Under the
rule this incident produced, the drop would still have prompted one question; the two narrowings
would have been made silently and reported. The specific failure mode: a phase enters the batch
because the user picked it from an option list the planner itself wrote, and a step that only asks
the user to review the plan cannot catch that — the user is reviewing a proposal built from their
own earlier answer.

## pfq/ifq: why decision questions explain their context first

In a `pfq` session (2026-09-23), the planner explained its hypothesis in a dense paragraph written
in code identifiers, then asked only "what should happen?". The user answered: "Ich verstehe den
context nicht. Wenn ich Entscheidungen treffen soll brauche ich mehr Details: worum geht es, was
ist das Problem, wie kann man es lösen." `interaction-policy.md`'s **Decision Question Context**
exists so a decision question always states what it's about, what the problem is, and what each
option costs, in the user's own terms, before asking — not just in `pfq`, since `ifq`'s branch and
self-critique questions have the same shape.

## ifq: why the base-branch question always fires

`new`-branch base resolution used to ask only for the `newerCandidate` case, picking
`highestBatch`/`main` silently the rest of the time. That hid a real decision: unmerged batches
chain onto each other, so which branch a new one builds on decides which earlier, still-unmerged
work it inherits — a silent pick could carry work the user didn't expect to see land in this batch,
with no chance to notice before the branch was already cut. Asking every time, with the derived
base recommended first, keeps that choice visible without changing which branch usually gets picked
in practice — decided in the same interview that added `resume`/`start`.

## ifq: why `.dependsOn` never picks the base branch

Reported from `/home/code/git/kankuri` (batch 031 depending on 028, 2026-09-28): the new branch was
recommended on the stale dependency branch `cfq/028-…` while newer unmerged batch branches
`cfq/029-…` and `cfq/030-…` already existed — `bin/cfq branch plan` used to derive the base from
`.dependsOn` first (two now-removed `baseSource` values named after the dependency chain itself)
and only fall back to the chain decision when no unmerged dependency branch
existed at all.

`.dependsOn` is a selection gate, not a base-branch signal: a batch whose dependency isn't yet in
`impl/done/` is already never offered by `/ifq` (**Batch Selection Rules** in
`references/ifq-batch-start.md`), so by the time a branch is actually cut for a batch, every
dependency it names is already implemented — its work is either already folded into the newest
unmerged batch branch (the routine case) or already merged into `main`. Basing on the dependency
branch itself could then only ever produce a base *older* than the one the chain decision would
already pick, exactly the kankuri incident. The fix removes both of those `baseSource` values
entirely — the chain decision is now the only base path, unconditional.

The rare case an unmerged dependency branch does diverge from the chain — most commonly a
non-numbered branch the chain logic never considers as a candidate at all, or one abandoned in
favor of a parallel branch — still needs a safety net rather than silently vanishing: every
`uncontained` entry gained a `dependency` boolean, `true` when that branch is also named by the
batch's own `.dependsOn` and is missing from the chosen base. An entry appended this way (one that
never became a chain candidate on its own) never flips `baseSource` — it's a warning surfaced in
the base-branch question, not a vote for a different base.

The base-branch question itself was later cut down to a short menu; see "ifq: why the base-branch
question offers at most three branches" below.

The rule holds for the base itself. The one exception is the fallback when the batch branches form
no chain: there the batch's unmerged dependency branches filter and rank the candidates (the newest
tip commit among the branches that contain all of them, else the one that lacks the fewest), and
`baseSource` names the reason (`"dependencyTip"`, `"fewestMissing"`). Reason: a single unrelated
batch branch made the chain search fail, and the highest number won although a newer branch
contained every dependency (reported from another repository, 100 commits missed). Rejected:
ranking by commit time even without dependencies, because an old side branch with one fresh commit
would win; and a new strategy value or setting that switches the rule back, because the base
question before every checkout already lets the user overrule the recommendation and strategy
`newest` stays the number-based way back.

## ifq: why the base-branch question offers at most three branches

The previous question listed the base, two more candidates and `main` because they existed. The
user (2026-10-04) wanted nothing shown without a reason: the newest branch recommended, the newest
batch branch offered only when the newest branch is not one, an on-demand list of ten, and a
free-text field for anything else.

Among batch branches the batch number, not the commit date, decides "newest": the highest batch
normally contains every earlier one and loses least when an older branch gets a late commit. That
late commit is then offered as its own option and named in a warning in the first question.

A deviation from the recommendation that drops unmerged batch branches is confirmed in a second
question, because a new batch normally builds on all earlier ones and such a pick is almost always
a mistake. The recommendation itself is never confirmed twice: what it lacks is already stated in
the first question.

The list is its own `branch list` verb because the path is rare, and a preflight result that
carried eleven rows every time would cost tokens in every session.

## pfq/ifq: why framework findings never go through SendFeedback

Reported from `/home/code/git/kankuri` (2026-09-28), more than once: a session — typically in a
follow-up conversation after `/ifq` or `/pfq` had already finished — drafted a finding about cfq
itself through the general Claude Code `SendFeedback` tool instead of `bin/cfq note plan
--framework`. `SendFeedback` reaches the Claude Code product team, not the cfq maintainer, so the
finding was never seen; the most recent instance was the branch-base finding fixed in batch `047`
phase 01, itself first reported that way.

The rule already lived in `references/queue-entries.md`'s **Plan Entry** section, but that file is
a cold-path reference `ifq` only reads when actually parking out-of-scope work — it never covered
the follow-up-conversation case, since by then the parking step had already run or never runs
again. The fix states the rule in both worker `SKILL.md` files' opening paragraph, not only in the
reference: a `SKILL.md` stays in context for the whole conversation, follow-ups included, while the
reference is loaded only on the parking path itself.

## pfq: why Phase Quality's five rules exist

One `/ifq` phase burned far more tokens than the task itself required — not the logic, the
debugging: a raw `bash -x` trace dumped whole into context, and a dozen one-off shell smoke tests
instead of one test file. The five rules in `references/phase-quality.md` turn that incident into a
standing checkpoint, not a one-time lesson repeated only in a post-mortem.

## cfq: why the report portal is data files plus a fixed viewer, not one rendered page per batch

The retired per-batch design (`bin/cfq report html` writing a standalone `<batch>.html`, plus a
second hand-rolled `index.html` listing them) meant every batch re-rendered its own copy of the
same header/table/section markup, and the "collected tree" (`reportDir`) and "repo-local" layouts
were two separately maintained code paths generating two different HTML shapes for the same data.
Splitting the page in two — one fixed viewer shell (`portal/index.html`, the `portal/*.js` scripts, `style.css`,
installed once per `reports/` root and version-stamped so a resync only recopies it when the
plugin's own version moved on) plus one plain data file per batch/entry — means a plan edit, a new
phase result, or a closed `todo/` card each touch exactly one small file, the shell never
regenerates, and there is exactly one rendering path (the viewer's own JS) instead of three
(per-batch HTML, collected-tree HTML, and now a second attempt at either). The `reportDir` mirror
and the repo-local copy stopped being two layouts for the same reason: both write the same data
shape, just to two different roots.

Data files are `.js`, not `.json`: browsers refuse `fetch()` of a local file under `file://`
(`CORS request not http`), which every one of these pages is opened as — no server, no build step,
just opening a path from a file manager or the link `/ifq` prints at batch end. A `<script src="…">` tag has
no such restriction, so each data file registers its payload on `window.CFQ_DATA["<key>"]` as a
side effect of merely being loaded, and the viewer reads it back off that global instead of issuing
a request for it.

## pfq: why `changes-steps` is a warning, not a finding

`/ifq`'s Lint Gate ends the session on a finding, so making the numbered-steps rule a finding
would lock out every batch parked before the rule existed. The lint reports it as `warn:`, and
the digest falls back to a minimal rendering for such a batch.

The digest reads `## Changes` instead of a separate summary section on purpose: a second text
describing the change could drift from the instructions the implementer actually follows, whereas
the steps shown at the gate are the steps `/ifq` executes.

## cfq: why usage is counted per `message.id`

Claude Code writes one transcript line per content block of an API response, and every one of
those lines repeats that response's `usage`. Summing per line counted a response with a thinking
block, a text block and two tool calls four times, which made every recorded number roughly twice
too high. A turn is one response, so lines are collapsed to one entry per `message.id` before
anything is summed.

## cfq: why sub-agents are attributed through `toolUseId`, not a time window

A phase's worker runs inside the window between two records, but so does anything else that
happens in that window — a worker whose session spans a record boundary was either counted twice
or clipped, and a worker that outlived the commit by its closing message fell outside. The spawning
`Agent` tool call is an exact link: its id is written to the sub-agent's own `meta.json`, and the
call sits in exactly one record's span. A time window stays only as the fallback for a sub-agent
without a usable link.

## cfq: why settling happens on the next cfq mutation, not in a session-end hook

A record is written at commit time, and the session keeps producing turns after it (the worker's
closing message, the orchestrator's summary), so the first numbers are always a little low. A
session-end hook would fix that, but it is a new hook class: another place that can fail, that
every installation must wire up, and that does not fire when a session is killed. Settling on the
next mutating cfq verb in the repo needs no new wiring and happens in every case where the queue is
used again. The cost is that a record stays provisional until then, which the portal shows as such.

## cfq: why cost has no price table

Prices change, differ per plan and per cache tier, and a stale table makes a confident wrong
number. Turns and tokens per model are facts read off the transcript, comparable across batches, and
enough to see where a batch spent its effort. A currency figure would add a claim cfq cannot keep
correct. The user confirmed tokens over currency again in batch 063, when the portal's cost views
were rebuilt around output tokens.

## cfq: why flags are computed in Python with constant thresholds

The portal's flags (`warn`, `info`) are a property of the data, not of the viewer: computing them in
`cfq_lib/flags.py` makes them deterministic, testable without a browser and free of model tokens,
and lets the overview and the batch page agree by construction. The thresholds are constants, not
settings, because a setting nobody tunes is one more thing to document, migrate and keep
consistent; a threshold that proves wrong is a one-line change with a test.

## cfq: why old-count telemetry was deleted rather than migrated or marked

Records written before per-response counting are wrong by about a factor of two, and the transcripts
needed to recompute them are often gone. Migrating would have produced numbers that look exact and
are not; marking them would have meant a special case in the portal, the flags and every
aggregate for data that will never be correct. Deleting them once, with a one-off command that is
not part of the plugin, keeps every reader free of a legacy branch. The files are git-ignored, so
the deletion cannot be undone, which was accepted.

## cfq: why the portal writes one file per batch and derives every path from its key

A batch page needs its plan, results, cost and notes; one file per batch means a phase commit
rewrites one file and the viewer loads only what the route needs. The path is the payload's
`window.CFQ_DATA` key plus `.js`, with no lookup table in between: the data layer, the viewer, the
`reportDir` mirror and the tests all compute it the same way, so a path that disagrees with its key
is a bug a test finds, not a mapping somebody forgot to update. The earlier mismatch — the viewer
loading a nested `batch/<name>/…` path while the writer produced a dotted file name beside it —
left every batch page empty.

## cfq: why the portal links to an editor instead of editing in the browser

Editing a parked plan from the portal could have been an in-browser edit mode. It is not: the portal
is a `file://` page, and a browser page cannot write files. A local edit server (`portal serve`) was
rejected as too large for the gain — it brings a process lifecycle, write authorisation and
conflicts with a running `/ifq` that reads the same files. So each editable item carries an "Open
folder" link (a URL of the VS Code family) and a "Copy path" control, and editing happens in the
user's own editor.

The links name folders, not files. VS Code opens a folder from
`vscode://vscode-remote/wsl+<distro>/<path>`, but the same link for a single file opens an empty
window on the user's host. A trailing `:line:col` is the reported way to force a file
(microsoft/vscode#108257), and it is unreliable and was never tested there. The user chose folder
links only: a phase links its batch folder, an entry its `plan/` or `todo/` folder, a batch its batch
folder, and "Copy path" still copies the file's own path. The `:1:1` suffix was rejected for that
reason.

The links target the repo-local files, never the `reportDir` mirror: a plan edited in the mirror
would not be the plan `/ifq` reads. For the same reason the printed report link points at the
repo-local portal.

A filtered portal sync rebuilds a batch outside the filter when any file in its directory is newer
than its data file, instead of always rebuilding everything. That is what makes a hand edit show up
without a full sync; the user preferred the mtime check to an unconditional rebuild. Measured on 80
batches, a full rebuild took 0.24 s against 0.19 s filtered, so the check buys little speed and
mainly keeps the sync cheap as the number of batches grows.

## cfq: why acknowledging a warning is a CLI command that writes `report.json`

A warning in "Needs attention" that the user has accepted should stop counting as a problem. The
report is a set of static files read over `file://`, and a browser page cannot write them. The data
layer already re-syncs the portal after every mutating verb, so a command plus a copy button gives
acknowledgement without a server: **Acknowledge** copies `bin/cfq flag ack …`, the command stores
the acknowledgement in the batch's `report.json` under `acks`, and the next sync marks the flag
`acked` and leaves it out of the list, the badges, the Flags column and the Flagged filter. Nothing
is deleted, the batch page keeps showing the acknowledged warning, and `flag unack` reverses it.

The fingerprint of an acknowledgement is `(code, phase, text, detail, attempt)`: the text, the cause
line and the attempt number are part of it, so a warning that changes or a phase that runs again is
never hidden by an old acknowledgement. `security-new` is deliberately not acknowledgeable, and
neither are the self-resolving states; a new security finding must be looked at, not dismissed.

Two alternatives were rejected. A local server for one-click acknowledgement would break the
file-only design of the portal for the same reasons as a local edit server (process lifecycle, write
authorisation). Acknowledging a whole phase at once was rejected because it would hide a new warning
of that phase behind an old decision; an acknowledgement applies to one warning.

## cfq: why phase state lives in `status.json` and the directories only mirror it

Until now a phase's state was inferred from where its file lay: in the batch directory it was open,
in `done/` it was done. That left no place for a third state. A phase the user wanted to leave out
had to be deleted or faked as done, and a red phase was only visible in `report.json`. Every script
that needed a state globbed the directories and re-derived it, each a little differently. A status
file gives the state one writer (`cfq_lib/phase_state.py`) and one reader path, so every consumer
agrees by construction.

The directories stay as a mirror because they cost nothing and are what a person sees when they open
a batch. `status.json` wins when the two disagree: a file moved by hand or a crash between the move
and the write is then a recoverable mismatch that `batch verify` reports and `batch recover` fixes
by moving the file, whereas trusting the directory would let an accident rewrite the state. Only a
phase file with no entry at all is adopted by where it lies, since there is nothing to contradict.

`error` still blocks. It is retryable, not terminal, and the lowest-numbered open-or-error phase is
always the next phase, exactly as before this change; letting the batch step past a red phase on its
own would turn a failure into silent skipped work. The only way past it is an explicit skip.

A skip is user-only because skipping is a scope decision, and a cheap model working under a failing
verification is the worst place to make one. The model may suggest it; the verb, the argument and
the start-gate option all require the user to act. A skipped phase's plan is not thrown away: the
reason and the plan text go to the `plan/` inbox at the batch's end, so the next planning session
can pick the work up.

The migration of existing batches is a throwaway script under `tools/`, not a `bin/cfq` verb, a new
status or a read-time fallback. cfq runs on two machines, each repo needs the migration once, and a
verb, a `MIGRATION_REQUIRED` status or a derive-on-read branch would be framework code that lives
on in every reader long after its single use. A batch without a readable `status.json` is handled
the same way everywhere, whatever the cause: it is not offered and the verbs refuse. The script and
its README note are deleted together once both machines are migrated.

## ifq: why a phase ends in a script-rendered cost line

The user asked on 2026-10-04 to see what a phase cost when it closes. The `Cost` line is rendered by a
script because a model's own estimate of its token use is never trusted, the same rule as `pfq`'s
final report: the numbers come off the transcripts, the model only prints them.

It rides on `phase commit` (classic mode) and `worker verdict` (orchestrator mode) because both calls
already happen, so the line costs no extra turn. It shows the state at commit time; the report portal
shows the settled one once the session is over.

The ledger entry gets a script-stamped `finished` because a record's `wallclock_s` covers only the
session's own transcript and ends when a worker is spawned, which would make the duration of an
orchestrated phase far too short.

Classic mode's red path is left out: `phase record` prints a bare path, and `SKILL.md` is at its line
budget, so there is no room to tell the session to print a line there. Orchestrator mode shows the
cost for red phases anyway, through the verdict.

## cfq: why skill text is written in the present tense

Skill, reference and agent text describes what applies, not how it used to be. A clause such as
"overlap no longer asks" or "as before" costs every session tokens to read, says nothing the
current behaviour does not, and ages into a statement about a state nobody remembers.
`check_no_history_wording` in `tests/test_reference_paths.py` rejects the common phrasings.

Reasons worth keeping from clauses removed under that rule:

- `/rfq` mentions that a batch finished before reports existed has none. Reports arrived with
  v0.2, so older batches in `done/` never got one, and `index` correctly returns `[]` for them.
- `bin/cfq phase commit` adds the `CFQ-*` trailers itself; `changelog commit-message` is the
  script verb that composes them, and a session never calls it directly.
- `ifq`'s `resume` snapshot reuses the script that existed before the snapshot moved into the
  preflight; only the caller changed, not the fields it returns.

## cfq: why an item in `plan/` or `todo/` is called an entry

The files called the same thing "entry", "card" and "queue note". A reader, or a model, that sees
three words assumes three kinds of thing. The one term is "entry" (`plan/` entry, `todo/` entry,
merge entry). Script output, CLI verbs such as `note merge-todo` and `note sweep`, and Python
docstrings keep their wording, because renaming them is a behaviour change, not a prose fix.

## cfq: why every reference file is linked from an entry point

A reference file that only another reference file names risks a partial read: the session loads
the first file, sees a pointer, and may skip it. `check_references_linked_from_entrypoint` requires
at least one direct pointer from a `SKILL.md` or agent definition, with the condition for reading
the file. The pointers inside reference files stay; the rule adds a direct one and removes none.

## cfq: why the SKILL.md budget counts characters

The budget used to be 200 lines. A line count rewarded long lines: a `SKILL.md` stayed under it by
packing more text into each one, while the cost every session pays is the text itself. Claude Code
also re-attaches only the first 5,000 tokens of a skill after a context compaction, so what sits
past that point is silently lost in a long session. The budget is now 16,000 characters on the text
as loaded, with each `${CLAUDE_PLUGIN_ROOT}` counted at its expanded installed-path length.

## ifq: why the SKILL.md is mode-neutral

Orchestrator mode is the default, yet the classic per-phase loop was part of the `SKILL.md` and so
loaded by every session, including the ones that never ran it. The `SKILL.md` now carries only what
both modes share. The per-phase loop of each mode, the batch start, the branch handling and the
batch end each live in their own reference file, named in the `SKILL.md` together with the
condition under which it is read.

## cfq: why commands are Markdown and never share a skill's name

The `.toml` command files were never loaded: Claude Code reads command files as Markdown only. They
are replaced by `pfq.md` and `ifq.md`. A command with the same name as a skill also hides the
skill's description from the session's listing and shows the command's instead, so the three
commands (`cfq`, `pfq`, `ifq`) are short aliases and none repeats a skill name.

## cfq: why the skill prose has eval cases

Nearly all of cfq's behaviour lives in prose that no test exercised: the unit tests cover scripts,
not what a model does when it reads a `SKILL.md`. Each case in `evals/` comes from a recorded
incident, so it pins down a failure that happened once rather than one somebody imagined. A case
tests behaviour only up to the first user question, because nobody answers one in an eval run. The
cases run on demand and never in CI, because every run spends model usage.

## pfq/ifq: why a phase's model comes from its own list, `workerModels`

A phase names its model in an optional `## Model` heading, and the name must be a `workerModels`
entry. A separate list answers "which models a phase may use", apart from `implModels` and
`orchestratorModels`, which gate the model of the `/ifq` session itself. The first entry of
`workerModels` is the default for a phase without the heading, a model override and an escalation
resolve against it too, and an empty list falls back to `orchestratorModels`, then to `implModels`.

The first version of this rule used `implModels` alone, on the user's rule that a model that may
not implement may not be planned: one list answered both questions and a separate setting was
rejected. Batch 070 phase 03 superseded that: the session's model and a phase worker's model are
two decisions, so each has its own list.

## ifq: why a failed cheap phase retries on the default model, and escalation continues on the working tree

Two answers from the planning interview. A phase that failed on a smaller model than the default
runs on the default model the next time, because retrying the same model repeats the same failure.
A worker that judges its phase harder than planned escalates to the next stronger `workerModels`
entry, and that model continues on the working tree with a handover note instead of starting over;
discarding the half-done work would throw away what the smaller model got right. The switch is
made by the orchestrator, which spawns a new worker: a running worker cannot change its own model.

## ifq: why the batch review's "small" is a fixed rule

`batchReviewFindings: auto` fixes small findings in the session and parks the rest. "Small" is a
fixed rule, not a judgment: the fix is at one location, the file is one a phase of the batch already
changed, and it needs no new file, dependency or setting. A judgment call would vary from run to run,
and a fix the reviewer calls small on one run and large on the next is not something a setting can
promise.

## pfq, ifq: why the preflight is injected at load time in both commands

Injecting the preflight with the `` !`<command>` `` syntax saves one model turn per planning session.
The risk was that a load-time command which fails aborts the whole load, and that such commands might
not run under Plan Mode. The user checked the mechanism under Plan Mode with `/cfq`, which already
injects a command. That check covered a command file, not a skill file, so the injection sits in
`commands/pfq.md` and not in the skill: the skill carries the Plan-Mode Gate and stays unchanged on
load, and it runs its own preflight call whenever no injected object is present. A failure cannot
abort the load, because `preflight-plan --injected` catches everything, prints `PREFLIGHT_ERROR` and
always exits 0; there is no shell `||` fallback, because the `allowed-tools` pattern matches the cfq
call only. The injected run is read-only: it defers `note import`, and the skill imports when
`inbox.pendingImport` is above 0. The `preflightInjection` setting (default on) switches it off,
and the `preflight` field on planning records (`injected` or `fallback`, `planning close
--preflight`) is the comparison metric.

`/ifq` injects an argument-free `preflight-impl --injected` the same way, and the one setting governs
both commands. It does not inject when the user typed text after `/ifq`: the argument text
(apostrophes, semicolons) would have to be parsed inside the shell line, so with arguments the skill
runs the preflight itself and no argument text ever reaches a shell line in `commands/ifq.md`.
Rejected: a `--raw-args` mode, because the text still has to reach the process, by environment or
standard input, which is exactly the unclear path; and no injection for `/ifq`, which would leave the
saved turn unused on the common start without text. The comparison metric is the optional `preflight`
field (`injected` or `fallback`) on the phase object of the `report.json` ledger entry; orchestrator
mode leaves it out, because the worker's phase does not run the preflight. The manual check, which an
agent cannot run, is in [usage.md](usage.md).

## cfq: why skill texts keep the full dispatcher path

The bare `cfq` command works on current Claude Code, and skill text would be shorter with it. The
user chose not to depend on the Claude Code version that provides it, so skill and reference texts
keep `"${CLAUDE_PLUGIN_ROOT}/bin/cfq"`, and `<plugin-root>/bin/cfq` inside reference files.

## pfq/ifq: why lint resolves a missing file against pending phases

A file that an earlier phase, or a batch listed in `.dependsOn`, creates does not exist when a later
phase is planned. Lint used to report it as `missing` when the later phase listed it bare, and as
`stale-new` once it existed and was marked `(new)`, so the file failed at every point in time.
Planners worked around it by hiding such bullets from lint and from the overlap check.

Lint now looks the path up in the plan data it reads anyway: only the creating phase marks the
file `(new)`, and later phases and dependent batches list it bare. There is no third marker,
because a marker is one more thing a planner can set wrongly, while the answer is derivable. A
missing file whose creating phase is done, skipped or numbered later stays a blocking finding that
names that phase, and two phases that both mark one file `(new)` are a `duplicate-new` finding.

`stale-new` is a warning only for the next pending phase of a batch that has left planning. A phase
interrupted after it created its files must be resumable, so its own `(new)` files existing is
expected. While `.planning` exists nothing has been implemented, so an existing "new" file is a
plan error and stays a finding.

## cfq: why the default branch is detected and has no setting

Batch finish and the merge entry assumed `main`. A repository whose default branch is `master`, or
another name, got a wrong comparison. `default_branch()` in `cfq_lib/proc.py` resolves it in one
place for every script: `origin/HEAD` first, then `main`, then `master`.

The remote state comes first because a local default branch can lag far behind it, and the finish
comparison must measure against what the remote holds. The local branch is the fallback. No fetch
is added, so the answer is as fresh as the last fetch the user made.

A `defaultBranch` setting is not added. It waits for a repository whose merge target differs from
its default branch, which none of the managed repositories is.

## ifq: why the start prints the batch overview only

`/ifq` printed the phases twice at its start: the batch overview, and a flat listing of all phases
below it. The listing repeated the overview and cost input and output tokens in every session. It is
dropped without a replacement, and `batch.briefText` leaves the preflight result.

Priority is already in the queue listing, which marks a flagged batch, and a batch `/ifq` offers has
no open dependency, so a header line for either would repeat or state nothing. The dashboard keeps
the flat listing through `bin/cfq brief --with-done`.

## ifq: why no merge entry is written

`/ifq` wrote a `todo/` entry at the end of every batch that asked the user to merge the batch
branch, with a `check:` line that closed it once the branch was merged. In a repository that keeps
its default branch untouched, the entries piled up and were never closed. Merging is the user's own
step and needs no reminder from cfq, so no entry is written and the `note merge-todo` verb is
removed with its tests and documentation. The closing report names the batch branch and the branch
it was cut from on a `Branch` line instead.

The report portal keeps its merged column and reads the state from Git: the batch's branch, or its
last recorded commit, is reachable from the default branch. A squash merge shows as not merged. The
portal raises no flag for an unmerged batch, because an unmerged batch is a normal state.

Rejected: keeping the entry with a setting that turns it off. The user wants it gone, and a setting
would keep the verb, its tests and its documentation alive for a behaviour nobody asked for.

## ifq: why the language checks at finish compare against the batch's base

The language checks at finish compared the batch's changes against the default branch. A chained
batch, cut from an unmerged predecessor, therefore re-reported every finding of its predecessors at
each finish. The comparison now uses the base branch recorded in the batch's changelog block, the
state on `origin` first. The default branch is the fallback when no base is recorded or the base
branch no longer exists.

Rejected: keeping the default branch as the only base. It is the right base for a batch cut from
it and the wrong one for every other batch.

## ifq: why the worker briefing is a file

The orchestrator passed the worker its briefing as the verbatim output of `worker brief`, and a rule
in the prose said to pass it unchanged. The rule did not hold: an orchestrator shortened the
briefing to save its own context, and the workers lost the recorded deviations of earlier phases.
`worker brief` now writes the briefing to `.worker-brief.json` in the batch directory, replaced per
phase, and the orchestrator passes only the path together with the fields it reads itself. A path
cannot be shortened.

Rejected: capping `priorDeviations` in the script, because the worker then no longer sees everything
a phase before it recorded. Also rejected: a hash check between `worker brief` and `worker verdict`,
which detects a shortened briefing after the fact and does not prevent it.

## pfq: why phase files start from a shipped template

`phase-quality.md` and `plan-park.md` referred to "the template" for phase files, but the plugin
shipped none. The planning model copied the format from an old batch, the format drifted from batch
to batch, and the drift cost tool calls in lint and in the phase announcement.
`references/phase-template.md` is now the one skeleton, and a test keeps it in line with
`cfq lint`, so the template cannot fall behind the checks.

Rejected: spelling the structure out in `phase-quality.md`. Every planning session reads that file
in full, and the skeleton is only needed at the moment a phase file is written.

## settings: why a read defaults to the current repo and a write does not

Readers that forgot `--repo` ignored repository values (found 2026-10-07, stop thresholds in the
atlas repository). A read that follows the working directory removes that class of mistake. A
write keeps an explicit target, because a command that changes where it writes depending on the
working directory would silently break existing instructions; `set` only prints a note when the
current repository's file shadows the new global value. The test suite switches the lookup off
(`CFQ_SETTINGS_AUTO_REPO=0`) because it runs from inside a checkout that has its own settings
file.

## Session effort: why it warns and never blocks

The level comes from `CLAUDE_EFFORT`, which Claude Code sets for every command a session runs
through its shell tool, to the level in effect at that moment. The preflight scripts read it
themselves, so the check needs no help from the model.

`high` is the default minimum because Claude Code's own default for the current models is `medium`,
and `/pfq` and `/ifq` are long, rule-heavy procedures that lose steps more easily at lower levels.
`planSessionEffort` and `implSessionEffort` set it per skill; `off` disables the check.

The check never blocks: a forgotten `/effort` switch must not stop a batch, and the request was for
a warning. A missing or unknown `CLAUDE_EFFORT` prints nothing.

The warning is a sub-line of the `Model Gate` status entry both preflights already return. Both
skills print that entry's `text` verbatim, so no skill or reference text had to change (and no
`SKILL.md` had to grow).

## pfq: why the planner must object once

The user asked for it in the planning session of 2026-10-12: a planner that agrees in order to move
on builds a plan on claims nobody checked. That session's own checks are the example. A price tier
that was stated as applying per session applies per request, and the assumption that smaller phases
are always cheaper is contradicted by the per-phase orchestrator cost. Both surfaced only because
the claims were verified before the first question.

The rule asks for exactly one objection, with a reason and an alternative, and then the user's
decision stands. A planner that keeps arguing costs the user more turns than a wrong assumption
would, so a repeated objection, or the alternative planned quietly in place of the request, is the
opposite failure. The rule sits in `references/interaction-policy.md` as **Challenge Duty**, directly
above **Active Interview Duty**, which `/pfq` already reads before its first interview round, so
`SKILL.md` did not have to grow.

## Why report-for-queue and its report verbs were removed

The portal (`<repo>/.claude/cfq/reports/index.html`) shows everything the `/rfq` skill showed, and
it is refreshed deterministically: every batch-affecting `bin/cfq` mutation syncs it. A second
place to read reports gave no new information.

The skill was never used, but it cost maintenance in every skill-wide rework: seven queued phases
had to touch it. Keeping it meant keeping a skill text, two command files and the tests that guard
them, all for a view the portal already covers.

The three verbs `report html`, `report index` and `report detail` existed only for that skill. No
other skill, reference file or script called them, so they went with it, together with their
helpers and tests. The verbs `security`, `set-commit`, `skills`, `last-failure` and `summary` stay,
because `/pfq` and `/ifq` use them.

What a user does instead: open the portal file, or run `bin/cfq portal sync <repo-root>` to
refresh it when `htmlReport` is off.

## security: why hosts are classified by CLI login

The old check knew only `github.com`, so a GitHub Enterprise or GitLab repository silently got no
forge source and the report did not say why.

A host other than `github.com` is classified by the CLI logins, in the order `gh`, `glab`, `tea`,
because the origin URL alone cannot tell the forge type. A guess from the hostname would query a
wrong instance, which is worse than no result. The first CLI that is logged in to the host wins, and
every query runs against the repository's own host.

GitLab findings are counted and listed but never marked fixable, because the API gives no
fixed-version information; a finding without a known fix does not belong in a `security-findings`
entry. Gitea stays reachability-only, because it has no security-alert API: `tea` confirms login and
reachability, and `npm audit` covers the rest.

## models: why orchestratorModels has its own default

`orchestratorModels` used to fall back to `implModels` while it was empty. With `implModels` now
defaulting to `sonnet` and `haiku`, that fallback would let the `/ifq` session itself run on Haiku
on a fresh installation. The default of `orchestratorModels` is therefore `sonnet`, so only the
phase workers may be Haiku. An explicitly empty list still falls back to `implModels`, for a user
who wants that on purpose.

The rejected alternative was to leave `orchestratorModels` empty and document the risk. That would
have made a safe session model depend on every user reading the note before the first run.

## pfq: why phase plans no longer recommend skills

Recommended skills were named in 2 of 971 finished phases (magicbox and atlas), and
`skills_recommended` was empty in all 299 telemetry records. The two halves of the feature also
never met: the telemetry side searched for a German heading (`## Empfohlene Skills`) while the
worker searched for `## Recommended skills`, so nothing could ever have been counted. The planning
rule, the worker briefing, the telemetry field, the report field and the portal column are
removed. The "skills used" half stays, because it is recorded from what actually ran.

## pfq: why every phase opens with a plain-words Summary

The review digest and the `/ifq` announcement used the first lines of Context, and those lines open
with code identifiers. The user's requirement is that a junior sysadmin can follow a plan and
approve it. Every phase therefore opens with a `## Summary` of two to four sentences without code
identifiers, and that section replaces the Context excerpt in both places. A phase without one
falls back to Context, and lint only warns when it is missing, so batches parked earlier keep
working.

## ifq: why the implementer never searches code itself

Across 237 orchestrator phases there were 0 worker Explore runs, so every file a worker read stayed
in its context and was paid again on each later turn. Haiku cache reads cost a tenth of Sonnet's,
so the search belongs on the cheaper model. `implement-for-queue` now always delegates code search
to one `implExploreModel` agent before the first edit and reads only the returned line ranges, in
classic and orchestrator mode alike. The only self-search left is one `grep -n` for an anchor the
phase names, in a one-file phase. There is deliberately no setting to switch back, which was the
user's choice. The effect is measured by the existing `worker` and `worker_explore` telemetry
layers, and rollback means reverting the wording.

## ifq: why a verification run with zero tests is red

Batch 056's ten phases each carried `unittest -k "a or b"`, where unittest's `-k` takes
substring patterns, not boolean expressions: it runs 0 tests and prints `OK`, so every phase looked green without verifying
anything. A `-k` filter with an `or`, `and` or `not` expression is now a `verification-filter` lint
finding, and a run that reports zero tests counts as red in orchestrator and classic mode alike.

## cfq: why the Claude Code advisor is not used

The Claude Code advisor (`advisorModel`) was evaluated and not adopted. It can only be enabled
globally or per session, not per skill or agent, and the model alone decides when to consult it.
Whether its usage appears in session transcripts is undocumented, so cfq could not measure it.
cfq's worker escalation is deterministic and measured, which is the property the advisor lacks.

## cfq: why report summary prints only JSON

The old tab-separated row shifted its later fields with the batch mode, and the report writer miscounted
them. The JSON form names every value, and its five layers (`planning`, `orchestrator`, `worker`,
`explorer`, `worker_explorer`) keep planning apart from the orchestrator and add up to the total.
No second form is kept, because the only consumers were the closing-report reference, `CLAUDE.md` and
the tests, all of which now read the JSON. The cost is that a shell script wanting one number has to
parse JSON instead of cutting a column.

## cfq: why the closing report has no skills line

`by_skill` records only the ambient skill of the session (`cfq:ifq`, `cfq:implement-for-queue`), not
explicit invocations, and it excludes sub-agent and planning records. Workers made no skill calls in
batch 058, so the line carried no information, and it was composed without running the command at all.
The line is dropped while `report skills` stays as a command. The trade-off is that the closing report
no longer hints at skill usage; whoever wants it runs the command.

## cfq: why finish reads the push state from origin/<branch> without fetching

After a push, `refs/remotes/origin/<branch>` is current, so the state read from it is correct at the
moment finish runs. The state means "as of the last push or fetch of this clone", and the `Branch` line
says nothing stronger. A fetch would add a network call to every finish. The preflight values
`remoteState` and `pushable` describe the base branch at session start and are never an end state. The
cost is that a push made from another clone is not seen until this clone fetches.

## cfq: why requiredTools holds names, not commands

The settings file of a repository is versioned, so a command stored there would run on a freshly cloned
repository at preflight, without the confirmation a hook gets. Names are only looked up: a `PATH` search,
or an import search for `py:<module>`. The setting is per repository because cfq runs in repositories
where pytest is irrelevant. The cost is that version checks are not possible.

## pfq: why the security entry names its covering phase

The `security-findings` entry stays when a phase of the batch fixes every fixable critical or high
advisory, because it is the safety net if that phase fails. It names the covering phase and drops the
"decision still open" sentence, so it says what is true: the fix is planned and the entry only records
the finding. The trade-off is one more entry in the queue until the phase has landed.

## ifq/pfq: why question context lives inside the dialog

Text a skill prints before an `AskUserQuestion` call is not visible while the dialog is open, so a
question that needed that text asked the user to decide blind. Every question now carries its context
in the payload itself: the question text, the option descriptions and the preview. The rejected
alternative was to end the turn after a text block and ask in the next turn; it costs a round trip per
question and breaks the flow of a phase loop. There is no switch; the rule is part of the skill text.
A question that lists many items is split by the rule in the next entry.

## pfq/ifq: why a long dialog is split into several questions

The closing question of a `/pfq` session listed every self-made decision and every queue entry in one
question text, and a long list was cut off, so the user decided without seeing all of it. Measured
with the user on 2026-12-01: a question text of 30 lines showed in full; a 60-line text printed before
the dialog was not readable while the dialog was open. The real cut-off is unknown, so the budget is a
setting (`dialogLines`, default 15, a value below 1 turns the splitting off) and doubles as the
rollback switch.

Decision: one decision per question, at most 4 questions per call, further calls for more; inbox
entries as `multiSelect` questions; the closing question always last. It applies to `pfq` and to
`ifq`'s list questions (the `skippedCheck` question and the left-out `CLAUDE.md` edit question). A
decision that cannot be split, such as a single free-text question of a worker, stays one question.
The rule is written once, as **Dialog Size** in `references/interaction-policy.md`.

Rejected: ending the turn with the full text and asking in prose (no dialog, one extra round); a full
text message plus a short dialog (the text is hidden while the dialog is open on the user's client);
an overview file linked from a short dialog (a medium break, and a new file per session).

Cost: more dialog rounds when there are many decisions. Comparison metric: planning turns per planned
phase (`layers.main.turns` divided by `phase_count` of a `planning` record in
`.claude/cfq/telemetry.jsonl`); baseline batch 061 about 7.4, batch 063 about 6.4; review after five
planned batches. Rollback: `dialogLines` below 1.

## pfq: why there is no release question

The user asked for the release question to go. The original reason for it was that a user could not
judge the plan after `/pfq` had released the batch and did not know the plan files were plain Markdown
they could edit. The portal link that ends the report and the "edit by hand" line cover that, and
`/ifq`'s start gate (start or cancel, plus lint) stays the last check before any code is written.

The concern recorded at planning time was that the gate was the only hold between parking and `/ifq`;
the user overruled it. The rejected alternative was a setting `reviewGate` that keeps the old behaviour
as a fallback: it keeps two paths in the skill, the scripts and the tests. Rollback is a git revert.
Leftover `.review` files on disk are ignored by the scan and deleted by `batch ready`.

## pfq: why planning protocol steps are bundled

`planning open` (security, batch allocation, snapshot) and `planning close` (lint, ready, telemetry
record, sync and show, portal link) replace about ten single turns of a `/pfq` session, measured on
batch 063. The rejected alternative was a prose rule to issue independent calls in one turn: it cannot
be checked, and a model skips it under load. The cost is two more commands; the single commands stay
and keep their behaviour.

The comparison metric is the planning turns per planned phase: `layers.main.turns` divided by
`phase_count` of a `planning` record in `.claude/cfq/telemetry.jsonl`. The baseline comes from the
planning records of batch 061 (67 turns, 9 phases, about 7.4) and batch 063 (77 turns, 12 phases, about
6.4); 061 was planned on Sonnet, 063 on Opus. Review the figure after five planned batches.

## pfq: why references are read in groups

`SKILL.md` names its reference files in two groups, A and B, and the session reads each group in one
turn. Phase files are written in one response, and the corrections of one check are made in one
response. Every separate read or edit is a model turn, and the late turns of a planning session run at a
large context, so turns are what the 5-hour limit counts. The rule is text only: the grouping states
which reads are independent, and a script could not know when a session has read them.

## ifq: why the base branch recommendation follows the batch-branch chain tip

Batches build on one another, so the right base for a new batch branch is the tip of the batch-branch
chain, found by ancestry: the batch branch that contains all other batch branches. Recommending the
newest branch by commit date picked `main` or a side branch whenever one of them had a newer commit.
While a batch branch exists, a non-batch branch is never recommended; when the batch branches have
diverged, the result is flagged instead of guessed. The setting `baseBranchStrategy` is the rollback:
`chainTip` is the default, `newest` restores the old rule. The rejected alternative was a "never offer
the default branch" setting, which fixes one wrong answer and leaves the recommendation date-based.

## ifq: why one phase-commit hook, repo scope only

Projects bump a build version or regenerate a file with every commit, and a worker could not be relied
on to remember it. `phaseCommitCommand` runs one shell command in the repository root before every
`phase commit`, after the nothing-staged check. The command stages its own changes and cfq stages
nothing for it, so the hook stays a plain command with no cfq-specific contract. A non-zero exit stops
the commit, the phase stays open and `phase commit` reports `HOOK_FAILED` with the last 20 output
lines; the phase turns red. The command only runs once the user approved that exact text (see the
next entry); an unapproved command stops the commit with `HOOK_UNTRUSTED` instead of running. `CFQ_FIRST_PHASE` lets a bump that belongs to the batch start tell the
first phase from the others. The setting is repo scope only and has no environment override, because a
command from a global file or an environment variable would run in every repository. Rejected: a
separate batch-start hook, since `CFQ_FIRST_PHASE` covers it, and cfq staging the hook's changes, since
that needs a list of paths cfq cannot know. Commits made outside `phase commit` are not covered.

## ifq: why the worker report has structured out-of-scope and check fields

Findings and skipped checks lived as free text in `observations` and `deviations`, where they were
lost: nobody read them again, and a planned check reported as not run looked like a green phase. The
report now carries `outOfScope` (entries with slug and body) and `checks` (planned checks with their
outcome); `verification` stays a string because the report portal reads it as one. `worker verdict`
parks each `outOfScope` finding as a `plan/` entry and gives the verdict `ASK` with the trigger
`skippedCheck` when a planned check was not run. The rejected alternative was keyword matching in
`observations` and `deviations`: it misses what is worded differently and flags what is not a finding.
`strictWorkerReport` (default on) is the rollback; off, the fields are read and nothing is acted on.
The flags counter reports two numbers, the findings parked by the verdict and the skipped checks of the
latest attempt. The question described here was removed later; see the next entry.

## ifq: why a skipped check and a failed tester no longer ask

The `skippedCheck` trigger asked once per skipped check, and in one batch it interrupted the user for a
check that another spec already covered. Now the verdict lists the check as a `Check Skipped` warning
line with its `attempted` and `reason` (`not stated` when the worker gave none) and the batch goes on:
no resume round, no red phase. Rejected: resuming the worker until the check ran, which never ends or
turns red when the environment cannot run the check, and a new setting, because the effect is only a
line and `strictWorkerReport` plus the skipped-checks count in the batch report already give rollback
and comparison. The worker must run every planned check and may not skip one because another test
covers it. The tester re-runs a failing spec once on its own and notes `flaky:` when it then passes; a
tester that is unavailable twice commits the phase unchecked with a `Tester` warning line. Planners
write live and browser specs as one command each, so a single failure is isolated. `worker commit`
rebuilds its result from state when the phase is already done, because the cause of one empty `phase
commit` output was not found and recovery works whatever the cause.

## ifq: why a pre-existing failure is proven at the batch base commit

A worker could call a failing check pre-existing without evidence, and the claim then hid a regression.
The briefing now carries `baseCommit`, the commit the batch branch started from, and the worker calls a
failure pre-existing only when the same check also fails in a temporary git worktree at that commit.
Without that proof the failure is the phase's own. A counter for rejected claims was planned and left
out: the parked findings and the skipped checks already show the behaviour that matters.

## cfq: why path settings accept drive letters and not UNC paths

`reportDir`, `telemetrySyncRepo` and `frameworkRepo` required a POSIX absolute path, which locked out
Windows users. The patterns now also accept `C:\dir` and `C:/dir`. UNC paths (`\\host\share`) stay
rejected: they depend on network state and credentials at the time of the call, and no one has asked for
them. The cost is that a UNC user mounts the share to a drive letter first.

## cfq: why `batch ready` waits for the post-write audit

`/pfq` runs its audit of the written plan files in background subagents, so its turn used to end
with the batch looking finished while the audit was still producing findings; the batch could
then be released, and `/ifq` could pick it up, before the findings landed. A `.audit`
marker closes the gap: `batch audit start` writes it, `batch ready` refuses while
it exists, scan and the preflights report the batch as planning, and the skill ends its
turn with a `⏳ Phase Audit` line until `batch audit done` removes it. Because a held batch is a
behaviour change that could misfire, the `auditBarrier` setting (default `true`) is the rollback:
`false` writes no marker and ignores an existing one. The comparison metric is the `audit` list in
`report.json`, one `{started, finished, findings}` entry per run, which shows what the wait costs and
what it catches.

## cfq: why size baselines are rolling

The portal compared a phase with the median of every finished phase of its size, ordered by batch
name. Two things made that wrong. Orchestrator mode changed what a phase costs (a worker plus its
explorers instead of one long session), so the all-time median described a workflow that no longer
runs. And the name sort put batches in lexical order, so `99-…` sorted after `100-…` and the
"recent" phases were not the recent ones. The baseline now takes the last `BASELINE_WINDOW` (50)
finished phases of a size, ordered by finish time, and keeps the all-time median beside it for
comparison. 50 is large enough for a stable median and small enough that a workflow change shows
within a few batches; like the other thresholds it is a constant, not a setting.

## cfq: why cost outliers are notes

A phase that costs more than twice its size's median is a fact worth seeing, not a defect: a phase
may be larger than its label, may include a long browser check, or may have retried. Raised as a
`warn`, the flag filled the needs-attention list with phases that were fine. It is an `info` note on
the phase and the cost tab now, which keeps the signal and keeps the attention list for what needs a
decision. The flag needs `BASELINE_MIN_SAMPLES` finished phases of the size, so a new size does not
flag every phase.

## cfq: how active time is measured

Calendar time from a batch's first to last response includes every hour the user was away, so it
says little about how long the work took. `active_s` sums the gaps between neighbouring responses of
the session and of every attributed sub-agent, counting only gaps of at most five minutes
(`ACTIVE_GAP_S`); a longer gap is a wait, not work. Sub-agents are included because they run while
the main session waits for them. The number comes from transcript timestamps alone, so it costs no
model tokens, which was the user's condition for adding it. Older records have no `active_s`, and
the portal shows their calendar time only rather than a zero.

## cfq: what the S/M/L anchors are based on

The size rule counted nothing ("one file and one test"), and practice contradicted it: the median `S`
phase touched three files, and two thirds of all phases ended up `M`. The anchors come from 142
green phases of the atlas repository (batch 100 and later), read from its portal data:

| | phases | output median | turns median | affected files median |
|---|---|---|---|---|
| S | 14 | 10.2k | 23 | 3 |
| M | 95 | 24.8k | 33 | 8 |
| L | 33 | 39.5k | 53 | 10 |

By affected-file count the output median is 7.2k for 0–2 files, 11.8k for 3–4, 22.5k for 5–7 and
27.9k for 8 or more. Phases whose plan names a browser or Playwright check have a median of 27.9k
against 22.3k without. The rule therefore reads `S` up to 3 files, `M` for 4–8, `L` for 9 or more, and
a step up when the phase adds a real-browser check. The portal's size calibration view on the Trends
tab shows whether the anchors still hold.

## ifq: why the commit hook needs a one-time approval stored in the user's home

`phaseCommitCommand` is a shell command in `<repo>/.claude/cfq/settings.json`, so a cloned repository
can carry it, and the agent that runs `phase commit` has Bash anyway. Running it unconditionally
meant that opening a repository and working off one phase executed whatever the clone brought along.
`bin/cfq settings trust-hook` stores the sha256 of the exact command string, keyed by the repository's
realpath, in `~/.claude/cfq/trusted-hooks.json`, and `phase commit` runs the command only when the
stored hash matches, that is, only when the state is exactly `trusted`. The gate checks for `trusted`
instead of for `untrusted` so that a state the code does not know, or one added later, stops the
commit instead of running the command. The store is in the user's home because every place the repository or the agent
controls fails: the repository can ship an approval with the command, an environment variable can be
set by the agent that runs the command, and the plugin directory is replaced by every update, which
would reset the approval. The key is never the plugin version for the same reason; only a changed
command asks again. Approving needs a terminal on stdin and stdout and has no bypass flag or
variable, because an approval an agent can give is no approval; `--revoke` and `--status` only
reduce or report trust and run anywhere. The prompt is the only barrier between a clone's command
and the approval, and a command can rewrite what the terminal shows (an escape sequence, a carriage
return, a hidden Unicode character), so the prompt refuses control characters and prints the command
in `repr` form; a newline is refused too, because a second line would otherwise hide behind the
first, and a multi-line hook calls a script instead. An unapproved command stops the commit with `HOOK_UNTRUSTED`
and leaves the phase open, handled like `HOOK_FAILED`, and `/ifq` shows a non-blocking `Commit Hook`
line at start so the user can approve before the first phase is done. An approved command keeps the
full environment, as a Git hook does. Rejected: a minimal environment for approved hooks (build
version bumps need the user's tools and paths), and moving the setting out of the versioned
repository settings (the user chose the approval over moving it).

## pfq: why covered inbox entries are closed when the plan is parked

An inbox entry whose fix a new plan contains was offered again by the next `/pfq` session, because
only the entry the user picked from the choice list went through `park --from-plan`. The planner now
lists every entry the plan's phases fix or build in the closing question, the user can strike entries,
and every remaining one goes into the same `park --from-plan` call; an entry the planner is unsure
about is listed as "possibly covered" and is consumed only after confirmation, so nothing is closed
silently. Rejected: a finish-time list of possibly fixed entries, and an age check of the entries
against `git log`. Both guess at coverage after the fact, where the planner knows it while writing the
plan.

## cfq: why the one-time migrations were removed

The detection of the legacy per-repo `env` block (label `env:repo-legacy`), `settings migrate`,
`portal rebuild --migrate`, the cleanup of flat per-batch HTML files, `batch migrate-width`, the
size argument of the context gate and `hook_trust.is_trusted` were deleted in batch 067: each was a
finished one-time step or had no caller. Claude Code still exports the `env` block as process
environment, so a `CFQ_*` variable set there keeps working and is reported as `env:process`.
`migrate_width()` stays because `batch allocate` needs it; only the CLI verb is gone.
`tools/once_migrate_status.py` stays until both machines are confirmed migrated.

## cfq: why Python modules are probed in the session shell

`bin/cfq` runs its own interpreter, while the workers call `python3` in the session's shell, where an
alias or a virtualenv can point somewhere else. A `py:` entry checked inside cfq could report a module
as present that the workers cannot import, or the reverse. With a `py:` entry the preflight therefore
returns a command, the session runs it in its own shell, and the status line names the interpreter
that answered. The command carries no string from the settings and imports no listed module. Rejected:
only naming the interpreter in the status line, which leaves the check wrong, and passing an
interpreter path into the preflight, because the preflight injected when a command loads cannot be
relied on to resolve `python3` like the session shell.

## cfq: why the worker report goes through a file

A resumed sub-agent cannot hand back a report a second time, so the orchestrator never received the
result of a follow-up. The worker now stores the report as `.worker-report.json` in the batch
directory (`worker report`) and the orchestrator reads it there (`worker verdict --from-file`), which
works for a resumed worker as for a fresh one. The returned message stays as the fallback, and
`strictWorkerReport` off uses it alone. Rejected: spawning a fresh worker for every follow-up, which
reads everything again.

## ifq: why a left-out `CLAUDE.md` edit goes to the user

A worker receives its task as an agent message, and its harness may refuse to treat that as
permission to change a `CLAUDE.md`. Workers usually may, so the path only starts when one refuses:
the worker reports the exact text, the user approves it in the orchestrator session, and that
session applies it. Rejected: running every phase that touches `CLAUDE.md` in the orchestrator
session, which costs its context on most documentation phases; a separate planner phase for such
edits, which adds rules to the planner and the loop; and telling the worker that the released plan
authorizes the edit, which argues around a harness rule.

## pfq: why the security check runs without a forge binary

`security.available` only says whether `gh` or `tea` is on `PATH`. Without one the forge side of
the check comes back empty, while a `package.json` repository still gets a local `npm audit`, so
the check runs either way.

## ifq: why a tester agent checks the staged tree before the commit

A false green is the expensive failure: it is committed, pushed and built upon before anyone notices.
A detected one is cheap, a fix round in the worker that still holds the context. The user chose an
agent over a script that re-runs the checks, because only an agent can also match each planned step
against the diff. The check runs before the commit, so a finding leaves no commit to revert and the
history stays clean. The tester has a shell, so cfq compares `git write-tree` with the tree the
worker handed over; a tester that changes the index counts as a tester failure, and its verdict is
not used.

## ifq: why Sonnet stays the default worker

Planning Haiku for the phases that fit it is enough to collect a comparison. The user keeps Haiku off
the default until that comparison holds about 20 Haiku phases. `workerModels ["haiku", "sonnet"]`
switches the default, with no code change, and `["sonnet"]` plans no Haiku phase at all. This
replaces the earlier decision to try Haiku first.

## pfq: why proof-reading rides the post-write audit barrier

The post-write audit already waits for a background agent before the batch is released, so the
proof-reader is spawned beside it and needs no marker or wait of its own. It has its own agent type,
`cfq:cfq-plan-proofreader`, so its cost is a layer of its own and can be weighed against what it
finds. Only phases below the default worker are read, because those are the plans a weaker model has
to follow literally.

## cfq: why the worker-model comparison counts tokens, not dollars

The user chose tokens and turns for the comparison between worker models. That matches why cost has no
price table: a rate table would go stale. The portal puts first-attempt greens, escalations and tester
findings next to the token medians, so a cheaper model that needs more attempts shows as such.

## pfq: why the readable plan is a batch overview, not prose phase files

Decided on 2026-12-01. Phase files stay work orders. Prose phase files would cost expensive planner
output for every phase and be less exact for a cheaper worker. The readable layer is an overview
written once per batch: Background, Approach and a roadmap, together with the Goal about 150-350
words, roughly 3-5 % more planner output. It lives in `.batch-context.md` by the user's choice,
accepting a small extra input per worker phase in exchange for the worker seeing the why. The report
opens on it when present.


## ifq: why a skipped check is asked before the deferred commit

Decided on 2026-12-01. With a held-back phase commit the question about a skipped check used to
come after `worker commit`, so "run it now" had nothing left to change: the phase was already
committed and pushed. `worker verdict` now returns `askBeforeCommit` for a deferred phase and the
orchestrator asks before it commits, so the answer still decides whether the phase is committed;
`worker commit` never raises `skippedCheck` itself. Rejected: giving the worker the commit command
after "run it now", which bypasses the tester that checks the staged tree; and a reopen plus a second
commit, which leaves two commits and a ledger entry marked `reopened` for one phase. A check that is
still skipped after one "run it now" resume is not asked again; the phase summary names it. The
question described here was removed later, together with the `askBeforeCommit` field; see "ifq: why
a skipped check and a failed tester no longer ask" above.

## ifq: why the tester briefing exempts left-out edits and its report is checked for coverage

Decided on 2026-12-01. A planned `CLAUDE.md` edit a worker may not make is recorded as a deviation
and the orchestrator applies it later, so a tester that expects the edit in the staged tree fails
the phase for something that was left out on purpose. `tester brief` reads those deviations
(`cfq_lib/left_out.py`) and names the exempt steps and checks in `exempt`, `exemptChecks` and
`leftOut`; its `steps` already exclude them.

A tester report was only checked for shape, so a report that skipped a step or a verification still
passed. `tester report` now requires exactly the briefing's step numbers, at least as many `checks`
as the briefing has `verifications`, and a failed check or a missing step behind every `fail`. Steps
are compared exactly because they are numbered; checks are compared by count, never by command text,
because a small flag difference in a command that was run correctly would reject a good report.

`testerStrictReport` (default `true`) is the rollback switch: `false` keeps only the shape check. The
comparison metric is `rejectedReports` per phase in the ledger's `tester` object. Review it after
five batches, and switch the rule off if rejections mostly cost rounds without catching a false
green.

## ifq: why the tester proves a plan error instead of failing the phase

Decided on 2026-12-06 from cfq 0.56.0 observations: a check that cannot hold when the phase runs, a
search that matches unrelated live code, and a step with a false premise (a file the plan calls new
already exists). Another worker round cannot fix any of these, so each one cost fix rounds and a
question to the user. The tester now has a third verdict, `plan-error`, which it may use only with a
proof per item: the same failing result on `HEAD`, outside the files the phase touches, or a false
premise shown with git. Both conditions count: the item fails the same way on `HEAD` and lies
outside the phase's Affected Files. `HEAD` is the state before the phase, not the batch base
commit: the base predates the batch's earlier phases, and a check that should turn green fails
there too. A failure alone is no proof.

`cfq tester verdict` returns `COMMIT` for such a report and lists the items in `planErrors`; the
orchestrator commits and prints one `Deviation` line per item. There is no question and no setting
by the user's decision: the comparison metric is the `planErrors` list in the ledger's `tester`
object. Review it after five batches, and tighten the proof if a proven item hid a real defect.

The user wants few interruptions during implementation, so a defect that is not a proven plan
error and survives `FIX` and `ESCALATE` (or has no stronger model to escalate to) goes to the same
worker once more in a decision round. The worker fixes it, or ends with a `question` report for a
decision that `.batch-context.md`, the phase file and the settings cannot give. The user is asked
after a third failing report or on that `question`.

Rejected: asking once per batch (user decision), the orchestrator judging the evidence itself (it
costs the context the later phases need), and letting the worker discard a finding without proof
(the tester loses its independence).

## cfq: why one helper splits every `## ` section

Decided on 2026-12-01. A code example with a `## ` line inside a fence split a plan into wrong
sections in the report, in plan lint, in the phase briefing and in the overlap check, each of which
had its own split. `cfq_lib/sections.py` (`fence_flags`, `h2_matches`) is now the one definition of
"a `## ` heading outside a code fence", and all of them use it. Fixing only the portal would have
left two definitions of a section that disagree on the same file. `md_min()` keeps its own fence
rule on purpose: it renders, it does not split, and its fence handling differs from the helper's
four-backtick handling; aligning the two is not worth a second change to the renderer.

## ifq: why a repeated out-of-scope finding is parked once, in the script

Decided on 2026-12-01. A worker report that listed a finding already parked by an earlier report
created a second entry for the same finding, and the inbox held duplicates. `worker verdict` now
skips a finding when an entry in `plan/` or `plan/done/` already starts with the same body (title,
text and origin). The check sits in the script because it is deterministic string work, and a
prompt rule would cost tokens every session and still depend on the worker's memory of earlier
reports. Entries that are already duplicates in a queue are not cleaned up.

## plan: why a must-match-nothing check is a git grep and carries its own environment

Decided on 2026-12-06. In the Claude Code shell `grep` is a shell function, not `/usr/bin/grep`. At
the repository root it prints paths without a `./` prefix, so a filter such as `grep -v '^\./'` never
matches, and it finds other hits than the system tool (22 against 51 for one term). A "must match
nothing" check therefore gave different results depending on how it was run. The planning rules now
write such a check as `git grep` with `':(exclude)…'` pathspecs. Its blind spot is untracked files; a
new file counts once it is staged, which the worker does before the tester runs. Environment settings
go inline in the command (`FOO=1 <command>`), because the tester runs each command exactly as written
and does not know the worker's shell; in batch 142 the tester ran restored specs without the worker's
settings and rejected the phase. Rejected: `command grep` with a manual exclusion list (it sees caches
and administration folders, and every exclusion has to be right by hand) and a new briefing field for
the environment (a larger change to worker, report and tester for a case an inline assignment covers).

## pfq/ifq: why tests are sized to the risk they cover

Decided on 2026-12-13. Slow suites grow from tests added without asking what each one must catch, and
a worker under time pressure then makes them fast by weakening them. Planning rule 13 and the worker
section **Test Isolation and Timing** are runner-neutral prose, because runner-specific parallelism
advice dates quickly and differs per project. The tester agent is unchanged: a phase that changes how
tests run writes the expected case counts into its `Expected:` line, which the tester already compares
with, and a baseline run would double the cost of the suite the rule is meant to shorten.

## ifq: why check durations are measured per command from the transcript

Decided on 2026-12-13. Durations come from the timestamps of the tool call and its result in the session
transcripts, so they are deterministic: no model estimate and no extra tool call in the phase. The
measure is per check command, because the per-case times a runner prints are not generic and would need
one parser per runner. A call that ran in the background has no result in the transcript at the time of
the commit and is skipped, so a phase can store fewer entries than it named commands. The outlier rules
use medians with a floor of 60 seconds instead of a percentile, because a percentile always reports
something, even for a healthy suite.

## pfq: why the maintenance run reviews slow checks

Decided on 2026-12-13. A suite grows slowly across many phases and no single phase shows the change, so
the periodic maintenance run is the place that looks at the whole series. The data comes from the check
durations in the batch ledgers through `bin/cfq report check-times`, so the run spends no turns
searching logs. There is no setting for it, because the task costs one script call and `maintenanceEvery`
set to 0 already switches the whole maintenance off.

## ifq: why an escalation can raise the effort before the model

Decided on 2026-12-13. With the default worker models there is no stronger model, so every escalation ended in a question to the user, and one step more effort is the cheapest retry and needs no other model. The orchestrator chooses between more effort, a stronger model and asking, because the handover text tells it what went wrong and no fixed trigger can read that. The choice is recorded in the ledger as `escalations`, so it can be compared later. A model retry starts at the base effort, not at the raised one.

## Measuring the checks before changing them

Decided on 2026-12-13. Batch 079 measures the checks and changes no default: the tester, the audit and the proof-reader run as before. The records so far show only whether a fix was asked for, not how often, and no batch ran with a check switched off, so a decision to keep, shrink or drop a check would rest on too little. The next batch uses the numbers this one collects, and the quality threshold for dropping a check is set when that batch is planned.

`fixRounds` is a new counter next to `rounds`, because the portal reads `rounds` as a 0/1 flag. The new counter grows with every failing tester report and is never reset.

The self-critique records only its number of corrections (`critique_corrections`). Its cost cannot be separated from the planning session without changing its design, so a cost figure would be a guess.

The dry run of the `Verification` greps at planning close has no setting, by the user's decision: it only warns, and it skips bundles, pipes, variables and anything it cannot read. Its warning count is recorded as `dry_run_hits`, so its effect can still be compared.

## Batch numbers come from the queue directories

Decided on 2026-12-14. Planning a batch used to write a parked block into the versioned changelog, which nothing committed, so the file stayed modified until implementation started and `ifq` had to stash and commit it. The folder `batch allocate` creates under the allocation lock already is the reservation, so the next number is now the highest one found in the changelog and in the folders under `impl/` and `impl/done/`, plus one, and the changelog gains an entry only when implementation starts. A deleted folder frees its number, and two machines still do not see each other's folders, as before. Parked blocks that older versions wrote stay readable and are replaced when the batch starts; they are not migrated. The `reconcile` verb of `batch` and the `reserve` verb of `changelog` repaired or wrote only that block and are removed; `BATCH_LEDGER_MISMATCH` remains for identifiers of mixed width.

## Conversation level

Decided on 2026-12-14. The reader of cfq's questions, messages and plan summaries was fixed as "a junior system administrator" in several files and the user could not change it. One setting, `conversationLevel`, now chooses the reader for conversation and plans alike, so a user does not tune two settings that would drift apart. It also reaches the worker and the checker through their briefings, because their messages are read by the same person.

The level steers terms and background, not length. Length already has its own control (`dialogLines` and the format rules), and a level that also cut or stretched text would make two settings fight over the same output.

The four levels are `expert` (a developer who knows cfq), `developer` (a developer who has not studied cfq), `admin` (a junior system administrator) and `eli5` (no technical background). Each is three lines in `references/conversation-level.md`: reader, terms, background.

The research found no single standard. Common practice is a length control, a jargon rule and a trigger for teaching-style output. Claude Code's own output styles steer teaching and length, not the reader, so they are not used here (integration stays out of scope).

`admin` is the default and keeps the wording that was already in `output-format.md`, `batch-context.md`, `phase-quality.md` and the agent definitions. A session at the default reads nothing extra; each place adds one sentence that sends another level to the reference. A plan or entry already written is not rewritten when the level changes.

## ifq: why worker commit refuses a phase the tester has not passed

In batch 158 of another repository the tester answered `FIX` for a phase whose tests all passed, and one `bin/cfq worker commit` call still committed and pushed it, because `cmd_commit` only checked the staged tree and the green worker report. The checker's decision could be bypassed with a single call.

`worker commit` reads `.tester-state.json`. Three standings let the commit through: the verdict is `pass`, `plan-error` (every failed item proven a plan error) or `unavailable` (the tester failed twice). A missing state file, an empty verdict (a fix is pending) and `fail` refuse the commit with `TESTER_NOT_PASSED`. A phase that is already committed is recovered without the gate.

`--accept-findings "<reason>"` is the explicit override. Only two callers use it: the user, who accepted the phase in orchestrator step 8, and the orchestrator, after it ran the failed check itself and proved every finding false, with the command and its result as the reason. The commit records `accepted` (`reason`, `standing`, `gate`) in the ledger entry's `tester` object, prints a `Tester` warning line and adds a follow-up entry.

`testerCommitGate` is the rollback switch: `refuse` (default), `warn` (commit and record) or `off` (the old behaviour).

The comparison metric is `tester.accepted` per phase and the `accepted` column of `report gates`. After five batches the numbers are reviewed; when accepted commits are mostly false alarms the tester should have proven itself, the setting moves to `warn` or `off`.

## ifq: why an empty output filter is a plan error

In batch 158 of another repository a plan filtered `node --test` with `grep -E '^(not )?ok|^# (pass|fail)'`. The installed Node prints `✔` and `ℹ pass 23`, so the filter printed nothing although every test passed, and the tester answered `FIX` for a green phase.

For a check whose command pipes a runner into a filter and whose output shows no line, the tester runs the same command once without everything from the first `|` on. The unfiltered run is the proof because nothing is hidden when the whole output passes: it exits 0 and its summary shows the counts the `Expected:` line names. The `HEAD` run is skipped, since the question is not whether the failure existed before the phase but whether the phase failed at all.

The verdict then follows the existing `plan-error` route: the failed check carries a `planError`, `cfq tester verdict` returns `COMMIT` and `follow_ups_of` writes the proof into the batch's follow-up entry. An unfiltered run that fails or shows other counts is no proof and the check stays a plain failure.

The risk accepted is a tester that is somewhat more generous: a filter that matches nothing is excused whenever the whole run passes. The follow-up entry keeps every such case visible.

## pfq: why a verification line must not depend on the reporter format

In batch 158 of another repository a plan checked `node --test` with `grep -E '^(not )?ok|^# (pass|fail)'`. The installed Node prints `✔` and `ℹ pass 23`, so the check could never match, although every test passed.

The guard has three parts: rule 14 in `references/phase-quality.md`, a point for the plan reader (`agents/cfq-plan-proofreader.md`) and the lint warning `verification-reporter-filter`. The warning is narrow on purpose: it covers one known pattern, `node --test` piped into `grep` with TAP markers and no `--test-reporter`, so it raises no false alarm on other tools. Other tools are left to the rule and the plan reader, which can judge a filter in context.

The warning never blocks. A filter that looks like the pattern may still be right for the installed tool, and the tester's empty-filter proof catches the real case at check time.

The broader idea of running every verification line while planning stays an open inbox entry (`2026-12-04-pfq-verification-lines-dry-run`).

## pfq and ifq: why the closing output is compact

The end of a `/pfq` session does not repeat the portal link, the edit hint or the security result, and it does not list token numbers nobody reads. The details live in the portal, so the result block keeps the batch name, the phases one per line, a one-line cost and the next steps. The three clean planning-close lines and the three clean batch-end check lines merge into `Closed` and `Checks` only when everything is clean, so a warning always keeps its own line. `Review` is not printed while `batchReview` is `off`. No setting exists for this, because the change affects only printed text and Git reverts it. The risk accepted is that a reader who wants the absolute batch path or the cache numbers has to open the portal.

## Lean planning style: why it is stored per batch and carried on records

`planStyle` decides how `/pfq` plans a new batch, but the batch keeps the style it was planned in, in its `.planStyle` marker (present only for a lean batch, then exactly `lean`). A lean batch holds phase files without steps, and a detailed worker or tester cannot run them, so a batch must run in the style it was planned in. Because the marker lives in the batch directory, the setting can be switched back to `detailed` at any time without breaking lean batches that are already parked; the switch is the rollback.

Planning and phase telemetry records carry the style as `plan_style`, and `report summary` prints it as `planStyle`. Whether lean planning is cheaper at the same quality is unproven, so the two styles have to be comparable afterwards from the records alone, without reading marker files of batches that may already be archived.

An unfilled lean phase has no steps, no check commands and no file list yet, so the plan check looks only at what the planner writes: title, `## Goal`, `## Acceptance`, `## Risk` and `## Size`, plus the placeholder scan. Without that profile every lean plan would be rejected at `planning close` and in the `/ifq` preflight. Once the orchestrator has filled the phase (it has a `## Changes` heading), the full rules apply on top of the acceptance check, so a filled phase is held to the same standard as a detailed one. A lean batch must also carry a `## Goal Check` in `.batch-context.md`: with no detailed steps to read, one command that proves the whole batch goal is the only batch-level evidence. File-overlap detection cannot see unfilled lean phases because they list no files; that is a recorded non-goal.

`/pfq` for a lean batch skips the post-write audit and the proofreading agent. Both check step-level detail: a verification that depends on a file a later phase creates, a named function that does not exist, a step an implementer would have to guess. A lean phase file has no steps, no file list and no check commands, so there is nothing for them to check, and running them would only cost tokens. The self-critique of the phase cut stays, because it judges the cut and the decisions, which a lean plan still has: whether a phase should exist, its order and its hand-off points. The reference `references/plan-lean.md` holds the lean path, so `plan-for-queue`'s `SKILL.md` carries only the branch points.

## Lean orchestration: why the orchestrator fills the phase file instead of writing a briefing

In a lean batch the orchestrator writes the missing sections (`## Context`, `## Affected Files`, `## Changes`, `## Verification`, `## Model`) into the phase file itself, just before `worker brief`. A separate briefing file would have needed a second input path for the worker, the tester and the plan check; filling the phase file keeps all three unchanged, and a filled phase is held to the same lint rules as a detailed one. The plan is read against the code as it is when the phase starts, not as it was when planning began, which is the reason for the lean style in the first place.

The orchestrator may edit only the phase file's added sections, never `## Summary`, `## Goal`, `## Acceptance`, `## Risk` or `## Out of Scope`, so the planner's intent stays fixed while the details move. A lean batch has no classic fallback and needs orchestrator mode: classic mode has no step that fills a phase, so `/ifq` stops with a `Plan Style` line instead of guessing. The goal check runs once at batch end because a lean plan has no step-level evidence; a failure asks the user instead of failing silently, with a fix phase, finishing with the failure recorded, or stopping as the three options. `finish --goal-check` records the result in `report.json` so that two batches planned in different styles can be compared afterwards.

## Tester: why a new test must fail at `HEAD`, and why the result is an ordinary check

A test the phase adds that would also pass without the phase's change proves nothing, and checking that the planned commands pass cannot see it. The tester therefore runs the phase's new or changed tests against the code as it was before the phase and requires at least one failure there. The check applies to every batch without a setting of its own, by the user's decision; the rollback for false alarms is the exemption line `No behaviour change: <reason>` in `## Verification`, which a phase without a behaviour change (a refactor, documentation) writes.

The result is one more entry in the report's `checks`, whose `command` starts `red-at-HEAD:`, and not a new report field. A failed check already becomes a finding, a finding already leads to a `FIX` round through `tester verdict`, and the commit gate already reads the report's verdict, so none of that logic changes. The briefing carries `redAtHead` (`testFiles`, `exempt`, `required`) so that the strict coverage check can demand the entry exactly when it applies: staged added or modified test files and no exemption.

A `HEAD` that cannot run the tests (missing dependencies at the old state, an unreadable `HEAD`) is only a note: the entry is `ok: true` with an `observed` starting `unavailable:`. Failing the phase for an environment limit would punish the worker for something no change of the tests can fix, and the unavailable run still shows in the report.

In a lean batch the planner's `## Acceptance` bullets are the only statement of what the phase must achieve. Each bullet becomes one more step of the briefing whose `lead` starts `Acceptance: `, and the tester marks it found only when a passing check demonstrates it, naming that check as the evidence. That moves the proof that the filled-in plan covers the acceptance criteria from the orchestrator's own judgement to an independent check.

## Comparing lean and detailed planning: why two worktrees, and what counts as rework

The comparison runs the same feature through both planning styles. Two batches in one queue would not be independent: the queue's overlap check makes the second batch wait for the first, and the second would plan against code the first has already changed. A second git worktree at the same start commit gives each style its own empty queue (`.claude/cfq/` is git-ignored) and its own repository entry in the registry, so both runs begin from identical code. The cost of that is manual set-up, which the guide in `usage.md` spells out, and that is accepted because the comparison is run rarely.

`report compare` reads only what the batches already record, so it needs no new telemetry: planning style from the `.planStyle` marker, cost from the `layers` of the planning record and of the phase records (planning takes all six layers, implementation the five phase layers including the tester), and the goal check from `finish.goalCheck`. A figure a batch does not carry is `null` and prints as `-`, never `0`, so an older batch reads as unknown and not as free.

Rework is what the first attempt got wrong, counted from the ledger and never estimated: red attempts (each stays its own ledger entry), tester fix rounds, escalations to a stronger worker model, plan errors the tester proved, tester findings accepted anyway, and the deviations the workers recorded. The last matters for this comparison in particular, because batch 082 showed deviations that came from the plan text itself, which is exactly what a plan written against current code should reduce. Cost alone would reward a style that is cheap and wrong; rework and the acceptance test outside both worktrees are the counterweight.
