#!/usr/bin/env python3
# Usage: cfq_worker.py brief <batch-dir> --phase <NN> [--model-override <name>] [--effort-override next]
#                            [--handover-file <path>] [--defer-commit]
#        cfq_worker.py report <batch-dir> <report-json-file|-> [--message-file <path>]
#        cfq_worker.py verdict <batch-dir> [--from-file]
#        cfq_worker.py commit <batch-dir> [--accept-findings <reason>]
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
`<batch-dir>/.worker-report.json` and `<batch-dir>/.worker-commit.json`. Its `commands` always hold
`phaseReopen` and, only while `strictWorkerReport` is on, `workerReport` (the call to `report`).
`--effort-override next` raises the effort by one step (`EFFORT_OVERRIDE_NOT_ALLOWED` at the top);
each applied override is appended to `<batch-dir>/.escalation-log.json`, which later calls for the same
phase read: a logged model escalation stays in force, and `escalation` is `{next, nextEffort, used}`.
`commitMode` is `worker`, or `deferred` under `--defer-commit`: the worker then stops at "staged",
`commands` holds no `phaseCommit` and always holds `workerReport`, ending in `--message-file`.

`report` checks the JSON object in the named file (`-` is standard input) and stores it as
`<batch-dir>/.worker-report.json`, replacing an earlier one, then prints `status` and `reportFile`.
It refuses with `MALFORMED_REPORT`, writing nothing, every shape `verdict` refuses and a report
without a non-empty `phase`; a missing batch directory fails `NO_BATCH`. `--message-file` (a green
report only, else `MALFORMED_REPORT`, as for an unreadable file) also stores
`<batch-dir>/.worker-commit.json` = `{"phase", "message", "tree"}`, `tree` being `git write-tree` of
the index (`NO_TREE` when git cannot answer), and prints its path as `commitFile`. A report stored
without the flag removes an earlier handover.

`verdict --from-file` reads that stored report instead of stdin (`NO_REPORT` when there is none),
adds it to the result as `report` and removes the file; a verdict that fails keeps the file. While
`.worker-commit.json` exists, a verdict that would be `CONTINUE` or `ASK` is `TEST` instead, with
`statusLines: []`, and the stored report stays.

`commit` commits the handed-over phase through `bin/cfq phase commit`. It fails `NO_HANDOVER`
without a green report and its matching handover, and `TREE_CHANGED` when the index no longer
equals the stored `tree`. Unless the phase is already committed (recovered), it also reads the
tester's standing from `<batch-dir>/.tester-state.json`: `none` (no readable file), `open` (the
`verdict` is empty, a fix is pending) or the verdict itself. `pass`, `plan-error` and `unavailable`
commit as usual. For `none`, `open` and `fail` the `testerCommitGate` setting decides: `refuse` (the
default) fails `TESTER_NOT_PASSED`, exit 1, nothing committed and the handover kept, unless
`--accept-findings "<reason>"` is given; `warn` commits and records it; `off` commits without
looking. `--accept-findings` with an empty reason fails `MISSING_REASON`. A commit that went through
despite the standing adds `accepted` (`{reason, standing, gate}`) to the ledger entry's `tester`
object and a `Tester` warning line, and writes a follow-up entry. The ledger entry is the report without `commit`, plus `tester`, the
object in `<batch-dir>/.tester-state.json` when that file parses. It prints the `phase commit`
result with `verdict`: on `OK` also `triggers` and `report`, as `CONTINUE`/`ASK`, and the three
handover files are removed; otherwise `STOP`, exit 1, the files kept. A phase already
`done` with a ledger commit sha, or a `phase commit` that printed nothing in that state, returns
the result rebuilt from state with `recovered: true`.

