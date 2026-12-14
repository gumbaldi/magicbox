"""Statistics over the check durations stored in a repository's ledgers (`report check-times`).

Pure functions over plain dicts, stdlib only. A point is one phase:
`{"batch", "phase", "finished", "timings": [{command, by, seconds, runs}], "seconds"}`, and
`analyze()` receives the points already in finish order. The measure is per check command;
median based rules (with a floor in seconds) are used instead of a percentile because a
percentile rule always reports something, even for a healthy suite.
"""

from statistics import median

WINDOW = 50
JUMP_MIN_SAMPLES = 5
JUMP_FACTOR = 2.0
MIN_SECONDS = 60.0
DRIFT_MIN_SAMPLES = 10
DRIFT_RECENT = 5
DRIFT_BASE = 20
DRIFT_BASE_MIN = 5
DRIFT_FACTOR = 1.5
MAX_OUTLIERS = 3


def _r1(x):
    return round(x, 1)


def _series(points):
    """{command: [one value per phase, in order]}; a phase's value is the largest `seconds`
    among its entries of that command."""
    out = {}
    for pt in points:
        per_phase = {}
        for t in pt.get("timings") or []:
            cmd, sec = t.get("command"), t.get("seconds")
            if not isinstance(cmd, str) or not isinstance(sec, (int, float)):
                continue
            per_phase[cmd] = max(per_phase.get(cmd, 0.0), float(sec))
        for cmd, sec in per_phase.items():
            out.setdefault(cmd, []).append(sec)
    return {cmd: vals[-WINDOW:] for cmd, vals in out.items()}


def _jump(command, vals):
    if len(vals) < JUMP_MIN_SAMPLES:
        return None
    last, med = vals[-1], median(vals[:-1])
    if last < MIN_SECONDS or med <= 0 or last < JUMP_FACTOR * med:
        return None
    return {"command": command, "kind": "jump", "last": _r1(last), "median": _r1(med),
            "factor": round(last / med, 2)}


def _drift(command, vals):
    if len(vals) < DRIFT_MIN_SAMPLES:
        return None
    recent_vals = vals[-DRIFT_RECENT:]
    base_vals = vals[:-DRIFT_RECENT][-DRIFT_BASE:]
    if len(base_vals) < DRIFT_BASE_MIN:
        return None
    recent, base = median(recent_vals), median(base_vals)
    if recent < MIN_SECONDS or base <= 0 or recent < DRIFT_FACTOR * base:
        return None
    return {"command": command, "kind": "drift", "recent": _r1(recent), "median": _r1(base),
            "factor": round(recent / base, 2)}


def analyze(points):
    series = _series(points)
    grand = sum(sum(v) for v in series.values())
    commands = []
    outliers = []
    for cmd, vals in series.items():
        total = sum(vals)
        commands.append({
            "command": cmd, "phases": len(vals), "median": _r1(median(vals)),
            "last": _r1(vals[-1]), "total": _r1(total),
            "share": round(total / grand, 3) if grand else 0.0,
            "_total": total,
        })
        found = _jump(cmd, vals) or _drift(cmd, vals)
        if found:
            outliers.append(found)
    commands.sort(key=lambda c: (-c["_total"], c["command"]))
    for c in commands:
        del c["_total"]
    outliers.sort(key=lambda o: (-o["factor"], o["command"]))

    secs = [float(p["seconds"]) for p in points if isinstance(p.get("seconds"), (int, float))]
    phase_totals = None
    if secs:
        phase_totals = {"phases": len(secs), "median": _r1(median(secs)), "last": _r1(secs[-1]),
                        "total": _r1(sum(secs))}
    return {"phases": len(points), "phaseTotals": phase_totals, "commands": commands,
            "outliers": outliers[:MAX_OUTLIERS]}
