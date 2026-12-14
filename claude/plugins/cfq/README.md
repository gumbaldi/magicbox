# code-for-queue (cfq)

Plan with an expensive model, implement with a cheap one. Phased plans park as numbered markdown
files in a repo-local queue and get worked off one batch per session, phase by phase. A dashboard
shows every queue across every repo at a glance.

```mermaid
flowchart LR
  A["/pfq — expensive model<br/>interview, phase plans"] --> B["/clear<br/>/model sonnet"]
  B --> C["/ifq — cheap model<br/>one batch, phase by phase"]
  C -->|"capacity, or rate limit by choice"| B
```

## Guides

- [Setup](docs/setup.md) — install the plugin and run first-time setup
- [Usage](docs/usage.md) — what each skill does and produces, and the settings that shape it,
  with a link to its exact steps
- [Configuration](docs/configuration.md) — every setting, how to view and change them globally
  or per repo

## Installation

```
/plugin marketplace add gumbaldi/magicbox
/plugin install cfq@magicbox
```

The first `/cfq` or `/pfq` afterward walks the global setup wizard automatically (models, language
defaults, environment & plugins — or keep every default in one step); run it again any time via
`/cfq setup`.

Upgrading from a `gumbaclaude` marketplace install: the GitHub repo was renamed from
`gumbaldi/gumbaclaude` to `gumbaldi/magicbox` (it now hosts skills for other AI providers too, not
just Claude Code plugins), and the marketplace name changed to match. Remove the old marketplace
entry and reinstall: `/plugin marketplace remove gumbaclaude`, then run the two commands above.
Settings and the repo registry live in `~/.claude/cfq/` and are kept.

Upgrading from 0.1.x: the plugin itself was also renamed from `code-for-queue` to `cfq` so its skills
show up as `cfq:plan-for-queue`. Claude Code treats that as a different plugin, so remove the old one
once: `/plugin uninstall code-for-queue`, then install as above.

## The four commands

Every skill is reachable by its short command and by its skill name; both start the same skill.

| Command | Long form | Purpose |
|---|---|---|
| `/pfq` | `/plan-for-queue` | Interviews you (quick, thorough grilling, or grilling with docs), resolves open questions, and parks phased plans as numbered files — it never edits code. It shows the finished plan in detail and releases the batch only after your go-ahead. |
| `/ifq` | `/implement-for-queue` | Works off one batch from the current repo's queue, phase by phase, committing and pushing every green phase. |
| `/cfq` | `/code-for-queue` | Handles first-time setup, the cross-repo dashboard, repo-local queue management, and settings. |

## What each skill does

### `/pfq`

Asks for interview depth first (quick / thorough grilling / grilling with docs), reads the code,
clarifies open points, proposes a phase split, and parks numbered plan files. Never edits code.
It then shows the finished plan in detail (batch context, and per phase the context, files, change
steps and verification) and releases the batch only after your go-ahead; the plan files are plain
Markdown under `.claude/cfq/impl/<batch>/` and may be edited by hand. Each phase file follows the
skeleton in `<plugin-root>/references/phase-template.md`. Besides its Goal, the batch context holds
a **Background** (what exists today and what prompted the batch) and an **Approach** (the chosen way,
the rejected alternative and a roadmap of the phases), written in plain prose for a human reader.

### `/ifq`

Gates on the model, picks the next batch in order (or the one named) and briefs it, then shows the
batch overview and the full queue and asks — Start or cancel, plus pick a different batch when
another one is selectable — before touching anything. The batch header shows the goal, the phase
counts and a link to the report; each phase announcement names only the title, the size and, in
orchestrator mode, the worker model. Once confirmed, it takes a repo lock, creates the batch branch,
works one phase at a time, commits and pushes every green phase immediately, and hands the session
off when the capacity threshold (`stopUsed`) fires —
a full context window genuinely can't continue. Crossing a rate-limit threshold (`stopFiveHourPct` /
`stopSevenDayPct`) or failing to read context usage at all only produces a `WARN`: the next phase
is offered with the warning attached, and the user decides whether to continue or hand off.

Every session ends on a short banner that says whether the batch is complete, the phase is done or
the phase failed, with one link to the report:

```
✅ BATCH 150 COMPLETE · 11/11 green
  Branch   cfq/150-… · from … · pushed
  Report   file://…

✅ PHASE 08/11 DONE · 3 open
  Next     /clear → /ifq resume
  Report   file://…

❌ PHASE 08/11 FAILED · batch stopped
  Report   file://…
```

A session that ends before any phase is done says `➖ BATCH 150 PAUSED`, and a session that goes on
to the next phase prints the first line alone. The `Branch` line names the batch branch, the branch
it was cut from and its push state, read from `origin/<branch>` as of the last push or fetch of this
clone. Merging is the user's own step; cfq writes no entry for it. Cost numbers and the full list of
deviations are in the report.

```bash
/ifq                 # ask which batch, then the start gate before touching anything
/ifq resume           # continue the in-progress batch; skips the start gate
/ifq start             # take the in-progress batch, or the next one in order; skips the start gate
/ifq start <batch>    # same as `start`, naming which batch
/ifq skip <NN> [reason]  # skip phase <NN> of the batch, then carry on
/ifq unskip <NN>      # bring a skipped phase back
```

