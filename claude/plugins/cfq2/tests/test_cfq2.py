"""End-to-end tests: every test drives bin/cfq2 in a throwaway repository and a throwaway HOME."""

import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
CLI = ROOT / "bin" / "cfq2"
PLAN = """# Greet people

## Goal
The tool greets.

## Final Check
```bash
### 09 no package
grep -q hello app.py
```

## Packages

### 01 Say hello (S)
Goal: app.py says hello

### 02 Say bye (M)
Needs: 01
Goal: app.py says bye
"""


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = pathlib.Path(tmp.name).resolve()
        self.home, self.repo, self.cwd = self.tmp / "home", self.tmp / "repo", self.tmp / "repo"
        self.home.mkdir()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "CODEX", "CFQ", "GIT_"))}
        self.env.update(HOME=str(self.home), CLAUDE_CODE_SESSION_ID="s1",
                        GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid",
                        GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid")
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.repo)], check=True, env=self.env)
        self.write("app.py", "print('x')\n")
        self.git("add", ".")
        self.git("commit", "-q", "-m", "init")
        self.message = self.file("msg", "Say hello\n")

    def file(self, name, text):
        (self.tmp / name).write_text(text, encoding="utf-8")
        return self.tmp / name

    def write(self, name, text):
        path = self.cwd / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.cwd, env=self.env, check=True,
                              capture_output=True, text=True).stdout.strip()

    def cli(self, *args, code=0, **env):
        p = subprocess.run([sys.executable, str(CLI), *map(str, args)], cwd=self.cwd,
                           env={**self.env, **env}, capture_output=True, text=True)
        self.assertEqual(p.returncode, code, p.stdout + p.stderr)
        return p.stdout + p.stderr

    def park(self, text=PLAN, **kw):
        return self.cli("park", self.file("draft.md", text), **kw)

    def started(self):
        self.park()
        self.cli("start", "greet", "--expensive")
        self.git("switch", "-q", "-c", "cfq/greet")

    def stage(self, text="print('hello')\n"):
        self.write("app.py", text)
        self.git("add", "app.py")

    def check(self, *args, number="01", code=0):
        return self.cli("check", "greet", number, *args, code=code)

    def commit(self, *args, number="01", code=0):
        return self.cli("commit", "greet", number, "--message-file", self.message, *args, code=code)

    def plan_dir(self, where="plans"):
        return next(self.home.glob(f".cfq/repos/repo-*/{where}/*-greet-people"))

    def state(self, where="plans"):
        return json.loads((self.plan_dir(where) / "state.json").read_text(encoding="utf-8"))


class QueueTest(Base):
    def test_park_leaves_the_repository_alone(self):
        out = self.park()
        self.assertIn("01 Say hello (S)", out)
        self.assertIn("02 Say bye (M) · waits for 01", out)
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertEqual(self.git("branch", "--show-current"), "main")
        self.assertEqual(self.state()["plannedAt"], self.git("rev-parse", "HEAD"))

    def test_unusable_plans_are_refused(self):
        self.park("# T\n", code=2)
        self.park(PLAN.replace("Needs: 01", "Needs: 07"), code=2)
        self.park(PLAN.replace("### 02", "### 01"), code=2)
        self.assertIn("No open plans", self.cli("status"))

    def test_all_worktrees_share_one_queue(self):
        self.park()
        self.git("worktree", "add", "-q", str(self.tmp / "second"))
        self.cwd = self.tmp / "second"
        self.assertIn("Greet people", self.cli("status"))

    def test_status_all_and_inbox(self):
        self.park()
        (self.plan_dir().parent.parent / "inbox.md").write_text("- a finding\n")
        self.assertIn("a finding", self.cli("status"))
        out = self.cli("status", "--all")
        self.assertIn(str(self.repo), out)
        self.assertIn("Greet people (0/2)", out)

    def test_repository_settings_win_and_models_merge(self):
        self.park()
        (self.home / ".cfq/config.json").write_text('{"language": "de", "models": {"claude": {"routine": "sonnet"}}}')
        (self.plan_dir().parent.parent / "config.json").write_text('{"language": "fr"}')
        out = self.cli("start", "greet")
        self.assertIn("Language: fr", out)
        self.assertIn("routine = sonnet, integration = sonnet", out)


