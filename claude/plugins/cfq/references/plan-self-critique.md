# Plan Self-Critique: Does the Cut Still Earn Its Place

**Closing Question** asks the **user** what is still open. **Language and Cut Phases** proposes the
phase cut — nothing then asks the **planner** whether the phases it just cut actually serve the
batch goal.

The specific failure mode this catches: a phase enters the batch because the user picked it from an
option list the planner itself wrote, and the planner then treats the answer as settled. A step that only asks the user to review the plan cannot catch that — the user is reviewing
a proposal built from their own earlier answer. This is the mirror image of
`interaction-policy.md`'s **Active Interview Duty**, which covers decisions the *planner* made
autonomously; this file covers decisions the *user* made from the planner's own option lists.

This file governs whether a phase should **exist**. `phase-quality.md` governs what a phase's
**text** must contain once it does. Keep the two separate.

## Contents

- Scope
- The Three Categories
- The Citation Requirement
- The Batch Line
- On a Fail
- Recording
- Rendered Example
- The Post-Write Audit
- Resuming an Interrupted Audit

## Scope

Read once, in Group B of **Language and Cut Phases**, and applied unconditionally at
**Self-Critique of the Phase Cut**, every session, regardless of phase count or interview depth. A
two-phase batch still gets two short verdicts — this step is never skipped as "too small to
bother".

## The Three Categories

Judge every open phase against all three:

1. **Purposeful, no over-engineering** — the phase does the smallest thing that achieves its part
   of the goal. This subsumes token efficiency of the planned change: rather than a free-standing
   verdict (which would get answered "yes" every time), point at `phase-quality.md` rules 3
   (debugging stays out of the main context), 4 (smoke tests are bundled, not serialized) and 5
   (size reflects verify-the-reuse work) — three specific rules can actually be checked.
2. **Fits the existing environment** — no logic errors, no hand-off problems between phases, no
   dead code left behind, no feature cut off half-finished by a later phase. At this step the
   category judges the *proposed cut* — phase boundaries, ordering, hand-off points as described in
   the proposal — because no phase file exists on disk yet; the check against the written text is
   the post-write audit's job.
3. **Serves the batch goal** — the phase advances the goal named in `.batch-context.md`'s `##
   Goal`. This is the category that catches the option-list failure above: a phase that is in the
   batch only because it was picked from a list the planner wrote fails here.

## The Citation Requirement

The central rule, not a footnote: every verdict — pass or fail — names something concrete. A file
path, another phase's number, a quoted line from the phase file, a specific `phase-quality.md`
rule. A verdict that cannot cite anything **counts as a fail**. This, not the category count, is
what stops the step degenerating into a rubber stamp.

## The Batch Line

After the per-phase verdicts, one judgement on the cut as a whole: do the phases compose, is the
order right, does any phase depend on something a later phase produces. Categories 2 and 3 above
are statements about individual phases that per-phase judging alone cannot make about the whole.

## On a Fail

A failing category is **corrected, not asked about**. Re-cutting, merging, reordering, and
narrowing a phase to remove duplication are corrections the planner makes on its own and reports.

Exactly two things still trigger one `AskUserQuestion`, framed per
`<plugin-root>/references/interaction-policy.md`'s **Decision Question Context**: **dropping a
phase entirely**, and **removing a capability the user asked for by name during the interview**.
Both change *what* the batch delivers; everything else only changes *how* it is split, which is
the planner's call.

Several question-worthy findings go into one call, one question each, within **Dialog Size**'s budget (`interaction-policy.md`).

Every correction made without asking is named in the **Self-Critique of the Phase Cut** status line — what was changed and
why — so a silent fix is still a visible fix. A correction that cannot be stated in one clause is a
sign the finding is a drop in disguise and belongs in the question instead.

A question whose only sensible answer is "yes, fix it" is not a decision, it is a confirmation
prompt, and it costs the user a turn for nothing.

## Recording

A phase dropped at this step goes into `.batch-context.md`'s `## Non-Goals` with its reason, so a
later `/ifq` resume — which reads that file — cannot quietly resurrect it.

## Rendered Example

```
Self-Critique
  01 audit-log-schema      pass — cites phase 02's read path
  02 audit-log-writer      pass — cites the batch goal directly
  03 audit-log-dashboard   fail (serves the batch goal) — this batch's goal is "make writes
                           auditable", not "visualize them"; 03 was picked from Language and Cut
                           Phases' option list, not derived from the goal
  04 audit-log-alerting    fixed (fits the existing environment) — depended on 02's writer being
                           in place; reordered after it, no capability changed — reported, not
                           asked
  batch                    03 aside, 01→02→04 compose cleanly, no ordering issue left
```

→ one question: "Phase 03 (audit-log dashboard) does not serve this batch's goal "make writes
auditable": it was picked from an option list, not derived from the goal. Drop it, narrow it to
just the audit-log table view, or leave it as is?"

## The Post-Write Audit

