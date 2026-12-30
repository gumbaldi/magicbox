#!/usr/bin/env python3
"""Build the report from the recorded state, without a model: report.py [<folder>].

With the folder of a plan, or of a repository after an audit, it first stores what the sessions used,
because the hosts delete old transcripts. Then it writes the pages of portal/ and their data for all
repositories: data/index.js and data/<repository>/<plan>.js, plus data.json, the index for analysis.
The data files are scripts because a browser does not load JSON from a local folder.
"""

import importlib.machinery
import importlib.util
import json
import os
import pathlib
import re
import statistics
import subprocess
import sys

sys.dont_write_bytecode = True
ROOT = pathlib.Path(__file__).resolve().parent.parent
loader = importlib.machinery.SourceFileLoader("cfq_cli", str(ROOT / "bin" / "cfq"))
cfq = importlib.util.module_from_spec(importlib.util.spec_from_loader("cfq_cli", loader))
loader.exec_module(cfq)

# USD per million tokens: input, cache write (5 min), cache read, output. List prices of Anthropic and
# OpenAI, 2026-12. Other models are counted in tokens only.
PRICES = {"fable": (8, 10, 0.20, 40), "opus": (4, 5, 0.20, 20), "sonnet": (2, 2.5, 0.10, 10),
          "haiku": (0.10, 0.125, 0.01, 0.50),
          "astra": (8, 8, 0.40, 40), "sol": (2, 2, 0.10, 10), "terra": (1, 1, 0.05, 5), "luna": (0.10, 0.10, 0.01, 0.50)}
PAUSE_S = 300  # a longer gap between two responses is waiting, not work
MANY_RED = 3  # red checks of one package that are worth a note
COSTLY, SAMPLES = 2.5, 5  # a package this many times over the median of its size, once there are enough


def price(model):
    return next((p for family, p in PRICES.items() if family in model), None)


# --- usage --------------------------------------------------------------------------------------


def responses(host, path):
    """[(time, model, [input, cache write, cache read, output])], every response once."""
    out = {}
    if host == "codex":
        for row in cfq.rows(path, '"token_usage_record"'):
            p = row.get("payload") or {}
            if row.get("type") == "token_usage_record" and p.get("thread_id") == path.stem[-36:]:
                u = p["usage"]
                read, write = u.get("cached_input_tokens") or 0, u.get("cache_write_input_tokens") or 0
                out[p.get("response_id")] = (row["timestamp"], p.get("model") or "?",
                                             [u["input_tokens"] - read - write, write, read, u["output_tokens"]])
    else:
        for row in cfq.rows(path, '"usage"'):
            msg = row.get("message") or {}
            if row.get("type") == "assistant" and isinstance(msg.get("usage"), dict):
                out[msg.get("id")] = (row["timestamp"], msg.get("model") or "?", [msg["usage"].get(k) or 0 for k in (
                    "input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")])
    return [(at[:19] + "Z", model, tokens) for at, model, tokens in out.values()]


def transcripts(host, sid):
    """[(role, name, file)] of a session and the agents it started."""
    main = cfq.transcript(host, sid)
    if not main:
        return []
    found = [("orchestrator", "", main)]
    if host == "claude":
        for f in (main.with_suffix("") / "subagents").glob("agent-*.jsonl"):
            meta = cfq.read_json(f.with_name(f.stem + ".meta.json"), {})
            kind = meta.get("agentType") or ""
            role = ("orchestrator" if kind.endswith(":lead") or kind == "lead" else
                    "worker" if kind.endswith("worker") else "reviewer" if kind.endswith("reviewer") else "search")
            found.append((role, meta.get("description") or kind, f))
        return found
    for f in main.parents[3].glob("*/*/*/rollout-*.jsonl"):
        if f.name > main.name:
            meta = next(cfq.rows(f, '"session_meta"'), {}).get("payload") or {}
            if sid in (meta.get("session_id"), meta.get("parent_thread_id")):
                source = meta.get("source") if isinstance(meta.get("source"), dict) else {}
                spawned = (source.get("subagent") or {}).get("thread_spawn") if isinstance(source.get("subagent"), dict) else None
                name = ((spawned or {}).get("agent_path") or "").split("/")[-1]
                role = ("approval" if not spawned else "orchestrator" if name.startswith("lead_plan_") else
                        "search" if name.startswith("search") else
                        "reviewer" if "review" in name and "package" not in name else "worker")
                found.append((role, name, f))
    return found


