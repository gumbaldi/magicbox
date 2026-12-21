# Planning

The plan has to survive weeks in the queue and a session that knows nothing of this one. Record what
is expensive to find again; leave out what the implementing session reads from the code anyway.

## Understand

- Read the code before proposing anything, and find the root cause before a fix. Leave broad
  searches to cheap search agents; read what needs judgement yourself.
- Verify what the user states about the code. If it is wrong, or a better way exists, object once
  with the reason and an alternative. Then the user's decision stands.
- Ask only what changes the result: product decisions, scope, things that are hard to undo. Look up
  facts yourself, decide the rest yourself and record it.
- When decisions depend on each other, or the user wants to be grilled, interview them with the skill
  `mattpocock-skills:grilling`. Without it: ask in rounds, each with all questions whose prerequisites
  are settled, and let the answers open the next round, until nothing that matters is open.
- Recommend an answer for every question. Put the background into the question itself: the user may see
  only the dialog.

## Cut

- Start from the final check that proves the whole goal, and cut backwards from it. Each package is
  one coherent step that can be checked and committed on its own, tests and documentation included.
- Put the riskiest assumption first, with the smallest check that settles it.
- Split a package with several independent goals or very different risks. Merge packages that only
  make sense together. Drop one that does not serve the goal.
- A risky change of behaviour gets a way back and a way to compare, planned in from the start.

## Write

Write the draft to a temporary file, in this form. Headings and field names stay English; the text
follows the setting `language`.

````markdown
# <Title>

## Goal
<What is observably true at the end, and for whom. What is explicitly not part of it.>

## Decisions
- <decision> — <reason; the rejected alternative when someone might reopen it>

## Findings
- <what the code reading showed and would be costly to find again, with `path` and symbol name>

## Final Check
```bash
<one command per block that proves the goal on the finished state>
```
Manual: <what only a person can judge>

## Packages

### 01 <Title> (S)
Goal: <what exists afterwards that does not exist before>
Acceptance:
- <starting state> → <action> → <expected result>
- Failure case: <starting state> → <action> → <what must happen instead of the likely mistake>
Keep: <behaviour or contract that must not change>
Risk: <the assumption most likely to be wrong, and how to test it cheaply>

### 02 <Title> (M)
Needs: 01
...
````

The title ends with the size, S, M or L, so that the user can fit packages to a budget. `Needs` names
only what a package really builds on: packages without it may run in parallel. Leave out `Needs`,
`Keep`, `Risk`, `Findings` and `Manual` when empty. Name symbols, not line numbers. No step lists and
no list of files to change: they are worked out against the current code when the package starts.

Before parking, read the draft as the session that will implement it: could it decide for every
package whether it is done? Which decision would it have to ask about again? Fix that.

## Park

Show the user the goal, the decisions you made on your own and the packages, and ask whether anything
is missing. Then:

```bash
cfq2 park <draft-file> [--name <short-name>] [--high]
```

`--high` only when the user wants it first. Later corrections go straight into the parked `plan.md`.
Delete inbox entries the plan covers. Findings outside its scope go into the inbox file as one line
each: `- <date> <finding, with path>`.
