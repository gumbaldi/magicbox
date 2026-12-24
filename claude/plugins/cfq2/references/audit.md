# Audit

Looks at the whole repository for what no single plan notices: it became insecure, needlessly complex,
its tests stopped proving anything, or its documentation no longer fits. An audit changes no code.

Start one reviewer per section, with the section, the repository and the date of the last audit. They
only read and run checks. Look hardest at what changed since then.

## Security

- Run the ecosystem's dependency audit. Name what is reachable in this project, not every advisory.
- Secrets in files or history, input that reaches a query, a shell, a path or a page unchecked.
- Every route, export, search, notification and live channel: who may call it, and what may this person
  see? Prove a gap with a request or a trace.

## Complexity

- Use the skill `ponytail-audit` if it is available. Otherwise look for code nobody calls, abstractions
  with one user, options nobody sets, hand-written versions of what the standard library, the platform
  or an installed dependency does, and the same rule in several places.
- For each: what can go, what replaces it, and roughly how many lines disappear.

## Tests

- Run all suites, also those the usual checks leave out. List failing, skipped and outdated tests.
- Pick the five to ten behaviours that would hurt most if they broke. Break each on purpose in a
  separate worktree: does a test fail? A gap here counts more than a coverage number.
- Tests that assert nothing, only their own mocks, or an implementation detail.

## Documentation

- Follow the README and the setup guide as someone who does not know the project: does it say what this
  is, why it is useful and how to start? Do the commands run, do paths, settings and versions exist?
- If `Language` in `cfq2 status` names further languages: which translations are missing, or older than
  the text they translate? Files listed there as other languages on purpose are no finding.
- If `cfq2 status` names project rules, check the repository against the chapters that apply, at the
  version it pins. Name the rule ID for each finding. A deviation the repository has recorded is none.

## Result

Judge the findings yourself and drop what nobody can prove. Append the rest to the inbox file, one
line each in the form `status` shows, worst first, and leave the entries that are there. Then run `cfq2 audited --result "<numbers per section and the worst finding>"`, show
the user the short list, and recommend what to plan with `pfq` now and what can wait. Ask at once when
something is exploitable or a secret is exposed.
