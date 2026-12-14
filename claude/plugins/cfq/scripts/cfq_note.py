#!/usr/bin/env python3
# Usage: cfq_note.py plan <repo-root> <slug> <body-file|-> [--framework] [--batch <name>]
#        cfq_note.py todo <repo-root> <slug> <body-file|-> [--batch <name>]
#        cfq_note.py followup <repo-root> --batch <name> <item> [<item>...]
#        cfq_note.py close <repo-root> <entry>... --reason <text>
#        cfq_note.py import <repo-root>
#        cfq_note.py list <repo-root> [--text | --overview | --detail]
#        cfq_note.py sweep <repo-root> [--apply] [--text] [--stale-days N] [--timeout S]
#                           [--close <filename>]...
#        cfq_note.py todos <repo-root>
#        cfq_note.py snooze <repo-root> <entry> --until YYYY-MM-DD
#        cfq_note.py schedule <repo-root>
"""Writes a `plan/` or `todo/` queue entry: `<repo>/.claude/cfq/{plan,todo}/<today>-<slug>.md`.

Date, slug normalisation and target directory are convention, not judgement -- the caller
supplies only the title (raw, pre-normalisation) and the body text. Never appends or overwrites
an existing entry; the caller picks a different slug instead. `<body-file>` may be `-`, in which
case the body is read from stdin instead -- the documented default (see references/queue-entries.md),
since a body written to a temp file first can be blocked by a write-guard hook that only allows
writes under `.claude/cfq/`. An empty stdin body fails with `EMPTY_BODY`; the file form is
unchanged.

`_write_entry()` (shared by `plan` and `todo`) also repairs two writer defects:
a slug carrying a leading `YYYY-MM-DD-` prefix (repeated, too -- e.g. copied from another entry's
filename) has it stripped before normalising, and a body whose first non-empty line doesn't open
with `# ` gets a `# <Title>` derived from the slug prepended, with a stderr warning naming it --
never rejected.

Origin ledger: `plan`/`todo` also append `{kind, file, title, at, phase, framework}`
to the origin batch's `report.json` `notes` list, at zero model-token cost. The batch is the
explicit `--batch`, else the batch the repo lock
holds for `CLAUDE_CODE_SESSION_ID`; looked up in `impl/` then `impl/done/`. `phase` is the lowest
open phase file, `null` when none is left. Nothing resolves, no `report.json` -> nothing recorded
(never created); an unknown `--batch` warns once on stderr. The exit code never changes.

`followup <repo-root> --batch <name> <item>...` collects a batch's open points in one `plan/` entry,
`<today>-follow-ups-<batch>.md`. Each item becomes one single-line bullet at the end of its
`## Finding` section; an item the entry already holds is not repeated, and once the entry is closed
the next call starts a new one. Only the creating call is recorded in the origin ledger; every call
that writes syncs the portal. Prints the entry's path; `WRITE_FAILED` when it cannot be written.

`close <repo-root> <entry>... --reason <text>` is the `plan/` inbox's other close path, for an
entry whose fix landed incidentally rather than through `park --from-plan`: `<entry>` (repeatable,
one call closes several with the same reason) is a filename or path inside
`<repo-root>/.claude/cfq/plan/` -- anything outside `plan/` fails `INVALID_PATH`, a missing entry
fails `NOT_FOUND`. It appends a `## Closed` section (date + reason) to the entry and moves it into
`plan/done/`, creating that directory if absent; when `plan/done/` already holds a file of that
name the entry is archived as `<name>-2.md` (then `-3`, ...) via `free_archive_path()`, never
overwriting. Never touches `todo/` -- `note sweep --close`
stays the only todo closer.

`plan --framework` is for findings about cfq itself rather than the repo under work: it always
writes into the global framework inbox (`$HOME/.claude/cfq/framework-inbox/`) unless
the target repo is `frameworkRepo` itself, in which case it writes the ordinary `plan/` entry --
no session ever writes into a second repo. `import <repo-root>` is the inverse, run inside the
framework repo: it moves every inbox entry into that repo's own `plan/`, and is a no-op unless
`<repo-root>` is `frameworkRepo`.

`list <repo-root>` renders the `plan/` inbox without consuming it -- one record per
`plan/*.md` (non-recursive, so `plan/done/` is never listed), sorted by filename ascending, which
is already oldest-first given the `<YYYY-MM-DD>-<slug>.md` naming. `--from-plan` on `cfq park` is
the inbox's other half: it consumes the entry `list` showed. `--overview` (mutually exclusive with
`--text`/`--detail`) is the one-line-per-topic block `pfq`/`ifq` print verbatim at session start:
date + title only, no excerpt. In `frameworkRepo` it additionally lists the global framework
inbox's still-unimported entries, tagged `framework` and counted separately in the header --
elsewhere those entries are never written into `plan/` in the first place, so there is nothing
extra to show. `--detail` (also mutually exclusive with `--text`/`--overview`) is the richer,
per-entry block `pfq` prints when the session's topic draws on inbox entries: same header line as
`--overview`, then per entry the date/title line, the entry's absolute path, and the first
paragraph of its body (wrapped, capped) -- so the user sees what each entry is actually about, not
just its title. Unlike `--overview`, it never folds the framework inbox in -- `pfq` only ever shows
this for the repo's own inbox. Read-only either way: it never imports and never moves anything.

`sweep <repo-root>` runs every `todo/*.md` card's `check:` line (first match wins; further
`check:` lines are counted into `extraChecks` and never executed) and classifies each card
`green`/`red`/`unresolvable`/`manual` -- a bare call only reports, `--apply` additionally moves the
`green` cards into `todo/done/`, re-running the checks rather than trusting an earlier report
(same read/write split as `batch verify`/`batch recover`). Exit `127` is `unresolvable` rather than
`red`; a `red`/`unresolvable` card older than `--stale-days` (default 30, from the filename's
`YYYY-MM-DD` prefix) is additionally marked `stale`. `--close <filename>` (repeatable) moves a
named card regardless of its state -- the sanctioned explicit path for a card with no `check:`
line, replacing a hand-`mv`. Never touches `plan/`.

A new `todo` entry needs a `check:` line or a `due:` line; a body with neither is refused with
`TODO_NEEDS_CHECK_OR_DUE` and nothing is written. `todos <repo-root>` is read-only: it prints, as
JSON, how many `todo/*.md` entries are waiting, snoozed (a `due:` date later than today), stale
(waiting for `todoStaleDays` days or more) and unscheduled (neither `check:` nor `due:`), plus the
oldest waiting entry and the next due date; `todo/done/` is never read. `snooze <repo-root> <entry>
--until YYYY-MM-DD` sets the entry's `due:` line (replacing an existing one) to a date after today.
`schedule <repo-root>` is the one-time rewrite for older entries: every entry with neither line gets
`due: <today + todoStaleDays days>`.
"""

