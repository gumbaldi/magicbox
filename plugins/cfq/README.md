# cfq

cfq ("code for queue") lets an AI coding tool plan a change with you first, and then implement it with models
that are as cheap as possible. It is a plugin for Claude Code and for Codex. Both share one queue of plans:
plan in one tool, implement in the other.

## Why this exists

Strong AI models are expensive, and a small monthly budget is used up quickly. Cheap models write good code when
someone has decided beforehand what is to be built and how to tell that it is done. So cfq separates the two:

- **Plan while you are there.** It asks you what the code cannot answer, and saves the result as a plan.
- **Implement when there is budget.** Today, next week, or only the next step of the plan.
- **Do not forget the rest.** Tests, security, documentation and needless complexity are checked every time.

## Commands

| Claude Code | Codex | What it does |
|---|---|---|
| `/pfq <wish>` | `$cfq:pfq <wish>` | Plans: interviews you, splits the wish into packages, has the plan checked, saves it. Never changes code. |
| `/ifq [plan] [packages]` | `$cfq:ifq [plan] [packages]` | `/ifq 12 2` does two packages of plan 12. In performance mode `/ifq resume` continues through the ready queue. |
| `/cfq <wish>` | `$cfq:cfq <wish>` | Does both: plans, asks for your go, implements. |
| `/cfq` | `$cfq:cfq` | Shows the plans, the inbox (findings to look at later) and the settings. Also runs an audit, shows the report, changes a setting or repairs the queue. |

Example: `/pfq Users should be able to delete their own notes`, and later `/ifq`.

## How it works

```mermaid
flowchart LR
    W[Your wish] --> I[Interview]
    I --> P[Plan with packages]
    P --> C[Check by a second agent]
    C --> Q[(Queue in ~/.cfq)]
    Q --> O[Orchestrator briefs a worker]
    O --> T[Tests and reading the diff]
    T -->|defects| O
    T -->|good| G[Commit and push]
    G -->|next package| O
    G -->|all done| R[Final review]
```

1. **Interview.** cfq asks how deep it should go: a few questions, or a *grilling* that goes through every open
   decision, round by round, with a recommendation for each. Before it writes the plan, it shows you every
   decision it made on its own.
2. **Plan.** It holds the goal, your decisions, the rules that apply, and *packages*: steps that can be tested
   and committed on their own. It says what must be true at the end, not which lines to edit, so it does not
   go stale. A second agent that does not know the conversation looks for gaps.
3. **Implementation.** The *orchestrator* is the session you started. For each package it instructs a *worker*,
   a second agent on the cheapest model that can do it. It has the tests run, reads the whole change and
   commits. It makes only small changes itself: up to about 30
   lines, in files it has already read, without new tests.
4. **Final review.** An agent that knows nothing of the work looks at the complete result.

You can stop after every package, because each one is committed and pushed.

Searches across many files go to *search agents* on the cheapest model, while planning and while implementing.
Workers can delegate a search when the orchestrator reserves a slot and the tool supports it.

A model can forget or misjudge things. These points are therefore guaranteed by a script:

- Only content that passed its checks in exactly this form is committed.
- One session at a time works on a plan or in a folder, across both tools.
- A plan that builds on another one cannot be started before that one is finished.
- The queue offers no new packages at a usage limit or an enabled context limit.
- Audits are not forgotten, and the report shows what happened, not what a model remembers.

## Budget or quality

Small budgets are what cfq is made for. On first use it asks which profile you want:

| | `budget` | `quality` |
|---|---|---|
| Leads: plans, briefs, reads every diff | Sonnet / Sol | Opus / Astra |
| Searches | Haiku / Luna | Haiku / Luna |
| Routine packages | Haiku / Luna | Sonnet / Terra |
| Several components | Sonnet / Terra | Sonnet / Sol |
| Hard packages | Sonnet / Sol | Opus / Astra |
| Review of the plan and of the result | Sonnet / Sol | Opus / Astra |

`cfq set profile quality` changes the model choices globally, `cfq set profile quality --repo` only in this repository. Or tell
`cfq`. Single models can be changed on top, see Settings. The checks, the commits and the review are the
same in both. The table is a starting point: the leading session picks model and effort (how long a model
thinks) for each package by its difficulty, and the profile tells it what to weigh: the best
value for the money, or the best result.

- The first entry in `models.<tool>.orchestrator` is the preferred model. An expensive alternative
  requires approval at start. Explicit approval from the user or binding project instructions counts.
  A successful `cfq start 12 --expensive` remembers it across plans and resumes in this repository
  for the same tool, session, exact model, profile, allowed models and cost list. A failed start
  grants nothing. Approval never expands the list of allowed models or the scope of work.
