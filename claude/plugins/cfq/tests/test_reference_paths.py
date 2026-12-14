"""Migrated from test-reference-paths.sh.

Guards the reference-file layout described in CLAUDE.md: one flat references/ directory, every
link ${CLAUDE_PLUGIN_ROOT}-qualified, no unexpanded token inside a reference file (the loader
never expands it there), every named script real. Four checks, grep-sweep style like
test-layout.sh check 8. Each check gets a synthetic minimal fixture
(test-no-duplicate-defaults.sh's style) rather than a full tree copy, so the self-test stays
cheap.
"""

import importlib.util
import re
import unittest

from cfq_testlib import PLUGIN_ROOT, CfqTestCase

LINK_RE = re.compile(r"(\$\{CLAUDE_PLUGIN_ROOT\}|<plugin-root>)/references/([A-Za-z0-9_-]+\.md)")
BARE_LINK_RE = re.compile(
    r"(\$\{CLAUDE_PLUGIN_ROOT\}/|<plugin-root>/)?references/[A-Za-z0-9_-]+\.md"
)
TOKEN_RE = re.compile(r"CLAUDE_PLUGIN_ROOT")
SCRIPT_NAME_RE = re.compile(r"cfq-[a-z-]+\.sh")
SHELL_MUTATION_RE = re.compile(r"\b(rm|mv|mkdir|rmdir|jq)\s")
SKILL_CHAR_BUDGET = 16000
# Length `${CLAUDE_PLUGIN_ROOT}` takes once Claude Code substitutes an installed plugin path
# (~/.claude/plugins/cache/<marketplace>/<plugin>/<version>).
PLUGIN_ROOT_EXPANDED_LEN = 55
PLUGIN_ROOT_LITERAL = "${CLAUDE_PLUGIN_ROOT}"
CONTENTS_THRESHOLD = 100
CONTENTS_WINDOW = 30
HISTORY_RE = re.compile(
    r"\b(no longer|used to|as today|as before|now returning|now also|since v\d|is unchanged"
    r"|still unchanged|unchanged from)",
    re.IGNORECASE,
)
QUEUE_ITEM_TERM_RE = re.compile(r"\b(cards?|queue notes?)\b", re.IGNORECASE)


def _md_files(root):
    return sorted(root.rglob("*.md"))


# 1. Every ${CLAUDE_PLUGIN_ROOT}/references/<file>.md or <plugin-root>/references/<file>.md link
#    resolves under <root>/references/ -- SKILL.md uses the expanded env var, a reference file
#    (never itself expanded at runtime) uses the literal <plugin-root> token instead.
def check_links_resolve(root):
    fails = []
    for f in _md_files(root):
        for lineno, line in enumerate(f.read_text().splitlines(), start=1):
            for m in LINK_RE.finditer(line):
                name = m.group(2)
                if (root / "references" / name).is_file():
                    continue
                fails.append(f"FAIL: {f}:{lineno} dangling reference link: {m.group(0)}")
    return fails


# 2. No bare `references/....md` link survives outside CLAUDE.md/docs/ (repo-root-relative there).
def check_no_bare_relative(root):
    fails = []
    for f in _md_files(root):
        rel = f.relative_to(root)
        if str(rel) == "CLAUDE.md" or rel.parts[0] == "docs":
            continue
        for lineno, line in enumerate(f.read_text().splitlines(), start=1):
            for m in BARE_LINK_RE.finditer(line):
                match = m.group(0)
                if match.startswith("${CLAUDE_PLUGIN_ROOT}/") or match.startswith(
                    "<plugin-root>/"
                ):
                    continue
                fails.append(f"FAIL: {f}:{lineno} bare relative reference link: {match}")
    return fails


# 3. No literal ${CLAUDE_PLUGIN_ROOT} token inside a reference file -- the loader never expands it
#    there.
def check_no_token_in_references(root):
    fails = []
    refs_dir = root / "references"
    if not refs_dir.is_dir():
        return fails
    for f in sorted(refs_dir.rglob("*.md")):
        for lineno, line in enumerate(f.read_text().splitlines(), start=1):
            if TOKEN_RE.search(line):
                fails.append(
                    f"FAIL: {f}:{lineno} unexpanded ${{CLAUDE_PLUGIN_ROOT}} inside a reference file"
                )
    return fails


# 4. Inverted by Phase 02: bin/cfq's noun routing replaced per-script call sites, so no .md under
#    skills/ or references/ may name a cfq-*.sh at all any more. CLAUDE.md is the one
#    allow-listed exception (it legitimately discusses implementation files by name) and keeps
#    Phase 01's original existence check instead.
def check_no_scripts_named(root):
    fails = []
    for sub in ("skills", "references", "agents"):
        d = root / sub
        if not d.is_dir():
            continue
        for f in sorted(d.rglob("*.md")):
            for lineno, line in enumerate(f.read_text().splitlines(), start=1):
                for m in SCRIPT_NAME_RE.finditer(line):
                    fails.append(
                        f"FAIL: {f}:{lineno} names a script directly, route through bin/cfq's "
                        f"noun instead: {m.group(0)}"
                    )
    claude_md = root / "CLAUDE.md"
    if claude_md.is_file():
        for lineno, line in enumerate(claude_md.read_text().splitlines(), start=1):
            for m in SCRIPT_NAME_RE.finditer(line):
                match = m.group(0)
                if (root / "scripts" / match).is_file():
                    continue
                fails.append(f"FAIL: CLAUDE.md:{lineno} names missing script: {match}")
    return fails


# 5. Added by Phase 05: every mutation of `.claude/cfq/` runs through a `bin/cfq` subcommand now
#    (`phase record`/`reopen`, `trash put`, `note plan`/`todo`, `batch ready`,
#    ...) -- no skill or reference file may instruct rm/mv/mkdir/rmdir/jq
#    in command position again. A word followed by whitespace is "command position"; the same word
#    immediately followed by a closing backtick (prose naming it, e.g. "no `jq`") never matches.
def check_no_shell_mutations(root):
    fails = []
    files = (
        sorted(root.glob("skills/*/SKILL.md"))
        + sorted(root.glob("references/*.md"))
        + sorted(root.glob("agents/*.md"))
    )
    for f in files:
        for lineno, line in enumerate(f.read_text().splitlines(), start=1):
            for m in SHELL_MUTATION_RE.finditer(line):
                fails.append(
                    f"FAIL: {f}:{lineno} instructs a shell mutation: {m.group(0).strip()}"
                )
    return fails


