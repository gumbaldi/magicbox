"""Self-test for scripts/cfq_worker.py (the orchestrator's `worker brief` / `worker verdict`
deterministic spine, batch 020 phase 02).

Synthetic minimal batch fixtures in the style of test_brief_park.py, not a copy of a real batch
tree.
"""

import argparse
import contextlib
import io
import json
import os
import pathlib
import subprocess
import sys
import textwrap
import unittest
from unittest import mock

from cfq_testlib import CFQ_BIN, CfqTestCase, PhaseDirsStatus, write_status

import cfq_worker  # noqa: E402
from cfq_brief import parse_phase_body, phase_num, render_phase  # noqa: E402

PHASE = textwrap.dedent("""\
    # Some phase

    ## Size

    M

    ## Context

    First context line.
    Second context line.

    ## Affected Files

    - `/tmp/example/foo.py`

    ## Changes

    1. First step of the phase.
    2. Second step of the phase.

    ## Verification

    ```bash
    echo done
    ```
    """)

PHASE_NO_SIZE = textwrap.dedent("""\
    # Sizeless phase

    ## Affected Files

    - `/tmp/example/only.py`
    """)


class WorkerBriefTest(PhaseDirsStatus, CfqTestCase):
    def setUp(self):
        super().setUp()
        self.repo = self.make_repo("workerrepo")
        self.batch_dir = self.repo / ".claude/cfq/impl/2026-01-01-workerbatch"
        self.batch_dir.mkdir(parents=True)
        (self.batch_dir / "02-something.md").write_text(PHASE)
        (self.batch_dir / ".batch-context.md").write_text("# Batch Context\n")

    def _brief(self, phase, home=None):
        return self.run_cfq(
            "worker", "brief", str(self.batch_dir), "--phase", phase,
            home=(home or self.home),
        )

    def _file(self):
        return json.loads((self.batch_dir / ".worker-brief.json").read_text())

    def _brief_file(self, phase="02"):
        out = self.json_out(self._brief(phase))
        self.assertEqual(out["status"], "OK", f"unexpected status: {out}")
        return self._file()

    def test_routine_brief_carries_every_field(self):
        out = self.json_out(self._brief("02", home=self.home))
        self.assertEqual(out["status"], "OK", f"unexpected status: {out}")
        body = dict(self._file(), announcement=out["announcement"])
        self.assertEqual(body["status"], "OK", f"unexpected status: {body}")
        self.assertEqual(body["batch"], "2026-01-01-workerbatch")
        self.assertTrue(body["batchDir"].startswith("/"), f"batchDir not absolute: {body}")
        self.assertEqual(body["phase"], "02-something")
        self.assertTrue(body["phaseFile"].endswith("02-something.md"))
        self.assertTrue(body["phaseFile"].startswith("/"), f"phaseFile not absolute: {body}")
        self.assertEqual(body["size"], "M")
        self.assertTrue(body["batchContext"].endswith(".batch-context.md"))
        self.assertIn("branch", body)
        self.assertIn("language", body)
        self.assertIn("codeLanguage", body["language"])
        self.assertIn("blockedPlugins", body)
        self.assertNotIn("recommendedSkills", body)
        self.assertIn("exploreModels", body)
        self.assertIn("failedAttempt", body)
        self.assertEqual(body["failedAttempt"], {"found": False})
        self.assertIn("priorDeviations", body)
        self.assertEqual(body["priorDeviations"], [])
        self.assertIn("commands", body)
        self.assertIn("phaseCommit", body["commands"])
        self.assertIn("phaseRecordRed", body["commands"])
        self.assertIn("announcement", body)
        self.assertTrue(body["announcement"].startswith("PHASE 02/01 · "), f"announcement: {body['announcement']!r}")
        self.assertFalse(
            any(l.endswith(" ") for l in body["announcement"].splitlines()),
            f"announcement must carry no trailing whitespace: {body['announcement']!r}",
        )

    def test_stdout_names_the_briefing_file_and_a_one_line_prompt(self):
        out = self.json_out(self._brief("02"))
        brief_file = out["briefFile"]
        self.assertTrue(brief_file.startswith("/"), out)
        self.assertEqual(brief_file, str(self.batch_dir.resolve() / ".worker-brief.json"))
        self.assertTrue(pathlib.Path(brief_file).is_file(), out)
        self.assertNotIn("\n", out["prompt"])
        self.assertIn(brief_file, out["prompt"])
        self.assertEqual(
            out["prompt"], f"Read your briefing at {brief_file} first, then implement that phase."
        )
        self.assertTrue(out["announcement"].startswith("PHASE 02/01 · "), out)
        self.assertEqual(
            {"status", "batch", "batchDir", "phase", "briefFile", "prompt", "announcement",
             "model", "effort", "escalation"},
            set(out),
        )

    def _git(self, *args):
        return subprocess.run(
            ["git", *args], cwd=self.repo, check=True, capture_output=True, text=True
        ).stdout.strip()

    def test_base_commit_is_the_parent_of_the_oldest_phase_commit(self):
        (self.repo / "start.txt").write_text("start\n")
        self._git("add", "start.txt")
        self._git("commit", "-q", "-m", "Start cfq/workerbatch batch in the changelog")
        start = self._git("rev-parse", "HEAD")
        (self.repo / "a.txt").write_text("a\n")
        self._git("add", "a.txt")
        self._git("commit", "-q", "-m", "Phase one\n\nCFQ-Batch: 2026-01-01-workerbatch\nCFQ-Phase: 01-a")
        (self.repo / "b.txt").write_text("b\n")
        self._git("add", "b.txt")
        self._git("commit", "-q", "-m", "Phase two\n\nCFQ-Batch: 2026-01-01-workerbatch\nCFQ-Phase: 02-b")
        self.assertEqual(self._brief_file()["baseCommit"], start)

    def test_base_commit_is_head_without_a_phase_commit(self):
        self.assertEqual(self._brief_file()["baseCommit"], self._git("rev-parse", "HEAD"))

    def test_base_commit_is_null_outside_a_repository(self):
        import tempfile
        import cfq_worker
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(cfq_worker.base_commit(d, "2026-01-01-workerbatch"))

    def test_brief_printed_keys_ignore_the_base_commit(self):
        out = self.json_out(self._brief("02"))
        self.assertNotIn("baseCommit", out)
        self.assertEqual(
            {"status", "batch", "batchDir", "phase", "briefFile", "prompt", "announcement",
             "model", "effort", "escalation"},
            set(out),
        )

    def test_stdout_does_not_leak_the_briefing(self):
        out = self.json_out(self._brief("02"))
        for key in ("priorDeviations", "commands", "handover", "phaseFile", "language"):
            self.assertNotIn(key, out)

    def test_stdout_size_is_constant_in_the_number_of_deviations(self):
        empty = self._brief("02").stdout
        (self.batch_dir / "report.json").write_text(json.dumps({"batch": "x", "phases": [{
            "phase": "01-prior", "status": "green", "summary": "s",
            "deviations": [f"deviation number {i} with some text" for i in range(20)],
            "finished": "2026-01-01T10:00:00+00:00",
        }]}))
        full = self._brief("02").stdout
        self.assertEqual(len(full), len(empty))
        self.assertEqual(len(self._file()["priorDeviations"]), 20)

    def test_second_call_replaces_the_file(self):
        (self.batch_dir / "03-other.md").write_text(PHASE_NO_SIZE)
        self.assertEqual(self._brief_file("02")["phase"], "02-something")
        self.assertEqual(self._brief_file("03")["phase"], "03-other")

    def test_file_has_no_announcement(self):
        out = self.json_out(self._brief("02"))
        self.assertNotIn("announcement", self._file())
        self.assertIn("announcement", out)

    def test_no_batch_writes_no_file_and_leaves_an_existing_one(self):
        self._brief("99")
        self.assertFalse((self.batch_dir / ".worker-brief.json").exists())
        self._brief("02")
        before = (self.batch_dir / ".worker-brief.json").read_text()
        self._brief("99")
        self.assertEqual((self.batch_dir / ".worker-brief.json").read_text(), before)
        gone = self.repo / ".claude/cfq/impl/no-such-batch"
        self.run_cfq("worker", "brief", str(gone), "--phase", "01", home=self.home)
        self.assertFalse((gone / ".worker-brief.json").exists())

    @unittest.skipIf(sys.platform == "win32" or (hasattr(os, "geteuid") and os.geteuid() == 0),
                     "read-only directories do not stop root or Windows")
    def test_unwritable_batch_directory_fails_without_output(self):
        self._prepare_status()
        os.chmod(self.batch_dir, 0o555)
        try:
            proc = self._brief("02")
        finally:
            os.chmod(self.batch_dir, 0o755)
        self.assertNotEqual(proc.returncode, 0)
        self.assertEqual(proc.stdout, "")
        self.assertTrue(proc.stderr.strip())
        self.assertNotIn("Traceback", proc.stderr)

    def test_announcement_matches_cfq_brief_render_phase(self):
        body = self.json_out(self._brief("02"))
        phase_file = self.batch_dir / "02-something.md"
        expected = render_phase(
            phase_num(phase_file), parse_phase_body(phase_file.read_text(), fallback_title=phase_file.stem),
            1, worker=body["model"],
        )
        self.assertEqual(body["announcement"], expected)
        self.assertEqual(body["announcement"], f"PHASE 02/01 · Some phase\n  Size M · Worker {body['model']}")

    def test_announcement_counts_done_skipped_and_pending_phases(self):
        (self.batch_dir / "01-first.md").write_text(PHASE_NO_SIZE)
        (self.batch_dir / "03-third.md").write_text(PHASE_NO_SIZE)
        write_status(self.batch_dir, **{"01_first": "done", "03_third": "skipped"})
        out = self.json_out(self._brief("02"))
        self.assertEqual(out["announcement"].splitlines()[0], "PHASE 02/03 · Some phase", out)

    def test_note_plan_framework_command_inserts_flag_after_note_plan(self):
        body = self._brief_file()
        note_plan = body["commands"]["notePlan"]
        note_plan_framework = body["commands"]["notePlanFramework"]
        self.assertEqual(
            note_plan_framework,
            note_plan.replace("note plan ", "note plan --framework ", 1),
            msg=f"notePlanFramework must be notePlan with --framework inserted after 'note plan': "
            f"{body['commands']}",
        )
        self.assertNotIn(
            "--framework", note_plan, msg="notePlan itself must stay unchanged"
        )

    def test_brief_removes_a_stale_worker_report(self):
        stale = self.batch_dir / ".worker-report.json"
        stale.write_text('{"phase": "01-x", "status": "green"}')
        self._brief_file()
        self.assertFalse(stale.exists())

    def test_commands_offer_phase_reopen_and_the_report_store(self):
        commands = self._brief_file()["commands"]
        batch = self.batch_dir.resolve()
        self.assertTrue(
            commands["phaseReopen"].endswith(f"/bin/cfq phase reopen {batch} 02-something"), commands
        )
        self.assertTrue(
            commands["workerReport"].endswith(f"/bin/cfq worker report {batch} <report-json-file>"), commands
        )

    def test_strict_off_offers_no_report_store(self):
        self.run_cfq("settings", "set", "--repo", str(self.repo), "strictWorkerReport", "false", check=True)
        commands = self._brief_file()["commands"]
        self.assertNotIn("workerReport", commands)
        self.assertIn("phaseReopen", commands)

    def test_no_batch_context_is_null_not_an_error(self):
        (self.batch_dir / ".batch-context.md").unlink()
        body = self._brief_file()
        self.assertEqual(body["status"], "OK")
        self.assertIsNone(body["batchContext"])

    def test_missing_size_heading_degrades_to_m(self):
        (self.batch_dir / "03-nosize.md").write_text(PHASE_NO_SIZE)
        body = self._brief_file("03")
        self.assertEqual(body["status"], "OK")
        self.assertEqual(body["size"], "M")

    def test_brief_finds_a_phase_lying_in_skipped(self):
        write_status(self.batch_dir, **{"02_something": {"status": "skipped", "reason": "obsolete"}})
        self.assertTrue((self.batch_dir / "skipped" / "02-something.md").is_file())
        body = self.json_out(self._brief("02"))
        self.assertEqual(body["status"], "OK", f"unexpected status: {body}")
        self.assertEqual(body["phase"], "02-something")
        self.assertTrue(self._file()["phaseFile"].endswith("skipped/02-something.md"))

    def test_unknown_phase_number_is_no_batch(self):
        proc = self._brief("99")
        body = self.json_out(proc)
        self.assertEqual(body["status"], "NO_BATCH", f"unexpected status: {body}")
        self.assertNotIn("announcement", body, f"NO_BATCH must not carry an announcement: {body}")

    def test_missing_batch_directory_is_no_batch(self):
        proc = self.run_cfq(
            "worker", "brief", str(self.repo / ".claude/cfq/impl/no-such-batch"), "--phase", "01",
            home=self.home,
        )
        body = self.json_out(proc)
        self.assertEqual(body["status"], "NO_BATCH", f"unexpected status: {body}")
        self.assertNotIn("announcement", body, f"NO_BATCH must not carry an announcement: {body}")


