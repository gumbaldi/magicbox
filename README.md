# magicbox

gumbaldi's plugins for Claude Code and Codex.

## Installation

```
/plugin marketplace add gumbaldi/magicbox
```

For Claude Code, install `cfq@magicbox` from the marketplace. For Codex, follow the [installation and upgrade instructions](plugins/cfq/README.md#install).

## Plugins

| Plugin | Directory | Purpose |
|---|---|---|
| `cfq` | [`plugins/cfq/`](plugins/cfq/README.md) | Plan with goals, park the plan, let an orchestrator hand the packages to cheaper workers — one queue for Claude Code and Codex |

## Structure

Every plugin lives in its own directory, `plugins/<name>/`. Its manifests show which tools it supports:
`.claude-plugin/plugin.json` for Claude Code and `.codex-plugin/plugin.json` for Codex. The root holds one
marketplace file for each tool, `.claude-plugin/marketplace.json` and `.agents/plugins/marketplace.json`,
and the docs for the whole repository.

MIT licensed.