class LockTest(Base):
    def test_other_tool_is_kept_out_until_the_plan_is_released(self):
        self.started()
        codex = {"CODEX_THREAD_ID": "c1"}
        self.assertIn("a claude session is working on", self.cli("start", "greet", code=2, **codex))
        self.assertIn("in work: claude", self.cli("status", **codex))
        self.cli("stop")
        self.cli("start", "greet", **codex)
        self.assertIn("has not started", self.check("--run", "true", code=2))

    def test_second_plan_needs_its_own_working_copy(self):
        self.started()
        self.park(PLAN.replace("Greet people", "Other"))
        self.assertIn("is working on", self.cli("start", "other", code=2, CODEX_THREAD_ID="c1"))
        self.git("worktree", "add", "-q", str(self.tmp / "second"))
        self.cwd = self.tmp / "second"
        self.cli("start", "other", CODEX_THREAD_ID="c1")

    def test_dead_session_is_replaced(self):
        self.started()
        lock = self.plan_dir() / "lock.json"
        lock.write_text(json.dumps({**json.loads(lock.read_text()), "epoch": time.time() - 7200}))
        self.cli("start", "greet", CODEX_THREAD_ID="c1")

    def test_user_can_take_over_from_a_closed_session(self):
        self.started()
        self.assertIn("--takeover", self.cli("start", "greet", code=2, CLAUDE_CODE_SESSION_ID="s2"))
        self.cli("start", "greet", "--takeover", CLAUDE_CODE_SESSION_ID="s2")
        self.assertIn("has not started", self.check("--run", "true", code=2))

    def test_wrong_branch_is_refused(self):
        self.started()
        self.stage()
        self.check("--run", "true")
        self.git("switch", "-q", "main")
        self.assertIn("belongs on 'cfq/greet'", self.commit(code=2))


class CommitTest(Base):
    def test_only_checked_content_can_be_committed(self):
        self.started()
        self.stage()
        self.assertIn("has not passed", self.commit(code=2))
        self.check("--run", "false", code=1)
        self.commit(code=2)
        self.check("--run", "true")
        self.stage("print('sneaky')\n")
        self.commit(code=2)
        self.check("--run", "true")
        self.assertIn("✅ 01", self.commit("--found", "missed a caller"))
        self.assertEqual(self.state()["packages"]["01"]["commit"], self.git("rev-parse", "HEAD"))
        self.assertIn("missed a caller", self.cli("status", "greet"))

    def test_green_check_does_not_carry_over_to_another_package(self):
        self.started()
        self.stage()
        self.check("--run", "true")
        self.commit(number="02", code=2)

    def test_unchecked_commit_keeps_the_reason(self):
        self.started()
        self.stage()
        self.assertIn("unchecked: text only", self.commit("--unchecked", "text only"))

    def test_checks_that_prove_nothing_are_red(self):
        self.started()
        self.stage()
        self.check("--run", "(echo boom; exit 3) | tail -1", code=1)
        self.assertIn("no tests ran", self.check("--run", "echo 'Ran 0 tests in 0s'", code=1).lower())
        self.assertIn("timeout", self.check("--run", "sleep 30", "--timeout", "1", code=1))
        self.assertIn("changed files", self.check("--run", "echo '#' >> app.py", code=1))
        self.assertIn("stage or drop", self.check("--run", "true", code=2))

    def red(self, test, code):
        self.started()
        self.stage()
        self.write("sub/test_app.sh", test)
        self.git("add", ".")
        out = self.check("--run", "true", "--red", "bash sub/test_app.sh", "--tests", "sub/test_app.sh", code=code)
        self.assertEqual(len(self.git("worktree", "list").splitlines()), 1)
        return out

    def test_new_test_has_to_fail_without_the_change(self):
        self.red("true\n", 1)

    def test_new_test_finds_installed_dependencies_in_the_old_code(self):
        self.write(".gitignore", "node_modules/\n")
        self.git("add", ".gitignore")
        self.git("commit", "-q", "-m", "ignore")
        self.write("node_modules/dep", "x")
        out = self.red("cat node_modules/dep || echo missing\ngrep hello app.py\n", 0)
        self.assertNotIn("missing", out)
        self.assertTrue((self.repo / "node_modules/dep").is_file())


