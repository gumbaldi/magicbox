#!/usr/bin/env python3
# Usage: cfq_worker.py brief <batch-dir> --phase <NN> [--model-override <name>] [--handover-file <path>]
#        cfq_worker.py report <batch-dir> <report-json-file|->
#        cfq_worker.py verdict <batch-dir> [--from-file]
"""The deterministic spine of orchestrator mode: composing the briefing a phase worker is spawned
with (`brief`), and deciding what the worker's returned report means for the stop rule
(`verdict`). Both are functions of data already on disk plus, for `verdict`, the worker's own
JSON report, read from stdin or from the file `report` stored -- see `.batch-context.md` and
`references/ifq-phase.md`'s `## Stop Rule` for why this must be a script rather than skill prose.

`brief` writes the full briefing object to `<batch-dir>/.worker-brief.json` (one file per batch,
replaced on every call) and prints a small object: `status`, `batch`, `batchDir`, `phase`,
`briefFile`, `prompt` (the one line that names the file, passed to the worker unchanged), the
`model` and `escalation` the orchestrator reads itself, and `announcement`. A batch or phase that
does not resolve prints `NO_BATCH` and writes no file; an unwritable file exits non-zero with one
line on standard error and nothing on standard output. `brief` removes an earlier phase's
`<batch-dir>/.worker-report.json`. Its `commands` always hold `phaseReopen` and, only while
`strictWorkerReport` is on, `workerReport` (the call to `report`).

`report` checks the JSON object in the named file (`-` is standard input) and stores it as
`<batch-dir>/.worker-report.json`, replacing an earlier one, then prints `status` and `reportFile`.
It refuses with `MALFORMED_REPORT`, writing nothing, every shape `verdict` refuses and a report
without a non-empty `phase`; a missing batch directory fails `NO_BATCH`.

`verdict --from-file` reads that stored report instead of stdin (`NO_REPORT` when there is none),
adds it to the result as `report` and removes the file; a verdict that fails keeps the file.

`verdict`'s report contract: `{"status": "green"|"red"|"question", "triggers": [...], "question":
"..."}`; `"escalate"` (with a `handover` object) is the fourth status and returns `ESCALATE`.
`triggers` is the worker's own classification against the post-018 stop rule -- whether a
green phase omitted a planned change or introduced an unnamed dependency is a judgment call the
same as it is in `references/ifq-classic.md`'s **Implementation** prose, just made once by the worker instead of raised as an
immediate question it has no channel to ask. `verdict` only translates that self-report into
CONTINUE/ASK/STOP (or ESCALATE); it never re-derives the classification from `deviations` text, which stays a
plain string list (the existing `report.json` contract `cfq_resume.py`/`cfq_report.py` already
read) and is not inspected here. `checks` is structured data and is read: see below.

A `green` report may also carry `outOfScope`, a list of `{"title": "...", "body": "..."}` findings
the phase met outside its scope, and `commit` as a sha string, `null` or an object `{"sha": ...,
"pushed": ..., "branch": ...}`. With `strictWorkerReport` on (the default; read from the repository
the batch directory belongs to) `verdict` parks every `outOfScope` entry itself through `bin/cfq
note plan` and a malformed list fails `MALFORMED_REPORT`; with it off the list is ignored. A `green` report
may also carry `checks`, a list of `{"check": ..., "status": "ran"|"skipped", "result": ...}`,
one entry per command or live check the phase's `## Verification` names. A `skipped` entry also
needs the non-empty strings `attempted` (the command that was tried, or the one that showed the
environment cannot run it) and `reason` (the error, or why it is impossible). With
`strictWorkerReport` on a malformed list or a `skipped` entry without both fails
`MALFORMED_REPORT`, naming the check, before anything is parked, and every accepted `skipped` entry
adds the trigger `skippedCheck` (so the verdict is `ASK`); the result's `skippedChecks` lists
`{check, attempted, reason}` for each. A report without `checks` is accepted. The
`green` result carries `parkedPlanEntries` (the paths parked here, `[]` when none) and `commit`
(the sha string or `null`).

Every result also carries `statusLines`: for `green` and `red` the phase's `Cost` entry rendered
from its ledger entry in `<batch-dir>/report.json` (`cfq_report.phase_cost_line()`), a list of
one -- the `⚠️ Cost` warning entry when there is no usable telemetry or the report names no phase;
for `question` always `[]`. The orchestrator prints those lines verbatim, so the cost summary costs no call of
its own.
"""