Never two batches in the same session, even if the first finishes early — different plans belong
in separate context windows. Only one `/ifq` session works a given repo at a time: a second one
aborts with the name of the holder, unless that session has been silent for `sessionStaleSeconds`
(default 1800s / 30 minutes, configurable), in which case it's considered dead and taken over.

```mermaid
sequenceDiagram
  participant U as User
  participant I as ifq
  participant R as Repo
  I->>I: model gate
  I->>U: which batch?
  I->>U: briefing, start?
  U-->>I: go ahead
  I->>R: lock, branch
  loop per phase
    I->>R: implement, verify
    I->>R: commit and push
    I->>I: context check
  end
  I->>U: handoff or batch done
```

#### Orchestrator mode

On by default (`orchestratorMode`). Instead of implementing every phase in the session itself,
`/ifq` spawns one worker sub-agent per phase — each with a fresh context window and a
deterministic briefing — and decides between phases whether the next one starts. The worker
implements and verifies its own phase; the orchestrator only reads its report,
never its code. The worker reads its briefing from a file in the batch directory
(`.worker-brief.json`, written by `bin/cfq worker brief`); the orchestrator passes only the path.
The report comes back the same way: the worker stores it as `.worker-report.json` with
`bin/cfq worker report`, and the orchestrator reads it with `bin/cfq worker verdict --from-file`, so
a resumed worker's report arrives too. A planned check the report lists as skipped is shown as a
`Check Skipped` warning line in the phase summary with `attempted` and `reason` (`not stated` when the
worker gave none); it never asks and never stops the batch. The worker must run every planned check,
and the batch report counts the planned and the skipped checks. Setting `strictWorkerReport` (default
on) to `false` turns off reading the `checks` list and parking out-of-scope findings; with the tester off it also turns off the
stored report, and the returned message is then the only report.
When a worker is not allowed to make a planned `CLAUDE.md` edit, it reports the exact text and the
orchestrator asks you; on **Apply it** the orchestrator makes the edit itself and commits it
separately.

A tester checks each phase before its commit while `testerModel` is not `off` (default `haiku`).
The worker stops at a staged tree, and the `cfq-phase-tester` agent re-runs the planned checks and
matches every planned step against the diff. A pass lets the orchestrator commit the phase
(`bin/cfq worker commit`). On a finding the same worker gets one fix round, then the phase goes to
a retry: the orchestrator may retry once with one step more effort and once with a stronger model
from `workerModels`, in the order it judges fitting, or ask you straight away; after that you are
asked. Each escalation is recorded in the phase's entry of the batch report. A tester that fails twice (no usable report, or a changed staged tree) does not
ask: the phase is committed unchecked, with a `Tester` warning line. A spec that fails in the tester's run is re-run
once on its own; if it then passes it is noted as `flaky:` and does not count as a failure. The tester's report must cover the briefed steps and checks: a
report that misses a step, lists fewer checks than briefed or fails without naming one is rejected
and counted, and `testerStrictReport false` switches that off. A check the worker could not run for a
held-back commit is shown as a `Check Skipped` warning line, not asked. With `testerModel off` the worker commits its own phase, with
no check in between. Classic mode has no tester.

In practice this means no `/clear`-and-`/model sonnet` cycle between phases: the
same session keeps going, and each phase's worker runs visibly in the terminal. The session still
hands off when a rate-limit window is crossed, same as before — the capacity-based context gate
that stopped a classic session doesn't apply to a worker that starts fresh every phase.

Turn it off per repo (`bin/cfq settings set --repo <path> orchestratorMode false`), globally
(`bin/cfq settings set orchestratorMode false`), or for one shell (`CFQ_ORCHESTRATOR_MODE=0`) to
go back to implementing every phase in the session itself.

#### Model per phase

Phase workers run on a model from `workerModels` (default `sonnet,haiku`); its first entry is the
default worker, so Sonnet unless you change it. The planner can name another entry for a single
phase in an optional `## Model` section: the model alone on the first line, an optional `Effort:`
line and a `Reason:` line. Haiku is planned where a phase fits about 8 steps and 5 files, spells out
every change so that no decision is left, and has no reason to need a stronger model. A worker that
finds its phase harder than planned can hand it to the next stronger model in the list, which
continues on the working tree; a phase that failed on a smaller model runs on the default model the
next time.