import argparse
import json
import os
import pathlib
import re
import subprocess
import sys
from datetime import date, timedelta

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from cfq_lib import errors, render  # noqa: E402
from cfq_lib import paths as cfq_lib_paths  # noqa: E402
from cfq_lib import phase_state  # noqa: E402
from cfq_lib import portal_hook  # noqa: E402
from cfq_lib import proc as cfq_lib_proc  # noqa: E402
from cfq_lib import text as cfq_lib_text  # noqa: E402
from cfq_lib import todo_entries  # noqa: E402
from cfq_lib.todo_entries import CHECK_RE, DUE_RE  # noqa: E402
from cfq_lib.env import home_dir  # noqa: E402

PROG = "cfq_note.py"

TARGET_DIR = {
    "plan": cfq_lib_paths.plan_dir,
    "todo": cfq_lib_paths.todo_dir,
}


DATE_PREFIX_RE = re.compile(r"^\d{4}-\d{2}-\d{2}-")


def normalise_slug(raw):
    s = raw.lower().encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[\s_]+", "-", s)
    s = re.sub(r"[^a-z0-9-]", "", s)
    s = re.sub(r"-+", "-", s)
    return s.strip("-")


def _strip_date_prefixes(raw_slug):
    """Strips a leading `YYYY-MM-DD-` from the slug, repeated -- a caller may pass an
    already-dated slug (e.g. copied from another entry's filename) more than once, which would
    otherwise double up in the written filename."""
    s = raw_slug
    while DATE_PREFIX_RE.match(s):
        s = DATE_PREFIX_RE.sub("", s, count=1)
    return s


def _derive_title(slug):
    """Hyphens -> spaces, first letter upper-cased -- the fallback title for a body with no `# `
    heading, derived from the already-normalised slug so it matches the written filename."""
    title = slug.replace("-", " ")
    return title[:1].upper() + title[1:] if title else title


def _ensure_title(body_text, slug):
    """A body whose first non-empty line doesn't open with `# ` gets a derived title prepended,
    with a stderr warning naming it -- never rejected. Fix for the malformed inbox entry
    `2026-09-23-2026-09-23-notification-dialog-focus-not-restored-on-close.md`, whose body had no
    `# ` title and showed "## Finding" as its inbox title instead."""
    first_nonempty = ""
    for line in body_text.splitlines():
        if line.strip():
            first_nonempty = line.strip()
            break
    if first_nonempty.startswith("# "):
        return body_text

    title = _derive_title(slug)
    print(
        f"warning: note body has no `# ` title -- derived '# {title}' from the slug",
        file=sys.stderr,
    )
    return f"# {title}\n\n{body_text}"