class FinishTest(Base):
    def finish(self, command="grep -q hello app.py", code=0):
        return self.cli("finish", "greet", "--run", command, "--review", "no defects", code=code)

    def test_finish_needs_all_packages_and_a_green_final_check(self):
        self.started()
        self.stage()
        self.check("--run", "true")
        self.commit()
        self.assertIn("not done: 02", self.finish(code=2))
        self.cli("mark", "greet", "02", "skipped", "--note", "not wanted")
        self.assertIn("stays open", self.finish("false", code=2))
        self.finish()
        self.assertEqual(self.state("done")["finished"]["review"], "no defects")
        self.assertIn("No open plans", self.cli("status"))

    def test_package_added_to_the_plan_file_counts(self):
        self.started()
        for number in ("01", "02"):
            self.cli("mark", "greet", number, "skipped", "--note", "x")
        self.git("commit", "-q", "--allow-empty", "-m", "x")
        plan = self.plan_dir() / "plan.md"
        plan.write_text(plan.read_text() + "\n### 03 Fix (S)\n", encoding="utf-8")
        self.assertIn("not done: 03", self.finish(code=2))


class HostTest(Base):
    def claude(self, used, model="claude-opus-5-6", limit=None):
        path = self.home / ".claude/projects/-x/s1.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"type": "assistant", "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "message": {
            "id": "a", "model": model, "usage": {"input_tokens": used, "output_tokens": 100000}}}) + "\n")
        if limit is not None:
            status = self.home / ".claude/.ctx/s1.json"
            status.parent.mkdir(exist_ok=True)
            status.write_text(json.dumps({"rate_limits": {"five_hour": {"used_percentage": limit},
                                                          "seven_day": {"used_percentage": 5}}}))

    def codex(self, used, limit, model="gpt-6.3-astra"):
        path = self.home / ".codex/sessions/2026/12/21/rollout-2026-12-21T21-00-00-c1.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(json.dumps(r) for r in [
            {"type": "token_usage_record", "payload": {"thread_id": "c1", "model": model, "usage": {"input_tokens": used}}},
            {"type": "token_usage_record", "payload": {"thread_id": "parent", "model": "x", "usage": {"input_tokens": 1}}},
            {"type": "event_msg", "payload": {"type": "token_count", "rate_limits": {
                "limit_id": "codex", "secondary": None,
                "primary": {"used_percent": limit, "window_minutes": 10080, "resets_at": time.time() + 99}}}},
        ]))

    def test_unknown_budget_neither_stops_nor_allows_parallel_workers(self):
        self.assertIn("Budget: OK · context unknown · usage limit unknown · workers at once: 1", self.cli("status"))

    def test_claude_budget(self):
        self.claude(20000, limit=20)
        self.assertIn("Budget: OK · context 20k of 140k · usage limit 20% used · workers at once: 2", self.cli("status"))
        self.claude(20000, limit=70)
        self.assertIn("workers at once: 1", self.cli("status"))
        self.claude(20000, limit=95)
        self.assertIn("Budget: STOP", self.cli("status"))
        self.claude(150000, limit=20)
        self.assertIn("Budget: STOP", self.cli("status"))

    def test_codex_budget(self):
        self.codex(30000, 40)
        self.assertIn("Budget: OK · context 30k of 140k · usage limit 40% used · workers at once: 2",
                      self.cli("status", CODEX_THREAD_ID="c1"))

    def test_parallel_workers_can_be_switched_off(self):
        self.claude(20000, limit=20)
        (self.home / ".cfq").mkdir()
        (self.home / ".cfq/config.json").write_text('{"maxParallelWorkers": 1}')
        self.assertIn("workers at once: 1", self.cli("status"))

    def test_only_orchestrator_models_may_implement(self):
        self.park()
        self.claude(1, model="claude-haiku-5-5")
        self.assertIn("needs one of: sonnet, opus, fable", self.cli("start", "greet", code=2))
        self.codex(1, 1, model="gpt-6-luna")
        self.assertIn("needs one of: sol, astra", self.cli("start", "greet", code=2, CODEX_THREAD_ID="c1"))

    def test_expensive_models_implement_only_with_consent(self):
        self.park()
        self.claude(1)
        self.assertIn("fresh session on sonnet", self.cli("start", "greet", code=2))
        self.codex(1, 1)
        self.assertIn("fresh session on sol", self.cli("start", "greet", code=2, CODEX_THREAD_ID="c1"))
        self.cli("start", "greet", "--expensive")
        self.cli("start", "greet")  # the same session is not asked again
        self.claude(1, model="claude-sonnet-5-6")
        self.cli("start", "greet")

    def settings(self):
        return json.loads(re.search(r"^Settings: (.+)$", self.cli("status"), re.M).group(1))

    def test_profiles_for_both_tools(self):
        self.park()
        self.assertIn("Ask the user once", self.cli("status"))
        self.cli("profile", "quality")
        self.assertNotIn("Ask the user once", self.cli("status"))
        self.claude(1)
        self.cli("start", "greet")  # opus and astra lead in this profile, so nobody asks
        self.cli("stop")
        self.codex(1, 1)
        self.cli("start", "greet", CODEX_THREAD_ID="c1")
        self.cli("stop", CODEX_THREAD_ID="c1")
        self.claude(1, model="claude-fable-5-2")
        self.assertIn("fresh session on opus", self.cli("start", "greet", code=2))
        config = self.home / ".cfq/config.json"
        config.write_text('{"profile": "quality", "models": {"claude": {"routine": "opus"}}}')
        self.assertEqual(self.settings()["models"]["claude"]["routine"], "opus")
        self.cli("profile", "budget", "--repo")  # the repository's profile replaces the global models
        self.assertEqual(self.settings()["models"]["claude"]["routine"], "haiku")
        self.assertIn("Expensive: this session runs on claude-fable-5-2", self.cli("status"))
        config.write_text('{"profile": "cheap"}')
        self.assertIn("unknown profile cheap", self.cli("status", code=2))

    def test_project_rules_are_named_and_missed(self):
        self.assertNotIn("Project rules", self.cli("status"))
        config, rules = self.home / ".cfq/config.json", self.home / "rules"
        config.parent.mkdir()
        config.write_text('{"projectRules": "~/rules"}')
        self.assertIn("has no README.md. Tell the user", self.cli("status"))
        rules.mkdir()
        (rules / "README.md").write_text("# Rules")
        self.assertIn(f"only for planning and audits: {rules / 'README.md'}", self.cli("status"))

    def test_no_default_worker_is_expensive(self):
        cfg = self.settings()
        for host in cfg["models"].values():
            for model in [host["orchestrator"][0], *(v for k, v in host.items() if k != "orchestrator")]:
                self.assertFalse([m for m in cfg["expensive"] if m in model], model)


