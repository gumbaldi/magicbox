#!/usr/bin/env python3
# Usage: cfq_park.py <repo-root> <batch-dir-name> <high|normal> [<dependsOn-entry>...]
#                     [--from-plan <plan-entry-path>]...
"""Parks a batch directory: creates it, writes .priority/.dependsOn, ensures the local git-exclude
entry, and registers the repo. Idempotent -- safe to re-run with the same arguments, including the
`.planning` marker: a re-run during the same plan-for-queue session refreshes its timestamp as a
heartbeat, but once `batch ready` has removed it (plan-for-queue's lint step went clean), a later
park call leaves it absent and warns on stderr instead of resurrecting it. Does not write phase
files; only the planning session that knows their content does that.

Ported from cfq-park.sh -- a port, not a redesign: the CLI contract (verbs, argument order, text
output, exit codes) is the invariant this file preserves.

`--from-plan <path>` is the plan-inbox consumption step, repeatable -- a batch planned from
several inbox entries passes one `--from-plan` per entry. Every path is validated first, and only
once all of them pass does any move happen, so one invalid path among several leaves every entry
in place. Once validated, the named `plan/*.md` file (as shown by `cfq note list`) is moved into
`plan/done/`, creating that directory if needed -- so a failure in the move can never leave a
half-parked batch behind. The move itself stays idempotent the same way the rest of this script
is: a path already under `plan/done/`, or one that no longer exists, is a no-op rather than an
error, since a `/pfq` session retrying Park must not fail on the second attempt. A path outside
`plan/` is rejected -- the flag consumes inbox entries, not arbitrary files -- and a filename
collision inside `plan/done/` is resolved by `cfq_note.free_archive_path()`: the entry lands as
`<name>-2.md` (then `-3`, ...), so a previously parked entry is never overwritten and one
collision never holds back the other entries. The basenames of every `--from-plan` argument are also
unioned (sorted, no duplicates) into the batch's `report.json` `fromPlan` list, creating the file
through `cfq_report.ensure_report()` when it is missing.
"""

import argparse
import json
import os
import pathlib
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import cfq_report  # noqa: E402
from cfq_note import free_archive_path  # noqa: E402
from cfq_lib import errors  # noqa: E402
from cfq_lib import paths as cfq_lib_paths  # noqa: E402
from cfq_lib import phase_state  # noqa: E402
from cfq_lib import portal_hook  # noqa: E402
from cfq_lib import render  # noqa: E402
from cfq_lib.proc import cfq_argv  # noqa: E402

PROG = "cfq_park.py"


def _resolve_plan_entry(repo, from_plan):
    """Validates one --from-plan path and returns the (src, target) move to perform, or None when
    this entry is already consumed (moved, or gone) and there is nothing left to do. Called for
    every path before any move happens -- see _consume_plan_entries."""
    plan_root = pathlib.Path(cfq_lib_paths.plan_dir(repo)).resolve(strict=False)
    plan_done = plan_root / "done"
    src = pathlib.Path(from_plan).resolve(strict=False)

    if not src.exists():
        return None  # already gone -- idempotent no-op, matches a retried Park

    try:
        src.relative_to(plan_done)
        return None  # already consumed -- idempotent no-op
    except ValueError:
        pass

    try:
        src.relative_to(plan_root)
    except ValueError:
        errors.fail("INVALID_PATH", detail=f"--from-plan is outside plan/: {src}")
        return None  # unreachable -- errors.fail() exits

    return (src, free_archive_path(plan_done, src.name))


def _consume_plan_entries(repo, from_plan_list):
    # Every path is resolved -- and, on a bad one, errors.fail() exits -- before this list
    # comprehension finishes, so the os.replace() loop below never starts until every path in
    # from_plan_list has passed validation. One invalid path therefore leaves every entry in
    # place, valid ones included.
    moves = [
        move
        for move in (_resolve_plan_entry(repo, p) for p in from_plan_list)
        if move is not None
    ]
    if not moves:
        return
    plan_done = pathlib.Path(cfq_lib_paths.plan_dir(repo)).resolve(strict=False) / "done"
    plan_done.mkdir(parents=True, exist_ok=True)
    for src, target in moves:
        os.replace(str(src), str(target))


