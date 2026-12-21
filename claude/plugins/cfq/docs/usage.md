# Usage

What each skill does and produces, and the settings that shape it. See
[configuration.md](configuration.md) for what every setting actually does, and each skill's own
`SKILL.md` for its exact steps.

## Plan a batch — `/pfq`

Interviews you at one of three depths (quick, thorough grilling, or grilling with a written
`CONTEXT.md`/ADR trail), reads the code — delegating multi-file or unclear-scope research to
Explore subagents — and parks phased plan files under the repo-local queue. Never edits code,
builds, or commits, even when a plan-mode approval or an autonomous/auto-run mode would otherwise
let it. Overlapping open batches get an automatic `.dependsOn`; any fixable security or maintenance
finding becomes a `plan/` entry for a later session, never a question.

### Editing the plan

The plan lives at `<repo>/.claude/cfq/impl/<batch>/NN-<slug>.md` plus `.batch-context.md`, plain
Markdown. You may edit these files by hand until `/ifq` starts the phase; `/ifq` lints the batch
again at its start. The closing output of `/pfq` ends with the portal link and a short result: batch
name, the phases one per line, a one-line cost and the next steps. Everything else, such as cache
reads, models and the cost split, is on the portal's batch page. `.batch-context.md` opens with Goal, Background and Approach. That is the
readable overview of the plan, and the report shows it first.

```bash
"${CLAUDE_PLUGIN_ROOT}/bin/cfq" lint "<batch-dir>"   # check your edits
```

### Waiting for the post-write audit

After the plan files are written, `/pfq` starts an audit in the background and writes an `.audit`
marker into the batch (`bin/cfq batch audit <batch-dir> start`). With `planProofRead` on (the
default) and at least one phase planned for a model below the default worker, a second agent, the
proof-reader, reads those phases as their implementer would and reports every place where a reader
would have to guess or a named thing does not exist. While the marker exists, `batch ready`
refuses, `/ifq` never offers the batch, and `/pfq` ends its turn with a `⏳ Phase Audit`
line instead of looking finished. `/pfq` waits for the result of every agent it spawned; the one
marker covers both. It then prints `Phase Audit` and a `Proof-Read` line (`✅ <n> phases · no
findings`, `⚠️` with the corrections, `➖ off` or `➖ no cheaper-model phase`), removes the marker
(`bin/cfq batch audit <batch-dir> done`) and goes on to lint and release. The duration and the
finding count, which adds up the findings of both lists, land in `report.json` under `audit`.
`auditBarrier: false` writes no marker.

```bash
"${CLAUDE_PLUGIN_ROOT}/bin/cfq" batch audit "<batch-dir>" start   # hold the batch
"${CLAUDE_PLUGIN_ROOT}/bin/cfq" batch audit "<batch-dir>" done    # release it again
```

### Choosing a model per phase

A phase may carry an optional `## Model` heading, followed by a model name on the next non-empty
line. The planner sets it, and only with a name from `workerModels`: a model that may not run a
phase may not be planned. A phase without the heading runs on the default model, the first entry of
`workerModels`. An empty `workerModels` falls back to `orchestratorModels`, then to `implModels`.
`bin/cfq lint` checks the name against that list.

### Lean planning

With the setting `planStyle` at `lean`, `/pfq` still runs the interview and the check of the phase cut,
but writes per phase only the goal, the acceptance criteria and the main risk, plus one goal check for
the whole batch in `.batch-context.md`. It writes no step lists, file lists or check commands, and it
skips the post-write audit and the proofreading agent. The hand-off names the first entry of
`leanOrchestratorModels` for `/ifq`, because a stronger model writes the details just before each phase
starts. The setting only affects batches planned after the change; a parked batch keeps the style it was
planned in. To switch back, run `bin/cfq settings set planStyle detailed`.

