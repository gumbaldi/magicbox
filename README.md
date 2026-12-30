# magicbox

gumbaldi's plugins for Claude Code and Codex.

## Installation

```
/plugin marketplace add gumbaldi/magicbox
```

For Claude Code, install `cfq@magicbox` from the marketplace. For Codex, follow the [installation and upgrade instructions](claude/plugins/cfq/README.md#install).

## Plugins

| Plugin | Directory | Purpose |
|---|---|---|
| `cfq` | [`claude/plugins/cfq/`](claude/plugins/cfq/README.md) | Plan with goals, park the plan, let an orchestrator hand the packages to cheaper workers — one queue for Claude Code and Codex |

## Structure

The root holds `.claude-plugin/marketplace.json` and monorepo-wide docs; below it, one directory per
AI provider — `claude/` for Claude Code, `codex/` for Codex/GPT, `generic/` for provider-neutral
skill sources adapted by hand when adopted for a provider. Only directories with content exist.
Claude Code plugins live at `claude/plugins/<name>/`, each with its own `.claude-plugin/plugin.json`.

MIT licensed.