While `planProofRead` is on (the default), `/pfq`'s post-write audit also has a Haiku agent
proof-read every phase planned for a model below the default worker (it runs on
`planExploreModel`), and the planner corrects what it finds. Effort is set per role: `workerEffort`
(a phase's `Effort:` line overrides it), `testerEffort`, `exploreEffort` for Explore agents that
locate and `exploreEffortComplex` for those that judge.

#### Long questions

A question in a dialog is kept short. When `/pfq` or `/ifq` have more to ask than fits (many
decisions, many queue entries, several skipped checks), they ask one question per item, several per
dialog, and never shorten the list. `dialogLines` (default 15) sets the size of a question; a value
below 1 turns the splitting off.

#### Batch review

Optionally (`batchReview`, off by default), a `/code-review` runs over the finished batch once its
last phase is green. Small findings are fixed and the rest is parked as a `plan/` entry,
as `batchReviewFindings` decides.

### `/cfq`

First-time setup, the cross-repo dashboard, management of the current repo's queue, and the
settings.

## The three queues

```
<repo>/.claude/cfq/
  settings.json          # repo-scoped setting overrides (trackable, versioned)
  impl/                  # phase-plan batches — ifq reads, pfq writes
    <NNN>-<YYYY-MM-DD>-<topic>/  # numbered batch identity, assigned at pfq park time
      01-first-phase.md
      02-second-phase.md
      .priority          # optional, contains "high"
      .dependsOn         # optional: one batch directory name per line
      report.json        # written by ifq, includes telemetry
      status.json        # the state of every phase: open, done, error or skipped
      done/              # finished phases (mirror of status.json)
      skipped/           # skipped phases (mirror of status.json)
    done/                # finished batches
  plan/                  # planning-request inbox — ifq writes, pfq reads
    <YYYY-MM-DD>-<slug>.md
    done/
  todo/                  # one-off follow-ups — ifq writes, cfq works off
    <YYYY-MM-DD>-<slug>.md
    done/
  reports/               # the report portal (`index.html` plus `data/`)
    index.html           # fixed viewer shell
    assets/              # viewer scripts and stylesheet
    data/                # site.js, queue.js, batch/<name>.js, entry/<id>.js
  telemetry.jsonl        # one record per planning session and per phase, one more per settle
  .lock                  # held by the running ifq session
  .maintenance           # marker for the periodic maintenance run
```

Everything under `.claude/cfq/` except `settings.json` is repo-local workflow state, not something
to publish — by default (`gitStatePolicy: local`) cfq keeps it out of Git via a managed block in
the clone's local `.git/info/exclude`, leaving `settings.json` trackable so a repo-wide override can
still be committed and shared. Set `gitStatePolicy: trackable` to remove cfq's managed block and let
normal repository `.gitignore`/tracking apply instead; cfq never edits `.gitignore` itself.

Upgrading from a pre-`.claude/cfq/` install: a repo still on the old repo-local
`.claude/code-for-queue/` layout is not migrated automatically by this version — the one-time
upgrade utility for that was removed once every known repo had moved to the new layout. A repo
still on the old layout needs an older plugin version to run the migration first.

- `impl/` — the phase-plan batches. `pfq` writes, `ifq` reads. Inside a batch, `status.json` is
  the one authority for each phase's state (`open`, `done`, `error`, `skipped`); `done/` and
  `skipped/` hold the phase files of those states as a mirror, while `open` and `error` phases
  stay in the batch directory itself. Only cfq's own scripts write it.
- `plan/` — the planning-request inbox. `ifq` drops follow-up work here that was out of scope for
  the phase it was working; `pfq` offers those as topics at the start of its next session.
  `/pfq` prints the inbox overview (`note list --overview` — date and title, one line per entry)
  at the start of every session, not only when it opens the inbox question, and additionally shows
  each entry's first paragraph (`note list --detail`) whenever it is about to plan from the inbox,
  so the user sees what an entry is actually about, not just its title. `/ifq` shows only the
  number of inbox entries; it only ever reads the inbox, never imports. A finding about cfq
  itself, rather than about the repo under work, is written with `note plan --framework` instead: it lands in the global framework inbox
  (`~/.claude/cfq/framework-inbox/`), outside every repo, and only `note import`, run by
  `pfq` inside the `frameworkRepo` setting's repo, moves those entries into that repo's own `plan/`
  — so a framework finding only ever shows up in that repo's own overview, never any other repo's.
  Open points noticed while a batch is implemented are collected in one entry per batch
  (`<date>-follow-ups-<batch>.md`, written by `note followup`): a tester result that proved a plan
  error or a flaky check, or a phase committed unchecked; tester findings you accept; new security,
  language or documentation findings at the batch end; and a planned change that was left out while
  the batch went on. Skipped checks are not collected.
- `todo/` — **one-off leftovers.** Everything a batch run leaves behind that still needs a manual
  look later, such as a check that could not be automated.
  `ifq` writes them, `/cfq` works them off for the current repo via `note sweep` (runs the `check:`
  lines and moves the green cards into `todo/done/`), An entry may
  carry a `check: <shell-command>` line — exit 0 means it is done.
  Waiting entries show in the planning start and, with the age of the oldest one, in the queue
  overview; `note snooze` pushes one to a later date.

```mermaid
flowchart TB
  subgraph repo["&lt;repo&gt;/.claude/cfq/"]
    impl["impl/ — phase-plan batches"]
    plan["plan/ — planning requests"]
    todo["todo/ — leftovers"]
    rset["settings.json — repo overrides"]
  end
  subgraph home["~/.claude/cfq/"]
    reg["repos.json — repo registry"]
    set["settings.json — global settings"]
  end
  pfq["/pfq"] -->|writes| impl
  plan -->|reads| pfq
  impl -->|reads| ifq["/ifq"]
  ifq -->|writes| plan
  ifq -->|writes| todo
  todo -->|works off| cfq["/cfq"]
  pfq --- reg
  ifq --- reg
  cfq --- set
```

`.dependsOn` blocks a batch for as long as any batch it names hasn't landed in `done/` yet; a
name that resolves to neither an open nor a finished batch is deliberately never blocking —
it's flagged in the dashboard instead.

## Command reference

`bin/cfq <noun> <verb> [args...]` is the one entrypoint every skill calls — no skill or reference
file ever mutates `.claude/cfq/` by hand (`rm`, `mv`, `mkdir`, `jq`, …), only through one of these.
Most of them run only from inside a skill; `dash`, `settings`, `doctor` and `security` are also
useful to run directly. `bin/cfq <noun> --help` prints a noun's own usage.

| Noun | Purpose |
|---|---|
| `batch` | Numbered batch identity: `allocate` the next number from the changelog and queue folders, `verify`/`recover` a batch's completion state, `ready` to clear `.planning` (it refuses while `.audit` exists). |
| `branch` | Resolves and creates the per-batch branch (`plan`), checks a candidate name (`check`). |
| `brief` | Renders a batch or single-phase announcement, or the closing banner (`--banner`), from the phase files on disk. |
| `changelog` | Reads and writes the changelog (`changelogFile`, default `.claude/cfq/changelog.yml`) (`init`, `commit-message`, `commit`, `normalize`, status lookups). |
| `ctx` | Post-phase context/rate-limit gate — `OK`/`WARN`/`STOP`. |
| `dash` | Cross-repo dashboard: queues, phases, config. |
| `doctor` | Host dependency check (`bash`/`git`/`python3` required, `gh`/`glab`/`tea`/`npm` optional). |
| `finish` | Moves a finished batch into `impl/done/` and runs the closing sequence. |
| `lang` | Scans for prose, comments and identifiers that don't match `codeLanguage`. |
| `layout` | Owns the `.claude/cfq/` layout and the git-exclude policy. |
| `lint` | Structural lint for a batch's phase plans (`## Size`, `## Affected Files`, …), plus the `verification-filter` finding (`unittest -k` with an `or`/`and`/`not` expression) and the warn-only `changes-steps` and `summary-missing` checks. |
| `lock` | The repo lock held by the currently running `/ifq` session. |
| `maintenance` | Whether the periodic maintenance run is due. |
| `note` | Writes a `plan/` or `todo/` queue entry — owns date, slug and target path; the body is a file or `-` for stdin. `followup --batch <name>` adds items to the batch's one follow-up entry in `plan/`; `close` appends a `## Closed` section and moves a `plan/` entry into `plan/done/`; `list` renders the `plan/` inbox without consuming it, `--overview` prints the one-line-per-topic block `pfq`/`ifq` show at start; `sweep` runs every `todo/` card's `check:` line, `--apply` closes the green ones. |
| `overlap` | Cross-batch `## Affected Files` overlap, for `/pfq`'s queue check. |
| `park` | Writes `.priority`/`.dependsOn`, the git-exclude entry; registers the repo; `--from-plan` (repeatable) consumes the chosen `plan/` inbox entry or entries. |
| `phase` | Records, reopens, skips (`skip`) or unskips (`unskip`) a phase — ledger entry, `status.json` and the directory move as one transaction. |
| `preflight-impl` | `/ifq`'s one aggregator call: policy, batch selection, size gate. `--injected` is the read-only form `commands/ifq.md` runs when the command loads. |
| `preflight-plan` | `/pfq`'s one aggregator call: policy, language, security capability, queue state; `--injected` is the read-only variant `/pfq` runs when the command loads (`preflightInjection`, default on), which never exits non-zero. |
| `registry` | The cross-repo repo list in `~/.claude/cfq/repos.json`. |
| `planning` | `/pfq`'s two bundled protocol steps: `open` (security snapshot, batch allocation, queue snapshot) and `close` (lint, `batch ready`, telemetry record/sync/show, portal link; `--preflight injected|fallback` records which preflight path the session used), each one JSON result. |
| `portal` | The report portal's data layer — `sync` writes the data files and the viewer shell, `rebuild` rewrites everything. |
| `report` | The batch ledger (`report.json`) — `set-commit`, `skills`, `summary`, `last-failure`, `security`, `check-times`, `gates`. |
| `resume` | Done/open phases, last commit, deviations, red-phase history for a batch. |
| `runtime` | Session id, transcript path, model name, context usage — the one Claude-Code-specific adapter. |
| `scan` | Every registered/discovered repo's queues, counted live from disk. |
| `security` | Security snapshot — forge advisories (`gh`/`glab`/`tea`) plus `npm audit`. |
| `settings` | The global/repo/env settings tiers; `trust-hook` approves (terminal only), withdraws (`--revoke`) or reports (`--status`) a repository's `phaseCommitCommand`; approving refuses a command with control characters or a newline. |
| `telemetry` | Turns, wallclock and tokens per planning session and per implemented phase — `record`, `sync`, `show`, and `settle`, which recomputes provisional records once their session has ended. |
| `trash` | The only sanctioned delete under `.claude/cfq/` — moves to `.trash/<timestamp>/`, never erases. |
| `worker` | The orchestrator's phase worker: `brief` writes its briefing, `report` stores its report, `verdict` judges that report. |

## Hook contract

`PreToolUse` on `Write`/`Edit` is the only hook class that can structurally break a `pfq` session.
It is the only class that can deny a tool call, and every file a `pfq` session produces is written
through that tool. A `PreToolUse` hook on `Bash` rewrites commands rather than denying them, and
`SessionStart` runs before the skill is loaded — neither can stop a park. The bundled `SessionStart`
hook itself (the host dependency check) now runs through `${CLAUDE_PLUGIN_ROOT}/bin/cfq doctor
hook` rather than calling `cfq_doctor.py` directly, same as every other cfq entrypoint.

A guard hook that restricts writes must let these paths through, or `pfq` dies mid-park with a
half-written batch in the queue:

- `<repo>/.claude/cfq/**` — the three queues, and the only path every `pfq` session writes.
  `bin/cfq layout` (implemented in `scripts/`) is the source of truth for this list; read it there
  rather than copying the entries into the hook by hand. The batch markers `.planning` and
  `.audit` (held while the post-write audit runs) live inside this tree, so the same allowance
  covers them.
- `<repo>/CONTEXT.md` and `<repo>/docs/adr/**` — written only on the "Grilling with docs" interview
  path, and easy to miss because no other interview depth touches them.

Everything else `cfq` writes — the changelog, the registry, `report.json`, `status.json`,
`.priority`, `.dependsOn`, the global state store under `$HOME/.claude/cfq/` — goes through cfq's own
scripts over `Bash` and is never seen by a `Write`/`Edit` hook.

Renaming the queue layout means updating every external guard hook too. That coupling is invisible
from inside this repository, which is how it broke once: a hook still allowed the pre-migration
`.claude/code-for-queue/` path long after the queues had moved to `.claude/cfq/`.

**The plugin ships its own `PreToolUse` guard** (`bin/cfq guard pretooluse`, wired in
`hooks/hooks.json`), separate from the external-hook concern above. It denies `Bash` commands
(`rm`, `mv`, `cp`, `truncate`, `shred`, `dd`, `ln`, `install`, `sed -i`, a `>`/`>>` redirect, or
`find … -delete`/`-exec rm`) whose resolved target has `.claude/cfq` as a path component, and
denies `Write`/`Edit` calls that target `impl/<batch>/done/**`, `impl/<batch>/skipped/**`,
`impl/done/<batch>/**` or a batch's `status.json` directly.
It allows every read (`cat`, `ls`, `grep`, …) and every `bin/cfq` call, since those are exactly the
sanctioned commands the guard's own deny messages point to. Paths are resolved against the
payload's `cwd`, not matched as a literal string, so `cd <batch> && rm -rf done/` is caught the
same as a fully-qualified path. A heredoc body (`<<WORD`, `<<-WORD`, `<<'WORD'`, `<<"WORD"`) is
excluded entirely before parsing — only the command line carrying the `<<` operator is checked —
so a note body written via `bin/cfq note plan|todo … - <<'EOF'` never trips the guard no matter
what it contains (an apostrophe, a `.claude/cfq` path, the word `rm`); a double-quoted span also
honours a backslash escape (`\"`, `\\`, `\$`, `` \` ``) the way a real shell would, rather than
treating it as closing the quote early. There is no setting to turn it off — disabling it means
disabling the plugin. It fails open on an internal error: a crash allows the call rather than
blocking every `Bash` call in the session.

## Batch lifecycle

```mermaid
stateDiagram-v2
  [*] --> Parked: pfq parks the batch
  Parked --> Blocked: dependsOn not landed
  Blocked --> Parked: dependency done
  Parked --> InProgress: ifq locks and branches
  InProgress --> PhaseGreen: verification passes
  PhaseGreen --> InProgress: phases left
  InProgress --> PhaseRed: verification fails
  PhaseRed --> [*]: session stops, phase stays open
  PhaseGreen --> Done: no phases left
  Done --> [*]
```

A green phase means `status.json` records the phase as `done`, its plan file lies in the batch's
`done/` (the directory mirrors the file) and the commit is pushed; a finished batch means the whole
batch directory moved into `impl/done/`. A phase that is skipped counts as settled for finishing a
batch, see [Usage](docs/usage.md#skipping-a-phase).

## Upgrading to phase states (`status.json`)

Batches parked before this version have no `status.json`, and `/ifq` does not offer them until they
get one. Run the one-time script once in every repo that has a queue, on every machine:

```bash
python3 <plugin-root>/tools/once_migrate_status.py <repo-root>
```

It adopts each phase by where its file lies and marks a phase whose latest report entry is red as
`error`; a batch that already has the file is left alone. The script is temporary and will be
removed together with this note.

## Output

Progress is reported as status lines — one per step, printed as it happens:

```
PRECHECKS
✅ Model Gate      checked against orchestratorModels
➖ Failed Attempt  none

IMPLEMENTATION
✅ Implemented     <one clause: what was built>
✅ Verification    <command, and its result>
✅ Commit          cfq/<batch> · pushed
✅ PHASE 06/08 DONE · 2 open
```

`✅` done · `⚠️` warning or unavailable · `❌` failed · `➖` skipped, with the reason in the
detail column. Cost numbers are not printed after a phase; the report portal shows them.

## Reports

Every phase `ifq` finishes — green or red — is recorded to `<batch-dir>/report.json`. A phase
entry holds the summary, the verification that ran, the deviations from the plan, optional
observations (the one model-written addition: anything else that stood out), the diffstat of its
commit (files, insertions, deletions, per path), the errors of a red run, the commit SHA, and the
telemetry per model and per layer (session, worker, tester, proof-reader, sub-agents). The batch
itself records the planning cost, the ledger of `plan/` and `todo/` notes written during the work,
the `plan/` entries the batch was parked from (`fromPlan`), and a `finish` snapshot taken when the batch
closed (language findings, maintenance, security, changelog, errors). Everything except the
summary, deviations and observations is written by scripts, at zero model-token cost. The file
lives in the batch directory, so it travels with the batch into `done/` and is covered by the same
`.git/info/exclude` entry as the rest of the queue.

`bin/cfq report check-times <repo-root>` lists every check command of the repository with its median
time, its latest time and its share of all check time, and names the commands that jumped or keep
drifting up. The periodic maintenance run reads it.

`bin/cfq report gates <repo-root> [--last N] [--json]` prints one row per finished batch (the last 8
by default) with what the plan checks cost and found: the planning input tokens, the proof-reader's
input tokens, the audit's runs, findings and applied findings, the self-critique's corrections, the
tester's spawns, input tokens and share of the batch, and its fix rounds. `--json` prints the same
figures as JSON. A dash means the figure was not recorded for that batch, which is not the same as
zero.

Open `<repo>/.claude/cfq/reports/index.html` for the list of batches and their reports.

## Report portal

`<repo>/.claude/cfq/reports/index.html` is the one place to inspect a repo's whole queue: a
single-page viewer over every batch the queue has planned or implemented, plus its todo cards and
plan-inbox entries, open and closed. It is rendered client-side from plain data files
`bin/cfq portal sync` writes alongside the fixed viewer shell. Every number is turns and tokens
("Input new", "Cache read", output) split by model — never a currency, there is no price table;
output is the primary measure. Planning and implementation have one colour each on every page, and
each model family (Fable, Opus, Sonnet, Haiku) keeps one colour on every page. A slim top bar
carries the repo switcher, breadcrumbs and a search field. Dates and numbers follow the browser's
locale.

- **Overview** — what is running comes first: **Now** lists the running batches and the phase each
  is on, **Needs attention** lists the warnings of open batches and of the last ten finished ones
  (red phases, open questions, missing telemetry, undeclared files, language or security warnings)
  plus batches waiting on an unknown dependency or the running audit. Each warning shows its cause
  on a line of its own (which check was not run and why, which phase is red, which question is
  open) and an **Acknowledge** button that copies a `bin/cfq flag ack …` command (see
  [Acknowledging a warning](#acknowledging-a-warning)); acknowledged warnings leave the list and
  every count and appear under a grey "N acknowledged" line, and on the batch page. **Last 10
  batches** shows planning and implementation side by side. Below sit the tabs Batches (sortable
  table with status, progress, dates, cost, deviations and flags), Trends (cost per batch, grouped
  by planning and implementation or by model, a size calibration of turns and output per phase
  against its planned `S`/`M`/`L`, and a Worker models table that compares finished green phases by
  the model their first worker ran on: green on the first try, escalated, tester findings, median
  turns and tokens), Todos, Plan inbox and Archive.
- **Batch page** — a header with status, branch, merge state (read from Git: whether the batch's
  branch, or its last recorded commit, is reachable from the default branch), flags, a result band
  and cards for the planning and implementation parts, then the tabs Overview, Phases, Cost, Plan
  context, Notes and Closing. Overview shows the batch's Background and Approach beside the list of
  phases and is the default when the batch has either; otherwise the page opens on Phases. Phases
  holds a timeline and the phase table; opening a phase shows its result (summary, verification,
  deviations, observations, errors, and its checks with status and reason), its plan, its cost per model and layer, and its files with the
  diffstat. The plan view leads with the summary and labels for size, model and dependencies,
  followed by the change steps, the affected files, the minor sections side by side and the context
  folded as "Technical context". Cost splits a batch into planning and implementation,
  each by model, by agent and by layer (testers and proof-readers each have their own), with the
  by-phase table against the rolling size baseline.
  Plan context holds the other batch context sections; Notes lists the `plan/` and `todo/` entries
  written during the work; Closing shows the `finish` snapshot.
- **Entry page** — the full text of one todo card or plan entry, with the batch and phase it
  came from and, for a plan entry, the batch it was parked into.
- **Cross-repo index** (with `reportDir`) — one row per mirrored repo with the number of batches In
  progress, Planned and Done, the open Todos and Inbox entries and the flags, sorted by last
  activity; the running batch stays as a line under its row. The badges read "N problems" (the
  warnings of "Needs attention") and "N audit running" (a plan's post-write audit has not finished);
  both link to the repo's overview, and the problems badge lists the first three in its tooltip.

Active time is shown next to calendar time wherever a batch, phase or part has it: the sum of the
gaps of at most five minutes between the responses of the session and its sub-agents, so waiting
for the user does not count. Records from before it was measured show calendar time only.

The portal is kept current as a side effect of the mutating verbs that already run during
`pfq`/`ifq` (park, phase commit, `finish`, …) — at zero model-token cost, since nothing is
rendered by the model itself, and a resync that changes nothing writes nothing. Set `reportDir` to
an absolute path for an additional mirror outside any one repo's own `.claude/cfq/`, gaining a
cross-repo index across every repo that mirrors into it (`## Report collection layout` in
`docs/configuration.md`). `htmlReport: false` turns every automatic sync off —
`bin/cfq portal sync <repo-root>` still syncs on demand even then, so the portal always stays
reachable, just not kept current in the background.

**Editing plans before `/ifq`.** Open batches, their not-yet-done phases and open `plan/` and
`todo/` inbox entries show "Open folder" and "Copy path". "Open folder" opens the containing folder
in the editor (a single-file link opens an empty window in VS Code, so files are not linked); "Copy
path" copies the file's path. The editor is a VS Code-family editor chosen by `editor` (default
`vscode`; `cursor`, `windsurf`, `kiro` and similar work, `off` leaves only the copy buttons). The
links always point at the repo's own folders, also when the page was opened from a
`reportDir` copy. Changes show in the portal after the next sync, and `/ifq` lints the plans again
at its start. The report link `/ifq` prints opens in the host's browser on WSL and native Windows.