This section's verdicts above judge the *proposed cut* — phase boundaries, ordering, hand-off
points as described before any file exists on disk. Once **Park** has written every phase
file and `.batch-context.md`, the written text can drift from that proposal in ways the cut review
never sees: a phase whose `Verification` depends on a file only a later phase creates, a
`Dependencies` section pointing forward or at nothing. This section is that check against reality.

- **When.** After **Park** has written every phase file and `.batch-context.md`, before
  `bin/cfq planning close`. Runs for every detailed batch, including a single-phase batch; a lean batch skips it per
  `<plugin-root>/references/plan-lean.md`, and the Self-Critique of the Phase Cut stays unconditional. A one-phase batch
  still gets its `Dependencies` and `Verification` checked against reality. The audit is a barrier
  and runs as an ordered procedure:
  1. `bin/cfq batch audit "<batch-dir>" start`.
  2. Spawn the Explore agent (**Who** and **What the agent is given** below). When
     `planningPolicy.planProofRead` is true and at least one phase is below the default worker,
     spawn the proof-reader (**Proof-reading** below) in the same response.
  3. Print `⏳ Phase Audit     running · waiting for the audit and proof-reading agents`
     (`waiting for the audit agent` when no proof-reader runs) and end the turn with that line as
     the last output. While an agent runs there is no lint, no maintenance, no release, no final
     report and no question; this is the one place a planning session ends its turn without a
     question. The wait applies whether or not `auditBarrier` is on — the setting only removes the
     script-level refusal in `batch ready`.
  4. When the result of every spawned agent has arrived: apply the fixes for the findings of both
     (**How findings are handled**), run `bin/cfq batch audit "<batch-dir>" done --findings <n> --applied <m> --proofread <ran|off|no-cheaper-phase>`,
     where `<n>` counts the entries of both lists, `<m>` counts the findings that led to an edit of a
     plan file and the `--proofread` value is the state the `Proof-Read` line reports (`ran` for ✅
     and ⚠️, `off`, `no-cheaper-phase`), print the `Phase Audit` line and then the
     `Proof-Read` line, and continue with **Maintenance** and then `bin/cfq planning close`, which
     runs the lint.
- **Who.** One Explore subagent on `planningPolicy.planExploreModelComplex` with effort
  `planningPolicy.exploreEffortComplex` (both from **Start Block**'s preflight result — no new
  `bin/cfq settings get` call), per `<plugin-root>/references/explore-escalation.md`'s
  judge/locate rule. The planner does not perform the audit itself: it wrote the files, and the
  failure mode this step exists for is the author reading their own intent instead of the text.
- **What the agent is given.** The absolute batch directory path and the batch goal from
  `.batch-context.md`'s `## Goal`. Nothing else — it reads the files itself, unprimed.
- **What the agent checks**, as four named questions:
  1. Does any phase's `## Verification` depend on a file, command, or behaviour that only a
     later-numbered phase creates?
  2. Does any phase's `## Dependencies` section name a phase that comes after it, or a phase that
     does not exist in the batch?
  3. Does any phase's `## Changes` assume a state that no earlier phase establishes and that the
     repo does not already have?
  4. Do two phases specify conflicting edits to the same file — the second silently undoing or
     contradicting the first?
- **What the agent returns.** A finding list, each entry naming the phase number, the question it
  fails, and the quoted line that fails it. No prose report, no recommendation, no file edits — the
  agent is read-only. An empty list is the normal outcome and is returned as such, not padded.
- **Proof-reading.** A second agent reads each phase planned for a model below the default worker
  as its implementer would. It runs only when `planningPolicy.planProofRead` is true. Below the
  default worker means:
  - with `planningPolicy.workerModels[0]` not `haiku`: every phase whose `## Model` first line is
    `haiku`;
  - with `workerModels[0] == "haiku"`: every phase without a `## Model` section, plus every phase
    whose section names `haiku`.

  Spawn it as `cfq:cfq-plan-proofreader` with model `planningPolicy.planExploreModel` and effort
  `planningPolicy.exploreEffortComplex`. Give it the batch directory, the absolute paths of those
  phase files, and the `.dependsOn` names. It returns a JSON array of findings, `[]` when there is
  none.
- **The `Proof-Read` line.** Printed after the `Phase Audit` line, as one of:
  - `✅` `<n> phases · no findings`;
  - `⚠️` with each correction on a `   └ ` sub-line;
  - `➖` `off` (`planProofRead` is false) or `➖` `no cheaper-model phase`.
- **How findings are handled.** The same fix-first rule as above, in `## On a Fail`: the planner
  corrects the phase files and names each correction in the status line; all corrections of one
  audit result go out in one response (several `Edit` calls on one file are applied in the order
  sent). Only a correction that
  would drop a phase or remove a capability the user named in the interview goes to one
  `AskUserQuestion`.
- **Renumbering after a correction.** A correction that reorders phases renames the files so the
  numbering stays gapless and ascending, and updates every `## Dependencies` reference to a renamed
  phase. This happens before `bin/cfq planning close`.

## Resuming an Interrupted Audit

`queue.awaitingAudit` is non-empty and `/pfq` got no arguments: print one line naming the batch,
resume its audit per **The Post-Write Audit** (start, agent, wait, done), then continue at
**Maintenance**. No question.
