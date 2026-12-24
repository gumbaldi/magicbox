# Settings

Three levels, the later one wins: the default, the user's own setting for all repositories (global), and
the one for this repository. `cfq2 settings` shows for each setting the value in force, the level it comes
from, and what each level holds. The table under Settings in `<root>/README.md` says what each one means.

Ask with your tool's question dialog, up to four questions at once. Every question says in one sentence what
the setting changes in daily work, names the value in force and its level, and recommends an answer.

## Menu

Show the settings in four groups, with value and level, in words the reader of `cfq2 status` understands:

- **Budget and models:** `profile`, `models`, `expensive`, `maxParallelWorkers`, `stopAt5hPct`, `stopAt7dPct`,
  `contextLimit`
- **Languages and readers:** `conversationLevel`, `language`, `docLanguages`, `translationFiles`
- **Rules and checks:** `projectRules`, `auditEvery`
- **Files and report:** `changelogFile`, `reportDir`, `editor`

For `contextLimit`, `0` turns off the context-based stop. The 5-hour and 7-day usage limits still apply.

Ask which group, then what to change in it, and for each change whether it holds for all repositories or only
for this one. Recommend this repository only for what differs from the user's other projects. Write it:

```bash
cfq2 set <key> <value>            # all repositories
cfq2 set <key> <value> --repo     # this repository
cfq2 set <key> default [--repo]   # remove it from that level
```

If a global change has no effect here because this repository has its own value, say so. Show what changed,
and offer the menu again until the user is done.

## Setup

For the first use, or when the user asks for it.

1. Run `cfq2 settings`. If `~/.claude/cfq/settings.json` of cfq exists, read it and offer its values as the
   recommended answers: `stopFiveHourPct` → `stopAt5hPct`, `stopSevenDayPct` → `stopAt7dPct`, `stopUsed` →
   `contextLimit`, `codeLanguage` → `language`, `maintenanceEvery` → `auditEvery`; `conversationLevel`,
   `docLanguages`, `changelogFile` and `editor` keep their names. Leave out `-1`. The report needs a folder of
   its own, never the `reportDir` of cfq.
2. Offer to take all recommended answers at once, or to go through them.
3. For all repositories: `profile`, `conversationLevel`, the two usage limits, `projectRules`, `reportDir`.
4. In a repository, whether something is different here: `profile`, `language`, `docLanguages`, `auditEvery`.
5. Write only what differs from the level below it, so that later defaults still reach the user. Write the
   `profile` in any case: it ends the question for it. Show the result with `cfq2 settings`.
