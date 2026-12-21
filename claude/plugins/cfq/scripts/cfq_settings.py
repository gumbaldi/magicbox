#!/usr/bin/env python3
# Usage: cfq_settings.py list [--repo <path> | --global | --default] [--sources]
#        cfq_settings.py get [--repo <path> | --global | --default] [--source] <key>
#        cfq_settings.py set [--repo <path>] <key> <value>
#        cfq_settings.py unset [--repo <path>] <key>
#        cfq_settings.py describe [<key>]
#        cfq_settings.py unknown [--repo <path> | --global]
#        cfq_settings.py menu [--repo <path>] [--group <id>] [--format text|json]
#        cfq_settings.py trust-hook [--repo <path>] [--revoke] [--status]
#        cfq_settings.py state get <key> | state set <key> <value>
"""Manages cfq settings: $HOME/.claude/cfq/settings.json (global) and, per repo,
<repo>/.claude/cfq/settings.json (repo-scoped overrides).

Ported from cfq-settings.sh — a port, not a redesign: exit codes, stdout shapes and error
messages are the invariant this file preserves, not something it improves on.

A read (`list`/`get`) without a tier flag answers for the repository the shell stands in
(env > that repository's file > global file > default); `--repo <path>` names the repository,
`--global` leaves the repository tier out, `--default` returns the schema default only. A write
without `--repo` always goes to the global file.
"""

import argparse
import copy
import json
import os
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from cfq_lib import errors, paths, proc, render, text  # noqa: E402
from cfq_lib.env import home_dir  # noqa: E402

# The eight fixed settings-menu groups, in display order — `settings menu` walks this list, never
# a set (whose iteration order isn't a promise), so the group order is always this order.
GROUPS = [
    {"id": "models", "title": "Models"},
    {"id": "planning", "title": "Planning"},
    {"id": "implementation", "title": "Implementation"},
    {"id": "limits", "title": "Limits & handoff"},
    {"id": "language", "title": "Language & docs"},
    {"id": "maintenance", "title": "Maintenance & security"},
    {"id": "reports", "title": "Reports & telemetry"},
    {"id": "repo", "title": "Repo & git"},
]
GROUP_IDS = [g["id"] for g in GROUPS]

# Empty, a POSIX absolute path or a Windows drive path (`C:\dir`, `C:/dir`); UNC paths stay rejected.
ABS_PATH_PATTERN = r"^($|/.*|[A-Za-z]:[\\/].*)$"

