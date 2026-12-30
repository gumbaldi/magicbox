# cfq

cfq ("code for queue") plans a change together with you and then lets cheaper AI models implement it.
It is a plugin for Claude Code and for Codex. Both share one queue of plans: plan in one tool, implement in
the other.

## Why this exists

Strong AI models are expensive, and a small monthly budget is used up quickly. Cheap models write good code when
someone has decided beforehand what is to be built and how to tell that it is done. So cfq separates the two:

- **Plan while you are there.** It asks you what the code cannot answer, and saves the result as a plan.
- **Implement when there is budget.** Today, next week, or only the next step of the plan.
- **Do not forget the rest.** Tests, security, documentation and needless complexity are checked every time.

## Install

You need Git, Bash and Python 3.8 or newer, on Linux or macOS. On Windows, use WSL (Linux inside Windows).

Claude Code, in a terminal:

```bash
claude plugin marketplace add gumbaldi/magicbox
claude plugin install cfq@magicbox
```

Codex, in a terminal:

```bash
codex plugin marketplace add gumbaldi/magicbox
codex plugin add cfq@magicbox
```

Then start a new session. In Codex, also approve the plugin's hooks once with `/hooks`, and
[give the sandbox access to the queue](docs/settings.md#codex-sandbox).

In Claude Code, cfq can only stop at your usage limit after one more step:
[show cfq your usage limits](docs/settings.md#usage-limits-in-claude-code).

## Your first plan

Open a session in the Git repository you want to change.

1. **Plan.** Type `/pfq Users should be able to delete their own notes`. The first time, cfq asks which models it
   may use; `budget` is a good start. Then it asks questions about your wish and saves the plan.
2. **Implement.** Type `/ifq`, best in a new session. cfq works through the plan and commits each tested step on
   a branch of its own.
3. **Take over.** cfq tells you what works now and what you should check by hand. Merging is up to you.

In Codex the commands start with `$cfq:`, for example `$cfq:pfq`.

## Commands

| Claude Code | Codex | What it does |
|---|---|---|
| `/pfq <wish>` | `$cfq:pfq <wish>` | Plans and saves the plan. Never changes code. |
| `/ifq` | `$cfq:ifq` | Implements a saved plan. `/ifq 12` takes plan 12, `/ifq 12 2` only its next two steps. |
| `/cfq <wish>` | `$cfq:cfq <wish>` | Does both: plans, asks for your go, implements. |
| `/cfq` | `$cfq:cfq` | Shows the plans, the findings noted for later, and the settings. |
| `/cfq settings` | `$cfq:cfq settings` | Shows, explains and changes the settings. |
| `/cfq audit` | `$cfq:cfq audit` | Checks the whole repository for security, complexity, tests and documentation. |
| `/cfq report` | `$cfq:cfq report` | Builds a page for the browser with all plans and what they cost. |

## The settings that matter first

Type `/cfq setup` once to go through them, or tell cfq in your own words what to change. The rest can wait; see
[all settings](docs/settings.md).

| Setting | Question it answers | Choices |
|---|---|---|
| `profile` | **Which models** work? | `budget`: cheap ones. `quality`: strong ones for planning, hard steps and review |
| `mode` | **How far** does one run go? | `session` or `continuous`, see below |
| `conversationLevel` | Who are questions and messages written for? | `expert`, `developer`, `admin` (default) or `eli5` (no technical background) |
| `language` | Which language do code, comments, documentation and commits use? | `en` (default) or another one |
| `stopAt5hPct`, `stopAt7dPct` | At how much of your usage limit does cfq stop? | Percent, by default `85` and `95` |

Whenever you call cfq, it shows the profile and the mode in force, and also with each of your messages while it
works on a plan.

### Profile: which models work

The first name is the model in Claude Code, the second the one in Codex.

| | `budget` | `quality` |
|---|---|---|
| Leads: plans, instructs the workers, reads every change | Sonnet / Sol | Opus / Astra |
| Searches | Haiku / Luna | Haiku / Luna |
| Routine packages | Haiku / Luna | Sonnet / Terra |
| Several components | Sonnet / Terra | Sonnet / Sol |
| Hard packages | Sonnet / Sol | Opus / Astra |
| Review of the plan and of the result | Sonnet / Sol | Opus / Astra |

The table is a starting point: the leading session picks a model for each step by its difficulty. The checks, the
commits and the review are the same in both profiles.

### Mode: how far a run goes

| | `session` (default) | `continuous` |
|---|---|---|
| When the context is full (what the model can keep in mind) | Stops at 140,000 tokens. You go on in a new session | Goes on; the tool summarizes the context |
| Workers | One at a time | Several at once where they do not get in each other's way |
| Plans | One | One, or all that are ready with `/ifq resume` |
| Usage limits | Stop the run | Stop the run |

Profile and mode are independent. `budget` with `continuous`, for example, gets many simple steps done quickly on
cheap models. More about it: [continuous mode](docs/continuous-mode.md).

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

1. **Interview.** You choose how deep it goes: a few questions, or a *grilling* through every open decision. Before
   it writes the plan, cfq shows you every decision it made on its own.
2. **Plan.** It holds the goal, your decisions and *packages*: steps that can be tested and committed on their
   own. It says what must be true at the end, not which lines to edit, so it does not go stale.
3. **Implementation.** The session you started is the *orchestrator*. For each package it instructs a *worker*, a
   second agent on the cheapest model that can do it. It has the tests run, reads the whole change and commits it.
4. **Final review.** An agent that knows nothing of the work looks at the complete result.

A model can forget or misjudge things. A script therefore guarantees these points:

- cfq commits only content that passed its checks in exactly this form, or names the reason why no command can
  check it.
- One session at a time works on a plan or in a folder, across both tools.
- A plan that builds on another one cannot start before that one is finished.
- No new package starts at a usage limit, as far as the tool tells cfq the limits.
- Audits are not forgotten, and the report shows what happened, not what a model remembers.

## More documentation

- [Settings](docs/settings.md): every setting, usage limits, the Codex sandbox, `cfq` in the terminal
- [Continuous mode](docs/continuous-mode.md): several workers and plans at once
- [The queue](docs/queue.md): numbers and order of plans, notes for later, changelog, repair, updates
- [Audit and report](docs/audit-and-report.md): what is checked, what the report shows
