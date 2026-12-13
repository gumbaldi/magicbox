# Maintenance Run

Only read when pfq's **Maintenance** finds `DUE <n>`.

1. Run `"<plugin-root>/bin/cfq" lang "<repo-root>"` — always, no plugin dependency.
   Its `missing`, `stray`, and `unfiled` arrays become findings.
2. `ponytail:ponytail-audit` — only when `usePonytailAudit` is `true` **and** the skill is
   available. Missing → the run continues with the other tasks, no comment. The audit is a one-shot
   skill invocation and does not require ponytail's persistent mode. It is cfq's one one-shot
   ponytail use, gated by `usePonytailAudit`. Outside it, cfq expects ponytail dormant
   (`defaultMode: off`).
3. Slow checks — always, no plugin dependency. Run
   `"<plugin-root>/bin/cfq" report check-times "<repo-root>"`. An empty `outliers` list ends the
   task without a finding; nothing else is read, run or installed.
   - For each outlier (at most three, as returned) look in the repository for duration data that
     already exists: report files, a runner's duration listing in a CI summary, and the script that
     runs the command. Rank the slowest cases from it, group them by module or shared resource and
     read the three most promising causes in the source. Check repeated builds, process startup,
     fixed sleeps, large setup loops, resource collisions, flaky retries and redundant coverage, and
     tell a real timing requirement from avoidable setup.
   - Where no duration data exists, the finding says once that the command should print its slowest
     cases (for example through the runner's duration option) so the next run has them.
   - Never start a full suite, install tools, download logs or change settings during planning. A
     finding names the measured cost (median and latest value), the command, a confidence, a
     proposed fix, the behavior that must stay and how to verify it. It is checked against the open
     entries in `plan/` (`bin/cfq note list`) and left out when one covers it. Raw logs and long
     rankings stay out of the entry.
4. Findings from all tasks go into **one** combined list. Zero findings → no entry, move to step
   5. One or more → write **one** `plan/` entry via `"<plugin-root>/bin/cfq" note plan
   "<repo-root>" "maintenance-findings" - <<'EOF' … EOF` (body on stdin, never a temp file) — one
   line per finding, each with an explicit recommendation (`queue it` / `ignore`) and a one-line
   reason. No question, no batch parked here.
5. Then run `"<plugin-root>/bin/cfq" maintenance stamp "<repo-root>"` — even when
   nothing was found. The run happened either way.
