# Batch Context File

Every batch gets `<batch-dir>/.batch-context.md`, written once during pfq's **Park**, alongside the phase
files. It carries batch-wide information — decisions and constraints that hold across every phase,
not any one phase's job — so it survives `/clear`, a phase finishing, the batch's move into
`impl/done/`, and a later `/ifq` resume, none of which touch phase files or read them again in full.

## Format

```
# Batch Context

## Goal
<1-3 sentences: what this batch achieves and why>

## Goal Check
<lean batches only: the commands that prove the batch goal on the finished state, each fenced and
followed by an Expected: line; /ifq runs them once at batch end>

## Background
<2-5 sentences of plain prose: what exists today, what goes wrong or is missing, and what prompted
the batch. No line numbers or function names; name a file or setting only where the reader needs it>

## Approach
<one or two short paragraphs: the chosen way and why it fits, then the obvious alternative that was
rejected and why, in one sentence. Then the roadmap, one bullet per phase>
- NN — <phase title>: <what it delivers and why it sits at this point>

## Decisions
<only decisions that hold across phases. A decision that already got a full ADR under docs/adr/
is referenced by path, not repeated>

## Invariants
<only if there are batch-wide invariants an implementer must not break>

## Cross-Phase Contracts
<only if one phase's output is another phase's documented input>

## Non-Goals
<only if something was explicitly ruled out during the interview, or dropped at
**Self-Critique of the Phase Cut** — either way, state the reason>
```

`## Goal`, `## Background` and `## Approach` are mandatory and run to about 150-350 words together.
They are the human-readable overview of the batch: connected prose for a human reader, unlike a
phase file's step lists. The portal opens on them, the worker reads them as well, and they never
contradict a phase file. The roadmap bullets use the phase numbers, as `- NN — …`. `bin/cfq lint`
warns (`context-overview`, `context-roadmap`) when a part or a roadmap line is missing. Every other
section is written **only** when there is real content — an empty section is omitted entirely,
never filled with a placeholder like "None." or "-". `## Goal Check` is the exception to the
"only with real content" rule in one direction: it is mandatory for a lean batch (`bin/cfq lint`
reports `goal-check` without a command and an expected result) and absent otherwise.

`## Goal` is printed in the terminal at the start of every implementation session. It is therefore
written in at most three short sentences, in plain words for a junior system administrator who has
not read the phase files: no cfq-internal words, no unexplained abbreviations. For a
`conversationLevel` other than `admin`, `<plugin-root>/references/conversation-level.md` names the
reader and the words instead.

## What does NOT go here

Phase-specific detail stays in that phase's own `NN-slug.md`. `.batch-context.md` is for
information that would otherwise be duplicated across every phase file, or that belongs to none of
them individually.

## Not a duplicate of ADRs

`docs/adr/` (Grilling-with-docs path) holds permanent, versioned, repo-wide decisions with their
own reasoning for future contributors outside cfq. `.batch-context.md` is this batch's own,
gitignored coordination note, read only by `ifq`. When a decision already got a full ADR,
`.batch-context.md`'s `## Decisions` entry is one line pointing at it, not a restatement.
