# Plan Lean: Goals and Acceptance Instead of Step Lists

Read in place of `phase-quality.md` and `phase-template.md` in pfq's **Language and Cut Phases**,
only when **Preflight**'s `planningPolicy.planStyle` is `lean`. A lean batch follows this file
through **Close and Report**.

## When

`planningPolicy.planStyle` is `lean`. The interview, **Queue Check**, **Closing Question**,
**Self-Critique of the Phase Cut**, **Security**, **Maintenance** and **Close and Report** run as in a
detailed batch. Only what a phase file holds, the batch context's goal check and the post-write checks
differ.

## Phase File

Each `NN-<slug>.md` is written in this form, with every heading in English:

```markdown
# <Phase title>

## Summary
<1-3 sentences: what the phase delivers>

## Size
<S | M | L>

## Goal
<1-3 sentences: what exists after the phase that does not exist before>

## Acceptance
- <start state> → <action> → <expected result>
- Failure case: <start state> → <action> → <the failure the check must detect>

## Risk
<the riskiest assumption, and the smallest check that settles it first>

## Out of Scope
- <what this phase does not touch>

## Dependencies
<earlier phases this one needs, or "None">
```

One acceptance bullet per observable behaviour, each with its `→` parts; exactly one bullet starts
with `Failure case:`. The phase file lists no steps, no file paths, no check commands and no `## Model`.

## Rules That Apply

From `<plugin-root>/references/phase-quality.md`: rule 5 (Size), rule 9 (Summary), rule 10 (facts are
verified while planning), rule 12 (no placeholders, an explicit Out of Scope) and rule 13 (every
acceptance names the failure its check must detect). The other rules concern steps and are not
applied.

The headings `## Context`, `## Affected Files`, `## Changes`, `## Verification` and `## Model` are
not written. The orchestrator writes them just before the phase starts
(`<plugin-root>/references/orchestrator.md`).

## Batch Context

`.batch-context.md` follows `<plugin-root>/references/batch-context.md` and carries a `## Goal Check`:
the commands that prove the batch goal on the finished state, each fenced and followed by an
`Expected:` line.

## Park

`bin/cfq park` gets `--plan-style lean`, which writes the batch's `.planStyle` marker. The rest of
**Park Mechanics** applies unchanged.

## No Post-Write Audit, No Proofreading

A lean batch makes no `bin/cfq batch audit` call and spawns no proofreading agent. Print `Phase Audit`
and `Proof-Read` each as `➖` with the detail `lean plan`.

## Handoff

The final report's `Handoff` line reads `/clear` → `/model <first planningPolicy.leanOrchestratorModels>`
→ `/ifq`.
