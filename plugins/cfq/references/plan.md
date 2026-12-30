# Planning

The plan has to survive weeks in the queue and a session that knows nothing of this one. Record what
is expensive to find again; leave out what the implementing session reads from the code anyway.

## Understand

- Read the code before proposing anything, and find the root cause before a fix. Give a search across
  many files to an agent on the `search` model of the settings (Claude Code: `Agent`, type `Explore`,
  with `model`; Codex: `spawn_agent`): it returns places, not opinions. Read what needs judgement yourself.
- Verify what the user states about the code, the tools or the outside world. Open the interview with
  what did not hold, and the evidence.
- If the wish looks like a bad idea or a better way exists, object once with the reason and an
  alternative. Then the user's decision stands; record the overruled concern under Decisions.
- If `status` names project rules, read their entry page and index, and then only the chapters that apply
  to this change. If the repository pins a version of them, use that one. What the repository says itself,
  in `CLAUDE.md`, `AGENTS.md` or a conformance file, wins. Put what the rules demand of this change into
  the plan under Rules, so that nobody has to read them again to implement it. Deviating from a rule
  that is a must is the user's decision.
- If a parked plan touches the same area, say so and settle with the user which one comes first. The later
  one gets the line `After:`, and nobody can start it before the other is finished.

- Ask for known vulnerabilities in dependencies, with the audit of the ecosystem (such as `npm audit
  --audit-level=high`) and, on GitHub,

  ```bash
  gh api 'repos/{owner}/{repo}/dependabot/alerts?state=open&severity=critical,high&per_page=100' --jq '.[] | select(.security_vulnerability.first_patched_version) | "\(.security_advisory.severity) \(.dependency.package.name) \(.security_vulnerability.first_patched_version.identifier) \(.security_advisory.summary)"'
  ```
  Only critical and high ones that have a fix count, and only those no plan and no inbox entry holds yet:
  tell the user, and settle whether they go into this plan or into the inbox. If a source is missing or
  switched off, go on without it.
- Before you plan or offer an inbox entry, check that it still holds. Delete it when it is done or no longer
  true, and tell the user which ones.

## Interview

Once you know the area, ask how deep to go, unless the user has said so already. Recommend one, with
the reason in this case:

- **Quick:** a handful of questions. Fits a manageable change with one obvious reading.
- **Grilling:** round by round through every open decision until nothing is assumed. Fits reworks, new
  features, and everything where a wrong assumption is expensive. Read `<root>/references/grilling.md`
  and follow it.

For both: ask what changes the result, such as product decisions, scope, and things that are hard to
undo. Look up facts yourself. Recommend an answer for every question, and put the background into the
question itself: the user may see only the dialog.

**Closing question, always, before you write the plan.** List for yourself every decision you made
alone where another reasonable reading would lead to a different result. Put each to the user as its
own question: what you decided, why, and what the alternative would change. The last question outlines
the plan in a few lines and asks what is missing or misunderstood. "Anything else?" alone does not
replace the list. Ask again until nothing comes.

## Cut

- Start from the final check that proves the whole goal, and cut backwards from it. Each package is
  one coherent step that can be checked and committed on its own, tests and documentation included.
- Find the documentation that the change makes wrong or that a user of it will miss: README, setup,
  configuration, examples, diagrams, and the translations named in the line `Language`. It belongs into the
  acceptance of the package that changes the behaviour, not into a package at the end.
- Put the riskiest assumption first, with the smallest check that settles it.
- Test each proposed dependency. Identify the result the next package consumes. If there is none,
  omit the edge. Separate a small shared contract from independent consumers when each can be
  checked alone. Leave shared files and test infrastructure to the orchestrator to serialize.
- Split a package with several independent goals or very different risks. Merge packages that only
  make sense together.
- Name for each package what in the goal it serves. One that is only there because the user picked it
  from a list you wrote does not serve the goal by that alone. Ask before you drop a package or
  something the user wanted by name; every other correction of the cut is yours, and you mention it.
- A risky change of behaviour gets a way back and a way to compare, planned in from the start.

## Write

Write the draft to a temporary file, in this form. Headings and field names stay English; the text
follows the setting `language`, and the goal is written for the reader `status` names.

````markdown
# <Title>
After: <id of the plan that has to be finished first>

## Goal
<What is observably true at the end, and for whom. What is explicitly not part of it.>

## Decisions
- <decision> — <reason; the rejected alternative when someone might reopen it>

## Findings
- <what the code reading showed and would be costly to find again, with `path` and symbol name>

## Rules
- <rule ID>: <what it demands of this change>

## Final Check
```bash
<one command per block that proves the goal on the finished state>
```
Manual: <what only a person can judge>

## Packages

### 01 <Title> (S)
Worker: routine
Goal: <what exists afterwards that does not exist before>
Acceptance:
- <starting state> → <action> → <expected result>
- Failure case: <starting state> → <action> → <what must happen instead of the likely mistake>
Keep: <behaviour or contract that must not change>
Risk: <the assumption most likely to be wrong, and how to test it cheaply>

### 02 <Title> (M)
Needs: 01
Worker: integration high
...
````

Use a portable `Worker` hint for each planned worker. Choose `routine` for known work with a direct
test, `integration` for interfaces or state and `complex` for coupled invariants or an unclear cause.
Optionally append `low`, `medium` or `high` for reasoning effort. Keep model names in settings.
Show the resolved model and effort from `park` in package lists, labelled as planned for this tool.

The title ends with the size, S, M or L, so that the user can fit packages to a budget. `Needs` names
only what a package really builds on: packages without it may run in parallel. Leave out `Needs`,
`After`, `Keep`, `Risk`, `Findings`, `Rules` and `Manual` when empty. Name symbols, not line numbers. No step lists and
no list of files to change: they are worked out against the current code when the package starts.

State as a finding only what you checked while planning. What you could not check is a `Risk`.

## Check

You read your own intent into the draft, so someone else reads it. With more than one package, start
one reviewer (Claude Code: `Agent`, type `cfq:reviewer`, with the reviewer model from the settings;
Codex: `spawn_agent` with fresh context, told to read `<root>/agents/reviewer.md`). Give it the draft
file and the repository, and nothing about the interview. Check a single package yourself with the
questions under "A draft plan" in that file. Fix what holds up, and tell the user what you corrected.

## Park

```bash
cfq park <draft-file> [--name <short-name>] [--high]
```

The plan gets the next number, and `cfq` accepts it as a name everywhere. `--high` only when the user
wants it first. Later corrections go straight into the parked `plan.md`.
Delete inbox entries the plan covers. Findings outside its scope go into the inbox file, one line
each, in the form `status` shows.
