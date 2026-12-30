# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A Claude Code and Codex plugin **marketplace**, `magicbox` — not application code, not a single plugin. The
root holds only the two marketplace files and monorepo-wide docs; the plugins live below `plugins/`.

## Layout rule

Every plugin lives at `plugins/<name>/`, whichever tools it supports. Each one is fully self-contained
with its own `README.md`, its own `CLAUDE.md` and one manifest per supported tool:

| Tool | Manifest in the plugin | Marketplace file at the root |
|---|---|---|
| Claude Code | `.claude-plugin/plugin.json` | `.claude-plugin/marketplace.json` |
| Codex | `.codex-plugin/plugin.json` | `.agents/plugins/marketplace.json` |

Both marketplace files point to `./plugins/<name>`. Adding a new plugin: create the directory and add an
entry to the marketplace file of each supported tool — nothing else changes at the root.

Plugin-specific conventions, commands, and architecture notes live in `plugins/<name>/CLAUDE.md`,
not here.

## Self-hosting queue

Use the `cfq` plugin for this repository. Plans, notes and settings live under `~/.cfq/repos/magicbox-*/`.
Keep the existing history in `.claude/cfq/changelog.yml`. Legacy repository-local settings and queue
data are outside the tracked plugin.
