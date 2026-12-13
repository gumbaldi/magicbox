"""Pairs the Bash tool calls of a Claude Code transcript with their results and summarizes how long
a phase's check commands ran. It reads already parsed transcript entries and does no I/O.
"""

import datetime

ROLE_ORDER = ("main", "worker", "tester")


def parse_iso(value):
    """Epoch seconds of an ISO timestamp (milliseconds kept), or None when unparsable."""
    try:
        text = value
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        return datetime.datetime.fromisoformat(text).timestamp()
    except (ValueError, TypeError, AttributeError):
        return None


def normalize(command):
    return " ".join(command.split())


def _blocks(entry):
    message = entry.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, list):
        return []
    return [block for block in content if isinstance(block, dict)]


def bash_calls(entries, since=""):
    """One {"command", "seconds"} per answered foreground Bash call after `since`, in the order
    the results arrive."""
    pending = {}
    calls = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        stamp = entry.get("timestamp")
        kind = entry.get("type")
        if kind == "assistant":
            if since and not (isinstance(stamp, str) and stamp > since):
                continue
            for block in _blocks(entry):
                if block.get("type") != "tool_use" or block.get("name") != "Bash":
                    continue
                tool_input = block.get("input")
                if not isinstance(tool_input, dict) or tool_input.get("run_in_background"):
                    continue
                command = tool_input.get("command")
                if isinstance(command, str) and block.get("id"):
                    pending[block["id"]] = (stamp, command)
        elif kind == "user":
            for block in _blocks(entry):
                if block.get("type") != "tool_result":
                    continue
                started = pending.pop(block.get("tool_use_id"), None)
                if started is None:
                    continue
                begin, end = parse_iso(started[0]), parse_iso(stamp)
                if begin is None or end is None:
                    continue
                calls.append({"command": started[1], "seconds": round(max(end - begin, 0), 3)})
    return calls


def _role_key(role):
    if role in ROLE_ORDER:
        return (ROLE_ORDER.index(role), role)
    return (len(ROLE_ORDER), role)


def summarize(calls_by_role, commands, limit=10, chars=120):
    """{"checkTimings": [...], "checkSeconds": n} for the verification commands found among the
    calls, or {} when none matches."""
    entries = []
    seen = set()
    roles = sorted(calls_by_role, key=_role_key)
    for command in commands:
        wanted = normalize(command)
        if not wanted or wanted in seen:
            continue
        seen.add(wanted)
        for role in roles:
            matching = [c for c in calls_by_role[role] if wanted in normalize(c["command"])]
            if matching:
                entries.append(
                    {
                        "command": wanted[:chars],
                        "by": role,
                        "seconds": round(matching[-1]["seconds"], 1),
                        "runs": len(matching),
                    }
                )
    entries = entries[:limit]
    if not entries:
        return {}
    return {
        "checkTimings": entries,
        "checkSeconds": round(sum(e["seconds"] for e in entries), 1),
    }
