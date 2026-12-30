# CLAUDE.md

A plugin for Claude Code and Codex: three thin skills (`skills/`), the guides they load
(`references/`: plan, grilling, run, leads, settings, audit), three agents, and two standard-library scripts: `bin/cfq` for the state
and `tools/report.py`, which turns that state into data for the pages in `portal/`.

```bash
python3 -m unittest discover -s plugins/cfq/tests
```

- **The script guarantees, the guides explain, the model decides.** Something goes into the script only
  if a strong model cannot guarantee it by itself: the state across sessions, the lock, the commit of
  exactly the checked content, the order of plans, the usage limits, the count towards the next audit, the
  changelog, missing translations, and the history for the report. Branches, bases, worktrees and pushes are the model's.
- **Small budgets come first.** The profile `budget` holds no expensive model, and the script, not the
  text, makes one ask before it implements. Measure a change to the guides with a real run on Sonnet and
  on Sol. On 2026-12-22 Sonnet, Opus and Sol each implemented the same plan of four packages and passed
  the same eight hidden checks.
- **Both tools, always.** Whatever a skill, a setting or a hook does has to work in Claude Code and Codex.
- **A rule needs a failure.** Before adding a rule, a setting or a verb, name what went wrong without
  it, and look for something to replace. A test caps the text an implementing session loads.
  What the archive of cfq batches (August to December 2026) showed: 83 % of the green phases deviated
  from their step-by-step plan, so plans hold no steps or file lists. About a fifth of the follow-ups
  in the largest repository were outdated or failing tests, and about an eighth concerned access or
  visibility. At least 15 finished phases were reopened because CI failed after the commit.
- The interview is the part of planning that must not be slimmed further. Of 117 cfq plannings with a
  recorded depth, 62 used the thorough grilling, and 38 of 60 independent checks of a written plan
  found something. `grilling.md` stands on its own; it needs no other plugin and works in both tools.
- `projectRules` points to a folder of rules for all projects. Only planning and the audit read it, and only
  the chapters that apply; the plan carries what binds, so implementing costs nothing extra. Never copy
  such rules into this public plugin.
- The skill files are the same for both tools: no shell injection, no `$ARGUMENTS`. Differences between
  the tools belong into the table at the top of `run.md` and into the host section of the script.
- State: `~/.cfq/repos/<name>-<hash>/{plans,done}/<date-slug>/{plan.md,state.json,usage.json,lock.json,logs/}`,
  `inbox.md`, `notes/` (copies of legacy notes; a copy means "taken over"), `audits.json`, `config.json`,
  `git.json` (what the report learned from Git). `plan.md` and inbox are edited by hand, the rest by the
  script. `<date-slug>` starts with the number of the plan.
- One unreadable plan must never block the others: `Repo.plans()` collects it in `broken`, and `repair` explains it.
  `repair` changes nothing without `--apply` and only names what a person has to decide. It relies on the trailer
  `Cfq-Package`, so a commit of a package never goes without it.
- `README.md` is for someone who has never seen cfq: what it is, install, first plan, the few settings that matter.
  Everything else belongs into `docs/`. The texts say where a `cfq` command runs, because a terminal does not know it.
- `profile` says which models work, `mode` how far a run goes. The user always sees both: every command that reports
  on a run prints `way()` first, and the hook on `UserPromptSubmit` shows it to the user directly. The guides alone were
  not enough: in two real runs on Sonnet (2026-12-30) the session named both only in its last message. `FORMER_MODES` keeps settings from before 1.1.0 valid.
- Preserve the changelog format and read and write it line by line so legacy entries remain valid.
- `set` is approved in the skills only for `profile` and `contextLimit`; `0` explicitly switches off the context stop.
- `next` selects one round from dependencies, session locks and live capacity. The orchestrator
  checks resource conflicts, launches workers and serializes integration. Preserve explicit
  context settings across modes and keep model identifiers out of package hints.
- Optional `lead_plan_<NNN>` agents coordinate a single plan via the main session. Only the main
  session owns queue locks and grants worker slots. Record lead costs as orchestration.
- `cost-consent.json` in the repository queue remembers successful approvals for a session, model
  and cost policy. Keep them separate from direct edit permission and worker model choices.
- `check` and `finish` run any command they are given, and `commit` runs the repository's Git hooks. The
  skills never list them in `allowed-tools`, so the host's normal permission rules apply. A test guards this.
- With `activation: passive`, skip session and edit prompts. Resolve every patch target against
  its own Git repository. Keep model and budget checks on explicit CFQ starts.
- `guard` is the hook of both tools, declared in each `plugin.json` because the formats differ. There is no
  `hooks/hooks.json`, which Codex would pick up too. It stops the edit tools of the main session and lets
  the call through on any error. Codex does not tell a worker's call from the main session's; workers pass
  because the session holds a started plan.
- The report uses recorded facts only (`events`, `sessions` in `state.json`, `usage.json`, `audits.json`).
  A failure to build it never stops the work. A worker's cost goes to its package by the name `Package <NN>` or
  `package_<NN>` that `run.md` prescribes, because Codex encrypts the brief; everything else goes to the package
  committed next.
- `portal/` has no libraries and no build step and runs from `file://`, so data files are scripts, not JSON. Text
  from the data becomes text nodes only; there is no `innerHTML`. `tests/render_report.js` draws every page with
  Node.js. After a change to the looks, open it in a browser, light and dark, wide and narrow. A colour belongs to
  a thing (model, role), never to its rank.
- Keep the version in `.claude-plugin/plugin.json` and `.codex-plugin/plugin.json` the same.