def active_seconds(times):
    seconds = sorted(cfq.datetime.datetime.strptime(t, "%Y-%m-%dT%H:%M:%SZ").timestamp() for t in times)
    return round(sum(b - a for a, b in zip(seconds, seconds[1:]) if b - a <= PAUSE_S))


def used(host, sid, start, end, closed=(), plan="", shared=()):
    """What a session and its agents used between two times, per package.

    A worker carries the package in its name. Everything else belongs to the package that was closed next;
    `closed` holds (time, package) of the commits. What follows the last commit belongs to no package.
    """
    total, times = {}, {}
    for role, name, path in transcripts(host, sid):
        named = re.search(r"package[ _-]?(\d\d)(?=\b|_)", name, re.I)
        tag = re.search(r"(?:^|[ _])plan_(\d+)(?=\b|_)", name, re.I) if plan else None
        if tag and tag.group(1) != plan:
            continue
        for at, model, tokens in responses(host, path):
            if not (start <= at <= end and any(tokens)):
                continue
            if not tag and any(a <= at <= b for a, b in shared):
                continue
            package = named.group(1) if named else "" if role == "reviewer" else next((n for t, n in closed if t >= at), "")
            row = total.setdefault((package, role, name, model), [0, 0, 0, 0, 0])
            for i, n in enumerate([1] + tokens):
                row[i] += n
            times.setdefault(package, []).append(at)
    rows = [dict(zip(("package", "role", "agent", "model", "turns", "input", "write", "read", "output"), (*key, *row)))
            for key, row in sorted(total.items())]
    return {"host": host, "rows": rows, "active": {p: active_seconds(t) for p, t in times.items()},
            "activeTotal": active_seconds(sum(times.values(), []))} if rows else None


def store_usage(folder):
    """Add what is readable now; what a vanished transcript once gave stays."""
    audits = folder / "audits.json"
    repo = folder if audits.is_file() else folder.parent.parent
    ends = []
    for f in repo.glob("*/*/state.json"):
        try:
            sessions = cfq.read_json(f, {}).get("sessions", [])
            lock = cfq.read_json(f.parent / "lock.json", {}) if f.parent != folder else {}
            for session in sessions:
                running = session["open"] and session["session"] == lock.get("session")
                ends.append({**session, "plan": f.parent.name, "running": running})
        except cfq.Fail:  # repair reports it
            pass

    def since(sid, end):  # planning and audits begin where the session's previous work on a plan ended
        return max([s["to"] for s in ends if s["session"] == sid and s["to"] < end] or [""])

    if repo == folder:
        data = cfq.read_json(audits, [])
        last = data[-1]
        last["usage"] = used(last["host"], last["session"], since(last["session"], last["at"]), last["at"])
        return cfq.write_json(audits, data)
    stored, state = cfq.read_json(folder / "usage.json", {}), cfq.Plan(folder).state
    closed = [(e["at"], e["package"]) for e in state.get("events", []) if e["event"] in ("commit", "blocked", "skipped")]
    for s in state.get("sessions", []):
        start = since(s["session"], s["to"]) if s["kind"] == "plan" else s["from"]
        # Charge untagged responses once, to the earliest active plan. The other plan's
        # last save may predate the response if its worker is still running.
        shared = [(e["from"], s["to"] if e["running"] else e["to"]) for e in ends
                  if e["session"] == s["session"] and e["kind"] == s["kind"] == "run"
                  and (e["from"], e["plan"]) < (s["from"], folder.name) and e["plan"] != folder.name]
        total = used(s["host"], s["session"], start, s["to"], [c for c in closed if s["from"] <= c[0] <= s["to"]],
                     folder.name.split("-")[0] if s["kind"] == "run" else "", shared)
        if total:
            stored[f"{s['kind']} {s['session']} {s['from']}"] = {"kind": s["kind"], **total}
    cfq.write_json(folder / "usage.json", stored)


def merged_rows(rows):
    """The same package, role, agent and model of several sessions as one row, with its list price."""
    total = {}
    for r in rows:
        key = tuple(r[k] for k in ("kind", "package", "role", "agent", "model"))
        total[key] = [a + r[k] for a, k in zip(total.get(key, [0] * 5), ("turns", "input", "write", "read", "output"))]
    out = []
    for key, (turns, *tokens) in sorted(total.items()):
        p = price(key[4])
        out.append({**dict(zip(("kind", "package", "role", "agent", "model"), key)), "turns": turns,
                    "input": tokens[0] + tokens[1], "read": tokens[2], "output": tokens[3],
                    "usd": round(sum(t * x for t, x in zip(tokens, p)) / 1e6, 5) if p else None})
    return out