### Acknowledging a warning

The portal is a set of static files and cannot write, so a warning you have accepted is
acknowledged with a command; **Acknowledge** in "Needs attention" copies it ready to paste:

```bash
bin/cfq flag ack <repo-root> <batch> --code <code> [--phase <slug>] [--note <text>]
bin/cfq flag unack <repo-root> <batch> --code <code> [--phase <slug>]
bin/cfq flag list <repo-root> [--json]
```

`flag ack` stores the acknowledgement in the batch's `report.json` under `acks`; the next portal
sync (every mutating verb triggers one) moves the warning out of the attention list, the badges,
the Flags column and the Flagged filter. `flag unack` reverses it and `flag list` shows every
acknowledgement. The acknowledgeable codes are `red-attempt`, `question`, `reopened`, `no-commit`,
`no-telemetry`, `undeclared-files`, `checks-skipped`, `finish-errors` and `lang-issues`; a new
security finding (`security-new`) cannot be acknowledged. An acknowledgement applies to one warning
and lapses when the warning changes (its text, its cause line or its attempt number): a re-run
phase or a changed cause brings the warning back. Nothing is deleted, so the batch page keeps
showing acknowledged warnings with an acknowledged mark. The copied command holds the absolute
`bin/cfq` path of the installed plugin version, which the next sync refreshes after a plugin update.