def _inbox_dir():
    # Not a repo-local path -- outside every repo, next to repos.json/settings.json/state.json --
    # so it does not belong in cfq_lib/paths.py (repo-local path helpers only).
    return home_dir() / ".claude" / "cfq" / "framework-inbox"


def _resolve_framework_repo():
    """Reads `frameworkRepo` through the ordinary settings chain (global tier + env override).
    Empty means no framework repo is configured."""
    val = cfq_lib_proc.cfq_run("settings", "get", "frameworkRepo").stdout.strip()
    return val or None


def _is_framework_repo(repo, framework_repo):
    if not framework_repo:
        return False
    return os.path.realpath(repo) == os.path.realpath(framework_repo)


def _write_entry(target_dir, raw_slug, body_text):
    """Shared tail for every `note` subcommand that lands a file in `plan/` or `todo/`: strip a
    repeated date prefix off the slug, normalise it, build `<today>-<slug>.md`, refuse an existing
    target, ensure the body carries a `# ` title, write, print the path. One place decides where a
    card lands -- callers never reimplement this."""
    slug = normalise_slug(_strip_date_prefixes(raw_slug))
    if not slug:
        errors.fail("INVALID_SLUG", detail=f"slug normalises to the empty string: '{raw_slug}'")
        return

    target_dir = pathlib.Path(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / f"{date.today().isoformat()}-{slug}.md"

    if target.exists():
        errors.fail("EXISTS", detail=str(target))
        return

    target.write_text(_ensure_title(body_text, slug))
    print(str(target))
    return target


def _batch_dir(repo, name):
    """The batch directory called `name` in `impl/`, then `impl/done/`; `None` when neither
    exists. A name that is not a bare directory name never resolves."""
    if not name or name != os.path.basename(name) or name.startswith("."):
        return None
    for root in (cfq_lib_paths.impl_dir(repo), cfq_lib_paths.impl_done_dir(repo)):
        d = pathlib.Path(root) / name
        if d.is_dir():
            return d
    return None


def _lock_batch(repo):
    """The batch named by the repo lock, when the lock belongs to this session; else `None`."""
    sid = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    if not sid:
        return None
    try:
        data = json.loads(pathlib.Path(cfq_lib_paths.lockfile(repo)).read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("session_id") != sid:
        return None
    return data.get("batch") or None


def _origin_batch_dir(repo, explicit=None):
    """Resolves the batch an entry came from: explicit `--batch`, then the batch the lock holds
    for this session. `None` when
    nothing resolves. An explicit name that names no batch warns once on stderr."""
    if explicit:
        d = _batch_dir(repo, explicit)
        if d is None:
            print(f"warning: --batch {explicit}: no such batch -- entry not linked", file=sys.stderr)
        return d
    return _batch_dir(repo, _lock_batch(repo))


def _entry_title(path):
    for line in pathlib.Path(path).read_text().splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return ""


def _record_note(repo, kind, written, framework=False, explicit=None):
    """Appends the written entry to its origin batch's report.json `notes` ledger. Never creates
    report.json, never raises, never changes the verb's exit code. Returns whether it recorded."""
    try:
        batch_dir = _origin_batch_dir(repo, explicit=explicit)
        if batch_dir is None:
            return False
        report = batch_dir / "report.json"
        if not report.is_file():
            return False
        data = json.loads(report.read_text())
        if not isinstance(data, dict):
            return False
        try:
            open_phase = phase_state.next_pending(batch_dir)
        except phase_state.PhaseStateError:
            open_phase = None
        notes = data.get("notes")
        if not isinstance(notes, list):
            notes = []
        notes.append({
            "kind": kind,
            "file": pathlib.Path(written).name,
            "title": _entry_title(written),
            "at": render.now_iso(),
            "phase": open_phase,
            "framework": bool(framework),
        })
        data["notes"] = notes
        render.write_json(str(report), data)
        return True
    except (OSError, ValueError) as exc:
        print(f"warning: could not record the entry in the batch ledger: {exc}", file=sys.stderr)
        return False


def _read_body(body_file_arg):
    """Reads the body from stdin when `body_file_arg == "-"`, otherwise from the named file.
    Returns `None` after already calling `errors.fail()` (and exiting) on failure -- the `None`
    return is unreachable in practice, kept only so the caller's `if body_text is None: return`
    guard reads the same as every other early-exit in this file."""
    if body_file_arg == "-":
        body_text = sys.stdin.read()
        if not body_text:
            errors.fail("EMPTY_BODY", detail="stdin body was empty")
            return None
        return body_text

    body_file = pathlib.Path(body_file_arg)
    if not body_file.is_file():
        errors.fail("NO_SUCH_FILE", detail=f"no such body file: {body_file}")
        return None
    return body_file.read_text()


def cmd_note(args, kind):
    body_text = _read_body(args.body_file)
    if body_text is None:
        return

    # False only for `plan --framework` writing into the global framework inbox -- an entry that
    # never lands in this repo's own queue, so there is nothing here for that repo's portal to
    # resync over.
    wrote_to_repo = True
    if kind == "plan" and getattr(args, "framework", False):
        framework_repo = _resolve_framework_repo()
        if _is_framework_repo(args.repo, framework_repo):
            target_dir = TARGET_DIR[kind](args.repo)
        else:
            target_dir = _inbox_dir()
            wrote_to_repo = False
    else:
        target_dir = TARGET_DIR[kind](args.repo)

    if kind == "todo":
        # Same detectors, same line.strip() treatment, that _sweep_card and `todos` apply -- so
        # the refusal fires on exactly the lines they would read, never a second regex that drifts.
        stripped = [line.strip() for line in body_text.splitlines()]
        if not any(CHECK_RE.match(ln) or DUE_RE.match(ln) for ln in stripped):
            errors.fail(
                "TODO_NEEDS_CHECK_OR_DUE",
                detail="a todo entry needs a `check: <command>` line or a `due: YYYY-MM-DD` line",
            )
            return

    written = _write_entry(target_dir, args.slug, body_text)

    recorded = written is not None and _record_note(
        args.repo, kind, written, framework=not wrote_to_repo, explicit=args.batch,
    )

    if wrote_to_repo or recorded:
        portal_hook.sync(args.repo)


def _plan_entry_path(repo, entry):
    """Resolves `<entry>` against `<repo>/.claude/cfq/plan/` -- an absolute path is taken as
    given, anything else (a bare filename or a relative path) is joined onto `plan/` -- and
    requires the result to land under `plan/` itself. Returns the resolved path, or `None` when it
    falls outside `plan/`.

    (verbatim in spirit) containment check duplicated from `cfq_park.py`'s `_consume_plan_entry()`
    -- duplicated rather than imported, since scripts call each other through `bin/cfq <noun>`,
    never by a direct cross-script import (CLAUDE.md's Commands section), and `cfq_park.py` is
    outside this phase's Affected Files."""
    plan_root = pathlib.Path(cfq_lib_paths.plan_dir(repo)).resolve(strict=False)
    raw = pathlib.Path(entry)
    candidate = (raw if raw.is_absolute() else plan_root / raw).resolve(strict=False)
    try:
        candidate.relative_to(plan_root)
    except ValueError:
        return None
    return candidate


def free_archive_path(done_dir, name):
    """`done_dir / name` when that path is free, else the first free `<stem>-<n><suffix>` for
    n = 2, 3, ... -- an archived file is never overwritten."""
    done_dir = pathlib.Path(done_dir)
    dest = done_dir / name
    if not dest.exists():
        return dest
    stem, suffix = pathlib.Path(name).stem, pathlib.Path(name).suffix
    n = 2
    while (done_dir / f"{stem}-{n}{suffix}").exists():
        n += 1
    return done_dir / f"{stem}-{n}{suffix}"


def cmd_close(args):
    plan_root = pathlib.Path(cfq_lib_paths.plan_dir(args.repo)).resolve(strict=False)
    done_dir = plan_root / "done"

    closed = []
    for raw_entry in args.entries:
        target = _plan_entry_path(args.repo, raw_entry)
        if target is None:
            errors.fail("INVALID_PATH", detail=f"not inside plan/: {raw_entry}")
            return
        if not target.is_file():
            errors.fail("NOT_FOUND", detail=f"no such plan entry: {target}")
            return

        body = target.read_text()
        if not body.endswith("\n"):
            body += "\n"
        body += f"\n## Closed\n\n{date.today().isoformat()} -- {args.reason}\n"
        target.write_text(body)

        done_dir.mkdir(parents=True, exist_ok=True)
        dest = free_archive_path(done_dir, target.name)
        os.replace(str(target), str(dest))
        closed.append(str(dest))

    portal_hook.sync(args.repo)
    print(render.dump_json({"status": "OK", "closed": closed}))


def cmd_import(args):
    repo = args.repo
    framework_repo = _resolve_framework_repo()
    if not _is_framework_repo(repo, framework_repo):
        print(render.dump_json({"status": "OK", "imported": [], "skipped": "not frameworkRepo"}))
        return

    inbox = _inbox_dir()
    entries = sorted(inbox.glob("*.md")) if inbox.is_dir() else []

    imported = []
    import_errors = []
    if entries:
        target_dir = pathlib.Path(cfq_lib_paths.plan_dir(repo))
        target_dir.mkdir(parents=True, exist_ok=True)
        for entry in entries:
            target = target_dir / entry.name
            if target.exists():
                import_errors.append(str(target))
                continue
            os.replace(str(entry), str(target))
            imported.append(str(target))

    result = {"status": "OK", "imported": imported}
    if import_errors:
        result["errors"] = import_errors
    if imported:
        portal_hook.sync(repo)
    print(render.dump_json(result))


FILENAME_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})-(.+)\.md$")
EXCERPT_MAX = 200


