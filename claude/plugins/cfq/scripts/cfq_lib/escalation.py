"""The escalation log of a batch: `<batch-dir>/.escalation-log.json`, written by `worker brief`
when an override is applied, copied into the ledger entry as `escalations` and removed by `phase
commit` and `phase record`. Shape: `{"phase": "<slug>", "entries": [{"kind": "effort"|"model",
"from": ..., "to": ...}]}`; the file holds the entries of one phase only."""
import json
import pathlib

FILE = ".escalation-log.json"


def read_entries(batch_dir, phase):
    """The log's entries for `phase`; a missing, unreadable or other-phase file means none."""
    try:
        data = json.loads((pathlib.Path(batch_dir) / FILE).read_text())
    except (OSError, ValueError):
        return []
    if not isinstance(data, dict) or data.get("phase") != phase:
        return []
    entries = data.get("entries")
    if not isinstance(entries, list):
        return []
    return [e for e in entries if isinstance(e, dict)]


def remove(batch_dir, phase):
    """Deletes the log when it belongs to `phase`; a log of another phase stays."""
    path = pathlib.Path(batch_dir) / FILE
    try:
        if json.loads(path.read_text()).get("phase") != phase:
            return
        path.unlink()
    except (OSError, ValueError, AttributeError):
        pass
