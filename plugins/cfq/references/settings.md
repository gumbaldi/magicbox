# Settings

Only handle requests about CFQ settings here. In passive repositories, leave generic requests
about another workflow's settings or mode entirely to that workflow.

Three levels, the later one wins: the default, the user's own setting for all repositories (global), and
the one for this repository. `cfq settings` shows for each setting the value in force, the level it comes
from, and what each level holds. The table in `<root>/docs/settings.md` says what each one means.

## Run settings

For `mode` or questions about running work, read `cfq settings --run`. Show activation, mode,
scope, current worker ceiling versus configured maximum, context stop, usage limits, model profile
and session model. Show the available choices and where each value comes from. Explain any lower
ceiling. Only call workers active if you can see them. Distinguish the host's session model from
the preferred orchestrator. Never guess its reasoning effort. Mention `cfq settings` for all settings.
For a display request end here without a dialog, configuration change or plan start.

Apply explicit changes with `cfq set` as below, verify with `cfq settings --run` and report what
will apply next round. Ask only for missing values or scope. A repository setting persists for
that repository. Running workers finish. Keep the authorized plans and count unless the user
changes them. Mode changes do not switch the host model. Continue any authorized work after the update.

## Menu

For `settings` read `cfq settings` and `cfq settings --run`. Include the run options in the menu.
Ask with your tool's question dialog, up to four questions at once. Every question says in one sentence what
the setting changes in daily work, names the value in force and its level, and recommends an answer.

Show the settings in four groups, with value and level, in words the reader of `cfq status` understands:

- **Budget and models:** `activation`, `mode`, `parallelScope`, `planLeads`, `profile`, `models`, `expensive`, `maxParallelWorkers`, `stopAt5hPct`, `stopAt7dPct`,
  `contextLimit`
- **Languages and readers:** `conversationLevel`, `language`, `docLanguages`, `translationFiles`
- **Rules and checks:** `projectRules`, `auditEvery`
- **Files and report:** `changelogFile`, `reportDir`, `editor`

`activation` controls automatic involvement. Use `standard` for the usual cost guard, or
`passive` where another workflow leads. Prefer `--repo` for this choice. In passive repositories
only an explicit request for CFQ, IFQ or PFQ calls for action. A generic request to continue
work belongs to the existing workflow. Explicit runs keep their normal checks and cost limits.

`profile` says which models work, `mode` how far a run goes. They are independent. Recommend `session`
for one worker and a default context stop at 140000 tokens. For long autonomous queue runs use
`continuous`, default context stop off. The former names `budget` and `performance` still work. Recommend `parallelScope` = `packages` within one plan, `plans` across
plans (one package each), or `both`. Use a shared `maxParallelWorkers` of 1 for serial operation.
Session mode always forces `planLeads` off. On switching to it retire leads and take over their
work directly. Preserve the saved preference for continuous mode.
In continuous mode `planLeads` = `auto` suggests dedicated leads for two or more concurrent
plans with multiple open packages each. Active leads share the worker cap. Choose `off` to
keep coordination in the main session.
The first allowed orchestrator is preferred. For an agreed project model put it first in
`models.<tool>.orchestrator` at repository level. This leaves worker choices intact. The host
controls orchestrator reasoning effort. A cost approval covers the same session and repository
across plans while the exact model and cost policy remain the same.
An explicit `contextLimit` wins in either mode. Set it to `0` for automatic compaction without a
context stop. The 5-hour and 7-day usage limits still apply.

Ask which group, then what to change in it, and for each change whether it holds for all repositories or only
for this one. Recommend this repository only for what differs from the user's other projects. Write it:

```bash
cfq set <key> <value>            # all repositories
cfq set <key> <value> --repo     # this repository
cfq set <key> default [--repo]   # remove it from that level
```

If a global change has no effect here because this repository has its own value, say so. Show what changed,
and offer the menu again until the user is done.

## Setup

For the first use, or when the user asks for it.

1. Run `cfq settings`. If the legacy file `~/.claude/cfq/settings.json` exists, read it and offer its values as the
   recommended answers: `stopFiveHourPct` → `stopAt5hPct`, `stopSevenDayPct` → `stopAt7dPct`, `stopUsed` →
   `contextLimit`, `codeLanguage` → `language`, `maintenanceEvery` → `auditEvery`; `conversationLevel`,
   `docLanguages`, `changelogFile` and `editor` keep their names. Leave out `-1`. The report needs a folder of
   its own, never the legacy `reportDir`.
2. Offer to take all recommended answers at once, or to go through them.
3. For all repositories: `mode`, `profile`, `conversationLevel`, the two usage limits, `projectRules`, `reportDir`.
4. In a repository, whether something is different here: `profile`, `language`, `docLanguages`, `auditEvery`.
5. Write only what differs from the level below it, so that later defaults still reach the user. Write the
   `profile` in any case: it ends the question for it. Show the result with `cfq settings`.