def _truncate(text, max_len):
    if len(text) <= max_len:
        return text
    return text[:max_len].rsplit(" ", 1)[0].rstrip(" .,;:-") + "…"


def _parse_plan_entry(path):
    """One inbox record: absolute path, filename, date/slug parsed from the filename, the title
    (first `# ` heading, falling back to the first non-empty line) and a short excerpt (the next
    two non-empty body lines after the title, truncated to ~200 chars with an ellipsis)."""
    m = FILENAME_RE.match(path.name)
    entry_date, slug = (m.group(1), m.group(2)) if m else ("", path.stem)

    lines = path.read_text().splitlines()

    title = ""
    title_idx = -1
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("# "):
            title = stripped[2:].strip()
            title_idx = i
            break
    if title_idx == -1:
        for i, line in enumerate(lines):
            if line.strip():
                title = line.strip()
                title_idx = i
                break

    body_lines = []
    for line in lines[title_idx + 1:]:
        if line.strip():
            body_lines.append(line.strip())
            if len(body_lines) == 2:
                break

    return {
        "path": str(path),
        "filename": path.name,
        "date": entry_date,
        "slug": slug,
        "title": title,
        "excerpt": _truncate(" ".join(body_lines), EXCERPT_MAX),
    }


def cmd_list(args):
    plan_dir = pathlib.Path(TARGET_DIR["plan"](args.repo))
    entries = (
        [_parse_plan_entry(f) for f in sorted(plan_dir.glob("*.md"))]
        if plan_dir.is_dir()
        else []
    )

    if args.overview:
        _print_overview(args, entries)
        return

    if args.detail:
        _print_detail(args, entries)
        return

    if not args.text:
        print(render.dump_json(entries))
        return

    if not entries:
        print("No planning requests waiting in the queue.")
        return

    for entry in entries:
        parts = [entry["date"], entry["title"]]
        if entry["excerpt"]:
            parts.append(entry["excerpt"])
        print("  ".join(parts))