`verdict`'s report contract: `{"status": "green"|"red"|"question", "triggers": [...], "question":
"..."}`; `"escalate"` (with a `handover` object) is the fourth status and returns `ESCALATE`.
`triggers` is the worker's own classification against the post-018 stop rule -- whether a
green phase omitted a planned change or introduced an unnamed dependency is a judgment call the
same as it is in `references/ifq-classic.md`'s **Implementation** prose, just made once by the worker instead of raised as an
immediate question it has no channel to ask. `verdict` only translates that self-report into
CONTINUE/ASK/STOP (or ESCALATE); it never re-derives the classification from `deviations` text, which stays a
plain string list (the existing `report.json` contract `cfq_resume.py`/`cfq_report.py` already
read) and is not inspected here. `checks` is structured data and is read: see below.

A `green` or `red` report may also carry `outOfScope`, a list of `{"title": "...", "body": "..."}`
findings the phase met outside its scope. A `green` report may also carry `commit` as a sha string, `null` or an object `{"sha": ...,
"pushed": ..., "branch": ...}`. With `strictWorkerReport` on (the default; read from the repository
the batch directory belongs to) `verdict` parks every `outOfScope` entry itself through `bin/cfq
note plan`; a finding an entry already holds is not written again. In a `green` report a malformed
list fails `MALFORMED_REPORT` and a finding that cannot be written fails `PARK_FAILED`. A `red`
result is `STOP` either way: a malformed list parks nothing, a failed write is one `Inbox` warning
line. With the setting off the list is ignored. A `green` report
may also carry `checks`, a list of `{"check": ..., "status": "ran"|"skipped", "result": ...}`,
one entry per command or live check the phase's `## Verification` names. A `skipped` entry also
carries `attempted` (the command that was tried, or the one that showed the environment cannot run
it) and `reason` (the error, or why it is impossible). With
`strictWorkerReport` on a malformed list fails `MALFORMED_REPORT`, naming the check, before
anything is parked. A `skipped` entry is listed in the result's `skippedChecks` as `{check,
attempted, reason}` and as one `Check Skipped` warning line; it adds no trigger and fails nothing,
and a missing `attempted` or `reason` is shown as `not stated`. A report
without `checks` is accepted. The
`green` and the `red` result carry `parkedPlanEntries` (the paths of the new and the already
existing entries, `[]` when none), the `green` one also `commit` (the sha string or `null`).

A `green` report with the `omitted` trigger also adds one item built from its `deviations` to the
batch's follow-up entry (`note followup`) and lists that entry in `parkedPlanEntries`. Left-out
`CLAUDE.md` edits are not part of the item, and a report holding only those writes nothing.

A `green`, `red` or `question` result also carries `statusLines`, which the orchestrator prints
verbatim: the `Check Skipped` lines of a green report, the `Inbox` line for a finding that could not
be written, else `[]`.
"""

import argparse
import json
import pathlib
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from cfq_brief import parse_phase_body, phase_num, phase_total, render_phase  # noqa: E402
from cfq_lib import errors, escalation, left_out, phase_state, render, text  # noqa: E402
from cfq_lib.findings import (  # noqa: E402
    failure_line, note_followup, park_out_of_scope, valid_out_of_scope,
)
from cfq_lib.models import allowed_models, default_model, resolve_model  # noqa: E402
from cfq_lib.proc import cfq_run  # noqa: E402
from cfq_lib.proc import git as proc_git  # noqa: E402

PROG = "cfq_worker.py"

BRIEF_FILE = ".worker-brief.json"
REPORT_FILE = ".worker-report.json"
COMMIT_FILE = ".worker-commit.json"
TESTER_STATE_FILE = ".tester-state.json"
# Tester verdicts after which `commit` goes ahead without a written override.
GATE_PASSING = ("pass", "plan-error", "unavailable")
ESCALATION_FILE = escalation.FILE

PLUGIN_ROOT = pathlib.Path(__file__).resolve().parent.parent

GREEN_TRIGGERS = ("omitted", "dependency")
CHECK_STATUSES = ("ran", "skipped")
NOT_STATED = "not stated"
VALID_STATUSES = ("green", "red", "question", "escalate")

# Capability order, weakest first. Used only to find the next stronger entry among the allowed
# worker models when a worker escalates; a name missing here is never an escalation target.
MODEL_RANK = ("haiku", "sonnet", "opus", "fable")
EFFORTS = ("low", "medium", "high", "xhigh", "max")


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


def next_effort(effort):
    """The entry of `EFFORTS` after `effort`, or None at the top or for an unknown name."""
    if effort not in EFFORTS or effort == EFFORTS[-1]:
        return None
    return EFFORTS[EFFORTS.index(effort) + 1]


def write_escalation_log(batch_dir, phase, entries):
    render.write_json(batch_dir / ESCALATION_FILE, {"phase": phase, "entries": entries})


def escalation_object(model, effort, settings, entries):
    """`{next, nextEffort, used}`: the model and effort retries still open for this phase."""
    used = [kind for kind in ("effort", "model") if any(e.get("kind") == kind for e in entries)]
    return {
        "next": None if "model" in used else next_stronger(model, settings),
        "nextEffort": None if "effort" in used else next_effort(effort),
        "used": used,
    }


def find_phase_file(batch_dir, phase_num):
    try:
        return phase_state.locate(batch_dir, phase_state.resolve_slug(batch_dir, phase_num))
    except phase_state.PhaseStateError:
        return None


def repo_root_of(batch_dir):
    proc = proc_git(batch_dir, "rev-parse", "--show-toplevel")
    return proc.stdout.strip() if proc.returncode == 0 else str(batch_dir.parents[3])


def staged_tree(repo_root):
    """`git write-tree` of the index, or None when git cannot answer."""
    proc = proc_git(repo_root, "write-tree")
    return proc.stdout.strip() or None if proc.returncode == 0 else None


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


def valid_checks(value):
    return isinstance(value, list) and all(
        isinstance(e, dict) and isinstance(e.get("check"), str) and e["check"].strip()
        and e.get("status") in CHECK_STATUSES
        for e in value
    )


def skipped_checks(value):
    """The `skipped` entries of `value` as `{check, attempted, reason}`; a missing or blank
    `attempted`/`reason` is `NOT_STATED`."""
    def field(e, k):
        v = e.get(k)
        return v.strip() if isinstance(v, str) and v.strip() else NOT_STATED
    return [{"check": e["check"], "attempted": field(e, "attempted"), "reason": field(e, "reason")}
            for e in value if e["status"] == "skipped"]


def skipped_check_lines(skipped):
    """One `Check Skipped` warning status line per skipped check; none for `False` or `[]`."""
    return [text.status_entry("Check Skipped", "warn", s["check"],
                              sub=[f"attempted: {s['attempted']}", f"reason: {s['reason']}"])
            for s in skipped or []]


def green_triggers(report):
    """The stop-rule triggers of a green report: the worker's own `omitted`/`dependency`."""
    return [t for t in report.get("triggers") or [] if t in GREEN_TRIGGERS]


def build_commands(plugin_root, repo_root, batch_dir, phase_slug, deferred=False):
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
    if deferred:
        del commands["phaseCommit"]
        commands["workerReport"] = (
            f"{plugin_root}/bin/cfq worker report {batch_dir} <report-json-file> "
            "--message-file <message-file>"
        )
    elif strict_worker_report(batch_dir):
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
    log_entries = escalation.read_entries(batch_dir, phase_slug)
    new_entries = []
    logged_models = [e.get("to") for e in log_entries if e.get("kind") == "model" and e.get("to")]
    if args.model_override:
        allowed = set(allowed_models(settings)) | {default_model(settings)}
        if args.model_override not in allowed:
            errors.fail(
                "MODEL_OVERRIDE_NOT_ALLOWED",
                detail=f"{args.model_override!r} is neither in workerModels nor the default model",
            )
            return
        new_entries.append({"kind": "model", "from": model, "to": args.model_override})
        model, model_source = args.model_override, "escalated"
    elif logged_models:
        model, model_source = logged_models[-1], "escalated"
    # An escalated worker gets the setting: the phase's effort was chosen for the planned model.
    phase_effort = fields.get("effort")
    if model_source == "escalated" or phase_effort not in EFFORTS:
        effort = settings.get("workerEffort") or "high"
    else:
        effort = phase_effort
    if args.effort_override:
        raised = next_effort(effort)
        if raised is None:
            errors.fail(
                "EFFORT_OVERRIDE_NOT_ALLOWED",
                detail=f"effort {effort!r} is already the highest step",
            )
            return
        new_entries.append({"kind": "effort", "from": effort, "to": raised})
        effort = raised
    if args.handover_file:
        try:
            handover = json.loads(pathlib.Path(args.handover_file).read_text())
        except (OSError, ValueError) as e:
            errors.fail("HANDOVER_UNREADABLE", detail=f"{args.handover_file}: {e}")
            return

    commands = build_commands(
        str(PLUGIN_ROOT), repo_root, batch_dir, phase_slug, deferred=args.defer_commit,
    )

    if new_entries:
        log_entries = log_entries + new_entries
        try:
            write_escalation_log(batch_dir, phase_slug, log_entries)
        except OSError as e:
            errors.die(f"cannot write the escalation log in {batch_dir}: {e}")
            return
    escalation_info = escalation_object(model, effort, settings, log_entries)

    brief_file = batch_dir / BRIEF_FILE
    try:
        (batch_dir / REPORT_FILE).unlink(missing_ok=True)
        (batch_dir / COMMIT_FILE).unlink(missing_ok=True)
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
            "conversationLevel": settings.get("conversationLevel"),
            "blockedPlugins": blocked_plugins,
            "exploreModels": explore_models,
            "exploreEfforts": {
                "locate": settings.get("exploreEffort"),
                "judge": settings.get("exploreEffortComplex"),
            },
            "failedAttempt": failed_attempt,
            "model": model,
            "modelSource": model_source,
            "commitMode": "deferred" if args.defer_commit else "worker",
            "effort": effort,
            "escalation": escalation_info,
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
        "escalation": escalation_info,
        "announcement": render_phase(
            phase_num(phase_file), fields, phase_total(batch_dir), worker=model,
        ),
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
    handover = None
    if args.message_file:
        if report["status"] != "green":
            errors.fail("MALFORMED_REPORT", detail="--message-file is only for a green report")
        try:
            message = pathlib.Path(args.message_file).read_text()
        except (OSError, UnicodeDecodeError) as e:
            errors.fail("MALFORMED_REPORT", detail=f"cannot read {args.message_file}: {e}")
        tree = staged_tree(repo_root_of(batch_dir.resolve()))
        if tree is None:
            errors.fail("NO_TREE", detail="git write-tree failed")
        handover = {"phase": phase, "message": message, "tree": tree}
    report_file = batch_dir.resolve() / REPORT_FILE
    commit_file = batch_dir.resolve() / COMMIT_FILE
    result = {"status": "OK", "reportFile": str(report_file)}
    try:
        # An earlier handover never outlives the report it was stored with.
        commit_file.unlink(missing_ok=True)
        render.write_json(report_file, report)
        if handover:
            render.write_json(commit_file, handover)
            result["commitFile"] = str(commit_file)
    except OSError as e:
        errors.die(f"cannot write the worker report {report_file}: {e}")
    print(render.dump_json(result))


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
    pending = (
        args.from_file and result["verdict"] in ("CONTINUE", "ASK")
        and (pathlib.Path(args.batch_dir) / COMMIT_FILE).exists()
    )
    if pending:
        result["verdict"] = "TEST"
        result["statusLines"] = []
    if args.from_file:
        result["report"] = report
    print(render.dump_json(result))
    if args.from_file and not pending:
        report_file.unlink(missing_ok=True)


def park_findings(entries, batch_dir, phase):
    batch_dir = pathlib.Path(batch_dir)
    return park_out_of_scope(entries, batch_dir, phase, repo_root_of(batch_dir))


def note_left_out(report, batch_dir):
    """`(path, None)` of the follow-up entry that holds the planned change a green report left out,
    `(None, message)` when it cannot be written, `(None, None)` when there is nothing to note: only
    left-out `CLAUDE.md` edits (the orchestrator asks about those itself), or no batch directory in
    a queue."""
    batch = pathlib.Path(batch_dir).resolve()
    if not (batch.is_dir() and batch.parent.name == "impl" and batch.parent.parent.name == "cfq"):
        return None, None
    deviations = report.get("deviations")
    deviations = [d for d in deviations if isinstance(d, str)] if isinstance(deviations, list) else []
    other = [d for d in deviations if left_out.parse_deviation(d) is None]
    if deviations and not other:
        return None, None
    recorded = "; ".join(other).rstrip(".") or "no reason was recorded"
    item = f"Phase {report.get('phase')} left out a planned change. What was recorded: {recorded}."
    return note_followup(repo_root_of(batch), batch.name, [item])


def decide(report, batch_dir):
    """The verdict object for `report`; parks the `outOfScope` entries of a green or red one and
    notes a green one's left-out change for follow-up."""
    strict = validate_report(report, batch_dir)
    status = report["status"]

    if status == "red":
        parked, failures = [], []
        out_of_scope = report.get("outOfScope")
        # a malformed list parks nothing: a red phase stops whatever else its report holds
        if out_of_scope and strict_worker_report(batch_dir) and valid_out_of_scope(out_of_scope):
            parked, failures = park_findings(out_of_scope, batch_dir, report.get("phase"))
        return {
            "status": "OK", "verdict": "STOP", "triggers": ["red"], "question": None,
            "statusLines": [failure_line(failures)] if failures else [],
            "parkedPlanEntries": parked,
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
            parked, failures = park_findings(report["outOfScope"], batch_dir, report.get("phase"))
            if failures:
                errors.fail("PARK_FAILED", detail="; ".join(failures))

    commit = report.get("commit")
    if isinstance(commit, dict):
        commit = commit.get("sha")
    commit = commit if isinstance(commit, str) and commit else None

    triggers = green_triggers(report)
    verdict = "ASK" if triggers else "CONTINUE"
    status_lines = skipped_check_lines(skipped)
    if "omitted" in triggers:
        path, failure = note_left_out(report, batch_dir)
        if failure:
            status_lines.append(failure_line([failure]))
        elif path:
            parked = parked + [path]
    return {
        "status": "OK", "verdict": verdict, "triggers": triggers, "question": None,
        "statusLines": status_lines, "parkedPlanEntries": parked, "commit": commit,
        "skippedChecks": skipped,
    }


def read_handover(path):
    """The JSON object in `path`; fails `NO_HANDOVER` when there is none."""
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError) as e:
        errors.fail("NO_HANDOVER", detail=f"cannot read {path}: {e}")
    if not isinstance(data, dict):
        errors.fail("NO_HANDOVER", detail=f"{path} does not hold a JSON object")
    return data


def recovered_commit(batch_dir, slug):
    """The `phase commit` result rebuilt from state when `slug` is `done` and its newest ledger
    entry carries a commit sha; None otherwise."""
    try:
        done = phase_state.load(batch_dir)["phases"].get(slug, {}).get("status") == "done"
    except phase_state.PhaseStateError:
        return None
    if not done:
        return None
    try:
        entries = json.loads((batch_dir / "report.json").read_text())["phases"]
        sha = [e for e in entries if isinstance(e, dict) and e.get("phase") == slug][-1].get("commit")
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        return None
    if not isinstance(sha, str) or not sha:
        return None
    repo = repo_root_of(batch_dir)
    branch = proc_git(repo, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    pushed = proc_git(repo, "merge-base", "--is-ancestor", sha, "@{u}").returncode == 0
    return {
        "status": "OK", "sha": sha, "pushed": pushed, "branch": branch, "recovered": True,
        "statusLines": [
            text.status_entry("Commit", "done" if pushed else "warn",
                              f"{branch} · {'pushed' if pushed else 'not pushed'} · recovered"),
        ],
    }


def commit_gate(repo_root):
    """The `testerCommitGate` setting; `refuse` when it cannot be read or holds another value."""
    got = cfq_run("settings", "get", "--repo", str(repo_root), "testerCommitGate")
    value = got.stdout.strip().lower() if got.returncode == 0 else ""
    return value if value in ("refuse", "warn", "off") else "refuse"


def tester_standing(batch_dir):
    """`none` without a readable state, `open` while the verdict is null, else the verdict."""
    try:
        state = json.loads((batch_dir / TESTER_STATE_FILE).read_text())
    except (OSError, ValueError):
        return "none"
    if not isinstance(state, dict):
        return "none"
    return state.get("verdict") or "open"


STANDING_WHY = {
    "none": "the tester never ran for this phase",
    "open": "the tester asked for a fix and has not passed the phase since",
    "fail": "the tester's last report still has findings",
}


def apply_commit_gate(batch_dir, reason):
    """`None` when the commit may go ahead as usual, else the `accepted` object to record;
    refuses with `TESTER_NOT_PASSED` when the gate is `refuse` and no reason was given."""
    gate = commit_gate(repo_root_of(batch_dir))
    standing = tester_standing(batch_dir)
    if gate == "off" or standing in GATE_PASSING:
        return None
    if reason:
        return {"reason": reason, "standing": standing, "gate": gate}
    if gate == "warn":
        return {"reason": "testerCommitGate is warn", "standing": standing, "gate": "warn"}
    errors.fail("TESTER_NOT_PASSED", detail=(
        f"{STANDING_WHY.get(standing, 'the tester has not passed the phase')}. Run the tester "
        "again, or pass --accept-findings \"<reason>\" after checking the finding by hand."))


def cmd_commit(args):
    given = getattr(args, "accept_findings", None)
    if given is not None and not given.strip():
        errors.fail("MISSING_REASON", detail="--accept-findings needs a non-empty reason")
    batch_dir = pathlib.Path(args.batch_dir).resolve()
    report = read_handover(batch_dir / REPORT_FILE)
    handover = read_handover(batch_dir / COMMIT_FILE)
    message, stored = handover.get("message"), handover.get("tree")
    if not isinstance(message, str) or not isinstance(stored, str):
        errors.fail("NO_HANDOVER", detail=f"{batch_dir / COMMIT_FILE} lacks message or tree")
    if report.get("status") != "green" or report.get("phase") != handover.get("phase"):
        errors.fail("NO_HANDOVER", detail="the stored report is not the handover's green report")
    current = staged_tree(repo_root_of(batch_dir))
    if current != stored:
        errors.fail("TREE_CHANGED", detail=f"staged tree {current} differs from the worker's {stored}")

    result = recovered_commit(batch_dir, report["phase"])
    accepted = None
    if result is None:
        accepted = apply_commit_gate(batch_dir, given.strip() if given else None)
        phase_json = {k: v for k, v in report.items() if k != "commit"}
        try:
            phase_json["tester"] = json.loads((batch_dir / TESTER_STATE_FILE).read_text())
        except (OSError, ValueError):
            pass
        if accepted:
            tester = phase_json.get("tester")
            phase_json["tester"] = {**(tester if isinstance(tester, dict) else {}), "accepted": accepted}
        with tempfile.TemporaryDirectory() as tmp:
            phase_path = pathlib.Path(tmp) / "phase.json"
            message_path = pathlib.Path(tmp) / "message.txt"
            render.write_json(phase_path, phase_json)
            message_path.write_text(message)
            proc = cfq_run("phase", "commit", str(batch_dir), str(phase_path), str(message_path))
        lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
        try:
            result = json.loads(lines[-1] if lines else "")
        except ValueError:
            result = recovered_commit(batch_dir, report["phase"])
            if result is None:
                errors.fail("COMMIT_FAILED", detail=(
                    f"phase commit printed no result (exit {proc.returncode}): {proc.stderr.strip()}"))
    if result.get("status") != "OK":
        print(render.dump_json({**result, "verdict": "STOP"}))
        sys.exit(1)

    for name in (REPORT_FILE, COMMIT_FILE, TESTER_STATE_FILE):
        (batch_dir / name).unlink(missing_ok=True)
    # `outOfScope` is parked by `verdict` and `phase commit`; only the triggers are derived again.
    skipped = []
    if strict_worker_report(batch_dir) and valid_checks(report.get("checks")):
        skipped = skipped_checks(report["checks"])
    triggers = green_triggers(report)
    tester_lines = []
    if accepted:
        path, failure = note_followup(repo_root_of(batch_dir), batch_dir.name, [
            f"Phase {report['phase']}: committed although the tester had not passed it "
            f"({STANDING_WHY.get(accepted['standing'], accepted['standing'])}); "
            f"reason given: {accepted['reason']}. Check the result by hand."])
        tester_lines = [text.status_entry(
            "Tester", "warn", f"accepted · {accepted['reason']}",
            sub=[failure or f"noted for follow-up: {path}"])]
    print(render.dump_json({
        **result,
        "statusLines": [*result.get("statusLines", []), *tester_lines, *skipped_check_lines(skipped)],
        "verdict": "ASK" if triggers else "CONTINUE", "triggers": triggers,
        "report": report,
    }))


def build_parser():
    parser = argparse.ArgumentParser(prog=PROG, add_help=True)
    sub = parser.add_subparsers(dest="cmd")

    p = sub.add_parser("brief")
    p.add_argument("batch_dir")
    p.add_argument("--phase", required=True)
    p.add_argument("--model-override")
    p.add_argument("--effort-override", choices=["next"])
    p.add_argument("--handover-file")
    p.add_argument("--defer-commit", action="store_true")
    p.set_defaults(func=cmd_brief)

    p = sub.add_parser("report")
    p.add_argument("batch_dir")
    p.add_argument("report_file")
    p.add_argument("--message-file")
    p.set_defaults(func=cmd_report)

    p = sub.add_parser("verdict")
    p.add_argument("batch_dir")
    p.add_argument("--from-file", action="store_true")
    p.set_defaults(func=cmd_verdict)

    p = sub.add_parser("commit")
    p.add_argument("batch_dir")
    p.add_argument("--accept-findings", dest="accept_findings", metavar="REASON", default=None)
    p.set_defaults(func=cmd_commit)

    return parser


def main(argv):
    parser = build_parser()
    args = parser.parse_args(argv)
    func = getattr(args, "func", None)
    if func is None:
        errors.die(
            f"usage: {PROG} brief <batch-dir> --phase <NN> [--defer-commit] "
            "| report <batch-dir> <file|-> [--message-file <path>] "
            "| verdict <batch-dir> [--from-file] | commit <batch-dir> [--accept-findings <reason>]"
        )
        return
    func(args)


if __name__ == "__main__":
    main(sys.argv[1:])
