# Settings

The easiest way is to ask: `/cfq settings` in Claude Code or `$cfq:cfq settings` in Codex shows every setting,
explains it and changes it for you. `/cfq setup` goes through the important ones once, `/cfq mode` shows only
what matters for the next run.

There are three levels, and the later one wins:

1. the default
2. your setting for all repositories (global), in `~/.cfq/config.json`
3. the setting for a single repository, in `~/.cfq/repos/<repository>/config.json`

A value that makes no sense is refused.

## All settings

### How cfq works

| Key | Default | Meaning |
|---|---|---|
| `profile` | asked on first use | Which models work: `budget` or `quality`. It is the starting point for `models`. A repository that names one starts from it, without the `models` of the global file |
| `mode` | `session` | How far a run goes: `session` runs one worker at a time until the context is full, `continuous` goes on with several workers and through the queue |
| `parallelScope` | `packages` | Only in continuous mode: `packages` within one plan, `plans` one package per plan, or `both` giving each plan a turn before filling spare slots |
| `maxParallelWorkers` | `2` | Only in continuous mode: how many workers may run at once, across all plans. `1` runs them one after the other |
| `planLeads` | `auto` | Only in continuous mode: `auto` gives longer plans that run side by side a lead of their own, `off` leaves all to the main session |
| `activation` | `standard` | `standard` enables the normal hooks. `passive` leaves other workflows alone until CFQ is explicitly requested |

### Models and limits

| Key | Default | Meaning |
|---|---|---|
| `models` | from the profile | Per tool: who may orchestrate, and the model for searches, for routine, integration and complex work, and for the review |
| `expensive` | `["opus", "fable", "astra"]` | Models that ask before they change code without a plan, or implement one although the profile recommends another; `[]` switches it off |
| `stopAt5hPct` | `85` | Use of the 5-hour limit, in percent, at which no new package starts; `100` uses it up completely |
| `stopAt7dPct` | `95` | The same for the weekly limit. Workers run in parallel only 30 points below both |
| `contextLimit` | `140000` in session mode, `0` in continuous mode | Size of the context, in tokens, at which no new package starts. `0` switches the stop off |

### Languages and readers