def summed(rows):
    """{usd, unpriced, output, turns}, and None without rows, because unknown is not zero."""
    return {"usd": round(sum(r["usd"] or 0 for r in rows), 4), "unpriced": any(r["usd"] is None for r in rows),
            "output": sum(r["output"] for r in rows), "turns": sum(r["turns"] for r in rows)} if rows else None


# --- repositories ---------------------------------------------------------------------------------


def git(path, *args):
    p = subprocess.run(["git", *args], cwd=path, capture_output=True, text=True, timeout=20)
    return p.stdout.strip() if p.returncode == 0 else None


def commit_url(remote):
    m = re.match(r"(?:https?|ssh|git)://(?:[^@/]+@)?([^/:]+)(?::\d+)?/(.+?)(?:\.git)?/?$", remote or "") \
        or re.match(r"(?:[^@/]+@)?([^:/]+):(.+?)(?:\.git)?/?$", remote or "")
    return f"https://{m.group(1)}/{m.group(2)}/commit/" if m else ""


def refresh_git(repo):
    """What only Git knows. Stored, so that a report for one repository does not wait for all of them."""
    known = cfq.read_json(repo.dir / "git.json", {})
    if not repo.path.is_dir():
        return
    head = git(repo.path, "symbolic-ref", "--short", "refs/remotes/origin/HEAD")
    main = head or next((b for b in ("main", "master") if git(repo.path, "rev-parse", "--verify", "--quiet", b)), None)
    merged = known.get("merged", [])
    for plan in repo.plans("done"):
        last = plan.state.get("finished", {}).get("commit") or next(
            (p["commit"] for p in reversed(plan.all()) if p.get("commit")), None)
        if main and last and plan.id not in merged and git(repo.path, "merge-base", "--is-ancestor", last, main) is not None:
            merged = merged + [plan.id]
    audits = cfq.read_json(repo.dir / "audits.json", [])
    count = git(repo.path, "rev-list", "--count", f"{audits[-1]['commit']}..HEAD" if audits else "HEAD")
    cfq.write_json(repo.dir / "git.json", {"commitUrl": commit_url(git(repo.path, "remote", "get-url", "origin")),
                                            "main": main or "", "merged": merged, "sinceAudit": int(count or 0)})


def editor_url(path, editor, wsl=[]):
    if editor == "off":
        return ""
    if not wsl:  # the browser runs on Windows and reaches the folder only through the name of the distribution
        version = pathlib.Path("/proc/version")
        name = ""
        if version.is_file() and "microsoft" in version.read_text().lower():
            root = os.environ.get("WSL_DISTRO_NAME") or subprocess.run(
                ["wslpath", "-w", "/"], capture_output=True, text=True).stdout.strip().strip("\\").split("\\")[-1]
            name = root
        wsl.append(name)
    return f"{editor}://vscode-remote/wsl+{wsl[0]}{path}" if wsl[0] else f"{editor}://file{path}"


def inbox(repo):
    """One entry per line that starts a list item; indented lines belong to it."""
    entries = []
    for line in repo.inbox.read_text(encoding="utf-8").splitlines() if repo.inbox.is_file() else []:
        item = re.match(r"[-*] (?:(\d{4}-\d{2}-\d{2})[: ]*)?(.*)", line)
        if item:
            entries.append({"date": item.group(1) or "", "text": item.group(2)})
        elif entries and line.strip():
            entries[-1]["text"] += "\n" + line.strip()
    return entries


# --- plans ----------------------------------------------------------------------------------------


def package_texts(text):
    """({package: its part of the plan}, everything before the packages)."""
    parts, current, head, fenced = {}, None, [], False
    for line in text.splitlines():
        fenced = fenced != line.lstrip().startswith("```")
        heading = None if fenced else re.match(r"### (\d{2}) ", line)
        if heading:
            current = parts.setdefault(heading.group(1), [])
        elif not fenced and re.match(r"##? ", line):
            current = None
            head.append(line)
        else:
            (head if current is None else current).append(line)
    return {n: "\n".join(lines).strip() for n, lines in parts.items()}, "\n".join(head)


