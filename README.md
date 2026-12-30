# magicbox

Plugins for the AI coding tools Claude Code and Codex, by gumbaldi.

## Plugins

| Plugin | What it does |
|---|---|
| [`cfq`](plugins/cfq/README.md) | Plans a change together with you, saves the plan, and lets cheaper AI models implement it step by step, with tests and reviews. Claude Code and Codex share the plans. |

## Installation

Claude Code, in a terminal:

```bash
claude plugin marketplace add gumbaldi/magicbox
claude plugin install cfq@magicbox
```

Codex, in a terminal:

```bash
codex plugin marketplace add gumbaldi/magicbox
codex plugin add cfq@magicbox
```

Then start a new session and follow [your first plan](plugins/cfq/README.md#your-first-plan). What you need
beforehand is listed under [Install](plugins/cfq/README.md#install).

## Structure

Every plugin lives in its own directory, `plugins/<name>/`. Its manifests show which tools it supports:
`.claude-plugin/plugin.json` for Claude Code and `.codex-plugin/plugin.json` for Codex. The root holds one
marketplace file for each tool, `.claude-plugin/marketplace.json` and `.agents/plugins/marketplace.json`,
and the docs for the whole repository.

MIT licensed.
