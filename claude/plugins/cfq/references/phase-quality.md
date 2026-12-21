# Phase Quality: Test-First, Risk Flags, Bundled Verification

A lean batch reads `<plugin-root>/references/plan-lean.md` instead of this file; that reference names
the rules of this file that apply to it. For a detailed batch this file is read unconditionally in
**Language and Cut Phases**, before any phase's Changes and Verification
text is written — not only for a phase that moves, extracts, or reuses existing logic verbatim, or
introduces non-trivial logic of its own (a branch, a loop, a parser, a multi-step resolution chain,
an adapter). Rules 1-4 name their own trigger condition inline, so a phase outside that condition
simply has nothing to apply for that rule; rule 5 steers the phase's `Size` letter; rules 6, 7, 9, 10
and 12 apply to every phase without exception; rule 8 is optional; rule 11 applies to cheaper-worker
phases; rule 13 applies to every phase that adds or changes a test; rule 14 applies to every phase
whose Verification filters a test tool's output. This file governs what a phase's text must contain once it exists;
`<plugin-root>/references/plan-self-critique.md`'s **Self-Critique of the Phase Cut** governs
whether the phase should exist at all — keep the two separate.

The fourteen rules below are a standing checkpoint against runaway debugging tokens and untested
verbatim moves, not a one-time lesson repeated only in a post-mortem.

## Contents

- 1. Test-first, not shell exploration
- 2. Verbatim reuse is not automatically correct
- 3. Debugging stays out of the main context
- 4. Smoke tests are bundled, not serialized
- 5. Size reflects verify-the-reuse work, not just new lines
- 6. `## Affected Files` is the complete list
- 7. `## Changes` is a numbered step list
- 8. `## Model` puts a phase on a cheaper worker where it fits
- 9. `## Summary` says it in plain words
- 10. Facts about the current state are verified while planning
- 11. A phase for a cheaper worker is decision-complete
- 12. No placeholders, an explicit `## Out of Scope`
- 13. Tests are sized to the risk they cover
- 14. A check does not depend on the runner's output format
- Phase File Structure

## 1. Test-first, not shell exploration

A phase whose Changes move, extract, or otherwise touch non-trivial logic writes the test file
**before** the implementation file — always, not just when time allows. The phase's `Changes`
section states this order explicitly and names concrete fixture scenarios: the routine case, at
least one edge case, and at least one case that should fail or fall back. Exploring the behaviour
interactively in a shell first and writing the test afterward to match what was learned inverts the
guarantee a test is supposed to give — it ends up describing what the code does, not checking what
it must do.

## 2. Verbatim reuse is not automatically correct

Code a phase copies without modification from an existing file — "reuse as-is", "move as-is", "lift
verbatim" — gets flagged, not waved through. In that phase's `Affected Files` or `Reuse` entry,
mark the carried-over block with a trailing `(verbatim)` marker — the same structural,
English-regardless-of-`codeLanguage` convention as the existing `(new)` marker. The phase's
`Verification` section then names one fixture-backed check that exercises that specific block in
its new location: moving code is a claim that its behaviour is preserved, and that claim is exactly
what an existing test suite may never have covered if it never exercised that path before.

## 3. Debugging stays out of the main context

A phase whose Verification involves exploring or debugging something with potentially large output
— a trace, a log, several iterative test runs — states the requirement generically: run it through
whatever sandboxed execution/processing tool is available in that future session rather than raw
`Bash`, so only the derived answer enters the conversation, not the raw bytes. No specific tool or
plugin is named here — whichever such tool exists at implementation time satisfies the rule. Where
no sandboxed tool is available, or a raw trace truly cannot be avoided (e.g. `bash -x` with nothing
else to run it through), the phase says to pipe it straight into a filter — `grep`, a line range, a
summarizing script — never to read the unfiltered output directly.

## 4. Smoke tests are bundled, not serialized

Any exploratory "does this work for case A, B, C" round belongs inside the test file as cases (or
one parametrized run), not as a series of separate manual shell invocations typed one at a time.
The phase's `Verification` section names one command that runs all of them together.