- It also asks before it changes code without a plan: plan it with `cfq`, or really do it directly? Your
  answer holds for the session. Sonnet, Sol and smaller models do not ask.
- A worker that keeps failing first gets a better brief or a smaller package. Only if that is not the reason,
  the next stronger model takes over without asking, if necessary up to Opus or Astra. This should be rare,
  holds for that package only, and you are told. The report shows what each model cost.
- Every package is committed on its own. Park plans, implement one or two packages when there is budget,
  and go on in the other tool.

For a project with an agreed orchestrator, set the order once in that repository. For example,
`cfq set models.codex.orchestrator '["astra","sol"]' --repo` prefers Astra and allows Sol,
while keeping the current worker choices. Use model names without effort here. The host sets
the session's reasoning effort. Follow any binding project requirements for it.

### Worker choices in plans

The plan can move between Claude Code and Codex. Put a role and an optional reasoning effort
(`low`, `medium` or `high`) under the package title. For example:

```markdown
### 03 Connect the storage adapter (M)
Worker: integration medium
Needs: 01, 02
```

Choose `routine` for a known change with a direct test, `integration` for interfaces or state and
`complex` for interacting constraints. The package list resolves the role using the current tool's
settings. An explicit effort in a model override takes priority over the plan, then the plan over
the profile. Effort applies where the tool supports it. Older packages show a common default if
all roles agree, otherwise the choice stays open. The orchestrator can adjust the choice within
project rules without asking. A planned model is an estimate, and the report records actual usage.

## Let another workflow lead

Set `cfq set activation passive --repo` in a project that already has its own planning and
review process. The session-start and edit hooks stay silent there, including in linked Git
worktrees. Other repositories keep their own activation settings, even in a mixed patch.
Ordinary requests such as “continue the plan” stay with the existing workflow.

An explicit CFQ, PFQ or IFQ request still works with the usual model, quota, lock and commit
checks. Passive activation leaves existing plans and the host's permissions alone.
Use `cfq settings --run` to see the effective choice. To restore the inherited setting, run
`cfq set activation default --repo`. Start a fresh session if the host still has an earlier
session-start instruction in its context.

## Running one or several workers

Use `$cfq:ifq mode` in Codex or `/ifq mode` in Claude Code to see the current settings and
available choices without starting a plan. The same view is available through `$cfq:cfq mode`
or the terminal command `cfq settings --run`. It distinguishes the configured maximum from
the current worker limit. The number of active workers can be lower if packages depend on
each other, resources overlap or the host has fewer slots.

At start, on resume and when settings change, the orchestrator shows the mode and worker limit
alongside the plan. To change it during work, say “Use performance mode for this repository,
with up to three workers across packages and plans.” Current workers finish. The next round
uses the new settings within the authorized plans and package count. Repository settings
persist until changed or reset. The host controls the session model and its reasoning effort.

The execution `mode` works with either model profile. The default `budget` runs one worker at a time
with a context stop at 140000 tokens. Use `performance` to continue across ready plans with
`ifq resume`. A named plan always limits the run to that plan. Start with two workers in one plan.
To allow three across independent plans as well, run these commands in the repository:

```bash
cfq set mode performance --repo
cfq set maxParallelWorkers 3 --repo
cfq set parallelScope both --repo
cfq next
```

`cfq next` previews one round without starting work. `cfq next 12 --limit 2` restricts it to plan 12
and at most two packages. The orchestrator still checks for conflicts and available agent slots.
Concurrent workers run in isolated working copies. Integration, checks and commits happen one at a time.
The report uses plan tags on agents and charges shared orchestrator turns to the earliest active plan.
Use `cfq stop 12` to release one plan or `cfq stop` for all plans held by the session.

### Plan leads

Budget mode always disables plan leads. When switching to budget, the main session takes over
their work. The saved preference applies again when you return to performance mode.

In performance mode with `planLeads` set to `auto`, `cfq next` suggests a dedicated lead per longer plan when at
least two concurrent plans each have two or more open packages. The main session can reuse
these agents across rounds. Each prepares worker briefs, reviews staged changes, diagnoses
defects and reports to the main orchestrator. Their usage counts as orchestration for their plan.

Only the main session dispatches workers, owns locks, runs queue checks and commits. Active
leads share the same concurrency limit as workers and searches. With two slots the leads can
brief in parallel, then yield both slots to workers. The main session takes over if host limits,
resource conflicts or missing follow-up support make leads impractical. To avoid the additional
coordination cost while retaining parallel workers, use `cfq set planLeads off --repo`.

