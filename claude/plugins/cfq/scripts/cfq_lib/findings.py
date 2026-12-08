"""Parking findings as `plan/` entries. The `outOfScope` findings of a report or phase object are
shared by `worker verdict` and `phase record` / `phase commit`: the same finding of the same phase
reaches more than one of them, so an entry that already holds it is reported instead of written
again. `note_followup` adds a batch's open points to its one follow-up entry."""

import pathlib
import re
import tempfile

from cfq_lib import text
from cfq_lib.paths import plan_dir
from cfq_lib.proc import cfq_run


def valid_out_of_scope(value):
    return isinstance(value, list) and all(
        isinstance(e, dict) and isinstance(e.get("title"), str) and e["title"].strip()
        and isinstance(e.get("body"), str) and e["body"].strip()
        for e in value
    )


def finding_slug(title):
    ascii_title = title.encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", ascii_title).strip("-")[:60].strip("-") or "finding"


def already_parked(repo_root, base_slug, body):
    """The path of the `plan/` or `plan/done/` entry for this slug (or its `-n` variant) that starts
    with `body`, or None; an unreadable file is skipped."""
    pattern = re.compile(r"^\d{4}-\d{2}-\d{2}-" + re.escape(base_slug[:50]))
    for directory in (pathlib.Path(plan_dir(repo_root)), pathlib.Path(plan_dir(repo_root)) / "done"):
        if not directory.is_dir():
            continue
        for path in sorted(directory.iterdir()):
            if path.suffix != ".md" or not pattern.match(path.name):
                continue
            try:
                if path.read_text(encoding="utf-8").startswith(body):
                    return str(path)
            except (OSError, UnicodeDecodeError):
                continue
    return None


def _park(repo_root, batch, title, base, body):
    """`(path, None)` of the new entry, or `(None, message)`. A slug that is taken gets `-2`, `-3`,
    ... so two findings with the same title never collide."""
    for n in range(1, 50):
        slug = base if n == 1 else f"{base[:60 - len(str(n)) - 1].strip('-')}-{n}"
        try:
            with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as fh:
                fh.write(body)
            try:
                proc = cfq_run("note", "plan", "--batch", batch, str(repo_root), slug, fh.name)
            finally:
                pathlib.Path(fh.name).unlink(missing_ok=True)
        except (OSError, UnicodeError) as e:
            return None, f"note plan failed for {title!r}: {e}"
        if proc.returncode == 0:
            return proc.stdout.strip().splitlines()[-1], None
        if '"EXISTS"' not in proc.stderr + proc.stdout:
            return None, f"note plan failed for {title!r}: {(proc.stderr or proc.stdout).strip()}"
    return None, f"no free slug for {title!r}"


def park_out_of_scope(entries, batch_dir, phase, repo_root):
    """One `note plan` call per finding whose body no `plan/` or `plan/done/` entry already starts
    with. Returns `(paths, failures)`: the paths of the new and the already existing entries, and one
    message per finding that could not be written."""
    batch = pathlib.Path(batch_dir).resolve().name
    # every finding is checked against the queue as it stands before this call, so two identical
    # findings in one call still become two entries
    checked = []
    for entry in entries:
        body = f"# {entry['title'].strip()}\n\n{entry['body'].strip()}\n"
        if "## Origin" not in body:
            body += f"\n## Origin\n\nBatch `{batch}`, phase `{phase}`.\n"
        base = finding_slug(entry["title"])
        checked.append((entry["title"], base, body, already_parked(repo_root, base, body)))
    paths = []
    failures = []
    for title, base, body, path in checked:
        if path in paths:
            continue
        if path is None:
            path, failure = _park(repo_root, batch, title, base, body)
            if failure:
                failures.append(failure)
                continue
        paths.append(path)
    return paths, failures


def note_followup(repo_root, batch, items):
    """Adds `items` to the batch's follow-up entry through `note followup`. Returns `(path, None)`,
    or `(None, message)` with a one-line message."""
    try:
        proc = cfq_run("note", "followup", str(repo_root), "--batch", batch, "--", *items)
    except (OSError, ValueError) as e:
        return None, f"note followup failed: {e}"
    lines = proc.stdout.strip().splitlines()
    if proc.returncode != 0 or not lines:
        return None, "note followup failed: " + " ".join((proc.stderr or proc.stdout).split())
    return lines[-1], None


def failure_line(failures):
    """The one `Inbox` warning status line for the findings that could not be written."""
    return text.status_entry("Inbox", "warn", "could not park a finding", sub=failures)
