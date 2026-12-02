"""Deterministic "did anything stand out" flags and size baselines for the report portal.

Pure functions over the batch payload dicts `cfq_portal.build_batch_payload()` produces (the shape
in `.batch-context.md`, Portal data files) -- no I/O, stdlib only, zero model tokens. Thresholds are
constants, not settings.

A flag is `{"level": "warn"|"info", "code", "text", "phase"}`; `phase` is a phase slug or `None`
for a batch-level flag. A cost outlier is an `info` note, compared with the rolling baseline of the
last `BASELINE_WINDOW` finished phases of its size.
"""

import os
import statistics

OUTLIER_FACTOR = 2.0
BASELINE_MIN_SAMPLES = 5
BASELINE_WINDOW = 50
UNDECLARED_SHOWN = 5
ATTENTION_CAP = 20
DETAIL_MAX = 160


def _latest(phase):
    attempts = phase.get("attempts") or []
    return attempts[-1] if attempts else None


def _total(attempt, key):
    cost = attempt.get("cost")
    total = cost.get("total") if isinstance(cost, dict) else None
    value = total.get(key) if isinstance(total, dict) else None
    return value if isinstance(value, (int, float)) else 0


def _phase_usage(phase):
    """`(turns, output)` summed over all of a phase's attempts."""
    attempts = phase.get("attempts") or []
    return (sum(_total(a, "turns") for a in attempts), sum(_total(a, "output") for a in attempts))


def _point_key(pt):
    return (pt.get("finished") or "", pt["batch"], pt["phase"])


def size_points(batches):
    """One point per finished, costed, sized phase: `{batch, phase, size, turns, output, finished}`,
    oldest finish first (`finished` is the latest attempt's `time.until`, `""` when missing), so a
    legacy-named batch never sorts after a newer numbered one."""
    points = []
    for b in batches:
        for p in b.get("phases") or []:
            latest = _latest(p)
            if (
                latest is None or p.get("state") == "open" or latest.get("status") != "green"
                or not isinstance(latest.get("cost"), dict) or not p.get("size")
            ):
                continue
            turns, output = _phase_usage(p)
            time = latest.get("time")
            points.append({
                "batch": b.get("name", ""), "phase": p.get("slug", ""), "size": p["size"],
                "turns": turns, "output": output,
                "finished": (time.get("until") if isinstance(time, dict) else "") or "",
            })
    return sorted(points, key=_point_key)


def baselines(points):
    """`{size: {n, nAll, turnsMedian, outputMedian, allTimeTurnsMedian, allTimeOutputMedian}}` for
    every size that has points. `n` and the plain medians cover the last `BASELINE_WINDOW` points of
    the size by finish time; the `allTime...` fields cover all of them."""
    by_size = {}
    for pt in sorted(points, key=_point_key):
        by_size.setdefault(pt["size"], []).append(pt)
    result = {}
    for size, pts in sorted(by_size.items()):
        recent = pts[-BASELINE_WINDOW:]
        result[size] = {
            "n": len(recent),
            "nAll": len(pts),
            "turnsMedian": statistics.median(pt["turns"] for pt in recent),
            "outputMedian": statistics.median(pt["output"] for pt in recent),
            "allTimeTurnsMedian": statistics.median(pt["turns"] for pt in pts),
            "allTimeOutputMedian": statistics.median(pt["output"] for pt in pts),
        }
    return result


WORKER_AGENT = "cfq:cfq-phase-worker"
MODEL_FAMILIES = ("haiku", "sonnet", "opus", "fable")


def _model_family(model):
    return next((f for f in MODEL_FAMILIES if f in model), "other")


def _worker_family(agent):
    """The family of the model that produced most of one worker agent's output."""
    by_model = agent.get("byModel") or {}
    if not by_model:
        return "other"
    top = max(by_model, key=lambda m: (by_model[m] or {}).get("output", 0))
    return _model_family(top)


def _worker_run(p):
    """One phase as `worker_model_comparison` counts it, or `None` when it does not count."""
    attempts = p.get("attempts") or []
    if p.get("state") != "done" or not attempts or attempts[-1].get("status") != "green":
        return None
    costs = [a.get("cost") or {} for a in attempts]
    workers = [
        _worker_family(ag) for c in costs for ag in (c.get("agents") or []) if ag.get("type") == WORKER_AGENT
    ]
    if not workers:
        return None
    totals = [c.get("total") or {} for c in costs]
    tester = attempts[-1].get("tester")
    return {
        "family": workers[0],
        "first": len(attempts) == 1 and len(workers) == 1,
        "escalated": any(f != workers[0] for f in workers[1:]),
        "turns": sum(t.get("turns", 0) for t in totals),
        "output": sum(t.get("output", 0) for t in totals),
        "billable": sum(t.get("input", 0) + t.get("cache_creation", 0) for t in totals),
        "checked": isinstance(tester, dict),
        "found": isinstance(tester, dict) and (tester.get("rounds") or 0) > 0,
    }


