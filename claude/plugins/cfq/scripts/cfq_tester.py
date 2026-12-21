#!/usr/bin/env python3
# Usage: cfq_tester.py brief <batch-dir>
#        cfq_tester.py report <batch-dir> <report-json-file|->
#        cfq_tester.py verdict <batch-dir>
"""The deterministic spine of the tester check: what the checker is asked (`brief`), how its result
is stored (`report`) and what follows from it (`verdict`). It runs on a phase the worker handed over
staged, i.e. while `<batch-dir>/.worker-commit.json` exists.

`brief` prints `{"status": "TESTER_OFF"}` and writes nothing while `testerModel` is `off`.
Otherwise it reads `.worker-brief.json` and `.worker-commit.json` (`NO_HANDOVER` when either cannot
be read), writes `<batch-dir>/.tester-brief.json` -- the staged `tree`, `diffCommand`, the `round`,
one `{command, expected}` per fenced block of the phase's `## Verification` (`expected` from the
`Expected:` line after the block, else `""`), one `{step, lead}` per step of `## Changes` (a lean phase's `## Acceptance` bullets follow as further
steps whose `lead` starts `Acceptance: `), `redAtHead` (`{testFiles, exempt, required}`: the staged
added or modified test files, the reason of a `No behaviour change: <reason>` line in `## Verification`,
and whether a test must be proven to fail at `HEAD`) and the `testerReport` command -- removes an earlier `.tester-report.json` and prints `status`,
`briefFile`, `prompt`, `model`, `effort` and `round`.

A planned `CLAUDE.md` edit the worker left out (a `CLAUDE.md edit left out:` deviation of the stored
`.worker-report.json`) is exempt: a step whose number the deviation names, or whose lead names the edit's path, moves from `steps` to
`exempt` (with its `path`, original step number kept), a block whose command contains a check the
report lists as skipped for that reason moves from `verifications` to `exemptChecks`, and `leftOut`
lists `{path, where}` per edit. A worker report that is missing or unreadable leaves all three empty.

`<batch-dir>/.tester-state.json` is `{"rounds", "testerFailures", "verdict": null|"pass"|"fail"|
"plan-error"|"unavailable", "workerModel", "rejectedReports"}` plus `planErrors` (the proven
`{item, proof}` entries, present only once something was proven), `flaky` (the commands of passing
checks whose `observed` starts `flaky:`, present only once there is one) and `escalated` (`1` after
the `ESCALATE` result) and `fixRounds` (the number of failing reports so far, never reset);
`worker commit` copies it into the ledger entry. Another worker model resets
`rounds` and `escalated`, so that worker gets its own fix round; another phase starts a fresh state.

`report` stores the checker's JSON object (`-` is standard input) as `.tester-report.json` and adds
`treeChanged`, true when the staged tree no longer equals the handed-over one. It refuses with
`MALFORMED_REPORT`, writing nothing, an object without `phase`, `verdict`
(`pass`|`fail`|`plan-error`), `checks` (`{command, expected, observed, ok}`) and `steps`
(`{step, found, evidence}`), a `planError` that is not a non-empty string or sits on a passing check
or a found step, a `plan-error` without a failed item or with a failed item lacking `planError`, and
a `pass` holding a failed check or a missing step. While `testerStrictReport` is on it also refuses,
and counts in `rejectedReports`, a report whose step numbers are not exactly the briefing's `steps`,
one with fewer `checks` than the briefing's `verifications`, one without a check whose `command` starts
`red-at-HEAD:` while `redAtHead.required` is true, and a `fail` that names no failed check
or missing step without `planError`.

`verdict` reads and removes the stored report (`NO_HANDOVER` without a briefing and state) and
returns `COMMIT` on a pass or a plan error; on a fail `FIX` once, then `ESCALATE` once, then `ASK`,
each with `findings` (the failed items without `planError`). Every result carries the state's
`planErrors` while it holds any. No report, an unreadable one or a changed tree is a tester
failure: `RETRY` once, then `COMMIT` with a warning `Tester` line. Every result carries one
`Tester` entry in `statusLines`. A `COMMIT` with an unchecked phase, proven plan errors or flaky
checks adds them to the batch's follow-up entry (`note followup`); the `Tester` line names that
entry, or why it could not be written, in a sub line, and the verdict stays as it is.
"""

