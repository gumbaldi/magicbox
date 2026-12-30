---
name: ifq
description: Implement a parked CFQ plan with workers. Use for "ifq" or continuing a CFQ plan.
argument-hint: [mode | resume | plan] [package count]
allowed-tools: Bash(${CLAUDE_PLUGIN_ROOT}/bin/cfq status:*), Bash(${CLAUDE_PLUGIN_ROOT}/bin/cfq settings:*), Bash(${CLAUDE_PLUGIN_ROOT}/bin/cfq next:*), Bash(${CLAUDE_PLUGIN_ROOT}/bin/cfq set profile:*), Bash(${CLAUDE_PLUGIN_ROOT}/bin/cfq start:*), Bash(${CLAUDE_PLUGIN_ROOT}/bin/cfq stop:*), Bash(${CLAUDE_PLUGIN_ROOT}/bin/cfq mark:*)
---

# Implement a parked plan

Answer in the user's language, for the reader `cfq status` names.

`<root>` is this plugin's folder, two levels above this file (in Claude Code:
`${CLAUDE_PLUGIN_ROOT}`). `cfq` stands for `<root>/bin/cfq`.

For settings or `mode` use `<root>/references/settings.md` only.

1. Run `cfq status`. If passive without an explicit CFQ request, leave the current workflow alone.
   A number names a plan and limits work to it. A second
   number or "two packages" limits the total packages. In performance mode, `resume` or an explicit
   queue request takes ready plans in order. Otherwise take the started plan free here, or the only
   plan. If ambiguous, ask and recommend one. No plans: say so and end.
2. Follow `<root>/references/run.md`. This is the go. Ask about cost only if `start` needs
   orchestrator consent and neither the user nor project rules already approve that model.
