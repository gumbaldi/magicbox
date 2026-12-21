#!/usr/bin/env python3
# Usage: cfq_pfq_preflight.py <repo-root> [--injected]
"""Single read-only preflight aggregator for plan-for-queue's **Preflight**: batches every
cfq_settings.py/cfq_scan.py/cfq_registry.py/cfq_maintenance.py call the skill used to issue
separately into one JSON object, one process invocation of
cfq_settings.py covering every policy/language key at once. Security (**Security Check**) stays a separate
call on purpose -- this only reports capability (a security backend reachable at all), never live
finding counts, which need a network round-trip.

Ported from cfq-pfq-preflight.sh -- a port, not a redesign: every output key is frozen -- an
addition (batch 037 phase 03's `inbox` object, batch 044 phase 07's `inbox.detail` field -- the
per-entry excerpt block from `note list --detail`, alongside the existing `.count`/`.imported`/
`.overview`) is not a break of that rule, only a removal or rename would be. Batch 064 replaced
the plan release gate's list `queue.awaitingReview` by `queue.awaitingAudit` (batches carrying the
`.audit` marker) and dropped its status line.
"""

import argparse
import json
import os
import pathlib
import re
import shutil
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from cfq_lib import effort, render, text, tools  # noqa: E402
from cfq_lib.proc import cfq_run, git  # noqa: E402

PROG = "cfq_pfq_preflight.py"


def model_check_line(allow_any_model, effort_warning=None):
    """The `Model Gate` status line's deterministic half -- mirrors `cfq_ifq_preflight.py`'s
    `model_gate_line`. The actual substring match against the running model's name stays with the
    skill (`plan-for-queue/SKILL.md`'s **Start Block**), since only the session itself knows
    its own model, from its own system prompt. `effort_warning`, when set, becomes the entry's one
    sub-line (see `cfq_lib/effort.py`)."""
    sub = [effort_warning] if effort_warning else None
    if allow_any_model:
        return text.status_entry("Model Gate", "skip", "skipped · allowAnyModel", sub=sub)
    return text.status_entry("Model Gate", "done", "checked against planModels", sub=sub)


def inbox_line(count, imported):
    icon = "skip" if count == 0 else "done"
    detail = f"{count} entries waiting"
    if imported:
        detail += f" · {imported} imported"
    return text.status_entry("Inbox", icon, detail)


def todo_line(summary):
    """The `Todo` status entry for waiting `todo/` entries, `None` when nothing waits."""
    waiting = summary["waiting"]
    if waiting == 0:
        return None
    detail = f"{waiting} waiting · oldest {summary['oldestDays']} days"
    if summary["stale"]:
        detail += f" · {summary['stale']} older than {summary['staleDays']} days"
    sub = None
    if summary["snoozed"] > 0:
        sub = [f"{summary['snoozed']} snoozed until {summary['nextDue']}"]
    return text.status_entry("Todo", "warn" if summary["stale"] else "done", detail, sub=sub)


def pending_import(overview):
    """Framework-inbox entries still waiting, read from the overview header
    (`INBOX  <n> entries · <k> framework not imported`); 0 when the header has no such part."""
    m = re.search(r"(\d+) framework not imported", overview.split("\n", 1)[0])
    return int(m.group(1)) if m else 0