## Telemetry

Every planning session and every implemented phase gets one record: turns, wallclock, and tokens
by kind, broken down by model, reasoning effort, skill, plugin, agent, tool, and the sub-agent
share — plus a `mode` (`orchestrator` or
`classic`, empty for a planning record) derived from what actually ran, not from the
`orchestratorMode` setting. Usage is counted once per API response, not once per transcript line.
Every sub-agent is its own node, attributed to the session that spawned it through the spawning
tool call, and every node and layer (session, session's Explore agents, worker, worker's Explore
agents, tester, proof-reader) carries its split by model. `subagent` counts the sub-agents' own
turns — read from each phase worker's own `subagents/agent-*.jsonl` transcripts — while `totals` stays the session's own;
the two are not to be added blindly.

A planning record also carries the interview depth (`interview_depth`: `quick`, `thorough` or
`docs`) and the number of phases planned (`phase_count`), so planning cost can be compared per phase.

A record is written when the phase commits and is `provisional` then, because the session goes on
after the commit. The next cfq mutation in the repo settles it once its session has ended,
recomputing it from the finished transcripts (`telemetry settle`); there is no hook of its own.

What's deliberately **not** recorded: no prompt text, no responses, no tool arguments, no file
contents. Numbers, timestamps and names only.

It's stored in the batch (`report.json`) and repo-locally (`telemetry.jsonl`), both covered by
the same `.git/info/exclude` line as the rest of the queue — nothing is written globally.
Optionally, point `telemetrySyncRepo` at a dedicated telemetry git repo: cfq then appends the new
lines to `<repo-name>.jsonl` there, commits and pushes, at the end of every planning or
implementation session. Failures there are never fatal.

