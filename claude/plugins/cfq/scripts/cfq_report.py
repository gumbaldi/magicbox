#!/usr/bin/env python3
# Usage: cfq_report.py security <batch-dir> <security-json>
#        cfq_report.py set-commit <batch-dir> <phase-slug> <sha>
#        cfq_report.py skills <batch-dir>
#        cfq_report.py last-failure <batch-dir> <phase-slug>
#        cfq_report.py summary <batch-dir>
#        cfq_report.py check-times <repo-root>
#        cfq_report.py gates <repo-root> [--last N] [--json]
#        cfq_report.py compare <batch-dir-a> <batch-dir-b> [--json]
"""Implementation reports per batch. The report lives in the batch directory and travels with it.

Ported from cfq-report.sh -- a port, not a redesign: the CLI contract (verbs, argument order,
JSON shapes, text output, exit codes, error objects) is the invariant this file preserves.
"""

import argparse
import json
import os
import pathlib
import re
import subprocess
import sys
from datetime import datetime

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from cfq_lib import check_stats, errors, paths, phase_state, queue, render, text  # noqa: E402
from cfq_lib import sections as cfq_sections  # noqa: E402
from cfq_lib.proc import cfq_argv  # noqa: E402
from cfq_lib.proc import git as proc_git  # noqa: E402

PROG = "cfq_report.py"

PHASE_ID_RE = re.compile(r"^[0-9]{2}-.+$")


# ---- shared report helpers -----------------------------------------------------------------

def ensure_report(dir_):
    """report.json is created by whoever writes to it first -- planning-time security snapshot
    or the first phase. Same shape in both cases."""
    path = os.path.join(dir_, "report.json")
    if os.path.isfile(path):
        return
    repo = proc_git(dir_, "rev-parse", "--show-toplevel").stdout.strip()
    started = render.now_iso()
    render.write_json(path, {"repo": repo, "batch": os.path.basename(dir_), "started": started, "phases": []})


def is_skip_entry(p):
    """A `skipped` ledger entry (written by `phase skip`); it is no attempt at the phase."""
    return isinstance(p, dict) and p.get("status") == "skipped"


def skipped_count(batch_dir):
    """Phases currently skipped, read from the batch's status.json; 0 without a readable one."""
    try:
        return phase_state.counts(pathlib.Path(batch_dir))["skipped"]
    except phase_state.PhaseStateError:
        return 0


def outcome(phases):
    """GREEN if no phase ever went red; RED if any phase's most recent attempt is still red;
    MIXED if every phase that ever went red now shows green as its latest attempt. Skip entries
    are no attempt and are ignored."""
    if not isinstance(phases, list):
        phases = []
    phases = [p for p in phases if not is_skip_entry(p)]
    if not any(isinstance(p, dict) and p.get("status") == "red" for p in phases):
        return "GREEN"
    latest = {}
    for p in phases:
        if isinstance(p, dict):
            latest[p.get("phase", "")] = p.get("status")
    return "RED" if any(v == "red" for v in latest.values()) else "MIXED"


# ---- verbs: append / security / set-commit / last-failure / summary ------------------------

def append_phase(dir_, phase_json, record_telemetry=True):
    """Validates and appends one phase entry to report.json -- the one place this logic lives,
    called by `cfq_phase.py record` and `cfq_phase.py commit` as their single ledger-write step
    instead of reimplementing it. No longer reachable as a CLI verb (`report append` was removed
    once every skill-facing caller moved to `phase record`/`phase commit`); other tooling and
    tests import this function directly. Returns the validated phase_id. `record_telemetry=False`
    lets a caller that runs its own accounting (e.g. `cfq_phase.py record`'s `--no-telemetry`) skip
    the subprocess call."""
    if not os.path.isdir(dir_):
        errors.die(f"{PROG}: no such batch directory: {dir_}")

    # The phase field is the plan file's slug (NN-slug) -- the same value that later goes to
    # set-commit, last-failure and `changelog commit-message`'s CFQ-Phase trailer. A bare number
    # or an empty value breaks every one of those lookups without an error, so it is refused
    # here, at the only point that sees the value before it is persisted.
    try:
        phase_obj = json.loads(phase_json)
    except json.JSONDecodeError:
        phase_obj = None
    phase_id = ""
    if isinstance(phase_obj, dict):
        v = phase_obj.get("phase")
        if isinstance(v, str):
            phase_id = v
    if not PHASE_ID_RE.match(phase_id):
        errors.die(f"{PROG} append: phase must be the full phase slug (NN-slug), got '{phase_id}'")
    obs = phase_obj.get("observations")
    if "observations" in phase_obj and not (
            isinstance(obs, list) and all(isinstance(o, str) for o in obs)):
        errors.die(f"{PROG} append: observations must be a list of strings, got {obs!r}")

    f = os.path.join(dir_, "report.json")
    ensure_report(dir_)
    data = json.loads(pathlib.Path(f).read_text())
    # The close time is stamped here, by the script: the telemetry record's own wallclock ends
    # when the session's transcript does, which in orchestrator mode is when the worker spawns.
    if "finished" not in phase_obj:
        phase_obj["finished"] = render.now_iso()
    data.setdefault("phases", []).append(phase_obj)
    render.write_json(f, data)
    # Telemetry attaches to the entry just written. Never fatal: a missing transcript must not
    # cost the phase its report.
    if record_telemetry:
        subprocess.run(cfq_argv("telemetry", "record", dir_, "phase", phase_id))
    return phase_id


