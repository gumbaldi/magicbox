#!/usr/bin/env python3
# Usage: cfq_flag.py ack <repo-root> <batch> --code <code> [--phase <slug>] [--note <text>]
#        cfq_flag.py unack <repo-root> <batch> --code <code> [--phase <slug>]
#        cfq_flag.py list <repo-root> [--json]
"""Acknowledge a portal warning so it stops counting as a problem.

An acknowledgement is a record in the batch's own `report.json` under `acks`. Its fingerprint is
`(code, phase, text, detail, attempt)`, taken from the flag as the portal's batch data file currently
shows it; the next portal sync marks the matching flag `acked` and drops it from every count. A
changed text, cause line or attempt number no longer matches, so the warning comes back.
"""

import argparse
import json
import os
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import cfq_portal  # noqa: E402
import cfq_report  # noqa: E402
import cfq_scan  # noqa: E402
from cfq_lib import errors  # noqa: E402
from cfq_lib import flags as cfq_flags  # noqa: E402
from cfq_lib import portal_hook  # noqa: E402
from cfq_lib import render  # noqa: E402

PROG = "cfq_flag.py"


def batch_dir_of(repo_root, name):
    scan = cfq_scan.scan_repo(repo_root)
    for b in (scan or {}).get("batches") or []:
        if b["name"] == name:
            return cfq_portal.batch_directory(repo_root, b)
    errors.fail("NO_BATCH", detail=f"no batch named {name} in {repo_root}")


def read_report(bd):
    path = os.path.join(str(bd), "report.json")
    with open(path) as fh:
        return path, json.load(fh)


def cmd_ack(args):
    repo = str(pathlib.Path(args.repo).resolve())
    if args.code not in cfq_flags.ACKABLE_CODES:
        errors.fail("NOT_ACKABLE", detail=f"a {args.code} warning cannot be acknowledged")
    bd = batch_dir_of(repo, args.batch)
    payload = cfq_portal.read_data_payload(cfq_portal.data_dir(repo) / "batch" / f"{args.batch}.js")
    if payload is None:
        errors.fail("NO_PORTAL_DATA", detail=f"no portal data for {args.batch}",
                    action=f"run cfq portal sync {repo} first")
    flag = next((f for f in payload.get("flags") or []
                 if f.get("level") == "warn" and f.get("code") == args.code and f.get("phase") == args.phase), None)
    if flag is None:
        errors.fail("NO_SUCH_FLAG", detail=f"{args.batch} has no {args.code} warning"
                    + (f" for phase {args.phase}" if args.phase else ""))
    record = {"code": flag["code"], "phase": flag.get("phase"), "text": flag["text"],
              "detail": flag.get("detail") or "", "attempt": flag.get("attempt"),
              "at": render.now_iso(), "note": args.note or ""}
    cfq_report.ensure_report(str(bd))
    path, data = read_report(bd)
    acks = data.get("acks") if isinstance(data.get("acks"), list) else []
    kept = [a for a in acks if not (isinstance(a, dict) and a.get("code") == args.code
                                    and a.get("phase") == args.phase)]
    data["acks"] = kept + [record]
    render.write_json(path, data)
    portal_hook.sync(repo, [args.batch])
    print(render.dump_json({"status": "OK", "acked": record}))


def cmd_unack(args):
    repo = str(pathlib.Path(args.repo).resolve())
    bd = batch_dir_of(repo, args.batch)
    removed = 0
    if os.path.isfile(os.path.join(str(bd), "report.json")):
        path, data = read_report(bd)
        acks = data.get("acks") if isinstance(data.get("acks"), list) else []
        kept = [a for a in acks if not (isinstance(a, dict) and a.get("code") == args.code
                                        and (args.phase is None or a.get("phase") == args.phase))]
        removed = len(acks) - len(kept)
        if removed:
            data["acks"] = kept
            render.write_json(path, data)
            portal_hook.sync(repo, [args.batch])
    print(render.dump_json({"status": "OK", "removed": removed}))


def cmd_list(args):
    repo = str(pathlib.Path(args.repo).resolve())
    scan = cfq_scan.scan_repo(repo)
    records = []
    for b in (scan or {}).get("batches") or []:
        report = cfq_portal.load_report(cfq_portal.batch_directory(repo, b))
        for rec in cfq_portal.ack_records(report):
            records.append(dict(rec, batch=b["name"]))
    if args.json:
        print(render.dump_json(records))
        return
    for r in records:
        print(f"{r['batch']}  {r.get('phase') or '-'}  {r.get('code')}  {r.get('text')}  ({r.get('at')})")


def build_parser():
    parser = argparse.ArgumentParser(prog=PROG, add_help=True)
    sub = parser.add_subparsers(dest="cmd")

    p = sub.add_parser("ack")
    p.add_argument("repo")
    p.add_argument("batch")
    p.add_argument("--code", required=True)
    p.add_argument("--phase", default=None)
    p.add_argument("--note", default="")
    p.set_defaults(func=cmd_ack)

    p = sub.add_parser("unack")
    p.add_argument("repo")
    p.add_argument("batch")
    p.add_argument("--code", required=True)
    p.add_argument("--phase", default=None)
    p.set_defaults(func=cmd_unack)

    p = sub.add_parser("list")
    p.add_argument("repo")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_list)

    return parser


def main(argv):
    args = build_parser().parse_args(argv)
    func = getattr(args, "func", None)
    if func is None:
        errors.die(
            f"usage: {PROG} ack <repo-root> <batch> --code <code> [--phase <slug>] [--note <text>] | "
            f"unack <repo-root> <batch> --code <code> [--phase <slug>] | list <repo-root> [--json]"
        )
        return
    func(args)


if __name__ == "__main__":
    main(sys.argv[1:])