def _print_overview(args, entries):
    """The one-line-per-topic block `pfq`/`ifq` print verbatim at session start: date + title
    only, no excerpt. Read-only -- never imports, never moves anything. `frameworkRepo` is
    resolved only here, never on the plain `list`/`--text` paths, so those gain no extra
    `settings get` subprocess."""
    framework_entries = []
    if _is_framework_repo(args.repo, _resolve_framework_repo()):
        inbox = _inbox_dir()
        if inbox.is_dir():
            framework_entries = [_parse_plan_entry(f) for f in sorted(inbox.glob("*.md"))]

    total = len(entries) + len(framework_entries)
    if total == 0:
        print("INBOX  empty")
        return

    header = f"INBOX  {total} entries"
    if framework_entries:
        header += f" · {len(framework_entries)} framework not imported"
    print(header)

    rows = [[e["date"], e["title"]] for e in entries]
    rows += [[e["date"], e["title"], "framework"] for e in framework_entries]
    for line in cfq_lib_text.table(rows):
        print(line)


def _first_paragraph(body_text):
    """Excerpt rule for `--detail`: drop every line starting with `#` (the title and any `##`
    subheading), then take the first run of non-empty lines that remains -- the first paragraph,
    whether it follows a `## Finding` heading or is just the plain text after the title. Returns
    `""` for a title-only/empty body, never raises."""
    non_heading = [line for line in body_text.splitlines() if not line.strip().startswith("#")]
    para = []
    for line in non_heading:
        stripped = line.strip()
        if stripped:
            para.append(stripped)
        elif para:
            break
    return " ".join(para)


