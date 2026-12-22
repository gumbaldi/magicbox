#!/usr/bin/env python3
"""Build the report from the recorded state, without a model: report.py [<folder>].

With the folder of a plan, or of a repository after an audit, it first stores what the sessions used, because the hosts delete old
transcripts. Then it writes index.html, to read, and data.json, to analyse, for all repositories.
"""

import collections
import html
import importlib.machinery
import importlib.util
import json
import pathlib
import sys

sys.dont_write_bytecode = True
CLI = pathlib.Path(__file__).resolve().parent.parent / "bin" / "cfq2"
loader = importlib.machinery.SourceFileLoader("cfq2_cli", str(CLI))
cfq2 = importlib.util.module_from_spec(importlib.util.spec_from_loader("cfq2_cli", loader))
loader.exec_module(cfq2)

# USD per million tokens: input, cache write (5 min), cache read, output. List prices of Anthropic and
# OpenAI, 2026-12. Other models are counted in tokens only.
PRICES = {"fable": (8, 10, 0.20, 40), "opus": (4, 5, 0.20, 20), "sonnet": (2, 2.5, 0.10, 10),
          "haiku": (0.10, 0.125, 0.01, 0.50),
          "astra": (8, 8, 0.40, 40), "sol": (2, 2, 0.10, 10), "terra": (1, 1, 0.05, 5), "luna": (0.10, 0.10, 0.01, 0.50)}


# --- usage --------------------------------------------------------------------------------------


def responses(host, path):
    """{response id: (time, model, [input, cache write, cache read, output])}, each counted once."""
    out = {}
    if host == "codex":
        for row in cfq2.rows(path, '"token_usage_record"'):
            p = row.get("payload") or {}
            if row.get("type") == "token_usage_record" and p.get("thread_id") == path.stem[-36:]:
                u = p["usage"]
                read, write = u.get("cached_input_tokens") or 0, u.get("cache_write_input_tokens") or 0
                out[p.get("response_id")] = (row["timestamp"], p.get("model") or "?",
                                             [u["input_tokens"] - read - write, write, read, u["output_tokens"]])
    else:
        for row in cfq2.rows(path, '"usage"'):
            msg = row.get("message") or {}
            if row.get("type") == "assistant" and isinstance(msg.get("usage"), dict):
                out[msg.get("id")] = (row["timestamp"], msg.get("model") or "?", [msg["usage"].get(k) or 0 for k in (
                    "input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")])
    return out


def transcripts(host, sid):
    main = cfq2.transcript(host, sid)
    if not main:
        return []
    if host == "claude":
        agents = (main.with_suffix("") / "subagents").glob("agent-*.jsonl")
        return [("orchestrator", main)] + [("agents", f) for f in agents]
    found = [("orchestrator", main)]
    for f in main.parents[3].glob("*/*/*/rollout-*.jsonl"):
        if f.name > main.name:
            meta = next(cfq2.rows(f, '"session_meta"'), {}).get("payload") or {}
            if sid in (meta.get("session_id"), meta.get("parent_thread_id")):
                found.append(("agents", f))
    return found


def used(kind, host, sid, start, end):
    total = {}
    for role, path in transcripts(host, sid):
        for at, model, tokens in responses(host, path).values():
            if start <= at[:19] + "Z" <= end and any(tokens):
                row = total.setdefault(f"{kind}/{role}/{model}", [0, 0, 0, 0, 0])
                for i, n in enumerate([1] + tokens):
                    row[i] += n
    return total


def store_usage(folder):
    """Add what is readable now; what a vanished transcript once gave stays."""
    audits = folder / "audits.json"
    repo = folder if audits.is_file() else folder.parent.parent
    ends = [s for f in repo.glob("*/*/state.json") for s in cfq2.read_json(f, {}).get("sessions", [])]

    def since(sid, end):  # planning and audits begin where the session's previous work on a plan ended
        return max([s["to"] for s in ends if s["session"] == sid and s["to"] < end] or [""])

    if repo == folder:
        data = cfq2.read_json(audits, [])
        last = data[-1]
        last["usage"] = used("audit", last["host"], last["session"], since(last["session"], last["at"]), last["at"])
        cfq2.write_json(audits, data)
        return
    stored = cfq2.read_json(folder / "usage.json", {})
    for s in cfq2.Plan(folder).state.get("sessions", []):
        start = since(s["session"], s["to"]) if s["kind"] == "plan" else s["from"]
        total = used(s["kind"], s["host"], s["session"], start, s["to"])
        if total:
            stored[f"{s['kind']} {s['session']} {s['from']}"] = total
    cfq2.write_json(folder / "usage.json", stored)


