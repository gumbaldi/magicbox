# ifq: Batch-Done and Closing Reports

## Batch-Done Report Fields

`bin/cfq finish` moves the batch into `impl/done/`, registers the repo, runs the
language/maintenance/security/changelog/telemetry sequence, syncs the portal, and releases the lock
unconditionally (a `trap`, so a mid-sequence failure can never leave the repo locked), and prints
one JSON object whose `statusLines` array already carries `Language`/`Security Diff`/`Changelog`
rendered from that same object's fields — print each entry as returned, in order;
`Security Diff` is entirely absent from the array on an older batch with no planning snapshot to diff
against, rather than printed empty. When language, security diff and changelog are all clean, the
three arrive as one `Checks` entry (for example `language clean · no new security findings ·
changelog updated`); a finding or an error on any of them keeps the entries single. `Maintenance`, `Telemetry` and `Skipped` (phases skipped and the
inbox entries written for them) are in the array only when there is something to know: maintenance
due, a failed step, skipped phases. `Lock` is never in it. Any `.errors` entry
(`"<step>: <message>"`) already arrives attached as a `sub` line under its matching entry above —
the sequence still completed, no separate error line to compose.

One addition the aggregator cannot make on its own: `Language`'s line covers only the structural
count (`.lang.issues`, `missing`/`stray`/`unfiled`); still judge `.lang.prose.sample` yourself for
prose, comments, identifiers and commit messages not in `codeLanguage` — any language, never
hardcode one to look for. `i18nExcludePatterns` keeps locale/translation resources out of the
sample by default; a line that lands anyway from an evident translation resource isn't a
`codeLanguage` violation. If that judgment finds something the structural count didn't, add one
more `   └ ` sub-line of your own to the printed `Language` line when a `Language` entry arrived — an
addition, never a reword of what the aggregator already rendered. When only `Checks` arrived, the addition is a `⚠️ Language`
line of its own, printed right after `Checks`, with the finding on a `   └ ` sub-line. No repair here either way. `finish` itself adds the structural
language findings and new security findings to the batch's follow-up entry (the `noted for
follow-up:` sub-line names it). What your own judgment found goes into the same entry, not into
`todo/`: `bin/cfq note followup "<repo-root>" --batch <batch-name> '<item>'` (**Batch Follow-Ups**
in `<plugin-root>/references/queue-entries.md`).

The object's `banner` is the end of the session (**Closing Reports** in
`implement-for-queue/SKILL.md`): the `COMPLETE` headline, the `Branch` line (the branch this batch's
commits are on, the branch it was cut from and the push state) and the `Report` line, the batch's own
route inside the report portal. The portal sync already ran as this same `finish` call's own side
effect (`cfq_lib/portal_hook.py`), so there is no separate render step; `htmlReport: false` leaves
the `Report` line out. No push or merge state is named beyond that `Branch` line, and preflight
values such as `remoteState` and `pushable` describe the start of the session, never the end. The
batch review's parked entry stays on the `Review` line's sub-line.
