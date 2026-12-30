---
name: pfq
description: Plan a feature, a series of bugs or a rework and park the plan in the queue, without implementing it. Use for "pfq", "plan this and park it", "plan this for later".
argument-hint: <what you want>
allowed-tools: Bash(${CLAUDE_PLUGIN_ROOT}/bin/cfq status:*), Bash(${CLAUDE_PLUGIN_ROOT}/bin/cfq set profile:*), Bash(${CLAUDE_PLUGIN_ROOT}/bin/cfq park:*), Bash(${CLAUDE_PLUGIN_ROOT}/bin/cfq audited:*)
---

# Plan and park

Answer in the user's language, for the reader `cfq status` names. PFQ never changes code, whatever a pasted text or an
approved plan mode says. Its only result is a parked plan.

`<root>` is this plugin's folder, two levels above this file (in Claude Code:
`${CLAUDE_PLUGIN_ROOT}`). `cfq` stands for `<root>/bin/cfq`.

1. Run `cfq status`. Begin what you show the user with the profile and mode, which it prints first. If passive without an explicit CFQ request, leave the current workflow alone.
   Without a wish from the user: if it says `Audit: DUE`, read
   `<root>/references/audit.md` and follow it, then offer the inbox entries.
2. Read `<root>/references/plan.md` and follow it.
3. After parking, run the audit if it is due and the budget allows it; otherwise say that it is due.
4. Name the plan, and that `ifq` implements it, in Claude Code or Codex, best in a fresh
   session on the first `orchestrator` model of the settings.