def _group_summary(runs):
    n = len(runs)
    checked = [r for r in runs if r["checked"]]
    return {
        "phases": n,
        "firstAttemptGreen": round(sum(r["first"] for r in runs) / n, 2),
        "escalated": round(sum(r["escalated"] for r in runs) / n, 2),
        "testerChecked": len(checked),
        "testerFound": round(sum(r["found"] for r in checked) / len(checked), 2) if checked else None,
        "turnsMedian": statistics.median(r["turns"] for r in runs),
        "outputMedian": statistics.median(r["output"] for r in runs),
        "billableMedian": statistics.median(r["billable"] for r in runs),
    }


def worker_model_comparison(batches):
    """`{family: {phases, firstAttemptGreen, escalated, testerChecked, testerFound, turnsMedian,
    outputMedian, billableMedian}}` over the finished phases that ran a phase worker.

    Family: the first of haiku, sonnet, opus, fable contained in the model name, else `other`. A
    worker agent's model: the `byModel` key with the largest `output`. A phase counts when its state
    is `done`, its last attempt is `green` and a `cfq:cfq-phase-worker` ran in any attempt; its group
    is the family of the first worker, the planned model. First-attempt green: one attempt and one
    worker. Escalated: a later worker of another family. `testerChecked` counts phases whose last
    attempt has a dict `tester`; `testerFound` is the share of those with `tester.rounds > 0`, `None`
    when none is checked. Medians run over the per-phase sums of every attempt's `cost.total`:
    turns, output, and billable = input + cache_creation. Ratios are rounded to two places."""
    groups = {}
    for b in batches:
        for p in b.get("phases") or []:
            run = _worker_run(p)
            if run is not None:
                groups.setdefault(run["family"], []).append(run)
    return {family: _group_summary(runs) for family, runs in sorted(groups.items())}


def _flag(level, code, text, phase, detail=""):
    return {"level": level, "code": code, "text": text, "phase": phase, "detail": detail, "attempt": None}


def _plural(n, noun):
    return f"{n} {noun}" if n == 1 else f"{n} {noun}s"


def _clip(value, limit=DETAIL_MAX):
    s = " ".join(str(value).split())
    return s if len(s) <= limit else s[:limit - 1].rstrip() + "\u2026"


def _first_line(value):
    lines = str(value).strip().splitlines()
    return lines[0] if lines else ""


def _skipped_detail(checks):
    skipped = [c for c in checks if isinstance(c, dict) and c.get("status") == "skipped"]
    parts = []
    for c in skipped[:2]:
        name = _clip(c.get("check") or "unnamed check", 100)
        why = _clip(c.get("reason") or c.get("result") or "", 100)
        parts.append(f"{name} \u2014 {why}" if why else name)
    detail = "; ".join(parts)
    if len(skipped) > 2:
        detail += f" +{len(skipped) - 2} more"
    return detail


def _resolved(path, repo_root):
    return os.path.normpath(os.path.join(repo_root, path))


def _undeclared(latest, phase, repo_root):
    diffstat = latest.get("diffstat")
    paths = diffstat.get("paths") if isinstance(diffstat, dict) else None
    if not paths:
        return []
    declared = [_resolved(f, repo_root) for f in phase.get("affectedFiles") or []]
    outside = []
    for entry in paths:
        path = entry.get("path") if isinstance(entry, dict) else None
        if not path:
            continue
        full = _resolved(path, repo_root)
        if not any(full == d or full.startswith(d.rstrip(os.sep) + os.sep) for d in declared):
            outside.append(path)
    return outside


def _outlier_text(phase, base):
    turns, output = _phase_usage(phase)
    parts = []
    for label, value, median in (
        ("turns", turns, base["turnsMedian"]), ("output", output, base["outputMedian"]),
    ):
        if median > 0 and value > OUTLIER_FACTOR * median:
            parts.append(f"{label} {value / median:.1f}x")
    if not parts:
        return None
    return f"{', '.join(parts)} the {phase['size']} baseline"


