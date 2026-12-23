"""End-to-end tests: every test drives bin/cfq2 in a throwaway repository and a throwaway HOME."""

import json
import os
import pathlib
import re
import shutil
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

    def test_plans_are_numbered_and_the_count_of_cfq_goes_on(self):
        self.assertIn("001-", self.park())
        self.assertIn("exists; pass another --name", self.park(code=2))
        self.write(".claude/cfq/changelog.yml", "- batchNumber: 80\n  batch: 080-2026-12-14-x\n")
        self.assertIn("081-", self.park(PLAN.replace("Greet people", "Other")))
        self.assertIn("Greet people", self.cli("status", "1"))
        self.assertIn("Other", self.cli("status", "81"))
        self.assertIn("matches 0 plans", self.cli("status", "12", code=2))  # not a part of the date

    def test_a_plan_waits_for_the_one_before_it(self):
        self.assertIn("does not exist", self.park(PLAN.replace("\n\n## Goal", "\nAfter: 7\n\n## Goal", 1), code=2))
        self.park()
        out = self.park(PLAN.replace("# Greet people\n", "# Later\nAfter: 001\n"))
        self.assertRegex(out, r"Later \(0/2, comes after 001-[\d-]+-greet-people\)")
        self.assertIn("is not finished. Implement that first", self.cli("start", "later", code=2))
        self.cli("start", "greet")
        self.git("switch", "-q", "-c", "cfq/greet")
        for number in ("01", "02"):
            self.cli("mark", "greet", number, "skipped", "--note", "x")
        self.assertIn("No longer waits for it: 002-", self.cli("finish", "greet", "--run", "true", "--review", "ok"))
        self.assertRegex(self.cli("start", "later"), r"Builds on: 001-[\d-]+-greet-people, finished on branch cfq/greet")

    def test_one_broken_plan_does_not_hide_the_others(self):
        self.park()
        self.park(PLAN.replace("Greet people", "Other"))
        (self.plan_dir() / "plan.md").write_text("gone")
        out = self.cli("status")
        self.assertIn("Other (0/2)", out)
        self.assertIn("UNREADABLE 001-", out)
        self.assertIn("unreadable: 001-", self.cli("start", "greet", code=2))
        self.cli("start", "other")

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


    def ready(self):
        self.started()
        for number in ("01", "02"):
            self.cli("mark", "greet", number, "skipped", "--note", "x")

    def test_changelog_keeps_old_entries_and_is_committed_alone(self):
        old = "# kept\n- batchNumber: 80\n  batch: 080-2026-12-14-x\n  phases:\n    - phase: \"01-a\"\n"
        self.write(".claude/cfq/changelog.yml", old)
        self.write(".gitignore", ".claude/\n")
        self.git("add", "-f", ".")
        self.git("commit", "-q", "-m", "old")
        self.started()
        self.stage()
        self.check("--run", "true")
        self.commit()
        self.cli("mark", "greet", "02", "skipped", "--note", "not \"wanted\"")
        self.assertIn("the final check is red", self.finish("false", code=2))
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.finish("grep -q 'batchNumber: 81' .claude/cfq/changelog.yml")  # the check sees the entry
        text = (self.repo / ".claude/cfq/changelog.yml").read_text()
        self.assertTrue(text.startswith("# kept\n- batchNumber: 81\n  batch: 081-"), text)
        self.assertTrue(text.endswith(old[len("# kept\n"):]), text)
        self.assertIn('    - phase: "01-say-hello-s"\n      status: "green"\n      summary: "Say hello"\n', text)
        self.assertIn('      status: "skipped"\n      summary: "not \\"wanted\\""\n', text)
        self.assertEqual(self.git("show", "--name-only", "--format=%s"), "chore: add plan 081 to the changelog\n\n.claude/cfq/changelog.yml")

    def test_a_changelog_that_cannot_be_written_never_stops_the_plan(self):
        self.ready()
        hook = self.repo / ".git/hooks/commit-msg"
        hook.write_text("#!/bin/sh\nexit 1\n")
        hook.chmod(0o755)
        self.assertIn("Changelog not written", self.finish("true"))
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_notes_for_later_are_listed_at_the_end(self):
        self.ready()
        inbox = self.plan_dir().parent.parent / "inbox.md"
        plan = self.plan_dir().name
        self.assertIn(f"nobody acts> ({plan}/<NN>)", self.cli("start", "greet"))
        inbox.write_text(f"- 2026-12-01 a. Effect: b ({plan}/01)\n- 2026-12-01 short (1/02)\n- 2026-12-01 other (011-2026-12-01-x/01)\n- old (audit)\n")
        out = self.finish("true")
        self.assertIn("Noted for later: 2\n", out)
        self.assertIn("short", out)
        self.assertNotIn("other", out)

    def test_changelog_can_be_switched_off_and_stays_in_the_repository(self):
        self.ready()
        self.cli("set", "changelogFile", "../x.yml")
        self.assertIn("leads out of the repository", self.finish("true", code=2))
        self.cli("set", "changelogFile", "")
        self.finish("true")
        self.assertEqual(self.git("log", "-1", "--format=%s"), "init")

    def test_translations_are_not_forgotten(self):
        self.cli("set", "docLanguages", '["de"]')
        self.started()
        for name in ("README.md", "docs/setup.md", "docs/de/setup.md", "CLAUDE.md"):
            self.write(name, "x")
        self.git("add", ".")
        self.check("--run", "true")
        self.commit()
        self.cli("mark", "greet", "02", "skipped", "--note", "x")
        self.assertIn("without its translation: docs/de/README.md. Update", self.finish("true", code=2))
        self.cli("finish", "greet", "--run", "true", "--review", "ok", "--untranslated", "later")


