#!/usr/bin/env python3
# Usage: cfq_lint.py <batch-dir>
"""Lints a parked batch of phase plans before pfq hands it off. Reports, never repairs, never
aborts on soft findings (`depends`, `changes-steps`, `summary-missing`, `haiku-size`, `placeholder`,
`out-of-scope-missing`, `context-overview`, `context-roadmap` and `verification-reporter-filter` are
warn-only, and `model-reason` is
warn-only in a relaxed batch; none of them affects the exit code).

Three rules resolve a file that no phase has created yet, against the plan itself: a bare absolute
path that is not on disk is accepted while a pending phase creates it (an earlier phase of the same
batch, or any phase of a `.dependsOn` batch that is still queued); a second phase that marks the
same path `(new)` is a `duplicate-new` finding; and `stale-new` is a `warn:` line, not a finding,
for the next pending phase of a batch that has left planning (no `.planning` file).

Ported from cfq-lint.sh -- a port, not a redesign: every finding string, the `warn:` prefix, the
exit-code rule and the `## Size` degradation are carried over verbatim.

`verification-filter` is a finding: a `unittest ... -k "<a> or <b>"` command treats the quoted
text as one literal name pattern, matches no test and still ends in "OK".
"""

import argparse
import json
import os
import pathlib
import re
import shlex
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from cfq_brief import _repo_root_from_batch_dir, has_numbered_steps, parse_phase_body  # noqa: E402
from cfq_lib import phase_state, proc as cfq_proc, queue as cfq_queue  # noqa: E402
from cfq_lib import sections  # noqa: E402

PROG = "cfq_lint.py"

BULLET_RE = re.compile(r"^- `([^`]*)`")
UNITTEST_K_RE = re.compile(r"\bunittest\b.*?\s-k\s+([\"'])(.*?)\1")
K_EXPR_RE = re.compile(r"(^|\s)(or|and|not)(\s|$)")
NODE_TEST_RE = re.compile(r"\bnode\b[^|]*\s--test\b")
TAP_FILTER_RE = re.compile(r"\|\s*(?:e?grep|rg)\b[^|]*(?:\bok\b|#\s*\(?(?:pass|fail|tests)\b|\^#)")
PLACEHOLDER_RE = re.compile(r"\b(TBD|TODO)\b|handle edge cases", re.IGNORECASE)
HAIKU_MAX_STEPS = 8
HAIKU_MAX_FILES = 5
GREP_DRY_RUN_TIMEOUT = 10
EMPTY_EXPECT_RE = re.compile(
    r"prints nothing|no output|matches nothing|must match nothing|exit 1", re.IGNORECASE)
LIST_FILES_RE = re.compile(r"-[A-Za-z]*l[A-Za-z]*")
GREP_SHORT_OPTIONS = frozenset("nlLiEFwIchHqe")
GREP_LONG_OPTIONS = frozenset({
    "--files-with-matches", "--files-without-match", "--count", "--line-number",
    "--ignore-case", "--extended-regexp", "--fixed-strings", "--word-regexp",
})


def has_heading(text, heading):
    """True when `## <heading>` opens a line outside a fenced code block."""
    pattern = re.compile(rf"## {re.escape(heading)}(?:\s|$)")
    lines = text.split("\n")
    flags = sections.fence_flags(lines)
    return any(pattern.match(line) and not flags[i] for i, line in enumerate(lines))


def extract_section(text, heading):
    """Mirrors the shell version's awk state machine, not a sed range: stops before the next
    "## " heading (or at end-of-file), excluding both the opening heading line and the closing
    one -- a sed range would print through EOF when the heading is the file's last one. A "## "
    line inside a fenced code block is no heading."""
    pattern_start = re.compile(rf"^## {re.escape(heading)}(?:\s|$)")
    out = []
    started = False
    lines = text.split("\n")
    flags = sections.fence_flags(lines)
    for i, line in enumerate(lines):
        if not started:
            if pattern_start.match(line) and not flags[i]:
                started = True
            continue
        if line.startswith("## ") and not flags[i]:
            break
        out.append(line)
    return "\n".join(out)