import argparse
import json
import pathlib
import re
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import cfq_report  # noqa: E402
from cfq_brief import parse_phase_body, phase_num, render_phase  # noqa: E402
from cfq_lib import errors, phase_state, render  # noqa: E402
from cfq_lib.proc import cfq_run  # noqa: E402
from cfq_lib.proc import git as proc_git  # noqa: E402

PROG = "cfq_worker.py"

BRIEF_FILE = ".worker-brief.json"
REPORT_FILE = ".worker-report.json"

PLUGIN_ROOT = pathlib.Path(__file__).resolve().parent.parent

GREEN_TRIGGERS = ("omitted", "dependency")
# Derived by `verdict` from `checks`, never taken from the worker's own `triggers`.
SKIPPED_CHECK_TRIGGER = "skippedCheck"
CHECK_STATUSES = ("ran", "skipped")
VALID_STATUSES = ("green", "red", "question", "escalate")

# Capability order, weakest first. Used only to find the next stronger entry among the allowed
# worker models when a worker escalates; a name missing here is never an escalation target.
MODEL_RANK = ("haiku", "sonnet", "opus", "fable")
EFFORTS = ("low", "medium", "high", "xhigh", "max")


def default_model(settings):
    """The model a phase runs on when its heading names none: the first worker model, else the
    first orchestrator model, else the first implementation model."""
    for key in ("workerModels", "orchestratorModels", "implModels"):
        models = settings.get(key) or []
        if models:
            return models[0]
    return None


def allowed_models(settings):
    """The models a phase heading or an override may name: workerModels, else implModels."""
    return list(settings.get("workerModels") or settings.get("implModels") or [])


def resolve_model(phase_model, settings, failed_attempt_found):
    """(model, source) the worker is spawned on. A phase heading wins only when that model is an
    allowed worker model and the phase has no recorded failed attempt."""
    default = default_model(settings)
    if not phase_model:
        return default, "default"
    if failed_attempt_found:
        return default, "default-after-failure"
    if phase_model not in allowed_models(settings):
        return default, "default-not-allowed"
    return phase_model, "phase"


def next_stronger(model, settings):
    """The lowest-ranked model above `model` among the allowed worker models plus the default, or
    None."""
    if model not in MODEL_RANK:
        return None
    pool = set(allowed_models(settings))
    default = default_model(settings)
    if default:
        pool.add(default)
    above = [m for m in pool if m in MODEL_RANK and MODEL_RANK.index(m) > MODEL_RANK.index(model)]
    return min(above, key=MODEL_RANK.index) if above else None


def find_phase_file(batch_dir, phase_num):
    try:
        return phase_state.locate(batch_dir, phase_state.resolve_slug(batch_dir, phase_num))
    except phase_state.PhaseStateError:
        return None


def repo_root_of(batch_dir):
    proc = proc_git(batch_dir, "rev-parse", "--show-toplevel")
    return proc.stdout.strip() if proc.returncode == 0 else str(batch_dir.parents[3])


def base_commit(repo_root, batch):
    """The commit `batch` started from: the parent of the oldest commit carrying the trailer
    `CFQ-Batch: <batch>`, or the current HEAD while no phase commit exists; `None` when the
    repository cannot answer."""
    try:
        log = proc_git(repo_root, "log", "--format=%H", "--fixed-strings",
                       f"--grep=CFQ-Batch: {batch}")
        if log.returncode != 0:
            return None
        lines = log.stdout.split()
        ref = f"{lines[-1]}^" if lines else "HEAD"
        proc = proc_git(repo_root, "rev-parse", ref)
        return proc.stdout.strip() or None if proc.returncode == 0 else None
    except OSError:
        return None


def strict_worker_report(batch_dir):
    """The `strictWorkerReport` setting of the repository `batch_dir` belongs to; `True` whenever
    that cannot be read (no such directory, no repository, an unparsable value)."""
    batch_dir = pathlib.Path(batch_dir)
    if not batch_dir.is_dir():
        return True
    proc = proc_git(batch_dir, "rev-parse", "--show-toplevel")
    if proc.returncode != 0 or not proc.stdout.strip():
        return True
    got = cfq_run("settings", "get", "--repo", proc.stdout.strip(), "strictWorkerReport")
    value = got.stdout.strip().lower() if got.returncode == 0 else ""
    return value != "false"


def valid_out_of_scope(value):
    return isinstance(value, list) and all(
        isinstance(e, dict) and isinstance(e.get("title"), str) and e["title"].strip()
        and isinstance(e.get("body"), str) and e["body"].strip()
        for e in value
    )