def build_result(repo, injected=False):
    """The preflight result as a dict. `injected` is the read-only load-time variant used by
    `commands/pfq.md`: no `note import`, `inbox.pendingImport` instead, `injected: true`, and
    `INJECTION_OFF` when the `preflightInjection` setting is false."""
    resolved = git(repo, "rev-parse", "--show-toplevel")
    if resolved.returncode != 0:
        result = {"status": "NO_REPO", "repo": {"root": repo, "known": False}}
        if injected:
            result["injected"] = True
        return result
    repo = resolved.stdout.strip()

    settings = json.loads(cfq_run("settings", "list", "--repo", repo).stdout)
    if injected and settings.get("preflightInjection") in (False, "false"):
        return {"status": "INJECTION_OFF", "injected": True}
    setup_done = cfq_run("settings", "state", "get", "setupDone").stdout.strip() == "true"

    known = False
    registry = cfq_run("registry", "list").stdout
    if repo in registry.splitlines():
        known = True

    scan_data = json.loads(cfq_run("scan").stdout)
    batches = []
    awaiting = []
    for r in scan_data.get("repos", []):
        if r.get("path") != repo:
            continue
        for b in r.get("batches", []):
            if not b.get("archived") and b.get("open", 0) > 0:
                batches.append({
                    "name": b["name"], "priority": b["priority"], "open": b["open"],
                    "dependsOn": b["dependsOn"],
                })
            if not b.get("archived") and b.get("audit"):
                awaiting.append({"name": b["name"], "open": b["open"], "audit": True})

    maint_raw = cfq_run("maintenance", "due", repo).stdout.split()
    maint_status = maint_raw[0] if maint_raw else ""
    maint_n = int(maint_raw[1]) if len(maint_raw) > 1 else None

    sec_available = bool(shutil.which("gh") or shutil.which("tea"))

    if injected:
        imported_n = 0
    else:
        import_result = json.loads(cfq_run("note", "import", repo).stdout)
        imported_n = len(import_result.get("imported", []))
    inbox_overview = cfq_run("note", "list", repo, "--overview").stdout.rstrip("\n")
    inbox_n = text.inbox_count_from_overview(inbox_overview)
    inbox_detail = cfq_run("note", "list", repo, "--detail").stdout.rstrip("\n")

    todo = todo_line(json.loads(cfq_run("note", "todos", repo).stdout))

    current_effort = os.environ.get("CLAUDE_EFFORT")
    required_effort = settings["planSessionEffort"]
    effort_warning = effort.check(current_effort, required_effort, "planSessionEffort")
    required_tools, tools_line = tools.for_preflight(settings["requiredTools"], "pfq", repo)

    result = {
        "status": "OK",
        "repo": {"root": repo, "known": known},
        "setup": {"globalDone": setup_done},
        "planningPolicy": {
            "planModels": settings["planModels"],
            "implModels": settings["implModels"],
            "workerModels": settings["workerModels"] or settings["orchestratorModels"] or settings["implModels"],
            "allowAnyModel": settings["allowAnyModel"],
            "planExploreModel": settings["planExploreModel"],
            "planExploreModelComplex": settings["planExploreModelComplex"],
            "exploreEffort": settings["exploreEffort"], "exploreEffortComplex": settings["exploreEffortComplex"],
            "planBlockedPlugins": settings["planBlockedPlugins"],
            "grillMode": settings["grillMode"],
            "useMattpocockGrilling": settings["useMattpocockGrilling"],
            "usePonytailAudit": settings["usePonytailAudit"],
            "planProofRead": settings["planProofRead"],
            "planStyle": settings["planStyle"],
            "leanOrchestratorModels": settings["leanOrchestratorModels"] or settings["orchestratorModels"] or settings["implModels"],
            "dialogLines": settings["dialogLines"],
        },
        "language": {
            "codeLanguage": settings["codeLanguage"],
            "docLanguages": settings["docLanguages"],
            "docLevel": settings["docLevel"],
            "conversationLevel": settings["conversationLevel"],
        },
        "effort": effort.status(current_effort, required_effort),
        "queue": {"openBatches": batches, "awaitingAudit": awaiting},
        "maintenance": {"status": maint_status, "n": maint_n},
        "security": {"available": sec_available},
        "reporting": {"reportDir": settings["reportDir"], "htmlReport": settings["htmlReport"]},
        "requiredTools": required_tools,
        "inbox": {
            "count": inbox_n, "imported": imported_n, "overview": inbox_overview,
            "detail": inbox_detail,
        },
        "statusLines": [
            model_check_line(settings["allowAnyModel"], effort_warning),
            inbox_line(inbox_n, imported_n),
            *([todo] if todo else []),
            text.plugin_boundaries_line(settings["planBlockedPlugins"]),
            *([tools_line] if tools_line else []),
        ],
    }
    if injected:
        result["injected"] = True
        result["inbox"]["pendingImport"] = pending_import(inbox_overview)
    return result


def cmd_preflight(args):
    if not args.injected:
        print(render.dump_json(build_result(args.repo_root)))
        return
    try:
        result = build_result(args.repo_root, injected=True)
    except Exception as exc:  # the command must always finish loading
        lines = str(exc).strip().splitlines()
        detail = lines[-1] if lines else type(exc).__name__
        result = {"status": "PREFLIGHT_ERROR", "injected": True, "detail": detail}
    print(render.dump_json(result))


def build_parser():
    parser = argparse.ArgumentParser(prog=PROG, add_help=True)
    parser.add_argument("repo_root")
    parser.add_argument("--injected", action="store_true")
    parser.set_defaults(func=cmd_preflight)
    return parser


def main(argv):
    parser = build_parser()
    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main(sys.argv[1:])