def section(text, title):
    m = re.search(rf"^## {title}\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    return m.group(1).strip() if m else ""


def flags_of(plan, packages, rows, missing):
    flags = []

    def flag(level, code, text, detail="", package="", at=""):
        acked = next((a for a in plan.state.get("acks", []) if (a["code"], a["package"]) == (code, package) and a["at"] >= at), None)
        flags.append({"level": level, "code": code, "text": text, "detail": detail, "package": package, "acked": acked})

    for name in missing:
        flag("warn", "after", "Comes after a plan that does not exist", name)
    for p in packages:
        last = lambda *kinds: max([e["at"] for e in p["history"] if e["event"] in kinds] or [""])
        if p["status"] == "blocked":
            flag("warn", "blocked", "Blocked", p["note"], p["id"], last("blocked"))
        if p["unchecked"]:
            flag("warn", "unchecked", "Committed without a check", p["unchecked"], p["id"], last("commit"))
        if p["red"] >= MANY_RED:
            flag("info", "red", f"{p['red']} red checks", "", p["id"], last("check"))
        if p["found"]:
            flag("info", "found", "Reading the change found what the checks did not", "; ".join(p["found"]), p["id"], last("commit"))
        if len(p["workers"]) > 1:
            flag("info", "escalated", "More than one worker model", ", ".join(p["workers"]), p["id"], last("commit"))
    finished = plan.state.get("finished") or {}
    if finished.get("untranslated"):
        flag("info", "untranslated", "Finished without all translations", finished["untranslated"], "", finished["at"])
    if finished and not rows:
        flag("info", "no-usage", "No usage recorded", "the transcripts of the sessions were not readable")
    return flags


def plan_data(plan, repo, known, cfg):
    state, events = plan.state, plan.state.get("events", [])
    stored = cfq.read_json(plan.path / "usage.json", {}).values()
    rows = merged_rows([{"kind": u["kind"], **r} for u in stored for r in u["rows"]])
    text = (plan.path / "plan.md").read_text(encoding="utf-8")
    texts, _ = package_texts(text)
    runs = [s for s in state.get("sessions", []) if s["kind"] == "run"]
    finished = state.get("finished")
    packages = []
    for p in plan.all():
        own = [e for e in events if e["package"] == p["id"]]
        checks, commits = [e for e in own if e["event"] == "check"], [e for e in own if e["event"] == "commit"]
        size = re.search(r"\s*\(([SML])\)$", p["title"])
        mine = [r for r in rows if r["package"] == p["id"] and r["kind"] == "run"]
        workers = sorted({r["model"] for r in mine if r["role"] == "worker"}, key=lambda m: (price(m) or (0,))[0])
        packages.append({
            "id": p["id"], "title": p["title"][:size.start()] if size else p["title"], "size": size.group(1) if size else "",
            "status": p["status"], "needs": p["needs"], "commit": p.get("commit", ""), "note": p.get("note", ""),
            "found": p.get("found", []), "defects": len(p.get("found", [])), "unchecked": commits[-1].get("unchecked", "") if commits and p["status"] == "done" else "",
            "checks": len(checks), "red": sum(not e["ok"] for e in checks), "greenFirst": bool(checks) and checks[0]["ok"],
            "files": sum(e.get("files", 0) for e in own), "added": sum(e.get("added", 0) for e in own),
            "removed": sum(e.get("removed", 0) for e in own), "workers": workers, "cost": summed(mine),
            "active": sum(u["active"].get(p["id"], 0) for u in stored if u["kind"] == "run") or None,
            "text": texts.get(p["id"], ""), "history": own})
    ids = [f.parent.name for f in repo.dir.glob("*/*/plan.md")]
    number = re.match(r"(\d+)-(\d{4}-\d{2}-\d{2})-", plan.id)
    models = {}
    for r in rows:
        models.setdefault(r["model"], []).append(r)
    part = lambda kind: {**(summed([r for r in rows if r["kind"] == kind]) or {"usd": None}),
                         "active": sum(u["activeTotal"] for u in stored if u["kind"] == kind)}
    index = {
        "repo": repo.dir.name, "id": plan.id, "number": number.group(1) if number else "", "title": plan.title,
        "goal": section(text, "Goal").split("\n\n")[0],
        "status": "done" if finished else "started" if state.get("branch") else "waiting" if plan.waits else "parked",
        "high": bool(state.get("high")), "after": [(cfq.matching(n, ids) or [n])[0] for n in plan.after], "waits": plan.waits,
        "parked": next((s["to"] for s in state.get("sessions", []) if s["kind"] == "plan"), ""),
        "started": runs[0]["from"] if runs else "", "finished": finished["at"] if finished else "",
        "seen": max([s["to"] for s in state.get("sessions", [])] or [""]),
        "tools": sorted({s["host"] for s in state.get("sessions", [])}), "branch": state.get("branch", ""),
        "merged": plan.id in known.get("merged", []), "plan": part("plan"), "run": part("run"),
        "models": {m: summed(r) for m, r in models.items()},
        "flags": flags_of(plan, packages, rows, [n for n in plan.after if not cfq.matching(n, ids)]),
        "packages": [{k: v for k, v in p.items() if k not in ("text", "history", "note", "found")} for p in packages]}
    return index, {**index, "packages": packages, "usage": rows, "text": text, "sessions": state.get("sessions", []),
                   "base": state.get("base", ""), "plannedAt": state.get("plannedAt", ""), "finish": finished,
                   "folder": str(plan.path), "editor": editor_url(plan.path, cfg["editor"]), "path": str(repo.path)}


def mark_costly(plans):
    """Notes on packages far above the usual price of their size."""
    by_size = {}
    for p in plans:
        for k in p["packages"]:
            if k["status"] == "done" and k["size"] and k["cost"]:
                by_size.setdefault(k["size"], []).append(k["cost"]["usd"])
    for p in plans:
        for k in p["packages"]:
            costs = by_size.get(k["size"], [])
            if k["cost"] and len(costs) >= SAMPLES and k["cost"]["usd"] > COSTLY * statistics.median(costs) > 0:
                times = k["cost"]["usd"] / statistics.median(costs)
                p["flags"].append({"level": "info", "code": "costly", "text": f"{times:.1f} times the usual price of its size",
                                   "detail": "", "package": k["id"], "acked": None})


def collect(only=None):
    repos, plans, details = [], [], {}
    for f in sorted((cfq.cfq_home() / "repos").glob("*/repo.json")):
        repo = cfq.Repo(f.parent)
        try:
            cfg = repo.config()
            if only in (None, repo.dir):
                refresh_git(repo)
            known = cfq.read_json(repo.dir / "git.json", {})
            audits = cfq.read_json(repo.dir / "audits.json", [])
        except (cfq.Fail, subprocess.TimeoutExpired) as exc:  # one broken repository must not hide the others
            print(f"{repo.path.name}: {exc}", file=sys.stderr)
            continue
        broken = []
        for where in ("plans", "done"):
            for plan in repo.plans(where):
                try:
                    index, detail = plan_data(plan, repo, known, cfg)
                except cfq.Fail as exc:
                    broken.append(f"{plan.id}: {exc}")
                    continue
                plans.append(index)
                details[f"{repo.dir.name}/{plan.id}"] = detail
            broken += repo.broken
        since = known.get("sinceAudit", 0)
        repos.append({
            "key": repo.dir.name, "name": repo.path.name, "path": str(repo.path), "commitUrl": known.get("commitUrl", ""),
            "main": known.get("main", ""), "inbox": inbox(repo), "broken": broken, "sinceAudit": since,
            "auditDue": 0 < cfg["auditEvery"] <= since,
            "audits": [{**{k: a[k] for k in ("at", "result", "host")}, "cost": summed(merged_rows(
                [{"kind": "audit", **r} for r in (a.get("usage") or {}).get("rows", [])]))} for a in reversed(audits)]})
    mark_costly(plans)
    plans.sort(key=lambda p: (p["finished"] or p["seen"], p["id"]), reverse=True)
    return {"cli": str(ROOT / "bin" / "cfq"), "repos": repos, "plans": plans}, details


def write_changed(path, text):
    if not path.is_file() or path.read_text(encoding="utf-8") != text:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def script(key, data):
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return f"(window.CFQ_DATA = window.CFQ_DATA || {{}})[{json.dumps(key)}] = {text};\n"


def main():
    folder = pathlib.Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else None
    if folder:
        store_usage(folder)
    own = cfq.read_json(cfq.cfq_home() / "config.json", {}).get("reportDir")
    target = pathlib.Path(own).expanduser() if own else cfq.cfq_home() / "reports"
    index, details = collect(folder and next(d for d in (folder, *folder.parents) if (d / "repo.json").is_file()))
    for name in ("index.html", "app.js", "style.css"):
        write_changed(target / name, (ROOT / "portal" / name).read_text(encoding="utf-8"))
    write_changed(target / "data" / "index.js", script("index", index))
    write_changed(target / "data.json", json.dumps(index, indent=1, ensure_ascii=False))
    for key, detail in details.items():
        write_changed(target / "data" / f"{key}.js", script(key, detail))
    for repo in index["repos"]:  # plans that were deleted or renamed
        for f in (target / "data" / repo["key"]).glob("*.js"):
            if f"{repo['key']}/{f.stem}" not in details:
                f.unlink()
    print(f"Report: {target / 'index.html'}")


if __name__ == "__main__":
    try:
        main()
    except (cfq.Fail, OSError) as exc:
        sys.exit(str(exc))