Use `Needs` only for required results in the same plan. A skipped prerequisite still blocks its
consumer. Revisit the dependency if the result already exists. Use `After` for a required earlier plan.
Shared files, ports or databases can make serial execution safer even without a dependency.

Performance mode leaves context management to the host by default. An explicit `contextLimit`
applies in either mode. Use `cfq set contextLimit 0` to continue through automatic compaction,
or `cfq set contextLimit default` to restore the inherited setting. Usage limits always apply.

## Install

Install `cfq@magicbox` from a configured Magicbox marketplace. When upgrading from
`cfq2@magicbox`, finish active sessions first and remove that plugin at each installed scope.
Both versions use the same `~/.cfq` plans, history and settings. Avoid enabling both sets of hooks.
For the older repository-local queue, finish open batches with the original version before upgrading.

Claude Code:

```bash
claude plugin install cfq@magicbox
```

Codex:

```bash
codex plugin add cfq@magicbox
```

Then approve its hook once with `/hooks` in Codex. Without it, Astra does not ask before it changes code
without a plan; everything else works.

The queue is in `~/.cfq` (or `$CFQ_HOME`), outside the repositories. In the Codex sandbox
`workspace-write`, add the folder to `~/.codex/config.toml`. `.git` stays read-only there, so Codex
asks before every check and commit; `auto_review` answers these questions without you. `codex exec`
cannot ask at all and needs it.

```toml
approvals_reviewer = "auto_review"

[sandbox_workspace_write]
writable_roots = ["/home/<you>/.cfq"]
```

Claude Code asks before it edits files there, unless `~/.cfq` is in `permissions.additionalDirectories`.

## Settings

There are three levels, and the later one wins: the default, your setting for all repositories (global), and
the one for a single repository.

- `/cfq setup` goes through the important ones once. It can reuse values from the legacy settings.
- `/cfq settings` shows every setting, explains it, and asks whether a change holds for all
  repositories or only for this one.
- In the terminal, `cfq settings` shows every value, the level it comes from, and what each level holds.
  `cfq set` changes one; `--repo` for this repository only, and the value `default` removes it from that level:

```bash
cfq set conversationLevel developer
cfq set docLanguages '["de"]' --repo
cfq set models.claude.routine sonnet
```

The settings are in `~/.cfq/config.json` and, for one repository, in `~/.cfq/repos/<repository>/config.json`.
A value that makes no sense is refused.

| Key | Default | Meaning |
|---|---|---|
| `activation` | `standard` | `standard` enables the normal hooks. `passive` leaves other workflows alone until CFQ is explicitly requested |
| `profile` | asked on first use | `budget` or `quality`: the starting point for `models`. A repository that names one starts from it, without the `models` of the global file |
| `models` | from the profile | Per tool: who may orchestrate, and the model for searches, for routine, integration and complex work, and for the review |
| `mode` | `budget` | `budget` runs serially. `performance` enables parallel selection and queue continuation on resume |
| `parallelScope` | `packages` | `packages` within one plan, `plans` one package per plan, or `both` giving each plan a turn before filling spare slots |
| `planLeads` | `off` in budget, `auto` in performance | Always off in budget. In performance use `auto` for longer independent plans or `off` for direct supervision |
| `maxParallelWorkers` | `2` | Shared limit per orchestrator across plans in performance mode. Use `1` for serial queue runs |
| `stopAt5hPct` | `85` | Use of the 5-hour limit, in percent, at which no new package starts; `100` uses it up completely |
| `stopAt7dPct` | `95` | The same for the weekly limit. Workers run in parallel only 30 points below both |
| `contextLimit` | `140000` in budget, `0` in performance | Session token limit for starting work. `0` disables the context stop |
| `language` | `en` | Language of plans, code, documentation and commits |
| `conversationLevel` | `admin` | Who questions, messages and the goal of a plan are written for: `expert`, `developer`, `admin` (a junior administrator) or `eli5` (no technical background) |
| `docLanguages` | `[]` | Further languages of the documentation, for example `["de"]`; see Translations |
| `translationFiles` | `*/locales/*`, `*/locale/*`, `*/i18n/*`, `*/lang/*`, `*/translations/*` | Files that hold other languages on purpose, so nobody reports or translates them |
| `expensive` | `["opus", "fable", "astra"]` | Models that ask before they change code without a plan, or implement one although the profile recommends another; `[]` switches it off |
| `projectRules` | none | Folder with rules for all projects, see below |
| `auditEvery` | `50` | Commits after which an audit of the repository is due; `0` switches it off |
| `changelogFile` | `.claude/cfq/changelog.yml` | The changelog in the repository; an empty text switches it off |
| `reportDir` | `~/.cfq/reports` | Folder of the report, only in the global file; for example one that Windows can open |
| `editor` | `vscode` | Editor for the links of the report: `vscode`, `cursor`, `windsurf` and others of the same family; `off` hides them |

