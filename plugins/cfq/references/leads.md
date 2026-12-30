# Concurrent plan leads

Before launching or reusing a lead, verify continuous mode and `planLeads auto` with
`cfq settings --run`. On switching to session mode retire all leads immediately. The main session
takes over outstanding briefs and reviews. Never reuse an earlier round's lead assignments.

Use the leads suggested by `next` only when at least two of those plans can actually run together.
Check for shared resources first. If the host cannot keep agents available for follow-up, or the
extra coordination would crowd out the workers, use the normal single orchestrator. Say which
plans have leads and how many workers share the limit.

The main session alone starts agents, holds every plan lock, runs queue commands and writes Git
history. Keep one allocation from `next` across all plans. A plan lead coordinates its assigned
packages through the main session. It cannot grant itself more workers.

1. After starting the plans in separate working copies, give each listed plan one fresh lead.
   In Claude Code use `cfq:lead` with the exact `lead_plan_<NNN>` description. In Codex use
   `spawn_agent` with fresh context, that task name and instructions to follow
   `<root>/agents/lead.md`. Pick the preferred available orchestrator within project and cost
   approvals. Send the plan path, working copy, base commit, approved package IDs, worker folders,
   Models and Language lines and binding instructions. Reuse that lead for later rounds while eligible.
2. The lead handles reading, briefs, diff review and defect diagnosis in `run.md`. Collect its
   briefs, reconcile conflicts across plans, then dispatch workers yourself. Every active lead,
   worker, search and review occupies a slot while working. Run briefing, implementation and
   review in separate waves if needed. Respect both host capacity and the one live CFQ limit.
   Check budget again before launches. Idle leads get no independent work. If the host counts
   them against its limit, reserve capacity for workers or fall back to direct supervision.
3. Integrate and run checks one package at a time as in `run.md`. Return the staged tree ID,
   check results and worker report to its lead for review in the plan working copy. Route defects
   back to the same worker. Commit only a reviewed, unchanged tree. A missing lead, unclear
   verdict or changed tree requires a fresh full review by you or the lead.
4. Collect brief updates and resolve cross-plan issues centrally. Retire leads when ineligible,
   on stop or before independent final review. Recover agent assignments after compaction before
   starting anything else. If an assignment is uncertain, reconcile its worker and files first.