import argparse
import fnmatch
import json
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from cfq_brief import _section_lines, changes_steps  # noqa: E402
from cfq_lib import errors, left_out, render, text as cfq_text  # noqa: E402
from cfq_lib.findings import note_followup  # noqa: E402
from cfq_lib.proc import cfq_run  # noqa: E402
from cfq_lib.proc import git as proc_git  # noqa: E402

PROG = "cfq_tester.py"

BRIEF_FILE = ".tester-brief.json"
REPORT_FILE = ".tester-report.json"
STATE_FILE = ".tester-state.json"
WORKER_BRIEF = ".worker-brief.json"
WORKER_COMMIT = ".worker-commit.json"
WORKER_REPORT = ".worker-report.json"

PLUGIN_ROOT = pathlib.Path(__file__).resolve().parent.parent

VERDICTS = ("pass", "fail", "plan-error")
CHECK_FIELDS = {"command": str, "expected": str, "observed": str, "ok": bool}
STEP_FIELDS = {"step": int, "found": bool, "evidence": str}


def repo_root_of(batch_dir):
    proc = proc_git(batch_dir, "rev-parse", "--show-toplevel")
    return proc.stdout.strip() if proc.returncode == 0 else str(batch_dir.parents[3])


def staged_tree(repo_root):
    """`git write-tree` of the index, or None when git cannot answer."""
    proc = proc_git(repo_root, "write-tree")
    return proc.stdout.strip() or None if proc.returncode == 0 else None


def read_object(path, *keys):
    """The JSON object in `path` holding `keys`; fails `NO_HANDOVER` when there is none."""
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError) as e:
        errors.fail("NO_HANDOVER", detail=f"cannot read {path}: {e}")
    if not isinstance(data, dict) or any(key not in data for key in keys):
        errors.fail("NO_HANDOVER", detail=f"{path} lacks one of: {', '.join(keys)}")
    return data


def verifications(phase_text):
    """`[{"command", "expected"}]`, one per fenced block of `## Verification`."""
    out = []
    block = None
    awaiting = None
    for line in _section_lines(phase_text, "Verification"):
        if line.lstrip().startswith("```"):
            if block is None:
                block, awaiting = [], None
            else:
                awaiting = {"command": "\n".join(block).strip(), "expected": ""}
                out.append(awaiting)
                block = None
        elif block is not None:
            block.append(line)
        elif awaiting is not None and line.strip().startswith("Expected:"):
            awaiting["expected"] = line.strip()[len("Expected:"):].strip()
            awaiting = None
    return out


TEST_NAME_PATTERNS = ("test_*", "*_test.*", "*.test.*", "*.spec.*")
TEST_DIRS = ("tests", "test", "__tests__", "spec")
NO_BEHAVIOUR_CHANGE = "No behaviour change:"
RED_CHECK_PREFIX = "red-at-HEAD:"
ACCEPTANCE_LEAD = "Acceptance: "
BULLET_RE = re.compile(r"^[-*] +")


def is_test_path(path):
    """True when `path` looks like a test file: a test-style basename or a test directory."""
    parts = path.split("/")
    return any(fnmatch.fnmatchcase(parts[-1], pattern) for pattern in TEST_NAME_PATTERNS) or any(
        part in TEST_DIRS for part in parts[:-1]
    )