# --- data ---------------------------------------------------------------------------------------


def usage_rows(sessions):
    total = {}
    for session in sessions:
        for key, row in session.items():
            total[key] = [a + b for a, b in zip(total.get(key, [0] * 5), row)]
    out = []
    for key, (turns, *tokens) in sorted(total.items()):
        kind, role, model = key.split("/", 2)
        price = next((p for f, p in PRICES.items() if f in model), None)
        out.append({"kind": kind, "role": role, "model": model, "turns": turns,
                    "input": sum(tokens[:3]), "output": tokens[3],
                    "usd": round(sum(t * p for t, p in zip(tokens, price)) / 1e6, 4) if price else None})
    return out


def plan_data(folder, repo):
    plan = cfq2.Plan(folder)
    state, events = plan.state, plan.state.get("events", [])
    packages = []
    for p in plan.all():
        own = [e for e in events if e["package"] == p["id"]]
        checks = [e for e in own if e["event"] == "check"]
        packages.append({
            "id": p["id"], "title": p["title"], "status": p["status"], "needs": p["needs"],
            "commit": p.get("commit", ""), "note": p.get("note", ""), "found": p.get("found", []),
            "checks": len(checks), "red": sum(not e["ok"] for e in checks), "history": own,
            "files": sum(e.get("files", 0) for e in own), "added": sum(e.get("added", 0) for e in own),
            "removed": sum(e.get("removed", 0) for e in own)})
    runs = [s for s in state.get("sessions", []) if s["kind"] == "run"]
    return {
        "repo": repo, "id": plan.id, "title": plan.title, "branch": state.get("branch", ""),
        "status": "done" if state.get("finished") else "started" if state.get("branch") else "parked",
        "finished": state.get("finished"), "started": runs[0]["from"] if runs else "",
        "sessions": state.get("sessions", []), "packages": packages, "usage": usage_rows(cfq2.read_json(folder / "usage.json", {}).values()),
        "text": (folder / "plan.md").read_text(encoding="utf-8")}


def collect():
    plans, audits = [], []
    for f in sorted((cfq2.cfq_home() / "repos").glob("*/repo.json")):
        repo = pathlib.Path(cfq2.read_json(f, {})["path"]).name
        audits += [{"repo": repo, **a, "usage": usage_rows([a.get("usage", {})])} for a in cfq2.read_json(f.parent / "audits.json", [])]
        for plan in f.parent.glob("*/*/plan.md"):
            try:
                plans.append(plan_data(plan.parent, repo))
            except cfq2.Fail as exc:  # a plan broken by hand must not hide the others
                print(f"{plan}: {exc}", file=sys.stderr)
    plans.sort(key=lambda p: (p["finished"]["at"] if p["finished"] else p["started"] or p["id"], p["id"]), reverse=True)
    return {"plans": plans, "audits": sorted(audits, key=lambda a: a["at"], reverse=True)}


# --- page ---------------------------------------------------------------------------------------

STYLE = """
:root{color-scheme:light dark;--line:light-dark(#d8dbe0,#3a3f47);--dim:light-dark(#5d6570,#9aa3af);--box:light-dark(#f5f6f8,#1f2329)}
body{font:15px/1.5 system-ui,sans-serif;max-width:1100px;margin:2rem auto;padding:0 1rem}
h1{font-size:1.5rem}h2{font-size:1.15rem;margin-top:2.2rem}h3{font-size:1rem;margin:1.2rem 0 .3rem}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}
th,td{text-align:left;vertical-align:top;padding:.35rem .6rem;border-bottom:1px solid var(--line)}
th{color:var(--dim);font-weight:500}.n{text-align:right;white-space:nowrap}
details.plan{border:1px solid var(--line);border-radius:8px;margin:.5rem 0;padding:.5rem .8rem}
summary{cursor:pointer}.dim{color:var(--dim)}pre{background:var(--box);padding:.8rem;border-radius:6px;white-space:pre-wrap}
.scroll{overflow-x:auto}
"""


def esc(value):
    return html.escape(str(value))


def table(head, body):
    """Columns whose heading starts with '#' hold numbers."""
    css = ["n" if h.startswith("#") else "" for h in head]
    line = lambda tag, cells: "<tr>" + "".join(f'<{tag} class="{c}">{esc(v)}</{tag}>' for c, v in zip(css, cells)) + "</tr>"
    return ('<div class="scroll"><table>' + line("th", [h.lstrip("#") for h in head])
            + "".join(line("td", row) for row in body) + "</table></div>")