`/ifq` runs a lean batch only in orchestrator mode and under a model from `leanOrchestratorModels`
(default `opus`, `fable`; `bin/cfq settings` changes it); with `orchestratorMode` off, `/ifq` stops and
touches nothing. Right before each phase, that orchestrator reads the current code and fills the phase
file with the context, affected files, steps, checks and the worker model it trusts with the phase, so
worker, tester and plan check run as usual. It never edits code, tests or the goal, acceptance and risk
of the phase. At the end of the batch it runs the goal check from `.batch-context.md`. A failing check
asks whether to add a fix phase, finish with the failure recorded, or stop; the result is stored as
`goalCheck` in the batch's `report.json`.

### Comparing lean and detailed planning

To find out whether lean planning is cheaper at the same quality, run one real feature twice from the
same starting point, once per style. The queue's overlap check would make a second batch in the same
checkout wait for the first, so the second run uses its own git worktree.

1. Pick one real feature and note the start commit (`git rev-parse HEAD`).
2. Create a second worktree of the repository at that commit: `git worktree add ../<repo>-lean <commit>`.
   `.claude/cfq/` is git-ignored, so the worktree starts with an empty queue of its own, and `bin/cfq`
   registers the worktree path as a separate repository.
3. Set the style for that worktree only: `bin/cfq settings set planStyle lean --repo <worktree>`. The
   original checkout stays on `detailed`.
4. Plan the feature in both with the same briefing text and the same interview depth, so the planners
   see equal input.
5. Write one acceptance test for the feature outside both worktrees, before either run starts, and
   run it on both results. It is the only quality measure that neither plan style has shaped.
6. Implement the detailed batch under a model from `orchestratorModels`, the lean one under a model
   from `leanOrchestratorModels`.
7. Compare the finished batches: `bin/cfq report compare <detailed-batch-dir> <lean-batch-dir>`
   prints one table with planning style, phase counts, the goal check, planning and implementation
   cost (also per model), rework and active time; `--json` prints the same figures for a script. Both
   directories may be open or under `impl/done/`, in different repositories.

One run is an anecdote, not a result. Note differences between the runs that the table cannot show:
which models were available, and how warm the cache was. Merge at most one of the two branches, and
remove the extra worktree afterwards with `git worktree remove <worktree>`.

### The preflight and the inbox

`/pfq` fetches its read-only preflight when the command loads (`preflightInjection`, default on), so
the session starts without a separate preflight call. `/ifq` does the same when you start it without
text; with text after `/ifq` the skill runs the preflight itself. Entries of the planning inbox (`plan/`) that the
plan's phases cover are listed in the closing question as "covered", can be struck there, and are moved
to `plan/done/` when the plan is parked; entries the planner is unsure about are listed as "possibly
covered" and are only closed after you confirm them.

To check the load-time preflight yourself (an agent cannot): in a fresh interactive session run
`/pfq` once with `preflightInjection` on, then turn it off and run `/pfq` in another fresh session.

```bash
"${CLAUDE_PLUGIN_ROOT}/bin/cfq" settings set preflightInjection false   # and back: ... true
```

With it on the session starts without a separate preflight call; with it off it behaves as before. The
planning record in `telemetry.jsonl` carries `preflight` (`injected` or `fallback`), the comparison
metric between the two.

To compare the two ways `/ifq` can start, run `/ifq` without text once with `preflightInjection` on and
once off, each in a fresh session. The phase entries in the batch's `report.json` carry `preflight`
(`injected` or `fallback`) in classic mode; orchestrator mode leaves it out.