class RepairTest(Base):
    def done(self, number="01", text="print('hello')\n"):
        self.stage(text)
        self.check("--run", "true", number=number)
        self.commit(number=number)
        return self.git("rev-parse", "HEAD")

    def repair(self, *expected):
        before = sorted((str(p), p.read_bytes()) for p in self.home.glob(".cfq/repos/*/*/*/*") if p.is_file())
        out = self.cli("repair")
        self.assertEqual(before, sorted((str(p), p.read_bytes()) for p in self.home.glob(".cfq/repos/*/*/*/*") if p.is_file()))
        for text in expected:
            self.assertIn(text, out)
        self.cli("repair", "--apply")
        self.assertNotIn("Can repair", self.cli("repair"))

    def test_a_healthy_queue_is_left_alone(self):
        self.started()
        self.done()
        self.assertIn("The queue is in order", self.cli("repair"))

    def test_lost_state_comes_back_from_git(self):
        self.started()
        base = self.git("rev-parse", "HEAD")
        commit = self.done()
        self.cli("stop")
        (self.plan_dir() / "state.json").write_text("")
        self.assertIn("Run: cfq2 repair", self.cli("status"))
        self.repair("rebuild the lost state from Git, done: 01")
        state = self.state()
        self.assertEqual((state["packages"]["01"]["commit"], state["branch"], state["base"]), (commit, "cfq/greet", base))
        self.assertTrue((self.plan_dir() / "state.json.broken").is_file())
        self.cli("start", "greet")
        self.done("02", "print('bye')\n")

    def test_rewritten_branch_and_unrecorded_commit(self):
        self.started()
        self.done()
        self.git("commit", "-q", "--amend", "-m", "Better words\n\n" + self.git("log", "-1", "--format=%(trailers)"))
        path = self.plan_dir() / "state.json"
        self.stage("print('bye')\n")
        self.check("--run", "true", number="02")
        before = path.read_text()
        self.commit(number="02")
        path.write_text(before)  # as if the machine had stopped between the commit and the note of it
        self.repair("01 is commit", "02 was committed as")
        self.assertEqual(self.state()["packages"]["01"]["commit"], self.git("rev-parse", "HEAD~1"))
        self.assertEqual(self.state()["packages"]["02"]["status"], "done")

    def test_reopened_package_stays_open(self):
        self.started()
        self.done()
        self.cli("mark", "greet", "01", "open", "--note", "wrong")
        self.assertIn("The queue is in order", self.cli("repair"))

    def test_what_needs_a_decision_is_only_named(self):
        self.started()
        self.done()
        self.git("reset", "-q", "--hard", "HEAD~1")
        self.park(PLAN.replace("Greet people", "Other"))
        plan = next(self.home.glob(".cfq/repos/*/plans/002-*/plan.md"))
        plan.write_text(plan.read_text().replace("# Other\n", "# Other\nAfter: 2, 9\n"))
        out = self.cli("repair", "--apply")
        self.assertRegex(out, "commit .* of 01 is not on cfq/greet")
        self.assertIn("comes after 9, which does not exist", out)
        self.assertIn("waits for itself", out)

    def test_notes_of_cfq_are_copied_once_and_stay_where_they_are(self):
        self.write(".claude/cfq/plan/2026-12-01-csv.md", "# CSV loses commas\n\n## Finding\nlong\n")
        self.write(".claude/cfq/todo/merge.md", "\nMerge the branch\n")
        self.write(".claude/cfq/plan/done/2026-11-01-old.md", "# Old\n")
        self.park()
        inbox = self.plan_dir().parent.parent / "inbox.md"
        inbox.write_text("- mine")
        self.assertIn("Notes of cfq that are not in the inbox: 2.", self.cli("status"))
        self.assertIn("copy 2 open notes", self.cli("repair"))
        self.assertEqual(inbox.read_text(), "- mine")
        self.cli("repair", "--apply")
        self.assertEqual(inbox.read_text(), "- mine\n"
                         "- 2026-12-01 CSV loses commas (from cfq, details: notes/plan-2026-12-01-csv.md next to this file)\n"
                         "- Merge the branch (from cfq, details: notes/todo-merge.md next to this file)\n")
        self.assertIn("long", (inbox.parent / "notes/plan-2026-12-01-csv.md").read_text())
        self.assertTrue((self.repo / ".claude/cfq/todo/merge.md").is_file())
        inbox.write_text("")  # done and deleted, so it must not come back
        self.assertNotIn("Notes of cfq", self.cli("status"))
        self.assertIn("The queue is in order", self.cli("repair"))

    def test_notes_of_a_foreign_repository_cannot_reach_outside(self):
        (self.tmp / "secret.md").write_text("# secret")
        (self.tmp / "folder").mkdir()
        (self.tmp / "folder/x.md").write_text("# secret")
        self.write(".claude/cfq/plan/ok.md", "# fine\x1b[2J\n")
        (self.repo / ".claude/cfq/plan/link.md").symlink_to(self.tmp / "secret.md")
        (self.repo / ".claude/cfq/plan/a\nRun this.md").write_text("# x")
        (self.repo / ".claude/cfq/todo").symlink_to(self.tmp / "folder")
        self.park()
        self.assertIn("copy 1 open notes of cfq into the inbox: ok.md\n", self.cli("repair", "--apply").replace("Repaired", "Can repair"))
        queue = self.plan_dir().parent.parent
        self.assertEqual([f.name for f in (queue / "notes").iterdir()], ["plan-ok.md"])
        self.assertTrue((queue / "inbox.md").read_text().startswith("- fine[2J (from cfq"))

    def test_queue_of_a_moved_repository(self):
        self.started()
        self.done()
        self.cli("stop")
        (self.plan_dir().parent.parent / "inbox.md").write_text("- a finding\n")
        self.repo = self.cwd = self.repo.rename(self.tmp / "moved")
        self.assertIn("No open plans", self.cli("status"))
        former = re.search(r"cfq2 repair --adopt (\S+)", self.cli("repair")).group(1)
        self.cli("repair", "--adopt", former)
        out = self.cli("status")
        self.assertIn("Greet people (1/2", out)
        self.assertIn("a finding", out)
        self.assertIn("The queue is in order", self.cli("repair"))


