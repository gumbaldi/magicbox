# Configuration

How to view and change cfq's settings, globally or per repo, and what each one does.

## Precedence

**env var > repo `.claude/cfq/settings.json` > global `settings.json` > default.** Four tiers,
highest wins:

1. **Env var** (`CFQ_*`) — highest precedence, same variable works globally or per repo (see
   below).
2. **Repo settings** — `<repo>/.claude/cfq/settings.json`, written via `set --repo <path>`.
   Applies only to that repo, wherever it's cloned.
3. **Global settings** — `~/.claude/cfq/settings.json`, written via plain `set`.
   Applies to every repo unless a repo overrides the key.
4. **Default** — the schema's built-in value, used when nothing above sets the key.

A read without a flag uses the repository the shell stands in; a write without `--repo` always
goes to the global file.

A key not writable per repo (`scope` is `["global"]` in the schema — currently `scanRoots`,
`frameworkRepo`, `securityTimeoutSeconds`, `securityFindingsCap`) rejects a `set --repo` attempt outright.

## View settings

```
"${CLAUDE_PLUGIN_ROOT}/bin/cfq" settings list [--repo <path> | --global | --default] [--sources]
```

Without a flag, the list shows the value in effect for the repository the shell stands in
(env var, then that repo's file, then the global file, then the default); outside a Git
repository the repo tier is absent. `--repo <path>` shows the value in effect for exactly that
repo. `--global` leaves the repo tier out. `--default` shows the built-in defaults only, ignoring
every file and env var. `settings get` takes the same flags. `--sources` adds, per key, which tier actually supplied
the value: `env:process`, `repo`, `global`, or `default`. Or run `/cfq` and pick the settings step — same data,
presented as a table.

```
"${CLAUDE_PLUGIN_ROOT}/bin/cfq" settings unknown [--repo <path> | --global]
```

Lists the keys the global file (and, with `--repo`, that repo's file) holds that cfq does not
know, as a JSON list of `key`, `tier`, `file` and `hint`; a retired key such as `stopPct` names its
replacement in `hint`. Nothing is edited. The settings menu and the `/cfq` dashboard show the same
keys as warnings.

## Settings menu

```
"${CLAUDE_PLUGIN_ROOT}/bin/cfq" settings menu [--repo <path>] [--group <id>] [--format text|json]
```

A grouped overview of the settings above — the eight group headings below, in that fixed order.
Without `--group`, each group prints its title plus up to two keys (non-default ones first) and a
`… +N` count for the rest; with `--group <id>`, every key of that one group, one line each: marker,
value, type, and its allowed values or range. Every line carries a one-letter marker for which tier
actually supplied the value — `[D]` default, `[G]` global, `[R]` repo, `[E]` env (env-shadowed).
Without `--repo`, the header reads `SETTINGS · global` and no key ever shows `[R]`; with `--repo`,
it shows that repo's effective values instead. `--format json` prints the same grouped data as
`{groups:[{id,title,keys:[{key,value,source,marker,type,values,min,scopes,default,description}]}]}`
— the shape `/cfq`'s own interactive navigation walks. `--group nope` (an id outside the eight
below) fails with `UNKNOWN_GROUP`.

## Change settings

```bash
# Global (tier 3)
"${CLAUDE_PLUGIN_ROOT}/bin/cfq" settings set maintenanceEvery 25

# Repo-scoped (tier 2) — only for this clone's repo
"${CLAUDE_PLUGIN_ROOT}/bin/cfq" settings set --repo "$(git rev-parse --show-toplevel)" docLevel standard

# Remove an override, falling back to the next tier
"${CLAUDE_PLUGIN_ROOT}/bin/cfq" settings unset --repo "$(git rev-parse --show-toplevel)" docLevel
```

### Approve the commit hook

A repository's `phaseCommitCommand` can come from a clone, so it runs only after you approved the
exact command text:

```bash
bin/cfq settings trust-hook [--repo <path>]            # show repo, command and hash, ask y/N
bin/cfq settings trust-hook [--repo <path>] --status   # {repo, status, hash}; status is unset, trusted or untrusted
bin/cfq settings trust-hook [--repo <path>] --revoke   # withdraw the approval
```

Approving needs a terminal on stdin and stdout and refuses with `NOT_A_TERMINAL` otherwise; neither a
flag nor an environment variable bypasses that, so an agent cannot approve a hook. `--status` and
`--revoke` run anywhere. The approval is stored as `{"<repo realpath>": "<sha256 of the command>"}` in
`~/.claude/cfq/trusted-hooks.json`, outside the repository and the plugin directory: a changed command
asks for a new approval, and a plugin update never resets an existing one. An approved command runs
with the full environment, like a Git hook.

The prompt refuses a command that contains control characters (below 0x20 except tab, 0x7f and 0x80
to 0x9f, so also a newline) with an error naming the code points, and it shows the command in `repr`
form, so a hidden Unicode character appears as an escape. A multi-line hook calls a script instead.
`--status` and `--revoke` work for any command. `phase commit` runs the command only when the state is
exactly `trusted`; every other state stops it with `HOOK_UNTRUSTED`.

### The repo tier only stores deviations

Nothing writes a repo override just to mirror the current global value — `set --repo` only ever
lands there because something is genuinely meant to differ from what every other repo uses. The
repo setup wizard (`/pfq`'s first run in an unknown repo, or `/cfq setup` inside a repo — see
[setup.md](setup.md)) follows the same rule: it writes only the keys the user actually changed, so
a repo that never overrode anything keeps following later changes to the global default
automatically. `settings list --repo <path> --sources` (or `settings menu --repo <path>`) shows
`repo` as the source for exactly those deviations and nothing else; `settings unset --repo <path>
<key>` removes one, falling back to whatever the global tier (or the schema default) says instead.

`get [--repo <path>] [--source] <key>` reads a single key the same way `list` does; `describe
[<key>]` prints type/default/scope/env/description for one key or the whole schema — the same
data this reference table below is generated from. `/cfq` offers the same `set` calls
interactively.

## Settings reference

Grouped exactly as `settings menu` groups them — same eight ids, same fixed order (the
`group` field on each schema entry is the single source both read).

### Models

| Key | Env | Default | Scope | Meaning |
|---|---|---|---|---|
| `planModels` | `CFQ_PLAN_MODELS` | `opus,fable` | global, repo | models allowed to plan; a mismatch only warns |
| `implModels` | `CFQ_IMPL_MODELS` | `sonnet,haiku` | global, repo | models allowed to implement; a mismatch aborts `ifq`. It is also the last fallback of an empty `workerModels`. The default `orchestratorModels` already keeps the `/ifq` session itself on Sonnet |
| `orchestratorModels` | `CFQ_ORCHESTRATOR_MODELS` | `sonnet` | global, repo | models the orchestrator session itself is allowed to run under; an explicitly empty list falls back to `implModels` |
| `leanOrchestratorModels` | `CFQ_LEAN_ORCHESTRATOR_MODELS` | `opus,fable` | global, repo | models the `/ifq` session may run under for a lean batch; an explicitly empty list falls back to `orchestratorModels`, then `implModels` |
| `allowAnyModel` | `CFQ_ALLOW_ANY_MODEL` | `false` | global, repo | lifts both model checks above |
| `planExploreModel` | `CFQ_PLAN_EXPLORE_MODEL` | `haiku` | global, repo | model pfq's research subagents run on |
| `planExploreModelComplex` | `CFQ_PLAN_EXPLORE_MODEL_COMPLEX` | `sonnet` | global, repo | model for pfq's Explore agents whose task is to judge rather than to locate |
| `implExploreModel` | `CFQ_IMPL_EXPLORE_MODEL` | `haiku` | global, repo | model ifq's pre-implementation research and test-run subagents run on |
| `implExploreModelComplex` | `CFQ_IMPL_EXPLORE_MODEL_COMPLEX` | `sonnet` | global, repo | model for ifq's Explore agents whose task is to judge rather than to locate |
| `planSessionEffort` | `CFQ_PLAN_SESSION_EFFORT` | `high` | global, repo | minimum reasoning effort a `/pfq` session should run at (`off`, `low`, `medium`, `high`, `xhigh`, `max`); a lower level prints a warning under the model line and never blocks. `off` disables the check |
| `implSessionEffort` | `CFQ_IMPL_SESSION_EFFORT` | `high` | global, repo | the same for `/ifq` |
| `workerModels` | `CFQ_WORKER_MODELS` | `sonnet,haiku` | global, repo | models a phase worker may run on; the first entry is the default worker, a phase's `## Model` section may name any entry, an escalation goes to the next stronger entry; empty falls back to `orchestratorModels`, then `implModels` |
| `workerEffort` | `CFQ_WORKER_EFFORT` | `high` | global, repo | effort a phase worker is spawned with (`low`, `medium`, `high`, `xhigh`, `max`) unless its `## Model` section names one |
| `testerModel` | `CFQ_TESTER_MODEL` | `haiku` | global, repo | model of the tester agent that checks a worker's staged result before the orchestrator commits it; `off` lets the worker commit itself without a check |
| `testerEffort` | `CFQ_TESTER_EFFORT` | `high` | global, repo | effort the tester agent is spawned with |
| `exploreEffort` | `CFQ_EXPLORE_EFFORT` | `medium` | global, repo | effort of `/pfq` and `/ifq` Explore agents that locate |
| `exploreEffortComplex` | `CFQ_EXPLORE_EFFORT_COMPLEX` | `high` | global, repo | effort of `/pfq` and `/ifq` Explore agents that judge |
| `planProofRead` | `CFQ_PLAN_PROOF_READ` | `true` | global, repo | `/pfq`'s post-write audit also runs a proof-reading agent over every phase planned for a model below the default worker; `false` skips it |
| `planStyle` | `CFQ_PLAN_STYLE` | `detailed` | global, repo | how `/pfq` plans a new batch: `detailed` (step lists and checks for a cheaper worker) or `lean` (goal, acceptance and risk per phase; a lean orchestrator writes the steps just before each phase). Each batch keeps the style it was planned in, in its `.planStyle` marker |

### Planning

| Key | Env | Default | Scope | Meaning |
|---|---|---|---|---|
| `grillMode` | `CFQ_GRILL_MODE` | `stepwise` | global, repo | `stepwise` = batched rounds of up to 4 questions; `classic` = delegates to `mattpocock-skills:grilling`'s own round format |
| `useMattpocockGrilling` | `CFQ_USE_MATTPOCOCK` | `true` | global, repo | allows `grillMode: classic` |
| `planBlockedPlugins` | `CFQ_PLAN_BLOCKED_PLUGINS` | none | global, repo | prohibition: never used while planning, not even indirectly |
| `auditBarrier` | `CFQ_AUDIT_BARRIER` | `true` | global, repo | while the post-write audit runs, `batch ready` refuses and `/ifq` never offers the batch; `false` writes no marker and ignores an existing one |
| `dialogLines` | `CFQ_DIALOG_LINES` | `15` | global, repo | most lines one question in a `/pfq` or `/ifq` dialog may take before it is split into several questions; a value below 1 switches the splitting off |
| `preflightInjection` | `CFQ_PREFLIGHT_INJECTION` | `true` | global, repo | `/pfq` fetches its read-only preflight when the command loads (`preflight-plan --injected`), so the session starts without a separate preflight call; `false` makes the skill run the preflight itself. A failed injected run reports `PREFLIGHT_ERROR` and the skill falls back to its own call. `/ifq` does the same with `preflight-impl --injected`, but only when started without text; with arguments the skill runs the preflight itself. Check it by running `/pfq` or `/ifq` in a fresh session once with the setting on and once off — see [usage](usage.md) |

### Implementation

| Key | Env | Default | Scope | Meaning |
|---|---|---|---|---|
| `orchestratorMode` | `CFQ_ORCHESTRATOR_MODE` | `true` | global, repo | `ifq` runs each phase in its own sub-agent instead of implementing in the session itself |
| `strictWorkerReport` | `CFQ_STRICT_WORKER_REPORT` | `true` | global, repo | the worker verdict (for a green and for a red report), `phase record` and `phase commit` park the `outOfScope` findings as plan entries themselves; the worker verdict also lists the planned checks the report names as not run as `Check Skipped` lines (it asks nothing) and rejects a malformed `checks` list; the worker stores its report as `.worker-report.json` in the batch directory and the orchestrator reads it from that file. `false` reads the `checks` and `outOfScope` fields but acts on none of them, and uses the returned message as the only report |
| `testerStrictReport` | `CFQ_TESTER_STRICT_REPORT` | `true` | global, repo | the tester report must list exactly the briefing's step numbers (steps exempted for a left-out `CLAUDE.md` edit are not required), at least as many `checks` as the briefing has `verifications`, and a `fail` must name a failed check or a missing step; a report that does not is rejected with `MALFORMED_REPORT` and counted in `rejectedReports` of `.tester-state.json` (copied into the ledger entry's `tester` object). `false` keeps only the shape check |
| `testerCommitGate` | `CFQ_TESTER_COMMIT_GATE` | `refuse` | global, repo | what `worker commit` does while the tester has not passed the phase (no tester run, a pending fix, open findings): `refuse` stops with `TESTER_NOT_PASSED` unless `--accept-findings "<reason>"` is given, `warn` commits and records it, `off` commits without looking; an accepted commit is recorded as `tester.accepted` in the ledger entry and counted in `report gates` |
| `onePhasePerSession` | `CFQ_ONE_PHASE_PER_SESSION` | `true` | global, repo | `ifq` always hands off after one phase instead of continuing automatically while the context gate allows it; no effect in orchestrator mode |
| `branchPerBatch` | `CFQ_BRANCH_PER_BATCH` | `true` | global, repo | `ifq` creates one branch per batch right after the go-ahead |
| `baseBranchStrategy` | `CFQ_BASE_BRANCH_STRATEGY` | `chainTip` | global, repo | which branch `ifq` recommends as the base of a new batch branch: `chainTip` = the batch branch that contains all other batch branches (never `main` or another non-batch branch while a batch branch exists); when no batch branch contains all the others, the newest one that contains the batch's unmerged `.dependsOn` branches (else the one lacking the fewest, else the highest number), `newest` = the newest branch by commit date |
| `phaseCommitCommand` | none | empty | repo | shell command `phase commit` runs in the repository root right before every phase commit and after the nothing-staged check, for example `npm run bump-buildversion`; empty turns the hook off. Environment: `CFQ_BATCH_NUMBER` (empty for a legacy batch name), `CFQ_PHASE_NUMBER` (`NN`), `CFQ_FIRST_PHASE` (`1` while no other phase of the batch is `done`, else `0`; a bump that belongs to the batch start checks it). The command stages its own changes (`git add BUILDVERSION`); cfq stages nothing for it. A non-zero exit stops the commit, the phase stays open and `phase commit` reports `HOOK_FAILED` with the last 20 output lines. No timeout; commits made outside `phase commit` are not covered. Repo scope only: a global write is refused and no environment variable overrides it. The command only runs once you approved that exact text in a terminal with `bin/cfq settings trust-hook` (see [Approve the commit hook](#approve-the-commit-hook)); only a state of exactly `trusted` runs it, so until then `phase commit` stops with `HOOK_UNTRUSTED`, the phase stays open and `/ifq` shows a `Commit Hook` line at start. A changed command needs a new approval |
| `batchReview` | `CFQ_BATCH_REVIEW` | `off` | global, repo | `off`, or the effort level (`low`, `medium`, `high`) of a `/code-review` over the whole batch when its last phase is green |
| `batchReviewFindings` | `CFQ_BATCH_REVIEW_FINDINGS` | `auto` | global, repo | what the batch review does with findings: `park` all as a plan entry, `fix` all in the session, or `auto` = fix small ones, park the rest |
| `implBlockedPlugins` | `CFQ_IMPL_BLOCKED_PLUGINS` | none | global, repo | prohibition for implementation |
| `requiredTools` | `CFQ_REQUIRED_TOOLS` | empty | global, repo | tool names a repo needs (`pytest`, `py:pytest`); `ifq` stops before touching anything when one is missing, `pfq` only warns. Names are looked up on the `PATH` (or, with `py:`, as an importable Python module), never run or imported; an entry that is not a plain name counts as missing. With at least one `py:` entry the whole list is checked in the session's shell with its `python3` (the preflight returns the command to run there), and the status line names that interpreter; without one, the preflight checks in its own process |

Worked example for the two review settings: `batchReview: low` with `batchReviewFindings: auto`
runs a low-effort `/code-review` over the finished batch, fixes the small findings in one commit
and parks the rest as one `plan/` entry. A finding is small when its fix is at one location, the
file is one a phase of the batch already changed, and the fix needs no new file, dependency or
setting; the rule is fixed, never a judgment call.

```bash
"${CLAUDE_PLUGIN_ROOT}/bin/cfq" settings set batchReview low
"${CLAUDE_PLUGIN_ROOT}/bin/cfq" settings set batchReviewFindings auto
```

### Limits & handoff

| Key | Env | Default | Scope | Meaning |
|---|---|---|---|---|
| `stopUsed` | `CFQ_STOP_USED` | `125000` | global, repo | absolute context tokens at which `ifq` hands off instead of starting another phase; `0` hands off after every phase, `-1` never hands off for this reason |
| `stopFiveHourPct` | `CFQ_STOP_FIVE_HOUR_PCT` | `70` | global, repo | five-hour rate-limit usage in percent at which `ifq` emits a `WARN` before starting another phase, instead of continuing silently; `-1` disables the check |
| `stopSevenDayPct` | `CFQ_STOP_SEVEN_DAY_PCT` | `95` | global, repo | seven-day rate-limit usage in percent at which `ifq` emits a `WARN` before starting another phase, instead of continuing silently; `-1` disables the check |
| `ctxWindowLimits` | — | see `describe ctxWindowLimits` | global, repo | context-window size in tokens per model, keyed by whether the model gets the large window |
| `sessionStaleSeconds` | `CFQ_SESSION_STALE_SECONDS` | `1800` | global, repo | seconds since a session transcript was last touched before it's considered stale (lock takeover, resume staleness) |
| `todoStaleDays` | `CFQ_TODO_STALE_DAYS` | `30` | global, repo | days after which a waiting `todo/` entry counts as old and is flagged |

### Language & docs

| Key | Env | Default | Scope | Meaning |
|---|---|---|---|---|
| `codeLanguage` | `CFQ_CODE_LANGUAGE` | `en` | global, repo | language of everything executed or read as an instruction: code, comments, commit messages, `README`, `CLAUDE.md`, `SKILL.md` |
| `docLanguages` | `CFQ_DOC_LANGUAGES` | `""` | global, repo | additional languages kept under `docs/<lang>/`; empty means documentation follows `codeLanguage` alone |
| `docLevel` | `CFQ_DOC_LEVEL` | `minimal` | global, repo | how much documentation a repo keeps: `minimal` (`README` only), `standard` (`docs/` with setup, usage, configuration) |
| `conversationLevel` | `CFQ_CONVERSATION_LEVEL` | `admin` | global, repo | who cfq writes its questions, messages and plan summaries for: `expert`, `developer`, `admin` (a junior system administrator) or `eli5` (no technical background); it steers terms and background, not length |
| `i18nExcludePatterns` | `CFQ_I18N_EXCLUDE_PATTERNS` | `*/locales/*, */locale/*, */i18n/*, */lang/*, */translations/*` | global, repo | Git pathspec exclusions applied to `ifq`'s language-prose sample — directories that intentionally hold multiple languages, never judged as a `codeLanguage` violation |

### Maintenance & security

| Key | Env | Default | Scope | Meaning |
|---|---|---|---|---|
| `maintenanceEvery` | `CFQ_MAINTENANCE_EVERY` | `50` | global, repo | commits since the last maintenance run before it's due again; `0` disables maintenance entirely |
| `usePonytailAudit` | `CFQ_USE_PONYTAIL` | `true` | global, repo | enables the optional cleanup audit (one of several maintenance tasks gated by `maintenanceEvery`) |
| `securityTimeoutSeconds` | `CFQ_SECURITY_TIMEOUT_SECONDS` | `30` | global only | timeout in seconds for the batch-completion security scan |
| `securityFindingsCap` | `CFQ_SECURITY_FINDINGS_CAP` | `20` | global only | maximum number of security findings surfaced per batch-completion scan |

### Reports & telemetry

| Key | Env | Default | Scope | Meaning |
|---|---|---|---|---|
| `htmlReport` | `CFQ_HTML_REPORT` | `true` | global, repo | keep the report portal synced automatically at batch end; set false to sync only on request (`bin/cfq portal sync <repo-root>`) |
| `reportDir` | `CFQ_REPORT_DIR` | `""` | global, repo | additional copy of every repo's report portal plus a cross-repo index; absolute path or a Windows drive path (`C:\dir`, `C:/dir`), UNC paths are rejected; empty = repo-local only — see layout below |
| `editor` | `CFQ_EDITOR` | `vscode` | global, repo | URL scheme of the VS Code-family editor the portal's "Open folder" links use (`vscode`, `vscode-insiders`, `cursor`, `windsurf`, `kiro`, `trae`, `vscodium`, ...); `off` hides the folder links and leaves the copy buttons — see below |
| `hostPlatform` | `CFQ_HOST_PLATFORM` | `auto` | global only | which host the browser and editors run on: `auto` detects it, `wsl`, `windows` or `posix` overrides detection |
| `wslDistro` | `CFQ_WSL_DISTRO` | `""` | global only | WSL distribution name used in links and copied paths on Windows + WSL; empty means detect |
| `telemetrySyncRepo` | `CFQ_TELEMETRY_SYNC_REPO` | `""` | global, repo | absolute path or a Windows drive path (`C:\dir`, `C:/dir`; UNC paths are rejected) to a dedicated telemetry git repo; empty disables the sync |
| `changelogFile` | `CFQ_CHANGELOG_FILE` | `.claude/cfq/changelog.yml` | global, repo | path (repo-root-relative) `ifq` records batch progress to; also the repository-local batch-number allocation ledger; always versioned — entries are ordered newest first, and cfq force-adds the file when a repo's own ignore rule would otherwise hide it; never part of the `gitStatePolicy: local` exclude block; empty disables both the changelog and numbered-batch allocation |

Links and copied paths are translated for the machine you look at the portal from. `hostPlatform:
auto` treats native Windows Python as `windows`, Linux under WSL (the `WSL_DISTRO_NAME` variable or a
`microsoft` kernel release) as `wsl` and everything else as `posix`; on WSL the distribution is
`wslDistro`, else `WSL_DISTRO_NAME`, else the name `wslpath -w /` reports, and without one cfq falls
back to `posix` rather than failing. On Linux and macOS a path opens as it is. On native Windows it
becomes a backslash path and an editor folder link on the same drive path. On WSL a folder under
`/mnt/<letter>/` opens as the Windows path on that drive, and any other folder opens through the
editor's WSL remote link and as a `\\wsl.localhost\<distro>\...` path, so a Windows browser and a
Windows editor reach it. Only folders are linked: the same remote link for a single file opens an
empty window. A changed `editor`, `hostPlatform` or `wslDistro` reaches every batch page on the
next full sync (`/cfq` or `bin/cfq portal sync <repo-root>`).

### Repo & git

| Key | Env | Default | Scope | Meaning |
|---|---|---|---|---|
| `gitStatePolicy` | `CFQ_GIT_STATE_POLICY` | `local` | global, repo | `local` keeps repo-local cfq workflow state in that clone's Git `info/exclude`, leaving `.claude/cfq/settings.json` trackable; `trackable` removes only cfq's managed exclude block and leaves the rest to normal repository Git policy |
| `scanRoots` | `CFQ_SCAN_ROOTS` | `~/git` | global only | roots for automatic queue discovery |
| `frameworkRepo` | `CFQ_FRAMEWORK_REPO` | `""` | global only | absolute path or a Windows drive path (`C:\dir`, `C:/dir`; UNC paths are rejected) of the local cfq source checkout; a `note plan --framework` finding about cfq itself always lands in the global framework inbox (`$HOME/.claude/cfq/framework-inbox/`) instead of the repo being worked on, unless the target repo *is* `frameworkRepo`; `note import <repo-root>` moves accumulated inbox entries into that repo's `plan/` and is a no-op for any other repo; empty means findings just accumulate in the inbox |

### Outside the schema

| Key | Env | Default | Scope | Meaning |
|---|---|---|---|---|
| `setupDone` | — | `false` | state, not a setting | internal marker: first-time setup (`/cfq`) has run. Lives outside the settings schema — `bin/cfq settings state get/set setupDone` — since it's runtime state, not policy; a repo new to the registry separately gets a one-time config overview at park time (`pfq`'s **Park** step) |

The prohibition keys (`planBlockedPlugins`/`implBlockedPlugins`) are worth being conservative with
even though they're repo-overridable like most others — they also block indirect calls, so set
them sparingly. No plugin is blocked by default; add names to the setting to block them.

Adding a new setting means adding one schema entry inside the script behind `bin/cfq settings` —
`list`/`get`/`set`/`unset`/`describe` and every precedence tier read it generically, no second
place to touch.

## Explore model escalation

`planExploreModel`/`implExploreModel` and their `.Complex` counterparts aren't picked by mood —
both worker skills apply the same rule: the cheap model when the Explore agent's task is to
**locate** (find a file, list callers, check a naming convention, count occurrences), the
`.Complex` model when the task is to **judge** (compare two files for consistency, name the rule
behind a pattern, establish that something is *not* stated anywhere, weigh two implementations
against each other). A list-shaped answer stays on the cheap model; an assessment escalates.
Changing either `.Complex` model changes only the second kind of task — the everyday locate work
still runs on the cheap default.

## Report collection layout

Every repo keeps its own report portal at `<repo>/.claude/cfq/reports/index.html` — a fixed viewer
shell (`index.html`, `assets/`) plus plain data files under `data/` (`bin/cfq portal
sync`/`rebuild`): `site.js` (repo name, commit URL, plugin version), `queue.js` (the overview of
every batch and entry), `batch/<name>.js` (one per batch: plan, results, cost, notes, closing) and
`entry/<id>.js` (one per todo card or plan entry, open and closed). A data file's path below
`data/` is always its key plus `.js`, and `<id>` is the kind and file stem (`todo-2026-10-04-x`).
It's stable across archiving, since the batch name — not the batch's `impl/`-vs-`impl/done/`
location — is the only thing a batch's own data-file path depends on. With `reportDir` set to an
absolute path, every repo's sync additionally mirrors its own data into
`<reportDir>/<repo-basename>[-<hash>]/data/…` (a short hash suffix only on a name collision between
two different repos) and installs one global viewer shell at `<reportDir>/` itself, plus a
`data/repos.js` listing the mirrored repos; its `index.html` renders a cross-repo index over every
mirrored repo instead of one repo's own overview
— a location reachable outside any one queue's own git-excluded directory and shared across repos,
a WSL user opening reports from Windows Explorer, for example. Either way, `bin/cfq portal sync
<repo-root> --batch <name>` is the on-demand call: it syncs that one batch fresh; the portal itself keeps itself current automatically at every batch-affecting
`bin/cfq` mutation (park, phase commit, `finish`, …) by default — `htmlReport` (above) is the
switch that turns that automatic sync off, leaving it to that on-demand call.

## Script Output Reference

The canonical JSON shape for every read-only aggregator a skill calls, so no `SKILL.md` needs to
restate a field list inline — read the field here, then read it back from the call's own output.
`status` values follow CLAUDE.md's Status Vocabulary.

- **`bin/cfq preflight-plan <repo-root> [--injected]`** — `{status, repo: {root, known}, planningPolicy:
  {planModels, workerModels, allowAnyModel, planExploreModel, planExploreModelComplex,
  exploreEffort, exploreEffortComplex, planBlockedPlugins, grillMode, useMattpocockGrilling,
  usePonytailAudit, planProofRead, planStyle, leanOrchestratorModels, dialogLines}, language: {codeLanguage, docLanguages,
  docLevel, conversationLevel}, queue: {openBatches: [{name, priority, open, dependsOn}]}, maintenance: {status, n},
  security: {available}, reporting: {reportDir, htmlReport}}`. `status`: `OK` or `NO_REPO` (only
  `repo.root`/`.known` set then). With `--injected` (the call `commands/pfq.md` runs when the command
  loads) the call is read-only: it skips `note import`, adds `injected: true` and `inbox.pendingImport`
  (framework-inbox entries still waiting; the skill imports them when it is above 0), always exits 0
  and has two more statuses: `INJECTION_OFF` (the `preflightInjection` setting is `false`; only
  `status` and `injected` are set) and `PREFLIGHT_ERROR` (any failure; `injected` and a one-line
  `detail`). The skill runs its own call, without `--injected`, whenever the injected object is
  missing, `INJECTION_OFF` or `PREFLIGHT_ERROR`.
- **`bin/cfq preflight-impl <repo-root> [--select <batch>] [--injected]`** — `{status, repo: {root}, policy:
  {implModels, allowAnyModel, implBlockedPlugins, onePhasePerSession, implExploreModel,
  implExploreModelComplex, orchestratorMode, orchestratorModels, workerModels, workerEffort,
  testerModel, testerEffort, exploreEffort, exploreEffortComplex, dialogLines, conversationLevel, batchReview,
  batchReviewFindings}, reporting: {reportDir, htmlReport}, selection: {selectable: [{name,
  priority, open, done}], blocked: [{name, dependsOn, unknownDeps}], planning: [name, …],
  inProgress, multipleInProgress}, batch: {name, priority, phaseCount, dependsOn} |
  null, nextPhase: {num, slug, size, failedAttempt} | null, branch: {…`bin/cfq branch plan`'s shape}
  | null, resume: {…`bin/cfq resume`'s shape minus `branch`} | null, contextGate: {used,
  limit, verdict, reason, note} | null}`. `status`: `OK`, `NO_REPO`,
  `MULTIPLE_IN_PROGRESS`, `BLOCKED`, or `NO_BATCH`. With `--injected` (the call `commands/ifq.md`
  runs when the command loads, without argument text) the call is read-only, adds `injected: true`,
  always exits 0 and has the statuses `INJECTION_OFF` and `PREFLIGHT_ERROR`; `--injected` together with
  `--select` or `--intent` is `INVALID_ARGS`. The skill runs its own call whenever argument text exists
  or the injected object is missing or one of those statuses.
- **`bin/cfq scan [--format=json|next]`** — `json` (default): `{repos: [{path, plan,
  todo, batches: [{name, priority, open, done, archived, report, dependsOn, blocked, unknownDeps,
  inProgress, planning}]}]}`. `next`: one object per repo — `{path, next, reason,
  blocked, planning}` — `next` is the batch name `ifq` would pick (`null` if none selectable),
  `reason` one of `inProgress`/`priority`/`order`/`multipleInProgress`/`null`; the one place the
  `ifq` selection ranking is decided, consumed rather than recomputed by `cfq_ifq_preflight.py`.
- **`bin/cfq phase commit <batch-dir> <phase-json-file> <message-file>`** — the green-phase path:
  commits whatever is already staged (never runs `git add` itself), moves the phase's `.md` file
  into `done/` and appends its `report.json` entry, backfills the commit SHA, pushes (`-u origin
  <branch>` on a first push, a plain `git push` after) and registers the repo — one call in place
  of the six a green phase used to issue one at a time. The phase JSON's `phase` field must be the
  full phase slug (`NN-slug`); a `status` other than `green` is rejected (`phase record` is the
  red-phase path). `<message-file>` is the human-written subject/body (plus `Co-Authored-By`); the
  `CFQ-*` trailers are added internally, the same way `changelog commit-message` adds them. Result:
  `{status: "OK", sha, pushed, branch, pushError?}` on success — a push failure is reported, not
  fatal — or `{status: "NOTHING_STAGED"}` / `{status: "COMMIT_FAILED", detail}` /
  `{status: "RECORD_FAILED", sha, detail}` on the ways it can stop, each with a non-zero exit — as do
  `{status: "HOOK_FAILED", detail}` (the `phaseCommitCommand` exited non-zero) and
  `{status: "HOOK_UNTRUSTED", detail}` (that command is not approved; `detail` names the
  `settings trust-hook` call), both before any commit exists. The
  general ledger-append primitive itself lives on as `cfq_report.append_phase()`, no longer exposed
  as its own `report append` CLI verb.
- **`bin/cfq report set-commit <batch-dir> <phase-slug> <sha>`** — backfills the `commit` field of
  that phase's most recent entry. Exits non-zero when the batch has no entry for `<phase-slug>`; it
  never reports success without writing.
- **`bin/cfq report last-failure <batch-dir> <phase-slug>`** — `{found: false}` or `{found: true,
  phase, note, at}` for that phase's most recent red attempt, if any. `<phase-slug>` is the entry's
  `phase` field, i.e. the full phase slug.
- **`bin/cfq runtime plugins`** — `{status: "OK", plugins: [name, …]}`.
- **`bin/cfq runtime plugin-installed <name>`** — `{installed: boolean}`.

## Language and documentation

`codeLanguage` governs everything executable or read as an instruction — code, comments, commit
messages, `README`, `CLAUDE.md`, `SKILL.md`. `docs/` is the only multilingual area: each additional
language in `docLanguages` gets its own tree at `docs/<lang>/…`, mirroring the same files.
`docLevel` controls how much documentation a repo keeps at all (table above). Override any of the
three per repo via `set --repo`.

The documentation standard itself lives in `claude/plugins/cfq/references/doc-style.md` (page structure, formatting,
translation rules); a repo overrides it by adding its own `docs/STYLE.md`, which wins whenever it
exists.

## See also

- [usage.md](usage.md) — what each setting actually changes in practice
- [setup.md](setup.md) — installation and first-time setup, including host dependencies