def extract_files_section(text):
    """Mirrors `sed -n '/^## Affected Files/,/^## /p'`: inclusive of both the opening heading and
    the closing one (or EOF) -- fine here since only the `- \\`...\\`` bullet lines are used. A
    "## " line inside a fenced code block is no heading."""
    out = []
    started = False
    lines = text.split("\n")
    flags = sections.fence_flags(lines)
    for i, line in enumerate(lines):
        if not started:
            if line.startswith("## Affected Files") and not flags[i]:
                started = True
                out.append(line)
            continue
        out.append(line)
        if line.startswith("## ") and not flags[i]:
            break
    return "\n".join(out)


def phase_num(name):
    return name[:2] if len(name) >= 3 and name[2] == "-" and name[:2].isdigit() else None


def affected_entries(text):
    """The `(path, is_new)` pairs of a phase text's `## Affected Files` bullets."""
    out = []
    for line in extract_files_section(text).split("\n"):
        if not line.startswith("- `"):
            continue
        m = BULLET_RE.match(line)
        path = m.group(1) if m else ""
        if path:
            out.append((path, "(new)" in line))
    return out


def touched_paths(batch_dir):
    """Absolute paths that any phase of the batch, or of a `.dependsOn` batch (under `impl/` or
    `impl/done/`), lists under `## Affected Files`, `(new)` entries included."""
    dirs = [batch_dir]
    for dep in cfq_queue.read_depends(batch_dir):
        dirs.extend(c for c in (batch_dir.parent / dep, batch_dir.parent / "done" / dep) if c.is_dir())
    touched = set()
    for directory in dirs:
        for path in phase_state.phase_files(directory).values():
            try:
                text = path.read_text()
            except OSError:
                continue
            touched.update(entry for entry, _ in affected_entries(text))
    return touched


def _grep_options_allowed(args):
    """True when every option of a `git grep` line (the tokens after `git grep`) is on the
    allowlist. Options that start a program (`-O`, `--open-files-in-pager`), read patterns from
    a file (`-f`) or leave the repository (`--no-index`) are not. Everything after `--` is a
    pathspec; the token after `-e` is a pattern."""
    i = 0
    while i < len(args):
        token = args[i]
        i += 1
        if token == "--":
            return True
        if not token.startswith("-") or token == "-":
            continue
        if token.startswith("--"):
            if token not in GREP_LONG_OPTIONS:
                return False
            continue
        letters = token[1:]
        if not set(letters) <= GREP_SHORT_OPTIONS or "e" in letters[:-1]:
            return False
        if letters.endswith("e"):
            if i >= len(args):
                return False
            i += 1
    return True


def _lone_grep_tokens(text):
    """`(command line, tokens)` of the one `git grep` line a Verification section checks for an
    empty result, or None when the section does not qualify."""
    lines = text.split("\n")
    flags = sections.fence_flags(lines)
    prose = "\n".join(line for line, fenced in zip(lines, flags) if not fenced)
    if not EMPTY_EXPECT_RE.search(prose):
        return None
    commands = [line.strip() for line, fenced in zip(lines, flags)
                if fenced and line.strip() and not line.strip().startswith("```")]
    if len(commands) != 1:
        return None
    lex = shlex.shlex(commands[0], posix=True, punctuation_chars=True)
    try:
        tokens = list(lex)
    except ValueError:
        return None
    if tokens[:2] != ["git", "grep"] or not _grep_options_allowed(tokens[2:]):
        return None
    punctuation = set(lex.punctuation_chars)
    for token in tokens:
        if token.startswith("$") or set(token) <= punctuation:
            return None
    return commands[0], tokens


