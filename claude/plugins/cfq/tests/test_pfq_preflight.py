"""Migrated from test-pfq-preflight.sh (scripts/cfq_pfq_preflight.py, ported from
cfq-pfq-preflight.sh in batch `017` phase 11).

The stub renames `cfq_settings.py` and shadows it by filename — batch `014` phase 02 ported
settings to Python, so the stub is a Python script now too (the dispatcher invokes `.py` files
with `python3`).
"""

import json
import os
import pathlib
import shlex
import shutil
from datetime import date
import time
import unittest

from cfq_testlib import CfqTestCase, PLUGIN_ROOT
from cfq_lib import effort  # noqa: E402


class EffortCheckTest(unittest.TestCase):
    def test_check_table(self):
        cases = [
            ("high", "high", None), ("xhigh", "high", None), ("max", "high", None),
            ("medium", "high", "warn"), ("low", "medium", "warn"), ("MEDIUM", "high", "warn"),
            ("", "high", None), (None, "high", None), ("turbo", "high", None),
            ("low", "off", None),
        ]
        for current, required, want in cases:
            with self.subTest(current=current, required=required):
                got = effort.check(current, required, "planSessionEffort")
                if want is None:
                    self.assertIsNone(got)
                else:
                    self.assertEqual(
                        got,
                        f"⚠️ effort {str(current).lower()} is below planSessionEffort {required}"
                        f" — raise it with /effort {required}",
                    )

    def test_status(self):
        self.assertEqual(
            effort.status("MEDIUM", "high"), {"current": "medium", "required": "high", "ok": False}
        )
        self.assertEqual(
            effort.status(None, "high"), {"current": None, "required": "high", "ok": True}
        )
        self.assertEqual(
            effort.status("turbo", "high"), {"current": None, "required": "high", "ok": True}
        )