def money(rows):
    known = [r["usd"] for r in rows if r["usd"] is not None]
    if not rows:
        return "unknown"
    text = f"${sum(known):.2f}" if known else ""
    return " + ".join(filter(None, [text, "tokens without a price" if len(known) < len(rows) else ""]))


def plan_html(p):
    done = sum(k["status"] in ("done", "skipped") for k in p["packages"])
    head = f"{done}/{len(p['packages'])} packages · {p['status']} · {money(p['usage'])}"
    parts = [f"<details class=plan><summary><b>{esc(p['title'])}</b> <span class=dim>{esc(p['repo'])} · {esc(p['id'])} · {esc(head)}</span></summary>"]
    parts.append(table(["Package", "Status", "Commit", "#Files", "#Lines", "#Checks", "#Red"], [
        [f"{k['id']} {k['title']}", k["status"], k["commit"][:9], k["files"], f"+{k['added']} -{k['removed']}", k["checks"], k["red"]]
        for k in p["packages"]]))
    notes = [f"{k['id']}: {k['note']}" for k in p["packages"] if k["note"]]
    found = [f"{k['id']}: {t}" for k in p["packages"] for t in k["found"]]
    reds = [f"{k['id']}, {e['at']}: {c}" for k in p["packages"] for e in k["history"] if e["event"] == "check" for c in e["failed"]]
    for title, items in (("Defects the checks did not find", found), ("Red checks", reds), ("Notes", notes)):
        if items:
            parts.append(f"<h3>{title}</h3><ul>" + "".join(f"<li>{esc(i)}</li>" for i in items) + "</ul>")
    if p["finished"]:
        parts.append(f"<h3>Final review</h3><p>{esc(p['finished']['review'])}</p>")
    parts.append("<h3>Usage</h3>" + table(["Work", "Who", "Model", "#Turns", "#Input", "#Output", "#List price"], [
        ["planning" if u["kind"] == "plan" else "implementation", u["role"], u["model"], u["turns"],
         f"{u['input'] / 1e6:.2f}M", f"{u['output'] / 1e3:.1f}k", "" if u["usd"] is None else f"${u['usd']:.2f}"]
        for u in p["usage"]]))
    parts.append("<h3>Sessions</h3>" + table(["Work", "Tool", "From", "To"], [
        ["planning" if s["kind"] == "plan" else "implementation", s["host"], s["from"], s["to"]] for s in p["sessions"]]))
    parts.append(f"<details><summary>Plan</summary><pre>{esc(p['text'])}</pre></details></details>")
    return "".join(parts)


def page(data):
    months = collections.OrderedDict()
    for p in data["plans"]:
        if p["finished"]:
            months.setdefault((p["finished"]["at"][:7], p["repo"]), []).append(p)
    rows = []
    for (month, repo), plans in months.items():
        packages = [k for p in plans for k in p["packages"]]
        rows.append([month, repo, len(plans), len(packages),
                     money([u for p in plans for u in p["usage"] if u["kind"] == "plan"]),
                     money([u for p in plans for u in p["usage"] if u["kind"] == "run"]),
                     sum(k["red"] for k in packages), sum(len(k["found"]) for k in packages)])
    parts = ["<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width'>"
             f"<title>cfq report</title><style>{STYLE}</style><h1>cfq report</h1>"]
    for title, wanted in (("Open plans", False), ("Finished plans", True)):
        plans = [p for p in data["plans"] if bool(p["finished"]) == wanted]
        parts.append(f"<h2>{title}</h2>" + ("".join(map(plan_html, plans)) or "<p class=dim>None</p>"))
    parts.append("<h2>By month</h2>" + table(["Month", "Repository", "#Plans", "#Packages", "#Planning", "#Implementation",
                                               "#Red checks", "#Defects they missed"], rows))
    parts.append("<h2>Audits</h2>" + (table(["Date", "Repository", "Result", "#List price"], [
        [a["at"][:10], a["repo"], a["result"], money(a["usage"])] for a in data["audits"]]) if data["audits"] else "<p class=dim>None</p>"))
    return "\n".join(parts) + "</html>\n"


def main():
    if len(sys.argv) > 1:
        store_usage(pathlib.Path(sys.argv[1]).resolve())
    own = cfq2.read_json(cfq2.cfq_home() / "config.json", {}).get("reportDir")
    target = pathlib.Path(own).expanduser() if own else cfq2.cfq_home() / "reports"
    data = collect()
    cfq2.write_json(target / "data.json", data)
    (target / "index.html").write_text(page(data), encoding="utf-8")
    print(f"Report: {target / 'index.html'}")


if __name__ == "__main__":
    try:
        main()
    except (cfq2.Fail, OSError) as exc:
        sys.exit(str(exc))
