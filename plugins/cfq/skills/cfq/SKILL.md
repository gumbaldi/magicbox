---
name: cfq
description: Plan something and implement it in the same session after the user's go; without a wish, show the parked plans, the inbox and the settings; also audits a repository and shows the report. Use for "cfq", "plan and implement this", "show my queue", "audit this repository", "cfq report", "cfq settings", "cfq setup".
argument-hint: [mode | settings | what you want]
allowed-tools: Bash(${CLAUDE_PLUGIN_ROOT}/bin/cfq status:*), Bash(${CLAUDE_PLUGIN_ROOT}/bin/cfq next:*), Bash(${CLAUDE_PLUGIN_ROOT}/bin/cfq settings:*), Bash(${CLAUDE_PLUGIN_ROOT}/bin/cfq set profile:*), Bash(${CLAUDE_PLUGIN_ROOT}/bin/cfq set contextLimit:*), Bash(${CLAUDE_PLUGIN_ROOT}/bin/cfq park:*), Bash(${CLAUDE_PLUGIN_ROOT}/bin/cfq start:*), Bash(${CLAUDE_PLUGIN_ROOT}/bin/cfq stop:*), Bash(${CLAUDE_PLUGIN_ROOT}/bin/cfq mark:*), Bash(${CLAUDE_PLUGIN_ROOT}/bin/cfq audited:*), Bash(${CLAUDE_PLUGIN_ROOT}/bin/cfq ack:*)
---

# Plan, then implement on the user's go

Answer in the user's language, for the reader `cfq status` names.

`<root>` is this plugin's folder, two levels above this file (in Claude Code:
`${CLAUDE_PLUGIN_ROOT}`). `cfq` stands for `<root>/bin/cfq`.

For `mode`, `settings`, `setup` or a settings request follow `<root>/references/settings.md` only.
Otherwise run `cfq status` (`--all` for every repository).
If passive without an explicit CFQ request, leave the current workflow alone. Skip setup,
planning, audit offers and reminders.

**Always:** begin what you show the user with the profile and mode, which `cfq` prints first.

**Without a wish:** add activation, effective worker limit and context stop.
Mention `/cfq mode` or `$cfq:cfq mode` for options. Show plans (with planned model and effort), inbox and what `pfq`, `ifq` and `cfq` do in one line.
If an audit is due, offer it. Then end.

**If the queue is broken** (`UNREADABLE`, a lost state, a rewritten branch, a moved repository) or `status` names legacy notes: run `cfq
repair`, explain what it found, and run it with `--apply` once the user agrees.

**For an audit:** read `<root>/references/audit.md` and follow it.
**For the report:** run `python3 <root>/tools/report.py`. It prints the page; `data.json` next to it
holds the figures of all plans, for questions about them.

**With a wish:**

1. Read `<root>/references/plan.md` and follow it until the plan is parked.
2. Show the goal and all packages with planned worker model and effort, then ask once: implement now, implement only the first packages,
   or leave it parked. If the budget says STOP, `contextLimit` is above zero and the context is more than
   half used, or `status` said `Expensive` without prior user or project approval, recommend leaving it parked and running `ifq` in a fresh
   session, on the first
   `orchestrator` model of the settings. Change no code before the answer.
3. On a go, read `<root>/references/run.md` and follow it.
4. At the end, run the audit if it is due and the budget allows it; otherwise say that it is due.