def dry_run_greps(name, text, repo_root, touched):
    """The `verification-grep-hit` warning for one phase text: its lone `git grep` check that
    must match nothing is run once, read-only, and every hit in a file no phase changes counts.
    A check that does not qualify, exits 2 or more, times out or cannot start gives no warning."""
    if not has_heading(text, "Verification"):
        return []
    found = _lone_grep_tokens(extract_section(text, "Verification"))
    if found is None:
        return []
    command, tokens = found
    try:
        env = dict(os.environ, GIT_PAGER="cat", PAGER="cat")
        proc = subprocess.run(
            ["git", "--no-pager", "-c", "core.pager=cat"] + tokens[1:], cwd=str(repo_root),
            capture_output=True, text=True, timeout=GREP_DRY_RUN_TIMEOUT, env=env)
    except (subprocess.TimeoutExpired, OSError):
        return []
    if proc.returncode != 0:
        return []
    options = tokens[2:tokens.index("--")] if "--" in tokens else tokens[2:]
    names_only = any(LIST_FILES_RE.fullmatch(t) or t == "--files-with-matches" for t in options)
    hits = []
    for line in proc.stdout.splitlines():
        if not line:
            continue
        rel = line if names_only else line.split(":", 1)[0]
        absolute = str(repo_root / rel)
        if absolute not in touched:
            hits.append(absolute)
    if not hits:
        return []
    return [
        f"warn: {name}: verification-grep-hit: '{command}' matches {len(hits)} line(s) in "
        f"{len(set(hits))} file(s) that no phase of this batch changes (first: {hits[0]})"
    ]


def _creators_of(batch_dir, label_prefix, own, creators):
    try:
        recs = phase_state.phases(batch_dir)
    except phase_state.PhaseStateError:
        return
    for rec in recs:
        if rec["path"] is None:
            continue
        for path, is_new in affected_entries(rec["path"].read_text()):
            if is_new and path.startswith("/"):
                creators.setdefault(path, []).append({
                    "label": label_prefix + rec["slug"], "slug": rec["slug"],
                    "status": rec["status"], "own": own,
                })


def collect_creators(d):
    """absolute path -> creators (`label`, `slug`, `status`, `own`): the phases of `d` itself,
    then those of each `.dependsOn` batch lying next to `d` (not under `done/`)."""
    creators = {}
    _creators_of(d, "", True, creators)
    for dep in cfq_queue.read_depends(d):
        dep_dir = d.parent / dep
        if dep_dir.is_dir():
            _creators_of(dep_dir, dep + "/", False, creators)
    return creators


def _qualifies(creator, prefix):
    if creator["status"] not in phase_state.PENDING:
        return False
    return not creator["own"] or creator["slug"][:2] < prefix


def check_acceptance(name, text, findings):
    """A lean phase needs at least one `- start -> action -> result` bullet in `## Acceptance`."""
    section = extract_section(text, "Acceptance") if has_heading(text, "Acceptance") else ""
    if not any(line.startswith("- ") and ("→" in line or "->" in line)
               for line in section.split("\n")):
        findings.append(
            f"{name}: acceptance: ## Acceptance needs at least one "
            "'- start → action → result' bullet"
        )


def check_placeholder(name, text, warn_findings):
    in_fence = False
    for i, line in enumerate(text.split("\n"), 1):
        if line.startswith("```"):
            in_fence = not in_fence
        elif not in_fence and PLACEHOLDER_RE.search(line):
            warn_findings.append(f"warn: {name}: placeholder: line {i}: {line.strip()[:60]}")
            break