class WorkerModelTest(PhaseDirsStatus, CfqTestCase):
    """Model resolution, escalation target, override and handover of `worker brief`, and the
    `escalate` verdict (batch 053 phase 10)."""

    def setUp(self):
        super().setUp()
        self.repo = self.make_repo("modelrepo")
        self.batch_dir = self.repo / ".claude/cfq/impl/2026-01-01-modelbatch"
        self.batch_dir.mkdir(parents=True)
        (self.batch_dir / ".batch-context.md").write_text("# Batch Context\n")

    def _phase(self, model=None):
        text = PHASE
        if model:
            text = text.replace("## Context", f"## Model\n\n{model}\n\n## Context", 1)
        (self.batch_dir / "02-something.md").write_text(text)

    def _settings(self, **values):
        d = self.repo / ".claude/cfq"
        d.mkdir(parents=True, exist_ok=True)
        (d / "settings.json").write_text(json.dumps(values))

    def _failed(self):
        (self.batch_dir / "report.json").write_text(json.dumps({"batch": "x", "phases": [{
            "phase": "02-something", "status": "red", "summary": "boom",
            "finished": "2026-01-01T10:00:00+00:00",
        }]}))

    def _brief(self, *extra):
        return self.run_cfq("worker", "brief", str(self.batch_dir), "--phase", "02", *extra)

    def _read(self, proc):
        """Standard output of a brief call, checked, merged over the file's object."""
        out = self.json_out(proc)
        self.assertEqual(out["status"], "OK", out)
        return dict(json.loads((self.batch_dir / ".worker-brief.json").read_text()), **out)

    def _resolved(self, phase_model, settings, failed=False):
        self._phase(phase_model)
        self._settings(**settings)
        if failed:
            self._failed()
        return self._read(self._brief())

    def test_model_resolution_table(self):
        both = {"implModels": ["sonnet", "haiku"]}
        rows = [
            (None, {"implModels": ["sonnet"]}, False, "sonnet", "default"),
            ("haiku", both, False, "haiku", "phase"),
            ("haiku", {"implModels": ["sonnet"]}, False, "sonnet", "default-not-allowed"),
            ("haiku", both, True, "sonnet", "default-after-failure"),
            ("haiku", dict(both, orchestratorModels=["opus"]), False, "haiku", "phase"),
            (None, dict(both, orchestratorModels=["opus"]), False, "opus", "default"),
        ]
        for phase_model, settings, failed, model, source in rows:
            with self.subTest(phase_model=phase_model, settings=settings, failed=failed):
                body = self._resolved(phase_model, dict(settings, workerModels=[]), failed)
                self.assertEqual(body["status"], "OK", body)
                self.assertEqual((body["model"], body["modelSource"]), (model, source), body)
                self.assertIsNone(body["handover"])
            # a clean slate for the next row
            for f in (self.batch_dir / "report.json",):
                if f.exists():
                    f.unlink()

    def test_escalation_next(self):
        rows = [
            ("haiku", {"implModels": ["sonnet", "haiku"]}, "sonnet"),
            ("sonnet", {"implModels": ["sonnet", "haiku"]}, None),
            ("haiku", {"implModels": ["haiku", "opus"], "orchestratorModels": []}, "opus"),
            ("haiku", {"implModels": ["haiku", "mystery"], "orchestratorModels": []}, None),
        ]
        for phase_model, settings, expected in rows:
            with self.subTest(phase_model=phase_model, settings=settings):
                body = self._resolved(phase_model, dict(settings, workerModels=[]))
                self.assertEqual(body["model"], phase_model, body)
                self.assertEqual(
                    body["escalation"], {"next": expected, "nextEffort": "xhigh", "used": []}, body,
                )

    def test_default_model_counts_as_escalation_target(self):
        body = self._resolved("haiku", {
            "implModels": ["haiku"], "orchestratorModels": ["sonnet"], "workerModels": [],
        })
        self.assertEqual((body["model"], body["escalation"]["next"]), ("haiku", "sonnet"), body)
        body = self._resolved(None, {
            "implModels": ["sonnet", "haiku"], "orchestratorModels": ["opus"], "workerModels": [],
        })
        self.assertEqual((body["model"], body["escalation"]["next"]), ("opus", None), body)

    def test_worker_models_drive_default_allowed_and_escalation(self):
        both = ["sonnet", "haiku"]
        rows = [
            (both, None, "sonnet", "default", None),
            (both, "haiku", "haiku", "phase", "sonnet"),
            (both, "opus", "sonnet", "default-not-allowed", None),
            (["haiku", "sonnet"], None, "haiku", "default", "sonnet"),
            ([], None, "sonnet", "default", None),
        ]
        for workers, phase_model, model, source, escalate_to in rows:
            with self.subTest(workers=workers, phase_model=phase_model):
                body = self._resolved(
                    phase_model, {"workerModels": workers, "orchestratorModels": ["sonnet"]},
                )
                self.assertEqual(
                    (body["model"], body["modelSource"], body["escalation"]["next"]),
                    (model, source, escalate_to), body,
                )
        self._phase("haiku")
        self._settings(workerModels=both, implModels=["opus"])
        proc = self._brief("--model-override", "opus")
        self.assertNotEqual(proc.returncode, 0, proc.stdout)
        self.assertEqual(json.loads(proc.stderr)["status"], "MODEL_OVERRIDE_NOT_ALLOWED")
        body = self._read(self._brief("--model-override", "sonnet"))
        self.assertEqual((body["model"], body["modelSource"]), ("sonnet", "escalated"), body)

    def test_effort_from_setting_or_phase(self):
        rows = [
            ("haiku", {}, (), "high"),
            ("haiku\nEffort: medium", {}, (), "medium"),
            ("haiku\nEffort: bogus", {}, (), "high"),
            ("haiku", {"workerEffort": "xhigh"}, (), "xhigh"),
            ("haiku\nEffort: medium", {}, ("--model-override", "sonnet"), "high"),
        ]
        for model_block, settings, extra, effort in rows:
            with self.subTest(model_block=model_block, settings=settings, extra=extra):
                self._phase(model_block)
                self._settings(**settings)
                out = self.json_out(self._brief(*extra))
                body = json.loads((self.batch_dir / ".worker-brief.json").read_text())
                self.assertEqual((body["effort"], out["effort"]), (effort, effort), body)
                self.assertEqual(body["exploreEfforts"], {"locate": "medium", "judge": "high"})

    def test_worker_brief_carries_the_conversation_level(self):
        self._phase("haiku")
        self._settings()
        self._brief()
        body = json.loads((self.batch_dir / ".worker-brief.json").read_text())
        self.assertEqual(body["conversationLevel"], "admin", body)

        self._settings(conversationLevel="developer")
        self._brief()
        body = json.loads((self.batch_dir / ".worker-brief.json").read_text())
        self.assertEqual(body["conversationLevel"], "developer", body)

    def _log(self):
        return json.loads((self.batch_dir / ".escalation-log.json").read_text())

    def test_effort_override_next_raises_one_step(self):
        rows = [("haiku\nEffort: medium", {}, "high"), ("haiku", {}, "xhigh")]
        for model_block, settings, effort in rows:
            with self.subTest(model_block=model_block):
                self._phase(model_block)
                self._settings(**settings)
                out = self.json_out(self._brief("--effort-override", "next"))
                body = json.loads((self.batch_dir / ".worker-brief.json").read_text())
                self.assertEqual((body["effort"], out["effort"]), (effort, effort), body)

    def test_effort_override_at_the_top_is_refused(self):
        self._phase("haiku")
        self._settings(workerEffort="max")
        proc = self._brief("--effort-override", "next")
        self.assertNotEqual(proc.returncode, 0, proc.stdout)
        self.assertNotIn("Traceback", proc.stderr)
        self.assertEqual(json.loads(proc.stderr)["status"], "EFFORT_OVERRIDE_NOT_ALLOWED")
        self.assertFalse((self.batch_dir / ".worker-brief.json").exists())
        self.assertFalse((self.batch_dir / ".escalation-log.json").exists())

    def test_effort_override_with_model_override_starts_from_the_setting(self):
        self._phase("haiku\nEffort: low")
        self._settings(workerEffort="medium", implModels=["sonnet", "haiku"])
        body = self._read(self._brief("--model-override", "sonnet", "--effort-override", "next"))
        self.assertEqual((body["model"], body["effort"]), ("sonnet", "high"), body)

    def test_escalation_object_lists_next_steps_and_used_kinds(self):
        self._phase("haiku")
        self._settings(implModels=["sonnet", "haiku"], workerModels=[])
        body = self._read(self._brief())
        self.assertEqual(
            body["escalation"], {"next": "sonnet", "nextEffort": "xhigh", "used": []}, body,
        )
        self._brief("--effort-override", "next")
        body = self._read(self._brief())
        self.assertEqual(body["escalation"]["used"], ["effort"], body)
        self.assertIsNone(body["escalation"]["nextEffort"], body)
        self.assertEqual(body["escalation"]["next"], "sonnet", body)
        self._brief("--model-override", "sonnet")
        body = self._read(self._brief())
        self.assertEqual(body["escalation"]["used"], ["effort", "model"], body)
        self.assertIsNone(body["escalation"]["next"], body)

    def test_escalation_log_is_replaced_for_another_phase(self):
        self._phase("haiku")
        (self.batch_dir / "03-other.md").write_text(PHASE)
        self._settings(implModels=["sonnet", "haiku"])
        self._brief("--effort-override", "next")
        proc = self.run_cfq("worker", "brief", str(self.batch_dir), "--phase", "03", "--effort-override", "next")
        self.assertEqual(self.json_out(proc)["status"], "OK")
        log = self._log()
        self.assertEqual((log["phase"], len(log["entries"])), ("03-other", 1), log)
        body = self._read(self._brief())
        self.assertEqual(body["escalation"]["used"], [], body)

    def test_effort_retry_after_a_model_retry_keeps_the_stronger_model(self):
        self._phase("haiku")
        self._settings(implModels=["sonnet", "haiku"], workerEffort="medium")
        self._brief("--model-override", "sonnet")
        body = self._read(self._brief("--effort-override", "next"))
        self.assertEqual((body["model"], body["modelSource"]), ("sonnet", "escalated"), body)
        self.assertEqual(body["effort"], "high", body)

    def test_escalation_log_entries_record_from_and_to(self):
        self._phase("haiku")
        self._settings(implModels=["sonnet", "haiku"])
        self._brief("--effort-override", "next")
        self.assertEqual(self._log()["entries"], [{"kind": "effort", "from": "high", "to": "xhigh"}])
        self._brief("--model-override", "sonnet")
        self.assertEqual(self._log()["entries"][-1], {"kind": "model", "from": "haiku", "to": "sonnet"})

    def test_override_with_handover(self):
        self._phase("haiku")
        self._settings(implModels=["sonnet", "haiku"])
        handover = {"done": "nothing", "remaining": "everything", "filesTouched": ["/tmp/x.py"]}
        hf = self._repos_dir / "handover.json"
        hf.write_text(json.dumps(handover))
        body = self._read(self._brief("--model-override", "sonnet", "--handover-file", str(hf)))
        self.assertEqual(body["status"], "OK", body)
        self.assertEqual((body["model"], body["modelSource"]), ("sonnet", "escalated"), body)
        self.assertEqual(body["handover"], handover)
        self.assertTrue(body["announcement"].endswith(" · Worker sonnet"), body["announcement"])

    def test_override_must_be_allowed(self):
        self._phase("haiku")
        self._settings(implModels=["sonnet", "haiku"])
        proc = self._brief("--model-override", "opus")
        self.assertNotEqual(proc.returncode, 0, proc.stdout)
        self.assertNotIn("Traceback", proc.stderr)
        self.assertEqual(json.loads(proc.stderr)["status"], "MODEL_OVERRIDE_NOT_ALLOWED")

    def test_missing_or_unparsable_handover_fails_with_a_code(self):
        self._phase("haiku")
        self._settings(implModels=["sonnet", "haiku"])
        proc = self._brief("--model-override", "sonnet", "--handover-file", str(self._repos_dir / "nope.json"))
        self.assertNotEqual(proc.returncode, 0)
        self.assertNotIn("Traceback", proc.stderr)
        self.assertEqual(json.loads(proc.stderr)["status"], "HANDOVER_UNREADABLE")
        bad = self._repos_dir / "bad.json"
        bad.write_text("{not json")
        proc = self._brief("--model-override", "sonnet", "--handover-file", str(bad))
        self.assertNotEqual(proc.returncode, 0)
        self.assertNotIn("Traceback", proc.stderr)
        self.assertEqual(json.loads(proc.stderr)["status"], "HANDOVER_UNREADABLE")