class ReportTest(Base):
    claude = HostTest.claude

    def data(self):
        return json.loads((self.home / ".cfq/reports/data.json").read_text(encoding="utf-8"))

    def test_history_and_cost_survive_without_the_transcript(self):
        self.claude(0)
        self.started()
        (self.home / ".claude/projects/-x/s1.jsonl").unlink()
        self.stage("print('hello')\nprint('<b>')\n")
        self.check("--run", "false", code=1)
        self.check("--run", "true")
        self.commit("--found", "missed <a> caller")
        self.cli("mark", "greet", "02", "blocked", "--note", "waits for a key")
        self.assertIn("Report: ", self.cli("stop"))
        plan = self.data()["plans"][0]
        first, second = plan["packages"]
        self.assertEqual([first[k] for k in ("checks", "red", "files", "added", "removed")], [2, 1, 1, 2, 1])
        self.assertEqual(first["history"][0]["failed"], ["false"])
        self.assertEqual(second["note"], "waits for a key")
        self.assertEqual([u["usd"] for u in plan["usage"] if u["kind"] == "plan"], [2.0])
        page = (self.home / ".cfq/reports/index.html").read_text(encoding="utf-8")
        self.assertIn("missed &lt;a&gt; caller", page)
        self.assertNotIn("missed <a>", page)

    def test_report_folder_can_be_moved_and_never_stops_the_work(self):
        (self.home / ".cfq").mkdir()
        config = self.home / ".cfq/config.json"
        config.write_text(json.dumps({"reportDir": str(self.tmp / "out")}))
        self.park()
        self.assertTrue((self.tmp / "out/index.html").is_file())
        config.write_text(json.dumps({"reportDir": str(self.message)}))
        self.assertIn("Report not updated", self.cli("start", "greet"))


class AuditTest(Base):
    def test_audit_is_due_by_commits_until_it_is_recorded(self):
        self.park()
        (self.home / ".cfq/config.json").write_text('{"auditEvery": 2}')
        self.assertIn("Audit: not due, none yet, 1 commits", self.cli("status"))
        self.git("commit", "-q", "--allow-empty", "-m", "x")
        self.assertIn("Audit: DUE", self.cli("status"))
        HostTest.claude(self, 0)
        self.assertIn("Audit: not due, 0 commits since", self.cli("audited", "--result", "one weak test"))
        report = json.loads((self.home / ".cfq/reports/data.json").read_text(encoding="utf-8"))
        self.assertEqual(report["audits"][0]["result"], "one weak test")
        self.assertEqual(report["audits"][0]["usage"][0]["model"], "claude-opus-5-6")
        (self.home / ".cfq/config.json").write_text('{"auditEvery": 0}')
        self.git("commit", "-q", "--allow-empty", "-m", "x")
        self.assertIn("Audit: not due", self.cli("status"))