def cmd_security(args):
    dir_ = args.dir
    if not os.path.isdir(dir_):
        errors.die(f"{PROG}: no such batch directory: {dir_}")
    try:
        snap_obj = json.loads(args.snap)
    except json.JSONDecodeError as e:
        errors.die(f"{PROG}: security: invalid JSON: {e}", code=2)

    f = os.path.join(dir_, "report.json")
    ensure_report(dir_)
    data = json.loads(pathlib.Path(f).read_text())
    at = render.now_iso()
    entry = dict(snap_obj) if isinstance(snap_obj, dict) else snap_obj
    if isinstance(entry, dict):
        entry["at"] = at
    data["security"] = render.jq_alt(data.get("security"), []) + [entry]
    render.write_json(f, data)


def set_commit(dir_, phase_slug, sha, diffstat=None):
    """Backfills the `commit` field of `phase_slug`'s most recent report.json entry -- factored
    out so `cfq_phase.py commit` can call it directly as part of its own transaction instead of
    shelling back out to this script. A non-None `diffstat` lands in the same write."""
    if not os.path.isdir(dir_):
        errors.die(f"{PROG}: no such batch directory: {dir_}")
    f = os.path.join(dir_, "report.json")
    if not os.path.isfile(f):
        errors.die(f"{PROG}: no report.json in {dir_}")
    data = json.loads(pathlib.Path(f).read_text())
    phases = data.get("phases", [])
    matches = [i for i, p in enumerate(phases) if isinstance(p, dict) and p.get("phase") == phase_slug]
    if not matches:
        errors.die(
            f"{PROG} set-commit: no phase entry '{phase_slug}' in {f} — the phase field carries "
            "the full phase slug (NN-slug), not the bare number"
        )
    phases[matches[-1]]["commit"] = sha
    if diffstat is not None:
        phases[matches[-1]]["diffstat"] = diffstat
    render.write_json(f, data)


def cmd_set_commit(args):
    set_commit(args.dir, args.phase_slug, args.sha)


def cmd_skills(args):
    """Used skills per batch, from report.json's telemetry.by_skill (references/ifq-batch-end.md's
    Skills Used)."""
    dir_ = args.dir
    f = os.path.join(dir_, "report.json")
    data = json.loads(pathlib.Path(f).read_text()) if os.path.isfile(f) else {}
    phases = data.get("phases", []) if isinstance(data, dict) else []

    used = set()
    for p in phases:
        tel = p.get("telemetry") if isinstance(p, dict) else None
        if not isinstance(tel, dict):
            continue
        by_skill = render.jq_alt(tel.get("by_skill"), {})
        if isinstance(by_skill, dict):
            used.update(k for k in by_skill.keys() if k != "-")

    print(render.dump_json({"used": sorted(used)}))


def cmd_last_failure(args):
    dir_, phase_slug = args.dir, args.phase_slug
    f = os.path.join(dir_, "report.json")
    if not os.path.isfile(f):
        print(render.dump_json({"found": False}))
        return
    data = json.loads(pathlib.Path(f).read_text())
    candidates = [
        p for p in data.get("phases", [])
        if isinstance(p, dict) and p.get("phase") == phase_slug and p.get("status") == "red"
    ]
    if not candidates:
        print(render.dump_json({"found": False}))
        return
    e = candidates[-1]
    print(render.dump_json({
        "found": True,
        "phase": e.get("phase"),
        "note": render.jq_alt(e.get("summary"), ""),
        "at": render.jq_alt(e.get("finished"), ""),
    }))