# Single source of truth for every key: type, default, scope, env mapping, description, group,
# plus type-specific validation data (min/max for int, values for enum, pattern for string, shape
# for object). list/get/set/unset/describe/menu and env overrides all walk this generically — a
# new key is one entry here, never a second hand-written case arm.
SCHEMA = {
    "grillMode": {"type": "enum", "default": "stepwise", "values": ["stepwise", "classic"], "scope": ["global", "repo"], "env": "CFQ_GRILL_MODE", "group": "planning", "description": "Interview style for /pfq: stepwise (one question at a time) or classic."},
    "batchReview": {"type": "enum", "default": "off", "values": ["off", "low", "medium", "high"], "scope": ["global", "repo"], "env": "CFQ_BATCH_REVIEW", "group": "implementation", "description": "Run /code-review over the whole batch when its last phase is green: off, or the review's effort level."},
    "batchReviewFindings": {"type": "enum", "default": "auto", "values": ["park", "fix", "auto"], "scope": ["global", "repo"], "env": "CFQ_BATCH_REVIEW_FINDINGS", "group": "implementation", "description": "What the batch review does with findings: park all as a plan entry, fix all in the session, or auto (fix small ones, park the rest)."},
    "planModels": {"type": "array", "default": ["opus", "fable"], "scope": ["global", "repo"], "env": "CFQ_PLAN_MODELS", "group": "models", "description": "Models /pfq is allowed to run under."},
    "implModels": {"type": "array", "default": ["sonnet", "haiku"], "scope": ["global", "repo"], "env": "CFQ_IMPL_MODELS", "group": "models", "description": "Models /ifq is allowed to run under."},
    "orchestratorMode": {"type": "bool", "default": True, "scope": ["global", "repo"], "env": "CFQ_ORCHESTRATOR_MODE", "group": "implementation", "description": "/ifq runs each phase in its own sub-agent instead of implementing in the session itself."},
    "strictWorkerReport": {"type": "bool", "default": True, "scope": ["global", "repo"], "env": "CFQ_STRICT_WORKER_REPORT", "group": "implementation", "description": "The worker verdict parks the report's outOfScope findings as plan entries and holds the report to its strict shape, including attempted and reason for every skipped check; the report is stored in the batch directory. false reads the checks and outOfScope fields but acts on none of them and uses the returned message only."},
    "testerStrictReport": {"type": "bool", "default": True, "scope": ["global", "repo"], "env": "CFQ_TESTER_STRICT_REPORT", "group": "implementation", "description": "The tester report must cover every briefed step and at least as many checks as briefed verifications and a fail must name a finding; a report that does not is rejected and counted in rejectedReports. false keeps only the shape check."},
    "testerCommitGate": {"type": "enum", "default": "refuse", "values": ["refuse", "warn", "off"], "scope": ["global", "repo"], "env": "CFQ_TESTER_COMMIT_GATE", "group": "implementation", "description": "What worker commit does while the tester has not passed the phase (no tester run, a pending fix or open findings): refuse (stop with TESTER_NOT_PASSED unless --accept-findings is given), warn (commit and record it) or off (commit without looking)."},
    "orchestratorModels": {"type": "array", "default": ["sonnet"], "scope": ["global", "repo"], "env": "CFQ_ORCHESTRATOR_MODELS", "group": "models", "description": "Models the orchestrator session itself is allowed to run under; falls back to implModels when empty."},
    "planExploreModel": {"type": "string", "default": "haiku", "scope": ["global", "repo"], "env": "CFQ_PLAN_EXPLORE_MODEL", "group": "models", "description": "Model used for /pfq exploratory sub-agent research."},
    "implExploreModel": {"type": "string", "default": "haiku", "scope": ["global", "repo"], "env": "CFQ_IMPL_EXPLORE_MODEL", "group": "models", "description": "Model used for /ifq exploratory sub-agent research and mechanical test-run delegation."},
    "allowAnyModel": {"type": "bool", "default": False, "scope": ["global", "repo"], "env": "CFQ_ALLOW_ANY_MODEL", "group": "models", "description": "Skip the implModels/planModels gate entirely."},
    "scanRoots": {"type": "array", "default": ["~/git"], "scope": ["global"], "env": "CFQ_SCAN_ROOTS", "group": "repo", "description": "Root directories cfq_scan.py searches for repos with a queue."},
    "useMattpocockGrilling": {"type": "bool", "default": True, "scope": ["global", "repo"], "env": "CFQ_USE_MATTPOCOCK", "group": "planning", "description": "Use the mattpocock-skills grilling skill instead of the built-in one, when installed."},
    "usePonytailAudit": {"type": "bool", "default": True, "scope": ["global", "repo"], "env": "CFQ_USE_PONYTAIL", "group": "maintenance", "description": "Run ponytail-audit during maintenance."},
    "codeLanguage": {"type": "string", "default": "en", "pattern": "^[A-Za-z][A-Za-z-]*$", "scope": ["global", "repo"], "env": "CFQ_CODE_LANGUAGE", "group": "language", "description": "Language of everything executed or read as an instruction: code, comments, commit messages, README, CLAUDE.md, SKILL.md."},
    "docLanguages": {"type": "array", "default": [], "scope": ["global", "repo"], "env": "CFQ_DOC_LANGUAGES", "group": "language", "description": "Additional languages kept under docs/<lang>/; empty means documentation follows codeLanguage alone."},
    "docLevel": {"type": "enum", "default": "minimal", "values": ["minimal", "standard"], "scope": ["global", "repo"], "env": "CFQ_DOC_LEVEL", "group": "language", "description": "How much documentation a repo keeps: minimal (README only) or standard."},
    "conversationLevel": {"type": "enum", "default": "admin", "values": ["expert", "developer", "admin", "eli5"], "scope": ["global", "repo"], "env": "CFQ_CONVERSATION_LEVEL", "group": "language", "description": "Who cfq writes its questions, messages and plan summaries for: expert, developer, admin (a junior system administrator) or eli5 (no technical background)."},
    "maintenanceEvery": {"type": "int", "default": 50, "min": 0, "scope": ["global", "repo"], "env": "CFQ_MAINTENANCE_EVERY", "group": "maintenance", "description": "Commits since the last maintenance run before the next one is due; 0 disables maintenance entirely."},
    "branchPerBatch": {"type": "bool", "default": True, "scope": ["global", "repo"], "env": "CFQ_BRANCH_PER_BATCH", "group": "implementation", "description": "Create a dedicated branch per implementation batch instead of committing to the checked-out branch."},
    "baseBranchStrategy": {"type": "enum", "default": "chainTip", "values": ["chainTip", "newest"], "scope": ["global", "repo"], "env": "CFQ_BASE_BRANCH_STRATEGY", "group": "implementation", "description": "Which branch /ifq recommends as the base of a new batch branch: chainTip (the batch branch that contains all other batch branches) or newest (the newest branch by commit date)."},
    "phaseCommitCommand": {"type": "string", "default": "", "scope": ["repo"], "env": None, "group": "implementation", "description": "Shell command `phase commit` runs in the repository root right before every phase commit (for example `npm run bump-buildversion`); it stages its own changes, and a non-zero exit stops the commit. Environment: CFQ_BATCH_NUMBER, CFQ_PHASE_NUMBER, CFQ_FIRST_PHASE. Empty turns the hook off; repo scope only."},
    "changelogFile": {"type": "string", "default": ".claude/cfq/changelog.yml", "scope": ["global", "repo"], "env": "CFQ_CHANGELOG_FILE", "group": "reports", "description": "Filename of the per-repo changelog cfq_changelog.py writes to."},
    "htmlReport": {"type": "bool", "default": True, "scope": ["global", "repo"], "env": "CFQ_HTML_REPORT", "group": "reports", "description": "Maintain the HTML report portal under `.claude/cfq/reports/` (and `reportDir`); false turns every automatic sync off."},
    "planBlockedPlugins": {"type": "array", "default": [], "scope": ["global", "repo"], "env": "CFQ_PLAN_BLOCKED_PLUGINS", "group": "planning", "description": "Plugins /pfq must never call, even indirectly."},
    "requiredTools": {"type": "array", "default": [], "scope": ["global", "repo"], "env": "CFQ_REQUIRED_TOOLS", "group": "implementation", "description": "Tools a repo needs, as names (`pytest`, `py:pytest`); `/ifq` stops when one is missing, `/pfq` warns. Names are looked up, never run; with a `py:` entry the whole list is checked in the session's shell with its `python3`."},
    "implBlockedPlugins": {"type": "array", "default": [], "scope": ["global", "repo"], "env": "CFQ_IMPL_BLOCKED_PLUGINS", "group": "implementation", "description": "Plugins /ifq must never call, even indirectly."},
    "telemetrySyncRepo": {"type": "string", "default": "", "pattern": ABS_PATH_PATTERN, "scope": ["global", "repo"], "env": "CFQ_TELEMETRY_SYNC_REPO", "group": "reports", "description": "Absolute path (or a Windows drive path such as C:\\dir; UNC paths are not accepted) of a repo telemetry is additionally synced to; empty disables sync."},
    "frameworkRepo": {"type": "string", "default": "", "pattern": ABS_PATH_PATTERN, "scope": ["global"], "env": "CFQ_FRAMEWORK_REPO", "group": "repo", "description": "Absolute path (or a Windows drive path such as C:\\dir; UNC paths are not accepted) of the local cfq source repo; findings about cfq itself are parked there instead of in the repo being worked on. Empty means they collect in the global framework inbox."},
    "stopUsed": {"type": "int", "default": 125000, "min": -1, "scope": ["global", "repo"], "env": "CFQ_STOP_USED", "group": "limits", "description": "Absolute context tokens (input+cache_read+cache_creation) at which /ifq hands off instead of starting another phase; 0 means hand off after every phase, -1 means never stop for this reason."},
    "stopFiveHourPct": {"type": "int", "default": 70, "min": -1, "scope": ["global", "repo"], "env": "CFQ_STOP_FIVE_HOUR_PCT", "group": "limits", "description": "Five-hour rate-limit usage in percent at which /ifq hands off instead of starting another phase; -1 disables the check."},
    "stopSevenDayPct": {"type": "int", "default": 95, "min": -1, "scope": ["global", "repo"], "env": "CFQ_STOP_SEVEN_DAY_PCT", "group": "limits", "description": "Seven-day rate-limit usage in percent at which /ifq hands off instead of starting another phase; -1 disables the check."},
    "onePhasePerSession": {"type": "bool", "default": True, "scope": ["global", "repo"], "env": "CFQ_ONE_PHASE_PER_SESSION", "group": "implementation", "description": "When true, /ifq always hands off after one phase instead of continuing automatically while the context gate allows it."},
    "sessionStaleSeconds": {"type": "int", "default": 1800, "min": 1, "scope": ["global", "repo"], "env": "CFQ_SESSION_STALE_SECONDS", "group": "limits", "description": "Seconds since a session transcript was last touched before it is considered stale (lock takeover, resume staleness)."},
    "todoStaleDays": {"type": "int", "default": 30, "min": 1, "scope": ["global", "repo"], "env": "CFQ_TODO_STALE_DAYS", "group": "limits", "description": "Days after which a waiting todo entry counts as old and is flagged."},
    "ctxWindowLimits": {"type": "object", "shape": {"default": "int", "large": "object"}, "default": {"default": 200000, "large": {"models": ["claude-opus-5", "claude-sonnet-5", "claude-opus-4-8"], "limit": 1000000}}, "scope": ["global", "repo"], "env": None, "group": "limits", "description": "Context-window size in tokens per model, keyed by whether the model gets the large window."},
    "securityTimeoutSeconds": {"type": "int", "default": 30, "min": 1, "scope": ["global"], "env": "CFQ_SECURITY_TIMEOUT_SECONDS", "group": "maintenance", "description": "Timeout in seconds for the batch-completion security scan."},
    "securityFindingsCap": {"type": "int", "default": 20, "min": 1, "scope": ["global"], "env": "CFQ_SECURITY_FINDINGS_CAP", "group": "maintenance", "description": "Maximum number of security findings surfaced per batch-completion scan."},
    "gitStatePolicy": {"type": "enum", "default": "local", "values": ["local", "trackable"], "scope": ["global", "repo"], "env": "CFQ_GIT_STATE_POLICY", "group": "repo", "description": "Whether repo-local cfq workflow state is Git-excluded locally (local) or left to normal repository tracking (trackable)."},
    "i18nExcludePatterns": {"type": "array", "default": ["*/locales/*", "*/locale/*", "*/i18n/*", "*/lang/*", "*/translations/*"], "scope": ["global", "repo"], "env": "CFQ_I18N_EXCLUDE_PATTERNS", "group": "language", "description": "Git pathspec exclusions applied to the /ifq language-prose sample — directories that intentionally hold multiple languages (i18n/locale resource files), never judged as a codeLanguage violation."},
    "reportDir": {"type": "string", "default": "", "pattern": ABS_PATH_PATTERN, "scope": ["global", "repo"], "env": "CFQ_REPORT_DIR", "group": "reports", "description": "Additional copy of every repo's report portal plus a cross-repo index, given as an absolute path or a Windows drive path such as C:\\dir (no UNC paths); empty = repo-local only."},
    "editor": {"type": "string", "default": "vscode", "pattern": "^(off|[a-z][a-z0-9+.-]*)$", "scope": ["global", "repo"], "env": "CFQ_EDITOR", "group": "reports", "description": "URL scheme of the VS Code-family editor the report portal's edit links open (vscode, vscode-insiders, cursor, windsurf, kiro, ...); off hides the editor links."},
    "hostPlatform": {"type": "enum", "default": "auto", "values": ["auto", "wsl", "windows", "posix"], "scope": ["global"], "env": "CFQ_HOST_PLATFORM", "group": "reports", "description": "Which host the browser and editors run on, for portal links and copied paths: auto detects it, anything else overrides detection."},
    "wslDistro": {"type": "string", "default": "", "pattern": "^($|[A-Za-z0-9._-]+)$", "scope": ["global"], "env": "CFQ_WSL_DISTRO", "group": "reports", "description": "WSL distribution name used in portal links on Windows + WSL; empty means detect."},
    "planExploreModelComplex": {"type": "string", "default": "sonnet", "scope": ["global", "repo"], "env": "CFQ_PLAN_EXPLORE_MODEL_COMPLEX", "group": "models", "description": "Model for /pfq Explore agents whose task is to judge rather than to locate."},
    "implExploreModelComplex": {"type": "string", "default": "sonnet", "scope": ["global", "repo"], "env": "CFQ_IMPL_EXPLORE_MODEL_COMPLEX", "group": "models", "description": "Model for /ifq Explore agents whose task is to judge rather than to locate."},
    "planSessionEffort": {"type": "enum", "default": "high", "values": ["off", "low", "medium", "high", "xhigh", "max"], "scope": ["global", "repo"], "env": "CFQ_PLAN_SESSION_EFFORT", "group": "models", "description": "Minimum reasoning effort a /pfq session should run at; a lower level prints a warning and never blocks. off disables the check."},
    "implSessionEffort": {"type": "enum", "default": "high", "values": ["off", "low", "medium", "high", "xhigh", "max"], "scope": ["global", "repo"], "env": "CFQ_IMPL_SESSION_EFFORT", "group": "models", "description": "Minimum reasoning effort a /ifq session should run at; a lower level prints a warning and never blocks. off disables the check."},
    "workerModels": {"type": "array", "default": ["sonnet", "haiku"], "scope": ["global", "repo"], "env": "CFQ_WORKER_MODELS", "group": "models", "description": "Models an /ifq phase worker may run on: the first entry is the default worker, a phase's ## Model section may name any entry, and an escalation goes to the next stronger entry; empty falls back to orchestratorModels, then implModels."},
    "workerEffort": {"type": "enum", "default": "high", "values": ["low", "medium", "high", "xhigh", "max"], "scope": ["global", "repo"], "env": "CFQ_WORKER_EFFORT", "group": "models", "description": "Reasoning effort a phase worker is spawned with unless its ## Model section names one."},
    "testerModel": {"type": "string", "default": "haiku", "pattern": "^(off|[a-z][a-z0-9.-]*)$", "scope": ["global", "repo"], "env": "CFQ_TESTER_MODEL", "group": "models", "description": "Model of the tester agent that checks a phase worker's staged result before the orchestrator commits it; off lets the worker commit itself without a check."},
    "testerEffort": {"type": "enum", "default": "high", "values": ["low", "medium", "high", "xhigh", "max"], "scope": ["global", "repo"], "env": "CFQ_TESTER_EFFORT", "group": "models", "description": "Reasoning effort the tester agent is spawned with."},
    "exploreEffort": {"type": "enum", "default": "medium", "values": ["low", "medium", "high", "xhigh", "max"], "scope": ["global", "repo"], "env": "CFQ_EXPLORE_EFFORT", "group": "models", "description": "Reasoning effort of /pfq and /ifq Explore agents whose task is to locate."},
    "exploreEffortComplex": {"type": "enum", "default": "high", "values": ["low", "medium", "high", "xhigh", "max"], "scope": ["global", "repo"], "env": "CFQ_EXPLORE_EFFORT_COMPLEX", "group": "models", "description": "Reasoning effort of /pfq and /ifq Explore agents whose task is to judge."},
    "planProofRead": {"type": "bool", "default": True, "scope": ["global", "repo"], "env": "CFQ_PLAN_PROOF_READ", "group": "planning", "description": "/pfq's post-write audit also runs a proof-reading agent over every phase planned for a model below the default worker; false skips it."},
    "planStyle": {"type": "enum", "default": "detailed", "values": ["detailed", "lean"], "scope": ["global", "repo"], "env": "CFQ_PLAN_STYLE", "group": "planning", "description": "How /pfq plans a new batch: detailed (step lists and checks for a cheaper worker) or lean (goal, acceptance and risk per phase; a lean orchestrator writes the steps just before each phase). Each batch keeps the style it was planned in."},
    "leanOrchestratorModels": {"type": "array", "default": ["opus", "fable"], "scope": ["global", "repo"], "env": "CFQ_LEAN_ORCHESTRATOR_MODELS", "group": "models", "description": "Models the /ifq session may run under for a lean batch; falls back to orchestratorModels when empty."},
    "dialogLines": {"type": "int", "default": 15, "min": -1, "scope": ["global", "repo"], "env": "CFQ_DIALOG_LINES", "group": "planning", "description": "Most lines one question in a /pfq or /ifq dialog may take before it is split into several questions; a value below 1 switches the splitting off."},
    "auditBarrier": {"type": "bool", "default": True, "scope": ["global", "repo"], "env": "CFQ_AUDIT_BARRIER", "group": "planning", "description": "While the post-write audit of a batch runs, `batch ready` refuses and /ifq never offers the batch; false restores the earlier behaviour (no marker, no refusal)."},
    "preflightInjection": {"type": "bool", "default": True, "scope": ["global", "repo"], "env": "CFQ_PREFLIGHT_INJECTION", "group": "planning", "description": "/pfq and /ifq fetch their read-only preflight when the command loads (/ifq only when no argument text is passed); false makes the skill run the preflight itself."},
}

