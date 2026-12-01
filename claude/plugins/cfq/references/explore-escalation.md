# Explore Model Escalation

Shared by `plan-for-queue`'s **Understand** and `implement-for-queue`'s Research and Verification
Delegation (`<plugin-root>/references/ifq-phase.md`) — same rule, both places, worded identically:

> Run an Explore agent on `planExploreModel` / `implExploreModel` when the task is to **locate**:
> find a file, list the callers of a function, check a naming convention, count occurrences. Run it
> on `planExploreModelComplex` / `implExploreModelComplex` when the task is to **judge**: compare
> two files for consistency, name the rule behind a pattern, establish that something is *not*
> stated anywhere, weigh two implementations against each other. If the answer the agent must
> return is a list, the cheap model is right; if it is an assessment, it is not.

Both keys already ride on each skill's own preflight result (`pfq`'s **Start Block**, `ifq`'s **Preflight**)
(`planningPolicy.planExploreModel`/`.planExploreModelComplex` for `pfq`,
`policy.implExploreModel`/`.implExploreModelComplex` for `ifq`) — no `bin/cfq settings get` call at
either site.

Every Explore spawn passes `model` explicitly and never relies on the session's own model. It also
passes `effort`: `exploreEffort` for a locate task, `exploreEffortComplex` for a judge task. The
values come from `planningPolicy.exploreEffort` / `.exploreEffortComplex` (`pfq`),
`policy.exploreEffort` / `.exploreEffortComplex` (`ifq`), or the worker briefing's
`exploreEfforts.locate` / `.judge` — no `bin/cfq settings get` call at any site.