def valid_checks(value):
    return isinstance(value, list) and all(
        isinstance(e, dict) and isinstance(e.get("check"), str) and e["check"].strip()
        and e.get("status") in CHECK_STATUSES
        for e in value
    )


def unproven_skip(checks):
    """The name of the first `skipped` entry without a non-empty `attempted` and `reason` string,
    `None` when every skip carries both."""
    for e in checks:
        if e["status"] == "skipped" and not all(
            isinstance(e.get(k), str) and e[k].strip() for k in ("attempted", "reason")
        ):
            return e["check"]
    return None


def skipped_checks(value):
    return [{k: e[k] for k in ("check", "attempted", "reason")}
            for e in value if e["status"] == "skipped"]


def finding_slug(title):
    ascii_title = title.encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", ascii_title).strip("-")[:60].strip("-") or "finding"


def park_out_of_scope(entries, batch_dir, phase):
    """One `note plan` call per finding; returns the printed paths. A slug that is taken gets `-2`,
    `-3`, ... so two findings with the same title never collide."""
    batch_dir = pathlib.Path(batch_dir)
    root = repo_root_of(batch_dir)
    paths = []
    for entry in entries:
        body = f"# {entry['title'].strip()}\n\n{entry['body'].strip()}\n"
        if "## Origin" not in body:
            body += f"\n## Origin\n\nBatch `{batch_dir.name}`, phase `{phase}`.\n"
        base = finding_slug(entry["title"])
        for n in range(1, 50):
            slug = base if n == 1 else f"{base[:60 - len(str(n)) - 1].strip('-')}-{n}"
            with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as fh:
                fh.write(body)
            try:
                proc = cfq_run("note", "plan", root, slug, fh.name)
            finally:
                pathlib.Path(fh.name).unlink(missing_ok=True)
            if proc.returncode == 0:
                paths.append(proc.stdout.strip().splitlines()[-1])
                break
            if '"EXISTS"' not in proc.stderr + proc.stdout:
                errors.fail("PARK_FAILED", detail=f"note plan failed for {entry['title']!r}: {(proc.stderr or proc.stdout).strip()}")
        else:
            errors.fail("PARK_FAILED", detail=f"no free slug for {entry['title']!r}")
    return paths


def build_commands(plugin_root, repo_root, batch_dir, phase_slug):
    commands = {
        "phaseCommit": (
            f"{plugin_root}/bin/cfq phase commit {batch_dir} <phase-json-file> <message-file>"
        ),
        "phaseRecordRed": f"{plugin_root}/bin/cfq phase record {batch_dir} <phase-json-file>",
        "notePlan": f"{plugin_root}/bin/cfq note plan {repo_root} <slug> <body-file>",
        "notePlanFramework": (
            f"{plugin_root}/bin/cfq note plan --framework {repo_root} <slug> <body-file>"
        ),
        "phaseReopen": f"{plugin_root}/bin/cfq phase reopen {batch_dir} {phase_slug}",
    }
    if strict_worker_report(batch_dir):
        commands["workerReport"] = (
            f"{plugin_root}/bin/cfq worker report {batch_dir} <report-json-file>"
        )
    return commands