# 6. Added by Phase 08: docs/configuration.md's settings reference table must document every key
#    in cfq_settings.py's schema -- the schema is the one source of truth (CLAUDE.md's Conventions),
#    so a new setting that never made it into the table would go undetected otherwise.
def check_settings_documented(root):
    fails = []
    config_doc = root / "docs" / "configuration.md"
    settings_script = root / "scripts" / "cfq_settings.py"
    if not config_doc.is_file() or not settings_script.is_file():
        return fails
    spec = importlib.util.spec_from_file_location("cfq_settings_schema_check", settings_script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    text = config_doc.read_text()
    for key in module.SCHEMA:
        if key not in text:
            fails.append(f"FAIL: {config_doc} missing settings key documented in cfq_settings.py: {key}")
    return fails


# 7. Added by Phase 04, measure swapped by batch 053 phase 06: a SKILL.md is held to a size budget
#    counted on the text as loaded (plugin-root token expanded), not a line count -- a line count
#    rewards long lines. Claude Code re-attaches only the first 5,000 tokens of a skill after a
#    context compaction, so 16,000 characters is the ceiling.
def check_skill_size_budget(root):
    fails = []
    delta = PLUGIN_ROOT_EXPANDED_LEN - len(PLUGIN_ROOT_LITERAL)
    for f in sorted(root.glob("skills/*/SKILL.md")):
        text = f.read_text()
        n = len(text) + text.count(PLUGIN_ROOT_LITERAL) * delta
        if n > SKILL_CHAR_BUDGET:
            fails.append(
                f"FAIL: {f}: {n} characters as loaded exceeds the {SKILL_CHAR_BUDGET}-character"
                " SKILL.md budget"
            )
    return fails


# 8. Added by Phase 02 (batch 033): `references/dashboard.md`'s todo action must delegate to
#    `note sweep` rather than instruct the model to do the work by hand -- that hand-instructed
#    prose is why 48 cards piled up in this repo's own queue. Assert the file contains `note
#    sweep`, and that it contains neither `move the file` nor `todo/done/` as a destination the
#    text tells the reader to write to. Narrow and anchored to this one file -- a repo-wide prose
#    grep would be brittle, and check 5 already owns the token-level shell-mutation rule for every
#    file.
def check_dashboard_todo_delegates(root):
    fails = []
    f = root / "references" / "dashboard.md"
    if not f.is_file():
        return fails
    text = f.read_text()
    if "note sweep" not in text:
        fails.append(f"FAIL: {f} todo action doesn't delegate to `note sweep`")
    if "move the file" in text:
        fails.append(f"FAIL: {f} todo action still instructs `move the file` by hand")
    if "todo/done/" in text:
        fails.append(f"FAIL: {f} todo action still names `todo/done/` as a destination to write to")
    return fails


# 9. Added by Phase 04 (batch 035), extended by Phase 05: `implement-for-queue/SKILL.md` must keep
#    its pointer to `ifq-batch-start.md`'s **Start Gate** section reachable -- a later edit that
#    drops the mention would silently remove it from the session's read path while the reference
#    section itself stays in place, undetected by any other check.
def check_start_gate_and_overview_mentioned(root):
    fails = []
    checks = (
        (root / "skills" / "implement-for-queue" / "SKILL.md", "Start Gate"),
    )
    for f, needle in checks:
        if not f.is_file():
            continue
        if needle not in f.read_text():
            fails.append(f"FAIL: {f} no longer mentions {needle!r}")
    return fails


# 10. Added by Phase 03 (batch 053): every references/*.md is named, with its full
#     ${CLAUDE_PLUGIN_ROOT}/ or <plugin-root>/ path, in at least one skills/*/SKILL.md or
#     agents/*.md. A file reachable only through another reference file risks a partial read.
def check_references_linked_from_entrypoint(root):
    fails = []
    refs_dir = root / "references"
    if not refs_dir.is_dir():
        return fails
    entrypoints = sorted(root.glob("skills/*/SKILL.md")) + sorted(root.glob("agents/*.md"))
    named = set()
    for f in entrypoints:
        for m in LINK_RE.finditer(f.read_text()):
            named.add(m.group(2))
    for f in sorted(refs_dir.glob("*.md")):
        if f.name not in named:
            fails.append(
                f"FAIL: {f} is named by no skills/*/SKILL.md or agents/*.md, link it directly"
            )
    return fails


# 11. Added by Phase 03: a reference file longer than CONTENTS_THRESHOLD lines has a `## Contents`
#     heading within its first CONTENTS_WINDOW lines, and every other `## ` heading of the file
#     (outside code fences) appears text-identical as a `- ` bullet in that section.
def _h2_headings(lines):
    """Yield (index, heading text) for each `## ` heading outside a fenced code block."""
    in_fence = False
    for i, line in enumerate(lines):
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if not in_fence and line.startswith("## "):
            yield i, line[3:].strip()


def check_long_references_have_contents(root):
    fails = []
    for f in sorted(root.glob("references/*.md")):
        lines = f.read_text().splitlines()
        if len(lines) <= CONTENTS_THRESHOLD:
            continue
        headings = list(_h2_headings(lines))
        contents_at = next(
            (i for i, text in headings if text == "Contents" and i < CONTENTS_WINDOW), None
        )
        if contents_at is None:
            fails.append(
                f"FAIL: {f} has {len(lines)} lines but no `## Contents` heading within its "
                f"first {CONTENTS_WINDOW} lines"
            )
            continue
        end = next((i for i, _ in headings if i > contents_at), len(lines))
        bullets = {l[2:].strip() for l in lines[contents_at + 1 : end] if l.startswith("- ")}
        for i, text in headings:
            if i != contents_at and text not in bullets:
                fails.append(f"FAIL: {f}: `## {text}` is missing from the `## Contents` bullets")
    return fails


# 12. Added by Phase 03: skill, reference and agent text states what applies, not how it used to
#     be -- history goes to docs/design-notes.md.
def _prose_files(root):
    return (
        sorted(root.glob("skills/*/SKILL.md"))
        + sorted(root.glob("references/*.md"))
        + sorted(root.glob("agents/*.md"))
    )


def check_no_history_wording(root):
    fails = []
    for f in _prose_files(root):
        for lineno, line in enumerate(f.read_text().splitlines(), start=1):
            for m in HISTORY_RE.finditer(line):
                fails.append(f"FAIL: {f}:{lineno} history wording: {m.group(0)!r}")
    return fails


# 13. Added by Phase 03: one word, "entry", for an item in plan/ or todo/.
def check_single_term_for_queue_items(root):
    fails = []
    for f in _prose_files(root):
        for lineno, line in enumerate(f.read_text().splitlines(), start=1):
            for m in QUEUE_ITEM_TERM_RE.finditer(line):
                fails.append(f"FAIL: {f}:{lineno} use the term 'entry', not {m.group(0)!r}")
    return fails


# 14. Added by Phase 03: the frontmatter `description` of a skill or agent holds neither `<` nor
#     `>` in its text (the `>` opening a folded block is not part of the text).
def _frontmatter_description(text):
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    try:
        end = lines.index("---", 1)
    except ValueError:
        return None
    front = lines[1:end]
    for i, line in enumerate(front):
        if not line.startswith("description:"):
            continue
        parts = [line[len("description:") :].strip()]
        for nxt in front[i + 1 :]:
            if nxt and not nxt[0].isspace():
                break
            parts.append(nxt.strip())
        if parts[0] in (">", ">-", ">+", "|", "|-", "|+"):
            parts = parts[1:]
        return " ".join(parts)
    return None


def check_descriptions_have_no_angle_brackets(root):
    fails = []
    for f in sorted(root.glob("skills/*/SKILL.md")) + sorted(root.glob("agents/*.md")):
        desc = _frontmatter_description(f.read_text())
        if desc and ("<" in desc or ">" in desc):
            fails.append(f"FAIL: {f} description contains '<' or '>'")
    return fails


# 15. Added by Phase 07 (batch 053): the implement-for-queue SKILL.md carries only what both modes
#     share. Each mode's per-phase loop lives in its own reference file, named from the SKILL.md.
IFQ_MODE_FILES = ("references/orchestrator.md", "references/ifq-classic.md")
IFQ_FORBIDDEN_HEADINGS = ("Size Gate", "Earlier Failed Attempt", "Commit & Push")


def check_ifq_skill_is_mode_neutral(root):
    fails = []
    f = root / "skills" / "implement-for-queue" / "SKILL.md"
    if not f.is_file():
        return fails
    text = f.read_text()
    for needle in IFQ_MODE_FILES:
        if needle not in text:
            fails.append(f"FAIL: {f} does not name {needle}")
    if "cold-path detail" in text:
        fails.append(f"FAIL: {f} contains 'cold-path detail', name the condition instead")
    for lineno, line in enumerate(text.splitlines(), start=1):
        if not line.startswith("## "):
            continue
        for needle in IFQ_FORBIDDEN_HEADINGS:
            if needle in line:
                fails.append(f"FAIL: {f}:{lineno} classic-loop heading in the SKILL.md: {needle!r}")
    return fails


# 16. Added by Phase 07 (batch 053): each moved section occurs exactly once as a `## ` or `### `
#     heading across skills/*/SKILL.md and references/*.md -- proof that a moved block arrived and
#     its source copy is gone. Substring match, so a step prefix does not hide a heading.
MOVED_SECTIONS = (
    "Start Gate",
    "Lock Acquisition",
    "Resume Snapshot",
    "Branch and Changelog on Go-Ahead",
    "Batch Selection Rules",
    "Lint Gate",
    "Earlier Failed Attempt",
    "Size Gate",
)


def _h2_h3_headings(text):
    in_fence = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if not in_fence and (line.startswith("## ") or line.startswith("### ")):
            yield line.lstrip("#").strip()


def check_moved_sections_exist_once(root):
    fails = []
    files = sorted(root.glob("skills/*/SKILL.md")) + sorted(root.glob("references/*.md"))
    found = {name: [] for name in MOVED_SECTIONS}
    for f in files:
        for heading in _h2_h3_headings(f.read_text()):
            for name in MOVED_SECTIONS:
                if name in heading:
                    found[name].append(f.name)
    for name, where in found.items():
        if len(where) != 1:
            fails.append(
                f"FAIL: heading {name!r} occurs {len(where)} times (expected exactly 1): "
                + ", ".join(where or ["nowhere"])
            )
    return fails


# 17. Added by Phase 08 (batch 053): every step heading in a skills/*/SKILL.md is
#     `## Step <n> — <Name>` and the numbers run 1..N without a gap or a repeat. A heading that
#     starts with `Step ` or with `<digit>.` but misses the form (`## Step A — Setup`,
#     `## 1. Collect`) fails. A SKILL.md with no step headings passes.
STEP_HEADING_RE = re.compile(r"^## Step (\d+) \u2014 \S")
STEP_LIKE_RE = re.compile(r"^## (Step\b|\d+\.)")


def check_step_headings_uniform(root):
    fails = []
    for f in sorted(root.glob("skills/*/SKILL.md")):
        numbers = []
        in_fence = False
        for lineno, line in enumerate(f.read_text().splitlines(), start=1):
            if line.lstrip().startswith("```"):
                in_fence = not in_fence
                continue
            if in_fence or not STEP_LIKE_RE.match(line):
                continue
            m = STEP_HEADING_RE.match(line)
            if m is None:
                fails.append(f"FAIL: {f}:{lineno} step heading is not `## Step <n> \u2014 <Name>`: {line}")
            else:
                numbers.append(int(m.group(1)))
        if numbers and numbers != list(range(1, len(numbers) + 1)):
            fails.append(f"FAIL: {f}: step numbers {numbers} do not run 1..{len(numbers)}")
    return fails


# 18. Added by Phase 08 (batch 053): no skill, reference, agent or the plugin CLAUDE.md refers to a
#     step by letter or as `Step 0` -- the form breaks on every renumbering; a step is named in bold.
STEP_LETTER_RE = re.compile(r"\bSteps? (?:[A-E]\b|0\b)")


def check_no_step_letter_references(root):
    fails = []
    files = (
        sorted(root.glob("skills/*/SKILL.md"))
        + sorted(root.glob("references/*.md"))
        + sorted(root.glob("agents/*.md"))
    )
    if (root / "CLAUDE.md").is_file():
        files.append(root / "CLAUDE.md")
    for f in files:
        for lineno, line in enumerate(f.read_text().splitlines(), start=1):
            for m in STEP_LETTER_RE.finditer(line):
                fails.append(f"FAIL: {f}:{lineno} step referred to by letter: {m.group(0)!r}")
    return fails


# 19. Added by Phase 08 (batch 053): plan-for-queue/SKILL.md has one step that comes first -- the
#     phrase `before anything else` occurs at most once.
def check_pfq_single_first_step(root):
    f = root / "skills" / "plan-for-queue" / "SKILL.md"
    if not f.is_file():
        return []
    n = f.read_text().count("before anything else")
    if n > 1:
        return [f"FAIL: {f} says 'before anything else' {n} times, only one step comes first"]
    return []


# 9. Added by batch 061 phase 01: the context of a decision question lives inside the
#    `AskUserQuestion` payload, because text written before the dialog is not readable while it is
#    open. The three references that state the rule must not say it is written "right before the"
#    call, and `interaction-policy.md`'s **Decision Question Context** must say "inside the dialog".
def check_question_context_in_dialog(root):
    fails = []
    for name in ("interaction-policy.md", "grilling.md", "orchestrator.md"):
        f = root / "references" / name
        if not f.is_file():
            continue
        for line in f.read_text().splitlines():
            if "right before the" in line and "AskUserQuestion" in line:
                fails.append(
                    f"FAIL: {f}: places question context 'right before the' AskUserQuestion call"
                    " instead of inside the dialog"
                )
                break
    policy = root / "references" / "interaction-policy.md"
    if policy.is_file():
        text = policy.read_text()
        marker = "## Decision Question Context"
        if marker in text:
            section = text.split(marker, 1)[1].split("\n## ", 1)[0]
            if "inside the dialog" not in section:
                fails.append(
                    f"FAIL: {policy}: Decision Question Context does not say the context goes"
                    " 'inside the dialog'"
                )
    return fails


# 9b. Added by batch 072 phase 02: `references/interaction-policy.md` carries the `## Dialog Size`
#     rule (one decision per question, a line budget from `dialogLines`, the closing question
#     layout), and the planning-side files that ask long questions point at it by name.
DIALOG_SIZE_FILES = ("plan-inbox.md", "plan-self-critique.md", "grilling.md", "orchestrator.md")


def check_dialog_size(root):
    fails = []
    policy = root / "references" / "interaction-policy.md"
    if policy.is_file():
        text = policy.read_text()
        marker = "## Dialog Size"
        if marker not in text:
            fails.append(f"FAIL: {policy}: lacks the '## Dialog Size' section")
        else:
            section = text.split(marker, 1)[1].split("\n## ", 1)[0]
            for needle in ("dialogLines", "One decision per question", "### Closing Question Layout"):
                if needle not in section:
                    fails.append(f"FAIL: {policy}: Dialog Size section lacks '{needle}'")
    for name in DIALOG_SIZE_FILES:
        f = root / "references" / name
        if f.is_file() and "Dialog Size" not in f.read_text():
            fails.append(f"FAIL: {f}: does not point at interaction-policy.md's Dialog Size")
    skill = root / "skills" / "plan-for-queue" / "SKILL.md"
    if skill.is_file() and "Dialog Size" not in skill.read_text():
        fails.append(f"FAIL: {skill}: plan-for-queue does not point at Dialog Size")
    critique = root / "references" / "plan-self-critique.md"
    if critique.is_file() and "(see above)" in critique.read_text():
        fails.append(f"FAIL: {critique}: a question text says '(see above)'")
    return fails


# 9. Added by batch 063 phase 02: `references/plan-self-critique.md` makes the planning session
#    wait for the post-write audit -- it marks the audit with `bin/cfq batch audit` start/done and
#    ends the turn on a `⏳ Phase Audit` line while the agent runs.
def check_audit_wait(root):
    fails = []
    f = root / "references" / "plan-self-critique.md"
    if not f.is_file():
        return fails
    text = f.read_text()
    if "batch audit" not in text or "start" not in text or "done" not in text:
        fails.append(f"FAIL: {f}: The Post-Write Audit lacks the `batch audit` start/done calls")
    if "⏳ Phase Audit" not in text:
        fails.append(
            f"FAIL: {f}: The Post-Write Audit lacks the instruction to end the turn on a"
            " `⏳ Phase Audit` line while the audit agent runs"
        )
    return fails


# 21. Added by batch 064 phase 07: the plan release gate is gone. No skill or reference names its
#     reference file, its commands or its resume wording, and `plan-for-queue/SKILL.md` runs the
#     two bundle commands. The ifq code review (`ifq-batch-review.md`, `batchReview`) is another
#     feature and not in the list.
REMOVED_GATE_VOCABULARY = (
    "plan-review.md",
    "bin/cfq batch review",
    "--review --gate",
    "awaitingReview",
    "Resuming a Review",
)
PLANNING_BUNDLE_NEEDLES = ("planning open", "planning close")


def check_no_plan_review_gate(root):
    fails = []
    for f in _md_files(root):
        rel = f.relative_to(root).parts
        if rel[0] not in ("skills", "references"):
            continue
        text = f.read_text()
        for needle in REMOVED_GATE_VOCABULARY:
            if needle in text:
                fails.append(f"FAIL: {f} still names the removed plan review gate: {needle!r}")
    skill = root / "skills" / "plan-for-queue" / "SKILL.md"
    if skill.is_file():
        text = skill.read_text()
        for needle in PLANNING_BUNDLE_NEEDLES:
            if needle not in text:
                fails.append(f"FAIL: {skill} does not name `{needle}`")
    return fails


# 22. Added by batch 064 phase 08: `plan-for-queue/SKILL.md` reads the planning references in two
#     parallel groups. The paragraph defining each bold group label names every file of the group,
#     and the self-critique reference carries a read instruction at most twice: in Group B and in
#     the interrupted-audit resume rule at Inbox.
READING_GROUPS = (
    ("Group A", ("interaction-policy.md", "explore-escalation.md", "grilling.md")),
    (
        "Group B",
        (
            "phase-quality.md",
            "phase-template.md",
            "plan-self-critique.md",
            "plan-park.md",
            "batch-context.md",
            "queue-check.md",
            "language.md",
        ),
    ),
)
SELF_CRITIQUE_READ = "references/plan-self-critique.md"


def check_pfq_reading_groups(root):
    fails = []
    skill = root / "skills" / "plan-for-queue" / "SKILL.md"
    if not skill.is_file():
        return fails
    text = skill.read_text()
    paragraphs = text.split("\n\n")
    for label, files in READING_GROUPS:
        marker = f"**{label}**"
        group = next((p for p in paragraphs if marker in p), None)
        if group is None:
            fails.append(f"FAIL: {skill} does not define {marker}")
            continue
        for name in files:
            if name not in group:
                fails.append(f"FAIL: {skill}: the {label} paragraph does not name {name}")
    n = text.count(SELF_CRITIQUE_READ)
    if n > 2:
        fails.append(
            f"FAIL: {skill} names {SELF_CRITIQUE_READ} {n} times; at most twice (Group B and the"
            " interrupted-audit resume rule)"
        )
    return fails


def run_all(root):
    fails = []
    fails += check_links_resolve(root)
    fails += check_no_bare_relative(root)
    fails += check_no_token_in_references(root)
    fails += check_no_scripts_named(root)
    fails += check_no_shell_mutations(root)
    fails += check_settings_documented(root)
    fails += check_skill_size_budget(root)
    fails += check_question_context_in_dialog(root)
    fails += check_dialog_size(root)
    fails += check_dashboard_todo_delegates(root)
    fails += check_start_gate_and_overview_mentioned(root)
    fails += check_references_linked_from_entrypoint(root)
    fails += check_long_references_have_contents(root)
    fails += check_no_history_wording(root)
    fails += check_single_term_for_queue_items(root)
    fails += check_descriptions_have_no_angle_brackets(root)
    fails += check_ifq_skill_is_mode_neutral(root)
    fails += check_moved_sections_exist_once(root)
    fails += check_step_headings_uniform(root)
    fails += check_no_step_letter_references(root)
    fails += check_pfq_single_first_step(root)
    fails += check_audit_wait(root)
    fails += check_no_plan_review_gate(root)
    fails += check_pfq_reading_groups(root)
    return fails


class ReferencePathsTest(CfqTestCase):
    def test_links_resolve(self):
        tmp = self._repos_dir
        bad = tmp / "f1-bad"
        good = tmp / "f1-good"
        (bad / "references").mkdir(parents=True)
        (good / "references").mkdir(parents=True)
        (bad / "references" / "real.md").touch()
        (good / "references" / "real.md").touch()
        (bad / "skill.md").write_text("read `${CLAUDE_PLUGIN_ROOT}/references/nope.md`\n")
        (good / "skill.md").write_text(
            "read `${CLAUDE_PLUGIN_ROOT}/references/real.md`\n"
            "read `<plugin-root>/references/real.md`\n"
        )

        out = check_links_resolve(bad)
        self.assertTrue(
            any("nope.md" in line for line in out),
            msg="check 1 self-test did not catch a dangling link",
        )
        out = check_links_resolve(good)
        self.assertEqual(out, [], msg=f"check 1 self-test false-flagged a resolving link: {out}")

    def test_no_bare_relative(self):
        tmp = self._repos_dir / "f2"
        (tmp / "docs").mkdir(parents=True)
        (tmp / "skill.md").write_text("read `references/maintenance.md`\n")
        (tmp / "CLAUDE.md").write_text("see `references/queues.md`\n")
        (tmp / "docs" / "configuration.md").write_text("see `references/doc-style.md`\n")
        (tmp / "reference.md").write_text("read `<plugin-root>/references/queues.md`\n")

        out = check_no_bare_relative(tmp)
        self.assertTrue(
            any("skill.md" in line for line in out),
            msg="check 2 self-test did not catch a bare relative link",
        )
        self.assertFalse(
            any(
                "CLAUDE.md" in line or "configuration.md" in line or "reference.md" in line
                for line in out
            ),
            msg="check 2 self-test flagged an excluded doc file or a <plugin-root>-qualified link",
        )

    def test_no_token_in_references(self):
        tmp = self._repos_dir
        bad = tmp / "f3-bad"
        good = tmp / "f3-good"
        (bad / "references").mkdir(parents=True)
        (good / "references").mkdir(parents=True)
        (bad / "references" / "r.md").write_text("run `${CLAUDE_PLUGIN_ROOT}/scripts/x.sh`\n")
        (good / "references" / "r.md").write_text("run `<plugin-root>/scripts/x.sh`\n")

        out = check_no_token_in_references(bad)
        self.assertTrue(
            out, msg="check 3 self-test did not catch a literal token in a reference file"
        )
        out = check_no_token_in_references(good)
        self.assertEqual(
            out, [], msg=f"check 3 self-test false-flagged the bound <plugin-root> token: {out}"
        )

    def test_no_scripts_named(self):
        tmp = self._repos_dir / "f4"
        (tmp / "skills" / "some-skill").mkdir(parents=True)
        (tmp / "references").mkdir(parents=True)
        (tmp / "scripts").mkdir(parents=True)
        (tmp / "scripts" / "cfq-real.sh").touch()
        (tmp / "skills" / "some-skill" / "SKILL.md").write_text("run `cfq-real.sh`\n")
        (tmp / "references" / "r.md").write_text("run `cfq-real.sh`\n")
        (tmp / "CLAUDE.md").write_text("discusses `cfq-real.sh` and `cfq-ghost.sh` by name\n")

        out = check_no_scripts_named(tmp)
        joined = "\n".join(out)
        self.assertIn(
            "SKILL.md", joined, msg="check 4 self-test did not catch a script named under skills/"
        )
        self.assertIn(
            "references/r.md",
            joined,
            msg="check 4 self-test did not catch a script named under references/",
        )
        self.assertTrue(
            any("CLAUDE.md" in line and "cfq-ghost.sh" in line for line in out),
            msg="check 4 self-test did not catch CLAUDE.md naming a missing script",
        )
        self.assertFalse(
            any("CLAUDE.md" in line and "cfq-real.sh" in line for line in out),
            msg="check 4 self-test false-flagged CLAUDE.md naming a real script",
        )

    def test_no_shell_mutations(self):
        tmp = self._repos_dir / "f5"
        (tmp / "skills" / "some-skill").mkdir(parents=True)
        (tmp / "references").mkdir(parents=True)
        (tmp / "skills" / "some-skill" / "SKILL.md").write_text(
            "Green -> move the file with `mv \"$f\" done/` (`mkdir -p` first).\n"
        )
        (tmp / "references" / "r.md").write_text(
            "Clean up with `rm -f` and pipe through `jq -c '.'`; prose only, no `jq`.\n"
        )

        out = check_no_shell_mutations(tmp)
        joined = "\n".join(out)
        self.assertIn(": mv", joined, msg="check 5 self-test did not catch `mv` in a SKILL.md")
        self.assertIn(": mkdir", joined, msg="check 5 self-test did not catch `mkdir` in a SKILL.md")
        self.assertIn(": rm", joined, msg="check 5 self-test did not catch `rm -f` in a reference file")
        self.assertIn(": jq", joined, msg="check 5 self-test did not catch `jq -c` in command position")
        self.assertEqual(
            4, len(out), msg=f"check 5 self-test false-flagged the trailing prose `jq` mention: {out}"
        )

    def test_settings_documented(self):
        tmp = self._repos_dir / "f6"
        (tmp / "scripts").mkdir(parents=True)
        (tmp / "docs").mkdir(parents=True)
        (tmp / "scripts" / "cfq_settings.py").write_text(
            "SCHEMA = {\n"
            '    "fooKey": {"type": "bool", "default": True},\n'
            '    "barKey": {"type": "string", "default": ""},\n'
            "}\n"
        )
        (tmp / "docs" / "configuration.md").write_text("| `fooKey` | ... |\n")

        out = check_settings_documented(tmp)
        joined = "\n".join(out)
        self.assertIn("barKey", joined, msg="check 6 self-test did not catch an undocumented setting")
        self.assertNotIn("fooKey", joined, msg="check 6 self-test false-flagged a documented setting")

    def test_skill_size_budget(self):
        tmp = self._repos_dir / "f7"
        for name in ("ok", "fat", "expands"):
            (tmp / "skills" / name).mkdir(parents=True)
        (tmp / "skills" / "ok" / "SKILL.md").write_text("small\n")
        (tmp / "skills" / "fat" / "SKILL.md").write_text("x" * 16001)
        literal = "${CLAUDE_PLUGIN_ROOT}"
        body = literal + literal
        (tmp / "skills" / "expands" / "SKILL.md").write_text(
            body + "x" * (15990 - len(body))
        )

        out = check_skill_size_budget(tmp)
        joined = "\n".join(out)
        self.assertIn("fat/SKILL.md", joined, msg="check 7 self-test did not catch a file over budget")
        self.assertIn("16001", joined, msg="check 7 self-test did not name the size in its failure")
        self.assertIn(
            "expands/SKILL.md",
            joined,
            msg="check 7 self-test did not count the plugin-root expansion",
        )
        self.assertNotIn(
            "ok/SKILL.md", joined, msg="check 7 self-test false-flagged a small SKILL.md"
        )
        self.assertEqual(
            2, len(out), msg=f"check 7 self-test should only flag the two over-budget files: {out}"
        )

    def test_audit_wait(self):
        tmp = self._repos_dir / "audit-wait"
        (tmp / "references").mkdir(parents=True)
        f = tmp / "references" / "plan-self-critique.md"
        f.write_text(
            "- **When.** After **Park** has written every phase file, before **Plan Lint**.\n"
        )
        out = check_audit_wait(tmp)
        self.assertEqual(2, len(out), msg=f"the old wording should fail both checks: {out}")

        f.write_text(
            "1. `bin/cfq batch audit \"<batch-dir>\" start`\n"
            "3. Print `⏳ Phase Audit     running` and end the turn.\n"
            "4. `bin/cfq batch audit \"<batch-dir>\" done --findings <n>`\n"
        )
        self.assertEqual([], check_audit_wait(tmp))

    def test_no_plan_review_gate(self):
        tmp = self._repos_dir / "no-review-gate"
        (tmp / "skills" / "plan-for-queue").mkdir(parents=True)
        (tmp / "references").mkdir(parents=True)
        skill = tmp / "skills" / "plan-for-queue" / "SKILL.md"
        skill.write_text("Run `bin/cfq planning open` and `bin/cfq planning close`.\n")
        ref = tmp / "references" / "a.md"
        ref.write_text("Read plan-review.md, then `--review --gate` and awaitingReview.\n")
        out = check_no_plan_review_gate(tmp)
        joined = "\n".join(out)
        for needle in ("plan-review.md", "--review --gate", "awaitingReview"):
            self.assertIn(needle, joined, msg=f"check 21 self-test did not catch {needle}")

        ref.write_text("The ifq code review is `ifq-batch-review.md` and `batchReview`.\n")
        self.assertEqual([], check_no_plan_review_gate(tmp))

        skill.write_text("Run `bin/cfq planning open` only.\n")
        out = check_no_plan_review_gate(tmp)
        self.assertEqual(1, len(out), msg=f"a missing planning close should be the one failure: {out}")
        self.assertIn("planning close", out[0])

    def test_pfq_reading_groups(self):
        tmp = self._repos_dir / "reading-groups"
        (tmp / "skills" / "plan-for-queue").mkdir(parents=True)
        skill = tmp / "skills" / "plan-for-queue" / "SKILL.md"
        good = (
            "Resume: read `${CLAUDE_PLUGIN_ROOT}/references/plan-self-critique.md` first.\n\n"
            "Read **Group A**: interaction-policy.md, explore-escalation.md, grilling.md.\n\n"
            "Read **Group B**: phase-quality.md, phase-template.md,\n"
            "`${CLAUDE_PLUGIN_ROOT}/references/plan-self-critique.md`, plan-park.md,\n"
            "batch-context.md, queue-check.md, language.md.\n"
        )
        skill.write_text(good)
        self.assertEqual([], check_pfq_reading_groups(tmp))

        skill.write_text(good.replace("grilling.md", "").replace("language.md", ""))
        joined = "\n".join(check_pfq_reading_groups(tmp))
        self.assertIn("Group A paragraph does not name grilling.md", joined)
        self.assertIn("Group B paragraph does not name language.md", joined)

        skill.write_text("Read the references.\n")
        out = check_pfq_reading_groups(tmp)
        self.assertEqual(2, len(out), msg=f"missing labels should fail both groups: {out}")

        skill.write_text(good + "Read `${CLAUDE_PLUGIN_ROOT}/references/plan-self-critique.md` again.\n")
        joined = "\n".join(check_pfq_reading_groups(tmp))
        self.assertIn("at most twice", joined)

    def test_question_context_in_dialog(self):
        bad = self._repos_dir / "qctx"
        (bad / "references").mkdir(parents=True)
        (bad / "references" / "interaction-policy.md").write_text(
            "## Decision Question Context\n\nWrite a block right before the `AskUserQuestion` call.\n"
        )
        (bad / "references" / "grilling.md").write_text(
            "Prose block right before the `AskUserQuestion` call.\n"
        )
        (bad / "references" / "orchestrator.md").write_text("Clean.\n")
        joined = "\n".join(check_question_context_in_dialog(bad))
        self.assertIn("interaction-policy.md", joined, msg="check 9 missed the old policy wording")
        self.assertIn("grilling.md", joined, msg="check 9 missed the old grilling wording")
        self.assertNotIn("orchestrator.md", joined, msg="check 9 false-flagged a clean file")

        good = self._repos_dir / "qctx-ok"
        (good / "references").mkdir(parents=True)
        (good / "references" / "interaction-policy.md").write_text(
            "## Decision Question Context\n\nFacts go inside the dialog.\n\n## Next\n"
        )
        (good / "references" / "grilling.md").write_text("Clean.\n")
        (good / "references" / "orchestrator.md").write_text("Clean.\n")
        self.assertEqual([], check_question_context_in_dialog(good))

    def test_dialog_size(self):
        bad = self._repos_dir / "dsize"
        (bad / "references").mkdir(parents=True)
        (bad / "skills" / "plan-for-queue").mkdir(parents=True)
        (bad / "references" / "interaction-policy.md").write_text(
            "## Decision Question Context\n\nFacts go inside the dialog.\n"
        )
        for name in DIALOG_SIZE_FILES:
            (bad / "references" / name).write_text("")
        (bad / "skills" / "plan-for-queue" / "SKILL.md").write_text("")
        joined = "\n".join(check_dialog_size(bad))
        self.assertIn("interaction-policy.md", joined, msg="missed the missing Dialog Size section")
        self.assertIn("plan-inbox.md", joined, msg="missed a file without the pointer")
        self.assertIn("orchestrator.md", joined, msg="missed orchestrator.md without the pointer")
        self.assertIn("plan-for-queue", joined, msg="missed the SKILL.md without the pointer")

        good = self._repos_dir / "dsize-ok"
        (good / "references").mkdir(parents=True)
        (good / "skills" / "plan-for-queue").mkdir(parents=True)
        (good / "references" / "interaction-policy.md").write_text(
            "## Dialog Size\n\n`dialogLines`. One decision per question.\n\n"
            "### Closing Question Layout\n\nText.\n"
        )
        for name in DIALOG_SIZE_FILES:
            (good / "references" / name).write_text("See **Dialog Size**.\n")
        (good / "skills" / "plan-for-queue" / "SKILL.md").write_text("See **Dialog Size**.\n")
        self.assertEqual([], check_dialog_size(good))

    def test_dashboard_todo_delegates(self):
        tmp = self._repos_dir / "f8"
        (tmp / "references").mkdir(parents=True)
        (tmp / "references" / "dashboard.md").write_text(
            "1. List every entry under `todo/*.md`.\n"
            "2. Exit `0` -> done, move the file to `todo/done/`.\n"
        )

        out = check_dashboard_todo_delegates(tmp)
        joined = "\n".join(out)
        self.assertIn(
            "note sweep", joined, msg="check 8 self-test did not catch a missing `note sweep` delegation"
        )
        self.assertIn(
            "move the file",
            joined,
            msg="check 8 self-test did not catch `move the file` hand-instructed prose",
        )
        self.assertIn(
            "todo/done/",
            joined,
            msg="check 8 self-test did not catch `todo/done/` named as a write destination",
        )

        good = self._repos_dir / "f8-good"
        (good / "references").mkdir(parents=True)
        (good / "references" / "dashboard.md").write_text(
            'Run `"<plugin-root>/bin/cfq" note sweep "<repo-root>" --text` and show its output.\n'
        )
        out = check_dashboard_todo_delegates(good)
        self.assertEqual(
            out, [], msg=f"check 8 self-test false-flagged a delegating dashboard.md: {out}"
        )

    def test_start_gate_and_overview_mentioned(self):
        tmp = self._repos_dir / "f9"
        (tmp / "skills" / "implement-for-queue").mkdir(parents=True)
        (tmp / "skills" / "implement-for-queue" / "SKILL.md").write_text(
            "no pointer to the gate here\n"
        )

        out = check_start_gate_and_overview_mentioned(tmp)
        joined = "\n".join(out)
        self.assertIn(
            "implement-for-queue",
            joined,
            msg="check 9 self-test did not catch a missing Start Gate mention",
        )

        good = self._repos_dir / "f9-good"
        (good / "skills" / "implement-for-queue").mkdir(parents=True)
        (good / "skills" / "implement-for-queue" / "SKILL.md").write_text(
            "read ...ifq-batch-start.md's **Start Gate** section...\n"
        )
        out = check_start_gate_and_overview_mentioned(good)
        self.assertEqual(
            out,
            [],
            msg=f"check 9 self-test false-flagged a SKILL.md that mentions the gate: {out}",
        )

    def test_references_linked_from_entrypoint(self):
        tmp = self._repos_dir / "f10"
        (tmp / "skills" / "s").mkdir(parents=True)
        (tmp / "agents").mkdir(parents=True)
        (tmp / "references").mkdir(parents=True)
        for name in ("direct", "viaagent", "indirect"):
            (tmp / "references" / f"{name}.md").write_text("x\n")
        (tmp / "skills" / "s" / "SKILL.md").write_text("read `${CLAUDE_PLUGIN_ROOT}/references/direct.md`\n")
        (tmp / "agents" / "a.md").write_text("read `<plugin-root>/references/viaagent.md`\n")
        # edge case: named only by another reference file
        (tmp / "references" / "direct.md").write_text("see `<plugin-root>/references/indirect.md`\n")

        out = check_references_linked_from_entrypoint(tmp)
        joined = "\n".join(out)
        self.assertIn("indirect.md", joined, msg="check 21 self-test did not catch a reference named only by another reference")
        self.assertNotIn("direct.md is", joined.replace("indirect.md is", ""), msg="check 21 self-test false-flagged a directly linked reference")
        self.assertNotIn("viaagent", joined, msg="check 21 self-test false-flagged a reference named by an agent")
        self.assertEqual(1, len(out), msg=f"check 21 self-test should flag only the indirect file: {out}")

    def test_long_references_have_contents(self):
        tmp = self._repos_dir / "f11"
        (tmp / "references").mkdir(parents=True)

        def body(headings, total, contents=None):
            lines = ["# T", "", "Opening paragraph.", ""]
            if contents is not None:
                lines += ["## Contents"] + [f"- {h}" for h in contents] + [""]
            for h in headings:
                lines += [f"## {h}", "text"]
            lines += ["```", "## Not a heading", "```"]
            lines += ["filler"] * (total - len(lines))
            return "\n".join(lines) + "\n"

        (tmp / "references" / "good.md").write_text(body(["A", "B"], 101, ["A", "B"]))
        (tmp / "references" / "missing-bullet.md").write_text(body(["A", "B"], 101, ["A"]))
        (tmp / "references" / "no-contents.md").write_text(body(["A", "B"], 101))
        # edge case: 100 lines, no Contents
        (tmp / "references" / "short.md").write_text(body(["A", "B"], 100))

        out = check_long_references_have_contents(tmp)
        joined = "\n".join(out)
        self.assertIn("missing-bullet.md", joined, msg="check 11 self-test did not catch a heading missing from Contents")
        self.assertIn("no-contents.md", joined, msg="check 11 self-test did not catch a long file without Contents")
        self.assertNotIn("good.md", joined, msg="check 11 self-test false-flagged a complete Contents")
        self.assertNotIn("short.md", joined, msg="check 11 self-test false-flagged a 100-line file")
        self.assertNotIn("Not a heading", joined, msg="check 11 self-test counted a fenced heading")
        self.assertEqual(2, len(out), msg=f"check 11 self-test flagged the wrong set: {out}")

    def test_no_history_wording(self):
        tmp = self._repos_dir / "f12"
        (tmp / "references").mkdir(parents=True)
        (tmp / "references" / "bad.md").write_text(
            "The overlap prompt no longer asks.\nThat part is unchanged.\nSince v0.2 it works.\n"
        )
        (tmp / "references" / "good.md").write_text(
            "The interview runs unchanged.\nOverlap sets the field automatically.\n"
        )
        out = check_no_history_wording(tmp)
        joined = "\n".join(out)
        self.assertIn("no longer", joined, msg="check 12 self-test did not catch 'no longer'")
        self.assertIn("is unchanged", joined, msg="check 12 self-test did not catch 'is unchanged'")
        self.assertIn("Since v0", joined, msg="check 12 self-test did not catch 'since v<digit>'")
        self.assertNotIn("good.md", joined, msg="check 12 self-test false-flagged plain 'unchanged'")

    def test_single_term_for_queue_items(self):
        tmp = self._repos_dir / "f13"
        (tmp / "references").mkdir(parents=True)
        (tmp / "references" / "bad.md").write_text("Park a Card.\nWrite a queue note.\n")
        (tmp / "references" / "good.md").write_text("Park an entry. Discard the draft.\n")
        out = check_single_term_for_queue_items(tmp)
        joined = "\n".join(out)
        self.assertEqual(2, len(out), msg=f"check 13 self-test flagged the wrong set: {out}")
        self.assertNotIn("good.md", joined, msg="check 13 self-test false-flagged 'discard'")

    def test_descriptions_have_no_angle_brackets(self):
        tmp = self._repos_dir / "f14"
        (tmp / "skills" / "bad").mkdir(parents=True)
        (tmp / "skills" / "good").mkdir(parents=True)
        (tmp / "agents").mkdir(parents=True)
        (tmp / "skills" / "bad" / "SKILL.md").write_text(
            "---\nname: bad\ndescription: >\n  Work off <repo>/.claude/cfq/ plans.\nargument-hint: x\n---\nbody\n"
        )
        (tmp / "skills" / "good" / "SKILL.md").write_text(
            "---\nname: good\ndescription: >\n  Plain text only.\nargument-hint: <briefing>\n---\nbody > <\n"
        )
        (tmp / "agents" / "a.md").write_text(
            "---\nname: a\ndescription: Spawned by x <plugin-root>/y.\ntools: Read\n---\n"
        )
        out = check_descriptions_have_no_angle_brackets(tmp)
        joined = "\n".join(out)
        self.assertIn("bad/SKILL.md", joined, msg="check 14 self-test did not catch '<' in a folded description")
        self.assertIn("a.md", joined, msg="check 14 self-test did not catch '<' in a single-line description")
        self.assertNotIn("good/SKILL.md", joined, msg="check 14 self-test false-flagged argument-hint or the fold marker")

    def test_ifq_skill_is_mode_neutral(self):
        bad = self._repos_dir / "f15-bad"
        good = self._repos_dir / "f15-good"
        for d in (bad, good):
            (d / "skills" / "implement-for-queue").mkdir(parents=True)
        (bad / "skills" / "implement-for-queue" / "SKILL.md").write_text(
            "read `${CLAUDE_PLUGIN_ROOT}/references/orchestrator.md`\n"
            "cold-path detail: read the rest\n"
            "## Step 6 - Size Gate\n"
            "## Step 9 - Commit & Push\n"
            "## Step 5 - Earlier Failed Attempt\n"
        )
        (good / "skills" / "implement-for-queue" / "SKILL.md").write_text(
            "true -> read `${CLAUDE_PLUGIN_ROOT}/references/orchestrator.md`\n"
            "false -> read `${CLAUDE_PLUGIN_ROOT}/references/ifq-classic.md`\n"
            "Prose may mention the Size Gate; only a heading is forbidden.\n"
            "## Step 5 - Mode Switch\n"
        )
        out = check_ifq_skill_is_mode_neutral(bad)
        joined = "\n".join(out)
        self.assertIn("ifq-classic.md", joined, msg="check 15 self-test missed the unnamed classic file")
        self.assertIn("cold-path detail", joined, msg="check 15 self-test missed 'cold-path detail'")
        for needle in ("Size Gate", "Commit & Push", "Earlier Failed Attempt"):
            self.assertIn(needle, joined, msg=f"check 15 self-test missed the {needle!r} heading")
        self.assertNotIn("orchestrator.md", joined, msg="check 15 self-test flagged a named file")
        out = check_ifq_skill_is_mode_neutral(good)
        self.assertEqual(out, [], msg=f"check 15 self-test false-flagged a neutral SKILL.md: {out}")

    def test_moved_sections_exist_once(self):
        def build(name, files):
            d = self._repos_dir / name
            (d / "skills" / "s").mkdir(parents=True)
            (d / "references").mkdir(parents=True)
            for rel, text in files.items():
                (d / rel).write_text(text)
            return d

        def headings(names, level="##"):
            return "".join(f"{level} {n}\n" for n in names)

        good = build(
            "f16-good",
            {
                "skills/s/SKILL.md": headings(["Step 4 - Start Gate"]) + headings(
                    ["Lock Acquisition", "Resume Snapshot"], "###"
                ),
                "references/a.md": headings(MOVED_SECTIONS[3:]),
            },
        )
        self.assertEqual(check_moved_sections_exist_once(good), [])

        missing = build(
            "f16-missing",
            {
                "skills/s/SKILL.md": headings(MOVED_SECTIONS[:5]),
                "references/a.md": headings(MOVED_SECTIONS[6:]),
            },
        )
        out = "\n".join(check_moved_sections_exist_once(missing))
        self.assertIn("'Lint Gate'", out, msg="check 16 self-test missed a section that never arrived")

        # edge case: the same heading in two files
        twice = build(
            "f16-twice",
            {
                "skills/s/SKILL.md": headings(MOVED_SECTIONS),
                "references/a.md": "```\n## Start Gate\n```\n" + headings(["Start Gate"]),
            },
        )
        out = check_moved_sections_exist_once(twice)
        self.assertEqual(1, len(out), msg=f"check 16 self-test flagged the wrong set: {out}")
        self.assertIn("'Start Gate' occurs 2 times", out[0])

    def test_step_headings_uniform(self):
        def build(name, text):
            d = self._repos_dir / name
            (d / "skills" / "s").mkdir(parents=True)
            (d / "skills" / "s" / "SKILL.md").write_text(text)
            return d

        good = build("f17-good", "# T\n\n## Output Format\n## Step 1 \u2014 One\n## Step 2 \u2014 Two\n")
        self.assertEqual(check_step_headings_uniform(good), [])

        # edge case: no step headings at all
        self.assertEqual(check_step_headings_uniform(build("f17-none", "# T\n\n## Boundary\n")), [])

        letter = "\n".join(check_step_headings_uniform(build("f17-letter", "## Step A \u2014 Setup\n")))
        self.assertIn("Step A", letter, msg="check 17 self-test missed a letter heading")
        dotted = "\n".join(check_step_headings_uniform(build("f17-dot", "## 1. Collect\n")))
        self.assertIn("1. Collect", dotted, msg="check 17 self-test missed a dotted heading")
        gap = "\n".join(
            check_step_headings_uniform(build("f17-gap", "## Step 1 \u2014 One\n## Step 3 \u2014 Three\n"))
        )
        self.assertIn("[1, 3]", gap, msg="check 17 self-test missed a gap")
        repeat = "\n".join(
            check_step_headings_uniform(build("f17-rep", "## Step 1 \u2014 One\n## Step 1 \u2014 Again\n"))
        )
        self.assertIn("[1, 1]", repeat, msg="check 17 self-test missed a repeat")

    def test_no_step_letter_references(self):
        bad = self._repos_dir / "f18-bad"
        good = self._repos_dir / "f18-good"
        for d in (bad, good):
            (d / "skills" / "s").mkdir(parents=True)
            (d / "references").mkdir(parents=True)
        (bad / "skills" / "s" / "SKILL.md").write_text("reused by Steps A through D\n")
        (bad / "references" / "r.md").write_text("see Step C and Step 0\n")
        (bad / "CLAUDE.md").write_text("works off todo (Step E)\n")
        (good / "skills" / "s" / "SKILL.md").write_text("## Step 1 \u2014 One\nSee **Management** and Step 12.\n")
        (good / "references" / "r.md").write_text("Step Aggregate is a name, Steps 1-3 are numbers.\n")
        out = check_no_step_letter_references(bad)
        self.assertEqual(4, len(out), msg=f"check 18 self-test flagged the wrong set: {out}")
        self.assertEqual(check_no_step_letter_references(good), [])

    def test_pfq_single_first_step(self):
        def build(name, text):
            d = self._repos_dir / name
            (d / "skills" / "plan-for-queue").mkdir(parents=True)
            (d / "skills" / "plan-for-queue" / "SKILL.md").write_text(text)
            return d

        two = check_pfq_single_first_step(build("f19-two", "run before anything else\nand before anything else\n"))
        self.assertEqual(1, len(two), msg="check 19 self-test missed a second first step")
        self.assertEqual(check_pfq_single_first_step(build("f19-one", "run before anything else\n")), [])
        self.assertEqual(check_pfq_single_first_step(self._repos_dir / "f19-missing"), [])

    def test_conversation_level_reference_covers_every_level(self):
        path = PLUGIN_ROOT / "references" / "conversation-level.md"
        self.assertTrue(path.is_file(), msg="references/conversation-level.md is missing")
        lines = path.read_text(encoding="utf-8").splitlines()
        for level in ("expert", "developer", "admin", "eli5"):
            self.assertIn(f"### {level}", lines, msg=f"heading ### {level} is missing")
            body = lines[lines.index(f"### {level}") + 1:]
            body = body[: next((i for i, ln in enumerate(body) if ln.startswith("#")), len(body))]
            for label in ("Reader:", "Terms:", "Background:"):
                self.assertTrue(
                    any(ln.startswith(label) for ln in body),
                    msg=f"level {level} has no line starting {label}",
                )

    def test_reader_texts_point_to_the_level_reference(self):
        for rel in (
            "references/output-format.md",
            "references/batch-context.md",
            "references/phase-quality.md",
            "references/interaction-policy.md",
            "agents/cfq-phase-worker.md",
            "agents/cfq-phase-tester.md",
        ):
            text = (PLUGIN_ROOT / rel).read_text(encoding="utf-8")
            self.assertIn("conversation-level.md", text, msg=f"{rel} does not point to conversation-level.md")

    def test_real_plugin_tree_passes(self):
        fails = run_all(PLUGIN_ROOT)
        self.assertEqual(fails, [], msg=f"{len(fails)} issue(s) found in {PLUGIN_ROOT}:\n" + "\n".join(fails))


if __name__ == "__main__":
    unittest.main()