def _record_from_plan(batch_dir, from_plan_list):
    """Unions the basenames of every --from-plan argument into the batch's report.json
    `fromPlan` (sorted, no duplicates), creating the file first when it is missing."""
    cfq_report.ensure_report(str(batch_dir))
    path = batch_dir / "report.json"
    data = json.loads(path.read_text())
    names = {os.path.basename(p) for p in from_plan_list}
    names.update(n for n in data.get("fromPlan", []) if isinstance(n, str))
    merged = sorted(names)
    if data.get("fromPlan") == merged:
        return
    data["fromPlan"] = merged
    render.write_json(str(path), data)


def cmd_park(args):
    if args.priority not in ("high", "normal"):
        errors.die(f"{PROG}: priority must be high|normal, got '{args.priority}'")

    subprocess.run(cfq_argv("layout", "ensure", args.repo), stdout=subprocess.DEVNULL, check=True)

    d = pathlib.Path(cfq_lib_paths.impl_dir(args.repo)) / args.batch
    created = not d.exists()
    d.mkdir(parents=True, exist_ok=True)
    # .planning is born at `batch allocate` and removed by `batch ready` once plan-for-queue's lint
    # step goes clean. Park only refreshes an existing marker (heartbeat) -- it never re-creates one
    # on a directory that already existed without it, because that state means `ready` already ran
    # and re-setting the marker would silently hide a finished batch from implement-for-queue. A
    # directory park creates itself (a caller that skipped allocate) is new, so it gets the marker.
    marker = d / ".planning"
    if created or marker.exists():
        marker.write_text(render.now_iso() + "\n")
    else:
        print(
            f"{PROG}: warning: {args.batch} is already ready (no .planning) -- marker not re-set; "
            "after a correction, re-run `cfq lint` and `cfq batch ready`",
            file=sys.stderr,
        )

    priority_file = d / ".priority"
    if args.priority == "high":
        priority_file.write_text("high\n")
    else:
        priority_file.unlink(missing_ok=True)

    # .planStyle exists only for a lean batch; no flag leaves whatever a first park wrote.
    plan_style_file = d / ".planStyle"
    if args.plan_style == "lean":
        plan_style_file.write_text("lean\n")
    elif args.plan_style == "detailed":
        plan_style_file.unlink(missing_ok=True)

    depends_file = d / ".dependsOn"
    if args.depends:
        depends_file.write_text("\n".join(args.depends) + "\n")

    # Phase state follows the files pfq wrote: new ones are adopted as `open`, deleted ones drop.
    try:
        phase_state.init(d)
        phase_state.sync_files(d)
    except phase_state.PhaseStateError as e:
        errors.fail(e.code, e.message)

    subprocess.run(cfq_argv("registry", "add", args.repo), stdout=subprocess.DEVNULL, check=True)

    print(str(d))

    if args.from_plan:
        _consume_plan_entries(args.repo, args.from_plan)
        _record_from_plan(d, args.from_plan)

    portal_hook.sync(args.repo, batches=[args.batch])


def build_parser():
    parser = argparse.ArgumentParser(prog=PROG, add_help=True)
    parser.add_argument("repo")
    parser.add_argument("batch")
    parser.add_argument("priority")
    parser.add_argument("depends", nargs="*")
    parser.add_argument("--from-plan", dest="from_plan", action="append", default=None)
    parser.add_argument("--plan-style", dest="plan_style", choices=["detailed", "lean"], default=None)
    parser.set_defaults(func=cmd_park)
    return parser


def main(argv):
    parser = build_parser()
    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main(sys.argv[1:])