Usage limits come from the session file in Codex. In Claude Code they come from the copies of the status
line's input in `~/.claude/.ctx/`. The newest one counts, also from another session, because the limits belong
to the account; so they are known in a session without a status line too, such as `claude -p`. Without a
usable copy they are unknown, which never stops a plan but keeps workers one after the other.

## Numbers, order and changelog

Every plan has a number, for example `012-2026-12-22-delete-own-notes`. All commands take the number alone:
`/ifq 12`. Numbering continues from the repository’s existing history.

When a plan builds on another one, it says so below its title, and `ifq` refuses to start it too early:

```markdown
# Share notes
After: 012-2026-12-22-delete-own-notes
```

When a plan is finished, cfq puts an entry on top of `.claude/cfq/changelog.yml`: number, branch, dates, and
one line per package. That is a commit of its own. Older entries keep their original format.
Every commit of a package also ends with a line such as `Cfq-Package: 012-2026-12-22-delete-own-notes/01`.
It shows later why a line of code exists, and the queue can be repaired from it.

## Notes for later

What comes up while planning, implementing or in an audit, but does not belong to the plan, is written into
the inbox of the repository and not changed on the way. Every note says what was found where, what happens if
nobody acts, and which plan it comes from. The report at the end of a plan lists them. `pfq` without a wish
offers them for planning, checks first whether they still hold, and deletes what is done.

`cfq repair` finds open notes in the legacy repository-local queue. Adding `--apply` copies
them into the inbox. The originals stay unchanged.

## When the queue is broken

A crash, a rewritten branch or a moved folder can leave the queue and Git with different stories. Ask `cfq`
to repair it, or run this in the repository. The first command only looks and tells you what it would do:

```bash
cfq repair
cfq repair --apply
```

It rebuilds a lost state from the commits, finds packages that were committed but not recorded, follows a
rewritten branch, and frees plans whose working copy is gone. What only you can decide it names, such as a
commit that no longer exists. After moving a repository it offers to take over its former queue. Unreadable
files are kept with the ending `.broken`.

## Documentation and your own rules

A change is done only when the documentation it touches is right again. New text is written so that a
junior administrator who does not know the project can follow it.

If you have rules for all your projects, name their folder. It needs a `README.md` as entry page:

```json
{"projectRules": "~/rules"}
```

Planning reads the chapters that apply and writes what they demand into the plan. The audit checks the
whole repository against them. If a repository pins a version of the rules, or has rules of its own in
`CLAUDE.md`, `AGENTS.md` or a conformance file, those win.

### Translations

With `docLanguages` set to `["de"]`, the German version of `README.md` is `docs/de/README.md`, and that of
`docs/setup.md` is `docs/de/setup.md`. A worker that changes one of them updates the other. When a plan is finished,
the script checks it: a changed document without its changed translation stops it, unless you accept that.

## Audit

After every plan a reviewer without any history looks for defects, security gaps, needless complexity and
tests that prove nothing. The same questions for the whole repository come up every `auditEvery` commits:
`pfq` and `cfq` start the audit when it is due and the budget allows, `ifq` only implements plans and says
that one is due. Findings go into the inbox; you decide what becomes a plan. `$cfq:cfq audit` or `/cfq audit` starts one at any
time.

## Report

`~/.cfq/reports/index.html` shows all repositories in the browser. It is rebuilt whenever a plan is parked,
started, stopped or finished, and `/cfq` tells you where it is.

- **Overview:** what is in work, what comes next, what needs you, and what the last 30 days cost.
- **Plans:** search, filter and sort all plans of all repositories, or choose one repository.
- **A plan:** its packages with what was planned, what was done, every check, the changed files and the commit;
  its cost for planning, orchestrator, workers, searches and review; the plan itself, the history and the review.
- **Trends:** cost per plan or month, per model, planned size against real cost, and how well each worker
  model does: how often its first check is green, and how often a stronger one had to take over.

A warning, such as a blocked package, stays until you mark it as seen: the button copies a command for the
terminal. It comes back when the same thing happens again.

Every figure is recorded by the script or read from the session files of Claude Code and Codex, never from a
model's memory. Prices are list prices per token; with a subscription you do not pay them, but they show what
uses up your limit. Planning counts from the start of the session or the end of its previous plan, so plan in a
fresh session for exact numbers. `data.json` next to the page holds the same figures for your own analysis.