def phase_flags(phase, base, repo_root):
    """Flags for one phase payload; `base` is the `baselines()` result."""
    attempts = phase.get("attempts") or []
    if not attempts:
        return []
    slug = phase.get("slug", "")
    latest = attempts[-1]
    done = phase.get("state") == "done"
    flags = []

    reds = sum(1 for a in attempts if a.get("status") == "red")
    if reds:
        text = "phase is red" if latest.get("status") == "red" else _plural(reds, "red attempt")
        if latest.get("status") == "red" and reds > 1:
            text += f" after {_plural(reds, 'red attempt')}"
        detail = ""
        if latest.get("status") == "red":
            errs = [e for e in latest.get("errors") or [] if isinstance(e, str) and e.strip()]
            detail = _clip(_first_line(errs[0])) if errs else ""
        flags.append(_flag("warn", "red-attempt", text, slug, detail))
    if latest.get("status") == "question":
        flags.append(_flag("warn", "question", "phase ended on an open question", slug,
                           _clip(latest.get("question") or "")))
    if any(a.get("reopened") for a in attempts):
        flags.append(_flag("warn", "reopened", "phase was reopened", slug))
    if done and latest.get("status") == "green" and not latest.get("commit"):
        flags.append(_flag("warn", "no-commit", "green phase without a commit", slug))
    if done and latest.get("cost") is None:
        flags.append(_flag("warn", "no-telemetry", "no telemetry recorded", slug))

    outside = _undeclared(latest, phase, repo_root)
    if outside and not latest.get("deviations"):
        shown = ", ".join(outside[:UNDECLARED_SHOWN])
        more = f" +{len(outside) - UNDECLARED_SHOWN} more" if len(outside) > UNDECLARED_SHOWN else ""
        flags.append(_flag("warn", "undeclared-files", f"files outside the plan without a deviation: {shown}{more}", slug))

    size_base = base.get(phase.get("size"))
    if (
        size_base and size_base["n"] >= BASELINE_MIN_SAMPLES and latest.get("status") == "green"
        and isinstance(latest.get("cost"), dict) and phase.get("state") != "open"
    ):
        text = _outlier_text(phase, size_base)
        if text:
            flags.append(_flag("info", "cost-outlier", text, slug))

    checks = latest.get("checks") if isinstance(latest.get("checks"), list) else []
    skipped = sum(1 for c in checks if isinstance(c, dict) and c.get("status") == "skipped")
    if skipped:
        flags.append(_flag("warn", "checks-skipped", f"{skipped} planned {'check' if skipped == 1 else 'checks'} not run",
                           slug, _skipped_detail(checks)))

    observations = sum(len(a.get("observations") or []) for a in attempts)
    if observations:
        flags.append(_flag("info", "observations", _plural(observations, "observation"), slug))
    parked = sum(len(a.get("parkedPlanEntries") or []) for a in attempts)
    if parked:
        flags.append(_flag("info", "parked-entries", f"{parked} plan {'entry' if parked == 1 else 'entries'} parked", slug))
    out_of_scope = sum(len(a.get("outOfScope") or []) for a in attempts if isinstance(a.get("outOfScope"), list))
    if out_of_scope:
        flags.append(_flag("info", "out-of-scope", f"{out_of_scope} out-of-scope {'finding' if out_of_scope == 1 else 'findings'} parked", slug))
    triggers = sorted({t for a in attempts for t in a.get("triggers") or []})
    if triggers:
        flags.append(_flag("info", "triggers", f"triggers: {', '.join(triggers)}", slug))
    if latest.get("settled") is False:
        flags.append(_flag("info", "provisional", "telemetry not settled yet", slug))

    for f in flags:
        f["attempt"] = len(attempts)
    return sort_flags(flags)


def sort_flags(flags):
    return sorted(flags, key=lambda f: (f["phase"] is None, f["phase"] or "", f["level"] != "warn", f["code"]))


def batch_flags(batch, base, repo_root):
    """Every phase flag plus the batch-level ones, in deterministic order."""
    flags = []
    for p in batch.get("phases") or []:
        flags += phase_flags(p, base, repo_root)

    closing = batch.get("closing")
    if isinstance(closing, dict):
        errors = closing.get("errors") or []
        if errors:
            more = f" (+{len(errors) - 1} more)" if len(errors) > 1 else ""
            flags.append(_flag("warn", "finish-errors", f"finish reported {_plural(len(errors), 'error')}", None,
                               _clip(str(errors[0])) + more))
        lang = closing.get("lang") if isinstance(closing.get("lang"), dict) else {}
        issues = lang.get("issues")
        if isinstance(issues, (int, float)) and issues > 0:
            flags.append(_flag("warn", "lang-issues", f"{_plural(int(issues), 'language issue')}", None))
        security = closing.get("security") if isinstance(closing.get("security"), dict) else {}
        new = security.get("new") if isinstance(security.get("new"), dict) else {}
        found = {k: v for k, v in new.items() if isinstance(v, (int, float)) and v > 0}
        if found:
            detail = ", ".join(f"{k} +{v}" for k, v in sorted(found.items()))
            flags.append(_flag("warn", "security-new", f"new security findings: {detail}", None))

    planning = batch.get("planning")
    if isinstance(planning, dict) and planning.get("settled") is False:
        flags.append(_flag("info", "provisional", "planning telemetry not settled yet", None))

    return sort_flags(flags)