def _totals_field(totals, key):
    return render.jq_alt(totals.get(key) if isinstance(totals, dict) else None, 0)


LAYER_NAMES = ("main", "main_explore", "worker", "worker_explore", "tester", "proofread")


def phase_layer_sums(tel):
    """The cost layers (LAYER_NAMES) for one phase's
    (or planning's) telemetry record, each a plain totals dict callers read with `_totals_field`
    exactly like `tel["totals"]` already was. Reads `layers` when present (schema 2, phase 04's
    `build_layers()`) -- used as-is, never re-derived, so a schema-2 record's own numbers are
    authoritative even where an older sibling key (`totals`/`subagent`) would disagree. A record
    with no `layers` key (schema 1) derives the same four sums from the fields it does carry:
    `main` = `totals`, `worker` = `subagent_worker` (falling back to the legacy collapsed
    `subagent` only when `subagent_worker` is entirely absent -- the same shim `cmd_summary`
    applied before this helper existed), `main_explore` = `subagent_explore`, `worker_explore` =
    empty (no such split existed before schema 2); `tester` and `proofread` are empty too. This is the one place both `cmd_summary` and
    `cfq_portal.py`'s own cost aggregation read a phase's layer split from -- no subtraction
    anywhere downstream, since every layer here is already its own disjoint pool."""
    tel = tel if isinstance(tel, dict) else {}
    layers = tel.get("layers")
    if isinstance(layers, dict):
        return {name: layers.get(name) if isinstance(layers.get(name), dict) else {} for name in LAYER_NAMES}
    worker = tel.get("subagent_worker")
    if worker is None:
        worker = tel.get("subagent")
    return {
        "main": tel.get("totals") if isinstance(tel.get("totals"), dict) else {},
        "main_explore": tel.get("subagent_explore") if isinstance(tel.get("subagent_explore"), dict) else {},
        "worker": worker if isinstance(worker, dict) else {},
        "worker_explore": {},
        "tester": {},
        "proofread": {},
    }


_SUMMARY_KEYS = ("turns", "output", "billable_in")


def _layer_totals(tel, name):
    """`{"turns", "output", "billable_in"}` of the layer `name` (one of `LAYER_NAMES`) of one
    telemetry record, read through `phase_layer_sums`."""
    layer = phase_layer_sums(tel)[name]
    return {k: _totals_field(layer, k) for k in _SUMMARY_KEYS}


def _add_totals(acc, more):
    for k in _SUMMARY_KEYS:
        acc[k] += more[k]


