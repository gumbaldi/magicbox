"""The `requiredTools` check -- see `docs/configuration.md`. A repo lists tool **names**; this
module only looks them up and never runs or imports one, so a versioned settings file in a freshly
cloned repository cannot execute code at preflight.

- `py:<module>` (module matches `^[A-Za-z_][A-Za-z0-9_]*$`, no dots): present when
  `importlib.util.find_spec` finds it in the interpreter doing the check.
- any other entry matching `^[A-Za-z0-9._+-]+$`: present when `shutil.which` finds it.
- an entry matching neither pattern counts as missing and is never run.

Which interpreter does the check depends on the list:

- no `py:` entry: the preflight checks in its own process and prints the line.
- at least one `py:` entry: the interpreter running cfq (`bin/cfq` ignores shell aliases) is not
  the one the session works with, so the preflight returns `probe_command()` instead. The session
  runs it in its own shell, which runs this file as a script (`<mode> <repo-root>`); the script
  reads the list from the settings itself and reports on the whole list, naming its interpreter.
"""

import os
import sys

if __name__ == "__main__":
    # Run as a script, sys.path[0] is cfq_lib/ itself, where every file name would count as an
    # installed module. scripts/ replaces it, before any lookup.
    sys.path[0] = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

import importlib.util  # noqa: E402
import json  # noqa: E402
import re  # noqa: E402
import shlex  # noqa: E402
import shutil  # noqa: E402

from cfq_lib import render, text  # noqa: E402

MODULE_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
NAME_RE = re.compile(r"^[A-Za-z0-9._+-]+$")
LABEL = "Required Tools"


def _present(entry):
    try:
        if entry.startswith("py:"):
            module = entry[3:]
            return bool(MODULE_RE.match(module)) and importlib.util.find_spec(module) is not None
        return bool(NAME_RE.match(entry)) and shutil.which(entry) is not None
    except Exception:
        return False


def _clean(entries):
    return [e.strip() for e in (entries or []) if isinstance(e, str) and e.strip()]


def check(entries):
    """`{"entries": [...], "missing": [...]}`: entries stripped (empty ones dropped), order kept,
    never raising."""
    cleaned = _clean(entries)
    return {"entries": cleaned, "missing": [e for e in cleaned if not _present(e)]}


def status_entry(result, blocking, interpreter=None):
    """The `Required Tools` status line; `None` when no tool is declared. `blocking` is true for
    `/ifq` (missing -> `fail`) and false for `/pfq` (missing -> `warn`). `interpreter`, when set,
    is named in the detail."""
    if not result["entries"]:
        return None
    missing = result["missing"]
    suffix = f" · {interpreter}" if interpreter else ""
    if not missing:
        return text.status_entry(LABEL, "done", f"{len(result['entries'])} present{suffix}")
    detail = f"missing: {', '.join(missing)}{suffix}"
    if blocking:
        return text.status_entry(LABEL, "fail", f"{detail} · install them, then re-run /ifq")
    return text.status_entry(LABEL, "warn", f"{detail} · /ifq stops until they are installed")


def probe_command(entries, mode, repo_root):
    """The command the session runs in its own shell when `entries` holds a `py:` entry, else
    `None`. It carries no string from the settings, only this file's path, `mode` (`ifq` or `pfq`)
    and the repository root."""
    if not any(e.startswith("py:") for e in _clean(entries)):
        return None
    script = shlex.quote(os.path.abspath(__file__))
    return f"python3 {script} {mode} {shlex.quote(repo_root)}"


def for_preflight(entries, mode, repo_root):
    """`(requiredTools, status line or None)` as both preflights report them. With a probe the
    preflight judges nothing: `missing` is empty and there is no line."""
    probe = probe_command(entries, mode, repo_root)
    if probe:
        return {"entries": _clean(entries), "missing": [], "probe": probe}, None
    result = check(entries)
    return {**result, "probe": None}, status_entry(result, blocking=mode == "ifq")


def main(argv):
    from cfq_lib.proc import cfq_run

    mode, repo = argv
    settings = json.loads(cfq_run("settings", "list", "--repo", repo).stdout)
    result = check(settings["requiredTools"])
    line = status_entry(result, blocking=mode == "ifq", interpreter=sys.executable)
    print(render.dump_json({
        **result, "interpreter": sys.executable, "statusLines": [line] if line else [],
    }))


if __name__ == "__main__":
    main(sys.argv[1:])