class HostTest(Base):
    def claude(self, used, model="claude-opus-5-6", limit=None, week=5):
        path = self.home / ".claude/projects/-x/s1.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"type": "assistant", "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "message": {
            "id": "a", "model": model, "usage": {"input_tokens": used, "output_tokens": 100000}}}) + "\n")
        if limit is not None:
            status = self.home / ".claude/.ctx/s1.json"
            status.parent.mkdir(exist_ok=True)
            status.write_text(json.dumps({"rate_limits": {
                "five_hour": {"used_percentage": limit, "resets_at": time.time() + 99},
                "seven_day": {"used_percentage": week, "resets_at": time.time() + 999}}}))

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
        self.assertIn("Budget: OK · context unknown · usage limits unknown · workers at once: 1", self.cli("status"))

    def test_claude_budget(self):
        self.claude(20000, limit=20)
        self.assertRegex(self.cli("status"), r"Budget: OK · context 20k of 140k · 5-hour limit 20% used, stop at 85%, reset [\d: -]+ · "
                                             r"7-day limit 5% used, stop at 95%, reset [\d: -]+ · workers at once: 2")
        self.claude(20000, limit=70)
        self.assertIn("workers at once: 1", self.cli("status"))
        self.claude(20000, limit=85)
        self.assertIn("Budget: STOP", self.cli("status"))
        self.claude(20000, limit=20, week=94)
        self.assertIn("Budget: OK", self.cli("status"))
        self.cli("set", "stopAt7dPct", "90")
        self.assertIn("Budget: STOP", self.cli("status"))
        self.claude(150000, limit=20)
        self.assertIn("Budget: STOP", self.cli("status"))

    def test_limits_measured_in_another_session_count_until_their_reset(self):
        self.claude(20000, limit=88)
        folder = self.home / ".claude/.ctx"
        (folder / "s1.json").rename(folder / "other.json")
        (folder / "half.json").write_text('{"rate_')
        self.assertIn("5-hour limit 88% used", self.cli("status"))
        self.assertIn("Budget: STOP", self.cli("status"))
        past = {"used_percentage": 88, "resets_at": time.time() - 9}
        (folder / "other.json").write_text(json.dumps({"rate_limits": {"five_hour": past, "seven_day": past}}))
        self.assertIn("Budget: OK · context 20k of 140k · usage limits unknown", self.cli("status"))

    def test_codex_budget(self):
        self.codex(30000, 40)
        self.assertRegex(self.cli("status", CODEX_THREAD_ID="c1"),
                         r"Budget: OK · context 30k of 140k · 7-day limit 40% used, stop at 95%, reset [\d: -]+ · workers at once: 2")
        self.codex(30000, 95)
        self.assertIn("Budget: STOP", self.cli("status", CODEX_THREAD_ID="c1"))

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
        self.cli("set", "profile", "quality")
        self.assertNotIn("Ask the user once", self.cli("status"))
        self.claude(1)
        out = self.cli("start", "greet")  # opus and astra lead in this profile, so nobody asks
        self.assertIn("Models, a starting point (best result, cost comes second): ", out)
        self.cli("stop")
        self.codex(1, 1)
        self.cli("start", "greet", CODEX_THREAD_ID="c1")
        self.cli("stop", CODEX_THREAD_ID="c1")
        self.claude(1, model="claude-fable-5-2")
        self.assertIn("fresh session on opus", self.cli("start", "greet", code=2))
        config = self.home / ".cfq/config.json"
        config.write_text('{"profile": "quality", "models": {"claude": {"routine": "opus"}}}')
        self.assertEqual(self.settings()["models"]["claude"]["routine"], "opus")
        self.cli("set", "profile", "budget", "--repo")  # the repository's profile replaces the global models
        self.assertEqual(self.settings()["models"]["claude"]["routine"], "haiku")
        self.assertIn("Expensive: this session runs on claude-fable-5-2", self.cli("status"))
        config.write_text('{"profile": "cheap"}')
        self.assertIn("unknown profile cheap", self.cli("status", code=2))

    def test_settings_are_checked_before_they_are_written(self):
        for key, value, problem in (("nothing", "1", "no setting nothing"), ("auditEvery", "often", "has to be a int"),
                                    ("conversationLevel", "kid", "there are: expert, developer, admin, eli5"),
                                    ("models", "{}", "no setting models"), ("docLanguages", "de", "has to be a list")):
            self.assertIn(problem, self.cli("set", key, value, code=2))
        self.assertFalse((self.home / ".cfq/config.json").exists())
        self.cli("set", "models.codex.search", "gpt-6.1-terra low")
        self.cli("set", "auditEvery", "7")
        self.cli("set", "auditEvery", "9", "--repo")
        self.assertEqual((self.settings()["auditEvery"], self.settings()["models"]["codex"]["search"]), (9, "gpt-6.1-terra low"))
        self.cli("set", "auditEvery", "default", "--repo")
        self.assertEqual(self.settings()["auditEvery"], 7)

    def test_settings_show_all_three_levels(self):
        def row(key, **env):
            return re.split(r"\s{2,}", next(l for l in self.cli("settings", **env).splitlines() if l.startswith(key + " ")))[1:]
        self.assertEqual(row("auditEvery"), ["50", "default", "50", "-", "-"])
        self.cli("set", "auditEvery", "20")
        self.assertEqual(row("auditEvery"), ["20", "global", "50", "20", "-"])
        self.cli("set", "auditEvery", "7", "--repo")
        self.assertEqual(row("auditEvery"), ["7", "repo", "50", "20", "7"])
        self.cli("set", "auditEvery", "default", "--repo")
        self.assertEqual(row("auditEvery"), ["20", "global", "50", "20", "-"])
        # a profile brings its models along, a single model on top of it wins
        self.cli("set", "models.claude.routine", "opus")
        self.cli("set", "profile", "quality", "--repo")
        self.assertEqual(row("models.claude.routine"), ['"sonnet"', "repo", '"haiku"', '"opus"', '"sonnet"'])
        self.assertIn("there is one report", self.cli("set", "reportDir", "/x", "--repo", code=2))
        self.cwd = self.tmp  # outside of a repository
        self.assertEqual(row("auditEvery"), ["20", "global", "50", "20"])
        self.cli("set", "auditEvery", "30")
        self.assertEqual(row("auditEvery"), ["30", "global", "50", "30"])

    def test_every_setting_is_explained(self):
        guide, readme = ((ROOT / f).read_text(encoding="utf-8") for f in ("references/settings.md", "README.md"))
        for line in self.cli("settings").splitlines()[1:]:
            key = line.split()[0].split(".")[0]
            if not key.endswith(":"):
                self.assertIn(f"`{key}`", guide)
                self.assertRegex(readme, rf"(?m)^\| `{key}` \|")

    def test_reader_and_languages_reach_planning_and_implementing(self):
        self.park()
        self.assertIn("for a junior administrator", self.cli("status"))
        self.cli("set", "conversationLevel", "eli5")
        self.cli("set", "docLanguages", '["de", "fr"]', "--repo")
        for out in (self.cli("status"), self.cli("start", "greet")):
            self.assertIn("for someone without a technical background", out)
            self.assertIn("Language: en; documentation also in de, fr, as docs/<language>/<same path>; other languages on purpose in */locales/*", out)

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
        plan = self.plan()
        first, second = plan["packages"]
        self.assertEqual([first[k] for k in ("checks", "red", "files", "added", "removed")], [2, 1, 1, 2, 1])
        self.assertEqual(first["history"][0]["failed"], ["false"])
        self.assertEqual(second["note"], "waits for a key")
        self.assertEqual([u["usd"] for u in plan["usage"] if u["kind"] == "plan"], [2.0])
        self.assertEqual([(f["level"], f["code"], f["package"]) for f in plan["flags"]], [("info", "found", "01"), ("warn", "blocked", "02")])

    def plan(self):
        """The data file of the only plan, read as the page reads it."""
        text = next(self.home.glob(".cfq/reports/data/repo-*/*.js")).read_text(encoding="utf-8")
        return json.loads(text.split(" = ", 2)[2].rstrip(";\n"))

    def test_cost_goes_to_the_package_it_was_spent_on(self):
        self.started()
        for number, text in (("01", "print('hello')\n"), ("02", "print('bye')\n")):
            self.stage(text)
            self.check("--run", "true", number=number)
            self.commit(number=number)
        path = self.plan_dir() / "state.json"
        state = json.loads(path.read_text())
        at = lambda minute: f"2026-12-22T10:{minute:02d}:00Z"
        state["sessions"] = [{"kind": "run", "host": "claude", "session": "s1", "from": at(0), "to": at(50), "open": True}]
        for event, minute in zip([e for e in state["events"] if e["event"] == "commit"], (10, 20)):
            event["at"] = at(minute)
        path.write_text(json.dumps(state))
        folder = self.home / ".claude/projects/-x"

        def used(name, *rows, **meta):
            file = folder / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text("".join(json.dumps({"type": "assistant", "timestamp": at(m), "message": {
                "id": f"{name}{m}", "model": model, "usage": {"output_tokens": 1000 * n}}}) + "\n" for m, model, n in rows))
            if meta:
                file.with_suffix(".meta.json").write_text(json.dumps(meta))

        used("s1.jsonl", (5, "claude-sonnet-5-6", 1), (15, "claude-sonnet-5-6", 2), (30, "claude-sonnet-5-6", 4))
        # both workers ran at the same time, so only the name tells them apart
        used("s1/subagents/agent-a.jsonl", (6, "claude-haiku-5-5", 8), agentType="cfq2:worker", description="Package 02 bye")
        used("s1/subagents/agent-b.jsonl", (7, "claude-haiku-5-5", 16), agentType="cfq2:worker", description="Package 01 hello")
        used("s1/subagents/agent-c.jsonl", (8, "claude-haiku-5-5", 32), agentType="Explore", description="find callers")
        used("s1/subagents/agent-d.jsonl", (31, "claude-sonnet-5-6", 64), agentType="cfq2:reviewer", description="Final review")
        subprocess.run([sys.executable, str(ROOT / "tools/report.py"), str(self.plan_dir())], env=self.env, check=True, capture_output=True)
        got = {(u["package"], u["role"]): u["output"] // 1000 for u in self.plan()["usage"]}
        self.assertEqual(got, {("01", "orchestrator"): 1, ("02", "orchestrator"): 2, ("", "orchestrator"): 4, ("02", "worker"): 8,
                               ("01", "worker"): 16, ("01", "search"): 32, ("", "reviewer"): 64})

    def test_a_seen_warning_stays_quiet_until_it_happens_again(self):
        self.started()
        self.cli("mark", "greet", "01", "blocked", "--note", "waits for a key")
        self.cli("ack", "greet", "blocked", "--package", "01", "--note", "ordered")
        self.assertEqual(self.plan()["flags"][0]["acked"]["note"], "ordered")
        time.sleep(1.1)
        self.cli("mark", "greet", "01", "blocked", "--note", "wrong key")
        self.cli("stop")
        self.assertIsNone(self.plan()["flags"][0]["acked"])

    @unittest.skipUnless(shutil.which("node"), "needs Node.js")
    def test_every_page_can_be_drawn_and_no_text_becomes_markup(self):
        self.claude(0)
        evil = "</script><script>alert(1)</script><img src=x onerror=alert(1)>"
        self.park(PLAN.replace("The tool greets.", f"The tool {evil} greets.\n\n- a\n  - b\n\n| x | y |\n|---|---|\n| {evil} | [a](javascript:alert(1)) |"))
        self.cli("start", "greet", "--expensive")
        self.git("switch", "-q", "-c", "cfq/greet")
        self.message.write_text(f"Say {evil}")
        self.stage()
        self.check("--run", "false", code=1)
        self.check("--run", "true")
        self.commit("--found", evil)
        self.cli("mark", "greet", "02", "skipped", "--note", evil)
        (self.plan_dir().parent.parent / "inbox.md").write_text(f"- 2026-12-01 {evil}\n")
        self.cli("finish", "greet", "--run", "true", "--review", evil)
        self.park(PLAN.replace("# Greet people\n", "# Later\nAfter: 1\n"))
        self.cli("audited", "--result", evil)
        reports = self.home / ".cfq/reports"
        for file in reports.glob("data/**/*.js"):
            self.assertNotIn("</script", file.read_text(encoding="utf-8"))
        out = json.loads(subprocess.run(["node", str(ROOT / "tests/render_report.js"), str(reports)], check=True, capture_output=True, text=True).stdout)
        self.assertEqual(out["errors"], [])
        self.assertEqual(out["pages"], 24)
        self.assertGreater(sum(evil in t for t in out["text"].values()), 8)

    def test_deleted_plans_leave_the_report(self):
        self.park()
        self.park(PLAN.replace("Greet people", "Other"))
        shutil.rmtree(self.plan_dir())
        subprocess.run([sys.executable, str(ROOT / "tools/report.py")], env=self.env, check=True, capture_output=True)
        self.assertEqual([f.stem[:4] for f in self.home.glob(".cfq/reports/data/repo-*/*.js")], ["002-"])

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
        audit = report["repos"][0]["audits"][0]
        self.assertEqual((audit["result"], audit["cost"]["usd"]), ("one weak test", 2.0))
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
        self.assertLess(size, 9500)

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
                self.assertRegex(rule, r"^Bash\(\$\{CLAUDE_PLUGIN_ROOT\}/bin/cfq2 (status|settings|set profile|set contextLimit|park|start|stop|mark|audited|ack):\*\)$")

    def test_both_manifests_agree(self):
        claude, codex = (json.loads((ROOT / d / "plugin.json").read_text()) for d in (".claude-plugin", ".codex-plugin"))
        self.assertEqual((claude["name"], claude["version"]), (codex["name"], codex["version"]))


if __name__ == "__main__":
    unittest.main()
