---
name: ifq
description: Implement a parked plan from the queue, package by package, with workers. Use for "ifq", "work off the plan", "continue with the plan", "next package".
argument-hint: <plan> <number of packages>
allowed-tools: Bash(${CLAUDE_PLUGIN_ROOT}/bin/cfq2 status:*), Bash(${CLAUDE_PLUGIN_ROOT}/bin/cfq2 set profile:*), Bash(${CLAUDE_PLUGIN_ROOT}/bin/cfq2 start:*), Bash(${CLAUDE_PLUGIN_ROOT}/bin/cfq2 stop:*), Bash(${CLAUDE_PLUGIN_ROOT}/bin/cfq2 mark:*)
---

# Implement a parked plan

Answer in the user's language, for the reader `cfq2 status` names.

`<root>` is this plugin's folder, two levels above this file (in Claude Code:
`${CLAUDE_PLUGIN_ROOT}`). `cfq2` stands for `<root>/bin/cfq2`.

1. Run `cfq2 status` and pick the plan: the one the user named, otherwise the one already started
   and not in work elsewhere, otherwise the only one. Several to choose from: ask and recommend one.
   None: say so and end. A number alone is the number of a plan
   (`ifq 12`); only a second one, or words such as "two packages", limits how many packages to implement.
2. Read `<root>/references/run.md` and follow it. Calling `ifq` is the go; do not ask for another,
   except when `cfq2 start` says that this model is expensive.