def red_at_head(repo_root, phase_text):
    """`{"testFiles", "exempt", "required"}`: the staged added or modified test files, the reason
    from a `No behaviour change: <reason>` line of `## Verification` (or None), and whether the
    tester must prove a test fails at `HEAD`."""
    proc = proc_git(repo_root, "diff", "--cached", "--name-only", "--diff-filter=AM")
    names = proc.stdout.split("\n") if proc.returncode == 0 else []
    test_files = sorted(n.strip() for n in names if n.strip() and is_test_path(n.strip()))
    exempt = None
    for line in _section_lines(phase_text, "Verification"):
        if line.strip().startswith(NO_BEHAVIOUR_CHANGE):
            exempt = line.strip()[len(NO_BEHAVIOUR_CHANGE):].strip() or None
            break
    return {"testFiles": test_files, "exempt": exempt, "required": bool(test_files) and exempt is None}


def acceptance_bullets(phase_text):
    """The top-level bullets of `## Acceptance` (lean phase files), one string each."""
    return [
        line[m.end():].strip()
        for line in _section_lines(phase_text, "Acceptance")
        for m in [BULLET_RE.match(line)] if m
    ]


def left_out_state(batch_dir):
    """`(edits, skipped)` from the stored worker report: the `parse_deviation()` results of its
    deviations and the `check` strings of its checks skipped because of a left-out edit. A report
    that is missing or not a JSON object yields `([], [])`."""
    try:
        data = json.loads((batch_dir / WORKER_REPORT).read_text())
    except (OSError, ValueError):
        return [], []
    if not isinstance(data, dict):
        return [], []
    deviations = data.get("deviations")
    checks = data.get("checks")
    edits = [
        edit for edit in map(left_out.parse_deviation, deviations if isinstance(deviations, list) else [])
        if edit is not None
    ]
    skipped = [
        c["check"] for c in (checks if isinstance(checks, list) else [])
        if isinstance(c, dict) and c.get("status") == "skipped" and isinstance(c.get("check"), str)
        and isinstance(c.get("reason"), str) and c["reason"].startswith(left_out.SKIP_REASON_PREFIX)
    ]
    return edits, skipped


def names_path(lead, path, repo_root):
    """True when `lead` names `path`, absolute or relative to `repo_root`, not as the tail of a
    longer path."""
    candidates = [path]
    prefix = repo_root.rstrip("/") + "/"
    if path.startswith(prefix):
        candidates.append(path[len(prefix):])
    return any(
        re.search(r"(?<![\w./-])" + re.escape(candidate), lead) for candidate in candidates if candidate
    )