cfq only collects this data — it doesn't analyze it beyond the portal's own flags and baselines.

## Security

`pfq` checks in its **Security Check** step, `ifq` checks again at the end of the batch. The forge
is detected from the origin remote; these CLIs are supported:

| Forge | CLI | Source |
|---|---|---|
| GitHub and GitHub Enterprise Server | `gh` | Dependabot advisories and code-scanning alerts — SARIF results from a Checkmarx or CodeQL action land there too, so cfq needs no scanner CLI of its own |
| GitLab | `glab` | the project's vulnerability report, which needs GitLab Ultimate; findings are counted but never marked fixable, so they do not create a `security-findings` entry |
| Gitea / Forgejo | `tea` | the forge has no security-alerts API; `tea` only confirms login and reachability, and that's reported openly |
| any | — | `npm audit` whenever a `package.json` exists, always in addition |

Any host other than `github.com` is classified by which CLI is logged in to it, in the order `gh`,
`glab`, `tea`, and every query runs against the repository's own host. A missing CLI or login
produces a hint naming the exact fix (`gh auth login --hostname <host>`, `glab auth login
--hostname <host>` or `tea login add --url <host>`), never a generic one.

Only `critical`/`high` findings **with** an available fix get planned as a phase — everything else
stays a warning line.

## Configuration

