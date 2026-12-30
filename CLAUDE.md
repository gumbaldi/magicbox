# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A Claude Code and Codex plugin **marketplace**, `magicbox` — not application code, not a single plugin. The
root holds only `.claude-plugin/marketplace.json` and monorepo-wide docs; below it, one directory per
AI provider.

## Layout rule

One directory per AI provider — `claude/` for Claude Code, `codex/` for Codex/GPT, `generic/` for
provider-neutral skill sources that are adapted by hand when they are adopted for a provider. Only
directories that have content exist; there are no empty placeholders and no generator.

`.github/workflows/` at the repo root holds per-plugin CI, path-filtered so each plugin's workflow
only runs when that plugin's own files change.

Claude Code plugins live at `claude/plugins/<name>/`, one directory per plugin, each fully
self-contained with its own `.claude-plugin/plugin.json`, its own `README.md`, and its own
`CLAUDE.md`. The root `marketplace.json` lists each of them with
`"source": "./claude/plugins/<name>"`. A plugin that also runs in Codex adds a
`.codex-plugin/plugin.json` and an entry in the root `.agents/plugins/marketplace.json`. Adding a new
plugin: create the directory, add the marketplace entry — nothing else changes at the root. Loose
skills for other providers would live at `<provider>/skills/`.

Plugin-specific conventions, commands, and architecture notes live in `claude/plugins/<name>/CLAUDE.md`,
not here.

## Self-hosting queue

Use the `cfq` plugin for this repository. Plans, notes and settings live under `~/.cfq/repos/magicbox-*/`.
Keep the existing history in `.claude/cfq/changelog.yml`. Legacy repository-local settings and queue
data are outside the tracked plugin.
