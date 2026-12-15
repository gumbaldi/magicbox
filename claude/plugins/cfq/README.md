# code-for-queue (cfq)

Plan with an expensive model, implement with a cheaper one. A planning session turns a feature, a
series of bugs or a rework into numbered phase plans and parks them in a repo-local queue. An
implementation session then works off one batch of that queue, phase by phase, committing every
green phase. A report portal and a cross-repo dashboard show every queue at a glance.

```mermaid
flowchart LR
  A["/pfq — expensive model<br/>interview, phase plans"] --> B["/clear<br/>/model sonnet"]
  B --> C["/ifq — cheaper model<br/>one batch, phase by phase"]
  C -->|"context or rate-limit gate"| B
```

## The three commands

| Command | Long form | Purpose |
|---|---|---|
| `/pfq` | `/plan-for-queue` | Interviews you, reads the code, resolves open questions and parks phase plans in `.claude/cfq/impl/`. It never edits code. |
| `/ifq` | `/implement-for-queue` | Works off one batch of the current repo's queue, phase by phase, committing and pushing each green phase. |
| `/cfq` | `/code-for-queue` | Cross-repo dashboard, first-time setup (`/cfq setup`), settings (`/cfq settings`) and the `todo/` sweep. |

A short command and its long form start the same skill.

## How a batch runs

1. `/pfq` interviews you (quick, thorough grilling, or grilling with docs), shows the finished plan
   in detail and parks the batch only after your go-ahead. The plan files are plain Markdown and
   may be edited by hand before implementation starts.
2. Start a fresh session with `/clear` and switch to a cheaper model with `/model sonnet`.
3. `/ifq` checks the model, shows the batch and asks for the start go-ahead. Then it takes the repo
   lock, creates the batch branch `cfq/<batch>` (`branchPerBatch`, on by default) and works through
   the phases.
4. Every green phase is committed and pushed at once. A red phase stops the batch and leaves the
   phase open.
5. The session hands off when the capacity gate (`stopUsed`) or a rate-limit threshold fires. A
   finished batch moves to `impl/done/`. Merging the branch is your own step.

One batch per session: different plans belong in separate context windows.

By default (`orchestratorMode`, on) each phase runs in its own worker sub-agent with a fresh context
window, and a tester checks the staged result before every commit (`testerModel`, default `haiku`).
The session itself only reads the worker reports, so no `/clear` is needed between phases. Phase
workers run on `workerModels` (default `sonnet,haiku`); a phase's optional `## Model` section can
name another entry, and a worker that finds its phase harder than planned escalates to the next
stronger model. With `orchestratorMode` set to `false` the session implements every phase itself
(classic mode), and `onePhasePerSession` (default `true`) then ends the session after one phase.

## Installation

```
/plugin marketplace add gumbaldi/magicbox
/plugin install cfq@magicbox
```

The first `/cfq` or `/pfq` walks the global setup wizard. In each repo a second, repo-scoped wizard
runs once before the first planning interview. Run `/cfq setup` again at any time. Details are in
[docs/setup.md](docs/setup.md).