# Skipped check entries that lack the attempted command or the reason, or carry a blank one.
_SKIP = {"check": "browser check", "status": "skipped", "result": ""}
UNPROVEN_SKIPS = (
    dict(_SKIP, reason="no environment was started"),
    dict(_SKIP, attempted="npx playwright test"),
    dict(_SKIP, attempted="  ", reason="no environment was started"),
    dict(_SKIP, attempted="npx playwright test", reason=""),
    dict(_SKIP, attempted=["npx"], reason="no environment was started"),
)


class WorkerVerdictTest(CfqTestCase):
    def _verdict(self, report_obj, batch_dir="/tmp/does-not-need-to-exist"):
        run_env = self._base_env()
        run_env["HOME"] = str(self.home)
        return subprocess.run(
            [str(CFQ_BIN), "worker", "verdict", batch_dir],
            input=json.dumps(report_obj), capture_output=True, text=True, env=run_env,
        )

    def test_green_with_no_triggers_continues(self):
        proc = self._verdict({"phase": "02-x", "status": "green", "deviations": []})
        self.assertEqual(proc.returncode, 0, proc.stderr)
        body = json.loads(proc.stdout)
        self.assertEqual(body["verdict"], "CONTINUE")
        self.assertEqual(body["triggers"], [])

    def test_red_stops_regardless_of_other_content(self):
        proc = self._verdict({
            "phase": "02-x", "status": "red", "errors": ["boom"],
            "triggers": ["omitted"],
        })
        body = json.loads(proc.stdout)
        self.assertEqual(body["verdict"], "STOP")
        self.assertEqual(body["triggers"], ["red"])

    def test_green_with_omitted_trigger_asks(self):
        proc = self._verdict({
            "phase": "02-x", "status": "green",
            "deviations": ["Left out the retry-backoff change the plan specified."],
            "triggers": ["omitted"],
        })
        body = json.loads(proc.stdout)
        self.assertEqual(body["verdict"], "ASK")
        self.assertEqual(body["triggers"], ["omitted"])

    def test_green_with_new_dependency_asks(self):
        proc = self._verdict({
            "phase": "02-x", "status": "green",
            "deviations": ["Added the 'requests' dependency, not named in the plan."],
            "triggers": ["dependency"],
        })
        body = json.loads(proc.stdout)
        self.assertEqual(body["verdict"], "ASK")
        self.assertEqual(body["triggers"], ["dependency"])

    def test_question_status_asks_and_relays_question_verbatim(self):
        proc = self._verdict({
            "phase": "02-x", "status": "question",
            "question": "Two defensible approaches -- which one?",
        })
        body = json.loads(proc.stdout)
        self.assertEqual(body["verdict"], "ASK")
        self.assertEqual(body["triggers"], [])
        self.assertEqual(body["question"], "Two defensible approaches -- which one?")

    def test_escalate_carries_the_handover(self):
        handover = {"done": "nothing", "remaining": "a design decision", "filesTouched": []}
        proc = self._verdict({"phase": "02-x", "status": "escalate", "handover": handover})
        self.assertEqual(proc.returncode, 0, proc.stderr)
        body = json.loads(proc.stdout)
        self.assertEqual(body["status"], "OK")
        self.assertEqual(body["verdict"], "ESCALATE")
        self.assertEqual(body["triggers"], [])
        self.assertIsNone(body["question"])
        self.assertEqual(body["handover"], handover)

    def test_escalate_without_handover_is_malformed(self):
        for report in ({"phase": "02-x", "status": "escalate"},
                       {"phase": "02-x", "status": "escalate", "handover": "text"}):
            proc = self._verdict(report)
            self.assertNotEqual(proc.returncode, 0)
            self.assertEqual(json.loads(proc.stderr)["status"], "MALFORMED_REPORT")

    def _batch_with_telemetry(self):
        d = self._repos_dir / "verdict-batch"
        d.mkdir(parents=True, exist_ok=True)
        layer = {"turns": 4, "output": 2000, "billable_in": 3000, "cache_read": 4000, "models": ["model-a"]}
        zero = {"turns": 0, "output": 0, "billable_in": 0, "cache_read": 0, "models": []}
        (d / "report.json").write_text(json.dumps({"batch": "x", "phases": [{
            "phase": "02-x", "status": "green", "finished": "2026-01-01T10:09:12+00:00",
            "telemetry": {"schema": 3, "kind": "phase", "from": "2026-01-01T10:00:00.000Z",
                          "layers": {"main": layer, "main_explore": zero, "worker": zero,
                                     "worker_explore": zero}},
        }]}))
        return str(d)

    def test_green_and_red_carry_no_status_line(self):
        d = self._batch_with_telemetry()
        for report, verdict in (
            ({"phase": "02-x", "status": "green"}, "CONTINUE"),
            ({"phase": "02-x", "status": "red", "errors": ["boom"]}, "STOP"),
            ({"phase": "02-x", "status": "green", "triggers": ["omitted"]}, "ASK"),
        ):
            body = json.loads(self._verdict(report, batch_dir=d).stdout)
            self.assertEqual(body["verdict"], verdict)
            self.assertEqual(body["statusLines"], [])

    def test_question_and_missing_batch_have_no_status_lines(self):
        d = self._batch_with_telemetry()
        body = json.loads(self._verdict({"phase": "02-x", "status": "question", "question": "?"}, batch_dir=d).stdout)
        self.assertEqual(body["statusLines"], [])
        proc = self._verdict({"phase": "02-x", "status": "green"})
        self.assertEqual(proc.returncode, 0, proc.stderr)
        body = json.loads(proc.stdout)
        self.assertEqual(body["statusLines"], [])
        self.assertEqual(body["verdict"], "CONTINUE")

    # --- outOfScope parking, strictWorkerReport and commit normalization (batch 061 phase 06) ---

    def _repo_batch(self, name="oos-repo"):
        repo = self.make_repo(name)
        batch = repo / ".claude" / "cfq" / "impl" / "001-2026-01-01-x"
        batch.mkdir(parents=True)
        return repo, str(batch)

    def _plan_files(self, repo):
        d = repo / ".claude" / "cfq" / "plan"
        return sorted(d.glob("*.md")) if d.is_dir() else []

    def _oos(self, *titles):
        return [{"title": t, "body": f"## Finding\n\n{t} body\n\n## Why Not Here\n\nA decision is still open."}
                for t in titles]

    def test_out_of_scope_entries_are_parked_by_the_verdict(self):
        repo, batch = self._repo_batch()
        proc = self._verdict({
            "phase": "02-x", "status": "green",
            "outOfScope": self._oos("Stale lock helper", "Wrong default in settings"),
        }, batch_dir=batch)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        body = json.loads(proc.stdout)
        self.assertEqual(body["verdict"], "CONTINUE")
        files = self._plan_files(repo)
        self.assertEqual(len(files), 2)
        self.assertEqual(sorted(body["parkedPlanEntries"]), sorted(str(f) for f in files))
        text = "\n".join(f.read_text() for f in files)
        self.assertIn("# Stale lock helper", text)
        self.assertIn("Wrong default in settings body", text)

    def test_duplicate_finding_same_phase_parks_once(self):
        repo, batch = self._repo_batch()
        report = {"phase": "02-x", "status": "green", "outOfScope": self._oos("Stale lock helper")}
        first = self._verdict(report, batch_dir=batch)
        second = self._verdict(report, batch_dir=batch)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(len(self._plan_files(repo)), 1)
        body = json.loads(second.stdout)
        self.assertEqual(body["parkedPlanEntries"], [str(f) for f in self._plan_files(repo)])
        self.assertEqual(body["verdict"], "CONTINUE")
        self.assertEqual(json.loads(first.stdout)["verdict"], "CONTINUE")

    def test_duplicate_finding_other_phase_parks_both(self):
        repo, batch = self._repo_batch()
        for phase in ("02-x", "03-x"):
            proc = self._verdict({"phase": phase, "status": "green",
                                  "outOfScope": self._oos("Stale lock helper")}, batch_dir=batch)
            self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(len(self._plan_files(repo)), 2)

    def test_duplicate_title_other_body_parks_both(self):
        repo, batch = self._repo_batch()
        for body in ("## Finding\n\nfirst\n", "## Finding\n\nsecond\n"):
            proc = self._verdict({"phase": "02-x", "status": "green",
                                  "outOfScope": [{"title": "Stale lock helper", "body": body}]},
                                 batch_dir=batch)
            self.assertEqual(proc.returncode, 0, proc.stderr)
        names = [f.name for f in self._plan_files(repo)]
        self.assertEqual(len(names), 2, names)
        self.assertTrue(any(n.endswith("-stale-lock-helper-2.md") for n in names), names)

    def test_red_report_parks_its_findings(self):
        repo, batch = self._repo_batch()
        proc = self._verdict({"phase": "02-x", "status": "red", "errors": ["boom"],
                              "outOfScope": self._oos("Stale lock helper")}, batch_dir=batch)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        body = json.loads(proc.stdout)
        self.assertEqual(body["verdict"], "STOP")
        files = self._plan_files(repo)
        self.assertEqual(len(files), 1)
        self.assertEqual(body["parkedPlanEntries"], [str(files[0])])

    def test_red_report_with_malformed_out_of_scope_still_stops(self):
        repo, batch = self._repo_batch()
        proc = self._verdict({"phase": "02-x", "status": "red", "outOfScope": "not a list"},
                             batch_dir=batch)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        body = json.loads(proc.stdout)
        self.assertEqual(body["verdict"], "STOP")
        self.assertEqual(body["parkedPlanEntries"], [])
        self.assertEqual(self._plan_files(repo), [])

    def test_duplicate_finding_closed_entry_parks_nothing(self):
        repo, batch = self._repo_batch()
        report = {"phase": "02-x", "status": "green", "outOfScope": self._oos("Stale lock helper")}
        self.assertEqual(self._verdict(report, batch_dir=batch).returncode, 0)
        (parked,) = self._plan_files(repo)
        done = parked.parent / "done"
        done.mkdir()
        closed = parked.rename(done / parked.name)
        closed.write_text(closed.read_text() + "\n## Closed\n\nfixed\n")
        proc = self._verdict(report, batch_dir=batch)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self._plan_files(repo), [])
        self.assertEqual(json.loads(proc.stdout)["parkedPlanEntries"], [str(closed)])

    def test_strict_off_parks_nothing(self):
        repo, batch = self._repo_batch()
        self.run_cfq("settings", "set", "--repo", str(repo), "strictWorkerReport", "false", check=True)
        for oos in (self._oos("A finding"), "not a list"):
            proc = self._verdict({"phase": "02-x", "status": "green", "outOfScope": oos}, batch_dir=batch)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            body = json.loads(proc.stdout)
            self.assertEqual(body["verdict"], "CONTINUE")
            self.assertEqual(body["parkedPlanEntries"], [])
        self.assertEqual(self._plan_files(repo), [])

    def test_malformed_out_of_scope_is_rejected_when_strict(self):
        repo, batch = self._repo_batch()
        for bad in ("text", [{"title": "t"}], [{"title": "t", "body": 3}], ["t"],
                    [{"title": "", "body": "b"}]):
            proc = self._verdict({"phase": "02-x", "status": "green", "outOfScope": bad}, batch_dir=batch)
            self.assertNotEqual(proc.returncode, 0, bad)
            self.assertEqual(json.loads(proc.stderr)["status"], "MALFORMED_REPORT")
        self.assertEqual(self._plan_files(repo), [])

    def test_commit_object_is_normalized_to_the_sha(self):
        for commit, want in (({"sha": "abc", "pushed": True, "branch": "b"}, "abc"),
                             ("def", "def"), (None, None), ({"pushed": True}, None)):
            body = json.loads(self._verdict({"phase": "02-x", "status": "green", "commit": commit}).stdout)
            self.assertEqual(body["commit"], want, commit)
            self.assertEqual(body["parkedPlanEntries"], [])

    def test_same_title_gets_distinct_slugs(self):
        repo, batch = self._repo_batch()
        proc = self._verdict({
            "phase": "02-x", "status": "green", "outOfScope": self._oos("Same title", "Same title"),
        }, batch_dir=batch)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        body = json.loads(proc.stdout)
        self.assertEqual(len(set(body["parkedPlanEntries"])), 2)
        self.assertEqual(len(self._plan_files(repo)), 2)

    # --- follow-up for a left-out change ---

    def _omitted(self, batch, deviations):
        proc = self._verdict({"phase": "02-x", "status": "green", "triggers": ["omitted"],
                              "deviations": deviations}, batch_dir=batch)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        body = json.loads(proc.stdout)
        self.assertEqual(body["verdict"], "ASK")
        return body

    LEFT_OUT_EDIT = "CLAUDE.md edit left out: /r/CLAUDE.md — where: Notes — old: none — new: a line"

    def test_a_left_out_change_is_noted_for_follow_up(self):
        repo, batch = self._repo_batch()
        body = self._omitted(batch, ["No retry backoff.", self.LEFT_OUT_EDIT, "No log line."])
        (entry,) = self._plan_files(repo)
        self.assertTrue(entry.name.endswith("-follow-ups-001-2026-01-01-x.md"), entry.name)
        self.assertEqual(body["parkedPlanEntries"], [str(entry)])
        self.assertIn(
            "- Phase 02-x left out a planned change. What was recorded: No retry backoff.; "
            "No log line.", entry.read_text())
        self.assertNotIn("CLAUDE.md edit", entry.read_text())

    def test_only_left_out_claude_md_edits_write_no_follow_up(self):
        repo, batch = self._repo_batch()
        self.assertEqual(self._omitted(batch, [self.LEFT_OUT_EDIT])["parkedPlanEntries"], [])
        self.assertEqual(self._plan_files(repo), [])

    def test_a_left_out_change_without_a_deviation_says_so(self):
        repo, batch = self._repo_batch()
        self._omitted(batch, [])
        (entry,) = self._plan_files(repo)
        self.assertIn("What was recorded: no reason was recorded.", entry.read_text())

    def test_a_failed_follow_up_write_only_warns(self):
        repo, batch = self._repo_batch()
        (repo / ".claude" / "cfq" / "plan").write_text("not a directory\n")
        body = self._omitted(batch, ["No retry backoff."])
        self.assertEqual(body["parkedPlanEntries"], [])
        self.assertEqual([l["label"] for l in body["statusLines"]], ["Inbox"])

    # --- planned checks (batch 061 phase 07) ---

    def _checks(self, *skipped):
        out = [{"check": "pytest tests", "status": "ran", "result": "12 passed"}]
        for name in skipped:
            out.append({"check": name, "status": "skipped", "result": "",
                        "attempted": "npx playwright test", "reason": "Playwright not started"})
        return out

    def test_checks_all_ran_continues(self):
        body = json.loads(self._verdict({"phase": "02-x", "status": "green", "checks": self._checks()}).stdout)
        self.assertEqual(body["verdict"], "CONTINUE")
        self.assertNotIn("skippedCheck", body["triggers"])
        self.assertEqual(body["skippedChecks"], [])

    def test_skipped_check_continues_and_warns(self):
        _, batch = self._repo_batch()
        proc = self._verdict({"phase": "02-x", "status": "green", "checks": self._checks("browser check")},
                             batch_dir=batch)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        body = json.loads(proc.stdout)
        self.assertEqual(body["verdict"], "CONTINUE")
        self.assertEqual(body["triggers"], [])
        self.assertEqual(body["skippedChecks"], [{
            "check": "browser check", "attempted": "npx playwright test", "reason": "Playwright not started",
        }])
        self.assertEqual([l["label"] for l in body["statusLines"]], ["Check Skipped"])
        line = body["statusLines"][0]
        self.assertEqual(line["icon"], "warn")
        self.assertEqual(line["detail"], "browser check")
        self.assertEqual(line["sub"], ["attempted: npx playwright test", "reason: Playwright not started"])

    def test_skipped_check_is_accepted_when_strict_is_off(self):
        repo, batch = self._repo_batch()
        self.run_cfq("settings", "set", "--repo", str(repo), "strictWorkerReport", "false", check=True)
        body = json.loads(self._verdict({"phase": "02-x", "status": "green", "checks": self._checks("browser check")},
                                        batch_dir=batch).stdout)
        self.assertEqual(body["verdict"], "CONTINUE")
        self.assertNotIn("skippedCheck", body["triggers"])

    def test_unproven_skipped_check_is_listed_with_not_stated_and_still_parks(self):
        for i, entry in enumerate(UNPROVEN_SKIPS):
            repo, batch = self._repo_batch(f"oos-repo-{i}")
            proc = self._verdict({"phase": "02-x", "status": "green", "checks": [entry],
                                  "outOfScope": self._oos("A finding")}, batch_dir=batch)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            body = json.loads(proc.stdout)
            self.assertEqual(body["verdict"], "CONTINUE", entry)
            skipped = body["skippedChecks"][0]
            self.assertEqual(skipped["check"], "browser check")
            for key in ("attempted", "reason"):
                given = entry.get(key)
                expected = given.strip() if isinstance(given, str) and given.strip() else "not stated"
                self.assertEqual(skipped[key], expected, entry)
            self.assertEqual(len(self._plan_files(repo)), 1, entry)

    def test_unproven_skipped_check_is_accepted_when_strict_is_off(self):
        repo, batch = self._repo_batch()
        self.run_cfq("settings", "set", "--repo", str(repo), "strictWorkerReport", "false", check=True)
        for entry in UNPROVEN_SKIPS:
            proc = self._verdict({"phase": "02-x", "status": "green", "checks": [entry]}, batch_dir=batch)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(json.loads(proc.stdout)["verdict"], "CONTINUE")

    def test_unproven_skipped_check_is_accepted_in_a_red_report(self):
        proc = self._verdict({"phase": "02-x", "status": "red", "errors": ["boom"],
                              "checks": [UNPROVEN_SKIPS[0]]})
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["verdict"], "STOP")

    def test_green_without_checks_continues(self):
        body = json.loads(self._verdict({"phase": "02-x", "status": "green"}).stdout)
        self.assertEqual(body["verdict"], "CONTINUE")
        self.assertEqual(body["skippedChecks"], [])

    def test_malformed_checks_are_rejected(self):
        for bad in ("pytest ran", [{"check": "x"}], [{"check": "x", "status": "maybe"}],
                    ["x"], [{"status": "ran"}]):
            proc = self._verdict({"phase": "02-x", "status": "green", "checks": bad})
            self.assertNotEqual(proc.returncode, 0, bad)
            self.assertEqual(json.loads(proc.stderr)["status"], "MALFORMED_REPORT")

    def test_skipped_check_does_not_add_a_trigger(self):
        body = json.loads(self._verdict({"phase": "02-x", "status": "green", "triggers": ["omitted"],
                                         "checks": self._checks("browser check")}).stdout)
        self.assertEqual(body["verdict"], "ASK")
        self.assertEqual(body["triggers"], ["omitted"])

    def test_worker_written_skipped_check_trigger_is_not_trusted(self):
        body = json.loads(self._verdict({"phase": "02-x", "status": "green", "triggers": ["skippedCheck"],
                                         "checks": self._checks()}).stdout)
        self.assertEqual(body["verdict"], "CONTINUE")
        self.assertEqual(body["triggers"], [])

    def test_malformed_json_fails_loudly_never_silent_continue(self):
        run_env = self._base_env()
        run_env["HOME"] = str(self.home)
        proc = subprocess.run(
            [str(CFQ_BIN), "worker", "verdict", "/tmp/does-not-need-to-exist"],
            input="{not json", capture_output=True, text=True, env=run_env,
        )
        self.assertNotEqual(proc.returncode, 0, "malformed JSON must not exit 0")
        self.assertEqual(proc.stdout.strip(), "", msg="expected no stdout on failure")
        err = json.loads(proc.stderr)
        self.assertIn("status", err)
        self.assertNotEqual(err["status"], "OK")


