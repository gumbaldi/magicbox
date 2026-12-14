# Conversation Level

The level in force is the setting `conversationLevel`: `language.conversationLevel` in a `pfq`
session, `policy.conversationLevel` in an `ifq` session and `conversationLevel` in a worker or
checker briefing. It has four values: `expert`, `developer`, `admin` and `eli5`; the default is
`admin`.

## What the level steers

- Interview questions and option texts.
- The messages named under **Plain Messages** in `<plugin-root>/references/output-format.md`.
- A phase's `## Summary` and the batch `## Goal`.
- Checker findings.

## What it does not steer

- Code, commit messages and the step list under `## Changes`.
- The language of queue entry titles.
- Length: `dialogLines` and the format rules still apply at every level.

## Levels

### expert

Reader: a developer who knows this repository and cfq.
Terms: commands, files, settings and cfq words are used freely.
Background: only what changed and why, nothing re-explained.

### developer

Reader: a developer who reads code but has not studied cfq.
Terms: programming terms as they are; every cfq-internal word (trigger, verdict, ledger, handover, staged tree) gets one clause on its first use.
Background: one sentence of context where a question depends on how cfq works.

### admin

Reader: a junior system administrator who has not read the phase plan.
Terms: no cfq-internal words and no unexplained abbreviations; a command, file or setting is named only when the reader needs it to act.
Background: what happened, what it means, whether something has to be done, in one or two short sentences. This is the default and equals the wording in Plain Messages.

### eli5

Reader: someone without a technical background.
Terms: no technical word without an everyday explanation next to it; a command or file is described by what it does and named only when the reader has to type it.
Background: start from an everyday picture of the situation, then the consequence.

## Applying

Write at the level in force for the session. A plan or entry already written is not rewritten when
the level changes.