ACKABLE_CODES = frozenset({"red-attempt", "question", "reopened", "no-commit", "no-telemetry",
                           "undeclared-files", "checks-skipped", "finish-errors", "lang-issues"})


def _ack_key(record):
    return (record.get("code"), record.get("phase"), record.get("text"), record.get("detail") or "",
            record.get("attempt"))


def _flag_key(flag):
    return (flag.get("code"), flag.get("phase"), flag.get("text"), flag.get("detail") or "",
            flag.get("attempt"))


def apply_acks(flags, acks):
    """Mark every acknowledgeable `warn` flag whose fingerprint `(code, phase, text, detail, attempt)`
    matches a stored record with `acked={"at", "note"}`. Returns a new list; malformed `acks` change nothing."""
    index = {_ack_key(a): a for a in acks if isinstance(a, dict)} if isinstance(acks, list) else {}
    out = []
    for flag in flags:
        rec = index.get(_flag_key(flag)) if flag.get("level") == "warn" and flag.get("code") in ACKABLE_CODES else None
        if rec is not None:
            flag = dict(flag, acked={"at": rec.get("at", ""), "note": rec.get("note", "")})
        out.append(flag)
    return out


def attention_items(batches, recent_names, cap=ATTENTION_CAP):
    """What needs attention on the start page: every unacknowledged `warn` flag of a batch that is not
    done or is in `recent_names`, plus one item per waiting batch (unknown dependency,
    post-write audit running). A batch is `{name, status, flags, unknownDeps, audit}`. Items are
    `{level, code, batch, phase, text, detail, ackable}`, `warn` before `plan`, then batch name
    descending, then phase. A `cap` cuts the list and appends one `{code: "more", text}` item; `None`
    keeps all."""
    recent = set(recent_names or [])
    items = []
    for b in batches:
        name = b.get("name", "")
        if b.get("status") != "done" or name in recent:
            for f in b.get("flags") or []:
                if f.get("level") == "warn" and not f.get("acked"):
                    items.append({"level": "warn", "code": f["code"], "batch": name,
                                  "phase": f.get("phase"), "text": f["text"],
                                  "detail": f.get("detail") or "",
                                  "ackable": f["code"] in ACKABLE_CODES})
        if b.get("unknownDeps"):
            items.append({"level": "warn", "code": "unknown-dependency", "batch": name, "phase": None,
                          "text": "unknown dependency: " + ", ".join(b["unknownDeps"]), "detail": "",
                          "ackable": False})
        if b.get("audit"):
            items.append({"level": "plan", "code": "audit-running", "batch": name, "phase": None,
                          "text": "post-write audit still running", "detail": "", "ackable": False})
    items.sort(key=lambda i: (i["phase"] or "", i["code"]))
    items.sort(key=lambda i: i["batch"], reverse=True)
    items.sort(key=lambda i: i["level"] != "warn")
    if cap is not None and len(items) > cap:
        more = len(items) - cap
        items = items[:cap] + [{"code": "more", "text": f"{more} more"}]
    return items


def acked_items(batches, recent_names):
    """The acknowledged `warn` flags of the batches `attention_items` looks at, one
    `{level, code, batch, phase, text, detail, at, note}` each, batch name descending, then phase, then
    code; no cap."""
    recent = set(recent_names or [])
    items = []
    for b in batches:
        name = b.get("name", "")
        if b.get("status") == "done" and name not in recent:
            continue
        for f in b.get("flags") or []:
            if f.get("level") == "warn" and f.get("acked"):
                items.append({"level": "warn", "code": f["code"], "batch": name, "phase": f.get("phase"),
                              "text": f["text"], "detail": f.get("detail") or "",
                              "at": f["acked"].get("at", ""), "note": f["acked"].get("note", "")})
    items.sort(key=lambda i: (i["phase"] or "", i["code"]))
    items.sort(key=lambda i: i["batch"], reverse=True)
    return items