| Key | Default | Meaning |
|---|---|---|
| `conversationLevel` | `admin` | Who questions, messages and the goal of a plan are written for: `expert`, `developer`, `admin` (a junior administrator) or `eli5` (no technical background) |
| `language` | `en` | Language of plans, code, comments, documentation and commits |
| `docLanguages` | `[]` | Further languages of the documentation, for example `["de"]`; see [Translations](#translations) |
| `translationFiles` | `*/locales/*`, `*/locale/*`, `*/i18n/*`, `*/lang/*`, `*/translations/*` | Files that hold other languages on purpose, so nobody reports or translates them |

### Rules, checks and files

| Key | Default | Meaning |
|---|---|---|
| `projectRules` | none | Folder with rules for all projects, see [Your own rules](#your-own-rules) |
| `auditEvery` | `50` | Commits after which an audit of the repository is due; `0` switches it off |
| `changelogFile` | `.claude/cfq/changelog.yml` | The changelog in the repository; an empty text switches it off |
| `reportDir` | `~/.cfq/reports` | Folder of the report, only in the global file; for example one that Windows can open |
| `editor` | `vscode` | Editor for the links of the report: `vscode`, `cursor`, `windsurf` and others of the same family; `off` hides them |

## Change settings by command

Sessions use the command `cfq` for this. `--repo` changes only this repository, and the value `default` removes
a setting from its level:

```bash
cfq settings                               # every value and the level it comes from
cfq settings --run                         # only what matters for the next run
cfq set profile quality                    # all repositories
cfq set docLanguages '["de"]' --repo       # this repository
cfq set docLanguages default --repo        # back to the level below
cfq set models.claude.routine sonnet       # a single model
```

Your own terminal does not know `cfq`, because the plugin is installed only inside the tools. If you want to use
it there, clone this repository and link the script into a folder of your `PATH`:

```bash
git clone https://github.com/gumbaldi/magicbox.git ~/magicbox
mkdir -p ~/.local/bin
ln -s ~/magicbox/plugins/cfq/bin/cfq ~/.local/bin/cfq
```

## Usage limits in Claude Code

Claude Code tells the usage limits of your subscription only to the *status line*, the line below the input
field. cfq reads them from copies in `~/.claude/.ctx/`. **Without these copies cfq does not know your limits: it
does not stop at them, and continuous mode runs only one worker at a time.** Codex needs no such step.

1. Save this as `~/.claude/cfq-statusline.py`:

   ```python
   import json, pathlib, subprocess, sys

   text = sys.stdin.read()
   data = json.loads(text)
   folder = pathlib.Path.home() / ".claude" / ".ctx"
   folder.mkdir(parents=True, exist_ok=True)
   (folder / (data["session_id"] + ".json")).write_text(text)

   if sys.argv[1:]:  # you already have a status line: hand the data on to it
       subprocess.run(sys.argv[1:], input=text, text=True)
   else:
       limits = data.get("rate_limits") or {}
       used = [f"{name} {limits[key]['used_percentage']:.0f}%"
               for key, name in (("five_hour", "5h"), ("seven_day", "7d")) if key in limits]
       print(" · ".join([data["model"]["display_name"], *used]))
   ```

2. Add it to `~/.claude/settings.json`. If you already have a status line, put its command behind the script,
   for example `python3 ~/.claude/cfq-statusline.py my-old-command`:

   ```json
   {
     "statusLine": {"type": "command", "command": "python3 ~/.claude/cfq-statusline.py"}
   }
   ```

3. Start a new session, send a message, then type `/cfq`. It now names the 5-hour and the 7-day limit. If it still
   says `usage limits unknown`, your account may not report any, for example when you pay per token.

The newest copy counts, also from another session, because the limits belong to the account.

## Codex sandbox

The queue is in `~/.cfq` (or `$CFQ_HOME`), outside the repositories. In the sandbox `workspace-write`, Codex may
write there only if you add the folder to `~/.codex/config.toml`:

```toml
approvals_reviewer = "auto_review"

[sandbox_workspace_write]
writable_roots = ["/home/<you>/.cfq"]
```

`.git` stays read-only in this sandbox, so Codex asks before every check and commit. `auto_review` answers these
questions without you. `codex exec` cannot ask at all and needs it.

The hooks you approve with `/hooks` show you the profile and mode in force, and make expensive models such as Astra
ask before they change code without a plan. Everything else works without them.

Claude Code asks before it edits files in `~/.cfq`, unless the folder is in `permissions.additionalDirectories`.

## Expensive models

- The first entry in `models.<tool>.orchestrator` is the preferred model for the session that leads. A model listed
  under `expensive` asks before it implements a plan, unless it is the preferred one. Your approval holds for this
  repository and session.
- Expensive models also ask before they change code without a plan: plan it with cfq, or really do it directly?
  Your answer holds for the session. Sonnet, Sol and smaller models do not ask.
- A worker that keeps failing first gets a better brief or a smaller package. Only if that is not the reason, the
  next stronger model takes over for this package. You are told, and the report shows the cost.

To prefer another model in one repository, put it first. This keeps the choice of workers:

```bash
cfq set models.codex.orchestrator '["astra", "sol"]' --repo
```

## Your own rules

If you have rules for all your projects, name their folder. It needs a `README.md` as entry page:

```bash
cfq set projectRules ~/rules
```

Planning reads the chapters that apply and writes what they demand into the plan. The audit checks the whole
repository against them. If a repository pins a version of the rules, or has rules of its own in `CLAUDE.md`,
`AGENTS.md` or a conformance file, those win. cfq works without any such folder.

## Translations

Documentation is written in `language` only, unless you ask for more. With `docLanguages` set to `["de"]`, the
German version of `README.md` is `docs/de/README.md`, and that of `docs/setup.md` is `docs/de/setup.md`. A worker
that changes one of them updates the other. A plan cannot be finished while a translation is missing, unless you
accept that.

## Let another workflow lead

Some projects already have their own way to plan and review. There, set:

```bash
cfq set activation passive --repo
```

From then on cfq stays silent until you call `/pfq`, `/ifq` or `/cfq` yourself. Those calls keep all their checks. Start a
new session afterwards, so that no earlier note of cfq is left in it.
