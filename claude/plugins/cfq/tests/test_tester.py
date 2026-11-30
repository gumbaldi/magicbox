import json
import unittest

from cfq_testlib import CfqTestCase, write_status

PHASE = """# Phase A

## Summary

Build the feature.

## Changes

1. Write `feature.txt`.
   - It holds one line.
2. Stage the file.

## Verification

```bash
python3 -c "print(1)"
```

Expected: prints 1.
"""

COMMAND = 'python3 -c "print(1)"'


class TesterTest(CfqTestCase):
    """`tester brief|report|verdict`: what the checker gets, how its result is stored and what
    follows from it."""

    def setUp(self):
        super().setUp()
        self.repo = self.make_repo("testerrepo")
        self.batch_dir = self.repo / ".claude" / "cfq" / "impl" / "001-2026-01-01-x"
        self.batch_dir.mkdir(parents=True)
        self.phase_file = self.batch_dir / "01-a.md"
        self.phase_file.write_text(PHASE)
        write_status(self.batch_dir)
        self.brief_file = self.batch_dir / ".tester-brief.json"
        self.report_file = self.batch_dir / ".tester-report.json"
        self.state_file = self.batch_dir / ".tester-state.json"
        self.commit_file = self.batch_dir / ".worker-commit.json"
        self._stage("feature.txt")
        self._worker_brief("haiku")
        self.commit_file.write_text(json.dumps(
            {"phase": "01-a", "message": "Build\n", "tree": self._tree()}))

    # ---- fixtures --------------------------------------------------------------------------

    def _git(self, *args):
        return self.run_clean("git", *args, cwd=self.repo, check=True).stdout.strip()

    def _stage(self, filename):
        (self.repo / filename).write_text("built\n")
        self._git("add", filename)

    def _tree(self):
        return self._git("write-tree")

    def _worker_brief(self, model, phase_file=None):
        (self.batch_dir / ".worker-brief.json").write_text(json.dumps({
            "phaseFile": str(phase_file or self.phase_file), "model": model,
            "baseCommit": self._git("rev-parse", "HEAD"),
        }))

    # ---- calls -----------------------------------------------------------------------------

    def _tester(self, *args, env=None):
        return self.run_cfq("tester", *args, env=env)

    def _brief(self):
        proc = self._tester("brief", str(self.batch_dir))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return self.json_out(proc)

    def _report(self, verdict="pass", ok=True, found=True, **overrides):
        report = {
            "phase": "01-a", "verdict": verdict,
            "checks": [{"command": COMMAND, "expected": "prints 1.", "observed": "2", "ok": ok}],
            "steps": [
                {"step": 1, "found": True, "evidence": "feature.txt"},
                {"step": 2, "found": found, "evidence": "index is empty"},
            ],
            **overrides,
        }
        source = self._repos_dir / "report-in.json"
        source.write_text(json.dumps(report))
        return self._tester("report", str(self.batch_dir), str(source))

    def _fail_report(self):
        proc = self._report("fail", ok=False, found=False)
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def _verdict(self):
        proc = self._tester("verdict", str(self.batch_dir))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = self.json_out(proc)
        self.assertEqual([e["label"] for e in result["statusLines"]], ["Tester"])
        self.assert_status_lines_shape(result["statusLines"])
        return result

    def _state(self):
        return json.loads(self.state_file.read_text())

    def _assert_error(self, proc, status):
        self.assertEqual(proc.returncode, 1, proc.stdout)
        error = json.loads(proc.stderr)
        self.assertEqual(error["status"], status)
        return error

    # ---- brief -----------------------------------------------------------------------------

    def test_brief_writes_the_checklist(self):
        out = self._brief()
        self.assertEqual(
            (out["status"], out["model"], out["effort"], out["round"]), ("OK", "haiku", "high", 1))
        self.assertEqual(out["briefFile"], str(self.brief_file))
        self.assertIn(str(self.brief_file), out["prompt"])
        brief = json.loads(self.brief_file.read_text())
        self.assertEqual(brief["verifications"], [{"command": COMMAND, "expected": "prints 1."}])
        self.assertEqual(brief["steps"], [
            {"step": 1, "lead": "Write `feature.txt`."},
            {"step": 2, "lead": "Stage the file."},
        ])
        self.assertEqual(
            (brief["status"], brief["phase"], brief["round"], brief["diffCommand"]),
            ("OK", "01-a", 1, "git diff --cached"))
        self.assertEqual(brief["tree"], self._tree())
        self.assertEqual(brief["phaseFile"], str(self.phase_file))
        self.assertTrue(brief["commands"]["testerReport"].endswith(
            f"/bin/cfq tester report {self.batch_dir} <report-json-file>"))
        self.assertEqual(self._state(), {
            "rounds": 0, "testerFailures": 0, "verdict": None, "workerModel": "haiku"})

    def test_brief_joins_a_block_and_leaves_a_missing_expectation_empty(self):
        self.phase_file.write_text(
            "# A\n\n## Verification\n\n```bash\none\ntwo\n```\n\n```\nthree\n```\n\n"
            "Expected: three runs.\n")
        self._brief()
        self.assertEqual(json.loads(self.brief_file.read_text())["verifications"], [
            {"command": "one\ntwo", "expected": ""},
            {"command": "three", "expected": "three runs."},
        ])

    def test_brief_removes_an_earlier_report(self):
        self.report_file.write_text("{}")
        self._brief()
        self.assertFalse(self.report_file.exists())

    def test_brief_with_the_tester_off_writes_nothing(self):
        proc = self._tester("brief", str(self.batch_dir), env={"CFQ_TESTER_MODEL": "off"})
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self.json_out(proc), {"status": "TESTER_OFF"})
        self.assertFalse(self.brief_file.exists())
        self.assertFalse(self.state_file.exists())

    def test_brief_without_a_handover_fails(self):
        self.commit_file.unlink()
        self._assert_error(self._tester("brief", str(self.batch_dir)), "NO_HANDOVER")
        self.assertFalse(self.brief_file.exists())

    # ---- report ----------------------------------------------------------------------------

    def test_report_stores_a_fail_report(self):
        self._fail_report()
        stored = json.loads(self.report_file.read_text())
        self.assertEqual(stored["verdict"], "fail")
        self.assertIs(stored["treeChanged"], False)

    def test_report_refuses_a_pass_with_a_failed_check_or_a_missing_step(self):
        for kwargs in ({"ok": False}, {"found": False}):
            error = self._assert_error(self._report("pass", **kwargs), "MALFORMED_REPORT")
            self.assertEqual(error["detail"], "pass with a failed check or a missing step")
        self.assertFalse(self.report_file.exists())

    def test_report_refuses_a_wrong_shape(self):
        check = {"command": "c", "expected": "e", "observed": "o", "ok": "yes"}
        for overrides in (
            {"checks": None}, {"checks": [check]}, {"verdict": "maybe"}, {"phase": " "},
            {"steps": [{"step": "1", "found": True, "evidence": "e"}]},
        ):
            with self.subTest(overrides=overrides):
                self._assert_error(self._report(**overrides), "MALFORMED_REPORT")
        source = self._repos_dir / "broken.json"
        source.write_text("{")
        self._assert_error(
            self._tester("report", str(self.batch_dir), str(source)), "MALFORMED_REPORT")
        self.assertFalse(self.report_file.exists())

    def test_report_notices_a_changed_staged_tree(self):
        self._stage("extra.txt")
        proc = self._report()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIs(self.json_out(proc)["treeChanged"], True)
        self.assertIs(json.loads(self.report_file.read_text())["treeChanged"], True)

    # ---- verdict ---------------------------------------------------------------------------

    def test_verdict_pass_commits(self):
        self._brief()
        self._report()
        self.assertEqual(self._verdict()["verdict"], "COMMIT")
        self.assertEqual(self._state()["verdict"], "pass")
        self.assertFalse(self.report_file.exists())

    def test_verdict_gives_one_fix_round_then_escalates(self):
        self._brief()
        self._fail_report()
        first = self._verdict()
        self.assertEqual(first["verdict"], "FIX")
        self.assertEqual(first["findings"], [
            f"check failed: {COMMAND} — expected prints 1., observed 2",
            "step 2 not found: index is empty",
        ])
        self.assertEqual(self._state()["rounds"], 1)
        self.assertEqual(self._brief()["round"], 2)
        self._fail_report()
        self.assertEqual(self._verdict()["verdict"], "ESCALATE")
        self.assertEqual(self._state()["verdict"], "fail")

    def test_verdict_retries_a_failed_tester_once_then_asks(self):
        self._brief()
        self.assertEqual(self._verdict()["verdict"], "RETRY")
        self.assertEqual(self._state()["testerFailures"], 1)
        second = self._verdict()
        self.assertEqual(second["verdict"], "ASK")
        self.assertIn("01-a", second["question"])
        self.assertEqual(self._state()["verdict"], "unavailable")

    def test_verdict_counts_a_changed_tree_or_a_broken_report_as_tester_failure(self):
        self._brief()
        self._stage("extra.txt")
        self._report()
        self.assertEqual(self._verdict()["verdict"], "RETRY")
        self.report_file.write_text("{")
        self.assertEqual(self._verdict()["verdict"], "ASK")
        self.assertFalse(self.report_file.exists())

    def test_a_new_worker_model_gets_its_own_fix_round(self):
        self._brief()
        self._verdict()
        self._fail_report()
        self.assertEqual(self._verdict()["verdict"], "FIX")
        self._worker_brief("sonnet")
        self.assertEqual(self._brief()["round"], 1)
        self.assertEqual(self._state(), {
            "rounds": 0, "testerFailures": 1, "verdict": None, "workerModel": "sonnet"})
        self._fail_report()
        self.assertEqual(self._verdict()["verdict"], "FIX")

    def test_another_phase_starts_with_a_fresh_state(self):
        self._brief()
        self._verdict()
        self._fail_report()
        self._verdict()
        other = self.batch_dir / "02-b.md"
        other.write_text(PHASE)
        self._worker_brief("haiku", phase_file=other)
        self._brief()
        self.assertEqual(self._state(), {
            "rounds": 0, "testerFailures": 0, "verdict": None, "workerModel": "haiku"})

    def test_verdict_without_a_briefing_fails(self):
        self._assert_error(self._tester("verdict", str(self.batch_dir)), "NO_HANDOVER")


if __name__ == "__main__":
    unittest.main()
