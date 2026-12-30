# Continuous mode

In the default mode `session`, cfq runs one worker at a time and stops when the context of the session is full.
In `continuous` it goes on past that point and can run several workers at once. Use it for long runs without you.

The `cfq` commands on this page run inside a session: ask Claude Code or Codex to run them. For your own terminal,
see [Change settings by command](settings.md#change-settings-by-command).

## Switch it on

Tell cfq, for example: "Use continuous mode in this repository, with up to three workers across packages and
plans." Or by command:

```bash
cfq set mode continuous --repo
cfq set maxParallelWorkers 3 --repo
cfq set parallelScope both --repo
```

| `parallelScope` | What runs at the same time |
|---|---|
| `packages` (default) | Packages of one plan |
| `plans` | One package from each of several plans |
| `both` | Packages of several plans; each plan gets a turn before spare slots are filled |

Then `/ifq resume` works through all plans that are ready. `/ifq 12` stays with plan 12.

You can change this during a run. Workers that are busy finish first; the next round uses the new settings.

## Why fewer workers may run

`maxParallelWorkers` is an upper limit. cfq uses fewer when

- packages build on each other or need the same files, ports or data,
- the usage limits are unknown (see [Usage limits in Claude Code](settings.md#usage-limits-in-claude-code)), or less
  than 30 points are left to the stop: with `stopAt5hPct` at 85, only one worker runs from 55 percent on,
- Claude Code or Codex has fewer free slots.

`/ifq mode` shows the configured and the current number. Every worker has its own working copy. Tests, checks and
commits happen one after the other.

## Context

Continuous mode has no context stop. If you want one, set `contextLimit` to a number of tokens; it then holds in
both modes. The usage limits stop a run in both modes.

## Plan leads

When at least two plans with two or more open packages each run side by side, cfq can give each a *lead*: an agent
that prepares the briefs and reviews the changes of its plan. The main session still starts the workers and makes
the commits. Leads take up worker slots and cost tokens. To do without them:

```bash
cfq set planLeads off --repo
```

## Order of packages and choice of worker

In a plan, each package can say what it needs and how hard it is:

```markdown
### 03 Connect the storage adapter (M)
Worker: integration medium
Needs: 01, 02
```

- `Needs` names packages of the same plan whose result is required. Packages without it may run at the same time.
- `Worker` is `routine` for a known change with a direct test, `integration` for interfaces or stored state, and
  `complex` for conditions that affect each other. `low`, `medium` or `high` sets how long the model thinks.

A plan names no models, because it can move between Claude Code and Codex. Each tool picks its own from the
settings, and the orchestrator may adjust the choice.

## Look ahead and stop

```bash
cfq next                 # what would run next, without starting it
cfq next 12 --limit 2    # only plan 12, at most two packages
cfq stop 12              # release plan 12
cfq stop                 # release every plan of this session
```
