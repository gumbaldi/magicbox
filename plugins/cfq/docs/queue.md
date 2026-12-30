# The queue

Plans are saved in `~/.cfq`, outside your repositories. Claude Code and Codex use the same queue.

The `cfq` commands on this page run inside a session: ask Claude Code or Codex to run them. For your own terminal,
see [Change settings by command](settings.md#change-settings-by-command).

## Numbers, order and changelog

Every plan has a number, for example `012-2026-12-22-delete-own-notes`. All commands take the number alone:
`/ifq 12`. Numbering continues from the repository's existing history.

When a plan builds on another one, it says so below its title, and `ifq` refuses to start it too early:

```markdown
# Share notes
After: 012-2026-12-22-delete-own-notes
```

When a plan is finished, cfq puts an entry on top of `.claude/cfq/changelog.yml`: number, branch, dates, and
one line per package. That is a commit of its own. Older entries keep their original format.
Every commit of a package also ends with a line such as `Cfq-Package: 012-2026-12-22-delete-own-notes/01`.
It shows later why a line of code exists, and the queue can be repaired from it.

Every package is committed and pushed on its own. You can stop after each one and go on later, also in the other
tool.

## Notes for later

What comes up while planning, implementing or in an audit, but does not belong to the plan, is written into
the inbox of the repository and not changed on the way. Every note says what was found where, what happens if
nobody acts, and which plan it comes from. The report at the end of a plan lists them. `pfq` without a wish
offers them for planning, checks first whether they still hold, and deletes what is done.

## When the queue is broken

A crash, a rewritten branch or a moved folder can leave the queue and Git with different stories. Ask `cfq`
to repair it, or run this in the repository. The first command only looks and tells you what it would do:

```bash
cfq repair
cfq repair --apply
```

It rebuilds a lost state from the commits, finds packages that were committed but not recorded, follows a
rewritten branch, and frees plans whose working copy is gone. What only you can decide it names, such as a
commit that no longer exists. After moving a repository it offers to take over its former queue. Unreadable
files are kept with the ending `.broken`.

## Update cfq

Claude Code:

```bash
claude plugin marketplace update magicbox
claude plugin update cfq@magicbox
```

If you installed cfq for single projects, run the second command in each of them with `--scope project`.

Codex:

```bash
codex plugin marketplace upgrade magicbox
codex plugin add cfq@magicbox
```

Then start new sessions. If Codex asks for it, approve the changed hooks with `/hooks`. If you use both tools, update both: they read the same settings.

### Coming from an older version

- **Before 1.1.0:** the values of `mode` were called `budget` and `performance`. They still work and mean `session`
  and `continuous`.
- **`cfq2`:** finish active sessions, then remove `cfq2@magicbox` wherever it is installed. Plans, history and
  settings stay. Never enable both plugins together.
- **Before 0.61.0**, with the queue inside the repository: finish open batches with the old version first. `/cfq
  setup` offers your old settings. `cfq repair` finds open notes of the old queue, and `cfq repair --apply` copies
  them into the inbox; the originals stay unchanged.