Precedence: **env var > repo `.claude/cfq/settings.json` > global `settings.json` > default**.
Change via `/cfq`, or `"${CLAUDE_PLUGIN_ROOT}/bin/cfq" settings set [--repo <path>] <key>
<value>`.

See [`docs/configuration.md`](docs/configuration.md) for the full settings reference, including
the language and documentation-level settings.

`conversationLevel` (`expert`, `developer`, `admin` or `eli5`; default `admin`) sets how simply
questions, messages and plan summaries explain things.

A repo can list the tools it needs in `requiredTools` (for example `py:pytest`): `/ifq` stops when
one is missing, `/pfq` only warns. Entries are names that are looked up, never commands that are run.
With a `py:` entry the session runs the check in its own shell, so the `python3` your commands use
there checks the whole list, and the `Required Tools` status line names that interpreter.

A repo's `phaseCommitCommand` (a shell command run before every phase commit) only runs after you
approved that exact command in a terminal: `bin/cfq settings trust-hook`. The prompt refuses a command
with control characters or a newline and shows it in `repr` form. Only a state of exactly `trusted`
runs the command; until then `phase commit` stops with `HOOK_UNTRUSTED` and `/ifq` shows a
`Commit Hook` line; the approval lives in `~/.claude/cfq/trusted-hooks.json`, a changed command asks
again, a plugin update does not.
`preflightInjection` (default on) lets `/pfq` and `/ifq` (started without text) fetch their preflight
when the command loads;
`bin/cfq settings set preflightInjection false` restores the skill's own preflight call. Inbox
entries a plan covers are moved to `plan/done/` when the plan is parked.