def cmd_brief(args):
    batch_dir = pathlib.Path(str(args.batch_dir).rstrip("/"))
    if not batch_dir.is_dir():
        print(render.dump_json({
            "status": "NO_BATCH", "batch": batch_dir.name, "batchDir": str(batch_dir),
        }))
        return

    phase_file = find_phase_file(batch_dir, args.phase)
    if phase_file is None:
        print(render.dump_json({
            "status": "NO_BATCH", "batch": batch_dir.name, "batchDir": str(batch_dir.resolve()),
            "phase": args.phase,
        }))
        return

    phase_file = phase_file.resolve()
    batch_dir = batch_dir.resolve()
    phase_slug = phase_file.stem
    text = phase_file.read_text()
    fields = parse_phase_body(text, fallback_title=phase_slug)
    size = fields["size"] or "M"

    ctx_path = batch_dir / ".batch-context.md"
    batch_context = str(ctx_path) if ctx_path.is_file() else None

    repo_root = repo_root_of(batch_dir)

    settings = json.loads(cfq_run("settings", "list", "--repo", repo_root).stdout)
    blocked_plugins = settings.get("implBlockedPlugins", [])
    language = {
        "codeLanguage": settings.get("codeLanguage"),
        "docLanguages": settings.get("docLanguages"),
        "docLevel": settings.get("docLevel"),
    }
    explore_models = {
        "implExploreModel": settings.get("implExploreModel"),
        "implExploreModelComplex": settings.get("implExploreModelComplex"),
    }

    resume_json = json.loads(cfq_run("resume", repo_root, str(batch_dir)).stdout)
    branch = (resume_json.get("branch") or {}).get("branch")
    prior_deviations = resume_json.get("deviations", [])

    failed_attempt = json.loads(
        cfq_run("report", "last-failure", str(batch_dir), phase_slug).stdout
    )

    model, model_source = resolve_model(fields.get("model"), settings, failed_attempt.get("found"))
    handover = None
    if args.model_override:
        allowed = set(allowed_models(settings)) | {default_model(settings)}
        if args.model_override not in allowed:
            errors.fail(
                "MODEL_OVERRIDE_NOT_ALLOWED",
                detail=f"{args.model_override!r} is neither in workerModels nor the default model",
            )
            return
        model, model_source = args.model_override, "escalated"
    # An escalated worker gets the setting: the phase's effort was chosen for the planned model.
    phase_effort = fields.get("effort")
    if args.model_override or phase_effort not in EFFORTS:
        effort = settings.get("workerEffort") or "high"
    else:
        effort = phase_effort
    if args.handover_file:
        try:
            handover = json.loads(pathlib.Path(args.handover_file).read_text())
        except (OSError, ValueError) as e:
            errors.fail("HANDOVER_UNREADABLE", detail=f"{args.handover_file}: {e}")
            return

    commands = build_commands(str(PLUGIN_ROOT), repo_root, batch_dir, phase_slug)

    brief_file = batch_dir / BRIEF_FILE
    try:
        (batch_dir / REPORT_FILE).unlink(missing_ok=True)
        render.write_json(brief_file, {
            "status": "OK",
            "batch": batch_dir.name,
            "batchDir": str(batch_dir),
            "phase": phase_slug,
            "phaseFile": str(phase_file),
            "size": size,
            "batchContext": batch_context,
            "branch": branch,
            "baseCommit": base_commit(repo_root, batch_dir.name),
            "language": language,
            "blockedPlugins": blocked_plugins,
            "exploreModels": explore_models,
            "exploreEfforts": {
                "locate": settings.get("exploreEffort"),
                "judge": settings.get("exploreEffortComplex"),
            },
            "failedAttempt": failed_attempt,
            "model": model,
            "modelSource": model_source,
            "effort": effort,
            "escalation": {"next": next_stronger(model, settings)},
            "handover": handover,
            "priorDeviations": prior_deviations,
            "commands": commands,
        })
    except OSError as e:
        errors.die(f"cannot write the worker briefing {brief_file}: {e}")
        return

    print(render.dump_json({
        "status": "OK",
        "batch": batch_dir.name,
        "batchDir": str(batch_dir),
        "phase": phase_slug,
        "briefFile": str(brief_file),
        "prompt": f"Read your briefing at {brief_file} first, then implement that phase.",
        "model": model,
        "effort": effort,
        "escalation": {"next": next_stronger(model, settings)},
        "announcement": render_phase(phase_num(phase_file), fields),
    }))


def parse_report(raw, source):
    try:
        return json.loads(raw)
    except json.JSONDecodeError as e:
        errors.fail("MALFORMED_REPORT", detail=f"invalid JSON in {source}: {e}")


def validate_report(report, batch_dir):
    """Fails `MALFORMED_REPORT` on a shape that `report` and `verdict` both refuse. Returns whether
    `strictWorkerReport` applies to a green report's `checks` / `outOfScope`."""
    status = report.get("status") if isinstance(report, dict) else None
    if status not in VALID_STATUSES:
        errors.fail("MALFORMED_REPORT", detail=f"status must be one of {VALID_STATUSES}, got {status!r}")
    if status == "escalate" and not isinstance(report.get("handover"), dict):
        errors.fail("MALFORMED_REPORT", detail="status escalate needs a handover object")
    checks = report.get("checks")
    out_of_scope = report.get("outOfScope")
    if status != "green" or (checks is None and out_of_scope is None):
        return False
    if not strict_worker_report(batch_dir):
        return False
    if checks is not None and not valid_checks(checks):
        errors.fail("MALFORMED_REPORT", detail="checks must be a list of {check, status ran|skipped, ...} entries")
    unproven = unproven_skip(checks or [])
    if unproven is not None:
        errors.fail("MALFORMED_REPORT",
                    detail=f"skipped check {unproven!r} needs non-empty attempted and reason strings")
    if out_of_scope is not None and not valid_out_of_scope(out_of_scope):
        errors.fail("MALFORMED_REPORT", detail="outOfScope must be a list of {title, body} non-empty strings")
    return True