def cmd_brief(args):
    batch_dir = pathlib.Path(args.batch_dir).resolve()
    if not batch_dir.is_dir():
        errors.fail("NO_BATCH", detail=f"not a batch directory: {batch_dir}")
    repo_root = repo_root_of(batch_dir)
    settings = json.loads(cfq_run("settings", "list", "--repo", repo_root).stdout)
    model = settings.get("testerModel")
    if model == "off":
        print(render.dump_json({"status": "TESTER_OFF"}))
        return

    worker = read_object(batch_dir / WORKER_BRIEF, "phaseFile", "model")
    handover = read_object(batch_dir / WORKER_COMMIT, "tree")
    phase_file = pathlib.Path(worker["phaseFile"])
    try:
        phase_text = phase_file.read_text()
    except (OSError, UnicodeDecodeError) as e:
        errors.fail("NO_HANDOVER", detail=f"cannot read the phase file {phase_file}: {e}")
    phase = phase_file.stem
    brief_file = batch_dir / BRIEF_FILE

    # A state left behind by a phase that was never committed belongs to that phase only.
    try:
        same_phase = json.loads(brief_file.read_text()).get("phase") == phase
        state = json.loads((batch_dir / STATE_FILE).read_text()) if same_phase else None
    except (OSError, ValueError):
        state = None
    if state is None:
        state = {
            "rounds": 0, "testerFailures": 0, "verdict": None, "workerModel": worker["model"],
            "rejectedReports": 0, "fixRounds": 0,
        }
    elif state.get("workerModel") != worker["model"]:
        state.update(rounds=0, workerModel=worker["model"])
        state.pop("escalated", None)
    state.setdefault("rejectedReports", 0)
    state.setdefault("fixRounds", 0)
    render.write_json(batch_dir / STATE_FILE, state)

    round_ = state["rounds"] + 1
    (batch_dir / REPORT_FILE).unlink(missing_ok=True)

    edits, skipped = left_out_state(batch_dir)
    steps, exempt = [], []
    for i, s in enumerate(changes_steps(phase_text)):
        entry = {"step": i + 1, "lead": s["lead"]}
        hit = next((e for e in edits if e.get("step") == i + 1 or names_path(s["lead"], e["path"], repo_root)), None)
        if hit is None:
            steps.append(entry)
        else:
            exempt.append({**entry, "path": hit["path"]})
    for bullet in acceptance_bullets(phase_text):
        steps.append({"step": len(steps) + len(exempt) + 1, "lead": ACCEPTANCE_LEAD + bullet})
    checks, exempt_checks = [], []
    for v in verifications(phase_text):
        command = v["command"].strip()
        if any(name.strip() and name.strip() in command for name in skipped):
            exempt_checks.append(v)
        else:
            checks.append(v)
    render.write_json(brief_file, {
        "status": "OK",
        "batchDir": str(batch_dir),
        "phase": phase,
        "phaseFile": str(phase_file),
        "tree": handover["tree"],
        "baseCommit": worker.get("baseCommit"),
        "diffCommand": "git diff --cached",
        "round": round_,
        "conversationLevel": settings.get("conversationLevel"),
        "verifications": checks,
        "steps": steps,
        "exempt": exempt,
        "exemptChecks": exempt_checks,
        "redAtHead": red_at_head(repo_root, phase_text),
        "leftOut": [{"path": e["path"], "where": e["where"]} for e in edits],
        "commands": {
            "testerReport": f"{PLUGIN_ROOT}/bin/cfq tester report {batch_dir} <report-json-file>",
        },
    })
    print(render.dump_json({
        "status": "OK",
        "briefFile": str(brief_file),
        "prompt": f"Read your briefing at {brief_file} first, then check that phase.",
        "model": model,
        "effort": settings.get("testerEffort"),
        "round": round_,
    }))


def _entries_match(entries, fields):
    # `type() is`, not isinstance: a bool is not a step number.
    return isinstance(entries, list) and all(
        isinstance(e, dict) and all(type(e.get(key)) is kind for key, kind in fields.items())
        for e in entries
    )


def report_error(report):
    """What is wrong with a tester report's shape, or None."""
    if not isinstance(report, dict):
        return "the report must be a JSON object"
    if not isinstance(report.get("phase"), str) or not report["phase"].strip():
        return "phase must be a non-empty string"
    if report.get("verdict") not in VERDICTS:
        return f"verdict must be one of {VERDICTS}, got {report.get('verdict')!r}"
    if not _entries_match(report.get("checks"), CHECK_FIELDS):
        return "checks must be a list of {command, expected, observed: string, ok: bool}"
    if not _entries_match(report.get("steps"), STEP_FIELDS):
        return "steps must be a list of {step: int, found: bool, evidence: string}"
    for entry, passed in (
        [(c, c["ok"]) for c in report["checks"]] + [(s, s["found"]) for s in report["steps"]]
    ):
        if "planError" not in entry:
            continue
        if not isinstance(entry["planError"], str) or not entry["planError"].strip():
            return "planError must be a non-empty string"
        if passed:
            return "planError belongs on a failed check or a missing step"
    if report["verdict"] == "plan-error":
        failed = [c for c in report["checks"] if not c["ok"]] + [
            s for s in report["steps"] if not s["found"]
        ]
        if not failed or not all("planError" in e for e in failed):
            return "plan-error needs at least one failed item and a planError on every failed item"
    if report["verdict"] == "pass" and not (
        all(c["ok"] for c in report["checks"]) and all(s["found"] for s in report["steps"])
    ):
        return "pass with a failed check or a missing step"
    return None


def strict_report(repo_root):
    """False only when the `testerStrictReport` setting reads `false`; any failure means True."""
    got = cfq_run("settings", "get", "--repo", repo_root, "testerStrictReport")
    return not (got.returncode == 0 and got.stdout.strip().lower() == "false")