def cmd_summary(args):
    """Print the batch summary as one JSON object (see `references/ifq-batch-end.md`): phase
    counts, whole-batch totals, the five disjoint cost layers (`planning`, `orchestrator`,
    `worker`, `explorer`, `worker_explorer` -- they add up to `totals`, nothing is subtracted),
    the models and efforts used, the deviations de-duplicated with a count, and `checks`
    (`{total, skipped}`, the planned checks of all phase entries), and `planStyle` (`lean` or
    `detailed`, from the batch's `.planStyle` marker). Exits 1 with no output when the
    batch has no report.json."""
    dir_ = args.dir
    f = os.path.join(dir_, "report.json")
    if not os.path.isfile(f):
        sys.exit(1)
    data = json.loads(pathlib.Path(f).read_text())
    phases = data.get("phases", [])
    green = sum(1 for p in phases if isinstance(p, dict) and p.get("status") == "green")
    red = sum(1 for p in phases if isinstance(p, dict) and p.get("status") == "red")

    deviation_texts = []
    for p in phases:
        d = render.jq_alt(p.get("deviations") if isinstance(p, dict) else None, [])
        if isinstance(d, list):
            deviation_texts.extend(str(x).strip() for x in d)
    counts = {}
    for t in deviation_texts:
        counts[t] = counts.get(t, 0) + 1
    unique = [{"text": t, "count": n} for t, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))]

    checks = [c for p in phases if isinstance(p, dict) and isinstance(p.get("checks"), list)
              for c in p["checks"] if isinstance(c, dict)]

    planning = data.get("planning") if isinstance(data.get("planning"), dict) else None
    layers = {name: dict.fromkeys(_SUMMARY_KEYS, 0) for name in
              ("planning", "orchestrator", "worker", "tester", "explorer", "worker_explorer")}
    if planning is not None:
        for name in LAYER_NAMES:
            _add_totals(layers["planning"], _layer_totals(planning, name))

    phase_layer_names = (("orchestrator", "main"), ("explorer", "main_explore"),
                         ("worker", "worker"), ("tester", "tester"),
                         ("worker_explorer", "worker_explore"))
    model_keys, effort_keys = [], []

    def add_layer_names(record):
        for layer in phase_layer_sums(record).values():
            if not isinstance(layer, dict):
                continue
            for key, bucket in (("models", model_keys), ("efforts", effort_keys)):
                names = layer.get(key)
                if isinstance(names, list):
                    bucket.extend(n for n in names if isinstance(n, str))

    for p in phases:
        tel = p.get("telemetry") if isinstance(p, dict) else None
        for out_name, layer_name in phase_layer_names:
            _add_totals(layers[out_name], _layer_totals(tel, layer_name))
        by_model = render.jq_alt(tel.get("by_model") if isinstance(tel, dict) else None, {})
        by_effort = render.jq_alt(tel.get("by_effort") if isinstance(tel, dict) else None, {})
        if isinstance(by_model, dict):
            model_keys.extend(by_model.keys())
        if isinstance(by_effort, dict):
            effort_keys.extend(by_effort.keys())
        add_layer_names(tel)
    if planning is not None:
        add_layer_names(planning)
        planning_by_model = render.jq_alt(planning.get("by_model"), {})
        planning_by_effort = render.jq_alt(planning.get("by_effort"), {})
        if isinstance(planning_by_model, dict):
            model_keys.extend(planning_by_model.keys())
        if isinstance(planning_by_effort, dict):
            effort_keys.extend(planning_by_effort.keys())

    totals = {k: sum(layer[k] for layer in layers.values()) for k in _SUMMARY_KEYS}
    print(render.dump_json({
        "batch": render.jq_alt(data.get("batch"), ""),
        "planStyle": queue.read_plan_style(pathlib.Path(dir_)),
        "finished": batch_finished(data),
        "phases": {
            "total": sum(1 for p in phases if not is_skip_entry(p)),
            "green": green, "red": red, "skipped": skipped_count(dir_),
        },
        "totals": totals,
        "layers": layers,
        "models": sorted(set(model_keys)),
        "efforts": sorted(set(effort_keys)),
        "deviations": {"count": len(deviation_texts), "unique": unique},
        "checks": {"total": len(checks), "skipped": sum(1 for c in checks if c.get("status") == "skipped")},
    }))


# ---- report derivations: summary, timestamps, formatting ----------------------------------
#
# Pure functions over a phase dict, no I/O, feeding `report summary` and `cfq_portal.py` (see
# tests/test_report.py's TestDerivations).

def phase_summary(phase):
    """The one-clause "what was built": `implemented` (current worker schema) then `summary`
    (classic-mode / pre-orchestrator records) -- two generations of the same field, both still on
    disk. "" (not "None") for a record that carries neither."""
    phase = phase if isinstance(phase, dict) else {}
    return render.jq_alt(phase.get("implemented"), phase.get("summary"), "")


def phase_finished(phase):
    """A single phase record's own finish timestamp: `finished` (old records) falling back to
    `telemetry.until` (current records), or "" when neither is present."""
    phase = phase if isinstance(phase, dict) else {}
    tel = phase.get("telemetry") if isinstance(phase.get("telemetry"), dict) else {}
    return render.jq_alt(phase.get("finished"), tel.get("until"), "")


def batch_finished(data):
    """The batch's own finish timestamp: the **maximum** `phase_finished` over every phase --
    never `phases[-1]`, because a red phase re-run appends a later record for an earlier phase
    number, so the array is in write order, not time order. Falls back to `data["started"]` when
    no phase has a timestamp, and to "" when that is missing too."""
    phases = data.get("phases", []) if isinstance(data, dict) else []
    candidates = [phase_finished(p) for p in phases if isinstance(p, dict)]
    candidates = [t for t in candidates if t]
    parsed = [(parse_ts(t), t) for t in candidates]
    parsed = [(dt, t) for dt, t in parsed if dt is not None]
    if parsed:
        return max(parsed, key=lambda pair: pair[0])[1]
    if candidates:
        return max(candidates)
    return render.jq_alt(data.get("started") if isinstance(data, dict) else None, "")