def _print_detail(args, entries):
    """The richer, per-entry block `pfq` prints when the session's topic draws on inbox entries --
    same header line `_print_overview` uses, then per entry: the date/title line, the entry's
    absolute path, and the first paragraph of its body (`_first_paragraph`), wrapped at width 68
    with a 4-space indent and capped at 4 lines (`cfq_lib_text.wrap`'s `max_lines`, same helper
    `cfq_brief.render_overview` uses for the goal). A blank line separates entries. Unlike
    `_print_overview`, the framework inbox is never folded in here -- `pfq` only ever shows this
    for the repo's own inbox. Read-only, like `_print_overview`."""
    if not entries:
        print("INBOX  empty")
        return

    print(f"INBOX  {len(entries)} entries")
    for i, entry in enumerate(entries):
        if i > 0:
            print()
        print(f"  {entry['date']}  {entry['title']}")
        print(f"    {entry['path']}")
        excerpt = _first_paragraph(pathlib.Path(entry["path"]).read_text())
        for line in cfq_lib_text.wrap(excerpt, width=68, indent="    ", max_lines=4):
            print(line)


DEFAULT_STALE_DAYS = 30
DEFAULT_TIMEOUT = 30
CARD_STATES = ("green", "red", "unresolvable", "manual")


def _card_age_days(entry_date, path):
    """Days since the card's filename date prefix; falls back to the file's mtime when the
    filename carries no parseable `YYYY-MM-DD` prefix."""
    d = None
    if entry_date:
        try:
            d = date.fromisoformat(entry_date)
        except ValueError:
            d = None
    if d is None:
        d = date.fromtimestamp(path.stat().st_mtime)
    return (date.today() - d).days