A test filter must select tests, not merely end in "OK". `unittest -k` matches a substring or glob
of test method and class names; it has no `or`/`and`/`not` and never matches module names. For
several names repeat `-k`; for one module use `discover -p "test_x*.py"` or pass the file to
`pytest`. `pytest -k` accepts expressions. The `Expected:` line names a non-zero test count or the
test names that must pass, never only "OK". `bin/cfq lint` reports the `unittest -k` expression
form as `verification-filter`.

A `## Verification` check that needs a running environment names the command that starts it and how
to see that it is ready.

A check that must match nothing is a `git grep` with pathspec excludes: `git grep -n '<pattern>' --
<paths> ':(exclude)<path>'` prints nothing and exits 1 when the check holds. The shell's `grep` is not
used for it: in the Claude Code shell `grep` is a function that prints paths without `./` and can find
other lines than `/usr/bin/grep`, so a filter such as `grep -v '^\./'` never matches. `git grep` reads
tracked and staged files, so a new file counts once it is staged. Every exclusion the phase text names
is an `':(exclude)…'` pathspec in the command. `bin/cfq planning close` runs a lone check of this kind once against the current tree and warns (`verification-grep-hit`) about each hit in a file no phase of the batch changes; the warning never blocks.

A check that needs an environment variable carries it in the command (`FOO=1 <command>`), because the
tester runs each command exactly as written and does not know the worker's shell.

**Exception: live and browser specs.** A check that drives a real browser, a running server or
another shared live environment gets one command per spec file, each with its own `Expected:` line,
not one bundled run: spec runs that share a login or other state fail on races unrelated to the
phase, and the tester then reports the whole bundle as failed. Plain unit and fixture tests keep the
single bundled command.

## 5. Size reflects verify-the-reuse work, not just new lines

The three letters, anchored on the files a phase touches:

- `S`: at most 3 files in `## Affected Files` (tests included), no new script, no real-browser check.
- `M`: 4–8 affected files, or a new script, or an `S`-sized change that adds a real-browser check.
- `L`: 9 or more affected files, or a new script with its own new test file, or a rework of skill,
  reference or agent prose across several files, or an `M`-sized change that adds a real-browser
  check.

The size steers whether `ifq` even starts a phase; the portal's size calibration view shows whether
these anchors still hold.

A phase carrying `(verbatim)` blocks per rule 2 costs more than its new-code line count alone
suggests — writing the fixture, running it, and fixing whatever the move actually broke is real
work a pure-new-code phase of the same file count doesn't have. Bump the `Size` letter one step
above what raw file/line volume would otherwise suggest (`S` → `M`, `M` → `L`) for any phase where
this applies — decide it here, at planning time, not discover it mid-`ifq` as an underestimate.

Write the estimate into that phase's file as a `## Size` heading (structural markers are always
English, independent of `codeLanguage`) with the letter alone on the next non-empty line — this is
what `bin/cfq brief` and `ifq`'s size gate parse; a missing or malformed heading silently degrades
to `M`.

## 6. `## Affected Files` is the complete list

This rule applies to every phase, without exception — unlike rules 1-4, it names no trigger
condition because there isn't one.