class PfqPreflightTest(CfqTestCase):
    auto_status = True

    def setUp(self):
        super().setUp()
        # Copies the whole scripts/ dir so cfq_pfq_preflight.py's own script_dir resolution (and
        # every sibling script it shells out to, e.g. cfq_maintenance.py) resolves inside the
        # copy, then swaps cfq_settings.py for a wrapper that logs every subcommand before
        # delegating to the real module. bin/ is copied alongside scripts/ (same relative layout
        # as the real plugin) because internal sibling calls now route through bin/cfq, which
        # resolves its own NOUN_SCRIPT table relative to itself.
        self.scripts_copy = self._repos_dir / "scripts"
        shutil.copytree(PLUGIN_ROOT / "scripts", self.scripts_copy)
        shutil.copytree(PLUGIN_ROOT / "bin", self._repos_dir / "bin")
        real = self.scripts_copy / "cfq_settings_real.py"
        (self.scripts_copy / "cfq_settings.py").rename(real)
        self.count_log = self._repos_dir / "settings-calls.log"
        self.count_log.write_text("")
        stub = self.scripts_copy / "cfq_settings.py"
        stub.write_text(f"""#!/usr/bin/env python3
import pathlib
import subprocess
import sys

d = pathlib.Path(__file__).resolve().parent
with open({str(self.count_log)!r}, "a") as f:
    f.write((sys.argv[1] if len(sys.argv) > 1 else "") + "\\n")
sys.exit(subprocess.run([sys.executable, str(d / "cfq_settings_real.py"), *sys.argv[1:]]).returncode)
""")
        self.pf = self.scripts_copy / "cfq_pfq_preflight.py"

    def _run_pf(self, *args, env=None):
        run_env = {"HOME": str(self.home)}
        if env:
            run_env.update(env)
        return self.run_clean("python3", str(self.pf), *args, env=run_env)

    def test_fresh_unregistered_repo(self):
        fresh = self._repos_dir / "fresh"
        fresh.mkdir()
        self.run_clean("git", "init", "-q", cwd=fresh)

        out = self.json_out(self._run_pf(str(fresh)))
        self.assertEqual(out["status"], "OK", msg=f"fresh repo status = {out}")
        self.assertFalse(out["repo"]["known"], msg=f"fresh repo should be known=false: {out}")
        self.assertEqual(out["queue"]["openBatches"], [], msg=f"fresh repo openBatches should be []: {out}")

    def _todo_repo(self, name, entries):
        repo = self._git_repo(name)
        todo = repo / ".claude" / "cfq" / "todo"
        todo.mkdir(parents=True)
        for fname, body in entries.items():
            (todo / fname).write_text(body)
        return repo

    def _todo_entry(self, out):
        labels = [e["label"] for e in out["statusLines"]]
        return labels, next((e for e in out["statusLines"] if e["label"] == "Todo"), None)

    def test_todo_line_absent_without_waiting_entries(self):
        repo = self._todo_repo("todo-none", {})
        out = self.json_out(self._run_pf(str(repo)))
        labels, entry = self._todo_entry(out)
        self.assertIsNone(entry, msg=f"no entries must give no Todo line: {labels}")

    def test_todo_line_counts_waiting_and_oldest(self):
        repo = self._todo_repo("todo-count", {
            "2026-01-01-a.md": "# A\n\ncheck: true\n",
            "2026-02-01-b.md": "# B\n\ndue: 2099-01-01\n",
        })
        out = self.json_out(self._run_pf(str(repo), env={"CFQ_TODO_STALE_DAYS": "100000"}))
        labels, entry = self._todo_entry(out)
        age = (date.today() - date(2026, 1, 1)).days
        self.assertEqual(labels.index("Todo"), labels.index("Inbox") + 1, msg=f"labels = {labels}")
        self.assertEqual(entry["icon"], "done", msg=f"Todo entry = {entry}")
        self.assertEqual(entry["detail"], f"1 waiting · oldest {age} days", msg=f"Todo entry = {entry}")
        self.assertEqual(entry["sub"], ["1 snoozed until 2099-01-01"], msg=f"Todo entry = {entry}")

    def test_todo_line_warns_when_stale(self):
        repo = self._todo_repo("todo-stale", {"2026-01-01-a.md": "# A\n\ncheck: true\n"})
        out = self.json_out(self._run_pf(str(repo)))
        _, entry = self._todo_entry(out)
        self.assertEqual(entry["icon"], "warn", msg=f"Todo entry = {entry}")
        self.assertTrue(entry["detail"].endswith("· 1 older than 30 days"), msg=f"Todo entry = {entry}")

    def test_non_git_path(self):
        out = self.json_out(self._run_pf(str(self._repos_dir / "does-not-exist")))
        self.assertEqual(out["status"], "NO_REPO", msg=f"non-git status = {out}")

    def test_known_repo_and_open_batches(self):
        reg = self._repos_dir / "reg"
        reg.mkdir()
        self.run_clean("git", "init", "-q", cwd=reg)
        self.run_clean(
            "python3", str(self.scripts_copy / "cfq_registry.py"), "add", str(reg),
            env={"HOME": str(self.home)},
        )

        qdir = reg / ".claude" / "cfq" / "impl"
        (qdir / "2026-02-01-a").mkdir(parents=True)
        (qdir / "2026-02-01-b").mkdir(parents=True)
        (qdir / "done" / "2026-02-01-archived").mkdir(parents=True)
        (qdir / "2026-02-01-empty").mkdir(parents=True)
        (qdir / "2026-02-01-a" / "01-x.md").touch()
        (qdir / "2026-02-01-a" / "02-y.md").touch()
        (qdir / "2026-02-01-b" / "01-x.md").touch()
        (qdir / "2026-02-01-b" / ".priority").write_text("high")
        (qdir / "2026-02-01-b" / ".dependsOn").write_text("2026-02-01-a\n")
        (qdir / "done" / "2026-02-01-archived" / "01-x.md").touch()
        # 2026-02-01-empty: batch dir exists but has zero open NN-*.md phases -> must be excluded
        # (open>0)

        out = self.json_out(self._run_pf(str(reg)))
        self.assertTrue(out["repo"]["known"], msg=f"registered repo should be known=true: {out}")
        reglist = self.run_clean(
            "python3", str(self.scripts_copy / "cfq_registry.py"), "list", env={"HOME": str(self.home)}
        ).stdout
        self.assertIn(str(reg), reglist.splitlines(), msg=f"test setup broken, registry doesn't list {reg}")

        got = sorted(out["queue"]["openBatches"], key=lambda b: b["name"])
        want = sorted(
            [
                {"name": "2026-02-01-a", "priority": "", "open": 2, "dependsOn": []},
                {"name": "2026-02-01-b", "priority": "high", "open": 1, "dependsOn": ["2026-02-01-a"]},
            ],
            key=lambda b: b["name"],
        )
        self.assertEqual(got, want, msg=f"openBatches = {got}, want {want}")

        # maintenance vocabulary
        self.run_clean(
            "git", "-C", str(reg), "-c", "user.email=a@b.c", "-c", "user.name=a",
            "commit", "--allow-empty", "-q", "-m", "init",
        )

        out = self.json_out(self._run_pf(str(reg), env={"CFQ_MAINTENANCE_EVERY": "0"}))
        self.assertEqual(out["maintenance"]["status"], "OFF", msg=f"maintenance OFF: {out}")
        self.assertIsNone(out["maintenance"]["n"], msg=f"maintenance.n should be null when OFF: {out}")

        out = self.json_out(self._run_pf(str(reg)))
        direct = self.run_clean(
            "python3", str(self.scripts_copy / "cfq_maintenance.py"), "due", str(reg),
            env={"HOME": str(self.home)},
        ).stdout.strip()
        got_pair = f"{out['maintenance']['status']} {out['maintenance']['n'] if out['maintenance']['n'] is not None else 'null'}"
        self.assertEqual(
            got_pair, direct, msg=f"maintenance field != direct cfq_maintenance.py output: {out} vs {direct}"
        )

        # security.available
        stubbin = self._repos_dir / "stubbin"
        stubbin.mkdir()
        bindir = self._make_bindir_without(["gh", "tea"])

        out = self.json_out(
            self._run_pf(str(reg), env={"PATH": f"{stubbin}:{bindir}"})
        )
        self.assertFalse(out["security"]["available"], msg=f"no gh/tea on PATH should give security.available=false: {out}")

        gh_stub = stubbin / "gh"
        gh_stub.write_text("#!/usr/bin/env bash\nexit 0\n")
        gh_stub.chmod(0o755)
        out = self.json_out(
            self._run_pf(str(reg), env={"PATH": f"{stubbin}:{bindir}"})
        )
        self.assertTrue(out["security"]["available"], msg=f"gh on PATH should give security.available=true: {out}")

        # one settings.sh call
        self.count_log.write_text("")
        out = self.json_out(self._run_pf(str(reg)))
        list_calls = self.count_log.read_text().splitlines().count("list")
        self.assertEqual(
            list_calls, 1,
            msg=f"expected exactly 1 'list' cfq_settings.py call, got {list_calls} (log: {self.count_log.read_text()!r})",
        )
        for k in [
            "planModels", "allowAnyModel", "planExploreModel", "planExploreModelComplex",
            "planBlockedPlugins", "grillMode", "useMattpocockGrilling", "usePonytailAudit",
            "codeLanguage", "docLanguages", "docLevel", "conversationLevel",
            "workerModels", "exploreEffort", "exploreEffortComplex", "planProofRead",
            "dialogLines", "planStyle", "leanOrchestratorModels",
        ]:
            self.assertTrue(
                k in out["planningPolicy"] or k in out["language"],
                msg=f"batched settings call missing key '{k}': {out}",
            )
        self.assertTrue(
            "reportDir" in out["reporting"] and "htmlReport" in out["reporting"],
            msg=f"batched settings call missing reporting object: {out}",
        )

        # deterministic
        out1 = self._run_pf(str(reg)).stdout
        out2 = self._run_pf(str(reg)).stdout
        self.assertEqual(out1, out2, msg="two runs on the same fixture produced different output")

        # read-only
        marker = self._repos_dir / "marker"
        marker.touch()
        time.sleep(1)
        self._run_pf(str(reg))
        changed = self.run_clean("find", str(reg), "-newer", str(marker)).stdout
        self.assertEqual(changed, "", msg=f"run modified files under the fixture repo: {changed}")

    def test_planning_policy_carries_impl_models(self):
        reg = self._repos_dir / "implmodels-reg"
        (reg / ".claude" / "cfq").mkdir(parents=True)
        self.run_clean("git", "init", "-q", cwd=reg)
        (reg / ".claude" / "cfq" / "settings.json").write_text(
            json.dumps({"implModels": ["sonnet", "haiku"]})
        )
        out = self.json_out(self._run_pf(str(reg)))
        self.assertEqual(out["planningPolicy"]["implModels"], ["sonnet", "haiku"], msg=f"{out}")

    def test_language_carries_the_conversation_level(self):
        reg = self._repos_dir / "convlevel-reg"
        (reg / ".claude" / "cfq").mkdir(parents=True)
        self.run_clean("git", "init", "-q", cwd=reg)
        out = self.json_out(self._run_pf(str(reg)))
        self.assertEqual(out["language"]["conversationLevel"], "admin", msg=f"{out}")

        self.run_cfq("settings", "set", "--repo", str(reg), "conversationLevel", "eli5",
                     home=self.home, check=True)
        out = self.json_out(self._run_pf(str(reg)))
        self.assertEqual(out["language"]["conversationLevel"], "eli5", msg=f"{out}")

    def test_planning_policy_carries_worker_and_effort_defaults(self):
        reg = self._repos_dir / "workermodels-reg"
        (reg / ".claude" / "cfq").mkdir(parents=True)
        self.run_clean("git", "init", "-q", cwd=reg)
        out = self.json_out(self._run_pf(str(reg)))
        policy = out["planningPolicy"]
        self.assertEqual(policy["implModels"], ["sonnet", "haiku"], msg=f"{out}")
        self.assertEqual(policy["workerModels"], ["sonnet", "haiku"], msg=f"{out}")
        self.assertEqual(policy["exploreEffort"], "medium", msg=f"{out}")
        self.assertEqual(policy["exploreEffortComplex"], "high", msg=f"{out}")
        self.assertIs(policy["planProofRead"], True, msg=f"{out}")
        self.assertEqual(policy["dialogLines"], 15, msg=f"{out}")
        self.assertEqual(policy["planStyle"], "detailed", msg=f"{out}")
        self.assertEqual(policy["leanOrchestratorModels"], ["opus", "fable"], msg=f"{out}")

        # an empty workerModels falls back to orchestratorModels (default ["sonnet"])
        (reg / ".claude" / "cfq" / "settings.json").write_text(
            json.dumps({"workerModels": []})
        )
        out = self.json_out(self._run_pf(str(reg)))
        self.assertEqual(out["planningPolicy"]["workerModels"], ["sonnet"], msg=f"{out}")

        # an empty leanOrchestratorModels falls back to orchestratorModels
        (reg / ".claude" / "cfq" / "settings.json").write_text(
            json.dumps({"leanOrchestratorModels": []})
        )
        out = self.json_out(self._run_pf(str(reg)))
        self.assertEqual(out["planningPolicy"]["leanOrchestratorModels"], ["sonnet"], msg=f"{out}")

    # ---- statusLines (batch 035 phase 08) -----------------------------------------------------

    def test_status_lines_shape_and_labels(self):
        reg = self._repos_dir / "statuslines-reg"
        reg.mkdir()
        self.run_clean("git", "init", "-q", cwd=reg)

        out = self.json_out(self._run_pf(str(reg)))
        self.assertEqual(out["status"], "OK", msg=f"status = {out}")
        self.assert_status_lines_shape(out["statusLines"])
        labels = [e["label"] for e in out["statusLines"]]
        self.assertEqual(
            labels, ["Model Gate", "Inbox", "Plugin Boundaries"], msg=f"labels = {labels}"
        )
        self.assertNotIn("awaitingReview", out["queue"])

    def test_running_audit_is_listed_in_awaiting_audit(self):
        reg = self._repos_dir / "audit-reg"
        reg.mkdir()
        self.run_clean("git", "init", "-q", cwd=reg)
        self.run_clean(
            "python3", str(self.scripts_copy / "cfq_registry.py"), "add", str(reg),
            env={"HOME": str(self.home)},
        )
        name = "2026-02-01-auditing"
        batch = reg / ".claude" / "cfq" / "impl" / name
        batch.mkdir(parents=True)
        (batch / "01-x.md").touch()
        (batch / ".planning").touch()
        (batch / ".audit").write_text("{}")

        out = self.json_out(self._run_pf(str(reg)))
        self.assertEqual(
            out["queue"]["awaitingAudit"],
            [{"name": name, "open": 1, "audit": True}], msg=f"queue = {out['queue']}"
        )
        self.assertNotIn("awaitingReview", out["queue"])
        self.assertNotIn("Review", [e["label"] for e in out["statusLines"]])

    def test_model_check_line(self):
        reg = self._repos_dir / "model-check-reg"
        reg.mkdir()
        self.run_clean("git", "init", "-q", cwd=reg)

        out = self.json_out(self._run_pf(str(reg)))
        line = next(e for e in out["statusLines"] if e["label"] == "Model Gate")
        self.assertEqual(line["icon"], "done", msg=f"line = {line}")
        self.assertEqual(line["detail"], "checked against planModels", msg=f"line = {line}")

        out = self.json_out(self._run_pf(str(reg), env={"CFQ_ALLOW_ANY_MODEL": "1"}))
        line = next(e for e in out["statusLines"] if e["label"] == "Model Gate")
        self.assertEqual(line["icon"], "skip", msg=f"line = {line}")
        self.assertEqual(line["detail"], "skipped · allowAnyModel", msg=f"line = {line}")

    def test_required_tools_unset(self):
        reg = self._effort_repo("tools-unset")
        out = self.json_out(self._run_pf(str(reg)))
        self.assertEqual(out["requiredTools"], {"entries": [], "missing": [], "probe": None})
        self.assertNotIn("Required Tools", [e["label"] for e in out["statusLines"]])

    def test_required_tools_present(self):
        reg = self._effort_repo("tools-present")
        out = self.json_out(self._run_pf(str(reg), env={"CFQ_REQUIRED_TOOLS": "sh"}))
        self.assertIsNone(out["requiredTools"]["probe"])
        labels = [e["label"] for e in out["statusLines"]]
        self.assertEqual(labels.index("Required Tools"), labels.index("Plugin Boundaries") + 1)
        entry = out["statusLines"][labels.index("Required Tools")]
        self.assertEqual((entry["icon"], entry["detail"]), ("done", "1 present"))

    def test_required_tools_missing_only_warns(self):
        reg = self._effort_repo("tools-missing")
        out = self.json_out(
            self._run_pf(str(reg), env={"CFQ_REQUIRED_TOOLS": "cfq-no-such-tool"})
        )
        self.assertEqual(out["status"], "OK")
        self.assertEqual(out["requiredTools"]["missing"], ["cfq-no-such-tool"])
        self.assertIsNone(out["requiredTools"]["probe"])
        entry = next(e for e in out["statusLines"] if e["label"] == "Required Tools")
        self.assertEqual(entry["icon"], "warn")
        self.assertEqual(
            entry["detail"],
            "missing: cfq-no-such-tool · /ifq stops until they are installed",
        )
        self.assert_status_lines_shape(out["statusLines"])

    def test_required_tools_with_python_entry_hands_over_a_probe(self):
        reg = self._effort_repo("tools-probe")
        env = {"CFQ_REQUIRED_TOOLS": "py:json,py:cfq_no_such_module"}
        out = self.json_out(self._run_pf(str(reg), env=env))
        required = out["requiredTools"]
        self.assertEqual(required["entries"], ["py:json", "py:cfq_no_such_module"])
        self.assertEqual(required["missing"], [])
        argv = shlex.split(required["probe"])
        self.assertEqual(argv[0], "python3")
        self.assertTrue(argv[1].endswith("tools.py"), msg=argv)
        self.assertEqual(argv[2:], ["pfq", str(reg.resolve())])
        self.assertNotIn("Required Tools", [e["label"] for e in out["statusLines"]])

    def _gate(self, out):
        return next(e for e in out["statusLines"] if e["label"] == "Model Gate")

    def _effort_repo(self, name):
        reg = self._repos_dir / name
        reg.mkdir()
        self.run_clean("git", "init", "-q", cwd=reg)
        return reg

    def test_effort_too_low(self):
        reg = self._effort_repo("effort-low")
        out = self.json_out(self._run_pf(str(reg), env={"CLAUDE_EFFORT": "medium"}))
        warning = (
            "⚠️ effort medium is below planSessionEffort high — raise it with /effort high"
        )
        gate = self._gate(out)
        self.assertEqual(gate["sub"], [warning], msg=f"gate = {gate}")
        self.assertEqual(len(gate["text"].splitlines()), 2, msg=f"gate = {gate}")
        self.assertEqual(
            out["effort"], {"current": "medium", "required": "high", "ok": False}
        )
        self.assert_status_lines_shape(out["statusLines"])

    def test_effort_enough(self):
        reg = self._effort_repo("effort-ok")
        out = self.json_out(self._run_pf(str(reg), env={"CLAUDE_EFFORT": "high"}))
        self.assertEqual(self._gate(out)["sub"], [])
        self.assertEqual(out["effort"], {"current": "high", "required": "high", "ok": True})
        self.assert_status_lines_shape(out["statusLines"])

    def test_effort_unknown(self):
        reg = self._effort_repo("effort-unknown")
        out = self.json_out(self._run_pf(str(reg)))
        self.assertEqual(self._gate(out)["sub"], [])
        self.assertEqual(out["effort"], {"current": None, "required": "high", "ok": True})
        self.assert_status_lines_shape(out["statusLines"])

    def test_effort_check_off_per_repo(self):
        reg = self._effort_repo("effort-off")
        self.run_cfq("settings", "set", "--repo", str(reg), "planSessionEffort", "off",
                     home=self.home, check=True)
        out = self.json_out(self._run_pf(str(reg), env={"CLAUDE_EFFORT": "low"}))
        self.assertEqual(self._gate(out)["sub"], [])
        self.assertEqual(out["effort"]["required"], "off")
        self.assertTrue(out["effort"]["ok"])
        self.assert_status_lines_shape(out["statusLines"])

    def test_effort_lower_minimum_by_env(self):
        reg = self._effort_repo("effort-env")
        out = self.json_out(self._run_pf(
            str(reg), env={"CFQ_PLAN_SESSION_EFFORT": "medium", "CLAUDE_EFFORT": "medium"},
        ))
        self.assertEqual(self._gate(out)["sub"], [])
        self.assert_status_lines_shape(out["statusLines"])

    def test_effort_warning_with_allow_any_model(self):
        reg = self._effort_repo("effort-any")
        out = self.json_out(self._run_pf(
            str(reg), env={"CFQ_ALLOW_ANY_MODEL": "1", "CLAUDE_EFFORT": "medium"},
        ))
        gate = self._gate(out)
        self.assertEqual((gate["icon"], gate["detail"]), ("skip", "skipped · allowAnyModel"))
        self.assertEqual(len(gate["sub"]), 1, msg=f"gate = {gate}")
        self.assert_status_lines_shape(out["statusLines"])

    def test_inbox_line_reflects_entry_count(self):
        reg = self._repos_dir / "inbox-reg"
        reg.mkdir()
        self.run_clean("git", "init", "-q", cwd=reg)

        out = self.json_out(self._run_pf(str(reg)))
        self.assertEqual(
            out["inbox"],
            {"count": 0, "imported": 0, "overview": "INBOX  empty", "detail": "INBOX  empty"},
            msg=f"inbox = {out['inbox']}",
        )
        line = next(e for e in out["statusLines"] if e["label"] == "Inbox")
        self.assertEqual(line["icon"], "skip", msg=f"line = {line}")
        self.assertEqual(line["detail"], "0 entries waiting", msg=f"line = {line}")

        plan_dir = reg / ".claude" / "cfq" / "plan"
        plan_dir.mkdir(parents=True)
        (plan_dir / "2026-01-01-something.md").write_text("# Something\n\nDo it.\n")

        out = self.json_out(self._run_pf(str(reg)))
        self.assertEqual(out["inbox"]["count"], 1, msg=f"inbox = {out['inbox']}")
        line = next(e for e in out["statusLines"] if e["label"] == "Inbox")
        self.assertEqual(line["icon"], "done", msg=f"line = {line}")
        self.assertEqual(line["detail"], "1 entries waiting", msg=f"line = {line}")

    # ---- inbox.overview (batch 037 phase 03) --------------------------------------------------

    def test_inbox_overview_matches_real_note_list_call(self):
        reg = self._repos_dir / "inbox-overview-reg"
        reg.mkdir()
        self.run_clean("git", "init", "-q", cwd=reg)
        plan_dir = reg / ".claude" / "cfq" / "plan"
        plan_dir.mkdir(parents=True)
        (plan_dir / "2026-01-01-first.md").write_text("# First\n\nDo it.\n")
        (plan_dir / "2026-01-02-second.md").write_text("# Second\n\nDo it too.\n")

        out = self.json_out(self._run_pf(str(reg)))
        self.assertEqual(out["inbox"]["count"], 2, msg=f"inbox = {out['inbox']}")
        direct = self.run_clean(
            "python3", str(self.scripts_copy / "cfq_note.py"), "list", str(reg), "--overview",
            env={"HOME": str(self.home)},
        ).stdout.rstrip("\n")
        self.assertEqual(
            out["inbox"]["overview"], direct,
            msg=f"inbox.overview = {out['inbox']['overview']!r}, direct call = {direct!r}",
        )

    def test_inbox_overview_empty_plan_dir(self):
        reg = self._repos_dir / "inbox-overview-empty"
        reg.mkdir()
        self.run_clean("git", "init", "-q", cwd=reg)

        out = self.json_out(self._run_pf(str(reg)))
        self.assertEqual(out["inbox"]["overview"], "INBOX  empty", msg=f"inbox = {out['inbox']}")
        self.assertEqual(out["inbox"]["count"], 0, msg=f"inbox = {out['inbox']}")

    def test_no_repo_has_no_inbox_key(self):
        out = self.json_out(self._run_pf(str(self._repos_dir / "does-not-exist")))
        self.assertEqual(out["status"], "NO_REPO", msg=f"status = {out}")
        self.assertNotIn("inbox", out, msg=f"NO_REPO result should carry no inbox key: {out}")

    # ---- inbox.detail (batch 044 phase 07) -----------------------------------------------------

    def test_inbox_detail_matches_real_note_list_call(self):
        reg = self._repos_dir / "inbox-detail-reg"
        reg.mkdir()
        self.run_clean("git", "init", "-q", cwd=reg)
        plan_dir = reg / ".claude" / "cfq" / "plan"
        plan_dir.mkdir(parents=True)
        (plan_dir / "2026-01-01-first.md").write_text("# First\n\n## Finding\n\nDo it.\n")
        (plan_dir / "2026-01-02-second.md").write_text("# Second\n\n## Finding\n\nDo it too.\n")

        out = self.json_out(self._run_pf(str(reg)))
        direct = self.run_clean(
            "python3", str(self.scripts_copy / "cfq_note.py"), "list", str(reg), "--detail",
            env={"HOME": str(self.home)},
        ).stdout.rstrip("\n")
        self.assertEqual(
            out["inbox"]["detail"], direct,
            msg=f"inbox.detail = {out['inbox']['detail']!r}, direct call = {direct!r}",
        )
        # inbox.count/.overview stay unchanged by this addition
        self.assertEqual(out["inbox"]["count"], 2, msg=f"inbox = {out['inbox']}")

    def test_inbox_detail_empty_plan_dir(self):
        reg = self._repos_dir / "inbox-detail-empty"
        reg.mkdir()
        self.run_clean("git", "init", "-q", cwd=reg)

        out = self.json_out(self._run_pf(str(reg)))
        self.assertEqual(out["inbox"]["detail"], "INBOX  empty", msg=f"inbox = {out['inbox']}")

    # ---- setup.globalDone (batch 041 phase 03) ------------------------------------------------

    def test_setup_global_done_false_on_fresh_home(self):
        reg = self._repos_dir / "setup-fresh-reg"
        reg.mkdir()
        self.run_clean("git", "init", "-q", cwd=reg)

        out = self.json_out(self._run_pf(str(reg)))
        self.assertEqual(out["setup"], {"globalDone": False}, msg=f"setup = {out['setup']}")

    def test_setup_global_done_true_after_state_set(self):
        reg = self._repos_dir / "setup-done-reg"
        reg.mkdir()
        self.run_clean("git", "init", "-q", cwd=reg)

        self.run_clean(
            "python3", str(self.scripts_copy / "cfq_settings.py"), "state", "set", "setupDone",
            "true", env={"HOME": str(self.home)},
        )
        out = self.json_out(self._run_pf(str(reg)))
        self.assertEqual(out["setup"], {"globalDone": True}, msg=f"setup = {out['setup']}")

    def test_no_repo_has_no_setup_key(self):
        out = self.json_out(self._run_pf(str(self._repos_dir / "does-not-exist")))
        self.assertEqual(out["status"], "NO_REPO", msg=f"status = {out}")
        self.assertNotIn("setup", out, msg=f"NO_REPO result should carry no setup key: {out}")

    # --injected: the read-only load-time variant `commands/pfq.md` injects.

    def _git_repo(self, name):
        repo = self._repos_dir / name
        repo.mkdir()
        self.run_clean("git", "init", "-q", cwd=repo)
        return repo

    def test_injected_matches_plain_fields_and_marks_result(self):
        reg = self._git_repo("inj-fields")
        plan = reg / ".claude" / "cfq" / "plan"
        plan.mkdir(parents=True)
        (plan / "2026-01-01-something.md").write_text("# Something\n\n## Finding\nx\n")

        plain = self.json_out(self._run_pf(str(reg)))
        injected = self.json_out(self._run_pf(str(reg), "--injected"))

        self.assertNotIn("injected", plain, msg=f"plain result must carry no marker: {plain}")
        self.assertIs(injected["injected"], True, msg=f"injected = {injected}")
        self.assertEqual(injected["status"], "OK")
        for key in ("repo", "planningPolicy", "queue"):
            self.assertEqual(injected[key], plain[key], msg=f"{key} differs")
        self.assertEqual(injected["inbox"]["count"], plain["inbox"]["count"])
        self.assertEqual(injected["inbox"]["overview"], plain["inbox"]["overview"])
        self.assertEqual(injected["inbox"]["imported"], 0)
        self.assertEqual(injected["inbox"]["pendingImport"], 0)

    def test_injected_does_not_import_framework_inbox(self):
        fw = self._git_repo("inj-framework")
        cli = str(self._repos_dir / "bin" / "cfq")
        body = self._repos_dir / "body.md"
        body.write_text("## Finding\nwaiting\n\n## Location\nx\n\n## Why Not Here\ny\n")
        self.run_clean(cli, "note", "plan", "--framework", str(fw), "waiting", str(body),
                       env={"HOME": str(self.home)})
        inbox_dir = self.home / ".claude" / "cfq" / "framework-inbox"
        self.assertEqual(len(list(inbox_dir.glob("*.md"))), 1, msg="fixture entry missing")
        self.run_clean(cli, "settings", "set", "frameworkRepo", str(fw), env={"HOME": str(self.home)})

        out = self.json_out(self._run_pf(str(fw), "--injected"))
        self.assertEqual(out["status"], "OK", msg=f"out = {out}")
        self.assertEqual(out["inbox"]["pendingImport"], 1, msg=f"inbox = {out['inbox']}")
        self.assertEqual(out["inbox"]["imported"], 0)
        self.assertEqual(len(list(inbox_dir.glob("*.md"))), 1, msg="injected run moved the entry")

        plain = self.json_out(self._run_pf(str(fw)))
        self.assertNotIn("pendingImport", plain["inbox"])
        self.assertEqual(plain["inbox"]["imported"], 1, msg=f"plain run must import: {plain['inbox']}")
        self.assertEqual(len(list(inbox_dir.glob("*.md"))), 0)

    def test_injected_switch_off_reports_injection_off(self):
        reg = self._git_repo("inj-off")
        self.run_clean(
            str(self._repos_dir / "bin" / "cfq"), "settings", "set", "--repo", str(reg),
            "preflightInjection", "false", env={"HOME": str(self.home)},
        )
        proc = self._run_pf(str(reg), "--injected")
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        self.assertEqual(self.json_out(proc), {"status": "INJECTION_OFF", "injected": True})

        proc = self._run_pf(str(reg), "--injected", env={"CFQ_PREFLIGHT_INJECTION": "0"})
        self.assertEqual(self.json_out(proc)["status"], "INJECTION_OFF")

    def test_injected_internal_failure_reports_preflight_error(self):
        import contextlib
        import io
        from unittest import mock

        import cfq_pfq_preflight

        reg = self._git_repo("inj-fail")
        buf = io.StringIO()
        with mock.patch.object(cfq_pfq_preflight, "cfq_run", side_effect=RuntimeError("boom\nlast line")):
            with contextlib.redirect_stdout(buf):
                cfq_pfq_preflight.main([str(reg), "--injected"])
        self.assertEqual(
            json.loads(buf.getvalue()),
            {"status": "PREFLIGHT_ERROR", "injected": True, "detail": "last line"},
        )

    def test_injected_outside_git_repo_reports_no_repo(self):
        proc = self._run_pf(str(self._repos_dir / "does-not-exist"), "--injected")
        self.assertEqual(proc.returncode, 0)
        out = self.json_out(proc)
        self.assertEqual(out["status"], "NO_REPO")
        self.assertIs(out["injected"], True)

    def _make_bindir_without(self, excluded):
        # Symlink farm of the real PATH minus the given commands, so the rest of the toolchain
        # (bash, jq, git, coreutils, ...) stays reachable while the excluded commands' presence
        # is fully controlled by a separate, empty stub dir.
        bindir = self._repos_dir / "bindir"
        bindir.mkdir()
        seen = set()
        for d in os.environ.get("PATH", "").split(":"):
            if not d or not os.path.isdir(d):
                continue
            try:
                entries = os.listdir(d)
            except OSError:
                continue
            for name in entries:
                if name in excluded or name in seen:
                    continue
                f = pathlib.Path(d) / name
                if f.is_file() and os.access(f, os.X_OK):
                    (bindir / name).symlink_to(f)
                    seen.add(name)
        return bindir


if __name__ == "__main__":
    unittest.main()
