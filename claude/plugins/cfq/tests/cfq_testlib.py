"""Shared harness for the cfq test suite.

Not a test module itself — the name deliberately does not match ``test*.py`` so
``unittest discover`` and ``pytest`` both skip it while still importing it.
"""

import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

TESTS_DIR = pathlib.Path(__file__).resolve().parent
PLUGIN_ROOT = TESTS_DIR.parent
SCRIPTS_DIR = PLUGIN_ROOT / "scripts"
CFQ_BIN = PLUGIN_ROOT / "bin" / "cfq"

sys.path.insert(0, str(SCRIPTS_DIR))
from cfq_lib import phase_state, queue as cfq_queue, text as cfq_text  # noqa: E402


def write_status(batch_dir, _overrides=None, **overrides):
    """Builds a batch directory's status.json from the plan files lying in it: every file is
    adopted as `open` (or by its done/ or skipped/ location), then each override moves a phase
    through phase_state.transition(). Keys are slugs; with keyword arguments write the hyphen as
    an underscore (`write_status(d, **{"01_a": "done"})`), or pass a plain dict as the second
    argument. A value is a status, a list of statuses applied in order (`["error", "skipped"]`),
    or a dict `{"status": ..., "reason": ...}`."""
    batch_dir = pathlib.Path(batch_dir)
    phase_state.init(batch_dir)
    phase_state.sync_files(batch_dir)
    known = phase_state.load(batch_dir)["phases"]
    merged = dict(_overrides or {})
    merged.update(overrides)
    for key, value in merged.items():
        slug = key if key in known else key.replace("_", "-")
        steps = value if isinstance(value, list) else [value]
        for step in steps:
            spec = step if isinstance(step, dict) else {"status": step}
            if phase_state.load(batch_dir)["phases"][slug]["status"] != spec["status"]:
                phase_state.transition(batch_dir, slug, spec["status"], reason=spec.get("reason"))


def write_status_under(root):
    """write_status() for every batch directory under every `.claude/cfq/impl` below `root`:
    plan files without an entry are adopted, an existing entry is never changed. A batch in
    `impl/done/` (archived) ends with every phase `done`. Used by the test classes that set
    `auto_status` to give their many ad-hoc batch fixtures a status.json in one place."""
    root = pathlib.Path(root)
    for impl in root.rglob(".claude/cfq/impl"):
        for batch in cfq_queue.list_batch_dirs(impl):
            write_status(batch)
        for batch in cfq_queue.list_batch_dirs(impl / "done"):
            write_status(batch)
            for slug, entry in phase_state.load(batch)["phases"].items():
                if entry["status"] in phase_state.PENDING:
                    phase_state.transition(batch, slug, "done")


def write_status_for_phase_dirs(root):
    """write_status() for every directory under `root` that holds phase files (`NN-*.md`), the
    batch directory itself or its `done/`/`skipped/` -- for the test classes whose ad-hoc batch
    fixtures do not sit under a `.claude/cfq/impl` (brief, lint)."""
    root = pathlib.Path(root)
    batches = set()
    for p in root.rglob("[0-9][0-9]-*.md"):
        batches.add(p.parent.parent if p.parent.name in ("done", "skipped") else p.parent)
    for batch in sorted(batches):
        write_status(batch)


def write_changelog_block(repo, number, batch, status="parked", changelog_file=".claude/cfq/changelog.yml"):
    """Prepends one three-line block (`batchNumber`, `batch`, `status`) and a blank line to
    `<repo>/<changelog_file>` (default `.claude/cfq/changelog.yml`), creating the file and its
    directory when missing. Test
    setup for a changelog that already holds a block, without going through a cfq verb."""
    target = pathlib.Path(repo) / changelog_file
    target.parent.mkdir(parents=True, exist_ok=True)
    old = target.read_text() if target.exists() else ""
    block = f"- batchNumber: {number}\n  batch: {batch}\n  status: {status}\n\n"
    target.write_text(block + old)


class PhaseDirsStatus:
    """Mixin (before CfqTestCase): gives every phase-file directory under the test repos dir its
    status.json before each run_cfq()/run_clean() call; an existing entry is never changed."""
    auto_status = True

    def _prepare_status(self):
        if self.auto_status:
            write_status_for_phase_dirs(self._repos_dir)