# Only feeds the hint text of `unknown_keys()`: a key that was replaced by another one. A key
# missing from here is still reported as unknown, just without a hint.
RENAMED_KEYS = {"stopPct": "replaced by stopUsed (absolute tokens, not percent)"}

DEFAULTS = {k: v["default"] for k, v in SCHEMA.items()}

GLOBAL_DIR = f"{home_dir()}/.claude/cfq"
GLOBAL_SETTINGS_FILE = f"{GLOBAL_DIR}/settings.json"
STATE_FILE = f"{GLOBAL_DIR}/state.json"

INT_RE = re.compile(r"^-?\d+$")

PROG = "cfq_settings.py"


def _read_json(path, default):
    try:
        return json.loads(pathlib.Path(path).read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def _write_raw(path, text):
    with open(path, "w") as f:
        f.write(text)


def ensure():
    os.makedirs(GLOBAL_DIR, exist_ok=True)
    if not os.path.isfile(GLOBAL_SETTINGS_FILE):
        _write_raw(GLOBAL_SETTINGS_FILE, "{}\n")


def ensure_state():
    os.makedirs(GLOBAL_DIR, exist_ok=True)
    if not os.path.isfile(STATE_FILE):
        _write_raw(STATE_FILE, "{}\n")


def _merge_objects(base, overlay):
    """jq's `*` operator: recursive merge, overlay wins, nested dicts merge recursively rather
    than replacing a sibling field wholesale."""
    result = dict(base)
    for k, v in overlay.items():
        if k in result and isinstance(result[k], dict) and isinstance(v, dict):
            result[k] = _merge_objects(result[k], v)
        else:
            result[k] = v
    return result


def merge_tier_file(base, file_path):
    """Overlays one JSON file's known keys onto `base`. Object-typed keys merge recursively (a
    partial override must not erase sibling fields); everything else replaces fully. A missing
    file, or one that doesn't parse to a JSON object, leaves `base` unchanged."""
    if not os.path.isfile(file_path):
        return dict(base)
    overlay = _read_json(file_path, default={})
    if not isinstance(overlay, dict):
        return dict(base)
    result = dict(base)
    for k, v in overlay.items():
        if k not in result:
            continue
        if SCHEMA.get(k, {}).get("type") == "object":
            result[k] = _merge_objects(result.get(k) or {}, v)
        else:
            result[k] = v
    return result


def merged_tiers(repo_path):
    """Three tiers below env, highest wins: <repo>/.claude/cfq/settings.json (if repo_path
    given) > $HOME/.claude/cfq/settings.json > schema default."""
    base = merge_tier_file(DEFAULTS, GLOBAL_SETTINGS_FILE)
    for key, entry in SCHEMA.items():
        if "global" not in entry["scope"]:
            base[key] = DEFAULTS[key]  # a repo-only key is never read from the global file
    if repo_path:
        base = merge_tier_file(base, paths.repo_settings_file(repo_path))
    if base.get("docLevel") == "full":
        # docLevel dropped "full" -- a value stored by an older cfq reads back as "standard"
        # rather than erroring, and the file is never rewritten just for reading it.
        base["docLevel"] = "standard"
    return base


def with_overrides(data):
    """Applies env-var overrides on top of tiered JSON, walking SCHEMA generically. Precedence:
    env > everything piped in."""
    result = dict(data)
    for key, entry in SCHEMA.items():
        env_name = entry.get("env")
        if not env_name:
            continue
        val = os.environ.get(env_name, "")
        if not val:
            continue
        type_ = entry["type"]
        if type_ == "bool":
            result[key] = val == "1"
        elif type_ == "int":
            if INT_RE.match(val):
                result[key] = int(val)
            # malformed -- skip, leaves tiered value in place
        elif type_ == "array":
            result[key] = val.split(",")
        elif type_ == "object":
            # No key currently maps an env var to an object type; recursive merge is here so a
            # future one is handled without touching this loop again.
            try:
                parsed = json.loads(val)
            except json.JSONDecodeError:
                parsed = None
            if isinstance(parsed, dict):
                result[key] = _merge_objects(result.get(key) or {}, parsed)
        else:  # enum, string
            result[key] = val
    return result


def key_source(key, repo_path, base_json, final_json):
    """Determines which tier actually supplied `key`'s final value: env:process / repo /
    global / default. "global"/"repo" mean the key is actually present
    in that tier's file on disk — ensure() only ever materializes an empty {} for a fresh global
    file, so a key no one ever `set` stays "default" no matter how many other calls touched it."""
    entry = SCHEMA.get(key, {})
    env_name = entry.get("env")
    if env_name:
        same = base_json.get(key) == final_json.get(key)
        if not same:
            return "env:process"
    if repo_path:
        repo_file = paths.repo_settings_file(repo_path)
        if os.path.isfile(repo_file):
            repo_data = _read_json(repo_file, default={})
            if isinstance(repo_data, dict) and key in repo_data:
                return "repo"
    if os.path.isfile(GLOBAL_SETTINGS_FILE):
        global_data = _read_json(GLOBAL_SETTINGS_FILE, default={})
        if isinstance(global_data, dict) and key in global_data and "global" in SCHEMA[key]["scope"]:
            return "global"
    return "default"


def _apply_set(key, val, repo_path):
    entry = SCHEMA.get(key)
    if entry is None:
        errors.die(f"{PROG}: unknown key '{key}'")

    if repo_path:
        if "repo" not in entry["scope"]:
            errors.die(f"{PROG}: '{key}' cannot be set per repo (scope is global-only)")
        os.makedirs(os.path.join(repo_path, ".claude", "cfq"), exist_ok=True)
        target = paths.repo_settings_file(repo_path)
        if not os.path.isfile(target):
            _write_raw(target, "{}\n")
        data = _read_json(target, default={})
    else:
        if "global" not in entry["scope"]:
            errors.die(f"{PROG}: '{key}' cannot be set globally (scope is repo-only); use --repo")
        ensure()
        target = GLOBAL_SETTINGS_FILE
        data = _read_json(target, default={})

    type_ = entry["type"]
    if type_ == "bool":
        if val not in ("true", "false"):
            errors.die(f"{PROG}: '{key}' must be true or false")
        data[key] = val == "true"
    elif type_ == "int":
        if not INT_RE.match(val):
            errors.die(f"{PROG}: '{key}' must be an integer")
        n = int(val)
        if "min" in entry and n < entry["min"]:
            errors.die(f"{PROG}: '{key}' must be >= {entry['min']}")
        if "max" in entry and n > entry["max"]:
            errors.die(f"{PROG}: '{key}' must be <= {entry['max']}")
        data[key] = n
    elif type_ == "enum":
        if val not in entry["values"]:
            allowed = ", ".join(entry["values"])
            errors.die(f"{PROG}: '{key}' must be one of {allowed}")
        data[key] = val
    elif type_ == "string":
        pattern = entry.get("pattern")
        if pattern and not re.search(pattern, val):
            errors.die(f"{PROG}: '{key}' does not match the required pattern")
        data[key] = val
    elif type_ == "array":
        data[key] = val.split(",")
    elif type_ == "object":
        try:
            parsed = json.loads(val)
        except json.JSONDecodeError:
            errors.die(f"{PROG}: '{key}' must be valid JSON")
        shape = entry.get("shape", {})
        if not isinstance(parsed, dict) or (set(parsed.keys()) - set(shape.keys())):
            errors.die(f"{PROG}: '{key}' has unknown fields")
        data[key] = parsed

    render.write_json(target, data)


def _detect_repo():
    """The git toplevel of the working directory, or "" outside a repository or when
    CFQ_SETTINGS_AUTO_REPO=0 (the test suite's switch)."""
    if os.environ.get("CFQ_SETTINGS_AUTO_REPO") == "0":
        return ""
    result = proc.git(os.getcwd(), "rev-parse", "--show-toplevel")
    return result.stdout.strip() if result.returncode == 0 else ""


def _read_scope(args):
    """Resolves the tier flags of a read into `(repo_path, default_only)`. Tolerates a parser
    that defines only some of the three flags."""
    repo = getattr(args, "repo", None)
    flags = [
        name for name, on in (
            ("--repo", repo), ("--global", getattr(args, "_global", False)),
            ("--default", getattr(args, "default_only", False)),
        ) if on
    ]
    if len(flags) > 1:
        errors.die(f"{PROG}: --repo, --global and --default are mutually exclusive")
    if flags == ["--default"]:
        return "", True
    if flags == ["--global"]:
        return "", False
    if repo:
        return repo, False
    return _detect_repo(), False


def _read_values(args):
    """`(repo_path, base, final)` for a read: the tier chain for the resolved scope, or the plain
    schema defaults for `--default`."""
    repo_path, default_only = _read_scope(args)
    if default_only:
        base = copy.deepcopy(DEFAULTS)
        return repo_path, base, base
    base = merged_tiers(repo_path)
    return repo_path, base, with_overrides(base)


def cmd_list(args):
    ensure()
    repo_path, base, final = _read_values(args)
    if args.want_source:
        out = {k: {"value": final.get(k), "source": key_source(k, repo_path, base, final)} for k in SCHEMA}
        print(render.dump_json(out))
    else:
        print(render.dump_json(final))


def cmd_get(args):
    ensure()
    repo_path, base, final = _read_values(args)
    if args.want_source:
        src = "default" if getattr(args, "default_only", False) else key_source(args.key, repo_path, base, final)
        print(render.dump_json({"value": final.get(args.key), "source": src}))
        return
    type_ = SCHEMA.get(args.key, {}).get("type", "")
    value = final.get(args.key)
    if type_ == "array":
        print(",".join(value))
    elif type_ == "object":
        print(render.dump_json(value))
    else:
        print(render.tostring(value))


def cmd_set(args):
    _apply_set(args.key, args.value, args.repo)
    if args.repo:
        return
    current = _detect_repo()
    if not current:
        return
    repo_file = paths.repo_settings_file(current)
    data = _read_json(repo_file, default={}) if os.path.isfile(repo_file) else {}
    if isinstance(data, dict) and args.key in data:
        print(
            f"{PROG}: note: '{args.key}' is also set in {repo_file} — that value still wins in that repository",
            file=sys.stderr,
        )


def cmd_unset(args):
    key = args.key
    if key not in SCHEMA:
        errors.die(f"{PROG}: unknown key '{key}'")
    if args.repo:
        target = paths.repo_settings_file(args.repo)
        if not os.path.isfile(target):
            return
        data = _read_json(target, default={})
    else:
        ensure()
        target = GLOBAL_SETTINGS_FILE
        data = _read_json(target, default={})
    data.pop(key, None)
    render.write_json(target, data)


def cmd_describe(args):
    fields = ("type", "default", "scope", "env", "description")
    if args.key:
        entry = SCHEMA.get(args.key, {})
        print(render.dump_json({f: entry.get(f) for f in fields}))
    else:
        out = {k: {f: v.get(f) for f in fields} for k, v in SCHEMA.items()}
        print(render.dump_json(out))


def _marker(source):
    """Maps a `key_source()` result onto the four-letter legend `settings menu` prints:
    [D] default [G] global [R] repo [E] env."""
    if source == "env:process":
        return "E"
    if source == "repo":
        return "R"
    if source == "global":
        return "G"
    return "D"


def _format_menu_value(entry, value):
    type_ = entry["type"]
    if type_ == "array":
        return ",".join(value) if value else ""
    if type_ == "object":
        return render.dump_json(value)
    return render.tostring(value)


def _range_str(entry):
    """Allowed-values-or-range text for `settings menu --group`'s type column: enum lists its
    values, int shows its min/max bounds, string shows its validation pattern. Empty for a type
    with none of the three (bool, array, object)."""
    type_ = entry["type"]
    if type_ == "enum":
        return "one of " + "|".join(entry["values"])
    if type_ == "int":
        parts = []
        if "min" in entry:
            parts.append(f">= {entry['min']}")
        if "max" in entry:
            parts.append(f"<= {entry['max']}")
        return ", ".join(parts)
    if type_ == "string" and entry.get("pattern"):
        return f"pattern {entry['pattern']}"
    return ""


def unknown_keys(repo_path):
    """Keys the global file (and, when `repo_path` is given, that repository's file) holds that
    SCHEMA does not know -- reported, never edited. A file that is missing, not JSON, or not a JSON
    object contributes nothing. Global entries first, each tier in its file's own key order."""
    sources = [("global", GLOBAL_SETTINGS_FILE)]
    if repo_path:
        sources.append(("repo", paths.repo_settings_file(repo_path)))
    found = []
    for tier, file_path in sources:
        data = _read_json(file_path, default={}) if os.path.isfile(file_path) else {}
        if not isinstance(data, dict):
            continue
        for key in data:
            if key not in SCHEMA:
                found.append({"key": key, "tier": tier, "file": file_path, "hint": RENAMED_KEYS.get(key, "")})
    return found


def _unknown_lines(unknown):
    lines = []
    for u in unknown:
        hint = f" ({u['hint']})" if u["hint"] else ""
        lines.append(f"⚠️ unknown key '{u['key']}' in {u['file']} — ignored{hint}")
    return lines


def _repo_label(repo_path):
    return pathlib.Path(repo_path).name or "global" if repo_path else "global"


LEGEND = "[D] default  [G] global  [R] repo  [E] env"


def _menu_groups(args, base, final):
    """Builds `{groups:[{id,title,keys:[...]}]}`'s `groups` list -- the one data structure every
    `settings menu` format (text overview, text --group, --format json) renders from, so the three
    can never disagree about a key's value/source/marker."""
    keys_by_group = {g["id"]: [] for g in GROUPS}
    for key, entry in SCHEMA.items():
        keys_by_group[entry["group"]].append(key)

    groups_out = []
    for g in GROUPS:
        if args.group and g["id"] != args.group:
            continue
        group_keys = []
        for key in keys_by_group[g["id"]]:
            entry = SCHEMA[key]
            source = key_source(key, args.repo, base, final)
            group_keys.append({
                "key": key,
                "value": final.get(key),
                "source": source,
                "marker": _marker(source),
                "type": entry["type"],
                "values": entry.get("values"),
                "min": entry.get("min"),
                "scopes": entry["scope"],
                "default": entry["default"],
                "description": entry["description"],
            })
        groups_out.append({"id": g["id"], "title": g["title"], "keys": group_keys})
    return groups_out


def _append_unknown(rendered, unknown):
    return "\n".join([rendered, ""] + _unknown_lines(unknown)) if unknown else rendered


def _render_menu_overview(groups_out, repo_path):
    lines = [f"SETTINGS · {_repo_label(repo_path)}", LEGEND, ""]
    for i, g in enumerate(groups_out, start=1):
        lines.append(f"{i}. {g['title']}")
        # Non-default keys first (stable sort keeps each side in schema-declared order).
        ordered = sorted(g["keys"], key=lambda k: k["source"] == "default")
        preview, remaining = ordered[:2], len(ordered) - min(2, len(ordered))
        rows = [
            [f"[{k['marker']}]", k["key"], _format_menu_value(SCHEMA[k["key"]], k["value"])]
            for k in preview
        ]
        lines.extend(text.table(rows, indent="   "))
        if remaining > 0:
            lines.append(f"   … +{remaining}")
        lines.append("")
    return "\n".join(lines).rstrip("\n")


def _render_menu_group(group_out, repo_path):
    lines = [f"SETTINGS · {_repo_label(repo_path)} · {group_out['title']}", LEGEND, ""]
    rows = []
    for k in group_out["keys"]:
        entry = SCHEMA[k["key"]]
        notes = []
        if "repo" not in entry["scope"]:
            notes.append("global only")
        if "global" not in entry["scope"]:
            notes.append("repo only")
        rows.append([
            f"[{k['marker']}]",
            k["key"],
            _format_menu_value(entry, k["value"]),
            entry["type"],
            _range_str(entry),
            " ".join(notes),
        ])
    lines.extend(text.table(rows, indent="  "))
    return "\n".join(lines)


def cmd_menu(args):
    ensure()
    # The menu edits tiers, so it never uses the automatic repository lookup: its caller names the tier.
    if args.group and args.group not in GROUP_IDS:
        errors.fail("UNKNOWN_GROUP", detail=f"unknown group '{args.group}', want one of {', '.join(GROUP_IDS)}")
    base = merged_tiers(args.repo)
    final = with_overrides(base)
    groups_out = _menu_groups(args, base, final)
    unknown = unknown_keys(args.repo)

    if args.format == "json":
        print(render.dump_json({"groups": groups_out, "unknownKeys": unknown}))
        return
    if args.group:
        print(_append_unknown(_render_menu_group(groups_out[0], args.repo), unknown))
    else:
        print(_append_unknown(_render_menu_overview(groups_out, args.repo), unknown))


def cmd_unknown(args):
    repo_path, _ = _read_scope(args)
    print(render.dump_json(unknown_keys(repo_path)))


def cmd_state_get(args):
    ensure_state()
    data = _read_json(STATE_FILE, default={})
    value = data.get(args.key)
    if value is None or value is False:
        print("null")
    else:
        print(render.tostring(value))


def cmd_state_set(args):
    ensure_state()
    try:
        parsed = json.loads(args.value)
    except json.JSONDecodeError:
        errors.die(f"{PROG}: state value must be valid JSON")
    data = _read_json(STATE_FILE, default={})
    data[args.key] = parsed
    render.write_json(STATE_FILE, data)


def _trust_repo(args):
    """The repository `trust-hook` acts on: `--repo`, else the git toplevel of the working
    directory (independent of the CFQ_SETTINGS_AUTO_REPO test switch)."""
    if args.repo:
        return os.path.realpath(args.repo)
    result = proc.git(os.getcwd(), "rev-parse", "--show-toplevel")
    if result.returncode != 0 or not result.stdout.strip():
        errors.die(f"{PROG}: trust-hook needs a repository: run it inside one or pass --repo <path>")
    return os.path.realpath(result.stdout.strip())


def cmd_trust_hook(args):
    """Approves, withdraws or reports the trust of a repository's `phaseCommitCommand`. Only the
    approval needs a terminal on stdin and stdout, and nothing bypasses that check: revoking and
    reading only reduce or report trust."""
    from cfq_lib import hook_trust

    if args.revoke and args.status:
        errors.die(f"{PROG}: --revoke and --status are mutually exclusive")
    approving = not (args.revoke or args.status)
    if approving and not (sys.stdin.isatty() and sys.stdout.isatty()):
        errors.fail(
            "NOT_A_TERMINAL",
            "approving a commit hook needs a terminal on stdin and stdout",
            "run `bin/cfq settings trust-hook` yourself in a terminal",
        )
    repo = _trust_repo(args)
    ensure()
    command = with_overrides(merged_tiers(repo)).get("phaseCommitCommand") or ""
    state = hook_trust.status(repo, command)
    digest = hook_trust.command_hash(command)[:12] if command else ""
    if args.status:
        print(render.dump_json({"repo": repo, "status": state, "hash": digest}))
        return
    if args.revoke:
        removed = hook_trust.revoke(repo)
        print(f"trust withdrawn for {repo}" if removed else f"nothing was trusted for {repo}")
        return
    if not command:
        errors.die(f"no phase commit hook is set for {repo}")
    offending = hook_trust.control_characters(command)
    if offending:
        errors.die(
            f"{PROG}: the phase commit hook contains control characters ({', '.join(offending)}) "
            f"and was not approved; use a single-line command or call a script"
        )
    print(f"repo:    {repo}")
    print(f"command: {command!r}")
    print(f"hash:    {digest}")
    try:
        answer = input("Trust this command? [y/N] ")
    except EOFError:
        answer = ""
    if answer.strip().lower() not in ("y", "yes"):
        print("not trusted")
        return
    hook_trust.trust(repo, command)
    print(f"trusted {digest} for {repo}")


def build_parser():
    parser = argparse.ArgumentParser(prog=PROG, add_help=True)
    sub = parser.add_subparsers(dest="cmd")

    list_p = sub.add_parser("list")
    list_p.add_argument("--repo")
    list_p.add_argument("--global", action="store_true", dest="_global")
    list_p.add_argument("--default", action="store_true", dest="default_only")
    list_p.add_argument("--source", "--sources", action="store_true", dest="want_source")
    list_p.set_defaults(func=cmd_list)

    get_p = sub.add_parser("get")
    get_p.add_argument("--repo")
    get_p.add_argument("--global", action="store_true", dest="_global")
    get_p.add_argument("--default", action="store_true", dest="default_only")
    get_p.add_argument("--source", "--sources", action="store_true", dest="want_source")
    get_p.add_argument("key")
    get_p.set_defaults(func=cmd_get)

    set_p = sub.add_parser("set")
    set_p.add_argument("--repo")
    set_p.add_argument("--global", action="store_true", dest="_global")
    set_p.add_argument("key")
    set_p.add_argument("value")
    set_p.set_defaults(func=cmd_set)

    unset_p = sub.add_parser("unset")
    unset_p.add_argument("--repo")
    unset_p.add_argument("--global", action="store_true", dest="_global")
    unset_p.add_argument("key")
    unset_p.set_defaults(func=cmd_unset)

    describe_p = sub.add_parser("describe")
    describe_p.add_argument("key", nargs="?")
    describe_p.set_defaults(func=cmd_describe)

    unknown_p = sub.add_parser("unknown")
    unknown_p.add_argument("--repo")
    unknown_p.add_argument("--global", action="store_true", dest="_global")
    unknown_p.set_defaults(func=cmd_unknown)

    menu_p = sub.add_parser("menu")
    menu_p.add_argument("--repo")
    menu_p.add_argument("--group")
    menu_p.add_argument("--format", choices=["text", "json"], default="text")
    menu_p.set_defaults(func=cmd_menu)

    trust_p = sub.add_parser("trust-hook")
    trust_p.add_argument("--repo")
    trust_p.add_argument("--revoke", action="store_true")
    trust_p.add_argument("--status", action="store_true")
    trust_p.set_defaults(func=cmd_trust_hook)

    state_p = sub.add_parser("state")
    state_sub = state_p.add_subparsers(dest="state_cmd")
    state_get_p = state_sub.add_parser("get")
    state_get_p.add_argument("key")
    state_get_p.set_defaults(func=cmd_state_get)
    state_set_p = state_sub.add_parser("set")
    state_set_p.add_argument("key")
    state_set_p.add_argument("value")
    state_set_p.set_defaults(func=cmd_state_set)
    state_p.set_defaults(func=None)

    return parser


def main(argv):
    parser = build_parser()
    args = parser.parse_args(argv)
    func = getattr(args, "func", None)
    if args.cmd == "state" and func is None:
        errors.die(f"usage: {PROG} state get <key> | state set <key> <value>")
    if func is None:
        errors.die(
            f"usage: {PROG} list [--repo <path> | --global | --default] [--sources] | "
            f"get [--repo <path> | --global | --default] [--source] <key> | "
            f"set [--repo <path>] <key> <value> | unset [--repo <path>] <key> | describe [<key>] | "
            f"unknown [--repo <path> | --global] | "
            f"menu [--repo <path>] [--group <id>] [--format text|json] | "
            f"trust-hook [--repo <path>] [--revoke] [--status] | "
            f"state get <key> | state set <key> <value>"
        )
    func(args)


if __name__ == "__main__":
    main(sys.argv[1:])