_FRACTIONAL_SECONDS_RE = re.compile(r"\.\d+")


def parse_ts(iso):
    """`2026-09-21T13:16:49.329Z` / `...+02:00` -> an aware datetime in local time, or None.
    Python 3.8's fromisoformat rejects a `Z` suffix and is picky about fractional digits, so
    both are normalised away before parsing. Any failure returns None -- a malformed timestamp
    must degrade to an empty cell, never take the report down."""
    if not isinstance(iso, str) or not iso:
        return None
    s = _FRACTIONAL_SECONDS_RE.sub("", iso)
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
        return dt.astimezone()
    except (ValueError, OverflowError, OSError):
        return None


# ---- .batch-context.md -> {heading: body}, read by cfq_portal.py -----------------------------

def read_batch_context(dir_):
    """`<dir_>/.batch-context.md` -> `{heading_lowercased: body_text}`, split on `^## ` headings.
    Missing file or unreadable -> `{}`. Text before the first `## ` heading (the `# Batch Context`
    title) is discarded. Heading lookup is case-insensitive and whitespace-stripped."""
    try:
        text = pathlib.Path(dir_, ".batch-context.md").read_text()
    except OSError:
        return {}
    matches = cfq_sections.h2_matches(text)
    result = {}
    for i, m in enumerate(matches):
        heading = m.group(1).strip().lower()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        result[heading] = text[m.end():end].strip("\n")
    return result


def _check_time_points(repo):
    """One point per phase entry that carries a `checkTimings` list, over every batch of the
    repository (open and done), sorted by `(finished, batch, phase)`. A missing or unreadable
    report.json counts as no data."""
    points = []
    for root in (paths.impl_dir(repo), paths.impl_done_dir(repo)):
        for batch_dir in queue.list_batch_dirs(pathlib.Path(root)):
            try:
                data = json.loads((batch_dir / "report.json").read_text())
            except (OSError, ValueError):
                continue
            entries = data.get("phases") if isinstance(data, dict) else None
            for entry in entries if isinstance(entries, list) else []:
                if not isinstance(entry, dict) or not isinstance(entry.get("checkTimings"), list):
                    continue
                seconds = entry.get("checkSeconds")
                points.append({
                    "batch": batch_dir.name,
                    "phase": str(entry.get("phase", "")),
                    "finished": phase_finished(entry),
                    "timings": [t for t in entry["checkTimings"] if isinstance(t, dict)],
                    "seconds": seconds if isinstance(seconds, (int, float)) else None,
                })
    points.sort(key=lambda p: (p["finished"], p["batch"], p["phase"]))
    return points


def cmd_check_times(args):
    """Print, as one JSON object, every check command of the repository's batches with its phase
    count, median, latest value, total and share of all check time, plus the commands that
    jumped or keep drifting up (rules in `cfq_lib/check_stats.py`)."""
    if not os.path.isdir(args.repo):
        errors.die(f"not a directory: {args.repo}")
    print(render.dump_json({"status": "OK", **check_stats.analyze(_check_time_points(args.repo))}))


# ---- gates report: what each check costs and what it finds ------------------------------------

_IMPL_LAYER_NAMES = ("main", "main_explore", "worker", "worker_explore", "tester")