def lint_open_file(f, findings, warn_findings, impl_models=None, creators=None,
                   relaxed=False, next_pending=None, lean=False):
    """`impl_models` is the repo's `workerModels` list, or None when it could not be read (the
    caller has warned once already, so `## Model` goes unchecked). `creators` is
    collect_creators()'s map; `relaxed` is true for a batch without `.planning` and
    `next_pending` the slug of its next pending phase (stale-new is warn-only for that one).
    `lean` is true for a lean batch: a phase without `## Changes` there is not filled in yet and
    is checked only for what the planner writes."""
    creators = creators or {}
    name = f.name
    text = f.read_text()
    body = parse_phase_body(text)
    model = body["model"]

    if not any(line.startswith("# ") for line in text.split("\n")):
        findings.append(f"{name}: title: missing # heading")

    if lean and not has_heading(text, "Changes"):
        for heading in ("Goal", "Acceptance", "Risk", "Size"):
            if not has_heading(text, heading):
                findings.append(f"{name}: sections: missing {heading} heading")
        check_acceptance(name, text, findings)
        if not has_heading(text, "Summary"):
            warn_findings.append(f"warn: {name}: summary-missing: no ## Summary section")
        check_placeholder(name, text, warn_findings)
        if not has_heading(text, "Out of Scope"):
            warn_findings.append(f"warn: {name}: out-of-scope-missing: no ## Out of Scope section")
        return

    for heading in ("Context", "Affected Files", "Changes", "Verification", "Size"):
        if not has_heading(text, heading):
            findings.append(f"{name}: sections: missing {heading} heading")

    if has_heading(text, "Verification"):
        verification = extract_section(text, "Verification")
        lines = verification.split("\n")
        has_cmd = any(line.startswith("```") or re.search(r"`[^`]+`", line) for line in lines)
        if not has_cmd:
            findings.append(f"{name}: verification-cmd: no runnable command in Verification")
        if not re.search(r"expect|PASS|exit 0|prints|must", verification, re.IGNORECASE):
            findings.append(f"{name}: verification-expect: no expected result stated")
        for line in lines:
            for match in UNITTEST_K_RE.finditer(line):
                pattern = match.group(2)
                if K_EXPR_RE.search(pattern):
                    findings.append(
                        f"{name}: verification-filter: unittest -k takes a name pattern, not an "
                        f"expression ({pattern!r}); repeat -k per name or select a module with -p"
                    )
            if NODE_TEST_RE.search(line) and "--test-reporter" not in line and TAP_FILTER_RE.search(line):
                warn_findings.append(
                    f"warn: {name}: verification-reporter-filter: node --test output is filtered for "
                    "TAP lines, but the installed reporter may print another style; check the exit "
                    "status or add --test-reporter=tap"
                )

    if has_heading(text, "Model") and impl_models is not None:
        if model is None:
            findings.append(f"{name}: model: ## Model heading has no value")
        elif model not in [m.lower() for m in impl_models]:
            findings.append(
                f"{name}: model: '{model}' is not in workerModels ({', '.join(impl_models)})"
            )
        if model is not None:
            if body["reason"] is None:
                reason_msg = f"{name}: model-reason: ## Model names {model} without a Reason: line"
                if relaxed:
                    warn_findings.append(f"warn: {reason_msg}")
                else:
                    findings.append(reason_msg)
            if body["effort"] is not None and body["effort"] not in (
                    "low", "medium", "high", "xhigh", "max"):
                findings.append(
                    f"{name}: model-effort: '{body['effort']}' is not one of low, medium, high, "
                    "xhigh, max"
                )

    if has_heading(text, "Changes"):
        if not re.search(r"\S", extract_section(text, "Changes")):
            findings.append(f"{name}: changes-empty: Changes section is empty")
        elif not has_numbered_steps(text):
            warn_findings.append(f"warn: {name}: changes-steps: Changes has no numbered top-level step")

    if not has_heading(text, "Summary"):
        warn_findings.append(f"warn: {name}: summary-missing: no ## Summary section")

    if has_heading(text, "Affected Files"):
        files_section = extract_files_section(text)
        if not any(line.startswith("- `") for line in files_section.split("\n")):
            findings.append(f"{name}: files-empty: Affected Files has no entries")

        prefix = f.stem[:2]
        for path, is_new in affected_entries(text):
            if not path.startswith("/"):
                findings.append(f"{name}: abspath: {path} is not absolute")
                continue
            made_by = creators.get(path, [])
            qualifying = [c for c in made_by if _qualifies(c, prefix)]
            if is_new:
                if qualifying:
                    findings.append(
                        f"{name}: duplicate-new: {path} is created by {qualifying[0]['label']}; "
                        "list it without (new)")
                elif os.path.exists(path):
                    if relaxed and f.stem == next_pending:
                        warn_findings.append(f"warn: {name}: stale-new: {path} already exists")
                    else:
                        findings.append(f"{name}: stale-new: {path} already exists")
            elif not os.path.exists(path) and not qualifying:
                msg = f"{name}: missing: {path} does not exist"
                if made_by:
                    first = made_by[0]
                    later = first["own"] and first["status"] in phase_state.PENDING
                    reason = "runs later" if later else f"is {first['status']}"
                    msg += f" (created by {first['label']}, which {reason})"
                findings.append(msg)

    effective = model or (impl_models[0].lower() if impl_models else None)
    if effective == "haiku":
        steps = len(body["steps"])
        files = len(body["files"])
        if steps > HAIKU_MAX_STEPS or files > HAIKU_MAX_FILES:
            warn_findings.append(
                f"warn: {name}: haiku-size: {steps} steps, {files} files "
                f"(guideline {HAIKU_MAX_STEPS} steps, {HAIKU_MAX_FILES} files)"
            )

    check_placeholder(name, text, warn_findings)

    if not has_heading(text, "Out of Scope"):
        warn_findings.append(f"warn: {name}: out-of-scope-missing: no ## Out of Scope section")

    if lean:
        check_acceptance(name, text, findings)