Configurable (see [configuration.md](configuration.md#settings-reference)): `planModels`,
`planExploreModel`, `planExploreModelComplex`, `allowAnyModel`, `grillMode`,
`useMattpocockGrilling`, `usePonytailAudit`, `planBlockedPlugins`, `preflightInjection`.

Handoff: `/clear` → `/model <an implModels entry>` → `/ifq`.

Exact steps: [`skills/plan-for-queue/SKILL.md`](../skills/plan-for-queue/SKILL.md).

## Implement a batch — `/ifq`

Works off one batch from the current repo's queue, phase by phase, committing and pushing every
green phase. Gates hard on the running model — `implModels`, or `orchestratorModels` when
orchestrator mode is on (falls back to `implModels` when empty) — the one check in cfq that aborts
rather than warns. Shows the batch overview and the full queue and asks — start or cancel, plus
pick a different batch when another one is selectable — before touching anything. The batch header
shows the goal, the phase counts and a link to the report, followed at that question by one table
row per phase. Each phase announcement is two lines: position and title, then size and, in
orchestrator mode, the worker model. Everything else about a phase is in the report. By default
(`orchestratorMode`) each phase runs in its own worker sub-agent with a fresh context window
instead of the classic single-session loop, shifting the handoff point from the context-capacity
gate to the rate-limit window. Never two batches in the same session, even once the first finishes
early.

A repository that must change a file with every commit, such as a build version, sets
`phaseCommitCommand`: `phase commit` runs that command before every phase commit, and a non-zero
exit turns the phase red (see [configuration.md](configuration.md#settings-reference)). The command
runs only after you approved that exact text once, in a terminal:
`bin/cfq settings trust-hook --repo <path>` (see
[configuration.md](configuration.md#approve-the-commit-hook)). Until then `phase commit` stops with
`HOOK_UNTRUSTED` and the phase stays open, and `/ifq` shows a `Commit Hook` line at start telling you
what to run. Changing the command asks again; a plugin update does not. A command with control
characters or a newline cannot be approved; let a multi-line hook call a script.

```bash
/ifq                 # ask which batch, then the start gate before touching anything
/ifq resume           # continue the in-progress batch; skips the start gate
/ifq start             # take the in-progress batch, or the next one in order; skips the start gate
/ifq start <batch>    # same as `start`, naming which batch
/ifq skip <NN> [reason]  # skip phase <NN> of the batch, then carry on
/ifq unskip <NN>      # bring a skipped phase back
```

Configurable (see [configuration.md](configuration.md#settings-reference)): `implModels`,
`allowAnyModel`, `orchestratorMode`, `orchestratorModels`, `workerModels`, `workerEffort`,
`testerModel`, `implExploreModel`,
`implExploreModelComplex`, `batchReview`, `batchReviewFindings`, `stopUsed`, `stopFiveHourPct`, `stopSevenDayPct`,
`onePhasePerSession`, `branchPerBatch`, `changelogFile`, `implBlockedPlugins`, `maintenanceEvery`.

The classic-mode phase announcement (`bin/cfq brief --phase`) refuses to run while orchestrator
mode is on (`MODE_MISMATCH`, exit 2) — the documented spawn-failure fallback in
[`references/orchestrator.md`](../references/orchestrator.md) passes `--classic-fallback` to
override it; turning orchestrator mode off — per repo, globally, or for one shell — is the way to
implement every phase in the session itself outside that fallback:

```bash
"${CLAUDE_PLUGIN_ROOT}/bin/cfq" settings set --repo "$(git rev-parse --show-toplevel)" orchestratorMode false
"${CLAUDE_PLUGIN_ROOT}/bin/cfq" settings set orchestratorMode false
CFQ_ORCHESTRATOR_MODE=0   # one shell session
```

Exact steps: [`skills/implement-for-queue/SKILL.md`](../skills/implement-for-queue/SKILL.md)
(classic mode) and [`references/orchestrator.md`](../references/orchestrator.md) (orchestrator
mode, the default).

### Escalation and the batch review

`⚠️ Escalation` appears when a worker judged its phase harder than planned and handed it back. The
orchestrator may retry once with one step more effort and once with a stronger model from
`workerModels`, in the order it judges fitting, or ask you straight away. The new worker continues
on the working tree with a handover note; no question is asked for a retry. After both retries, or
when none is available, you are asked. Each escalation is recorded in the phase's entry of the
batch report. A phase that failed on a smaller model than the default is
retried on the default model on the next `/ifq` run.

With `batchReview` set, a `Review` line closes the batch after its last phase is green and a
`/code-review` has run over the whole batch. It has three outcomes:

- `✅ Review  low · no findings` — nothing found.
- `✅ Review  low · 3 findings · 2 fixed · 1 parked` — small findings were fixed in one commit,
  the rest went to a `plan/` entry, as `batchReviewFindings` decides.
- `➖ Review  skipped · <reason>` — the review did not run (context too full, no base branch to
  diff against, or `code-review` not available) and the batch finishes anyway.

With `batchReview` off no `Review` line is printed. A clean batch end shows one `Checks` line
(language, security diff, changelog); a problem brings back the single lines.

### Phase states and skipping a phase

Every batch carries a `status.json` that records the state of each phase. The batch directory
mirrors it: `done` phase files lie in `done/`, `skipped` ones in `skipped/`, `open` and `error` ones
in the batch directory itself. If the two ever disagree, `status.json` wins.

| State | Meaning | For the next `/ifq` |
|---|---|---|
| `open` | not implemented yet | the lowest-numbered `open` or `error` phase is the next one |
| `done` | implemented, committed and pushed | settled, never offered again |
| `error` | the last attempt ended red | retried; it blocks the batch like an open phase until it passes or you skip it |
| `skipped` | you decided not to implement it | settled, never offered, the batch moves past it |

A skip is only ever your decision, never the model's. It works on an `open` or `error` phase, never
on a `done` one, and the reason is optional:

```bash
/ifq skip 04 obsolete after the API change   # skip phase 04, then carry on with the next one
/ifq unskip 04                               # restore it to what it was before (open or error)
```

An informal request in the middle of a session ("skip phase 04") does the same. When the next phase
is an `error` one, the start gate also offers **Skip this phase**. After a skip the session goes on
normally with the briefing, the start gate and the next phase; a skip alone does not start a batch.

A batch whose remaining phases are all `done` or `skipped` finishes normally and unblocks the
batches that depend on it. At the finish, `/ifq` writes one `plan/` inbox entry per skipped phase,
carrying your reason and the plan text, so the work is not lost. The skip is also a ledger entry in
`report.json`, so the report, the portal and the changelog show it; the batch outcome ignores it
and the skipped phases are reported as their own count.

## Dashboard, queue and settings — `/cfq`

First-time setup (see [setup.md](setup.md)), the cross-repo dashboard — a `QUEUES` overview across
every registered repo, a `THIS REPO` phase table, and a `CONFIG` block for the repo `/cfq` runs
in — management of the current repo's `todo/` leftovers, and reading or changing settings.

Configurable: none of its own — it's the interface to every setting listed under the other three
skills; see [configuration.md](configuration.md).

Exact steps: [`skills/code-for-queue/SKILL.md`](../skills/code-for-queue/SKILL.md).

## Reports

The report portal lives at `<repo>/.claude/cfq/reports/index.html` and shows every batch with its
phases, deviations, flags and cost; the README's [Report portal](../README.md#report-portal)
section describes each view. The overview opens with **Now** (running batches and their current
phase), **Needs attention** (warnings and batches waiting on the audit) and the **Last 10
batches**, planning and implementation side by side; the **Trends** tab holds the cost and size
charts. A batch page opens with a result band and one card each for planning and implementation;
its **Cost** tab splits tokens by planning and implementation, then by model, agent and phase, and
marks a phase whose cost is far above the rolling baseline of its size with an info note. Times
show calendar time and, where measured, active time. The repo list shows how many batches are In progress, Planned and Done per repo, and its badges
read "N problems" and "N audit running". Every warning in **Needs attention** shows its cause, and
its **Acknowledge** button copies a `bin/cfq flag ack …` command that removes the warning from the
list and from every count until it changes; see the README's
[Acknowledging a warning](../README.md#acknowledging-a-warning). `/ifq` prints the link of the
finished batch at its end, and `/cfq` names the portal path under `view reports`. Open batches, their unfinished phases and open inbox
entries carry "Open folder" and "Copy path" controls, so a plan can be edited before `/ifq`
picks it up.

Configurable (see [configuration.md](configuration.md#settings-reference)): `htmlReport`,
`reportDir`, `editor`, `hostPlatform`, `wslDistro`.

## See also

- [setup.md](setup.md) — installation and first-time setup
- [configuration.md](configuration.md) — the full settings reference
