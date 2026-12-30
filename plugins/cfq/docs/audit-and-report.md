# Audit and report

## Audit

After every plan a reviewer without any history looks for defects, security gaps, needless complexity and
tests that prove nothing. The same questions for the whole repository come up every `auditEvery` commits:
`pfq` and `cfq` start the audit when it is due and the budget allows, `ifq` only implements plans and says
that one is due. Findings go into the inbox; you decide what becomes a plan. `$cfq:cfq audit` or `/cfq audit` starts one at any
time.

A change is done only when the documentation it touches is right again. New text is written so that a junior
administrator who does not know the project can follow it.

## Report

`~/.cfq/reports/index.html` shows all repositories in the browser. It is rebuilt whenever a plan is parked,
started, stopped or finished, and `/cfq` tells you where it is.

- **Overview:** what is in work, what comes next, what needs you, and what the last 30 days cost.
- **Plans:** search, filter and sort all plans of all repositories, or choose one repository.
- **A plan:** its packages with what was planned, what was done, every check, the changed files and the commit;
  its cost for planning, orchestrator, workers, searches and review; the plan itself, the history and the review.
- **Trends:** cost per plan or month, per model, planned size against real cost, and how well each worker
  model does: how often its first check is green, and how often a stronger one had to take over.

A warning, such as a blocked package, stays until you mark it as seen: the button copies a command for the
terminal. It comes back when the same thing happens again.

Every figure is recorded by the script or read from the session files of Claude Code and Codex, never from a
model's memory. Prices are list prices per token; with a subscription you do not pay them, but they show what
uses up your limit. Planning counts from the start of the session or the end of its previous plan, so plan in a
fresh session for exact numbers. `data.json` next to the page holds the same figures for your own analysis.
