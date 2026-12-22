# cfq2

cfq2 ("code for queue") lets an AI coding tool plan a change with you first, and then implement it with models
that are as cheap as possible. It is a plugin for Claude Code and for Codex. Both share one queue of plans:
plan in one tool, implement in the other.

## Why this exists

Strong AI models are expensive, and a small monthly budget is used up quickly. Cheap models write good code when
someone has decided beforehand what is to be built and how to tell that it is done. So cfq2 separates the two:

- **Plan while you are there.** It asks you what the code cannot answer, and saves the result as a plan.
- **Implement when there is budget.** Today, next week, or only the next step of the plan.
- **Do not forget the rest.** Tests, security, documentation and needless complexity are checked every time.

## Commands

| Claude Code | Codex | What it does |
|---|---|---|
| `/pfq <wish>` | `$pfq <wish>` | Plans: interviews you, splits the wish into packages, has the plan checked, saves it. Never changes code. |
| `/ifq [plan] [number]` | `$ifq [plan] [number]` | Implements a saved plan, or only its next packages. |
| `/cfq <wish>` | `$cfq <wish>` | Does both: plans, asks for your go, implements. |
| `/cfq` | `$cfq` | Shows the plans, the inbox (findings to look at later) and the settings. Also runs an audit or shows the report. |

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

1. **Interview.** cfq2 asks how deep it should go: a few questions, or a *grilling* that goes through every open
   decision, round by round, with a recommendation for each. Before it writes the plan, it shows you every
   decision it made on its own.
2. **Plan.** It holds the goal, your decisions, the rules that apply, and *packages*: steps that can be tested
   and committed on their own. It says what must be true at the end, not which lines to edit, so it does not
   go stale. A second agent that does not know the conversation looks for gaps.
3. **Implementation.** The *orchestrator* is the session you started. For each package it instructs a *worker*,
   a second agent on the cheapest model that can do it. It has the tests run, reads the whole change and
   commits. Changes of a few lines it makes itself.
4. **Final review.** An agent that knows nothing of the work looks at the complete result.

You can stop after every package, because each one is committed and pushed.

A model can forget or misjudge things. These points are therefore guaranteed by a script:

- Only content that passed its checks in exactly this form is committed.
- One session at a time works on a plan or in a folder, across both tools.
- No new package starts when the context (the working memory of the model) or a usage limit runs out.
- Audits are not forgotten, and the report shows what happened, not what a model remembers.

## Budget or quality

Small budgets are what cfq2 is made for. On first use it asks which profile you want:

| | `budget` | `quality` |
|---|---|---|
| Leads: plans, briefs, reads every diff | Sonnet / Sol | Opus / Astra |
| Routine packages | Haiku / Luna | Sonnet / Terra |
| Several components | Sonnet / Terra | Sonnet / Sol |
| Hard packages | Sonnet / Sol | Opus / Astra |
| Review of the plan and of the result | Sonnet / Sol | Opus / Astra |

`cfq2 profile quality` switches everything, `cfq2 profile quality --repo` only this repository; or just tell
`cfq`. Single models can be changed on top, see Settings. The checks, the commits and the review are the
same in both.

- A session on Opus, Fable or Astra asks before it implements a plan, unless the profile says that this
  model leads. It recommends a fresh session on the cheaper model.
- It also asks before it changes code without a plan: plan it with `cfq`, or really do it directly? Your
  answer holds for the session. Sonnet, Sol and smaller models do not ask.
- A worker that keeps failing first gets a better brief or a smaller package. Only if that is not the reason,
  the next stronger model takes over without asking, if necessary up to Opus or Astra. This should be rare,
  holds for that package only, and you are told. The report shows what each model cost.
- Every package is committed on its own. Park plans, implement one or two packages when there is budget,
  and go on in the other tool.

## Install

The skills have the same names as those of cfq. Enable one of the two plugins at a time, and finish
batches that are still open in the old queue with cfq.

Claude Code:

```bash
claude plugin disable cfq@magicbox
claude plugin install cfq2@magicbox
```

Codex, with this repository as a configured marketplace:

```bash
codex plugin remove cfq@magicbox
codex plugin add cfq2@magicbox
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

`~/.cfq/config.json` for everything, `~/.cfq/repos/<repository>/config.json` for one repository. Write
only what differs from the default, or tell `cfq` what to change.

| Key | Default | Meaning |
|---|---|---|
| `profile` | asked on first use | `budget` or `quality`: the starting point for `models`. A repository that names one starts from it, without the `models` of the global file |
| `models` | from the profile | Per tool: who may orchestrate, and the model for routine, integration and complex work and for the review |
| `maxParallelWorkers` | `2` | Upper limit; `1` switches parallel work off |
| `stopAtUsagePct` | `90` | Usage limit at which no new package starts; workers run in parallel only 30 points below it |
| `contextLimit` | `140000` | Tokens in the session at which no new package starts |
| `language` | `en` | Language of plans, code and commits |
| `expensive` | `["opus", "fable", "astra"]` | Models that ask before they change code without a plan, or implement one although the profile recommends another; `[]` switches it off |
| `projectRules` | none | Folder with rules for all projects, see below |
| `auditEvery` | `50` | Commits after which an audit of the repository is due; `0` switches it off |
| `reportDir` | `~/.cfq/reports` | Folder of the report, only in the global file; for example one that Windows can open |

Usage limits come from the session file in Codex. In Claude Code they come from
`~/.claude/.ctx/<session>.json`, a copy of the status line's input; without it they are unknown, which
never stops a plan but keeps workers one after the other.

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

## Audit

After every plan a reviewer without any history looks for defects, security gaps, needless complexity and
tests that prove nothing. The same questions for the whole repository come up every `auditEvery` commits:
`pfq` and `cfq` start the audit when it is due and the budget allows, `ifq` only implements plans and says
that one is due. Findings go into the inbox; you decide what becomes a plan. `cfq audit` starts one at any
time.

## Report

Every step is recorded by the script, not by the model: checks with their result, commits, blocked and
reopened packages, defects found by reading the diff, sessions, tokens and list prices per model. From
this it builds `~/.cfq/reports/index.html` for all repositories, and `data.json` for analysis, whenever a
plan is parked, started, stopped or finished. To compare with cfq, use the same kind of work in the same
repository, and count bugs reported later. One plan proves nothing. Planning
counts from the start of the session or the end of its previous plan, so plan in a fresh session for
exact numbers.