def check_numbering(all_files, batch_name, findings):
    nums = sorted(phase_num(f.name) for f in all_files if phase_num(f.name))
    seen = {}
    for num in nums:
        seen[num] = seen.get(num, 0) + 1
    dups = sorted(num for num, count in seen.items() if count > 1)
    if dups:
        findings.append(f"{batch_name}: numbering: duplicate phase number(s): {' '.join(dups)}")

    expected = 1
    for cur in sorted(seen):
        want = f"{expected:02d}"
        if cur != want:
            findings.append(f"{batch_name}: numbering: gap before {cur}, expected {want}")
            break
        expected += 1


def check_status(d, batch_name, findings):
    """status.json against the plan files: blocking findings, never `warn:`. Returns the
    `{slug: status}` map it read (empty when the file is missing or unreadable), which
    pending_files() uses to decide what to lint."""
    if not phase_state.exists(d):
        findings.append(f"{batch_name}: status: missing status.json")
        return {}
    try:
        entries = {slug: e["status"] for slug, e in phase_state.load(d)["phases"].items()}
        mismatches = phase_state.mismatches(d)
    except phase_state.PhaseStateError:
        findings.append(f"{batch_name}: status: status.json is not valid JSON")
        return {}
    for m in mismatches:
        slug = m["slug"]
        if m["kind"] == "no_entry":
            findings.append(f"{batch_name}: status: {slug} has no status entry")
        elif m["kind"] == "no_file":
            findings.append(f"{batch_name}: status: {slug} entry has no file")
        else:
            parent = pathlib.Path(m["path"]).parent
            where = "the batch root" if parent == d else f"{parent.name}/"
            findings.append(f"{batch_name}: status: {slug} is {m['status']} but lies in {where}")
    return entries


def pending_files(d, entries):
    """The plan files lint checks for headings: those of `open`/`error` phases. A file without
    an entry (or any file when status.json is unreadable) counts by where it lies, the same
    adoption rule as phase_state.sync_files()."""
    out = []
    for slug, path in sorted(phase_state.phase_files(d).items()):
        status = entries.get(slug)
        if status is None:
            if path.parent == d:
                out.append(path)
        elif status in phase_state.PENDING:
            out.append(path)
    return out


def check_priority(d, batch_name, findings):
    priority_file = d / ".priority"
    if priority_file.is_file():
        p = priority_file.read_text().strip()
        if p != "high":
            findings.append(f"{batch_name}: priority: .priority is '{p}', want high or no file")


def check_plan_style(d, batch_name, findings):
    style_file = d / ".planStyle"
    if style_file.is_file():
        p = style_file.read_text().strip()
        if p != "lean":
            findings.append(f"{batch_name}: plan-style: .planStyle is '{p}', want lean or no file")