class WorkerReportFileTest(CfqTestCase):
    """`worker report` stores a report in the batch directory; `worker verdict --from-file` reads
    and consumes it."""

    def setUp(self):
        super().setUp()
        self.repo = self.make_repo("reportrepo")
        self.batch_dir = self.repo / ".claude/cfq/impl/001-2026-01-01-x"
        self.batch_dir.mkdir(parents=True)
        self.report_file = self.batch_dir / ".worker-report.json"
        self.source = self._repos_dir / "report-in.json"

    def _cfq(self, *args, stdin=""):
        run_env = self._base_env()
        run_env["HOME"] = str(self.home)
        return subprocess.run(
            [str(CFQ_BIN), "worker", *args], input=stdin, capture_output=True, text=True, env=run_env,
        )

    def _store(self, report_obj):
        self.source.write_text(json.dumps(report_obj))
        return self._cfq("report", str(self.batch_dir), str(self.source))

    def _from_file(self):
        return self._cfq("verdict", str(self.batch_dir), "--from-file")

    REPORTS = (
        {"phase": "02-x", "status": "green", "triggers": ["omitted"],
         "checks": [{"check": "unit tests", "status": "ran", "result": "3 passed"}]},
        {"phase": "02-x", "status": "red", "errors": ["boom"]},
        {"phase": "02-x", "status": "question", "question": "Which one?"},
        {"phase": "02-x", "status": "escalate", "handover": {"done": "nothing"}},
    )

    def test_report_stores_the_object(self):
        report = self.REPORTS[0]
        proc = self._store(report)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        body = json.loads(proc.stdout)
        self.assertEqual(body["status"], "OK")
        self.assertEqual(body["reportFile"], str(self.report_file.resolve()))
        self.assertEqual(json.loads(self.report_file.read_text()), report)

    def test_report_reads_standard_input_for_a_dash(self):
        report = self.REPORTS[1]
        proc = self._cfq("report", str(self.batch_dir), "-", stdin=json.dumps(report))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(self.report_file.read_text()), report)

    def test_report_refuses_malformed_input_and_writes_nothing(self):
        bad = (
            "{not json",
            '["green"]',
            json.dumps({"phase": "02-x", "status": "yellow"}),
            json.dumps({"status": "green"}),
            json.dumps({"phase": "  ", "status": "green"}),
            json.dumps({"phase": 2, "status": "red"}),
            json.dumps({"phase": "02-x", "status": "escalate"}),
            json.dumps({"phase": "02-x", "status": "green", "checks": [{"check": "x"}]}),
            json.dumps({"phase": "02-x", "status": "green", "outOfScope": "text"}),
        )
        for previous in (None, '{"kept": true}\n'):
            if previous is not None:
                self.report_file.write_text(previous)
            for raw in bad:
                proc = self._cfq("report", str(self.batch_dir), "-", stdin=raw)
                self.assertNotEqual(proc.returncode, 0, raw)
                self.assertEqual(json.loads(proc.stderr)["status"], "MALFORMED_REPORT", raw)
                if previous is None:
                    self.assertFalse(self.report_file.exists(), raw)
                else:
                    self.assertEqual(self.report_file.read_text(), previous, raw)

    def test_report_and_from_file_accept_a_skipped_check_without_evidence(self):
        for entry in UNPROVEN_SKIPS:
            report = {"phase": "02-x", "status": "green", "checks": [entry]}
            stored = self._store(report)
            self.assertTrue(self.report_file.exists(), entry)
            self.report_file.write_text(json.dumps(report))
            consumed = self._from_file()
            self.report_file.unlink(missing_ok=True)
            for proc in (stored, consumed):
                self.assertEqual(proc.returncode, 0, (entry, proc.stderr))
                self.assertNotIn("MALFORMED_REPORT", proc.stderr)

    def test_skipped_check_with_evidence_is_stored_and_continues(self):
        check = dict(_SKIP, attempted="npx playwright test", reason="browser is not installed")
        report = {"phase": "02-x", "status": "green", "checks": [check]}
        self.assertEqual(self._store(report).returncode, 0)
        self.assertEqual(json.loads(self.report_file.read_text()), report)
        body = json.loads(self._from_file().stdout)
        self.assertEqual(body["verdict"], "CONTINUE")
        self.assertEqual(body["triggers"], [])
        self.assertEqual(body["skippedChecks"], [{
            "check": "browser check", "attempted": "npx playwright test", "reason": "browser is not installed",
        }])

    def test_report_stores_an_unproven_skip_when_strict_is_off_or_red(self):
        red = {"phase": "02-x", "status": "red", "errors": ["boom"], "checks": [UNPROVEN_SKIPS[0]]}
        self.assertEqual(self._store(red).returncode, 0)
        self.run_cfq("settings", "set", "--repo", str(self.repo), "strictWorkerReport", "false", check=True)
        proc = self._store(dict(red, status="green"))
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_report_with_unreadable_source_is_malformed(self):
        proc = self._cfq("report", str(self.batch_dir), str(self._repos_dir / "nope.json"))
        self.assertNotEqual(proc.returncode, 0)
        self.assertEqual(json.loads(proc.stderr)["status"], "MALFORMED_REPORT")

    def test_report_for_a_missing_batch_directory_is_no_batch(self):
        proc = self._cfq("report", str(self.batch_dir) + "-missing", "-", stdin=json.dumps(self.REPORTS[1]))
        self.assertNotEqual(proc.returncode, 0)
        self.assertEqual(json.loads(proc.stderr)["status"], "NO_BATCH")

    def test_from_file_matches_the_stdin_verdict_and_consumes_the_file(self):
        for report, verdict in zip(self.REPORTS, ("ASK", "STOP", "ASK", "ESCALATE")):
            piped = self._cfq("verdict", str(self.batch_dir), stdin=json.dumps(report))
            self.assertEqual(piped.returncode, 0, piped.stderr)
            expected = json.loads(piped.stdout)
            self.assertEqual(expected["verdict"], verdict)
            self.assertNotIn("report", expected)
            self.assertEqual(self._store(report).returncode, 0)
            proc = self._from_file()
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(json.loads(proc.stdout), dict(expected, report=report))
            self.assertFalse(self.report_file.exists(), report["status"])

    def test_stdin_verdict_leaves_a_stored_report_alone(self):
        self._store(self.REPORTS[0])
        self._cfq("verdict", str(self.batch_dir), stdin=json.dumps(self.REPORTS[1]))
        self.assertTrue(self.report_file.exists())

    def test_second_from_file_call_is_no_report(self):
        self._store(self.REPORTS[1])
        self.assertEqual(self._from_file().returncode, 0)
        proc = self._from_file()
        self.assertNotEqual(proc.returncode, 0)
        self.assertEqual(proc.stdout, "")
        self.assertEqual(json.loads(proc.stderr)["status"], "NO_REPORT")

    def test_failing_verdict_keeps_the_file(self):
        self.report_file.write_text(json.dumps(
            {"phase": "02-x", "status": "green", "outOfScope": [{"title": "t"}]}
        ))
        proc = self._from_file()
        self.assertNotEqual(proc.returncode, 0)
        self.assertEqual(json.loads(proc.stderr)["status"], "MALFORMED_REPORT")
        self.assertTrue(self.report_file.exists())