class GuardTest(Base):
    def guard(self, path="app.py", model="claude-opus-5-6", event="PreToolUse", **more):
        call = {"session_id": "s1", "model": model, "cwd": str(self.repo), "hook_event_name": event, **more}
        if event == "PreToolUse":
            call.setdefault("tool_input", {"file_path": str(self.repo / path)})
        p = subprocess.run([sys.executable, str(CLI), "guard"], input=json.dumps(call), cwd=self.tmp,
                           env=self.env, capture_output=True, text=True)
        self.assertEqual((p.returncode, p.stderr), (0, ""))
        return p.stdout

    def test_opus_asks_until_the_user_wants_it_direct(self):
        out = json.loads(self.guard("new/folder/x.py"))["hookSpecificOutput"]
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertIn("direct s1", out["permissionDecisionReason"])
        self.assertTrue(self.guard(session_id="s2"))
        self.cli("direct", "s1")
        self.assertEqual(self.guard(), "")
        self.assertTrue(self.guard(session_id="s2"))

    def test_codex_patches(self):
        def patch(*files):
            text = "*** Begin Patch\n" + "".join(f"*** Update File: {f}\n@@\n-a\n+b\n" for f in files) + "*** End Patch"
            return self.guard(model="gpt-6.3-astra", tool_name="apply_patch", tool_input={"command": text})
        self.assertIn('"deny"', patch("app.py"))
        self.assertIn('"deny"', patch(self.home / "draft.md", "app.py"))
        self.assertEqual(patch(self.home / "draft.md"), "")

    def test_plan_worker_other_model_and_other_places_pass(self):
        self.assertEqual(self.guard(model="claude-sonnet-5-6"), "")
        self.assertEqual(self.guard(agent_id="a1"), "")
        self.assertEqual(self.guard(self.home / "draft.md"), "")
        self.started()
        self.assertEqual(self.guard(), "")
        self.cli("stop")
        self.assertTrue(self.guard())

    def test_session_starts_with_the_rule_and_it_can_be_switched_off(self):
        self.assertIn("cfq2 direct s1", self.guard(event="SessionStart").replace(str(CLI), "cfq2"))
        self.assertEqual(self.guard(event="SessionStart", model="claude-sonnet-5-6"), "")
        (self.home / ".cfq").mkdir()
        (self.home / ".cfq/config.json").write_text('{"expensive": []}')
        self.assertEqual(self.guard() + self.guard(event="SessionStart"), "")

    def test_broken_input_lets_the_call_through(self):
        p = subprocess.run([sys.executable, str(CLI), "guard"], input="no json", env=self.env,
                           capture_output=True, text=True)
        self.assertEqual((p.returncode, p.stdout), (0, ""))


class TextTest(unittest.TestCase):
    """The texts are the product: they stay short and name only what exists."""

    def test_an_implementing_session_loads_little_text(self):
        size = sum(len((ROOT / f).read_text(encoding="utf-8")) for f in ("skills/ifq/SKILL.md", "references/run.md"))
        self.assertLess(size, 9000)

    def test_verbs_and_files_named_in_the_texts_exist(self):
        verbs = set(re.findall(r'verb\("(\w+)"', CLI.read_text(encoding="utf-8")))
        for path in [*ROOT.glob("skills/*/SKILL.md"), *ROOT.glob("references/*.md"), ROOT / "README.md"]:
            text = path.read_text(encoding="utf-8")
            self.assertLessEqual(set(re.findall(r"(?:`|^\s*)cfq2 (\w+)", text, re.M)), verbs, path)
            for name in re.findall(r"<root>/([\w./-]+\w)", text):
                self.assertTrue((ROOT / name).is_file(), name)

    def test_skills_do_not_approve_commands_that_run_other_commands(self):
        for path in ROOT.glob("skills/*/SKILL.md"):
            rules = re.search(r"^allowed-tools: (.+)$", path.read_text(encoding="utf-8"), re.M).group(1).split(", ")
            for rule in rules:
                self.assertRegex(rule, r"^Bash\(\$\{CLAUDE_PLUGIN_ROOT\}/bin/cfq2 (status|profile|park|start|stop|mark|audited):\*\)$")

    def test_both_manifests_agree(self):
        claude, codex = (json.loads((ROOT / d / "plugin.json").read_text()) for d in (".claude-plugin", ".codex-plugin"))
        self.assertEqual((claude["name"], claude["version"]), (codex["name"], codex["version"]))


if __name__ == "__main__":
    unittest.main()