def cmd_report(args):
    batch_dir = pathlib.Path(args.batch_dir)
    if not batch_dir.is_dir():
        errors.fail("NO_BATCH", detail=f"not a batch directory: {batch_dir}")
    try:
        raw = sys.stdin.read() if args.report_file == "-" else pathlib.Path(args.report_file).read_text()
    except (OSError, UnicodeDecodeError) as e:
        errors.fail("MALFORMED_REPORT", detail=f"cannot read {args.report_file}: {e}")
    report = parse_report(raw, args.report_file)
    validate_report(report, batch_dir)
    phase = report.get("phase")
    if not isinstance(phase, str) or not phase.strip():
        errors.fail("MALFORMED_REPORT", detail="phase must be a non-empty string")
    report_file = batch_dir.resolve() / REPORT_FILE
    try:
        render.write_json(report_file, report)
    except OSError as e:
        errors.die(f"cannot write the worker report {report_file}: {e}")
    print(render.dump_json({"status": "OK", "reportFile": str(report_file)}))


def cmd_verdict(args):
    report_file = pathlib.Path(args.batch_dir) / REPORT_FILE
    if args.from_file:
        try:
            raw = report_file.read_text()
        except (OSError, UnicodeDecodeError) as e:
            errors.fail("NO_REPORT", detail=f"cannot read the stored report {report_file}: {e}")
    else:
        raw = sys.stdin.read()
    report = parse_report(raw, str(report_file) if args.from_file else "stdin")
    result = decide(report, args.batch_dir)
    if args.from_file:
        result["report"] = report
    print(render.dump_json(result))
    if args.from_file:
        report_file.unlink(missing_ok=True)


def decide(report, batch_dir):
    """The verdict object for `report`; parks a green report's `outOfScope` entries."""
    strict = validate_report(report, batch_dir)
    status = report["status"]

    status_lines = []
    if status in ("green", "red"):
        status_lines = [cfq_report.phase_cost_line(batch_dir, report.get("phase"))]

    if status == "red":
        return {
            "status": "OK", "verdict": "STOP", "triggers": ["red"], "question": None,
            "statusLines": status_lines,
        }

    if status == "escalate":
        return {
            "status": "OK", "verdict": "ESCALATE", "triggers": [], "question": None,
            "handover": report["handover"],
        }

    if status == "question":
        return {
            "status": "OK", "verdict": "ASK", "triggers": [],
            "question": report.get("question", ""), "statusLines": [],
        }

    parked = []
    skipped = []
    if strict:
        if report.get("checks") is not None:
            skipped = skipped_checks(report["checks"])
        if report.get("outOfScope") is not None:
            parked = park_out_of_scope(report["outOfScope"], batch_dir, report.get("phase"))

    commit = report.get("commit")
    if isinstance(commit, dict):
        commit = commit.get("sha")
    commit = commit if isinstance(commit, str) and commit else None

    raw_triggers = report.get("triggers") or []
    triggers = [t for t in raw_triggers if t in GREEN_TRIGGERS]
    if skipped:
        triggers.append(SKIPPED_CHECK_TRIGGER)
    verdict = "ASK" if triggers else "CONTINUE"
    return {
        "status": "OK", "verdict": verdict, "triggers": triggers, "question": None,
        "statusLines": status_lines, "parkedPlanEntries": parked, "commit": commit,
        "skippedChecks": skipped,
    }


def build_parser():
    parser = argparse.ArgumentParser(prog=PROG, add_help=True)
    sub = parser.add_subparsers(dest="cmd")

    p = sub.add_parser("brief")
    p.add_argument("batch_dir")
    p.add_argument("--phase", required=True)
    p.add_argument("--model-override")
    p.add_argument("--handover-file")
    p.set_defaults(func=cmd_brief)

    p = sub.add_parser("report")
    p.add_argument("batch_dir")
    p.add_argument("report_file")
    p.set_defaults(func=cmd_report)

    p = sub.add_parser("verdict")
    p.add_argument("batch_dir")
    p.add_argument("--from-file", action="store_true")
    p.set_defaults(func=cmd_verdict)

    return parser


def main(argv):
    parser = build_parser()
    args = parser.parse_args(argv)
    func = getattr(args, "func", None)
    if func is None:
        errors.die(
            f"usage: {PROG} brief <batch-dir> --phase <NN> | report <batch-dir> <file|-> "
            "| verdict <batch-dir> [--from-file]"
        )
        return
    func(args)


if __name__ == "__main__":
    main(sys.argv[1:])