class CfqTestCase(unittest.TestCase):
    # A test class sets this True to have every run_cfq()/run_clean() call first give each batch
    # fixture under self._repos_dir its status.json; a test that needs a batch WITHOUT one sets
    # `self.auto_status = False` for its own duration.
    auto_status = False

    def _prepare_status(self):
        if self.auto_status:
            write_status_under(self._repos_dir)

    def setUp(self):
        """Both roots are .resolve()d immediately: on macOS the system temp dir sits under
        /var, itself a symlink to /private/var, so the raw tempfile path and the canonical path
        `git rev-parse --show-toplevel` (or any other realpath-ing lookup) returns are two
        different strings for the same directory. Every fixture built from an unresolved root
        would then silently fail every registry/scan/preflight comparison downstream -- resolving
        once here keeps every derived path canonical from the start, matching what a real
        invocation always gets (repo roots reach `registry add` only after a skill's own
        `git rev-parse --show-toplevel`)."""
        home_dir = tempfile.TemporaryDirectory()
        self.addCleanup(home_dir.cleanup)
        self.home = pathlib.Path(home_dir.name).resolve()

        repos_dir = tempfile.TemporaryDirectory()
        self.addCleanup(repos_dir.cleanup)
        self._repos_dir = pathlib.Path(repos_dir.name).resolve()

    def _base_env(self):
        """Strips CFQ_* plus the host's own XDG_CONFIG_HOME/PONYTAIL_DEFAULT_MODE -- both are
        read directly from os.environ by cfq_doctor.py/cfq_runtime.py regardless of the `home=`
        override, so a CI runner that happens to set XDG_CONFIG_HOME leaks its (nonexistent)
        ponytail config into every test unless a test opts back in via its own `env=`. Reinstates
        CFQ_PORTAL_SYNC=0 on top -- every mutating verb now fires a `portal sync` side effect
        (`cfq_lib/portal_hook.py`), and this suite's directory-content assertions were all written
        before that existed; a test opting back in (only `test_portal_triggers.py` does) overrides
        it via its own `env=`. Also sets CFQ_SETTINGS_AUTO_REPO=0: the suite runs from inside a
        checkout that has its own repository settings file, which a settings read must never pick
        up through the working directory. CLAUDE_EFFORT is stripped as well, so the session-effort
        warning of the preflights never depends on the effort of the session running the suite."""
        env = {
            k: v for k, v in os.environ.items()
            if not k.startswith("CFQ_")
            and k not in ("XDG_CONFIG_HOME", "PONYTAIL_DEFAULT_MODE", "CLAUDE_EFFORT")
        }
        env["CFQ_PORTAL_SYNC"] = "0"
        env["CFQ_SETTINGS_AUTO_REPO"] = "0"
        return env

    def run_cfq(self, *args, home=None, env=None, cwd=None, check=False):
        self._prepare_status()
        run_env = self._base_env()
        run_env["HOME"] = str(home if home is not None else self.home)
        if env:
            run_env.update(env)
        return subprocess.run(
            [str(CFQ_BIN), *args],
            capture_output=True,
            text=True,
            cwd=cwd,
            env=run_env,
            check=check,
        )

    def run_clean(self, *args, env=None, cwd=None, check=False):
        self._prepare_status()
        run_env = {"HOME": str(self.home), "PATH": os.environ.get("PATH", ""), "CFQ_PORTAL_SYNC": "0",
                   "CFQ_SETTINGS_AUTO_REPO": "0"}
        if env:
            run_env.update(env)
        return subprocess.run(
            list(args),
            capture_output=True,
            text=True,
            cwd=cwd,
            env=run_env,
            check=check,
        )

    def assert_status_lines_shape(self, entries):
        """Generic contract check for a `statusLines` array (batch 035 phase 08): every entry
        carries exactly the five keys `status_entry` produces, and `text` is `status_line`
        (plus one `sub_line` per `sub` entry) applied to that same entry's own fields -- covers a
        newly added line automatically, no per-line test needed."""
        for entry in entries:
            self.assertEqual(
                set(entry.keys()), {"label", "icon", "detail", "sub", "text"},
                msg=f"statusLines entry has the wrong key set: {entry}",
            )
            expected = cfq_text.status_line(entry["icon"], entry["label"], entry["detail"])
            if entry["sub"]:
                expected = "\n".join([expected] + [cfq_text.sub_line(s) for s in entry["sub"]])
            self.assertEqual(entry["text"], expected, msg=f"text mismatch for entry: {entry}")

    def json_out(self, proc):
        try:
            return json.loads(proc.stdout)
        except json.JSONDecodeError:
            self.fail(f"could not parse JSON, raw stdout: {proc.stdout!r}")

    def make_repo(self, name="repo"):
        d = self._repos_dir / name
        d.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "init", "-q"], cwd=d, check=True)
        subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=d, check=True)
        subprocess.run(["git", "config", "user.name", "t"], cwd=d, check=True)
        (d / "README.md").write_text("init\n")
        subprocess.run(["git", "add", "README.md"], cwd=d, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=d, check=True)
        return d

    def minimal_path(self, *bins, rename=None):
        """Builds a throwaway PATH directory containing only the given commands (symlinked
        in), so a missing dependency in a test is real, not accidental. `rename` maps a name to
        create in the directory to the real command it should resolve to (e.g.
        {"python": "python3"}, to simulate a host that only has `python` on PATH)."""
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        dir_path = pathlib.Path(d.name)
        for b in bins:
            p = shutil.which(b)
            if p:
                (dir_path / b).symlink_to(p)
        for name, real in (rename or {}).items():
            p = shutil.which(real)
            if p:
                (dir_path / name).symlink_to(p)
        return str(dir_path)
