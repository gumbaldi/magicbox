"""Migrated from test-ifq-preflight.sh (scripts/cfq_ifq_preflight.py, ported from
cfq-ifq-preflight.sh in batch `017` phase 11).

The stub renames `cfq_branch.py` and shadows it by filename -- `cfq-branch.sh` was ported to
Python in batch `017` phase 09 (see batch `014` phase 02 for the shadowing pattern itself).
"""

import json
import os
import shlex
import shutil
import sys
import time
import unittest
from unittest import mock

from cfq_testlib import CfqTestCase, PLUGIN_ROOT, SCRIPTS_DIR, write_status

sys.path.insert(0, str(SCRIPTS_DIR))

from cfq_lib import hook_trust, text  # noqa: E402


class IfqPreflightTest(CfqTestCase):
    auto_status = True

    def setUp(self):
        super().setUp()
        # Copies the whole scripts/ dir so cfq_ifq_preflight.py's own script_dir resolution
        # (and every sibling script it shells out to, e.g. cfq_resume.py -> cfq_branch.py)
        # resolves inside the copy, then swaps cfq_branch.py for a wrapper that logs every
        # invocation before delegating to the real binary. bin/ is copied alongside scripts/
        # (same relative layout as the real plugin) because internal sibling calls now route
        # through bin/cfq, which resolves its own NOUN_SCRIPT table relative to itself.
        self.scripts_copy = self._repos_dir / "scripts"
        shutil.copytree(PLUGIN_ROOT / "scripts", self.scripts_copy)
        shutil.copytree(PLUGIN_ROOT / "bin", self._repos_dir / "bin")
        real = self.scripts_copy / "cfq_branch_real.py"
        (self.scripts_copy / "cfq_branch.py").rename(real)
        self.count_log = self._repos_dir / "branch-calls.log"
        self.count_log.write_text("")
        stub = self.scripts_copy / "cfq_branch.py"
        stub.write_text(f"""#!/usr/bin/env python3
import subprocess
import sys

with open({str(self.count_log)!r}, "a") as f:
    f.write("call\\n")
sys.exit(subprocess.run([sys.executable, {str(real)!r}] + sys.argv[1:]).returncode)
""")
        stub.chmod(0o755)
        self.pf = self.scripts_copy / "cfq_ifq_preflight.py"

    def _run_pf(self, *args, home=None, env=None):
        run_env = {"HOME": str(home if home is not None else self.home)}
        if env:
            run_env.update(env)
        return self.run_clean("python3", str(self.pf), *args, env=run_env)

    def _calls(self):
        return len(self.count_log.read_text().splitlines())

    def _setup_repo(self, name):
        repo = self._repos_dir / name
        self.run_clean("git", "init", "-q", "-b", "main", str(repo))
        self.run_clean(
            "git", "-C", str(repo), "-c", "user.email=a@b.c", "-c", "user.name=a",
            "commit", "-q", "--allow-empty", "-m", "init",
        )
        self.run_clean(
            "python3", str(self.scripts_copy / "cfq_registry.py"), "add", str(repo),
        )
        return repo

    def test_no_repo(self):
        out = self.json_out(self._run_pf(str(self._repos_dir / "does-not-exist")))
        self.assertEqual(out["status"], "NO_REPO", msg=f"non-git status = {out}")
        self.assertNotIn("inbox", out, msg=f"NO_REPO result should carry no inbox key: {out}")

    # ---- --injected (load-time variant of commands/ifq.md) -----------------------------------

    def _cfq_set(self, *args):
        self.run_clean(str(self._repos_dir / "bin" / "cfq"), "settings", "set", *args,
                       env={"HOME": str(self.home)})

    def _tree_snapshot(self, root):
        return sorted((str(p.relative_to(root)), p.stat().st_mtime_ns) for p in root.rglob("*"))

    def test_injected_matches_plain_result_and_marks_it(self):
        repo = self._setup_repo("inj-fields")
        batch = repo / ".claude" / "cfq" / "impl" / "2026-01-01-solo"
        batch.mkdir(parents=True)
        (batch / "01-a.md").write_text("# T\n\n## Size\n\nS\n")
        self.run_clean("git", "-C", str(repo), "branch", "cfq/2026-01-01-solo")

        plain = self.json_out(self._run_pf(str(repo)))
        injected = self.json_out(self._run_pf(str(repo), "--injected"))
        self.assertNotIn("injected", plain)
        self.assertIs(injected["injected"], True)
        self.assertEqual(plain["status"], "OK")
        for key, value in plain.items():
            self.assertEqual(injected[key], value, msg=f"{key} differs")

    def test_injected_with_no_batch_keeps_the_ordinary_status(self):
        repo = self._setup_repo("inj-empty")
        proc = self._run_pf(str(repo), "--injected")
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        out = self.json_out(proc)
        self.assertEqual(out["status"], "NO_BATCH")
        self.assertIs(out["injected"], True)

    def test_injected_switch_off_reports_injection_off(self):
        repo = self._setup_repo("inj-off")
        self._cfq_set("--repo", str(repo), "preflightInjection", "false")
        proc = self._run_pf(str(repo), "--injected")
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        self.assertEqual(self.json_out(proc), {"status": "INJECTION_OFF", "injected": True})

        other = self._setup_repo("inj-off-env")
        proc = self._run_pf(str(other), "--injected", env={"CFQ_PREFLIGHT_INJECTION": "0"})
        self.assertEqual(self.json_out(proc), {"status": "INJECTION_OFF", "injected": True})

    def test_injected_internal_failure_reports_preflight_error(self):
        import contextlib
        import io

        import cfq_ifq_preflight

        repo = self._setup_repo("inj-fail")
        for effect, detail in (
            (RuntimeError("boom\nlast line"), "last line"),
            (SystemExit(1), "preflight exited early"),
        ):
            buf = io.StringIO()
            with mock.patch.object(cfq_ifq_preflight, "cmd_preflight", side_effect=effect):
                with contextlib.redirect_stdout(buf):
                    cfq_ifq_preflight.main([str(repo), "--injected"])
            self.assertEqual(
                json.loads(buf.getvalue()),
                {"status": "PREFLIGHT_ERROR", "injected": True, "detail": detail},
            )

    def test_injected_outside_git_repo_reports_no_repo(self):
        proc = self._run_pf(str(self._repos_dir / "does-not-exist"), "--injected")
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        out = self.json_out(proc)
        self.assertEqual(out["status"], "NO_REPO")
        self.assertIs(out["injected"], True)

    def test_injected_rejects_select_and_intent(self):
        repo = self._setup_repo("inj-args")
        for extra in (("--select", "x"), ("--intent", "resume")):
            proc = self._run_pf(str(repo), "--injected", *extra)
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            out = self.json_out(proc)
            self.assertEqual(out["status"], "INVALID_ARGS", msg=f"{extra}: {out}")
            self.assertIs(out["injected"], True)

    def test_injected_is_read_only(self):
        repo = self._setup_repo("inj-readonly")
        batch = repo / ".claude" / "cfq" / "impl" / "2026-01-01-solo"
        batch.mkdir(parents=True)
        (batch / "01-a.md").write_text("# T\n\n## Size\n\nS\n")
        write_status(batch)
        root = repo / ".claude" / "cfq"
        before = self._tree_snapshot(root)
        self.assertEqual(self.json_out(self._run_pf(str(repo), "--injected"))["status"], "OK")
        self.assertEqual(self._tree_snapshot(root), before)

    # ---- inbox.overview (batch 037 phase 03) --------------------------------------------------

    def test_inbox_overview_matches_real_note_list_call(self):
        repo = self._setup_repo("inbox-overview-reg")
        plan_dir = repo / ".claude" / "cfq" / "plan"
        plan_dir.mkdir(parents=True)
        (plan_dir / "2026-01-01-first.md").write_text("# First\n\nDo it.\n")
        (plan_dir / "2026-01-02-second.md").write_text("# Second\n\nDo it too.\n")

        out = self.json_out(self._run_pf(str(repo)))
        self.assertEqual(out["inbox"]["count"], 2, msg=f"inbox = {out['inbox']}")
        direct = self.run_clean(
            "python3", str(self.scripts_copy / "cfq_note.py"), "list", str(repo), "--overview",
        ).stdout.rstrip("\n")
        self.assertEqual(
            out["inbox"]["overview"], direct,
            msg=f"inbox.overview = {out['inbox']['overview']!r}, direct call = {direct!r}",
        )

    def test_inbox_overview_empty_plan_dir(self):
        repo = self._setup_repo("inbox-overview-empty")
        out = self.json_out(self._run_pf(str(repo)))
        self.assertEqual(out["inbox"]["overview"], "INBOX  empty", msg=f"inbox = {out['inbox']}")
        self.assertEqual(out["inbox"]["count"], 0, msg=f"inbox = {out['inbox']}")

    def test_inbox_present_on_empty_result_path(self):
        # empty_result path (NO_BATCH, no open batch at all) -- the inbox key must still be
        # present here, since that is exactly when the user wants to see what still needs
        # planning.
        repo = self._setup_repo("inbox-no-open-batch")
        out = self.json_out(self._run_pf(str(repo)))
        self.assertEqual(out["status"], "NO_BATCH", msg=f"status = {out}")
        self.assertIn("inbox", out, msg=f"inbox key missing on empty_result path: {out}")
        self.assertEqual(out["inbox"]["overview"], "INBOX  empty", msg=f"inbox = {out['inbox']}")

    def test_continue_mode_calls_branch_once(self):
        repo1 = self._setup_repo("continue-repo")
        batch = repo1 / ".claude" / "cfq" / "impl" / "2026-01-01-solo"
        batch.mkdir(parents=True)
        (batch / "01-a.md").write_text("# T\n\n## Size\n\nS\n")
        self.run_clean("git", "-C", str(repo1), "branch", "cfq/2026-01-01-solo")

        self.count_log.write_text("")
        out = self.json_out(self._run_pf(str(repo1)))
        self.assertEqual(out["status"], "OK", msg=f"continue-mode status = {out}")
        self.assertEqual(out["branch"]["mode"], "continue", msg=f"expected continue mode = {out}")
        self.assertEqual(self._calls(), 1, msg=f"continue-mode cfq_branch.py calls = {self._calls()}, want 1")
        self.assertTrue(
            "implExploreModel" in out["policy"] and "implExploreModelComplex" in out["policy"],
            msg=f"policy missing implExploreModel/implExploreModelComplex: {out}",
        )
        self.assertTrue(
            "reportDir" in out["reporting"] and "htmlReport" in out["reporting"],
            msg=f"missing reporting object: {out}",
        )

    def test_policy_carries_worker_tester_and_effort_keys(self):
        repo = self._setup_repo("worker-policy")
        batch = repo / ".claude" / "cfq" / "impl" / "2026-01-01-solo"
        batch.mkdir(parents=True)
        (batch / "01-a.md").write_text("# T\n\n## Size\n\nS\n")

        out = self.json_out(self._run_pf(str(repo)))
        policy = out["policy"]
        self.assertEqual(policy["workerModels"], ["sonnet", "haiku"], msg=f"policy = {policy}")
        self.assertEqual(policy["workerEffort"], "high", msg=f"policy = {policy}")
        self.assertEqual(policy["testerModel"], "haiku", msg=f"policy = {policy}")
        self.assertEqual(policy["testerEffort"], "high", msg=f"policy = {policy}")
        self.assertEqual(policy["exploreEffort"], "medium", msg=f"policy = {policy}")
        self.assertEqual(policy["exploreEffortComplex"], "high", msg=f"policy = {policy}")
        self.assertEqual(policy["dialogLines"], 15, msg=f"policy = {policy}")

        self._cfq_set("--repo", str(repo), "testerModel", "off")
        out = self.json_out(self._run_pf(str(repo)))
        self.assertEqual(out["policy"]["testerModel"], "off", msg=f"policy = {out['policy']}")

        self._cfq_set("--repo", str(repo), "dialogLines", "20")
        out = self.json_out(self._run_pf(str(repo)))
        self.assertEqual(out["policy"]["dialogLines"], 20, msg=f"policy = {out['policy']}")

    def test_policy_carries_the_conversation_level(self):
        repo = self._setup_repo("convlevel-policy")
        batch = repo / ".claude" / "cfq" / "impl" / "2026-01-01-solo"
        batch.mkdir(parents=True)
        (batch / "01-a.md").write_text("# T\n\n## Size\n\nS\n")

        out = self.json_out(self._run_pf(str(repo)))
        self.assertEqual(out["policy"]["conversationLevel"], "admin", msg=f"policy = {out['policy']}")

        self._cfq_set("--repo", str(repo), "conversationLevel", "eli5")
        out = self.json_out(self._run_pf(str(repo)))
        self.assertEqual(out["policy"]["conversationLevel"], "eli5", msg=f"policy = {out['policy']}")

    def test_use_ponytail_audit_not_in_policy(self):
        repo = self._setup_repo("ponytail-policy")
        batch = repo / ".claude" / "cfq" / "impl" / "2026-01-01-solo"
        batch.mkdir(parents=True)
        (batch / "01-a.md").write_text("# T\n\n## Size\n\nS\n")

        out = self.json_out(self._run_pf(str(repo)))
        self.assertNotIn("usePonytailAudit", out["policy"], msg=f"policy = {out['policy']}")

        out = self.json_out(self._run_pf(str(repo), env={"CFQ_USE_PONYTAIL": "false"}))
        self.assertNotIn("usePonytailAudit", out["policy"], msg=f"policy = {out['policy']}")

        # empty-result path (NO_BATCH) still emits policy, still without usePonytailAudit
        empty_repo = self._setup_repo("ponytail-policy-empty")
        out = self.json_out(self._run_pf(str(empty_repo)))
        self.assertEqual(out["status"], "NO_BATCH", msg=f"empty repo status = {out}")
        self.assertNotIn("usePonytailAudit", out["policy"], msg=f"NO_BATCH policy: {out}")

    def test_batch_review_policy_defaults_and_overrides(self):
        repo = self._setup_repo("batch-review-policy")
        batch = repo / ".claude" / "cfq" / "impl" / "2026-01-01-solo"
        batch.mkdir(parents=True)
        (batch / "01-a.md").write_text("# T\n\n## Size\n\nS\n")

        out = self.json_out(self._run_pf(str(repo)))
        self.assertEqual(out["policy"]["batchReview"], "off", msg=f"policy = {out['policy']}")
        self.assertEqual(
            out["policy"]["batchReviewFindings"], "auto", msg=f"policy = {out['policy']}"
        )

        out = self.json_out(self._run_pf(
            str(repo), env={"CFQ_BATCH_REVIEW": "medium", "CFQ_BATCH_REVIEW_FINDINGS": "park"},
        ))
        self.assertEqual(out["policy"]["batchReview"], "medium", msg=f"policy = {out['policy']}")
        self.assertEqual(
            out["policy"]["batchReviewFindings"], "park", msg=f"policy = {out['policy']}"
        )

    def _tools_repo(self, name):
        repo = self._setup_repo(name)
        batch = repo / ".claude" / "cfq" / "impl" / "2026-01-01-solo"
        batch.mkdir(parents=True)
        (batch / "01-a.md").write_text("# T\n\n## Size\n\nS\n")
        return repo

    def test_required_tools_unset_gives_no_line_and_empty_lists(self):
        repo = self._tools_repo("tools-unset")
        out = self.json_out(self._run_pf(str(repo)))
        unset = {"entries": [], "missing": [], "probe": None}
        self.assertEqual(out["requiredTools"], unset)
        self.assertNotIn("Required Tools", [e["label"] for e in out["statusLines"]])

        empty = self.json_out(self._run_pf(str(self._setup_repo("tools-unset-empty"))))
        self.assertEqual(empty["status"], "NO_BATCH")
        self.assertEqual(empty["requiredTools"], unset)

    HOOK = "echo checked"

    def _hook_repo(self, name, with_batch=True):
        repo = self._tools_repo(name) if with_batch else self._setup_repo(name)
        self.run_cfq("settings", "set", "--repo", str(repo), "phaseCommitCommand", self.HOOK,
                     check=True)
        return repo

    @staticmethod
    def _hook_entries(out):
        return [e for e in out["statusLines"] if e["label"] == "Commit Hook"]

    def test_commit_hook_unset_gives_no_line(self):
        out = self.json_out(self._run_pf(str(self._tools_repo("hook-unset"))))
        self.assertEqual(self._hook_entries(out), [])

    def test_commit_hook_not_approved_gives_warn_line_with_trust_command(self):
        repo = self._hook_repo("hook-untrusted")
        out = self.json_out(self._run_pf(str(repo)))
        entries = self._hook_entries(out)
        self.assertEqual(len(entries), 1, msg=f"statusLines = {out['statusLines']}")
        self.assertEqual(entries[0]["icon"], "warn")
        self.assertIn("phaseCommitCommand not approved", entries[0]["detail"])
        self.assertIn(f"{self._repos_dir / 'bin' / 'cfq'} settings trust-hook --repo {repo}",
                      entries[0]["detail"])
        labels = [e["label"] for e in out["statusLines"]]
        self.assertEqual(labels.index("Commit Hook"), labels.index("Plugin Boundaries") + 1)

    def test_commit_hook_approved_gives_done_line(self):
        repo = self._hook_repo("hook-trusted")
        with mock.patch.dict(os.environ, {"HOME": str(self.home)}):
            hook_trust.trust(repo, self.HOOK)
        out = self.json_out(self._run_pf(str(repo)))
        entries = self._hook_entries(out)
        self.assertEqual(len(entries), 1, msg=f"statusLines = {out['statusLines']}")
        self.assertEqual((entries[0]["icon"], entries[0]["detail"]),
                         ("done", "phaseCommitCommand approved"))

    def test_commit_hook_line_is_on_the_empty_result_with_required_tools(self):
        repo = self._hook_repo("hook-empty", with_batch=False)
        env = {"CFQ_REQUIRED_TOOLS": "sh"}
        out = self.json_out(self._run_pf(str(repo), env=env))
        self.assertEqual(out["status"], "NO_BATCH")
        labels = [e["label"] for e in out["statusLines"]]
        self.assertEqual(labels.count("Commit Hook"), 1, msg=f"labels = {labels}")
        self.assertIn("Required Tools", labels)

    def test_commit_hook_line_does_not_change_status_or_exit_code(self):
        plain = self._tools_repo("hook-plain")
        hooked = self._hook_repo("hook-hooked")
        a, b = self._run_pf(str(plain)), self._run_pf(str(hooked))
        self.assertEqual(a.returncode, b.returncode)
        self.assertEqual(self.json_out(a)["status"], self.json_out(b)["status"])

    def test_required_tools_present_gives_done_line_after_plugin_boundaries(self):
        repo = self._tools_repo("tools-present")
        out = self.json_out(self._run_pf(str(repo), env={"CFQ_REQUIRED_TOOLS": "sh"}))
        labels = [e["label"] for e in out["statusLines"]]
        self.assertEqual(labels.index("Required Tools"), labels.index("Plugin Boundaries") + 1)
        entry = out["statusLines"][labels.index("Required Tools")]
        self.assertEqual((entry["icon"], entry["detail"]), ("done", "1 present"))
        self.assertEqual(out["requiredTools"], {"entries": ["sh"], "missing": [], "probe": None})

    def test_required_tools_missing_gives_fail_line_on_every_path(self):
        env = {"CFQ_REQUIRED_TOOLS": "sh,cfq-no-such-tool"}
        for out in (
            self.json_out(self._run_pf(str(self._tools_repo("tools-missing")), env=env)),
            self.json_out(self._run_pf(str(self._setup_repo("tools-missing-empty")), env=env)),
        ):
            self.assertEqual(out["requiredTools"]["missing"], ["cfq-no-such-tool"])
            self.assertIsNone(out["requiredTools"]["probe"])
            entry = next(e for e in out["statusLines"] if e["label"] == "Required Tools")
            self.assertEqual(entry["icon"], "fail")
            self.assertEqual(
                entry["detail"],
                "missing: cfq-no-such-tool · install them, then re-run /ifq",
            )

    def test_required_tools_with_python_entry_hands_over_a_probe_on_every_path(self):
        env = {"CFQ_REQUIRED_TOOLS": "py:json,py:cfq_no_such_module"}
        for repo in (self._tools_repo("tools-probe"), self._setup_repo("tools-probe-empty")):
            out = self.json_out(self._run_pf(str(repo), env=env))
            required = out["requiredTools"]
            self.assertEqual(required["entries"], ["py:json", "py:cfq_no_such_module"])
            self.assertEqual(required["missing"], [])
            self.assertEqual(
                shlex.split(required["probe"]),
                ["python3", str(self.scripts_copy / "cfq_lib" / "tools.py"), "ifq", str(repo)],
            )
            self.assertNotIn("Required Tools", [e["label"] for e in out["statusLines"]])

    def test_orchestrator_policy_present_and_true_by_default(self):
        repo = self._setup_repo("orch-default")
        batch = repo / ".claude" / "cfq" / "impl" / "2026-01-01-solo"
        batch.mkdir(parents=True)
        (batch / "01-a.md").write_text("# T\n\n## Size\n\nS\n")

        out = self.json_out(self._run_pf(str(repo)))
        self.assertEqual(
            out["policy"]["orchestratorMode"], True, msg=f"orchestratorMode default = {out['policy']}"
        )

    def test_orchestrator_models_falls_back_to_impl_models(self):
        repo = self._setup_repo("orch-fallback")
        batch = repo / ".claude" / "cfq" / "impl" / "2026-01-01-solo"
        batch.mkdir(parents=True)
        (batch / "01-a.md").write_text("# T\n\n## Size\n\nS\n")
        (repo / ".claude" / "cfq" / "settings.json").write_text(
            json.dumps({"orchestratorModels": []})
        )

        out = self.json_out(self._run_pf(str(repo)))
        self.assertEqual(
            out["policy"]["orchestratorModels"], ["sonnet", "haiku"],
            msg=f"an explicitly empty orchestratorModels should fall back to implModels: {out['policy']}",
        )

    def test_orchestrator_models_default_is_sonnet(self):
        repo = self._setup_repo("orch-default")
        batch = repo / ".claude" / "cfq" / "impl" / "2026-01-01-solo"
        batch.mkdir(parents=True)
        (batch / "01-a.md").write_text("# T\n\n## Size\n\nS\n")

        out = self.json_out(self._run_pf(str(repo)))
        self.assertEqual(
            out["policy"]["orchestratorModels"], ["sonnet"],
            msg=f"default orchestratorModels should be sonnet: {out['policy']}",
        )
        self.assertEqual(
            out["policy"]["implModels"], ["sonnet", "haiku"],
            msg=f"default implModels should be sonnet, haiku: {out['policy']}",
        )

    def test_orchestrator_models_override_leaves_impl_models_untouched(self):
        repo = self._setup_repo("orch-override")
        batch = repo / ".claude" / "cfq" / "impl" / "2026-01-01-solo"
        batch.mkdir(parents=True)
        (batch / "01-a.md").write_text("# T\n\n## Size\n\nS\n")

        out = self.json_out(self._run_pf(str(repo), env={"CFQ_ORCHESTRATOR_MODELS": "opus"}))
        self.assertEqual(
            out["policy"]["orchestratorModels"], ["opus"], msg=f"override = {out['policy']}"
        )
        self.assertEqual(
            out["policy"]["implModels"], ["sonnet", "haiku"],
            msg=f"fallback substitution must not overwrite implModels: {out['policy']}",
        )

    def test_orchestrator_models_empty_is_a_legitimate_answer(self):
        repo = self._setup_repo("orch-both-empty")
        batch = repo / ".claude" / "cfq" / "impl" / "2026-01-01-solo"
        batch.mkdir(parents=True)
        (batch / "01-a.md").write_text("# T\n\n## Size\n\nS\n")
        (repo / ".claude" / "cfq" / "settings.json").write_text(json.dumps({"implModels": [], "orchestratorModels": []}))

        out = self.json_out(self._run_pf(str(repo)))
        self.assertEqual(
            out["policy"]["orchestratorModels"], [],
            msg=f"both empty should stay empty, not error: {out['policy']}",
        )

    def test_new_mode_calls_branch_twice_across_sequence(self):
        # new mode: preflight (1) + mutation's post-checkout confirm (1) = 2, combined across
        # the sequence.
        repo2 = self._setup_repo("new-repo")
        batch = repo2 / ".claude" / "cfq" / "impl" / "2026-01-01-fresh"
        batch.mkdir(parents=True)
        (batch / "01-a.md").write_text("# T\n\n## Size\n\nL\n")

        self.count_log.write_text("")
        out = self.json_out(self._run_pf(str(repo2)))
        self.assertEqual(out["branch"]["mode"], "new", msg=f"expected new mode = {out}")
        branch = out["branch"]["branch"]
        self.run_clean("git", "-C", str(repo2), "checkout", "-q", "-b", branch)
        self.run_clean(
            "python3", str(self.scripts_copy / "cfq_branch.py"), "plan", str(repo2), "2026-01-01-fresh",
            env={"HOME": str(self.home)},
        )
        self.assertEqual(self._calls(), 2, msg=f"new-mode cfq_branch.py calls = {self._calls()}, want 2")

    def test_selection_filters(self):
        repo3 = self._setup_repo("multi-repo")
        qdir = repo3 / ".claude" / "cfq" / "impl"
        for name in ["2026-01-01-alpha", "2026-01-02-beta", "2026-01-03-blocked", "2026-01-04-planning"]:
            (qdir / name).mkdir(parents=True)
        (qdir / "2026-01-01-alpha" / "01-a.md").touch()
        (qdir / "2026-01-02-beta" / "01-b.md").touch()
        (qdir / "2026-01-03-blocked" / "01-c.md").touch()
        (qdir / "2026-01-04-planning" / "01-d.md").touch()
        (qdir / "2026-01-03-blocked" / ".dependsOn").write_text("2026-01-01-alpha\n")
        (qdir / "2026-01-04-planning" / ".planning").touch()

        out = self.json_out(self._run_pf(str(repo3)))
        self.assertEqual(out["status"], "OK", msg=f"multi status = {out}")
        self.assertEqual(
            out["batch"]["name"], "2026-01-01-alpha",
            msg=f"2+ selectable should auto-pick the first by order: {out}",
        )
        self.assertEqual(
            out["nextPhase"]["slug"], "01-a", msg=f"2+ selectable nextPhase: {out}"
        )
        got = sorted(b["name"] for b in out["selection"]["selectable"])
        self.assertEqual(got, ["2026-01-01-alpha", "2026-01-02-beta"], msg=f"selectable = {got}")
        self.assertEqual(
            [b["name"] for b in out["selection"]["blocked"]], ["2026-01-03-blocked"],
            msg=f"blocked = {out}",
        )
        self.assertEqual(
            out["selection"]["planning"], ["2026-01-04-planning"], msg=f"planning = {out}"
        )

        # --select round-trip resolves one of the ambiguous batches
        out = self.json_out(self._run_pf(str(repo3), "--select", "2026-01-02-beta"))
        self.assertEqual(
            out["batch"]["name"], "2026-01-02-beta", msg=f"--select did not resolve batch: {out}"
        )
        self.assertEqual(out["nextPhase"]["slug"], "01-b", msg=f"--select nextPhase: {out}")

    def test_multiple_selectable_high_priority_first(self):
        repo = self._setup_repo("multi-priority")
        qdir = repo / ".claude" / "cfq" / "impl"
        (qdir / "2026-01-01-alpha").mkdir(parents=True)
        (qdir / "2026-01-02-beta").mkdir(parents=True)
        (qdir / "2026-01-01-alpha" / "01-a.md").touch()
        (qdir / "2026-01-02-beta" / "01-b.md").touch()
        (qdir / "2026-01-02-beta" / ".priority").write_text("high\n")

        out = self.json_out(self._run_pf(str(repo)))
        self.assertEqual(out["status"], "OK", msg=f"multi-priority status = {out}")
        self.assertEqual(
            out["batch"]["name"], "2026-01-02-beta",
            msg=f"flagged batch should be chosen over an earlier-named one: {out}",
        )

    def test_select_unavailable_batch(self):
        repo = self._setup_repo("select-unavailable")
        qdir = repo / ".claude" / "cfq" / "impl"
        (qdir / "2026-01-01-alpha").mkdir(parents=True)
        (qdir / "2026-01-02-blocked").mkdir(parents=True)
        (qdir / "2026-01-01-alpha" / "01-a.md").touch()
        (qdir / "2026-01-02-blocked" / "01-b.md").touch()
        (qdir / "2026-01-02-blocked" / ".dependsOn").write_text("2026-01-01-alpha\n")

        out = self.json_out(self._run_pf(str(repo), "--select", "2026-01-02-blocked"))
        self.assertEqual(out["status"], "SELECT_UNAVAILABLE", msg=f"blocked --select = {out}")
        self.assertIsNone(out["batch"], msg=f"blocked --select should leave batch null: {out}")
        self.assertEqual(
            [b["name"] for b in out["selection"]["blocked"]], ["2026-01-02-blocked"],
            msg=f"blocked --select selection = {out}",
        )

        out = self.json_out(self._run_pf(str(repo), "--select", "does-not-exist"))
        self.assertEqual(out["status"], "SELECT_UNAVAILABLE", msg=f"unknown --select = {out}")
        self.assertIsNone(out["batch"], msg=f"unknown --select should leave batch null: {out}")

    def test_blocked_only_auto_selects_unblocked_dep(self):
        # only blocked batches left -> BLOCKED never happens if an unblocked dep exists (a real,
        # unfinished dependency actually blocks)
        repo4 = self._setup_repo("blocked-only")
        (repo4 / ".claude" / "cfq" / "impl" / "2026-01-01-dep").mkdir(parents=True)
        (repo4 / ".claude" / "cfq" / "impl" / "2026-01-02-b").mkdir(parents=True)
        (repo4 / ".claude" / "cfq" / "impl" / "2026-01-01-dep" / "01-x.md").touch()
        (repo4 / ".claude" / "cfq" / "impl" / "2026-01-02-b" / "01-x.md").touch()
        (repo4 / ".claude" / "cfq" / "impl" / "2026-01-02-b" / ".dependsOn").write_text("2026-01-01-dep\n")
        out = self.json_out(self._run_pf(str(repo4)))
        self.assertEqual(out["status"], "OK", msg=f"blocked-only status = {out}")
        self.assertEqual(
            out["batch"]["name"], "2026-01-01-dep",
            msg=f"should auto-select the unblocked dep batch: {out}",
        )
        got = [b["name"] for b in out["selection"]["blocked"]]
        self.assertEqual(got, ["2026-01-02-b"], msg=f"blocked list = {got}")

    def test_unknown_dependency_never_blocks(self):
        # an unresolvable dependency name is surfaced but never blocks
        repo4b = self._setup_repo("unknown-dep")
        (repo4b / ".claude" / "cfq" / "impl" / "2026-01-01-b").mkdir(parents=True)
        (repo4b / ".claude" / "cfq" / "impl" / "2026-01-01-b" / "01-x.md").touch()
        (repo4b / ".claude" / "cfq" / "impl" / "2026-01-01-b" / ".dependsOn").write_text("does-not-exist\n")
        out = self.json_out(self._run_pf(str(repo4b)))
        self.assertEqual(out["status"], "OK", msg=f"unknown-dep should not block: {out}")
        self.assertEqual(
            out["batch"]["name"], "2026-01-01-b", msg=f"unknown-dep batch should be selectable: {out}"
        )

    def test_selection_entries_carry_goal_field(self):
        repo = self._setup_repo("goal-selection")
        qdir = repo / ".claude" / "cfq" / "impl"
        long_batch = qdir / "2026-01-01-alpha"
        long_batch.mkdir(parents=True)
        (long_batch / "01-a.md").touch()
        long_goal = " ".join(f"word{i}" for i in range(60))
        (long_batch / ".batch-context.md").write_text(f"# Batch Context\n\n## Goal\n\n{long_goal}\n")

        no_context_batch = qdir / "2026-01-02-beta"
        no_context_batch.mkdir(parents=True)
        (no_context_batch / "01-b.md").touch()

        out = self.json_out(self._run_pf(str(repo)))
        self.assertEqual(out["status"], "OK", msg=f"goal-selection status = {out}")
        by_name = {b["name"]: b for b in out["selection"]["selectable"]}
        self.assertIn("goal", by_name["2026-01-01-alpha"], msg=f"goal key missing: {out}")
        alpha_goal = by_name["2026-01-01-alpha"]["goal"]
        self.assertLessEqual(len(alpha_goal), 121, msg=f"goal not cut to 120: {alpha_goal!r}")
        self.assertTrue(alpha_goal.endswith("…"), msg=f"goal not ellipsized: {alpha_goal!r}")
        self.assertIsNone(by_name["2026-01-02-beta"]["goal"], msg=f"no context -> goal should be null: {out}")

    def test_resolved_batch_has_no_brief_text(self):
        repo = self._setup_repo("goal-resolved")
        batch = repo / ".claude" / "cfq" / "impl" / "2026-01-01-solo"
        batch.mkdir(parents=True)
        (batch / "01-a.md").write_text("# T\n\n## Size\n\nS\n")
        (batch / ".batch-context.md").write_text("# Batch Context\n\n## Goal\n\nSolo batch goal.\n")

        out = self.json_out(self._run_pf(str(repo)))
        self.assertNotIn("briefText", out["batch"], msg=f"batch carries briefText: {out['batch']!r}")
        for key in ("name", "priority", "phaseCount", "dependsOn"):
            self.assertIn(key, out["batch"], msg=f"batch missing {key}: {out['batch']!r}")

    def test_selected_batch_has_no_brief_text(self):
        repo = self._setup_repo("select-no-brief")
        qdir = repo / ".claude" / "cfq" / "impl"
        for name in ("2026-01-01-alpha", "2026-01-02-beta"):
            (qdir / name).mkdir(parents=True)
            (qdir / name / "01-a.md").write_text("# T\n\n## Size\n\nS\n")

        out = self.json_out(self._run_pf(str(repo), "--select", "2026-01-02-beta"))
        self.assertEqual(out["batch"]["name"], "2026-01-02-beta", msg=f"--select batch = {out}")
        self.assertNotIn("briefText", out["batch"], msg=f"batch carries briefText: {out['batch']!r}")
        for key in ("name", "priority", "phaseCount", "dependsOn"):
            self.assertIn(key, out["batch"], msg=f"batch missing {key}: {out['batch']!r}")

    def test_high_priority_batch_queue_text_row_shows_high(self):
        repo = self._setup_repo("high-row")
        batch = repo / ".claude" / "cfq" / "impl" / "2026-01-01-solo"
        batch.mkdir(parents=True)
        (batch / "01-a.md").write_text("# T\n\n## Size\n\nS\n")
        (batch / ".priority").write_text("high\n")

        out = self.json_out(self._run_pf(str(repo)))
        self.assertIn("high · ", out["selection"]["queueText"], msg=f"queueText = {out['selection']['queueText']!r}")

    def test_all_done_not_finished_batch_resumes_with_null_next_phase(self):
        repo = self._setup_repo("all-done-not-finished")
        batch = repo / ".claude" / "cfq" / "impl" / "2026-01-01-unfinished"
        (batch / "done").mkdir(parents=True)
        (batch / "done" / "01-a.md").touch()
        (batch / "done" / "02-b.md").touch()

        out = self.json_out(self._run_pf(str(repo)))
        self.assertEqual(out["status"], "OK", msg=f"all-done-not-finished status = {out}")
        self.assertEqual(
            out["selection"]["inProgress"], "2026-01-01-unfinished", msg=f"inProgress = {out}"
        )
        self.assertEqual(out["batch"]["name"], "2026-01-01-unfinished", msg=f"batch = {out}")
        self.assertIsNone(out["nextPhase"], msg=f"nextPhase should be null: {out}")
        self.assertIsNone(out["contextGate"], msg=f"contextGate should be null: {out}")

    def test_batch_with_every_remaining_phase_skipped_is_still_selected(self):
        repo = self._setup_repo("all-skipped")
        batch = repo / ".claude" / "cfq" / "impl" / "2026-01-01-skipped"
        batch.mkdir(parents=True)
        (batch / "01-a.md").write_text("# T\n\n## Size\n\nS\n")
        (batch / "02-b.md").write_text("# T\n\n## Size\n\nS\n")
        write_status(batch, **{"01_a": "done", "02_b": "skipped"})

        out = self.json_out(self._run_pf(str(repo)))
        self.assertEqual(out["status"], "OK", msg=f"all-remaining-skipped status = {out}")
        self.assertEqual(out["batch"]["name"], "2026-01-01-skipped", msg=f"batch = {out}")
        self.assertIsNone(out["nextPhase"], msg=f"nextPhase should be null: {out}")
        self.assertEqual(out["batch"]["skipped"], 1, msg=f"batch = {out}")
        self.assertFalse(out["startGate"]["offerSkip"], msg=f"startGate = {out}")

    def _phase_batch(self, repo, name, slugs):
        batch = repo / ".claude" / "cfq" / "impl" / name
        batch.mkdir(parents=True)
        for slug in slugs:
            (batch / f"{slug}.md").write_text("# T\n\n## Size\n\nS\n")
        write_status(batch)
        return batch

    def _record_red(self, batch, slug):
        pf = self._repos_dir / f"{slug}-red.json"
        pf.write_text(json.dumps({
            "phase": slug, "status": "red", "summary": "boom", "errors": ["x"],
        }))
        self.run_cfq("phase", "record", str(batch), str(pf), "--no-telemetry", check=True)

    def test_skipped_phase_is_passed_over_and_offers_no_skip(self):
        repo = self._setup_repo("skip-passed-over")
        batch = self._phase_batch(repo, "2026-01-01-skip", ["01-a", "02-b"])
        self.run_cfq("phase", "skip", str(batch), "01", "--reason", "obsolete", check=True)

        out = self.json_out(self._run_pf(str(repo)))
        self.assertEqual(out["status"], "OK", msg=f"status = {out}")
        self.assertEqual(out["nextPhase"]["slug"], "02-b", msg=f"nextPhase = {out['nextPhase']}")
        self.assertEqual(out["nextPhase"]["status"], "open", msg=f"nextPhase = {out['nextPhase']}")
        self.assertFalse(out["startGate"]["offerSkip"], msg=f"startGate = {out['startGate']}")
        self.assertEqual(out["batch"]["skipped"], 1, msg=f"batch = {out['batch']}")

    def test_no_skipped_phase_reports_zero_skipped(self):
        repo = self._setup_repo("skip-none")
        self._phase_batch(repo, "2026-01-01-noskip", ["01-a"])

        out = self.json_out(self._run_pf(str(repo)))
        self.assertEqual(out["batch"]["skipped"], 0, msg=f"batch = {out['batch']}")

    def test_error_phase_stays_next_and_offers_skip_when_gate_fires(self):
        repo = self._setup_repo("skip-error")
        batch = self._phase_batch(repo, "2026-01-01-err", ["01-a", "02-b"])
        self._record_red(batch, "01-a")

        out = self.json_out(self._run_pf(str(repo)))
        self.assertEqual(out["nextPhase"]["slug"], "01-a", msg=f"nextPhase = {out['nextPhase']}")
        self.assertEqual(out["nextPhase"]["status"], "error", msg=f"nextPhase = {out['nextPhase']}")
        self.assertTrue(out["nextPhase"]["failedAttempt"]["found"], msg=f"nextPhase = {out['nextPhase']}")
        self.assertTrue(out["startGate"]["fire"], msg=f"startGate = {out['startGate']}")
        self.assertTrue(out["startGate"]["offerSkip"], msg=f"startGate = {out['startGate']}")

        resumed = self.json_out(self._run_pf(str(repo), "--intent", "resume"))
        self.assertEqual(resumed["nextPhase"]["slug"], "01-a", msg=f"nextPhase = {resumed}")
        self.assertFalse(resumed["startGate"]["fire"], msg=f"startGate = {resumed['startGate']}")
        self.assertFalse(resumed["startGate"]["offerSkip"], msg=f"startGate = {resumed['startGate']}")

    def test_batch_without_readable_status_file_is_not_offered(self):
        self.auto_status = False
        repo = self._setup_repo("no-status-file")
        qdir = repo / ".claude" / "cfq" / "impl"
        broken = qdir / "2026-01-01-broken"
        broken.mkdir(parents=True)
        (broken / "01-a.md").write_text("# T\n\n## Size\n\nS\n")
        bad = qdir / "2026-01-02-badjson"
        bad.mkdir(parents=True)
        (bad / "01-a.md").write_text("# T\n\n## Size\n\nS\n")
        (bad / "status.json").write_text("{not json")
        good = qdir / "2026-01-03-good"
        good.mkdir(parents=True)
        (good / "01-a.md").write_text("# T\n\n## Size\n\nS\n")
        write_status(good)

        out = self.json_out(self._run_pf(str(repo)))
        self.assertEqual(out["status"], "OK", msg=f"status = {out}")
        self.assertEqual(out["batch"]["name"], "2026-01-03-good", msg=f"batch = {out}")
        offered = [x["name"] for x in out["selection"]["selectable"]]
        self.assertNotIn("2026-01-01-broken", offered, msg=f"selectable = {offered}")
        self.assertNotIn("2026-01-02-badjson", offered, msg=f"selectable = {offered}")

    def test_all_done_not_finished_batch_still_blocks_a_dependent(self):
        repo = self._setup_repo("unfinished-blocks-dependent")
        qdir = repo / ".claude" / "cfq" / "impl"
        a = qdir / "2026-01-01-a"
        (a / "done").mkdir(parents=True)
        (a / "done" / "01-x.md").touch()
        b = qdir / "2026-01-02-b"
        b.mkdir(parents=True)
        (b / "01-y.md").touch()
        (b / ".dependsOn").write_text("2026-01-01-a\n")

        out = self.json_out(self._run_pf(str(repo)))
        self.assertEqual(out["status"], "OK", msg=f"status = {out}")
        self.assertEqual(out["batch"]["name"], "2026-01-01-a", msg=f"resolved batch = {out}")
        self.assertEqual(
            [x["name"] for x in out["selection"]["blocked"]], ["2026-01-02-b"], msg=f"blocked = {out}"
        )

    def test_zero_zero_batch_alone_is_no_batch(self):
        repo = self._setup_repo("zero-zero-alone")
        (repo / ".claude" / "cfq" / "impl" / "2026-01-01-empty").mkdir(parents=True)
        out = self.json_out(self._run_pf(str(repo)))
        self.assertEqual(out["status"], "NO_BATCH", msg=f"0/0-only status = {out}")

    def test_no_batch(self):
        # nothing at all -> NO_BATCH
        repo5 = self._setup_repo("empty-repo")
        out = self.json_out(self._run_pf(str(repo5)))
        self.assertEqual(out["status"], "NO_BATCH", msg=f"empty-repo status = {out}")

    def test_multiple_in_progress(self):
        repo6 = self._setup_repo("multi-inprogress")
        qdir6 = repo6 / ".claude" / "cfq" / "impl"
        (qdir6 / "2026-01-01-a" / "done").mkdir(parents=True)
        (qdir6 / "2026-01-02-b" / "done").mkdir(parents=True)
        (qdir6 / "2026-01-01-a" / "01-x.md").touch()
        (qdir6 / "2026-01-01-a" / "done" / "00-y.md").touch()
        (qdir6 / "2026-01-02-b" / "01-x.md").touch()
        (qdir6 / "2026-01-02-b" / "done" / "00-y.md").touch()
        out = self.json_out(self._run_pf(str(repo6)))
        self.assertEqual(out["status"], "MULTIPLE_IN_PROGRESS", msg=f"multi-inprogress status = {out}")
        got = sorted(out["selection"]["multipleInProgress"])
        self.assertEqual(got, ["2026-01-01-a", "2026-01-02-b"], msg=f"multipleInProgress = {got}")

    def test_single_in_progress_auto_selects(self):
        repo7 = self._setup_repo("single-inprogress")
        qdir7 = repo7 / ".claude" / "cfq" / "impl"
        (qdir7 / "2026-01-01-inprog" / "done").mkdir(parents=True)
        (qdir7 / "2026-01-02-other").mkdir(parents=True)
        (qdir7 / "2026-01-01-inprog" / "01-a.md").touch()
        (qdir7 / "2026-01-01-inprog" / "done" / "00-x.md").touch()
        (qdir7 / "2026-01-02-other" / "01-b.md").touch()
        out = self.json_out(self._run_pf(str(repo7)))
        self.assertEqual(out["status"], "OK", msg=f"single-inprogress status = {out}")
        self.assertEqual(
            out["selection"]["inProgress"], "2026-01-01-inprog", msg=f"inProgress field = {out}"
        )
        self.assertEqual(
            out["batch"]["name"], "2026-01-01-inprog", msg=f"auto-selected batch = {out}"
        )

    def test_consistency_field_carried_through(self):
        repo = self._setup_repo("consistency-carry")
        batch = repo / ".claude" / "cfq" / "impl" / "2026-01-01-solo"
        batch.mkdir(parents=True)
        (batch / "01-a.md").touch()
        (batch / "02-b.md").touch()
        (batch / "report.json").write_text(json.dumps({
            "repo": "x", "batch": "2026-01-01-solo", "started": "t",
            "phases": [{"phase": "99-gone", "status": "green", "commit": "abc"}],
        }))
        out = self.json_out(self._run_pf(str(repo)))
        self.assertEqual(
            out["batch"]["consistency"], "divergent",
            msg=f"a green ledger entry with no done/ file should carry through as divergent: {out}",
        )

    def test_failed_attempt(self):
        repo8 = self._setup_repo("failed-attempt")
        batch = repo8 / ".claude" / "cfq" / "impl" / "2026-01-01-solo"
        batch.mkdir(parents=True)
        (batch / "01-a.md").write_text("# T\n\n## Size\n\nM\n")
        out = self.json_out(self._run_pf(str(repo8)))
        self.assertFalse(out["nextPhase"]["failedAttempt"]["found"], msg=f"no red entry yet: {out}")

        write_status(batch)
        pf = batch / "_phase.json"
        pf.write_text(
            '{"phase":"01-a","status":"red","finished":"2026-01-01T00:00:00+00:00","summary":"boom",'
            '"deviations":[],"errors":["x"],"verification":"x","commit":""}'
        )
        self.run_clean(
            "python3", str(self.scripts_copy / "cfq_phase.py"), "record", str(batch), str(pf),
            "--no-telemetry", env={"HOME": str(self.home)},
        )
        out = self.json_out(self._run_pf(str(repo8)))
        self.assertTrue(out["nextPhase"]["failedAttempt"]["found"], msg=f"red entry not found: {out}")
        self.assertEqual(out["nextPhase"]["failedAttempt"]["note"], "boom", msg=f"failedAttempt note: {out}")

        # no report.json at all anywhere -> {"found": false}, no crash
        fresh_batch = repo8.parent / "fresh-no-report" / "2026-01-01-solo"
        fresh_batch.mkdir(parents=True)
        proc = self.run_clean(
            "python3", str(self.scripts_copy / "cfq_report.py"), "last-failure",
            str(fresh_batch), "01-a", env={"HOME": str(self.home)},
        )
        self.assertFalse(
            json.loads(proc.stdout)["found"],
            msg="last-failure on batch with no report.json should be found=false",
        )

    def test_context_gate_defaults_to_m(self):
        # contextGate defaults to M when ## Size is missing
        repo9 = self._setup_repo("no-size")
        batch = repo9 / ".claude" / "cfq" / "impl" / "2026-01-01-nosize"
        batch.mkdir(parents=True)
        (batch / "01-a.md").write_text("# T\n")
        out = self.json_out(self._run_pf(str(repo9)))
        self.assertEqual(out["nextPhase"]["size"], "M", msg=f"missing ## Size should default to M: {out}")
        self.assertNotIn("size", out["contextGate"], msg=f"contextGate carries no size: {out}")
        direct_gate = self.run_clean(
            "python3", str(self.scripts_copy / "ctx_usage.py"), "gate", "--repo", str(repo9),
            env={"HOME": str(self.home)},
        ).stdout
        # The original Bash test only ever looked for START/HANDOFF here, silently missing WARN
        # (the verdict ctx_usage.py returns when no statusline payload/transcript is reachable
        # under an isolated $HOME, as in this sandbox) -- broadened to all three verdicts so the
        # comparison is meaningful regardless of whether a live payload is resolvable.
        direct_verdict = next(
            (tok for tok in direct_gate.split() if tok in ("START", "HANDOFF", "WARN")), None
        )
        self.assertEqual(
            out["contextGate"]["verdict"], direct_verdict,
            msg="contextGate.verdict != ctx_usage.py gate's own verdict",
        )

    def test_context_gate_reads_the_repository_stop_threshold(self):
        # The preflight passes its repository to ctx_usage.py, so a stopUsed set for that
        # repository counts even though the global value stays at the default.
        repo = self._setup_repo("repo-stop-used")
        batch = repo / ".claude" / "cfq" / "impl" / "2026-01-01-limit"
        batch.mkdir(parents=True)
        (batch / "01-a.md").write_text("# T\n\n## Size\n\nM\n")
        self.run_cfq("settings", "set", "--repo", str(repo), "stopUsed", "1", check=True)
        out = self.json_out(self._run_pf(str(repo), env={"CFQ_CTX_TEST_USED": "5"}))
        self.assertEqual(out["contextGate"]["limit"], 1, msg=f"repo stopUsed ignored: {out}")
        self.assertEqual(out["contextGate"]["verdict"], "HANDOFF", msg=f"{out}")

    def test_deterministic_and_read_only(self):
        repo8 = self._setup_repo("failed-attempt-2")
        batch = repo8 / ".claude" / "cfq" / "impl" / "2026-01-01-solo"
        batch.mkdir(parents=True)
        (batch / "01-a.md").write_text("# T\n\n## Size\n\nM\n")

        out1 = self._run_pf(str(repo8)).stdout
        out2 = self._run_pf(str(repo8)).stdout
        self.assertEqual(out1, out2, msg="two runs on the same fixture produced different output")

        marker = self._repos_dir / "marker"
        marker.touch()
        time.sleep(1)
        self._run_pf(str(repo8))
        changed = self.run_clean("find", str(repo8), "-newer", str(marker)).stdout
        self.assertEqual(changed, "", msg=f"run modified files under the fixture repo: {changed}")

    # ---- selection.queueText (batch 035 phase 03) --------------------------------------------

    def test_audit_held_batch_shows_planning_and_is_not_selectable(self):
        repo = self._setup_repo("queue-audit")
        qdir = repo / ".claude" / "cfq" / "impl"
        (qdir / "040-2026-09-22-ready-one").mkdir(parents=True)
        (qdir / "040-2026-09-22-ready-one" / "01-a.md").touch()
        (qdir / "041-2026-09-23-audited").mkdir(parents=True)
        (qdir / "041-2026-09-23-audited" / "01-b.md").touch()
        (qdir / "041-2026-09-23-audited" / ".audit").touch()

        out = self.json_out(self._run_pf(str(repo)))
        self.assertEqual(out["status"], "OK", msg=f"status = {out}")
        selection = out["selection"]
        self.assertEqual(selection["planning"], ["041-2026-09-23-audited"], msg=f"planning = {out}")
        self.assertNotIn(
            "041-2026-09-23-audited", [b["name"] for b in selection["selectable"]],
            msg=f"audit-held batch is selectable: {selection}",
        )
        self.assertEqual(out["batch"]["name"], "040-2026-09-22-ready-one", msg=f"batch = {out}")
        self.assertIn(
            "planning", selection["queueText"].splitlines()[-1],
            msg=f"queueText = {selection['queueText']!r}",
        )
        self.assertNotIn("awaiting review", selection["queueText"])
        self.assertNotIn("review", selection, msg=f"selection keys = {sorted(selection)}")

    def test_queue_text_three_open_batches(self):
        repo = self._setup_repo("queue-three")
        qdir = repo / ".claude" / "cfq" / "impl"
        (qdir / "035-2026-09-22-ifq-batch-gate").mkdir(parents=True)
        (qdir / "035-2026-09-22-ifq-batch-gate" / "01-a.md").touch()
        (qdir / "036-2026-09-22-render-cleanup").mkdir(parents=True)
        (qdir / "036-2026-09-22-render-cleanup" / "01-b.md").touch()
        (qdir / "036-2026-09-22-render-cleanup" / ".dependsOn").write_text(
            "035-2026-09-22-ifq-batch-gate\n"
        )
        (qdir / "037-2026-09-23-cleanup-pass").mkdir(parents=True)
        (qdir / "037-2026-09-23-cleanup-pass" / "01-c.md").touch()
        (qdir / "037-2026-09-23-cleanup-pass" / ".planning").touch()

        out = self.json_out(self._run_pf(str(repo)))
        self.assertEqual(out["status"], "OK", msg=f"status = {out}")
        self.assertEqual(
            out["batch"]["name"], "035-2026-09-22-ifq-batch-gate", msg=f"chosen batch = {out}"
        )

        rows = [
            ["035", "2026-09-22", "ifq-batch-gate", "ready · selected"],
            ["036", "2026-09-22", "render-cleanup",
             "blocked → waits on 035-2026-09-22-ifq-batch-gate"],
            ["037", "2026-09-23", "cleanup-pass", "planning"],
        ]
        expected = "QUEUE · 3 open\n" + "\n".join(
            text.table(rows, headers=["#", "Date", "Topic", "Status"])
        )
        self.assertEqual(
            out["selection"]["queueText"], expected,
            msg=f"queueText = {out['selection']['queueText']!r}",
        )

    def test_queue_text_unknown_dependency_shown_in_same_cell(self):
        repo = self._setup_repo("queue-unknown-dep")
        qdir = repo / ".claude" / "cfq" / "impl"
        (qdir / "2026-01-01-alpha").mkdir(parents=True)
        (qdir / "2026-01-01-alpha" / "01-a.md").touch()
        (qdir / "2026-01-02-blocked").mkdir(parents=True)
        (qdir / "2026-01-02-blocked" / "01-b.md").touch()
        (qdir / "2026-01-02-blocked" / ".dependsOn").write_text(
            "2026-01-01-alpha\ndoes-not-exist\n"
        )

        out = self.json_out(self._run_pf(str(repo)))
        self.assertEqual(out["status"], "OK", msg=f"status = {out}")
        self.assertEqual(
            [b["name"] for b in out["selection"]["blocked"]], ["2026-01-02-blocked"],
            msg=f"blocked list = {out}",
        )
        qtext = out["selection"]["queueText"]
        lines = qtext.splitlines()
        self.assertEqual(lines[0], "QUEUE · 2 open", msg=f"header = {lines[0]!r}; row count changed")
        blocked_line = next(l for l in lines if "2026-01-02-blocked" in l)
        self.assertIn(
            "blocked → waits on 2026-01-01-alpha, does-not-exist ⚠️ unknown: does-not-exist",
            blocked_line, msg=f"blocked line = {blocked_line!r}",
        )

    def test_queue_text_high_priority_prefixed_and_sorted_first(self):
        repo = self._setup_repo("queue-high-priority")
        qdir = repo / ".claude" / "cfq" / "impl"
        (qdir / "2026-01-01-alpha").mkdir(parents=True)
        (qdir / "2026-01-01-alpha" / "01-a.md").touch()
        (qdir / "2026-01-02-beta").mkdir(parents=True)
        (qdir / "2026-01-02-beta" / "01-b.md").touch()
        (qdir / "2026-01-02-beta" / ".priority").write_text("high\n")

        out = self.json_out(self._run_pf(str(repo)))
        self.assertEqual(out["status"], "OK", msg=f"status = {out}")
        self.assertEqual(out["batch"]["name"], "2026-01-02-beta", msg=f"chosen = {out}")
        lines = out["selection"]["queueText"].splitlines()
        data_lines = lines[2:]
        self.assertIn(
            "2026-01-02-beta", data_lines[0], msg=f"flagged batch not sorted first: {data_lines}"
        )
        self.assertIn(
            "high · ready · selected", data_lines[0], msg=f"flagged status wrong: {data_lines[0]!r}"
        )

    def test_queue_text_in_progress_not_marked_selected(self):
        repo = self._setup_repo("queue-inprogress")
        qdir = repo / ".claude" / "cfq" / "impl"
        (qdir / "2026-02-01-inprog" / "done").mkdir(parents=True)
        (qdir / "2026-02-01-inprog" / "done" / "00-x.md").touch()
        (qdir / "2026-02-01-inprog" / "01-y.md").touch()
        (qdir / "2026-02-02-other").mkdir(parents=True)
        (qdir / "2026-02-02-other" / "01-z.md").touch()

        out = self.json_out(self._run_pf(str(repo)))
        self.assertEqual(out["status"], "OK", msg=f"status = {out}")
        self.assertEqual(
            out["selection"]["inProgress"], "2026-02-01-inprog", msg=f"inProgress = {out}"
        )
        self.assertEqual(out["batch"]["name"], "2026-02-01-inprog", msg=f"chosen = {out}")
        lines = out["selection"]["queueText"].splitlines()
        self.assertEqual(lines[0], "QUEUE · 2 open", msg=f"header = {lines[0]!r}")
        inprog_line = next(l for l in lines if "2026-02-01-inprog" in l)
        self.assertIn("in progress", inprog_line, msg=f"in-progress row wrong: {inprog_line!r}")
        self.assertNotIn(
            "selected", inprog_line, msg=f"in-progress row wrongly marked selected: {inprog_line!r}"
        )

    def test_queue_text_present_on_no_batch_and_blocked(self):
        empty_repo = self._setup_repo("queue-empty")
        out = self.json_out(self._run_pf(str(empty_repo)))
        self.assertEqual(out["status"], "NO_BATCH", msg=f"status = {out}")
        self.assertIn("queueText", out["selection"], msg=f"queueText key missing: {out}")
        self.assertIsNone(
            out["selection"]["queueText"], msg=f"empty queue queueText should be null: {out}"
        )

        blocked_repo = self._setup_repo("queue-blocked-only")
        qdir = blocked_repo / ".claude" / "cfq" / "impl"
        # a 0/0 directory (no .md files) is never a candidate itself, but its mere existence
        # still blocks a real dependent -- see test_zero_zero_batch_alone_is_no_batch.
        (qdir / "2026-01-01-a").mkdir(parents=True)
        (qdir / "2026-01-02-blocked").mkdir(parents=True)
        (qdir / "2026-01-02-blocked" / "01-b.md").touch()
        (qdir / "2026-01-02-blocked" / ".dependsOn").write_text("2026-01-01-a\n")

        out = self.json_out(self._run_pf(str(blocked_repo)))
        self.assertEqual(out["status"], "BLOCKED", msg=f"status = {out}")
        self.assertIn("queueText", out["selection"], msg=f"queueText key missing: {out}")
        qtext = out["selection"]["queueText"]
        self.assertIsNotNone(qtext, msg=f"BLOCKED queueText should be non-empty: {out}")
        self.assertTrue(qtext.startswith("QUEUE · 1 open"), msg=f"queueText = {qtext!r}")

    # ---- statusLines (batch 035 phase 08) -----------------------------------------------------

    def test_status_lines_shape(self):
        repo = self._setup_repo("statuslines-shape")
        batch = repo / ".claude" / "cfq" / "impl" / "2026-01-01-solo"
        batch.mkdir(parents=True)
        (batch / "01-a.md").write_text("# T\n\n## Size\n\nS\n")

        out = self.json_out(self._run_pf(str(repo)))
        self.assertEqual(out["status"], "OK", msg=f"status = {out}")
        self.assert_status_lines_shape(out["statusLines"])
        labels = [e["label"] for e in out["statusLines"]]
        self.assertEqual(
            labels, ["Model Gate", "Plugin Boundaries", "Lint"], msg=f"labels = {labels}"
        )

        # empty_result path (NO_BATCH) still carries the first two, generically shaped
        empty_repo = self._setup_repo("statuslines-shape-empty")
        out = self.json_out(self._run_pf(str(empty_repo)))
        self.assertEqual(out["status"], "NO_BATCH", msg=f"status = {out}")
        self.assert_status_lines_shape(out["statusLines"])
        self.assertEqual(
            [e["label"] for e in out["statusLines"]], ["Model Gate", "Plugin Boundaries"],
            msg=f"labels = {out['statusLines']}",
        )

    def test_model_gate_and_plugin_boundaries_lines(self):
        repo = self._setup_repo("model-gate-lines")
        batch = repo / ".claude" / "cfq" / "impl" / "2026-01-01-solo"
        batch.mkdir(parents=True)
        (batch / "01-a.md").touch()

        out = self.json_out(self._run_pf(str(repo)))
        gate = next(e for e in out["statusLines"] if e["label"] == "Model Gate")
        self.assertEqual(gate["icon"], "done", msg=f"gate = {gate}")
        # orchestratorMode defaults to true (test_orchestrator_policy_present_and_true_by_default)
        # -> the applicable list is orchestratorModels, not implModels.
        self.assertEqual(gate["detail"], "checked against orchestratorModels", msg=f"gate = {gate}")
        boundaries = next(e for e in out["statusLines"] if e["label"] == "Plugin Boundaries")
        # implBlockedPlugins defaults to the empty list -> nothing is blocked.
        self.assertEqual(boundaries["icon"], "skip", msg=f"boundaries = {boundaries}")
        self.assertEqual(boundaries["detail"], "none blocked", msg=f"boundaries = {boundaries}")

        out = self.json_out(self._run_pf(str(repo), env={"CFQ_ALLOW_ANY_MODEL": "1"}))
        gate = next(e for e in out["statusLines"] if e["label"] == "Model Gate")
        self.assertEqual(gate["icon"], "skip", msg=f"gate = {gate}")
        self.assertEqual(gate["detail"], "skipped · allowAnyModel", msg=f"gate = {gate}")

    def _plan_style_repo(self, name, lean):
        repo = self._setup_repo(name)
        batch = self._phase_batch(repo, "2026-01-01-solo", ["01-a"])
        if lean:
            (batch / ".planStyle").write_text("lean\n")
        return repo

    def test_plan_style_lean_batch_is_runnable_in_orchestrator_mode(self):
        repo = self._plan_style_repo("plan-style-lean", lean=True)
        out = self.json_out(self._run_pf(str(repo)))
        self.assertEqual(out["status"], "OK", msg=f"status = {out}")
        self.assertEqual(out["planStyle"], {"style": "lean", "runnable": True}, msg=f"out = {out}")
        self.assertEqual(
            out["policy"]["leanOrchestratorModels"], ["opus", "fable"], msg=f"policy = {out['policy']}"
        )
        gate = self._gate(out)
        self.assertEqual(gate["detail"], "checked against leanOrchestratorModels", msg=f"gate = {gate}")
        self.assertNotIn("Plan Style", [e["label"] for e in out["statusLines"]])

    def test_plan_style_lean_batch_without_orchestrator_mode_is_not_runnable(self):
        repo = self._plan_style_repo("plan-style-lean-off", lean=True)
        out = self.json_out(self._run_pf(str(repo), env={"CFQ_ORCHESTRATOR_MODE": "0"}))
        self.assertEqual(out["planStyle"], {"style": "lean", "runnable": False}, msg=f"out = {out}")
        entry = next(e for e in out["statusLines"] if e["label"] == "Plan Style")
        self.assertEqual(entry["icon"], "fail", msg=f"entry = {entry}")
        self.assertIn("orchestratorMode", entry["detail"], msg=f"entry = {entry}")
        self.assert_status_lines_shape(out["statusLines"])

    def test_plan_style_detailed_batch_keeps_the_orchestrator_models_gate(self):
        repo = self._plan_style_repo("plan-style-detailed", lean=False)
        out = self.json_out(self._run_pf(str(repo)))
        self.assertEqual(
            out["planStyle"], {"style": "detailed", "runnable": True}, msg=f"out = {out}"
        )
        self.assertEqual(
            self._gate(out)["detail"], "checked against orchestratorModels", msg=f"out = {out}"
        )
        self.assertNotIn("Plan Style", [e["label"] for e in out["statusLines"]])

    def test_plan_style_is_null_without_a_resolved_batch(self):
        repo = self._setup_repo("plan-style-none")
        out = self.json_out(self._run_pf(str(repo)))
        self.assertEqual(out["status"], "NO_BATCH", msg=f"out = {out}")
        self.assertIsNone(out["planStyle"], msg=f"out = {out}")

    def _effort_batch_repo(self, name):
        repo = self._setup_repo(name)
        batch = repo / ".claude" / "cfq" / "impl" / "2026-01-01-solo"
        batch.mkdir(parents=True)
        (batch / "01-a.md").touch()
        return repo

    def _gate(self, out):
        return next(e for e in out["statusLines"] if e["label"] == "Model Gate")

    def test_effort_too_low(self):
        repo = self._effort_batch_repo("effort-low")
        out = self.json_out(self._run_pf(str(repo), env={"CLAUDE_EFFORT": "medium"}))
        warning = (
            "⚠️ effort medium is below implSessionEffort high — raise it with /effort high"
        )
        gate = self._gate(out)
        self.assertEqual(gate["sub"], [warning], msg=f"gate = {gate}")
        self.assertEqual(len(gate["text"].splitlines()), 2, msg=f"gate = {gate}")
        self.assertEqual(
            out["effort"], {"current": "medium", "required": "high", "ok": False}
        )
        self.assert_status_lines_shape(out["statusLines"])

    def test_effort_enough(self):
        repo = self._effort_batch_repo("effort-ok")
        out = self.json_out(self._run_pf(str(repo), env={"CLAUDE_EFFORT": "high"}))
        self.assertEqual(self._gate(out)["sub"], [])
        self.assertEqual(out["effort"], {"current": "high", "required": "high", "ok": True})
        self.assert_status_lines_shape(out["statusLines"])

    def test_effort_unknown(self):
        repo = self._effort_batch_repo("effort-unknown")
        out = self.json_out(self._run_pf(str(repo)))
        self.assertEqual(self._gate(out)["sub"], [])
        self.assertEqual(out["effort"], {"current": None, "required": "high", "ok": True})
        self.assert_status_lines_shape(out["statusLines"])

    def test_effort_check_off_per_repo(self):
        repo = self._effort_batch_repo("effort-off")
        self.run_cfq("settings", "set", "--repo", str(repo), "implSessionEffort", "off",
                     home=self.home, check=True)
        out = self.json_out(self._run_pf(str(repo), env={"CLAUDE_EFFORT": "low"}))
        self.assertEqual(self._gate(out)["sub"], [])
        self.assertEqual(out["effort"]["required"], "off")
        self.assertTrue(out["effort"]["ok"])
        self.assert_status_lines_shape(out["statusLines"])

    def test_effort_lower_minimum_by_env(self):
        repo = self._effort_batch_repo("effort-env")
        out = self.json_out(self._run_pf(
            str(repo), env={"CFQ_IMPL_SESSION_EFFORT": "medium", "CLAUDE_EFFORT": "medium"},
        ))
        self.assertEqual(self._gate(out)["sub"], [])
        self.assert_status_lines_shape(out["statusLines"])

    def test_effort_warning_with_allow_any_model(self):
        repo = self._effort_batch_repo("effort-any")
        out = self.json_out(self._run_pf(
            str(repo), env={"CFQ_ALLOW_ANY_MODEL": "1", "CLAUDE_EFFORT": "medium"},
        ))
        gate = self._gate(out)
        self.assertEqual((gate["icon"], gate["detail"]), ("skip", "skipped · allowAnyModel"))
        self.assertEqual(len(gate["sub"]), 1, msg=f"gate = {gate}")
        self.assert_status_lines_shape(out["statusLines"])

    def test_effort_on_empty_result_shape(self):
        repo = self._setup_repo("effort-empty")
        out = self.json_out(self._run_pf(str(repo), env={"CLAUDE_EFFORT": "low"}))
        self.assertEqual(out["status"], "NO_BATCH")
        self.assertFalse(out["effort"]["ok"], msg=f"out = {out}")
        self.assertEqual(len(self._gate(out)["sub"]), 1)

    # ---- startGate / --intent (batch 039 phase 01) ---------------------------------------------

    def test_no_intent_start_gate_always_fires(self):
        repo = self._setup_repo("intent-default")
        batch = repo / ".claude" / "cfq" / "impl" / "2026-01-01-solo"
        batch.mkdir(parents=True)
        (batch / "01-a.md").write_text("# T\n\n## Size\n\nS\n")

        out = self.json_out(self._run_pf(str(repo)))
        self.assertEqual(out["status"], "OK", msg=f"status = {out}")
        self.assertEqual(
            out["startGate"], {"fire": True, "reason": "default", "offerSkip": False}, msg=f"startGate = {out}"
        )
        self.assertNotIn(
            "Start Gate", [e["label"] for e in out["statusLines"]],
            msg=f"Start Gate line should not print when fire is true: {out['statusLines']}",
        )

    def test_intent_resume_with_one_in_progress_skips_gate(self):
        repo = self._setup_repo("intent-resume-inprogress")
        qdir = repo / ".claude" / "cfq" / "impl"
        (qdir / "2026-01-01-inprog" / "done").mkdir(parents=True)
        (qdir / "2026-01-01-inprog" / "done" / "00-x.md").touch()
        (qdir / "2026-01-01-inprog" / "01-a.md").touch()

        out = self.json_out(self._run_pf(str(repo), "--intent", "resume"))
        self.assertEqual(out["status"], "OK", msg=f"status = {out}")
        self.assertEqual(
            out["startGate"], {"fire": False, "reason": "resume", "offerSkip": False}, msg=f"startGate = {out}"
        )
        entry = next(e for e in out["statusLines"] if e["label"] == "Start Gate")
        self.assertEqual(
            entry["detail"], "skipped · resume · 2026-01-01-inprog", msg=f"entry = {entry}"
        )

    def test_intent_start_with_no_in_progress_picks_ordered_first(self):
        repo = self._setup_repo("intent-start-ordered")
        qdir = repo / ".claude" / "cfq" / "impl"
        (qdir / "2026-01-01-alpha").mkdir(parents=True)
        (qdir / "2026-01-01-alpha" / "01-a.md").touch()
        (qdir / "2026-01-02-beta").mkdir(parents=True)
        (qdir / "2026-01-02-beta" / "01-b.md").touch()

        out = self.json_out(self._run_pf(str(repo), "--intent", "start"))
        self.assertEqual(out["status"], "OK", msg=f"status = {out}")
        self.assertEqual(out["batch"]["name"], "2026-01-01-alpha", msg=f"batch = {out}")
        self.assertEqual(
            out["startGate"], {"fire": False, "reason": "start", "offerSkip": False}, msg=f"startGate = {out}"
        )
        entry = next(e for e in out["statusLines"] if e["label"] == "Start Gate")
        self.assertEqual(
            entry["detail"], "skipped · start · 2026-01-01-alpha", msg=f"entry = {entry}"
        )

    def test_intent_resume_with_nothing_in_progress_falls_back_to_default(self):
        repo = self._setup_repo("intent-resume-nothing")
        batch = repo / ".claude" / "cfq" / "impl" / "2026-01-01-solo"
        batch.mkdir(parents=True)
        (batch / "01-a.md").touch()

        out = self.json_out(self._run_pf(str(repo), "--intent", "resume"))
        self.assertEqual(out["status"], "OK", msg=f"status = {out}")
        self.assertEqual(
            out["startGate"], {"fire": True, "reason": "resume-nothing-in-progress", "offerSkip": False},
            msg=f"startGate = {out}",
        )
        self.assertNotIn(
            "Start Gate", [e["label"] for e in out["statusLines"]],
            msg=f"Start Gate line should not print when fire is true: {out['statusLines']}",
        )

    def test_intent_start_with_select_resolves_that_batch(self):
        repo = self._setup_repo("intent-start-select")
        qdir = repo / ".claude" / "cfq" / "impl"
        (qdir / "2026-01-01-alpha").mkdir(parents=True)
        (qdir / "2026-01-01-alpha" / "01-a.md").touch()
        (qdir / "2026-01-02-beta").mkdir(parents=True)
        (qdir / "2026-01-02-beta" / "01-b.md").touch()

        out = self.json_out(
            self._run_pf(str(repo), "--intent", "start", "--select", "2026-01-02-beta")
        )
        self.assertEqual(out["status"], "OK", msg=f"status = {out}")
        self.assertEqual(out["batch"]["name"], "2026-01-02-beta", msg=f"batch = {out}")
        self.assertEqual(
            out["startGate"], {"fire": False, "reason": "start", "offerSkip": False}, msg=f"startGate = {out}"
        )

    def test_intent_resume_with_select_is_invalid_args(self):
        repo = self._setup_repo("intent-resume-select-invalid")
        qdir = repo / ".claude" / "cfq" / "impl"
        (qdir / "2026-01-01-alpha").mkdir(parents=True)
        (qdir / "2026-01-01-alpha" / "01-a.md").touch()

        out = self.json_out(
            self._run_pf(str(repo), "--intent", "resume", "--select", "2026-01-01-alpha")
        )
        self.assertEqual(out["status"], "INVALID_ARGS", msg=f"out = {out}")

    def test_intent_start_with_two_in_progress_still_stops(self):
        repo = self._setup_repo("intent-start-multi-inprogress")
        qdir = repo / ".claude" / "cfq" / "impl"
        (qdir / "2026-01-01-a" / "done").mkdir(parents=True)
        (qdir / "2026-01-02-b" / "done").mkdir(parents=True)
        (qdir / "2026-01-01-a" / "01-x.md").touch()
        (qdir / "2026-01-01-a" / "done" / "00-y.md").touch()
        (qdir / "2026-01-02-b" / "01-x.md").touch()
        (qdir / "2026-01-02-b" / "done" / "00-y.md").touch()

        out = self.json_out(self._run_pf(str(repo), "--intent", "start"))
        self.assertEqual(out["status"], "MULTIPLE_IN_PROGRESS", msg=f"out = {out}")
        self.assertIsNone(out["startGate"], msg=f"startGate should be null: {out}")

    def test_early_return_statuses_carry_null_start_gate(self):
        # NO_BATCH
        empty_repo = self._setup_repo("startgate-no-batch")
        out = self.json_out(self._run_pf(str(empty_repo)))
        self.assertEqual(out["status"], "NO_BATCH", msg=f"out = {out}")
        self.assertIsNone(out["startGate"], msg=f"startGate should be null: {out}")

        # BLOCKED
        blocked_repo = self._setup_repo("startgate-blocked")
        qdir = blocked_repo / ".claude" / "cfq" / "impl"
        (qdir / "2026-01-01-a").mkdir(parents=True)
        (qdir / "2026-01-02-blocked").mkdir(parents=True)
        (qdir / "2026-01-02-blocked" / "01-b.md").touch()
        (qdir / "2026-01-02-blocked" / ".dependsOn").write_text("2026-01-01-a\n")
        out = self.json_out(self._run_pf(str(blocked_repo)))
        self.assertEqual(out["status"], "BLOCKED", msg=f"out = {out}")
        self.assertIsNone(out["startGate"], msg=f"startGate should be null: {out}")

        # SELECT_UNAVAILABLE
        select_repo = self._setup_repo("startgate-select-unavailable")
        qdir2 = select_repo / ".claude" / "cfq" / "impl"
        (qdir2 / "2026-01-01-alpha").mkdir(parents=True)
        (qdir2 / "2026-01-01-alpha" / "01-a.md").touch()
        out = self.json_out(self._run_pf(str(select_repo), "--select", "does-not-exist"))
        self.assertEqual(out["status"], "SELECT_UNAVAILABLE", msg=f"out = {out}")
        self.assertIsNone(out["startGate"], msg=f"startGate should be null: {out}")

    def test_queue_text_legacy_unnumbered_batch(self):
        repo = self._setup_repo("queue-legacy")
        qdir = repo / ".claude" / "cfq" / "impl"
        (qdir / "2026-01-01-legacy-slug").mkdir(parents=True)
        (qdir / "2026-01-01-legacy-slug" / "01-a.md").touch()

        out = self.json_out(self._run_pf(str(repo)))
        self.assertEqual(out["status"], "OK", msg=f"status = {out}")
        qtext = out["selection"]["queueText"]
        self.assertNotIn("None", qtext, msg=f"queueText contains a raw None: {qtext!r}")

        expected_row = text.table(
            [["2026-01-01-legacy-slug", "", "2026-01-01-legacy-slug", "ready · selected"]],
            headers=["#", "Date", "Topic", "Status"],
        )[-1]
        self.assertIn(expected_row, qtext, msg=f"legacy row = {qtext!r}")

    # ---- lint gate (batch 044 phase 06) --------------------------------------------------------

    def _clean_phase_body(self, target):
        return f"""# Phase A
## Summary
Does a thing in plain words.
## Size
M
## Context
x
## Affected Files
- `{target}` (ändern)
## Changes
1. x
## Verification
`bash tests/foo.sh` must exit 0
""" + "\n## Out of Scope\n\n- Nothing else.\n"

    OVERVIEW_CONTEXT = (
        "# Batch Context\n\n## Goal\nDoes a thing.\n"
        "## Background\nA reason.\n\n## Approach\nA way.\n\n- 01 — x\n"
    )

    def test_lint_clean_batch_routine(self):
        repo = self._setup_repo("lint-clean")
        target = self._repos_dir / "lint-clean-target"
        target.touch()
        batch = repo / ".claude" / "cfq" / "impl" / "2026-01-01-solo"
        batch.mkdir(parents=True)
        (batch / "01-a.md").write_text(self._clean_phase_body(target))
        (batch / ".batch-context.md").write_text(self.OVERVIEW_CONTEXT)

        out = self.json_out(self._run_pf(str(repo)))
        self.assertEqual(out["status"], "OK", msg=f"status = {out}")
        self.assertEqual(
            out["lint"], {"clean": True, "findings": [], "warnings": []}, msg=f"lint = {out['lint']}"
        )
        entry = next(e for e in out["statusLines"] if e["label"] == "Lint")
        self.assertEqual(entry["icon"], "done", msg=f"entry = {entry}")

    def test_lint_dirty_batch_reports_findings_without_blocking_status(self):
        repo = self._setup_repo("lint-dirty")
        target = self._repos_dir / "lint-dirty-target"
        target.touch()
        batch = repo / ".claude" / "cfq" / "impl" / "2026-01-01-solo"
        batch.mkdir(parents=True)
        (batch / "01-a.md").write_text(f"""# Phase A
## Size
M
## Context
x
## Affected Files
- `{target}` (ändern)
## Changes
1. x
""")
        (batch / ".batch-context.md").write_text(self.OVERVIEW_CONTEXT)

        out = self.json_out(self._run_pf(str(repo)))
        self.assertEqual(
            out["status"], "OK", msg=f"lint findings must never change the preflight status: {out}"
        )
        self.assertFalse(out["lint"]["clean"], msg=f"lint = {out['lint']}")
        self.assertEqual(
            out["lint"]["findings"], ["01-a.md: sections: missing Verification heading"],
            msg=f"lint findings = {out['lint']}",
        )
        entry = next(e for e in out["statusLines"] if e["label"] == "Lint")
        self.assertEqual(entry["icon"], "fail", msg=f"entry = {entry}")
        self.assertEqual(entry["sub"], out["lint"]["findings"], msg=f"entry = {entry}")

    def test_lint_warn_only_never_reported_as_a_finding(self):
        repo = self._setup_repo("lint-warn-only")
        target = self._repos_dir / "lint-warn-target"
        target.touch()
        batch = repo / ".claude" / "cfq" / "impl" / "2026-01-01-solo"
        batch.mkdir(parents=True)
        (batch / "01-a.md").write_text(self._clean_phase_body(target))
        (batch / ".batch-context.md").write_text(self.OVERVIEW_CONTEXT)
        (batch / ".dependsOn").write_text("does-not-exist\n")

        out = self.json_out(self._run_pf(str(repo)))
        self.assertEqual(out["status"], "OK", msg=f"unknown depends should not block: {out}")
        self.assertTrue(out["lint"]["clean"], msg=f"lint = {out['lint']}")
        self.assertEqual(out["lint"]["findings"], [], msg=f"lint = {out['lint']}")
        self.assertEqual(len(out["lint"]["warnings"]), 1, msg=f"lint = {out['lint']}")
        self.assertIn(
            "depends: does-not-exist does not exist", out["lint"]["warnings"][0],
            msg=f"lint = {out['lint']}",
        )
        entry = next(e for e in out["statusLines"] if e["label"] == "Lint")
        self.assertEqual(entry["icon"], "warn", msg=f"entry = {entry}")
        self.assertEqual(entry["detail"], "clean · 1 warning", msg=f"entry = {entry}")
        self.assertEqual(
            entry["sub"], [out["lint"]["warnings"][0].removeprefix("warn: ")], msg=f"entry = {entry}"
        )
        self.assertTrue(out["lint"]["warnings"][0].startswith("warn: "), msg=f"lint = {out['lint']}")

    def test_lint_two_warnings_listed_in_order(self):
        repo = self._setup_repo("lint-two-warns")
        target = self._repos_dir / "lint-two-warns-target"
        target.touch()
        batch = repo / ".claude" / "cfq" / "impl" / "2026-01-01-solo"
        batch.mkdir(parents=True)
        (batch / "01-a.md").write_text(self._clean_phase_body(target))
        (batch / ".batch-context.md").write_text(self.OVERVIEW_CONTEXT)
        (batch / ".dependsOn").write_text("does-not-exist\nalso-missing\n")

        out = self.json_out(self._run_pf(str(repo)))
        self.assertTrue(out["lint"]["clean"], msg=f"lint = {out['lint']}")
        self.assertEqual(len(out["lint"]["warnings"]), 2, msg=f"lint = {out['lint']}")
        entry = next(e for e in out["statusLines"] if e["label"] == "Lint")
        self.assertEqual(entry["icon"], "warn", msg=f"entry = {entry}")
        self.assertEqual(entry["detail"], "clean · 2 warnings", msg=f"entry = {entry}")
        self.assertEqual(
            entry["sub"], [w.removeprefix("warn: ") for w in out["lint"]["warnings"]],
            msg=f"entry = {entry}",
        )

    def test_lint_finding_and_warning_stays_fail(self):
        repo = self._setup_repo("lint-find-warn")
        target = self._repos_dir / "lint-find-warn-target"
        target.touch()
        batch = repo / ".claude" / "cfq" / "impl" / "2026-01-01-solo"
        batch.mkdir(parents=True)
        (batch / "01-a.md").write_text(f"""# Phase A
## Summary
Does a thing in plain words.
## Size
M
## Context
x
## Affected Files
- `{target}` (ändern)
## Changes
1. x
## Out of Scope

- Nothing else.
""")
        (batch / ".batch-context.md").write_text(self.OVERVIEW_CONTEXT)
        (batch / ".dependsOn").write_text("does-not-exist\n")

        out = self.json_out(self._run_pf(str(repo)))
        self.assertFalse(out["lint"]["clean"], msg=f"lint = {out['lint']}")
        self.assertEqual(len(out["lint"]["warnings"]), 1, msg=f"lint = {out['lint']}")
        entry = next(e for e in out["statusLines"] if e["label"] == "Lint")
        self.assertEqual(entry["icon"], "fail", msg=f"entry = {entry}")
        self.assertEqual(entry["detail"], "1 findings", msg=f"entry = {entry}")
        self.assertEqual(entry["sub"], out["lint"]["findings"], msg=f"entry = {entry}")

    def test_lint_absent_when_no_batch_resolved(self):
        # NO_BATCH
        empty_repo = self._setup_repo("lint-no-batch")
        out = self.json_out(self._run_pf(str(empty_repo)))
        self.assertEqual(out["status"], "NO_BATCH", msg=f"out = {out}")
        self.assertNotIn("lint", out, msg=f"NO_BATCH result should carry no lint key: {out}")

        # BLOCKED
        blocked_repo = self._setup_repo("lint-blocked")
        qdir = blocked_repo / ".claude" / "cfq" / "impl"
        (qdir / "2026-01-01-a").mkdir(parents=True)
        (qdir / "2026-01-02-blocked").mkdir(parents=True)
        (qdir / "2026-01-02-blocked" / "01-b.md").touch()
        (qdir / "2026-01-02-blocked" / ".dependsOn").write_text("2026-01-01-a\n")
        out = self.json_out(self._run_pf(str(blocked_repo)))
        self.assertEqual(out["status"], "BLOCKED", msg=f"out = {out}")
        self.assertNotIn("lint", out, msg=f"BLOCKED result should carry no lint key: {out}")


if __name__ == "__main__":
    unittest.main()