### Settings

`/cfq settings` walks the same schema interactively instead — scope (global or this repo), then
group, setting and value, four choices per question with a "more…" page beyond that and "reset to
default" always offered:

```
SETTINGS · magicbox
→ scope?    global | this repo
→ group?    1-4 | more… (5-8)
→ setting?  keys of the group (4 per page, "more…" when needed)
→ value?    bool/enum values as options · "reset to default" · int/string/array/object as free text
✓ Setting   stopUsed: 125000 → 100000 (repo)
```

`/cfq setup` runs the onboarding wizard — global defaults first, then a repo part the first time
it runs in a given repo. Both commands are permanent dashboard entries, not one-time offers.

## Host dependencies

Required: `bash`, `git`, `python3` (3.8 or newer, runs the ported implementations). Installing the
plugin does not install any of these — it only adds the plugin's own files. `bin/cfq doctor check`
reports what's missing and, for a required gap, a platform-appropriate install hint; the bundled
`SessionStart` hook runs it automatically and stays completely silent on a healthy host, only
warning (user and Claude both) when a required command is absent. Optional, each degrading only the
one feature it powers rather than blocking the plugin: `gh`, `glab` or `tea` for the security check
(whichever matches the repo's forge), `npm` for `npm audit` on repos with a `package.json`.

## Platforms

Linux and macOS are fully supported — `bin/cfq` only needs stock Bash 3.2, which is what macOS
ships as `/bin/bash`. Windows is best effort through Git Bash, which is what Claude Code itself
runs hooks and `Bash` tool calls through on Windows; it needs Python 3.8+ on `PATH` as `python3`,
`python` or `py`. cfq's Python scripts re-invoke `bin/cfq` through the `bash` found on `PATH`, so
Git Bash's `bash` must come before any other (e.g. WSL's) — the case when Python was started from
Git Bash, which is the supported setup above.

## Optional dependencies

- **`mattpocock-skills`** — powers `grillMode: classic`, the frontier-per-round interview mode, and
  the `mattpocock-skills:grilling` + `mattpocock-skills:domain-modeling` combination behind the
  "Grilling with docs" path. Install: `/plugin marketplace add anthropics/claude-plugins-official`,
  then `/plugin install mattpocock-skills@claude-plugins-official`.
- **`ponytail`** — powers one one-shot use: the optional cleanup audit, one of several tasks in
  the periodic maintenance run (`maintenanceEvery`) — not the maintenance run itself, and it
  doesn't need ponytail's persistent mode. cfq expects ponytail dormant (`defaultMode: off` in
  `~/.config/ponytail/config.json`) outside that use — its own default is `full`, which would
  otherwise load it into every `pfq`/`ifq` session. `/cfq` offers to set this on first-time setup;
  `bin/cfq doctor check` keeps advising it afterward if declined or if ponytail is installed later.
  Install: `/plugin marketplace add DietrichGebert/ponytail`, then
  `/plugin install ponytail@ponytail`.

Everything except classic grill mode and the ponytail maintenance audit works fully without either plugin —
"Grilling with docs" falls back to the same techniques in prose when `mattpocock-skills` is missing.

## Maintainers

Behavioural eval cases for the skill prose live in `evals/`; see [`evals/README.md`](evals/README.md)
for how to run them.

## Credits

Adapted from Matt Pocock's skills (MIT) — <https://github.com/mattpocock/skills>. The design-tree /
frontier model comes from `grilling`, the glossary-and-ADR discipline from `domain-modeling`, and the
combination of the two from `grill-with-docs`. cfq's own additions are the batched-round format,
the select-box protocol, and the fallback that keeps all of it working without the plugin.

- Grilling: <https://aihero.dev/skills-grilling>
- Grill with docs: <https://aihero.dev/skills-grill-with-docs>
- Domain modeling: <https://aihero.dev/skills-domain-modeling>

MIT licensed.
