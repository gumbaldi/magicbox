# Setup

Install the `cfq` plugin marketplace and run first-time setup once per machine.

## Prerequisites

`bash` (3.2 or newer), `git` and Python 3.8+ (as `python3`, `python` or `py`) on PATH — required,
installing the plugin does not install them; no `jq`. Optional: `gh` (GitHub and GitHub Enterprise),
`glab` (GitLab) or `tea` (Gitea/Forgejo) for the security check, logged in to the forge cfq should
query; `npm` for
`npm audit` on repos with a `package.json`.

Run `"${CLAUDE_PLUGIN_ROOT}/bin/cfq" doctor check` any time to see what's missing and how to
install it. The bundled `SessionStart` hook runs the same check automatically and stays silent on a
healthy host — it only speaks up when a required command is absent, and never installs anything
itself.

## Install

```
/plugin marketplace add gumbaldi/magicbox
/plugin install cfq@magicbox
```

## First-time setup

Run `/cfq` (or `/pfq`) once. Before anything else, it walks the global setup wizard —
`~/.claude/cfq/settings.json`/`repos.json` already exist with defaults by then, and the wizard
marks `setupDone` so it doesn't open on its own again. Three choices up front: keep every default
(fastest — nothing is asked, nothing written beyond `setupDone`), walk through all three areas, or
pick only some:

- **Models** — which model families `/pfq`/`/ifq` are allowed to run under, and whether `/ifq`
  runs each phase in its own sub-agent (`orchestratorMode`). Every `workerModels` entry may be
  planned and spawned as a phase worker; the default `orchestratorModels` keeps the `/ifq`
  session itself on Sonnet.
- **Language defaults** — `codeLanguage`, `docLanguages`, `docLevel`.
- **Environment & plugins** — `scanRoots`, `frameworkRepo`, the grill procedure, and the two
  optional third-party plugin offers below (including, when `ponytail` is installed and not
  already set to `defaultMode: off`, the offer to turn it dormant — cfq only ever wakes it for the
  optional maintenance-run cleanup audit and expects it dormant everywhere else; declining changes
  nothing).

Run it again any time via `/cfq setup` — same flow, every question's first option is "keep
current", so re-running it is a no-op wherever nothing changed. A user whose setup already ran
before this wizard existed sees a one-time dashboard hint pointing at it instead of it opening
automatically again.

### Repo setup wizard

The first `/pfq` run inside a repo cfq doesn't know yet walks a second, repo-scoped wizard right
before its own interview questions — four areas this time: **Language & docs** (`codeLanguage`,
`docLanguages`, `docLevel`), **Git** (`branchPerBatch`, `gitStatePolicy`), **Maintenance**
(`maintenanceEvery`), **Reports** (`htmlReport`, `reportDir`). Every question's first option is
"keep (<effective value>, from global or default)", and it writes only the values actually
changed — as a repo-scoped override, so the repo keeps following later changes to the global
default for everything it didn't touch. `/cfq setup` run inside a repo walks the same repo wizard
as its own second half, right after the global one above; outside a repo there is no repo wizard to
run. `/ifq` never triggers either wizard.

## Upgrading

- From the `gumbaclaude` marketplace: it was renamed to `magicbox`. Remove the old entry
  (`/plugin marketplace remove gumbaclaude`) and reinstall as above — settings and the registry
  are kept.
- From `code-for-queue` 0.1.x: the plugin itself was renamed to `cfq`. Remove the old one
  (`/plugin uninstall code-for-queue`) and reinstall.

## See also

- [usage.md](usage.md) — what each skill does and how to run it
- [configuration.md](configuration.md) — every setting, global and per repo