def coverage_error(report, brief):
    """Why a well-formed report does not cover its briefing, or None."""
    want = sorted(s["step"] for s in brief.get("steps", []))
    got = sorted(s["step"] for s in report["steps"])
    if got != want:
        return f"steps must report exactly the briefed steps {want}, got {got}"
    need = len(brief.get("verifications", []))
    if len(report["checks"]) < need:
        return f"checks must hold at least {need} entries (one per briefed verification), got {len(report['checks'])}"
    if brief.get("redAtHead", {}).get("required") and not any(
        c["command"].startswith(RED_CHECK_PREFIX) for c in report["checks"]
    ):
        return f"checks must hold one entry whose command starts with {RED_CHECK_PREFIX!r} (the briefed redAtHead is required)"
    if report["verdict"] == "fail" and not findings_of(report):
        return "a fail must name an unproven failed check or missing step"
    return None


def count_rejection(batch_dir):
    try:
        state = json.loads((batch_dir / STATE_FILE).read_text())
        state["rejectedReports"] = state.get("rejectedReports", 0) + 1
        render.write_json(batch_dir / STATE_FILE, state)
    except (OSError, ValueError, AttributeError):
        pass


def cmd_report(args):
    batch_dir = pathlib.Path(args.batch_dir).resolve()
    try:
        raw = sys.stdin.read() if args.report_file == "-" else pathlib.Path(args.report_file).read_text()
        report = json.loads(raw)
    except (OSError, ValueError) as e:
        errors.fail("MALFORMED_REPORT", detail=f"cannot read JSON from {args.report_file}: {e}")
    problem = report_error(report)
    if problem:
        errors.fail("MALFORMED_REPORT", detail=problem)
    if strict_report(repo_root_of(batch_dir)):
        try:
            brief = json.loads((batch_dir / BRIEF_FILE).read_text())
            problem = coverage_error(report, brief) if isinstance(brief, dict) else None
        except (OSError, ValueError, KeyError, TypeError):
            problem = None
        if problem:
            count_rejection(batch_dir)
            errors.fail("MALFORMED_REPORT", detail=problem)
    handover = read_object(batch_dir / WORKER_COMMIT, "tree")
    report["treeChanged"] = staged_tree(repo_root_of(batch_dir)) != handover["tree"]
    report_file = batch_dir / REPORT_FILE
    render.write_json(report_file, report)
    print(render.dump_json({
        "status": "OK", "reportFile": str(report_file), "treeChanged": report["treeChanged"],
    }))


def take_report(report_file):
    """`(report, None)` for a usable stored report, else `(None, reason)`; removes the file."""
    try:
        report = json.loads(report_file.read_text())
    except FileNotFoundError:
        return None, "no report"
    except (OSError, ValueError):
        report = None
    report_file.unlink(missing_ok=True)
    if report_error(report):
        return None, "unreadable report"
    if report.get("treeChanged"):
        return None, "the staged tree changed"
    return report, None


def findings_of(report):
    """The failed checks and missing steps that carry no `planError` proof."""
    return [
        f"check failed: {c['command']} — expected {c['expected']}, observed {c['observed']}"
        for c in report["checks"] if not c["ok"] and "planError" not in c
    ] + [
        f"step {s['step']} not found: {s['evidence']}"
        for s in report["steps"] if not s["found"] and "planError" not in s
    ]


def proven_of(report):
    """`{item, proof}` for each failed check or missing step that carries a `planError`."""
    return [
        {"item": f"check: {c['command']}", "proof": c["planError"]}
        for c in report["checks"] if not c["ok"] and "planError" in c
    ] + [
        {"item": f"step {s['step']}", "proof": s["planError"]}
        for s in report["steps"] if not s["found"] and "planError" in s
    ]


