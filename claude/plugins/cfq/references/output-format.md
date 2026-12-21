# Output Format

Shared status-line format for `pfq` and `ifq` sessions. Progress is reported as status lines, not
prose, one line per step, printed as soon as that step is done. Section headers print once, on
entering the section.

```
SECTION HEADER IN CAPS
<icon> <label padded to 16 chars><detail, one short clause>
```

Icons: `✅` done · `⚠️` warning/unavailable/degraded · `❌` failed · `➖` skipped/not applicable · `⏳` running, only
where a step ends the turn to wait for a background agent.
Rules: detail = what happened, not what happens next · a step that didn't run still gets its line
with `➖`/`⚠️` and the reason, except `Review` while `batchReview` is `off` (that step is not part of
the normal flow, so no line names it) · sub-information → indented `   └ ` line, never the detail column ·
headers/labels/status lines are always English, and so are values — including the `pfq` `RESULT` block's
label/value list (`none`, not `nichts`); only `AskUserQuestion` copy, the batch briefing,
interview prose and the messages named under **Plain Messages** follow the user's language · padding is plain space characters, never HTML entities
such as `&nbsp;`, which render as visible text rather than whitespace in a terminal · the `pfq`
result section is a label/value list under the same padding, not a table; `ifq` ends with the closing
banner, copied as returned · no commentary around the block.

## Rendered vs. composed lines

Some steps have a script (`cfq_ifq_preflight.py`, `cfq_pfq_preflight.py`, `cfq_finish.py`,
`cfq_phase.py`, `cfq_worker.py`, `cfq_planning.py`) that already resolved every fact its line needs; that script returns a
`statusLines` array, each entry `{"label", "icon", "detail", "sub", "text"}` — `text` already run
through `cfq_lib/text.py`'s `status_line`/`sub_line` (the single definition of the 16-character
padding). Printing one of these means printing its `text` verbatim, entry by entry, in array
order — no re-padding, no re-wording, no re-ordering, and never merging two entries into one. The
one exception is the text of a `Check Skipped` line, see **Plain Messages**.

Which lines this covers: `Model Gate`/`Plugin Boundaries`/`Commit Hook`/`Plan Style` (`cfq_ifq_preflight.py`),
`Model Gate`/`Inbox`/`Plugin Boundaries` (`cfq_pfq_preflight.py`), `Security` (`planning open`), `Closed`/`Lint`/`Release`/`Telemetry`/`Portal` (`planning close`), `Language`/`Maintenance`/
`Security Diff`/`Changelog`/`Checks`/`Telemetry` (`cfq_finish.py`), `Commit` (`cfq_phase.py commit`), `Check Skipped` (`cfq_worker.py`), `Skip`/`Unskip` (`cfq_phase.py`), `Skipped` (`cfq_finish.py`).

A clean run prints one summary line instead of several: `Closed` (`planning close`: lint clean,
batch released, telemetry recorded) and `Checks` (`cfq_finish.py`: language, security diff and
changelog all clean). A warning or an error on any of them brings back the single lines, each with
its own sub-lines. `Portal` always keeps its own line, because it carries the link.

`Model Gate` renders only the deterministic half — which list applies, or that
`allowAnyModel` skips the check entirely; the actual substring match against the running model
(only known to the session itself, from its own system prompt) stays skill-composed, unchanged.

Everything else still has no script behind it and stays composed by the model, following the
prose rules above: `Failed Attempt`, `Escalation`, `Size Gate`, `Language` on the `pfq` side,
`Phases`, `Self-Critique`, `Park`, `Phase Audit`, `Proof-Read`, the Start Gate's own
`Start Gate` line, the ifq code review's `Review` line and, for a lean batch, the orchestrator's
`Fill-In` and `Goal Check` lines.

## Plain Messages

Applies to `Implemented`, `Verification`, `Deviation`, `Observation`, `Check Skipped`, tester
findings, error summaries, questions to the user and the titles of parked entries. The reader is a
junior system administrator who has not read the phase plan. That is the level `admin` (the
default). For another `conversationLevel`, read `<plugin-root>/references/conversation-level.md`
once and use that level's reader and Terms line instead.

- Content: one or two short sentences saying what happened, what it means, and whether something has
  to be done (and what).
- Words: no cfq-internal words (trigger, verdict, ledger, handover, staged tree) and no unexplained
  abbreviations. Name a command, file or setting only when the reader needs it to act.
- Language: the session prints these messages in the user's language, translating where needed.
  `report.json`, queue entries and commit messages stay in `codeLanguage`. Labels stay English,
  commands and paths are never translated. Nothing is added or dropped in translation.
- A script-rendered `Check Skipped` line keeps its icon and label as returned; its detail and
  sub-line texts may be rephrased and translated.
- Raw command output, such as the `errors` of a red phase, is printed unmodified. A deviation
  starting `CLAUDE.md edit left out:` keeps its fixed form.

Example:

```
bad    ⚠️ Deviation       verification scope widened per File-Scope rule
good   ⚠️ Deviation       One more file was changed than planned (settings.json), because the new
                          option needs an entry there. Nothing to do.
```
