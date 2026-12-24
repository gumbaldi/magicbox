---
name: cfq
description: Plan something and implement it in the same session after the user's go; without a wish, show the parked plans, the inbox and the settings; also audits a repository and shows the report. Use for "cfq", "plan and implement this", "show my queue", "audit this repository", "cfq report", "cfq settings", "cfq setup".
argument-hint: <what you want>
allowed-tools: Bash(${CLAUDE_PLUGIN_ROOT}/bin/cfq2 status:*), Bash(${CLAUDE_PLUGIN_ROOT}/bin/cfq2 settings:*), Bash(${CLAUDE_PLUGIN_ROOT}/bin/cfq2 set profile:*), Bash(${CLAUDE_PLUGIN_ROOT}/bin/cfq2 set contextLimit:*), Bash(${CLAUDE_PLUGIN_ROOT}/bin/cfq2 park:*), Bash(${CLAUDE_PLUGIN_ROOT}/bin/cfq2 start:*), Bash(${CLAUDE_PLUGIN_ROOT}/bin/cfq2 stop:*), Bash(${CLAUDE_PLUGIN_ROOT}/bin/cfq2 mark:*), Bash(${CLAUDE_PLUGIN_ROOT}/bin/cfq2 audited:*), Bash(${CLAUDE_PLUGIN_ROOT}/bin/cfq2 ack:*)
---

# Plan, then implement on the user's go

Answer in the user's language, for the reader `cfq2 status` names.

`<root>` is this plugin's folder, two levels above this file (in Claude Code:
`${CLAUDE_PLUGIN_ROOT}`). `cfq2` stands for `<root>/bin/cfq2`.

Run `cfq2 status` (`--all` for every repository).

**Without a wish:** show the plans and the inbox, and what `pfq`, `ifq` and `cfq` do in one line.
If an audit is due, offer it. Then end.

**For `settings` or `setup`,** or when the user wants to see or change a setting: read
`<root>/references/settings.md` and follow it. A change the user has named exactly needs only `cfq2 set`.

**If the queue is broken** (`UNREADABLE`, a lost state, a rewritten branch, a moved repository) or `status` names notes of cfq: run `cfq2
repair`, explain what it found, and run it with `--apply` once the user agrees.

**For an audit:** read `<root>/references/audit.md` and follow it.
**For the report:** run `python3 <root>/tools/report.py`. It prints the page; `data.json` next to it
holds the figures of all plans, for questions about them.

**With a wish:**

1. Read `<root>/references/plan.md` and follow it until the plan is parked.
2. Show the goal and the packages, then ask once: implement now, implement only the first packages,
   or leave it parked. If the budget says STOP, `contextLimit` is above zero and the context is more than
   half used, or `status` said `Expensive`, recommend leaving it parked and running `ifq` in a fresh
   session, on the first
   `orchestrator` model of the settings. Change no code before the answer.
3. On a go, read `<root>/references/run.md` and follow it.
4. At the end, run the audit if it is due and the budget allows it; otherwise say that it is due.