class WorkerDeferredCommitTest(CfqTestCase):
    """`worker brief --defer-commit`: the worker stops at "staged", `worker report --message-file`
    stores the handover and `worker commit` commits exactly that staged state."""

    MESSAGE = "Implement the phase\n\nCo-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>\n"
    HANDOVER_FILES = (".worker-report.json", ".worker-commit.json", ".tester-state.json")

    def setUp(self):
        super().setUp()
        self.repo, self.batch_dir = self._git_batch("deferredrepo", "001-2026-01-01-x")
        (self.batch_dir / "01-a.md").write_text(PHASE)
        write_status(self.batch_dir)
        self.report_file = self.batch_dir / ".worker-report.json"
        self.commit_file = self.batch_dir / ".worker-commit.json"
        self.message_file = self._repos_dir / "message.txt"
        self.message_file.write_text(self.MESSAGE)

    # ---- fixtures, as in test_phase.py: a real repo with a bare `origin` -------------------

    def _init_repo(self, name):
        repo = self._repos_dir / name
        repo.mkdir(parents=True, exist_ok=True)
        self.run_clean("git", "init", "-q", "-b", "main", cwd=repo)
        self.run_clean("git", "config", "user.email", "a@b.c", cwd=repo)
        self.run_clean("git", "config", "user.name", "a", cwd=repo)
        self.run_clean("git", "commit", "--allow-empty", "-q", "-m", "init", cwd=repo)
        return repo

    def _git_batch(self, repo_name, batch_name):
        repo = self._init_repo(repo_name)
        remote = self._repos_dir / f"{repo.name}-remote.git"
        self.run_clean("git", "init", "-q", "--bare", "-b", "main", str(remote))
        self.run_clean("git", "remote", "add", "origin", str(remote), cwd=repo)
        self.run_clean("git", "push", "-q", "origin", "main", cwd=repo)
        batch = repo / ".claude" / "cfq" / "impl" / batch_name
        batch.mkdir(parents=True)
        return repo, batch

    def _stage_change(self, filename="feature.txt", content="built\n"):
        (self.repo / filename).write_text(content)
        self.run_clean("git", "add", filename, cwd=self.repo)

    def _head_sha(self):
        return self.run_clean("git", "rev-parse", "HEAD", cwd=self.repo).stdout.strip()

    # ---- calls -----------------------------------------------------------------------------

    def _worker(self, *args):
        return self.run_cfq("worker", *args, home=self.home)

    def _brief(self, *flags):
        proc = self._worker("brief", str(self.batch_dir), "--phase", "01", *flags)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads((self.batch_dir / ".worker-brief.json").read_text())

    def _report(self, **fields):
        report = {"phase": "01-a", "status": "green", **fields}
        source = self._repos_dir / "report-in.json"
        source.write_text(json.dumps(report))
        return self._worker(
            "report", str(self.batch_dir), str(source), "--message-file", str(self.message_file),
        )

    def _tester_state(self, verdict="pass", **extra):
        state = {"rounds": 0, "testerFailures": 0, "verdict": verdict, "workerModel": "haiku", **extra}
        (self.batch_dir / ".tester-state.json").write_text(json.dumps(state))

    def _hand_over(self, tester_verdict="pass", **fields):  # "absent" writes no state file
        self._stage_change()
        proc = self._report(**fields)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        if tester_verdict != "absent":
            self._tester_state(tester_verdict)
        return proc

    def _commit(self, *flags):
        return self._worker("commit", str(self.batch_dir), *flags)

    # ---- cases -----------------------------------------------------------------------------

    def test_a_deferred_brief_offers_no_phase_commit(self):
        brief = self._brief("--defer-commit")
        self.assertEqual(brief["commitMode"], "deferred")
        self.assertNotIn("phaseCommit", brief["commands"])
        self.assertTrue(brief["commands"]["workerReport"].endswith("--message-file <message-file>"))

    def test_a_deferred_brief_offers_the_report_call_without_strict_reports(self):
        self.run_cfq("settings", "set", "--repo", str(self.repo), "strictWorkerReport", "false", check=True)
        brief = self._brief("--defer-commit")
        self.assertTrue(brief["commands"]["workerReport"].endswith("--message-file <message-file>"))

    def test_b_plain_brief_lets_the_worker_commit(self):
        brief = self._brief()
        self.assertEqual(brief["commitMode"], "worker")
        self.assertIn("phaseCommit", brief["commands"])
        self.assertNotIn("--message-file", brief["commands"]["workerReport"])

    def test_brief_removes_an_earlier_handover(self):
        self._hand_over()
        self._brief("--defer-commit")
        self.assertFalse(self.commit_file.exists())

    def test_c_report_stores_the_handover(self):
        proc = self._hand_over()
        self.assertEqual(json.loads(proc.stdout)["commitFile"], str(self.commit_file.resolve()))
        tree = self.run_clean("git", "write-tree", cwd=self.repo).stdout.strip()
        self.assertEqual(
            json.loads(self.commit_file.read_text()),
            {"phase": "01-a", "message": self.MESSAGE, "tree": tree},
        )

    def test_d_message_file_with_a_red_report_is_malformed(self):
        proc = self._report(status="red", errors=["boom"])
        self.assertNotEqual(proc.returncode, 0)
        self.assertEqual(json.loads(proc.stderr)["status"], "MALFORMED_REPORT")
        self.assertFalse(self.report_file.exists())
        self.assertFalse(self.commit_file.exists())

    def test_unreadable_message_file_is_malformed(self):
        self.message_file.unlink()
        proc = self._report()
        self.assertNotEqual(proc.returncode, 0)
        self.assertEqual(json.loads(proc.stderr)["status"], "MALFORMED_REPORT")
        self.assertFalse(self.report_file.exists())
        self.assertFalse(self.commit_file.exists())

    def test_report_without_a_message_file_drops_the_handover(self):
        self._hand_over()
        source = self._repos_dir / "question.json"
        source.write_text(json.dumps({"phase": "01-a", "status": "question", "question": "Which?"}))
        proc = self._worker("report", str(self.batch_dir), str(source))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertFalse(self.commit_file.exists())
        body = json.loads(self._worker("verdict", str(self.batch_dir), "--from-file").stdout)
        self.assertEqual(body["verdict"], "ASK")

    def test_e_verdict_is_test_while_the_handover_is_pending(self):
        for triggers in ([], ["omitted"]):
            self._stage_change(content=f"{triggers}\n")
            self.assertEqual(self._report(triggers=triggers).returncode, 0)
            proc = self._worker("verdict", str(self.batch_dir), "--from-file")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            body = json.loads(proc.stdout)
            self.assertEqual(body["verdict"], "TEST")
            self.assertEqual(body["statusLines"], [])
            self.assertEqual(body["triggers"], triggers)
            self.assertTrue(self.report_file.exists())
            self.assertTrue(self.commit_file.exists())

    def test_f_commit_closes_the_phase_and_removes_the_handover(self):
        self._hand_over(commit=None)
        tester = {"rounds": 1, "testerFailures": 0, "verdict": "pass", "workerModel": "haiku",
                  "planErrors": [{"item": "step 2", "proof": "file exists at HEAD"}],
                  "escalated": 1}
        (self.batch_dir / ".tester-state.json").write_text(json.dumps(tester))
        proc = self._commit()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        body = json.loads(proc.stdout)
        self.assertEqual(body["status"], "OK")
        self.assertEqual(body["sha"], self._head_sha()[:len(body["sha"])])
        self.assertTrue(body["sha"])
        self.assertEqual([line["label"] for line in body["statusLines"]], ["Commit"])
        self.assertEqual(body["verdict"], "CONTINUE")
        self.assertEqual(body["triggers"], [])
        self.assertEqual(body["report"]["phase"], "01-a")
        status = json.loads((self.batch_dir / "status.json").read_text())
        self.assertEqual(status["phases"]["01-a"]["status"], "done")
        entry = json.loads((self.batch_dir / "report.json").read_text())["phases"][-1]
        self.assertEqual(entry["tester"], tester)
        for name in self.HANDOVER_FILES:
            self.assertFalse((self.batch_dir / name).exists(), name)

    def test_g_commit_refuses_a_changed_tree(self):
        self._hand_over()
        self._stage_change("late.txt", "staged afterwards\n")
        before = self._head_sha()
        proc = self._commit()
        self.assertEqual(proc.returncode, 1, proc.stdout)
        self.assertEqual(json.loads(proc.stderr)["status"], "TREE_CHANGED")
        self.assertEqual(self._head_sha(), before)
        self.assertTrue(self.report_file.exists())
        self.assertTrue(self.commit_file.exists())

    def test_h_commit_without_a_handover(self):
        proc = self._commit()
        self.assertEqual(proc.returncode, 1, proc.stdout)
        self.assertEqual(json.loads(proc.stderr)["status"], "NO_HANDOVER")


    def test_commit_refuses_without_a_tester_state(self):
        self._hand_over(tester_verdict="absent")
        before = self._head_sha()
        proc = self._commit()
        self.assertEqual(proc.returncode, 1, proc.stdout)
        self.assertEqual(json.loads(proc.stderr)["status"], "TESTER_NOT_PASSED")
        self.assertEqual(self._head_sha(), before)
        self.assertTrue(self.report_file.exists())
        self.assertTrue(self.commit_file.exists())

    def test_commit_refuses_while_findings_are_open(self):
        for verdict in (None, "fail"):
            with self.subTest(verdict=verdict):
                self._stage_change(f"f-{verdict}.txt")
                self.assertEqual(self._report().returncode, 0)
                self._tester_state(verdict)
                before = self._head_sha()
                proc = self._commit()
                self.assertEqual(proc.returncode, 1, proc.stdout)
                self.assertEqual(json.loads(proc.stderr)["status"], "TESTER_NOT_PASSED")
                self.assertEqual(self._head_sha(), before)

    def test_commit_allows_a_passed_plan_error_or_unavailable_tester(self):
        for index, verdict in enumerate(("pass", "plan-error", "unavailable")):
            with self.subTest(verdict=verdict):
                # a committed phase is recovered without the gate, so each verdict gets its own batch
                self.repo, self.batch_dir = self._git_batch(f"gaterepo{index}", "001-2026-01-01-x")
                (self.batch_dir / "01-a.md").write_text(PHASE)
                write_status(self.batch_dir)
                self.report_file = self.batch_dir / ".worker-report.json"
                self.commit_file = self.batch_dir / ".worker-commit.json"
                self._stage_change(f"f-{verdict}.txt")
                self.assertEqual(self._report().returncode, 0)
                self._tester_state(verdict)
                proc = self._commit()
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertEqual(json.loads(proc.stdout)["status"], "OK")

    def test_accept_findings_commits_and_records_the_reason(self):
        self._hand_over(tester_verdict=None)
        reason = "ran the check unfiltered: 23 passed"
        proc = self._commit("--accept-findings", reason)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        body = json.loads(proc.stdout)
        entry = json.loads((self.batch_dir / "report.json").read_text())["phases"][-1]
        self.assertEqual(entry["tester"]["accepted"],
                         {"reason": reason, "standing": "open", "gate": "refuse"})
        lines = [line for line in body["statusLines"] if line["label"] == "Tester"]
        self.assertEqual(len(lines), 1, body["statusLines"])
        self.assertEqual(lines[0]["icon"], "warn")
        self.assertIn("accepted", lines[0]["detail"])

    def test_accept_findings_needs_a_reason(self):
        self._hand_over(tester_verdict=None)
        before = self._head_sha()
        proc = self._commit("--accept-findings", "  ")
        self.assertEqual(proc.returncode, 1, proc.stdout)
        self.assertEqual(json.loads(proc.stderr)["status"], "MISSING_REASON")
        self.assertEqual(self._head_sha(), before)

    def test_gate_warn_commits_and_records(self):
        self.run_cfq("settings", "set", "--repo", str(self.repo), "testerCommitGate", "warn",
                     home=self.home, check=True)
        self._hand_over(tester_verdict="absent")
        proc = self._commit()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        entry = json.loads((self.batch_dir / "report.json").read_text())["phases"][-1]
        self.assertEqual(entry["tester"]["accepted"]["gate"], "warn")
        self.assertEqual(entry["tester"]["accepted"]["reason"], "testerCommitGate is warn")

    def test_gate_off_keeps_the_old_behaviour(self):
        self.run_cfq("settings", "set", "--repo", str(self.repo), "testerCommitGate", "off",
                     home=self.home, check=True)
        self._hand_over(tester_verdict="absent")
        proc = self._commit()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        entry = json.loads((self.batch_dir / "report.json").read_text())["phases"][-1]
        self.assertNotIn("accepted", entry.get("tester", {}))

    def test_i_commit_asks_for_the_reports_triggers(self):
        self._hand_over(triggers=["omitted"], checks=[dict(_SKIP, attempted="x", reason="y")])
        proc = self._commit()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        body = json.loads(proc.stdout)
        self.assertEqual(body["verdict"], "ASK")
        self.assertEqual(body["triggers"], ["omitted"])

    def test_commit_lists_a_skipped_check_as_a_warning(self):
        self._hand_over(checks=[dict(_SKIP, attempted="x", reason="y")])
        proc = self._commit()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        body = json.loads(proc.stdout)
        self.assertEqual(body["verdict"], "CONTINUE")
        self.assertEqual(body["triggers"], [])
        self.assertEqual([l["label"] for l in body["statusLines"]], ["Commit", "Check Skipped"])

    # ---- the skipped-check question comes before the commit --------------------------------

    SKIPPED = {"check": "npx playwright test", "status": "skipped",
               "attempted": "npx playwright test", "reason": "Playwright not started"}

    def _verdict_body(self):
        proc = self._worker("verdict", str(self.batch_dir), "--from-file")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)

    def test_skipped_check_is_listed_but_not_asked_before_the_commit(self):
        self._hand_over(checks=[self.SKIPPED])
        body = self._verdict_body()
        self.assertEqual(body["verdict"], "TEST")
        self.assertNotIn("askBeforeCommit", body)
        self.assertEqual([e["check"] for e in body["skippedChecks"]], ["npx playwright test"])

    def test_left_out_dependent_skip_is_not_asked(self):
        skipped = dict(self.SKIPPED, reason="depends on the left-out CLAUDE.md edit: the file is unchanged")
        self._hand_over(checks=[skipped])
        body = self._verdict_body()
        self.assertEqual(body["verdict"], "TEST")
        self.assertNotIn("askBeforeCommit", body)
        self.assertEqual([e["check"] for e in body["skippedChecks"]], ["npx playwright test"])

    def test_no_skipped_check_asks_nothing_before_the_commit(self):
        self._hand_over(checks=[{"check": "unit", "status": "ran", "result": "ok"}])
        body = self._verdict_body()
        self.assertEqual(body["verdict"], "TEST")
        self.assertNotIn("askBeforeCommit", body)

    def test_commit_does_not_raise_skipped_check_again(self):
        self._hand_over(checks=[self.SKIPPED])
        self._verdict_body()
        body = json.loads(self._commit().stdout)
        self.assertEqual(body["verdict"], "CONTINUE")
        self.assertEqual(body["triggers"], [])

    def test_commit_with_a_skipped_check_asks_for_the_report_triggers_only(self):
        self._hand_over(checks=[self.SKIPPED], triggers=["omitted"])
        self._verdict_body()
        body = json.loads(self._commit().stdout)
        self.assertEqual(body["verdict"], "ASK")
        self.assertEqual(body["triggers"], ["omitted"])

    def test_skipped_check_without_tester_continues_from_the_verdict(self):
        source = self._repos_dir / "plain.json"
        source.write_text(json.dumps({"phase": "01-a", "status": "green", "checks": [self.SKIPPED]}))
        self.assertEqual(self._worker("report", str(self.batch_dir), str(source)).returncode, 0)
        self.assertFalse(self.commit_file.exists())
        body = self._verdict_body()
        self.assertEqual(body["verdict"], "CONTINUE")
        self.assertEqual(body["triggers"], [])

    def test_failed_phase_commit_stops_and_keeps_the_handover(self):
        self.assertEqual(self._report().returncode, 0)  # nothing staged
        self._tester_state()
        proc = self._commit()
        self.assertEqual(proc.returncode, 1, proc.stderr)
        body = json.loads(proc.stdout)
        self.assertEqual(body["status"], "NOTHING_STAGED")
        self.assertEqual(body["verdict"], "STOP")
        self.assertTrue(self.report_file.exists())
        self.assertTrue(self.commit_file.exists())


    def test_j_a_second_commit_call_recovers_the_result(self):
        self._hand_over()
        report_text = self.report_file.read_text()
        commit_text = self.commit_file.read_text()
        first = json.loads(self._commit().stdout)
        self.report_file.write_text(report_text)
        self.commit_file.write_text(commit_text)
        head = self._head_sha()
        proc = self._commit()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        body = json.loads(proc.stdout)
        self.assertEqual(body["status"], "OK")
        self.assertIs(body["recovered"], True)
        self.assertEqual(body["sha"], first["sha"])
        self.assertEqual([line["label"] for line in body["statusLines"]], ["Commit"])
        self.assertEqual(body["verdict"], "CONTINUE")
        self.assertEqual(self._head_sha(), head)
        for name in self.HANDOVER_FILES:
            self.assertFalse((self.batch_dir / name).exists(), name)

    def _empty_phase_commit(self, run_real):
        """`cmd_commit` with a `phase commit` that prints nothing; returns (stdout, stderr, exit)."""
        env = {**self._base_env(), "HOME": str(self.home)}
        real = cfq_worker.cfq_run

        def empty(*a, **k):
            if run_real:
                real(*a, env=env)
            return subprocess.CompletedProcess(a, 0, stdout="", stderr="")

        out, err, code = io.StringIO(), io.StringIO(), None
        with mock.patch.object(cfq_worker, "cfq_run", empty), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                cfq_worker.cmd_commit(argparse.Namespace(batch_dir=str(self.batch_dir)))
            except SystemExit as e:
                code = e.code
        return out.getvalue(), err.getvalue(), code

    def test_k_empty_phase_commit_output_is_recovered(self):
        self._hand_over()
        out, err, code = self._empty_phase_commit(True)
        self.assertIsNone(code, err)
        body = json.loads(out)
        self.assertEqual(body["status"], "OK")
        self.assertIs(body["recovered"], True)
        status = json.loads((self.batch_dir / "status.json").read_text())
        self.assertEqual(status["phases"]["01-a"]["status"], "done")
        for name in self.HANDOVER_FILES:
            self.assertFalse((self.batch_dir / name).exists(), name)

    def test_l_empty_phase_commit_output_without_state_still_fails(self):
        self._hand_over()
        out, err, code = self._empty_phase_commit(False)
        self.assertEqual(code, 1)
        body = json.loads(err)
        self.assertEqual(body["status"], "COMMIT_FAILED")
        self.assertIn("no result", body["detail"])
        self.assertIn("exit 0", body["detail"])
        self.assertTrue(self.report_file.exists())
        self.assertTrue(self.commit_file.exists())

    def test_m_a_progress_line_before_the_result_is_no_recovery(self):
        self._hand_over()
        env = {**self._base_env(), "HOME": str(self.home)}
        real = cfq_worker.cfq_run

        def with_progress_line(*a, **k):
            proc = real(*a, env=env)
            return subprocess.CompletedProcess(
                a, proc.returncode,
                stdout="telemetry: 3 turns, 10 out / 20 in (5 cached)\n" + proc.stdout,
                stderr=proc.stderr)

        out, err, code = io.StringIO(), io.StringIO(), None
        with mock.patch.object(cfq_worker, "cfq_run", with_progress_line), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                cfq_worker.cmd_commit(argparse.Namespace(batch_dir=str(self.batch_dir)))
            except SystemExit as e:
                code = e.code
        self.assertIsNone(code, err.getvalue())
        body = json.loads(out.getvalue())
        self.assertEqual(body["status"], "OK")
        self.assertNotIn("recovered", body)
        self.assertFalse(body["statusLines"][0]["text"].endswith("recovered"), body["statusLines"])


if __name__ == "__main__":
    unittest.main()