def check_batch_context(d, batch_name, findings, warn_findings, all_files):
    ctx_file = d / ".batch-context.md"
    if not ctx_file.is_file():
        findings.append(f"{batch_name}: batch-context: missing .batch-context.md")
        return
    ctx_text = ctx_file.read_text()
    if not has_heading(ctx_text, "Goal"):
        findings.append(f"{batch_name}: batch-context: .batch-context.md missing ## Goal heading")
        return
    if not re.search(r"\S", extract_section(ctx_text, "Goal")):
        findings.append(f"{batch_name}: batch-context: ## Goal section is empty")
        return

    if cfq_queue.read_plan_style(d) == "lean":
        goal_check = extract_section(ctx_text, "Goal Check") if has_heading(ctx_text, "Goal Check") else ""
        has_cmd = any(
            line.startswith("```") or re.search(r"`[^`]+`", line) for line in goal_check.split("\n")
        )
        if not (has_cmd and re.search(r"expect|PASS|exit 0|prints|must", goal_check, re.IGNORECASE)):
            findings.append(
                f"{batch_name}: goal-check: lean batch needs a ## Goal Check with a command "
                "and an expected result"
            )

    bodies = {
        name: extract_section(ctx_text, name) if has_heading(ctx_text, name) else ""
        for name in ("Background", "Approach")
    }
    lacking = [f"## {name}" for name, body in bodies.items() if not body.strip()]
    if lacking:
        warn_findings.append(
            f"warn: {batch_name}: context-overview: .batch-context.md lacks {', '.join(lacking)}"
        )
    if not bodies["Approach"].strip():
        return
    for path in all_files:
        num = path.stem[:2]
        if not re.search(rf"^\s*[-*]\s+{re.escape(num)}\b", bodies["Approach"], re.MULTILINE):
            warn_findings.append(
                f"warn: {batch_name}: context-roadmap: ## Approach has no roadmap line for phase {num}"
            )


def check_depends(d, batch_name, warn_findings):
    repo_qdir = d.parent
    for dep in cfq_queue.read_depends(d):
        if not (repo_qdir / dep).is_dir() and not (repo_qdir / "done" / dep).is_dir():
            warn_findings.append(f"warn: {batch_name}: depends: {dep} does not exist")


def read_worker_models(d):
    """The repo's `workerModels` list for the batch at `d`. A missing or empty `workerModels`
    falls back to `implModels`; None when neither can be read."""
    repo = _repo_root_from_batch_dir(d)
    if repo is None:
        return None
    proc = cfq_proc.cfq_run("settings", "list", "--repo", str(repo))
    if proc.returncode != 0:
        return None
    try:
        settings = json.loads(proc.stdout)
    except (ValueError, TypeError):
        return None
    if not isinstance(settings, dict):
        return None
    worker = settings.get("workerModels")
    if isinstance(worker, list) and worker:
        return worker
    impl = settings.get("implModels")
    return impl if isinstance(impl, list) else None


def cmd_lint(args):
    d = pathlib.Path(str(args.batch_dir).rstrip("/"))
    if not d.is_dir():
        print(f"{PROG}: no such batch directory: {d}", file=sys.stderr)
        sys.exit(1)
    batch_name = d.name

    all_files = sorted(phase_state.phase_files(d).values())
    n = len(all_files)

    findings = []
    warn_findings = []

    entries = check_status(d, batch_name, findings)
    files = pending_files(d, entries)
    impl_models = read_worker_models(d)
    if impl_models is None and any(has_heading(f.read_text(), "Model") for f in files):
        warn_findings.append("warn: model: workerModels unavailable, ## Model not checked")
    creators = collect_creators(d)
    relaxed = not (d / ".planning").exists()
    try:
        next_pending = phase_state.next_pending(d)
    except phase_state.PhaseStateError:
        next_pending = None
    lean = cfq_queue.read_plan_style(d) == "lean"
    for f in files:
        lint_open_file(f, findings, warn_findings, impl_models, creators, relaxed, next_pending,
                       lean)

    if not relaxed:
        try:
            repo_root = d.resolve().parents[3]
        except IndexError:
            repo_root = None
        if repo_root is not None:
            touched = touched_paths(d)
            for f in files:
                warn_findings.extend(dry_run_greps(f.name, f.read_text(), repo_root, touched))

    check_numbering(all_files, batch_name, findings)
    check_priority(d, batch_name, findings)
    check_plan_style(d, batch_name, findings)
    check_batch_context(d, batch_name, findings, warn_findings, all_files)
    check_depends(d, batch_name, warn_findings)

    for line in findings:
        print(line)
    for line in warn_findings:
        print(line)

    if not findings:
        print(f"OK {n} phases")
        sys.exit(0)
    sys.exit(1)


def build_parser():
    parser = argparse.ArgumentParser(prog=PROG, add_help=True)
    parser.add_argument("batch_dir")
    parser.set_defaults(func=cmd_lint)
    return parser


def main(argv):
    parser = build_parser()
    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main(sys.argv[1:])