def _run_check(cmd, repo_root, timeout):
    """Runs one `check:` command with cwd set to the repo root. Only the exit code matters --
    captured stdout/stderr is never part of the record. Returns (exit_code, state, reason)."""
    try:
        result = subprocess.run(
            ["bash", "-c", cmd], cwd=str(repo_root), capture_output=True, timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return None, "red", "timeout"
    if result.returncode == 0:
        return 0, "green", ""
    if result.returncode == 127:
        return 127, "unresolvable", ""
    return result.returncode, "red", f"exit {result.returncode}"


def _sweep_card(path, repo_root, timeout, stale_days):
    entry = _parse_plan_entry(path)  # (verbatim) title/date parsing, shared with `note list`

    checks = []
    for line in path.read_text().splitlines():
        m = CHECK_RE.match(line.strip())
        if m:
            checks.append(m.group(1))

    age_days = _card_age_days(entry["date"], path)
    record = {
        "file": entry["filename"],
        "title": entry["title"],
        "state": "manual",
        "check": checks[0] if checks else "",
        "exit": None,
        "reason": "",
        "ageDays": age_days,
        "stale": False,
        "moved": False,
        "extraChecks": max(0, len(checks) - 1),
        "error": "",
    }

    if checks:
        exit_code, state, reason = _run_check(checks[0], repo_root, timeout)
        record["exit"] = exit_code
        record["state"] = state
        record["reason"] = reason
        if state in ("red", "unresolvable") and age_days >= stale_days:
            record["stale"] = True

    return record


def _sweep_text(result):
    cards = [c for c in result["cards"] if c["state"] in CARD_STATES]
    if not cards:
        print("No todo cards waiting in the queue.")
        return

    order = {"green": 0, "unresolvable": 1, "red": 2, "manual": 3}

    def sort_key(c):
        bucket = order[c["state"]]
        # Red is sorted oldest-first within its own bucket -- the actionable end stays on top.
        return (bucket, -c["ageDays"] if c["state"] == "red" else 0)

    for c in sorted(cards, key=sort_key):
        parts = [c["state"], c["title"] or c["file"]]
        if c["stale"]:
            parts.append("stale?")
        print("  ".join(parts))


def cmd_sweep(args):
    repo_root = pathlib.Path(args.repo).resolve()
    todo_dir = pathlib.Path(cfq_lib_paths.todo_dir(str(repo_root)))
    done_dir = todo_dir / "done"

    card_paths = sorted(todo_dir.glob("*.md")) if todo_dir.is_dir() else []
    found_names = {p.name for p in card_paths}
    close_names = list(dict.fromkeys(args.close))

    counts = {"green": 0, "red": 0, "unresolvable": 0, "manual": 0, "moved": 0, "errors": 0}
    records = []

    for card_path in card_paths:
        record = _sweep_card(card_path, repo_root, args.timeout, args.stale_days)
        counts[record["state"]] += 1

        should_move = (
            card_path.name in close_names
            or (args.apply and record["state"] == "green")
        )
        if should_move:
            target = done_dir / card_path.name
            if target.exists():
                record["error"] = f"EXISTS: {target}"
                counts["errors"] += 1
            else:
                done_dir.mkdir(parents=True, exist_ok=True)
                os.replace(str(card_path), str(target))
                record["moved"] = True
                counts["moved"] += 1

        records.append(record)

    for name in close_names:
        if name not in found_names:
            counts["errors"] += 1
            records.append({
                "file": name, "title": "", "state": "", "check": "", "exit": None,
                "reason": "", "ageDays": None, "stale": False, "moved": False,
                "extraChecks": 0, "error": "NO_SUCH_FILE",
            })

    result = {
        "status": "OK",
        "repo": str(repo_root),
        "applied": bool(args.apply),
        "staleDays": args.stale_days,
        "cards": records,
        "counts": counts,
    }

    if counts["moved"]:
        portal_hook.sync(str(repo_root))

    if args.text:
        _sweep_text(result)
    else:
        print(render.dump_json(result))


DEFAULT_TODO_STALE_DAYS = 30


def _todo_stale_days(repo_root):
    try:
        days = int(cfq_lib_proc.settings_get(repo_root, "todoStaleDays"))
    except (ValueError, OSError):
        return DEFAULT_TODO_STALE_DAYS
    return days if days >= 1 else DEFAULT_TODO_STALE_DAYS


def _todo_paths(repo_root):
    todo_dir = pathlib.Path(cfq_lib_paths.todo_dir(str(repo_root)))
    return sorted(todo_dir.glob("*.md")) if todo_dir.is_dir() else []


def cmd_todos(args):
    repo_root = pathlib.Path(args.repo).resolve()
    today = date.today()
    records = [todo_entries.parse(p, today) for p in _todo_paths(repo_root)]
    print(render.dump_json(todo_entries.summarize(records, _todo_stale_days(repo_root))))


def cmd_snooze(args):
    repo_root = pathlib.Path(args.repo).resolve()
    todo_dir = pathlib.Path(cfq_lib_paths.todo_dir(str(repo_root)))
    try:
        until = date.fromisoformat(args.until)
    except ValueError:
        errors.fail("INVALID_DATE", detail=f"not a date (YYYY-MM-DD): {args.until}")
        return
    if until <= date.today():
        errors.fail("INVALID_DATE", detail=f"{args.until} is not later than today")
        return
    entry = pathlib.Path(args.entry)
    target = todo_dir / entry.name
    if entry.parent != pathlib.Path(".") and entry.resolve().parent != todo_dir.resolve():
        errors.fail("NO_SUCH_FILE", detail=f"not an entry inside todo/: {args.entry}")
        return
    if not target.is_file():
        errors.fail("NO_SUCH_FILE", detail=str(target))
        return

    lines = target.read_text().split("\n")
    new_line = f"due: {until.isoformat()}"
    for i, line in enumerate(lines):
        if DUE_RE.match(line.strip()):
            lines[i] = new_line
            break
    else:
        while lines and not lines[-1].strip():
            lines.pop()
        lines += ["", new_line, ""]
    target.write_text("\n".join(lines))
    print(render.dump_json({"file": target.name, "due": until.isoformat()}))
    portal_hook.sync(str(repo_root))


def cmd_schedule(args):
    repo_root = pathlib.Path(args.repo).resolve()
    due = (date.today() + timedelta(days=_todo_stale_days(repo_root))).isoformat()
    scheduled = []
    for path in _todo_paths(repo_root):
        text = path.read_text()
        stripped = [line.strip() for line in text.splitlines()]
        if any(CHECK_RE.match(ln) or DUE_RE.match(ln) for ln in stripped):
            continue
        path.write_text(text.rstrip("\n") + f"\n\ndue: {due}\n")
        scheduled.append(path.name)
    print(render.dump_json({"scheduled": scheduled, "due": due}))
    if scheduled:
        portal_hook.sync(str(repo_root))


FOLLOWUP_WHY = (
    "These points came up while the batch was implemented and still need a check or a fix. A "
    "decision on each of them is open."
)


def _followup_body(batch, bullets):
    return (
        f"# Follow-ups from batch {batch}\n\n## Finding\n\n" + "\n".join(bullets)
        + f"\n\n## Why Not Here\n\n{FOLLOWUP_WHY}\n\n## Origin\n\nBatch `{batch}`.\n"
    )


def _append_findings(text, bullets):
    """`text` with the bullets it does not hold yet at the end of its `## Finding` section (added
    when the entry has none); `None` when it holds all of them."""
    lines = text.rstrip("\n").split("\n")
    if "## Finding" not in lines:
        lines += ["", "## Finding", ""]
    start = lines.index("## Finding")
    end = next(
        (i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines)
    )
    new = [b for b in bullets if b not in lines[start:end]]
    if not new:
        return None
    last = end
    while not lines[last - 1].strip():
        last -= 1
    if last == start + 1:
        new = [""] + new
    lines[last:last] = new
    return "\n".join(lines) + "\n"


def cmd_followup(args):
    """Adds the items to the batch's one open follow-up entry in `plan/`, creating it first."""
    items = [" ".join(item.split()) for item in args.items]
    bullets = list(dict.fromkeys(f"- {item}" for item in items if item))
    if not bullets:
        errors.fail("EMPTY_BODY", detail="every item was empty")
    slug = normalise_slug(f"follow-ups-{args.batch}")
    plan_dir = pathlib.Path(TARGET_DIR["plan"](args.repo))
    try:
        existing = sorted(plan_dir.glob(f"*-{slug}.md"))
        if existing:
            entry = existing[-1]
            text = _append_findings(entry.read_text(), bullets)
            if text is not None:
                entry.write_text(text)
            print(str(entry))
            if text is None:
                return
        else:
            written = _write_entry(plan_dir, slug, _followup_body(args.batch, bullets))
            _record_note(args.repo, "plan", written, explicit=args.batch)
    except (OSError, UnicodeError) as exc:
        errors.fail("WRITE_FAILED", detail=str(exc))
    portal_hook.sync(args.repo)


def build_parser():
    parser = argparse.ArgumentParser(prog=PROG, add_help=True)
    sub = parser.add_subparsers(dest="cmd")

    for kind in ("plan", "todo"):
        p = sub.add_parser(kind)
        p.add_argument("repo")
        p.add_argument("slug")
        p.add_argument("body_file")
        p.add_argument("--batch")
        if kind == "plan":
            p.add_argument("--framework", action="store_true")
        p.set_defaults(func=lambda args, kind=kind: cmd_note(args, kind))

    followup_p = sub.add_parser("followup")
    followup_p.add_argument("repo")
    followup_p.add_argument("--batch", required=True)
    followup_p.add_argument("items", nargs="+", metavar="item")
    followup_p.set_defaults(func=cmd_followup)

    close_p = sub.add_parser("close")
    close_p.add_argument("repo")
    close_p.add_argument("entries", nargs="+")
    close_p.add_argument("--reason", required=True)
    close_p.set_defaults(func=cmd_close)

    import_p = sub.add_parser("import")
    import_p.add_argument("repo")
    import_p.set_defaults(func=cmd_import)

    list_p = sub.add_parser("list")
    list_p.add_argument("repo")
    list_group = list_p.add_mutually_exclusive_group()
    list_group.add_argument("--text", action="store_true")
    list_group.add_argument("--overview", action="store_true")
    list_group.add_argument("--detail", action="store_true")
    list_p.set_defaults(func=cmd_list)

    sweep_p = sub.add_parser("sweep")
    sweep_p.add_argument("repo")
    sweep_p.add_argument("--apply", action="store_true")
    sweep_p.add_argument("--text", action="store_true")
    sweep_p.add_argument("--stale-days", type=int, default=DEFAULT_STALE_DAYS, dest="stale_days")
    sweep_p.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT, dest="timeout")
    sweep_p.add_argument("--close", action="append", default=[], dest="close")
    sweep_p.set_defaults(func=cmd_sweep)

    todos_p = sub.add_parser("todos")
    todos_p.add_argument("repo")
    todos_p.set_defaults(func=cmd_todos)

    snooze_p = sub.add_parser("snooze")
    snooze_p.add_argument("repo")
    snooze_p.add_argument("entry")
    snooze_p.add_argument("--until", required=True)
    snooze_p.set_defaults(func=cmd_snooze)

    schedule_p = sub.add_parser("schedule")
    schedule_p.add_argument("repo")
    schedule_p.set_defaults(func=cmd_schedule)

    return parser


def main(argv):
    parser = build_parser()
    args = parser.parse_args(argv)
    func = getattr(args, "func", None)
    if func is None:
        errors.die(
            f"usage: {PROG} plan|todo <repo-root> <slug> <body-file|-> [--framework] [--batch <name>] | "
            f"followup <repo-root> --batch <name> <item>... | "
            f"close <repo-root> <entry>... --reason <text> | "
            f"import <repo-root> | "
            f"list <repo-root> [--text | --overview | --detail] | "
            f"sweep <repo-root> [--apply] [--text] [--stale-days N] [--timeout S] "
            f"[--close <filename>]... | "
            f"todos <repo-root> | "
            f"snooze <repo-root> <entry> --until YYYY-MM-DD | "
            f"schedule <repo-root>"
        )
        return
    func(args)


if __name__ == "__main__":
    main(sys.argv[1:])