`## Affected Files` names **every** file the phase will change or create — not the interesting
ones, not the ones the phase is "about". The implementer is measured against this list
(`<plugin-root>/references/ifq-phase.md`'s `## Stop Rule`), so an incomplete list is a planning
defect, not an implementation defect.

Before the list is considered done, walk it once against this checklist. Each item names what to
look for; a phase that legitimately has none of a category simply has nothing to add for it:

- the test file(s) that cover the changed code — new or existing
- the changelog, version, or release-notes file the repo maintains
- any registry, index, manifest, or dispatcher that has to learn about a new entry (in this repo:
  `bin/cfq`, `.claude-plugin/marketplace.json`)
- the README or documentation section that describes the behaviour being changed
- generated or derived files that have to be regenerated
- cross-references elsewhere that point at what is being renamed, renumbered, or moved

`(new)` marks a file on the phase that creates it, and only there. A later phase of the same batch
that extends the file, and a phase of a batch whose `.dependsOn` names the creating batch, list the
path bare. `bin/cfq lint` accepts a bare path that is not on disk while the creating phase is
pending, and reports `duplicate-new` when a second phase marks the same path. A bullet is never
reworded to keep a path out of lint: `bin/cfq overlap` reads the same bullets.

Bullet format: each entry is `- \`<absolute path>\`` with the path wrapped in backticks directly
after `- `. Free text may follow the closing backtick; the literal `(new)` there marks the creating
phase. Lint counts only this form (`files-empty` when none), and `bin/cfq overlap` reads the same
bullets.

Only list what the phase demonstrably touches, never what it might touch. If the planner cannot
decide whether a file is in scope, that uncertainty is a research task for the planning session,
not a hedge in the plan — resolve it before parking: `bin/cfq overlap` intersects
these lists across open batches to derive conflicts and `.dependsOn` edges, and a wishlist entry
produces a phantom conflict that costs a real session.

## 7. `## Changes` is a numbered step list

This rule applies to every phase, without exception — like rule 6, it names no trigger condition.

Every phase's `## Changes` is a numbered list at column 0. Each step opens with one sentence that
stands on its own and says what changes and where; everything an implementer needs beyond that goes
into nested bullets or a fenced block below it. No prose before step 1 — a test-first order (rule 1)
is expressed by making the test step 1.

The portal's batch page shows exactly these opening sentences, so they are what the user reads.

`bin/cfq lint` reports a missing numbered step as `warn: … changes-steps`, never as a finding, so an
older batch still starts.

## 8. `## Model` puts a phase on a cheaper worker where it fits

**Default.** Without the section a phase runs on `planningPolicy.workerModels[0]` (**Start Block**'s
preflight result). Model names come only from `planningPolicy.workerModels`; `bin/cfq lint` reports
any other (`model`). When the list has one entry, never write the section.

**Format.** Place the section after `## Size`. The model name stands alone on the first non-empty
line after the heading, then an optional `Effort: <low|medium|high|xhigh|max>` line (lint
`model-effort`), then a mandatory `Reason: <one sentence>` line (lint `model-reason`):

```markdown
## Model

haiku
Effort: medium
Reason: every edit is spelled out, in three files with one deterministic check.
```

**A phase goes to a model below the default** when all three of these hold:

- It fits the guideline of about 8 numbered steps and 5 affected files. Lint `haiku-size` only
  warns; the numbers are a guideline, not a limit.
- It is written decision-complete per rule 11.
- None of the reasons for a stronger model applies.

**Reasons for a stronger model:**

- (a) a design decision that cannot be spelled out in advance;
- (b) a file state that queued batches still change;
- (c) rework of skill, reference or agent prose where wording judgment matters;
- (d) a `(verbatim)` move.

When `workerModels[0]` is itself the cheap model, the same list justifies a section naming the
stronger one. Either way the `Reason:` text is free, and the list is guidance, not an enum.

## 9. `## Summary` says it in plain words

Every phase opens with `## Summary`, directly under the title and before `## Size`. It is 2 to 4
sentences: what the user sees or does today and what is different afterwards. It names no file,
function, setting or command; those belong in Context and Changes. The reader is a junior sysadmin
who reads the plan in the portal's batch page, so every term must make sense without knowing the
code. For a `conversationLevel` other than `admin`, the reader and terms are those of
`<plugin-root>/references/conversation-level.md`.

The portal's batch page shows the Summary instead of Context. `/ifq` announces a phase by its title
alone, so the `# ` title says what changes in plain words. `bin/cfq lint` only warns
(`summary-missing`) when the Summary is absent, so an older batch still starts.

## 10. Facts about the current state are verified while planning

A phase that names a fact about the current state has checked it against the repository at
planning time: the number of red tests, an existing loop or function, ids, counts. Anything that
could not be verified then is written as an assumption, and the worker checks it first, before the
first edit. A wrong fact in a plan costs the worker a phase of guesswork, so a fact is either
verified or marked as an assumption.

## 11. A phase for a cheaper worker is decision-complete

This rule applies to every phase whose effective model is below the default worker, and to every
phase when the default worker is itself the cheap model.

Each numbered step names:

- the file;
- the anchor (function, heading or line);
- the change, written before → after, or the new signature;
- the test expectation, with concrete values;
- the check command, with its expected result.

Code bodies appear only where the algorithm is not obvious. A plan longer than the code it describes
has written the code, which costs the most expensive tokens for nothing. The target reader is an
implementer who can follow the plan and edit by hand from it without guessing.

## 12. No placeholders, an explicit `## Out of Scope`

This rule applies to every phase, without exception.

- No `TBD`, `TODO` or "handle edge cases" line outside a code block (lint `placeholder`).
- Every phase has a `## Out of Scope` section after `## Changes`, with 1-3 bullets naming what the
  phase deliberately leaves untouched, often what a named later phase does. Lint
  `out-of-scope-missing` only warns, so an older batch still starts.

## 13. Tests are sized to the risk they cover

This rule applies to every phase that adds or changes a test.

For each changed behavior the phase names the failure its test must detect. It checks the existing
tests first and extends one that covers the same risk at the same boundary instead of adding a
second one. It uses the smallest test that can detect the defect and keeps integration-level proof
for interactions such as authorization, persistence, installation, recovery and concurrency.

For an expensive check the phase names the setup that can be reused, the resources that need
isolation (state, directories, ports) and any real timing or ordering requirement. Related cases run
in one runner invocation. A check that runs a whole suite activates the runner's own duration listing
where it has one, so the slowest cases show in the output.

A test a phase adds or changes must fail without the phase's change; the tester runs it against
the code before the phase and treats a test that passes there as a finding. A phase with no
behaviour change (a refactor, documentation) writes `No behaviour change: <reason>` on its own line
in its `## Verification`, which exempts it from that run.

A phase that changes how tests run (parallel workers, fixtures, case selection) writes the case
counts that must hold into its `Expected:` line: passed, failed and skipped, with the reason for every
intended difference. The worker reports the counts before and after in its `verification`.

## 14. A check does not depend on the runner's output format

This rule applies to every phase whose `## Verification` runs a test tool and filters its output.

A check is decided by the command's exit status, or by a count the `Expected:` line names and the
tool prints in a form the phase has fixed itself: the command selects the reporter explicitly (for
`node --test`, `--test-reporter=tap` or `--test-reporter=spec`), or the planner has run the command
once against the installed tool and quotes the lines it printed. A filter written for one
reporter's lines (`ok`, `# pass`, `✔`, `ℹ pass`) matches nothing when the installed version prints
another style, and the tester then reports a failure although every test passed. `bin/cfq lint`
warns about the known case, `node --test` piped into `grep` with TAP markers and no
`--test-reporter` (`verification-reporter-filter`); the plan reader reports the same pattern for
other tools.

---

None of this adds a heading that `bin/cfq lint` requires. Rules 1-7 live inside a phase's existing
`Changes`, `Affected Files`/`Reuse`, and `Verification` prose — `bin/cfq lint`'s heading checks are
unaffected; rule 8's heading is optional; rule 9's `## Summary` and rule 12's `## Out of Scope` are
each checked by a warn-only lint line.

## Phase File Structure

Every phase file is a copy of `<plugin-root>/references/phase-template.md` with its placeholders
replaced: Summary (own heading, first) · Size (`S`/`M`/`L`, own heading) · Model (optional, own
heading, with `Effort:`/`Reason:` lines, not in the template) · Context · Affected Files (always
absolute paths) · Changes (copy-ready) · Out of Scope · Reuse · Dependencies ·
Verification (with output filtering). Conventions: absolute paths, no project-specific proper nouns in test data, token
hygiene in verification, and verification must check the real path the user actually takes.
`Reuse` entries that carry logic over verbatim, and `Verification`'s test-first/bundled-smoke/
sandboxed-debugging requirements are rules 2-4 above.