def _num(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _sum_or_none(values):
    """Sum of the numbers in `values`; `None` when there is none, so a missing source never reads 0."""
    values = [v for v in values if v is not None]
    return sum(values) if values else None


def _gates_batch(name, data):
    """The gates figures of one finished batch's report.json (see `cmd_gates`); every figure is
    `None` when its source is absent from the report."""
    planning = data.get("planning") if isinstance(data.get("planning"), dict) else None
    audit = [a for a in data["audit"] if isinstance(a, dict)] if isinstance(data.get("audit"), list) else None
    entries = [p for p in data.get("phases", []) if isinstance(p, dict) and not is_skip_entry(p)] \
        if isinstance(data.get("phases"), list) else []

    plan_turns = plan_in = pr_turns = pr_in = None
    if planning is not None:
        totals = [_layer_totals(planning, n) for n in LAYER_NAMES]
        plan_turns = sum(t["turns"] for t in totals)
        plan_in = sum(t["billable_in"] for t in totals)
        layers = planning.get("layers")
        if isinstance(layers, dict) and isinstance(layers.get("proofread"), dict):
            pr = _layer_totals(planning, "proofread")
            pr_turns, pr_in = pr["turns"], pr["billable_in"]

    statuses = [a.get("proofread") for a in audit or [] if isinstance(a.get("proofread"), str)]

    spawns, t_turns, t_in, impl_in = [], [], [], []
    fix_rounds, rounds, plan_errors, accepted = [], [], [], []
    for p in entries:
        tel = p.get("telemetry")
        if isinstance(tel, dict):
            sums = phase_layer_sums(tel)
            impl_in.append(sum(_totals_field(sums[n], "billable_in") for n in _IMPL_LAYER_NAMES))
            layers = tel.get("layers")
            if isinstance(layers, dict) and isinstance(layers.get("tester"), dict):
                tester_layer = sums["tester"]
                spawns.append(_num(tester_layer.get("count")))
                t_turns.append(_totals_field(tester_layer, "turns"))
                t_in.append(_totals_field(tester_layer, "billable_in"))
        tester = p.get("tester")
        if isinstance(tester, dict):
            fix_rounds.append(_num(tester.get("fixRounds")))
            rounds.append(_num(tester.get("rounds")))
            accepted.append(1 if isinstance(tester.get("accepted"), dict) else 0)
            if isinstance(tester.get("planErrors"), list):
                plan_errors.append(len(tester["planErrors"]))

    tester_in = _sum_or_none(t_in)
    all_in = _sum_or_none(impl_in)
    share = round(tester_in / all_in, 2) if tester_in is not None and all_in else None
    rounds = [r for r in rounds if r is not None]
    return {
        "batch": name,
        "planning": {"turns": plan_turns, "billable_in": plan_in},
        "proofread": {"turns": pr_turns, "billable_in": pr_in, "status": statuses[-1] if statuses else None},
        "audit": {
            "runs": len(audit) if audit is not None else None,
            "findings": _sum_or_none(_num(a.get("findings")) for a in audit) if audit else None,
            "applied": _sum_or_none(_num(a.get("applied")) for a in audit) if audit else None,
        },
        "critique": {
            "corrections": _num(planning.get("critique_corrections")) if planning else None,
            "dryRunHits": _num(planning.get("dry_run_hits")) if planning else None,
        },
        "tester": {
            "spawns": _sum_or_none(spawns), "turns": _sum_or_none(t_turns), "billable_in": tester_in,
            "share": share, "fixRounds": _sum_or_none(fix_rounds),
            "phasesWithFix": sum(1 for r in rounds if r > 0) if rounds else None,
            "planErrors": _sum_or_none(plan_errors),
            "accepted": _sum_or_none(accepted),
            "phases": len({str(p.get("phase")) for p in entries}),
        },
    }


def gates(repo_root, last):
    """`{"batches": [...], "last": last}`: the gates figures of the last `last` finished batches
    of `impl/done/`, sorted by name; a batch whose report.json is unreadable is left out."""
    batches = []
    for batch_dir in queue.list_batch_dirs(pathlib.Path(paths.impl_done_dir(repo_root))):
        try:
            data = json.loads((batch_dir / "report.json").read_text())
        except (OSError, ValueError):
            continue
        if isinstance(data, dict):
            batches.append(_gates_batch(batch_dir.name, data))
    return {"batches": batches[-last:] if last > 0 else [], "last": last}


def _cell(value):
    return "-" if value is None else str(value)


def _gates_row(b):
    audit, tester, critique = b["audit"], b["tester"], b["critique"]
    return [
        b["batch"], _cell(b["planning"]["billable_in"]), _cell(b["proofread"]["billable_in"]),
        "/".join(_cell(audit[k]) for k in ("runs", "findings", "applied")),
        _cell(critique["corrections"]), _cell(tester["spawns"]), _cell(tester["billable_in"]),
        _cell(tester["share"]), _cell(tester["fixRounds"]), _cell(tester["accepted"]),
    ]


def cmd_gates(args):
    """Print what each check costs and finds for the last finished batches, as JSON (`--json`) or
    one aligned table; a missing figure is `null` / `-`, never `0`."""
    if not os.path.isdir(args.repo_root):
        errors.die(f"not a directory: {args.repo_root}")
    result = gates(args.repo_root, args.last)
    if args.json:
        print(render.dump_json(result))
        return
    headers = ["batch", "plan_in", "proofread_in", "audit_runs/found/applied", "critique",
               "tester_spawns", "tester_in", "tester_share", "fix_rounds", "accepted"]
    lines = text.table([_gates_row(b) for b in result["batches"]], headers=headers,
                       aligns=["l"] + ["r"] * 9)
    print("\n".join(lines) if lines else "no finished batches")


# ---- compare: two batches side by side -------------------------------------------------------

_COST_KEYS = ("turns", "output", "billable_in", "cache_read")


def _cost_of(records, layer_names):
    """`{turns, output, billable_in, cache_read, byModel}` summed over `layer_names` of every
    telemetry record in `records`; a figure no record carries is `None`, never `0`, and `byModel`
    is `{model: {the four figures}}` from each layer's own `by_model`."""
    figures = {k: [] for k in _COST_KEYS}
    by_model = {}
    for rec in records:
        for name in layer_names:
            layer = phase_layer_sums(rec)[name]
            for k in _COST_KEYS:
                figures[k].append(_num(layer.get(k)))
            models = layer.get("by_model")
            for model, t in (models.items() if isinstance(models, dict) else ()):
                if isinstance(t, dict):
                    slot = by_model.setdefault(model, dict.fromkeys(_COST_KEYS))
                    for k in _COST_KEYS:
                        v = _num(t.get(k))
                        if v is not None:
                            slot[k] = (slot[k] or 0) + v
    cost = {k: _sum_or_none(figures[k]) for k in _COST_KEYS}
    cost["byModel"] = {m: by_model[m] for m in sorted(by_model)}
    return cost


def _compare_side(dir_):
    """The compare figures of one batch directory (open or under `impl/done/`); exits 1 with a
    message naming the directory when its report.json is missing or unreadable."""
    f = os.path.join(dir_, "report.json")
    try:
        data = json.loads(pathlib.Path(f).read_text())
    except (OSError, ValueError):
        errors.die(f"no readable report.json in {dir_}")
    if not isinstance(data, dict):
        errors.die(f"no readable report.json in {dir_}")
    entries = [p for p in data.get("phases", []) if isinstance(p, dict) and not is_skip_entry(p)] \
        if isinstance(data.get("phases"), list) else []
    planning = data.get("planning") if isinstance(data.get("planning"), dict) else None
    tels = [p["telemetry"] for p in entries if isinstance(p.get("telemetry"), dict)]
    finish = data.get("finish") if isinstance(data.get("finish"), dict) else {}
    goal = finish.get("goalCheck")

    testers = [p["tester"] for p in entries if isinstance(p.get("tester"), dict)]
    plan_errors = [len(t["planErrors"]) for t in testers if isinstance(t.get("planErrors"), list)]
    deviations = [len(p["deviations"]) for p in entries if isinstance(p.get("deviations"), list)]
    active = [_num(t.get("active_s")) for t in tels]
    rework = {
        "redAttempts": sum(1 for p in entries if p.get("status") == "red") if entries else None,
        "fixRounds": _sum_or_none(_num(t.get("fixRounds")) for t in testers),
        "escalations": sum(len(p["escalations"]) for p in entries
                           if isinstance(p.get("escalations"), list)) if entries else None,
        "planErrors": _sum_or_none(plan_errors),
        "accepted": sum(1 for t in testers if isinstance(t.get("accepted"), dict)) if testers else None,
        "deviations": _sum_or_none(deviations),
    }
    return {
        "batch": render.jq_alt(data.get("batch"), os.path.basename(os.path.normpath(dir_))),
        "planStyle": queue.read_plan_style(pathlib.Path(dir_)),
        "phases": {
            "green": sum(1 for p in entries if p.get("status") == "green"),
            "red": sum(1 for p in entries if p.get("status") == "red"),
            "skipped": skipped_count(dir_),
        },
        "goalCheck": goal if goal in ("pass", "fail") else None,
        "cost": {
            "planning": _cost_of([planning] if planning is not None else [], LAYER_NAMES),
            "implementation": _cost_of(tels, _IMPL_LAYER_NAMES),
        },
        "rework": rework,
        "activeSeconds": {
            "planning": _num(planning.get("active_s")) if planning is not None else None,
            "implementation": _sum_or_none(active),
        },
    }


def _compare_rows(a, b):
    """`[metric, a, b]` rows of the text table; a missing figure is `-`."""
    def row(label, get):
        return [label, _cell(get(a)), _cell(get(b))]

    rows = [row("plan style", lambda s: s["planStyle"]),
            row("phases green", lambda s: s["phases"]["green"]),
            row("phases red", lambda s: s["phases"]["red"]),
            row("phases skipped", lambda s: s["phases"]["skipped"]),
            row("goal check", lambda s: s["goalCheck"])]
    for part in ("planning", "implementation"):
        for k in _COST_KEYS:
            rows.append(row(f"{part} {k}", lambda s, part=part, k=k: s["cost"][part][k]))
        models = sorted(set(a["cost"][part]["byModel"]) | set(b["cost"][part]["byModel"]))
        for m in models:
            def fig(s, part=part, m=m):
                t = s["cost"][part]["byModel"].get(m)
                return None if t is None else "/".join(_cell(t[k]) for k in _COST_KEYS[:3])
            rows.append(row(f"{part} {m} (turns/output/in)", fig))
    for k in ("redAttempts", "fixRounds", "escalations", "planErrors", "accepted", "deviations"):
        rows.append(row(f"rework {k}", lambda s, k=k: s["rework"][k]))
    for part in ("planning", "implementation"):
        rows.append(row(f"active seconds {part}", lambda s, part=part: s["activeSeconds"][part]))
    return rows


def cmd_compare(args):
    """Print two batches side by side, as JSON (`--json`: `{"a": {...}, "b": {...}}`) or one
    aligned table with a metric column and one column per batch: planning style, phase counts,
    the goal check, planning and implementation cost (per model too), rework and active time.
    A missing figure is `null` / `-`, never `0`."""
    a, b = _compare_side(args.a), _compare_side(args.b)
    if args.json:
        print(render.dump_json({"a": a, "b": b}))
        return
    lines = text.table(_compare_rows(a, b), headers=["metric", f"a: {a['batch']}", f"b: {b['batch']}"],
                       aligns=["l", "r", "r"])
    print("\n".join(lines))


# ---- argument parsing ------------------------------------------------------------------------

def build_parser():
    parser = argparse.ArgumentParser(prog=PROG, add_help=True)
    sub = parser.add_subparsers(dest="cmd")

    p = sub.add_parser("security")
    p.add_argument("dir")
    p.add_argument("snap")
    p.set_defaults(func=cmd_security)

    p = sub.add_parser("set-commit")
    p.add_argument("dir")
    p.add_argument("phase_slug")
    p.add_argument("sha")
    p.set_defaults(func=cmd_set_commit)

    p = sub.add_parser("skills")
    p.add_argument("dir")
    p.set_defaults(func=cmd_skills)

    p = sub.add_parser("last-failure")
    p.add_argument("dir")
    p.add_argument("phase_slug")
    p.set_defaults(func=cmd_last_failure)

    p = sub.add_parser("summary")
    p.add_argument("dir")
    p.set_defaults(func=cmd_summary)

    p = sub.add_parser("check-times")
    p.add_argument("repo")
    p.set_defaults(func=cmd_check_times)

    p = sub.add_parser("gates")
    p.add_argument("repo_root")
    p.add_argument("--last", type=int, default=8)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_gates)

    p = sub.add_parser("compare")
    p.add_argument("a")
    p.add_argument("b")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_compare)

    return parser


def main(argv):
    parser = build_parser()
    args = parser.parse_args(argv)
    func = getattr(args, "func", None)
    if func is None:
        errors.die(
            f"usage: {PROG} security <batch-dir> <security-json> | "
            f"set-commit <batch-dir> <phase-slug> <sha> | "
            f"skills <batch-dir> | "
            f"last-failure <batch-dir> <phase-slug> | "
            f"summary <batch-dir> | "
            f"check-times <repo-root> | "
            f"gates <repo-root> [--last N] [--json] | "
            f"compare <batch-dir-a> <batch-dir-b> [--json]"
        )
    func(args)


if __name__ == "__main__":
    main(sys.argv[1:])