**Requirements:** `bash`, `git` and Python 3.8 or newer (as `python3`, `python` or `py`). Installing
the plugin does not install them. `bin/cfq doctor check` reports what is missing and how to install
it. Optional: `gh`, `glab` or `tea` for the security check (whichever matches the repo's forge) and
`npm` for `npm audit` on repos with a `package.json`.

**Upgrading:** the marketplace and plugin renames, and the upgrade from `code-for-queue` 0.1.x, are
described in [docs/setup.md](docs/setup.md#upgrading). A batch without a `status.json` is not offered
by `/ifq` until the one-time migration has run. Run it once in every repo with a queue, on every
machine:

```bash
python3 <plugin-root>/tools/once_migrate_status.py <repo-root>
```

## The queue

Everything lives under `<repo>/.claude/cfq/`:

```
<repo>/.claude/cfq/
  settings.json          repo-scoped setting overrides (trackable)
  impl/                  phase-plan batches: /pfq writes, /ifq reads
    <NNN>-<YYYY-MM-DD>-<topic>/
      01-first-phase.md  one file per phase
      status.json        state of every phase: open, done, error or skipped
      report.json        ledger: phase results, telemetry, notes
      done/, skipped/    mirror of status.json
    done/                finished batches
  plan/                  planning-request inbox: /ifq writes, /pfq reads
  todo/                  one-off follow-ups: /ifq writes, /cfq works them off
  reports/               report portal (index.html and data/)
  telemetry.jsonl        one record per planning session and per phase
  .lock                  held by the running /ifq session
```

- `status.json` is the one authority for phase state. `done/` and `skipped/` only mirror it.
- `gitStatePolicy` (default `local`) keeps all of this out of Git through the clone's
  `.git/info/exclude`, except `settings.json`. `trackable` leaves it to your own `.gitignore`. cfq
  never edits `.gitignore`.
- `.dependsOn` (one batch directory name per line) blocks a batch until those batches are in
  `impl/done/`. A name that matches nothing is flagged, never blocking. `.priority` containing `high`
  flags a batch.
- `plan/` collects work that `/ifq` found out of scope. `/pfq` offers these entries when it starts.
- `todo/` collects leftovers that still need a manual look. An entry may carry a
  `check: <shell-command>` line; exit code 0 means it is done. `/cfq` runs these checks in its sweep.
- A finding about cfq itself goes to the global framework inbox (`note plan --framework`), and
  `/pfq` imports it inside the repo named by `frameworkRepo`.

## The skills

### `/pfq` — planning

`/pfq` asks for the interview depth first (quick, thorough grilling, or grilling with docs). Grilling
with docs also writes `CONTEXT.md` and `docs/adr/`. It then reads the code, clarifies open points,
proposes a phase split and parks the numbered plan files under `impl/<batch>/`. Each batch context
holds a Goal, a Background (what exists today and what prompted the batch) and an Approach (the chosen
way, the rejected alternative and the phase roadmap). Each phase file follows
`<plugin-root>/references/phase-template.md`. The post-write audit runs in the
background, and while it runs `/ifq` does not offer the batch. `auditBarrier` (default on) switches
that hold off when set to `false`.

### `/ifq` — implementation

`/ifq` gates on the model, picks the next batch in order (or the one you name) and shows the batch
overview. It asks before touching anything. Its subcommands:

```bash
/ifq                      # choose a batch, then the start gate
/ifq resume               # continue the batch in progress; skips the start gate
/ifq start [<batch>]      # take the batch in progress or the next one; skips the start gate
/ifq skip <NN> [reason]   # skip phase NN and carry on
/ifq unskip <NN>          # bring a skipped phase back
```

Only one `/ifq` session works a repo at a time. A second session aborts with the name of the holder,
unless the holder has been silent for `sessionStaleSeconds` (default 1800), in which case it is taken
over. Context and rate-limit gates are described in [docs/usage.md](docs/usage.md#implement-a-batch--ifq).
Capacity (`stopUsed`) always stops the session. A rate-limit threshold only warns, and you decide
whether to continue.

Each session ends on a short banner that names the result and links the report, for example
`✅ PHASE 08/11 DONE · 3 open`. `batchReview` (default `off`) can run `/code-review` over the batch
once its last phase is green.

### `/cfq` — dashboard and settings

`/cfq` shows the cross-repo dashboard: every registered repo and every repo found under `scanRoots`,
with its open and finished batches, the phase table of the repo you stand in, and the configuration
block. It also runs the setup wizard (`/cfq setup`), the settings menu (`/cfq settings`) and the
`todo/` sweep for the current repo.

## Report portal

`<repo>/.claude/cfq/reports/index.html` is the one place to inspect a repo's queue. It is a
single-page viewer over plain data files that every mutating command keeps current. No page is
rendered by a model, so it costs no model tokens.

- **Overview:** **Now** (running batches and their current phase), **Needs attention** (warnings and
  batches waiting on the audit), **Last 10 batches** and the tabs Batches, Trends, Todos, Plan inbox
  and Archive.
- **Batch page:** header with status, branch and merge state, then the tabs Overview, Phases, Cost,
  Plan context, Notes and Closing.
- **Entry page:** the full text of one `todo/` or `plan/` entry.
- **Cross-repo index:** with `reportDir` set, one row per mirrored repo.

Planning and implementation each have one colour, and each model family keeps one colour on every
page. Open batches, unfinished phases and open inbox entries offer "Open folder" and "Copy path", so
you can edit a plan before `/ifq` picks it up.

### Acknowledging a warning

The portal is static and cannot write. Accept a warning with a command. **Acknowledge** in "Needs
attention" copies it ready to paste:

```bash
bin/cfq flag ack <repo-root> <batch> --code <code> [--phase <slug>] [--note <text>]
bin/cfq flag unack <repo-root> <batch> --code <code> [--phase <slug>]
bin/cfq flag list <repo-root> [--json]
```

The acknowledgement is stored under `acks` in the batch's `report.json`. It applies to one warning
only and lapses when the warning changes. Acknowledgeable codes are `red-attempt`, `question`,
`reopened`, `no-commit`, `no-telemetry`, `undeclared-files`, `checks-skipped`, `finish-errors` and
`lang-issues`. A new security finding (`security-new`) cannot be acknowledged.

## Reports and telemetry

- **`report.json`** (per batch): each phase's summary, verification, deviations, observations, commit
  SHA, diffstat and telemetry by model and layer. The batch also records the planning cost, its
  `plan/` and `todo/` notes and the closing snapshot. Scripts write everything except the summary,
  the deviations and the observations.
- **`telemetry.jsonl`** (per repo): one record per planning session and per phase. It holds turns,
  wallclock, active working time and tokens by model, effort, agent and layer. Prompts, responses,
  tool arguments and file contents are never recorded.
- `bin/cfq report gates <repo-root>` shows what the plan checks cost per batch.
  `bin/cfq report check-times <repo-root>` shows the time of each check command.
- `telemetrySyncRepo` can point at a dedicated git repo that receives the telemetry lines.

## Hooks

- **`SessionStart`** runs `bin/cfq doctor hook`. It stays silent on a healthy host and warns only when
  a required command is missing. It never installs anything.
- **`PreToolUse`** runs `bin/cfq guard pretooluse`. It denies a raw shell mutation of `.claude/cfq`
  (`rm`, `mv`, `cp`, `sed -i`, a `>` redirect, `find … -delete` and similar), and a `Write` or `Edit`
  into a batch's `done/`, `skipped/` or `status.json`. Reads and `bin/cfq` calls are always allowed.
  It fails open on an internal error, and there is no setting to switch it off.

If you run your own guard hooks, let these paths through, or `/pfq` stops halfway through a park:
`<repo>/.claude/cfq/**`, `<repo>/CONTEXT.md` and `<repo>/docs/adr/**`. `bin/cfq layout` is the source of
truth for the list. Renaming the queue layout means updating those hooks as well.

## Configuration

Precedence: **env var > repo `.claude/cfq/settings.json` > global `~/.claude/cfq/settings.json` >
default**.

```bash
"${CLAUDE_PLUGIN_ROOT}/bin/cfq" settings list
"${CLAUDE_PLUGIN_ROOT}/bin/cfq" settings set maintenanceEvery 25
"${CLAUDE_PLUGIN_ROOT}/bin/cfq" settings set --repo "$(git rev-parse --show-toplevel)" docLevel standard
"${CLAUDE_PLUGIN_ROOT}/bin/cfq" settings unset --repo "$(git rev-parse --show-toplevel)" docLevel
```

Or use `/cfq settings`, which walks the same schema interactively. The most used settings:

| Setting | Default | Effect |
|---|---|---|
| `orchestratorMode` | `true` | Each phase runs in its own worker sub-agent. |
| `workerModels` | `sonnet,haiku` | Models phase workers may run on. The first entry is the default. |
| `testerModel` | `haiku` | Checks each staged phase before commit. `off` disables the check. |
| `testerCommitGate` | `refuse` | Stops the phase commit while the tester has not passed the phase. `warn` commits and records it, `off` skips the rule. |
| `planModels` / `implModels` | `opus,fable` / `sonnet,haiku` | Models `/pfq` and `/ifq` may run under. |
| `stopUsed` | `125000` | Context tokens at which `/ifq` hands off. `-1` never stops for this reason. |
| `stopFiveHourPct` / `stopSevenDayPct` | `70` / `95` | Rate-limit thresholds that warn. `-1` disables one. |
| `onePhasePerSession` | `true` | Classic mode: one phase per session. |
| `batchReview` | `off` | Runs `/code-review` over a finished batch. |
| `conversationLevel` | `admin` | How simply questions and summaries are phrased: `expert`, `developer`, `admin` or `eli5`. |
| `gitStatePolicy` | `local` | Keeps queue state out of Git (`local`) or leaves it to your `.gitignore` (`trackable`). |
| `htmlReport` / `reportDir` | `true` / empty | Keeps the report portal current. `reportDir` adds an extra mirror with a cross-repo index. |
| `editor` | `vscode` | Editor for the portal's "Open folder" links. `off` hides them. |
| `phaseCommitCommand` | empty | Shell hook run before every phase commit. It runs only after `bin/cfq settings trust-hook` approved that exact command. |

Full reference: [docs/configuration.md](docs/configuration.md).

## Security

`/pfq` runs the security check when it plans, and `/ifq` runs it again when the batch ends. The forge
comes from the `origin` remote.

| Forge | CLI | Source |
|---|---|---|
| GitHub and GitHub Enterprise | `gh` | Dependabot advisories and code-scanning alerts |
| GitLab | `glab` | Project vulnerability report (needs GitLab Ultimate). Findings are never marked fixable, so they create no phase. |
| Gitea and Forgejo | `tea` | No security-alert API. `tea` only confirms login and reachability. |
| any | `npm` | `npm audit` whenever a `package.json` exists |

Only `critical` or `high` findings that have a fix become a phase. Everything else stays a warning. A
missing CLI or login produces the exact fix command for that host.

## Platforms

Linux and macOS are fully supported. `bin/cfq` needs only the Bash that macOS ships as `/bin/bash`
(3.2). Windows is best effort through Git Bash, which runs the hooks and `Bash` tool calls of Claude
Code there. Python 3.8 or newer must be on `PATH` as `python3`, `python` or `py`. Git Bash's `bash`
has to come before any WSL `bash` on `PATH`.

## Optional plugins

- **`mattpocock-skills`** powers classic grill mode and the "grilling with docs" path. Without it, the
  same techniques run in prose. Install: `/plugin marketplace add anthropics/claude-plugins-official`,
  then `/plugin install mattpocock-skills@claude-plugins-official`.
- **`ponytail`** powers the optional cleanup audit inside the periodic maintenance run. cfq expects
  ponytail dormant outside that use (`defaultMode: off` in `~/.config/ponytail/config.json`). `/cfq setup`
  offers to set this. Install: `/plugin marketplace add DietrichGebert/ponytail`, then
  `/plugin install ponytail@ponytail`.

cfq works fully without either plugin.

## Documentation

- [docs/setup.md](docs/setup.md): installation, first-time setup, upgrading
- [docs/usage.md](docs/usage.md): what each skill does and produces
- [docs/configuration.md](docs/configuration.md): every setting, global and per repo
- [docs/design-notes.md](docs/design-notes.md): why the rules are the way they are
- [references/](references/): the prose the skills load on demand
- [evals/README.md](evals/README.md): behavioural eval cases for the skill prose
- [CLAUDE.md](CLAUDE.md): guidance for contributors

Run the test suite from the repository root with:

```bash
python3 -m unittest discover -s claude/plugins/cfq/tests
```

## Credits

Adapted from Matt Pocock's skills (MIT), <https://github.com/mattpocock/skills>. The design-tree and
frontier model come from `grilling`, the glossary and ADR discipline from `domain-modeling`, and the
combination of the two from `grill-with-docs`:

- Grilling: <https://aihero.dev/skills-grilling>
- Grill with docs: <https://aihero.dev/skills-grill-with-docs>
- Domain modeling: <https://aihero.dev/skills-domain-modeling>

MIT licensed.
