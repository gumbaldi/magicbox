# <Imperative one-sentence title, no phase number>

## Summary

<2-4 sentences in plain words: what is wrong or missing today, what is different afterwards.
No file, function, setting or command names.>

## Size

M

## Context

<Why the phase exists, what it builds, its edge cases and fallbacks.>

## Affected Files

- `<absolute path of an existing file>`
- `<absolute path of a new file>` (new)

## Changes

1. <Tests first when the phase touches logic, then the change itself, copy-ready.>

## Out of Scope

- <What this phase deliberately leaves untouched, and which phase does it instead.>

## Reuse

- <Existing code or text the phase builds on; mark logic carried over unchanged with (verbatim).>

## Dependencies

<Phases of this batch it builds on, or: None inside this batch.>

## Verification

```bash
<command with filtered output. A check that must match nothing is one git grep -n '<pattern>' -- <paths> ':(exclude)<path>' in its own block.>
```

Expected: <the result that counts as passing>.