def follow_ups_of(state, phase):
    """The follow-up items of a phase that is committed with the state `state`."""
    items = []
    if state.get("verdict") == "unavailable":
        items.append(f"Phase {phase}: the automatic check of this phase did not run, so it was "
                     "committed unchecked. Check the result by hand.")
    items += [
        f"Phase {phase}: a planned check or step was wrong in the plan: {p['item']} — "
        f"{p['proof'].rstrip('.')}. Look whether the underlying problem needs a fix."
        for p in state.get("planErrors") or []
    ]
    items += [
        f"Phase {phase}: this check failed once and passed on the second run: {command}. "
        "Make it reliable."
        for command in state.get("flaky") or []
    ]
    return items


def cmd_verdict(args):
    batch_dir = pathlib.Path(args.batch_dir).resolve()
    state = read_object(batch_dir / STATE_FILE, "rounds", "testerFailures")
    phase = read_object(batch_dir / BRIEF_FILE, "phase")["phase"]
    report, reason = take_report(batch_dir / REPORT_FILE)
    extra = {}
    if report is None:
        if state["testerFailures"] == 0:
            state["testerFailures"] = 1
            verdict, icon, detail = "RETRY", "warn", "unavailable · retrying"
        else:
            state["verdict"] = "unavailable"
            verdict, icon, detail = "COMMIT", "warn", "unavailable twice · committing unchecked"
    else:
        proven = state.setdefault("planErrors", []) if proven_of(report) else []
        have = {p["item"] for p in proven}
        proven.extend(p for p in proven_of(report) if p["item"] not in have)
        for c in report["checks"]:
            if c["ok"] and c["observed"].startswith("flaky:"):
                if c["command"] not in state.setdefault("flaky", []):
                    state["flaky"].append(c["command"])
        if report["verdict"] == "pass":
            state["verdict"] = "pass"
            verdict, icon, detail = "COMMIT", "done", f"pass · round {state['rounds'] + 1}"
        elif report["verdict"] == "plan-error":
            state["verdict"] = "plan-error"
            verdict, icon, detail = (
                "COMMIT", "warn", f"plan error · {len(state['planErrors'])} proven · committing")
        else:
            state["fixRounds"] = state.get("fixRounds", 0) + 1
            extra["findings"] = findings_of(report)
            count = len(extra["findings"])
            if state["rounds"] == 0:
                state["rounds"] = 1
                verdict, icon, detail = "FIX", "warn", f"{count} findings · fix round"
            elif not state.get("escalated"):
                state["verdict"] = "fail"
                state["escalated"] = 1
                verdict, icon, detail = "ESCALATE", "warn", f"{count} findings again"
            else:
                state["verdict"] = "fail"
                verdict, icon, detail = "ASK", "warn", f"{count} findings after the decision round"
    if state.get("planErrors"):
        extra["planErrors"] = state["planErrors"]
    render.write_json(batch_dir / STATE_FILE, state)
    sub = []
    items = follow_ups_of(state, phase) if verdict == "COMMIT" else []
    if items:
        path, failure = note_followup(repo_root_of(batch_dir), batch_dir.name, items)
        sub = [failure or f"noted for follow-up: {path}"]
    print(render.dump_json({
        "status": "OK", "verdict": verdict, **extra,
        "statusLines": [cfq_text.status_entry("Tester", icon, detail, sub=sub)],
    }))


def build_parser():
    parser = argparse.ArgumentParser(prog=PROG, add_help=True)
    sub = parser.add_subparsers(dest="cmd")

    p = sub.add_parser("brief")
    p.add_argument("batch_dir")
    p.set_defaults(func=cmd_brief)

    p = sub.add_parser("report")
    p.add_argument("batch_dir")
    p.add_argument("report_file")
    p.set_defaults(func=cmd_report)

    p = sub.add_parser("verdict")
    p.add_argument("batch_dir")
    p.set_defaults(func=cmd_verdict)

    return parser


def main(argv):
    args = build_parser().parse_args(argv)
    func = getattr(args, "func", None)
    if func is None:
        errors.die(f"usage: {PROG} brief <batch-dir> | report <batch-dir> <file|-> | verdict <batch-dir>")
    try:
        func(args)
    except OSError as e:
        errors.die(f"{PROG}: {e}")


if __name__ == "__main__":
    main(sys.argv[1:])
