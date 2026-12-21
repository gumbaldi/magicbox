import json
import pathlib
import unittest

from cfq_testlib import CfqTestCase, write_status
from cfq_lib import left_out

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

LEFT_OUT_PHASE = """# Phase B

## Summary

Build the feature.

## Changes

1. Write `feature.txt`.
2. Add a line to `CLAUDE.md` under the Notes heading.
3. Update `sub/CLAUDE.md` with the new rule.

## Verification

```bash
python3 -c "print(1)"
```

Expected: prints 1.

```bash
grep -c needle CLAUDE.md
```

Expected: prints 1.
"""

# Step 2 names no path of its own; the tests give the edit an unrelated path, so only the
# step number can tie them together.
NO_PATH_PHASE = LEFT_OUT_PHASE.replace(
    "2. Add a line to `CLAUDE.md` under the Notes heading.",
    "2. In the plugin's `CLAUDE.md`, add a line.")

GREP_COMMAND = "grep -c needle CLAUDE.md"

LEAN_PHASE = """# Phase L

## Summary

Lean phase, filled in.

## Goal

Feature exists.

## Acceptance

- An empty tree -> write feature.txt -> the file holds one line
- A staged tree -> run the check -> it prints 1

## Changes

1. Write `feature.txt`.
2. Stage the file.
3. Run the check.

## Verification

```bash
python3 -c "print(1)"
```

Expected: prints 1.
"""

