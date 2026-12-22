# cfq2

Plan with goals, park the plan, and let an orchestrator hand the packages to cheaper workers. Claude Code and
Codex share one queue: plan in one, implement in the other, or work on two plans at the same time.

| Claude Code | Codex | What it does |
|---|---|---|
| `/pfq <wish>` | `$pfq <wish>` | Interviews you, quick or as a thorough grilling, cuts the wish into packages, has the plan checked, parks it. Never changes code. |
| `/ifq [plan] [number]` | `$ifq [plan] [number]` | Implements a parked plan, or only its next packages. |
| `/cfq <wish>` | `$cfq <wish>` | Plans, parks, asks for your go, then implements. |
| `/cfq` | `$cfq` | Shows the plans, the inbox and the settings. Also runs an audit or shows the report. |

Before planning, cfq2 asks how deep the interview should go. Grilling goes through every open decision,
round by round with a recommendation for each, until nothing is assumed. Before anything is written, it
shows you each decision it made on its own. A second agent that does not know the conversation then
reads the plan for gaps.

A plan holds the goal, your decisions, what the code reading showed, a final check, and packages with
acceptance criteria. Steps are worked out against the current code when a package starts, so a parked
plan does not go stale. For each package the orchestrator briefs a
worker, has the checks run, reads the diff itself and commits. Changes of a few lines it makes itself. A reviewer without any history looks at the whole result at the end.
After every package the work is committed and pushed, so you can stop at any point.

The tool guarantees only what a model cannot:

- Only content that passed its checks in exactly this form is committed.
- One session at a time works on a plan or in a folder, across both tools.
- No new package starts when the context or a usage limit runs out.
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
- A model above the profile gets a package only with your consent, for example after two failed attempts.
  The report shows what each role cost.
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
| `auditEvery` | `50` | Commits after which an audit of the repository is due; `0` switches it off |
| `reportDir` | `~/.cfq/reports` | Folder of the report, only in the global file; for example one that Windows can open |

Usage limits come from the session file in Codex. In Claude Code they come from
`~/.claude/.ctx/<session>.json`, a copy of the status line's input; without it they are unknown, which
never stops a plan but keeps workers one after the other.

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
