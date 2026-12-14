"""Reads `todo/` entries: their `check:` and `due:` lines, age and state. Shared by `cfq_note.py`'s
`todos`, `snooze` and `schedule` verbs; no CLI of its own.

An entry is `snoozed` while its `due:` date lies after today and `waiting` otherwise. A waiting
entry is `stale` once its age (days since the `YYYY-MM-DD` filename prefix) reaches the stale-days
threshold. An entry with neither a `check:` nor a `due:` line is `unscheduled`.
"""

import re
from datetime import date

CHECK_RE = re.compile(r"^check:\s*(.+)$")
DUE_RE = re.compile(r"^due:\s*(\d{4}-\d{2}-\d{2})\s*$")
_PREFIX_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})-")


def _age_days(path, today):
    m = _PREFIX_RE.match(path.name)
    d = None
    if m:
        try:
            d = date.fromisoformat(m.group(1))
        except ValueError:
            d = None
    if d is None:
        d = date.fromtimestamp(path.stat().st_mtime)
    return (today - d).days


def parse(path, today):
    """One record for the `todo/` entry at `path` (a `pathlib.Path`), judged as of `today`."""
    title = ""
    due = None
    has_check = False
    for line in path.read_text().splitlines():
        stripped = line.strip()
        if not title and stripped.startswith("# "):
            title = stripped[2:].strip()
        if CHECK_RE.match(stripped):
            has_check = True
        m = DUE_RE.match(stripped)
        if m and due is None:
            due = m.group(1)
    snoozed = False
    if due is not None:
        try:
            snoozed = date.fromisoformat(due) > today
        except ValueError:
            snoozed = False
    return {
        "file": path.name,
        "title": title,
        "ageDays": _age_days(path, today),
        "due": due,
        "hasCheck": has_check,
        "state": "snoozed" if snoozed else "waiting",
        "stale": False,
    }


def summarize(records, stale_days):
    """Counts over `records` (as `parse` returns them); sets `stale` on the waiting ones."""
    waiting = [r for r in records if r["state"] == "waiting"]
    snoozed = [r for r in records if r["state"] == "snoozed"]
    for r in waiting:
        r["stale"] = r["ageDays"] >= stale_days
    oldest = max(waiting, key=lambda r: r["ageDays"]) if waiting else None
    return {
        "waiting": len(waiting),
        "snoozed": len(snoozed),
        "stale": sum(1 for r in waiting if r["stale"]),
        "unscheduled": sum(1 for r in records if not r["hasCheck"] and r["due"] is None),
        "oldestDays": oldest["ageDays"] if oldest else None,
        "oldestTitle": oldest["title"] if oldest else None,
        "nextDue": min((r["due"] for r in snoozed), default=None),
        "staleDays": stale_days,
        "entries": records,
    }