RED_COMMAND = "red-at-HEAD: python3 -m unittest tests.test_x"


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

    def test_tester_brief_carries_the_conversation_level(self):
        self._brief()
        self.assertEqual(json.loads(self.brief_file.read_text())["conversationLevel"], "admin")

        d = self.repo / ".claude" / "cfq"
        d.mkdir(parents=True, exist_ok=True)
        (d / "settings.json").write_text(json.dumps({"conversationLevel": "developer"}))
        self._brief()
        self.assertEqual(json.loads(self.brief_file.read_text())["conversationLevel"], "developer")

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
            "rounds": 0, "testerFailures": 0, "verdict": None, "workerModel": "haiku",
            "rejectedReports": 0, "fixRounds": 0})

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

    def _left_out_worker_report(self, path=None, raw=None, step=None, phase=None):
        """A phase with three steps and two verifications, and a worker report that left a
        `CLAUDE.md` edit out (`raw` replaces the report's text, `step` adds the step number,
        `phase` replaces the phase text)."""
        self.phase_file.write_text(phase or LEFT_OUT_PHASE)
        edit_path = path or f"{self.repo.resolve()}/CLAUDE.md"
        step_piece = f" — step: {step}" if step is not None else ""
        report = {
            "deviations": [
                f"CLAUDE.md edit left out: {edit_path} — where: the Notes heading{step_piece} — "
                "old: none — new: a line",
                "an unrelated deviation",
            ],
            "checks": [
                {"check": GREP_COMMAND, "status": "skipped", "attempted": "ran it",
                 "reason": "depends on the left-out CLAUDE.md edit: file unchanged"},
                {"check": COMMAND, "status": "ran", "result": "prints 1"},
            ],
        }
        (self.batch_dir / ".worker-report.json").write_text(
            raw if raw is not None else json.dumps(report))
        return edit_path

    def _brief_json(self):
        self._brief()
        return json.loads(self.brief_file.read_text())

    def _step(self, number):
        leads = {
            1: "Write `feature.txt`.",
            2: "Add a line to `CLAUDE.md` under the Notes heading.",
            3: "Update `sub/CLAUDE.md` with the new rule.",
        }
        return {"step": number, "lead": leads[number]}

    def test_brief_exempts_left_out_step_and_check(self):
        edit_path = self._left_out_worker_report()
        brief = self._brief_json()
        self.assertEqual(brief["steps"], [self._step(1), self._step(3)])
        self.assertEqual(brief["exempt"], [{**self._step(2), "path": edit_path}])
        self.assertEqual(brief["verifications"], [{"command": COMMAND, "expected": "prints 1."}])
        self.assertEqual(
            brief["exemptChecks"], [{"command": GREP_COMMAND, "expected": "prints 1."}])
        self.assertEqual(brief["leftOut"], [{"path": edit_path, "where": "the Notes heading"}])

    def test_brief_exempts_a_left_out_step_named_by_number(self):
        edit_path = self._left_out_worker_report(
            path=f"{self.repo.resolve()}/docs/OTHER.md", step=2, phase=NO_PATH_PHASE)
        brief = self._brief_json()
        lead = "In the plugin's `CLAUDE.md`, add a line."
        self.assertEqual(brief["exempt"], [{"step": 2, "lead": lead, "path": edit_path}])
        self.assertEqual([s["step"] for s in brief["steps"]], [1, 3])

    def test_brief_ignores_a_step_number_that_does_not_exist(self):
        self._left_out_worker_report(
            path=f"{self.repo.resolve()}/docs/OTHER.md", step=9, phase=NO_PATH_PHASE)
        brief = self._brief_json()
        self.assertEqual(brief["exempt"], [])
        self.assertEqual([s["step"] for s in brief["steps"]], [1, 2, 3])

    def test_parse_deviation_reads_the_step_number(self):
        text = ("CLAUDE.md edit left out: /r/CLAUDE.md — where: Notes — step: 2 — old: none — "
                "new: a — step: 7")
        self.assertEqual(
            left_out.parse_deviation(text), {"path": "/r/CLAUDE.md", "where": "Notes", "step": 2})
        without = "CLAUDE.md edit left out: /r/CLAUDE.md — where: Notes — old: none — new: a"
        self.assertIsNone(left_out.parse_deviation(without)["step"])

    def test_brief_path_boundary(self):
        self._left_out_worker_report()
        brief = self._brief_json()
        self.assertIn(3, [s["step"] for s in brief["steps"]])
        self.assertNotIn(3, [s["step"] for s in brief["exempt"]])

    def test_brief_without_worker_report_is_unchanged(self):
        self.phase_file.write_text(LEFT_OUT_PHASE)
        brief = self._brief_json()
        self.assertEqual((brief["exempt"], brief["exemptChecks"], brief["leftOut"]), ([], [], []))
        self.assertEqual(brief["steps"], [self._step(1), self._step(2), self._step(3)])
        self.assertEqual(len(brief["verifications"]), 2)

    def test_brief_with_unreadable_worker_report_is_unchanged(self):
        self._left_out_worker_report(raw="not json")
        brief = self._brief_json()
        self.assertEqual((brief["exempt"], brief["exemptChecks"], brief["leftOut"]), ([], [], []))
        self.assertEqual(brief["steps"], [self._step(1), self._step(2), self._step(3)])
        self.assertEqual(len(brief["verifications"]), 2)

    def test_brief_unmatched_edit_exempts_nothing(self):
        edit_path = self._left_out_worker_report(path=f"{self.repo.resolve()}/docs/OTHER.md")
        brief = self._brief_json()
        self.assertEqual(brief["leftOut"], [{"path": edit_path, "where": "the Notes heading"}])
        self.assertEqual(brief["exempt"], [])
        self.assertEqual(brief["steps"], [self._step(1), self._step(2), self._step(3)])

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

    # ---- report coverage -------------------------------------------------------------------

    def _steps(self, *numbers):
        return [{"step": n, "found": True, "evidence": "e"} for n in numbers]

    def _rejected(self):
        return self._state()["rejectedReports"]

    def test_empty_pass_is_rejected(self):
        self._brief()
        error = self._assert_error(
            self._report("pass", checks=[], steps=[]), "MALFORMED_REPORT")
        self.assertIn("steps must report exactly the briefed steps [1, 2], got []", error["detail"])
        self.assertFalse(self.report_file.exists())
        self.assertEqual(self._rejected(), 1)

    def test_complete_pass_is_stored(self):
        self._brief()
        proc = self._report()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(self.report_file.exists())
        self.assertEqual(self._rejected(), 0)

    def test_extra_checks_are_allowed(self):
        self._brief()
        check = {"command": "true", "expected": "", "observed": "", "ok": True}
        proc = self._report(checks=[check, {**check, "command": COMMAND}])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(self.report_file.exists())

    def test_too_few_checks_are_rejected(self):
        self._brief()
        error = self._assert_error(self._report(checks=[]), "MALFORMED_REPORT")
        self.assertIn("checks", error["detail"])
        self.assertEqual(self._rejected(), 1)

    def test_missing_duplicate_and_unknown_steps_are_rejected(self):
        self._brief()
        for numbers in ((1,), (1, 1), (1, 3)):
            with self.subTest(steps=numbers):
                self._assert_error(
                    self._report(steps=self._steps(*numbers)), "MALFORMED_REPORT")
        self.assertFalse(self.report_file.exists())
        self.assertEqual(self._rejected(), 3)

    def test_fail_without_a_finding_is_rejected(self):
        self._brief()
        error = self._assert_error(self._report("fail"), "MALFORMED_REPORT")
        self.assertIn("fail", error["detail"])
        self.assertEqual(self._rejected(), 1)

    def test_fail_with_a_failed_check_is_stored(self):
        self._brief()
        proc = self._report("fail", ok=False)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(self.report_file.read_text())["verdict"], "fail")
        self.assertEqual(self._rejected(), 0)

    def test_exempt_steps_are_not_required(self):
        self._left_out_worker_report()
        self.phase_file.write_text(LEFT_OUT_PHASE)
        brief = self._brief_json()
        self.assertEqual([s["step"] for s in brief["steps"]], [1, 3])
        proc = self._report(steps=self._steps(1, 3))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(self.report_file.exists())
        self._assert_error(self._report(steps=self._steps(1)), "MALFORMED_REPORT")
        self.assertEqual(self._rejected(), 1)

    def test_strict_off_keeps_the_old_shape_check(self):
        self._brief()
        self.run_cfq(
            "settings", "set", "--repo", str(self.repo), "testerStrictReport", "false", check=True)
        proc = self._report("pass", checks=[], steps=[])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(self.report_file.exists())
        self.assertEqual(self._rejected(), 0)

    # ---- red at HEAD and acceptance --------------------------------------------------------

    def _stage_test_file(self):
        path = self.repo / "tests" / "test_x.py"
        path.parent.mkdir(exist_ok=True)
        path.write_text("pass\n")
        self._git("add", "tests/test_x.py")
        self.commit_file.write_text(json.dumps(
            {"phase": "01-a", "message": "Build\n", "tree": self._tree()}))

    def _red_check(self, ok=True, observed="1 failed at HEAD"):
        return {"command": RED_COMMAND, "expected": "a test fails at HEAD",
                "observed": observed, "ok": ok}

    def _plain_check(self):
        return {"command": COMMAND, "expected": "prints 1.", "observed": "1", "ok": True}

    def test_brief_names_a_staged_test_file_and_requires_red_at_head(self):
        self._stage_test_file()
        brief = self._brief_json()
        self.assertEqual(brief["redAtHead"], {
            "testFiles": ["tests/test_x.py"], "exempt": None, "required": True})

    def test_brief_exempts_a_phase_without_behaviour_change(self):
        self._stage_test_file()
        self.phase_file.write_text(
            PHASE.replace("Expected: prints 1.", "Expected: prints 1.\n\nNo behaviour change: docs only"))
        brief = self._brief_json()
        self.assertEqual(brief["redAtHead"]["exempt"], "docs only")
        self.assertFalse(brief["redAtHead"]["required"])
        self.assertEqual(brief["redAtHead"]["testFiles"], ["tests/test_x.py"])

    def test_brief_without_a_staged_test_file_requires_nothing(self):
        brief = self._brief_json()
        self.assertEqual(brief["redAtHead"], {"testFiles": [], "exempt": None, "required": False})

    def test_brief_recognises_test_file_name_patterns(self):
        for name in ("test_a.py", "a_test.go", "a.test.js", "a.spec.ts", "tests/a.txt",
                     "src/__tests__/a.js", "spec/a.rb"):
            with self.subTest(name=name):
                path = self.repo / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("x\n")
                self._git("add", name)
                self.assertIn(name, self._brief_json()["redAtHead"]["testFiles"])
                self._git("reset", "-q", "--", name)
        self.assertEqual(self._brief_json()["redAtHead"]["testFiles"], [])

    def test_required_red_at_head_check_is_demanded_under_strict_report(self):
        self._stage_test_file()
        self._brief()
        error = self._assert_error(self._report(), "MALFORMED_REPORT")
        self.assertIn("red-at-HEAD", error["detail"])
        self.assertEqual(self._rejected(), 1)
        proc = self._report(checks=[self._plain_check(), self._red_check()])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(self.report_file.exists())

    def test_unavailable_red_at_head_is_an_ordinary_passing_check(self):
        self._stage_test_file()
        self._brief()
        check = self._red_check(observed="unavailable: HEAD has no test runner")
        proc = self._report(checks=[self._plain_check(), check])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self._verdict()["verdict"], "COMMIT")

    def test_exempt_phase_needs_no_red_at_head_check(self):
        self._stage_test_file()
        self.phase_file.write_text(
            PHASE.replace("Expected: prints 1.", "Expected: prints 1.\n\nNo behaviour change: docs only"))
        self._brief()
        proc = self._report()
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_failed_red_at_head_check_is_a_finding(self):
        self._stage_test_file()
        self._brief()
        proc = self._report(
            "fail", checks=[self._plain_check(), self._red_check(False, "all tests pass at HEAD")])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = self._verdict()
        self.assertEqual(result["verdict"], "FIX")
        self.assertEqual(result["findings"], [
            f"check failed: {RED_COMMAND} — expected a test fails at HEAD, observed all tests pass at HEAD"])

    def test_lean_acceptance_bullets_become_steps_after_the_changes_steps(self):
        self.phase_file.write_text(LEAN_PHASE)
        steps = self._brief_json()["steps"]
        self.assertEqual([s["step"] for s in steps], [1, 2, 3, 4, 5])
        self.assertFalse(any(s["lead"].startswith("Acceptance: ") for s in steps[:3]))
        self.assertEqual(
            [s["lead"] for s in steps[3:]],
            ["Acceptance: An empty tree -> write feature.txt -> the file holds one line",
             "Acceptance: A staged tree -> run the check -> it prints 1"])

    def test_detailed_phase_has_no_acceptance_steps(self):
        steps = self._brief_json()["steps"]
        self.assertEqual([s["step"] for s in steps], [1, 2])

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

    def test_verdict_retries_a_failed_tester_once_then_commits(self):
        self._brief()
        self.assertEqual(self._verdict()["verdict"], "RETRY")
        self.assertEqual(self._state()["testerFailures"], 1)
        second = self._verdict()
        self.assertEqual(second["verdict"], "COMMIT")
        self.assertNotIn("question", second)
        self.assertEqual(second["statusLines"][0]["icon"], "warn")
        self.assertEqual(second["statusLines"][0]["detail"], "unavailable twice · committing unchecked")
        self.assertEqual(self._state()["verdict"], "unavailable")

    def test_verdict_counts_a_changed_tree_or_a_broken_report_as_tester_failure(self):
        self._brief()
        self._stage("extra.txt")
        self._report()
        self.assertEqual(self._verdict()["verdict"], "RETRY")
        self.report_file.write_text("{")
        self.assertEqual(self._verdict()["verdict"], "COMMIT")
        self.assertFalse(self.report_file.exists())

    def test_a_new_worker_model_gets_its_own_fix_round(self):
        self._brief()
        self._verdict()
        self._fail_report()
        self.assertEqual(self._verdict()["verdict"], "FIX")
        self._worker_brief("sonnet")
        self.assertEqual(self._brief()["round"], 1)
        self.assertEqual(self._state(), {
            "rounds": 0, "testerFailures": 1, "verdict": None, "workerModel": "sonnet",
            "rejectedReports": 0, "fixRounds": 1})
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
            "rounds": 0, "testerFailures": 0, "verdict": None, "workerModel": "haiku",
            "rejectedReports": 0, "fixRounds": 0})

    def test_verdict_without_a_briefing_fails(self):
        self._assert_error(self._tester("verdict", str(self.batch_dir)), "NO_HANDOVER")

    # ---- plan errors and the decision round --------------------------------------------------

    PROOF = "same 3 hits at HEAD, none in an affected file"

    def _proven_check(self, **extra):
        return [{
            "command": COMMAND, "expected": "prints 1.", "observed": "2", "ok": False,
            "planError": self.PROOF, **extra,
        }]

    def test_report_accepts_a_plan_error_with_proof(self):
        self._brief()
        proc = self._report("plan-error", checks=self._proven_check())
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(self.report_file.read_text())["verdict"], "plan-error")

    def test_report_refuses_a_plan_error_without_proof(self):
        self._brief()
        check = self._proven_check()
        del check[0]["planError"]
        self._assert_error(self._report("plan-error", checks=check), "MALFORMED_REPORT")
        check[0]["planError"] = ""
        self._assert_error(self._report("plan-error", checks=check), "MALFORMED_REPORT")
        self.assertFalse(self.report_file.exists())

    def test_report_refuses_a_plan_error_with_an_unproven_failure(self):
        self._brief()
        self._assert_error(
            self._report("plan-error", found=False, checks=self._proven_check()),
            "MALFORMED_REPORT")

    def test_report_refuses_a_plan_error_on_a_passing_item(self):
        self._brief()
        checks = [{
            "command": COMMAND, "expected": "prints 1.", "observed": "1", "ok": True,
            "planError": self.PROOF,
        }]
        self._assert_error(self._report("fail", found=False, checks=checks), "MALFORMED_REPORT")

    def test_verdict_commits_a_plan_error_and_records_it(self):
        self._brief()
        self._report("plan-error", checks=self._proven_check())
        result = self._verdict()
        expected = [{"item": "check: " + COMMAND, "proof": self.PROOF}]
        self.assertEqual(result["verdict"], "COMMIT")
        self.assertEqual(result["planErrors"], expected)
        self.assertEqual(result["statusLines"][0]["icon"], "warn")
        self.assertEqual(result["statusLines"][0]["detail"], "plan error · 1 proven · committing")
        self.assertEqual(self._state()["verdict"], "plan-error")
        self.assertEqual(self._state()["planErrors"], expected)

    def test_fail_with_a_proven_and_a_real_failure_lists_only_the_real_one(self):
        self._brief()
        proc = self._report("fail", found=False, checks=self._proven_check())
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = self._verdict()
        self.assertEqual(result["verdict"], "FIX")
        self.assertEqual(result["findings"], ["step 2 not found: index is empty"])
        self.assertEqual(result["planErrors"], [{"item": "check: " + COMMAND, "proof": self.PROOF}])

    def test_verdict_asks_after_the_escalation_round(self):
        results = []
        for _ in range(3):
            self._brief()
            self._fail_report()
            results.append(self._verdict())
        self.assertEqual([r["verdict"] for r in results], ["FIX", "ESCALATE", "ASK"])
        self.assertEqual(results[2]["findings"], results[0]["findings"])
        self.assertEqual(results[2]["statusLines"][0]["icon"], "warn")
        self.assertEqual(results[2]["statusLines"][0]["detail"], "2 findings after the decision round")
        self.assertEqual(self._state()["escalated"], 1)
        self.assertEqual(self._state()["verdict"], "fail")

    def test_fix_rounds_count_every_failing_report(self):
        results = []
        for _ in range(3):
            self._brief()
            self._fail_report()
            results.append(self._verdict()["verdict"])
        self.assertEqual(results, ["FIX", "ESCALATE", "ASK"])
        # the counter is read after each verdict; the last one is 3
        self.assertEqual(self._state()["fixRounds"], 3)

    def test_fix_rounds_grow_by_one_per_failing_report(self):
        counts = []
        for _ in range(3):
            self._brief()
            self._fail_report()
            self._verdict()
            counts.append(self._state()["fixRounds"])
        self.assertEqual(counts, [1, 2, 3])

    def test_a_passing_report_leaves_fix_rounds_alone(self):
        self._brief()
        self._fail_report()
        self.assertEqual(self._verdict()["verdict"], "FIX")
        self._brief()
        self._report()
        self.assertEqual(self._verdict()["verdict"], "COMMIT")
        self.assertEqual(self._state()["fixRounds"], 1)

    def test_a_new_worker_model_resets_rounds_but_not_fix_rounds(self):
        self._brief()
        self._fail_report()
        self.assertEqual(self._verdict()["verdict"], "FIX")
        self._worker_brief("sonnet")
        self._brief()
        self.assertEqual(self._state()["rounds"], 0)
        self.assertEqual(self._state()["fixRounds"], 1)

    def test_an_older_state_gets_fix_rounds_zero(self):
        self._brief()
        state = self._state()
        del state["fixRounds"]
        self.state_file.write_text(json.dumps(state))
        self._brief()
        self.assertEqual(self._state()["fixRounds"], 0)

    def test_a_new_worker_model_resets_the_escalation(self):
        for expected in ("FIX", "ESCALATE"):
            self._brief()
            self._fail_report()
            self.assertEqual(self._verdict()["verdict"], expected)
        self._worker_brief("sonnet")
        self._brief()
        self.assertEqual(self._state()["rounds"], 0)
        self.assertNotIn("escalated", self._state())
        self._fail_report()
        self.assertEqual(self._verdict()["verdict"], "FIX")

    # ---- follow-ups --------------------------------------------------------------------------

    def _follow_ups(self):
        return sorted((self.repo / ".claude" / "cfq" / "plan").glob("*-follow-ups-*.md"))

    def _assert_noted(self, result, *needles):
        (entry,) = self._follow_ups()
        self.assertEqual(result["statusLines"][0]["sub"], [f"noted for follow-up: {entry}"])
        text = entry.read_text()
        for needle in needles:
            self.assertIn(needle, text)

    def test_an_unchecked_commit_is_noted(self):
        self._brief()
        self.assertEqual(self._verdict()["verdict"], "RETRY")
        self.assertEqual(self._follow_ups(), [])
        result = self._verdict()
        self.assertEqual(result["verdict"], "COMMIT")
        self._assert_noted(
            result, "- Phase 01-a: the automatic check of this phase did not run, so it was "
            "committed unchecked. Check the result by hand.")

    def test_a_plan_error_is_noted(self):
        self._brief()
        self._report("plan-error", checks=self._proven_check())
        self._assert_noted(
            self._verdict(),
            f"- Phase 01-a: a planned check or step was wrong in the plan: check: {COMMAND} — "
            f"{self.PROOF}. Look whether the underlying problem needs a fix.")

    def test_a_flaky_check_is_noted_once_the_phase_is_committed(self):
        flaky = [{"command": COMMAND, "expected": "prints 1.",
                  "observed": "flaky: first run timed out", "ok": True}]
        self._brief()
        self._report("fail", found=False, checks=flaky)
        self.assertEqual(self._verdict()["verdict"], "FIX")
        self.assertEqual(self._follow_ups(), [])
        self._brief()
        self._report()
        self._assert_noted(
            self._verdict(),
            f"- Phase 01-a: this check failed once and passed on the second run: {COMMAND}. "
            "Make it reliable.")

    def test_a_clean_pass_writes_no_follow_up(self):
        self._brief()
        self._report()
        result = self._verdict()
        self.assertEqual(result["statusLines"][0]["sub"], [])
        self.assertEqual(self._follow_ups(), [])

    def test_a_failed_follow_up_write_keeps_the_verdict(self):
        (self.repo / ".claude" / "cfq" / "plan").write_text("not a directory\n")
        self._brief()
        self._report("plan-error", checks=self._proven_check())
        result = self._verdict()
        self.assertEqual(result["verdict"], "COMMIT")
        (sub,) = result["statusLines"][0]["sub"]
        self.assertIn("note followup failed", sub)

    def test_tester_agent_forbids_pattern_based_kills(self):
        path = pathlib.Path(__file__).resolve().parents[1] / "agents" / "cfq-phase-tester.md"
        text = path.read_text()
        self.assertIn("never stop a process by pattern", text.lower())
        self.assertIn("pkill", text)


if __name__ == "__main__":
    unittest.main()
