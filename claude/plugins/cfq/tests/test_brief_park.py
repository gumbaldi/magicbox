"""Migrated from test-brief-park.sh.

Self-test for scripts/cfq_brief.py (batch listing plus --phase announcement mode) and
scripts/cfq_park.py (batch directory creation, .priority/.dependsOn, Git exclude registration).
"""

import json
import subprocess
import textwrap
import unittest

from cfq_testlib import CfqTestCase, PhaseDirsStatus, write_status

from cfq_brief import parse_phase_body, render_phase  # noqa: E402

POSIX_HOST = {"CFQ_HOST_PLATFORM": "posix"}


class BriefTest(PhaseDirsStatus, CfqTestCase):
    def setUp(self):
        super().setUp()
        self.batch = self._repos_dir / "2026-01-01-briefme"
        self.batch.mkdir(parents=True)
        (self.batch / ".priority").write_text("high\n")
        (self.batch / ".dependsOn").write_text("2026-01-02-otherbatch\n")

        (self.batch / "01-complete.md").write_text(textwrap.dedent("""\
            # Complete phase

            ## Size

            S

            ## Context

            First context line.
            Second context line.

            ## Affected Files

            - `/tmp/example/foo.sh`
            - `/tmp/example/bar.sh`

            ## Verification

            ```bash
            bash tests/test-foo.sh
            echo done
            ```
            """))

        (self.batch / "02-incomplete.md").write_text(textwrap.dedent("""\
            # Incomplete phase

            ## Affected Files

            - `/tmp/example/only.sh`
            """))

    def test_batch_listing(self):
        out = self.run_cfq("brief", str(self.batch), check=True).stdout
        lines = out.splitlines()
        self.assertIn(
            "2026-01-01-briefme  priority=high  phases=2", lines, f"header line wrong: {out}",
        )
        self.assertIn(
            "dependsOn: 2026-01-02-otherbatch", lines, f"dependsOn line missing: {out}",
        )
        self.assertTrue(
            any(l.startswith("01  Complete phase  [S]  First context line. Second context line. ")
                for l in lines),
            f"complete phase line wrong: {out}",
        )
        self.assertTrue(
            any(l.startswith("02  Incomplete phase  [M]") for l in lines),
            f"incomplete phase should default to [M]: {out}",
        )

    def test_phase_announcement_mode(self):
        out = self.run_cfq("brief", str(self.batch), "--phase", "01", check=True).stdout.rstrip("\n")
        self.assertEqual(out, "PHASE 01/02 · Complete phase\n  Size S", f"--phase 01 block wrong: {out}")

    def test_phase_announcement_names_the_worker_when_given(self):
        fields = parse_phase_body((self.batch / "01-complete.md").read_text())
        self.assertEqual(
            render_phase("01", fields, 2, worker="haiku"),
            "PHASE 01/02 · Complete phase\n  Size S · Worker haiku",
        )

    def test_phase_announcement_defaults_size(self):
        out = self.run_cfq("brief", str(self.batch), "--phase", "02", check=True).stdout.rstrip("\n")
        self.assertEqual(out, "PHASE 02/02 · Incomplete phase\n  Size M", f"--phase 02 block wrong: {out}")

    def _summary_phase(self, name, summary):
        batch = self._repos_dir / name
        batch.mkdir(parents=True)
        (batch / "01-sum.md").write_text(
            f"# Summary phase\n\n## Summary\n\n{summary}\n\n## Size\n\nS\n\n"
            "## Context\n\nContext text that must not show.\n\n"
            "## Affected Files\n\n- `/tmp/example/only.sh`\n"
        )
        return batch

    def test_batch_listing_prefers_summary(self):
        batch = self._summary_phase("2026-01-08-sumlist", "Plain words here.")
        out = self.run_cfq("brief", str(batch), check=True).stdout
        self.assertTrue(any(l.startswith("01  Summary phase  [S]  Plain words here.") for l in out.splitlines()), out)
        self.assertNotIn("Context text", out)

    def test_phase_announcement_unknown_number(self):
        proc = self.run_cfq("brief", str(self.batch), "--phase", "99")
        self.assertNotEqual(proc.returncode, 0, "--phase 99 should exit non-zero")
        self.assertEqual(proc.stdout, "", f"--phase 99 should print no partial block: {proc.stdout}")
        self.assertTrue(proc.stderr, "--phase 99 should print a message on stderr")

    def test_phase_announcement_finds_phase_moved_to_done(self):
        done = self.batch / "done"
        done.mkdir()
        (self.batch / "01-complete.md").rename(done / "01-complete.md")
        out = self.run_cfq("brief", str(self.batch), "--phase", "01", check=True).stdout
        self.assertIn(
            "PHASE 01/02 · Complete phase", out.splitlines(),
            f"--phase should find a phase already moved to done/: {out}",
        )

    def test_phase_announcement_finds_phase_moved_to_skipped(self):
        write_status(self.batch, **{"01_complete": "skipped"})
        out = self.run_cfq("brief", str(self.batch), "--phase", "01", check=True).stdout
        self.assertIn(
            "PHASE 01/02 · Complete phase", out.splitlines(),
            f"--phase should find a phase lying in skipped/: {out}",
        )
    def test_default_brief_counts_open_and_error_phases_only(self):
        batch = self._repos_dir / "2026-01-05-states"
        batch.mkdir(parents=True)
        for n, name in (("01", "a"), ("02", "b"), ("03", "c"), ("04", "d")):
            (batch / f"{n}-{name}.md").write_text(f"# Phase {name}\n\n## Affected Files\n")
        write_status(batch, **{"01_a": "done", "02_b": "skipped", "03_c": "error"})

        out = self.run_cfq("brief", str(batch), check=True).stdout
        self.assertIn("2026-01-05-states  phases=2", out.splitlines(), f"header wrong: {out}")
        self.assertEqual(
            [l[:2] for l in out.splitlines()[1:] if l[:2].isdigit()], ["03", "04"], f"rows wrong: {out}",
        )

    def test_with_done_marks_skipped_phases_differently_from_done_ones(self):
        batch = self._repos_dir / "2026-01-06-markers"
        batch.mkdir(parents=True)
        for n, name in (("01", "a"), ("02", "b"), ("03", "c")):
            (batch / f"{n}-{name}.md").write_text(f"# Phase {name}\n\n## Affected Files\n")
        write_status(batch, **{"01_a": "done", "02_b": "skipped"})

        lines = self.run_cfq("brief", str(batch), "--with-done", check=True).stdout.splitlines()
        self.assertIn("2026-01-06-markers  phases=1", lines, f"header wrong: {lines}")
        self.assertTrue(any(l.startswith("✔ 01") for l in lines), f"done marker missing: {lines}")
        self.assertTrue(any(l.startswith("➖ 02") for l in lines), f"skipped marker missing: {lines}")
        self.assertTrue(any(l.startswith("03") for l in lines), f"open row missing: {lines}")
        self.assertFalse(any(l.startswith("✔ 02") for l in lines), f"skipped shown as done: {lines}")

    def test_with_done_flag_lists_done_then_open(self):
        batch = self._repos_dir / "2026-01-04-withdone"
        done_dir = batch / "done"
        done_dir.mkdir(parents=True)
        (done_dir / "01-first.md").write_text("# First phase\n\n## Affected Files\n")
        (batch / "02-second.md").write_text("# Second phase\n\n## Affected Files\n")
        (batch / "03-third.md").write_text("# Third phase\n\n## Affected Files\n")

        default_out = self.run_cfq("brief", str(batch), check=True).stdout
        self.assertIn(
            "2026-01-04-withdone  phases=2", default_out.splitlines(), f"header wrong: {default_out}",
        )
        self.assertFalse(
            any(l.startswith("✔") for l in default_out.splitlines()),
            f"default output must not list done phases: {default_out}",
        )

        out = self.run_cfq("brief", str(batch), "--with-done", check=True).stdout
        lines = out.splitlines()
        self.assertIn(
            "2026-01-04-withdone  phases=2", lines, f"--with-done must still count open only: {out}",
        )
        self.assertTrue(
            any(l.startswith("✔ 01") for l in lines), f"done phase 01 missing: {out}",
        )
        done_idx = next(i for i, l in enumerate(lines) if l.startswith("✔ 01"))
        second_idx = next(i for i, l in enumerate(lines) if l.startswith("02"))
        third_idx = next(i for i, l in enumerate(lines) if l.startswith("03"))
        self.assertLess(done_idx, second_idx, "done phases must print before open phases")
        self.assertLess(second_idx, third_idx, "open phases must stay in number order")

    def test_with_done_all_done_keeps_phases_zero(self):
        batch = self._repos_dir / "2026-01-05-alldone"
        done_dir = batch / "done"
        done_dir.mkdir(parents=True)
        (done_dir / "01-first.md").write_text("# First phase\n\n## Affected Files\n")
        (done_dir / "02-second.md").write_text("# Second phase\n\n## Affected Files\n")

        out = self.run_cfq("brief", str(batch), "--with-done", check=True).stdout
        lines = out.splitlines()
        self.assertIn("2026-01-05-alldone  phases=0", lines, f"phases=0 line wrong: {out}")
        self.assertTrue(any(l.startswith("✔ 01") for l in lines), f"done phase 01 missing: {out}")
        self.assertTrue(any(l.startswith("✔ 02") for l in lines), f"done phase 02 missing: {out}")

    def test_with_done_unknown_flag_rejected(self):
        proc = self.run_cfq("brief", str(self.batch), "--nonsense")
        self.assertNotEqual(proc.returncode, 0, "--nonsense should exit non-zero")
        self.assertEqual(proc.stdout, "", f"--nonsense should print no partial output: {proc.stdout}")
        self.assertTrue(proc.stderr, "--nonsense should print a message on stderr")

    def test_unflagged_batch_omits_priority_clause(self):
        unflagged = self._repos_dir / "2026-01-03-unflagged"
        unflagged.mkdir()
        (unflagged / "01-a.md").write_text("# A phase\n\n## Affected Files\n")
        out = self.run_cfq("brief", str(unflagged), check=True).stdout
        self.assertIn(
            "2026-01-03-unflagged  phases=1", out.splitlines(), f"unflagged header line wrong: {out}",
        )

    def test_goal_line_from_batch_context(self):
        (self.batch / ".batch-context.md").write_text(textwrap.dedent("""\
            # Batch Context

            ## Goal

            First goal line.
            Second goal line.

            ## Decisions

            - Some decision that must not leak into the brief.
            """))
        out = self.run_cfq("brief", str(self.batch), check=True).stdout
        lines = out.splitlines()
        header_idx = lines.index("2026-01-01-briefme  priority=high  phases=2")
        goal_idx = lines.index("goal: First goal line. Second goal line.")
        depends_idx = lines.index("dependsOn: 2026-01-02-otherbatch")
        self.assertEqual(goal_idx, header_idx + 1, f"goal line must directly follow header: {out}")
        self.assertLess(goal_idx, depends_idx, f"goal line must precede dependsOn: {out}")
        self.assertNotIn("Some decision", out, f"## Decisions leaked into brief output: {out}")

    def test_goal_line_cut_at_word_boundary(self):
        long_goal = " ".join(f"word{i}" for i in range(80))
        (self.batch / ".batch-context.md").write_text(f"# Batch Context\n\n## Goal\n\n{long_goal}\n")
        out = self.run_cfq("brief", str(self.batch), check=True).stdout
        goal_line = next(l for l in out.splitlines() if l.startswith("goal: "))
        goal_text = goal_line[len("goal: "):]
        self.assertLessEqual(len(goal_text), 301, f"goal line too long: {goal_line}")
        self.assertTrue(goal_text.endswith("…"), f"goal line must end in an ellipsis: {goal_line}")
        self.assertNotIn(" …", goal_text[-3:], f"cut must land on a word boundary: {goal_line}")
        self.assertTrue(long_goal.startswith(goal_text[:-1].rstrip()), f"cut text must be a prefix: {goal_line}")

    def test_no_batch_context_omits_goal_line(self):
        out = self.run_cfq("brief", str(self.batch), check=True).stdout
        self.assertFalse(
            any(l.startswith("goal:") for l in out.splitlines()), f"unexpected goal line: {out}",
        )

    def test_batch_context_without_goal_heading_omits_goal_line(self):
        (self.batch / ".batch-context.md").write_text("# Batch Context\n\n## Decisions\n\n- x\n")
        out = self.run_cfq("brief", str(self.batch), check=True).stdout
        self.assertFalse(
            any(l.startswith("goal:") for l in out.splitlines()), f"unexpected goal line: {out}",
        )

    def test_batch_context_with_empty_goal_omits_goal_line(self):
        (self.batch / ".batch-context.md").write_text("# Batch Context\n\n## Goal\n\n## Decisions\n\n- x\n")
        out = self.run_cfq("brief", str(self.batch), check=True).stdout
        self.assertFalse(
            any(l.startswith("goal:") for l in out.splitlines()), f"unexpected goal line: {out}",
        )

    def test_with_done_flag_also_prints_goal_line(self):
        (self.batch / ".batch-context.md").write_text("# Batch Context\n\n## Goal\n\nGoal text.\n")
        out = self.run_cfq("brief", str(self.batch), "--with-done", check=True).stdout
        lines = out.splitlines()
        header_idx = lines.index("2026-01-01-briefme  priority=high  phases=2")
        self.assertEqual(lines[header_idx + 1], "goal: Goal text.", f"--with-done goal line wrong: {out}")

    def test_phase_mode_omits_goal_line(self):
        (self.batch / ".batch-context.md").write_text("# Batch Context\n\n## Goal\n\nGoal text.\n")
        out = self.run_cfq("brief", str(self.batch), "--phase", "01", check=True).stdout
        self.assertFalse(
            any(l.startswith("goal:") for l in out.splitlines()), f"--phase must not print goal line: {out}",
        )


class BriefOrchestratorGateTest(PhaseDirsStatus, CfqTestCase):
    """--phase's deterministic mode gate: bin/cfq brief --phase refuses to serve the classic-mode
    phase announcement while orchestratorMode is on for the owning repo, see
    references/orchestrator.md section 6."""
    def setUp(self):
        super().setUp()
        self.repo = self.make_repo("gaterepo")
        self.batch = self.repo / ".claude/cfq/impl/2026-01-01-gateme"
        self.batch.mkdir(parents=True)
        (self.batch / "01-first.md").write_text(textwrap.dedent("""\
            # First phase

            ## Size

            S

            ## Affected Files

            - `/tmp/example/foo.sh`
            """))

    def _set_orchestrator_mode(self, value):
        self.run_cfq(
            "settings", "set", "--repo", str(self.repo), "orchestratorMode", value,
            home=self.home, check=True,
        )

    def test_routine_case_mode_off_prints_announcement(self):
        self._set_orchestrator_mode("false")
        proc = self.run_cfq("brief", str(self.batch), "--phase", "01", home=self.home)
        self.assertEqual(proc.returncode, 0, f"mode off should exit 0: {proc.stderr}")
        self.assertIn("PHASE 01/01 · First phase\n  Size S", proc.stdout, f"announcement missing: {proc.stdout}")

    def test_blocked_case_mode_on_refuses(self):
        self._set_orchestrator_mode("true")
        proc = self.run_cfq("brief", str(self.batch), "--phase", "01", home=self.home)
        self.assertEqual(proc.returncode, 2, f"mode on should exit 2: {proc.stdout} / {proc.stderr}")
        self.assertEqual(proc.stdout, "", f"mode on should print no stdout: {proc.stdout}")
        self.assertIn("MODE_MISMATCH", proc.stderr, f"stderr missing MODE_MISMATCH: {proc.stderr}")
        self.assertIn("worker brief", proc.stderr, f"stderr missing fallback hint: {proc.stderr}")

    def test_fallback_case_classic_fallback_flag_passes_gate(self):
        self._set_orchestrator_mode("true")
        proc = self.run_cfq(
            "brief", str(self.batch), "--phase", "01", "--classic-fallback", home=self.home,
        )
        self.assertEqual(proc.returncode, 0, f"--classic-fallback should exit 0: {proc.stderr}")
        self.assertIn(
            "PHASE 01/01 · First phase\n  Size S", proc.stdout, f"announcement missing: {proc.stdout}",
        )

    def test_unaffected_case_batch_mode_ignores_gate(self):
        self._set_orchestrator_mode("true")
        proc = self.run_cfq("brief", str(self.batch), home=self.home)
        self.assertEqual(proc.returncode, 0, f"batch mode should ignore the gate: {proc.stderr}")
        proc_with_done = self.run_cfq("brief", str(self.batch), "--with-done", home=self.home)
        self.assertEqual(
            proc_with_done.returncode, 0, f"--with-done should ignore the gate: {proc_with_done.stderr}",
        )

    def test_edge_case_batch_dir_outside_queue_layout_has_no_gate(self):
        self._set_orchestrator_mode("true")
        stray = self._repos_dir / "not-under-a-queue"
        stray.mkdir()
        (stray / "01-first.md").write_text("# First phase\n\n## Affected Files\n")
        proc = self.run_cfq("brief", str(stray), "--phase", "01", home=self.home)
        self.assertEqual(
            proc.returncode, 0, f"unresolvable repo root must never gate: {proc.stderr}",
        )
        self.assertIn("PHASE 01/01 · First phase", proc.stdout, f"announcement missing: {proc.stdout}")


class BriefUntitledPhaseTest(PhaseDirsStatus, CfqTestCase):
    """A phase file without a `# ` heading no longer crashes `parse_phase_body` -- the title falls
    back to the file's own stem (`NN-slug`) everywhere brief renders it, see
    .claude/cfq/impl/044-.../05-phase-title-fallback-and-lint.md."""
    def setUp(self):
        super().setUp()
        self.batch = self._repos_dir / "2026-01-08-untitled"
        self.batch.mkdir(parents=True)
        (self.batch / "01-normal-step.md").write_text(textwrap.dedent("""\
            # Normal step

            ## Size

            S

            ## Affected Files

            - `/tmp/example/foo.sh`
            """))
        (self.batch / "02-untitled-step.md").write_text(textwrap.dedent("""\
            ## Size

            M

            ## Affected Files

            - `/tmp/example/bar.sh`
            """))

    def test_overview_shows_stem_for_untitled_phase(self):
        out = self.run_cfq("brief", str(self.batch), "--overview", "--list", check=True).stdout
        self.assertIn("02-untitled-step", out, f"overview row for 02 must show the stem fallback: {out}")
        self.assertNotIn("None", out, f"overview must never print the literal None: {out}")

    def test_with_done_shows_stem_never_none(self):
        out = self.run_cfq("brief", str(self.batch), "--with-done", check=True).stdout
        self.assertIn("02-untitled-step", out, f"brief listing must show the stem fallback: {out}")
        self.assertNotIn("None", out, f"brief listing must never print the literal None: {out}")

    def test_phase_announcement_shows_stem_fallback(self):
        out = self.run_cfq(
            "brief", str(self.batch), "--phase", "02", "--classic-fallback", check=True,
        ).stdout
        self.assertIn(
            "PHASE 02/02 · 02-untitled-step", out, f"--phase announcement must show the stem fallback: {out}",
        )

    def test_normal_phase_title_regression(self):
        out = self.run_cfq(
            "brief", str(self.batch), "--phase", "01", "--classic-fallback", check=True,
        ).stdout
        self.assertIn(
            "PHASE 01/02 · Normal step", out, f"normal phase's own `# ` title regressed: {out}",
        )


class BriefOverviewTest(PhaseDirsStatus, CfqTestCase):
    """`bin/cfq brief <batch-dir> --overview [--list]` -- the short batch header `ifq` prints when
    it starts or resumes a batch, plus the phase table shown at its start gate."""
    def _phase(self, batch, filename, title, size=None, model=None):
        body = f"# {title}\n"
        if size is not None:
            body += f"\n## Size\n\n{size}\n"
        if model is not None:
            body += f"\n## Model\n\n{model}\n"
        body += "\n## Context\n\nCtx line.\n\n## Affected Files\n"
        (batch / filename).write_text(body)

    def _batch(self, name):
        batch = self._repos_dir / name
        batch.mkdir(parents=True)
        return batch

    def _queue_batch(self, repo_name, batch_name, settings=None):
        repo = self._repos_dir / repo_name
        batch = repo / ".claude" / "cfq" / "impl" / batch_name
        batch.mkdir(parents=True)
        if settings is not None:
            (repo / ".claude" / "cfq" / "settings.json").write_text(json.dumps(settings))
        return repo, batch

    def _overview(self, batch, *extra):
        return self.run_cfq(
            "brief", str(batch), "--overview", *extra, env=POSIX_HOST, check=True,
        ).stdout.rstrip("\n")

    def test_header_goal_and_phase_counts_without_the_dropped_blocks(self):
        batch = self._batch("007-2026-02-01-overview")
        (batch / "done").mkdir()
        self._phase(batch, "done/01-first.md", "First phase", "S")
        self._phase(batch, "02-second.md", "Second phase", "M")
        self._phase(batch, "03-third.md", "Third phase", "L")
        (batch / ".batch-context.md").write_text(
            "# Batch Context\n\n## Goal\n\nDo the thing well.\n\n"
            "## Decisions\n\n- A decision.\n\n## Invariants\n\n- An invariant.\n"
        )

        out = self._overview(batch)
        self.assertEqual(out, "\n".join([
            "BATCH 007 · overview",
            "  Goal     Do the thing well.",
            "  Phases   3 · 1 done · 2 open",
        ]))
        for dropped in ("Decisions", "Invariants", "Plans", "→"):
            self.assertNotIn(dropped, self._overview(batch, "--list"))

    def test_error_and_skipped_are_named_only_when_present_and_list_adds_the_table(self):
        batch = self._batch("008-2026-02-02-states")
        for name, title in (("01-a", "A"), ("02-b", "B"), ("03-c", "C"), ("04-d", "D")):
            self._phase(batch, f"{name}.md", f"Phase {title}", "S")
        write_status(batch, **{
            "01_a": "done", "02_b": {"status": "skipped", "reason": "obsolete"}, "03_c": "error",
        })

        self.assertEqual(self._overview(batch, "--list"), "\n".join([
            "BATCH 008 · states",
            "  Phases   4 · 1 done · 2 open · 1 error · 1 skipped",
            "",
            "  #   Phase    Size  Status",
            "  01  Phase A  S     done",
            "  02  Phase B  S     skipped",
            "  03  Phase C  S     error",
            "  04  Phase D  S     open",
        ]))

    def test_goal_wraps_to_at_most_three_lines(self):
        batch = self._batch("010-2026-02-04-longgoal")
        self._phase(batch, "01-x.md", "X phase")
        long_goal = " ".join(f"word{i}" for i in range(80))
        (batch / ".batch-context.md").write_text(f"# Batch Context\n\n## Goal\n\n{long_goal}\n")

        lines = self._overview(batch).splitlines()
        self.assertEqual(len(lines), 5, lines)
        self.assertTrue(lines[1].startswith("  Goal     word0 "), lines)
        for continuation in lines[2:4]:
            self.assertTrue(continuation.startswith(" " * 11 + "word"), lines)
        self.assertTrue(lines[3].endswith("…"), lines)
        self.assertEqual(lines[4], "  Phases   1 · 0 done · 1 open")
        self.assertFalse(any(len(l) > 79 or l.endswith(" ") for l in lines), lines)

    def test_legacy_unnumbered_batch_name(self):
        batch = self._batch("2026-01-06-legacyoverview")
        self._phase(batch, "01-y.md", "Y phase")

        out = self._overview(batch)
        self.assertEqual(out.splitlines()[0], "BATCH 2026-01-06-legacyoverview", out)
        self.assertNotIn("None", out)

    def test_without_status_file_fails(self):
        self.auto_status = False
        batch = self._batch("009-2026-02-03-nostatus")
        self._phase(batch, "01-a.md", "A", "S")

        proc = self.run_cfq("brief", str(batch), "--overview")
        self.assertEqual(proc.returncode, 1, msg=f"stderr = {proc.stderr!r}")
        self.assertIn("status.json", proc.stderr, msg=f"stderr = {proc.stderr!r}")

    def test_list_names_the_resolved_worker_per_phase(self):
        _, batch = self._queue_batch(
            "workerrepo", "018-2026-02-12-workers", {"workerModels": ["sonnet", "haiku"]},
        )
        self._phase(batch, "01-a.md", "Phase a", "S", "haiku")
        self._phase(batch, "02-b.md", "Phase b", "M")
        self._phase(batch, "03-c.md", "Phase c", "S", "haiku")
        write_status(batch, **{"03_c": "error"})

        self.assertEqual(self._overview(batch, "--list").splitlines()[-4:], [
            "  #   Phase    Size  Worker  Status",
            "  01  Phase a  S     haiku   open",
            "  02  Phase b  M     sonnet  open",
            "  03  Phase c  S     sonnet  error",
        ])

    def test_list_has_no_worker_column_without_orchestrator_mode(self):
        _, batch = self._queue_batch(
            "classicrepo", "019-2026-02-13-classic", {"orchestratorMode": False},
        )
        self._phase(batch, "01-a.md", "Phase a", "S", "haiku")

        out = self._overview(batch, "--list")
        self.assertIn("  #   Phase    Size  Status", out.splitlines(), out)
        self.assertNotIn("Worker", out)
        self.assertNotIn("haiku", out)

    def test_report_line_only_with_html_report_on(self):
        repo, batch = self._queue_batch("reportrepo", "028-2026-03-01-report")
        self._phase(batch, "01-a.md", "Phase a")
        url = f"file://{repo}/.claude/cfq/reports/index.html#/batch/028-2026-03-01-report"

        self.assertEqual(self._overview(batch).splitlines()[-1], f"  Report   {url}")
        (repo / ".claude" / "cfq" / "settings.json").write_text('{"htmlReport": false}\n')
        self.assertNotIn("Report", self._overview(batch))

    def test_list_requires_overview(self):
        batch = self._batch("011-2026-02-05-listalone")
        self._phase(batch, "01-a.md", "A phase")

        for extra in ((), ("--with-done",), ("--phase", "01")):
            proc = self.run_cfq("brief", str(batch), "--list", *extra)
            self.assertEqual(proc.returncode, 2, f"{extra}: {proc.stdout}{proc.stderr}")
            self.assertEqual(proc.stdout, "", extra)

    def test_overview_and_with_done_are_mutually_exclusive(self):
        batch = self._batch("012-2026-02-06-mutex")
        self._phase(batch, "01-a.md", "A phase")

        proc = self.run_cfq("brief", str(batch), "--overview", "--with-done")
        self.assertNotEqual(proc.returncode, 0, "--overview and --with-done together should exit non-zero")


class BriefBannerTest(PhaseDirsStatus, CfqTestCase):
    """`bin/cfq brief <batch-dir> --banner [--continue] [--failed <NN>]` -- the closing banner of
    a phase or batch."""
    def _batch(self, name, settings=None):
        repo = self._repos_dir / f"repo-{name}"
        batch = repo / ".claude" / "cfq" / "impl" / name
        batch.mkdir(parents=True)
        if settings is not None:
            (repo / ".claude" / "cfq" / "settings.json").write_text(json.dumps(settings))
        for slug in ("01-a", "02-b"):
            (batch / f"{slug}.md").write_text(f"# {slug}\n")
        url = f"  Report   file://{repo}/.claude/cfq/reports/index.html#/batch/{name}"
        return batch, url

    def _banner(self, batch, *extra):
        return self.run_cfq(
            "brief", str(batch), "--banner", *extra, env=POSIX_HOST, check=True,
        ).stdout.splitlines()

    def test_all_done_is_batch_complete(self):
        batch, url = self._batch("150-2026-04-01-complete")
        write_status(batch, **{"01_a": "done", "02_b": "done"})
        self.assertEqual(self._banner(batch), ["✅ BATCH 150 COMPLETE · 2/2 green", url])

    def test_skipped_phase_is_counted_apart(self):
        batch, url = self._batch("151-2026-04-02-skipped")
        write_status(batch, **{"01_a": "done", "02_b": {"status": "skipped", "reason": "obsolete"}})
        self.assertEqual(
            self._banner(batch), ["✅ BATCH 151 COMPLETE · 1/2 green · 1 skipped", url],
        )

    def test_done_plus_open_is_phase_done_and_continue_keeps_the_headline(self):
        batch, url = self._batch("152-2026-04-03-open")
        write_status(batch, **{"01_a": "done"})
        self.assertEqual(
            self._banner(batch),
            ["✅ PHASE 01/02 DONE · 1 open", "  Next     /clear → /ifq resume", url],
        )
        self.assertEqual(self._banner(batch, "--continue"), ["✅ PHASE 01/02 DONE · 1 open"])

    def test_error_phase_or_failed_option_is_phase_failed(self):
        batch, url = self._batch("153-2026-04-04-failed")
        write_status(batch, **{"01_a": "done"})
        expected = ["❌ PHASE 02/02 FAILED · batch stopped", url]
        self.assertEqual(self._banner(batch, "--failed", "02"), expected)
        write_status(batch, **{"01_a": "done", "02_b": "error"})
        self.assertEqual(self._banner(batch), expected)

    def test_nothing_done_is_batch_paused(self):
        batch, url = self._batch("154-2026-04-05-paused")
        self.assertEqual(
            self._banner(batch),
            ["➖ BATCH 154 PAUSED · 2 open", "  Next     /clear → /ifq resume", url],
        )

    def test_unnumbered_batch_and_html_report_off(self):
        batch, _ = self._batch("2026-04-06-legacy", settings={"htmlReport": False})
        write_status(batch, **{"01_a": "done", "02_b": "done"})
        self.assertEqual(self._banner(batch), ["✅ BATCH 2026-04-06-legacy COMPLETE · 2/2 green"])

    def test_banner_options_need_the_banner_mode(self):
        batch, _ = self._batch("155-2026-04-07-flags")
        for extra in (("--continue",), ("--failed", "01"), ("--banner", "--overview")):
            proc = self.run_cfq("brief", str(batch), *extra)
            self.assertEqual(proc.returncode, 2, f"{extra}: {proc.stdout}{proc.stderr}")
            self.assertEqual(proc.stdout, "", extra)


class BriefRemovedFlagsTest(PhaseDirsStatus, CfqTestCase):
    """The plan review digest modes are gone; `brief` rejects their flags like any unknown one."""
    def test_removed_flags_are_rejected(self):
        batch = self._repos_dir / "060-2026-03-01-removed"
        batch.mkdir(parents=True)
        (batch / "01-a.md").write_text("# A\n\n## Size\n\nS\n")
        for flag in ("--review", "--gate", "--changed"):
            r = self.run_cfq("brief", str(batch), flag)
            self.assertNotEqual(r.returncode, 0, flag)
            self.assertIn("unrecognized arguments", r.stderr, flag)
            self.assertNotIn("Traceback", r.stderr, flag)


class ParkTest(CfqTestCase):
    def setUp(self):
        super().setUp()
        self.park_home = self._repos_dir / "parkhome"
        self.park_home.mkdir()
        self.parkrepo = self.make_repo("parkrepo")

    def _park(self, batch, priority, *depends_on):
        return self.run_cfq(
            "park", str(self.parkrepo), batch, priority, *depends_on, home=self.park_home,
        ).stdout.strip()

    def test_park_creates_priority_and_depends_on(self):
        d1 = self._park("2026-01-01-test", "high", "2026-01-01-dep-a", "2026-01-01-dep-b")
        batchdir = self.parkrepo / ".claude/cfq/impl/2026-01-01-test"
        self.assertEqual(d1, str(batchdir), f"printed dir wrong: {d1}")
        self.assertEqual((batchdir / ".priority").read_text().strip(), "high", "\".priority\" wrong")
        self.assertEqual(
            (batchdir / ".dependsOn").read_text().strip(),
            "2026-01-01-dep-a\n2026-01-01-dep-b",
            f"\".dependsOn\" wrong: {(batchdir / '.dependsOn').read_text()}",
        )
        exclude = (self.parkrepo / ".git/info/exclude").read_text()
        self.assertIn(".claude/cfq/impl/\n", exclude, "git exclude entry missing")
        repos_json = (self.park_home / ".claude/cfq/repos.json").read_text()
        self.assertIn(str(self.parkrepo), repos_json, "repo not registered")

        # no dependsOn entries -> no file; normal priority -> no .priority file either
        self._park("2026-01-02-nodeps", "normal")
        self.assertFalse(
            (self.parkrepo / ".claude/cfq/impl/2026-01-02-nodeps/.dependsOn").exists(),
            ".dependsOn should not exist when no entries were passed",
        )
        self.assertFalse(
            (self.parkrepo / ".claude/cfq/impl/2026-01-02-nodeps/.priority").exists(),
            ".priority should not exist for normal priority",
        )

        # re-park an existing high batch as normal: .priority must be removed, not left stale
        d1normal = self._park("2026-01-01-test", "normal")
        self.assertEqual(d1, d1normal, "re-park printed a different dir")
        self.assertFalse(
            (batchdir / ".priority").exists(), "re-park to normal should remove .priority",
        )

        # re-run with the same arguments: idempotent, no duplicate exclude line
        before = (self.parkrepo / ".git/info/exclude").read_text()
        d1again = self._park("2026-01-01-test", "high", "2026-01-01-dep-a", "2026-01-01-dep-b")
        after = (self.parkrepo / ".git/info/exclude").read_text()
        self.assertEqual(d1, d1again, "second run printed a different dir")
        self.assertEqual(before, after, "second run duplicated the exclude entry")
        self.assertEqual(
            after.count("# BEGIN cfq-managed"), 1, "exclude block not exactly once",
        )

    def test_park_plan_style_marker(self):
        batchdir = self.parkrepo / ".claude/cfq/impl/2026-01-04-style"
        marker = batchdir / ".planStyle"
        self._park("2026-01-04-style", "normal")
        self.assertFalse(marker.exists(), "no flag on a new batch writes no .planStyle")
        self.run_cfq("park", str(self.parkrepo), "2026-01-04-style", "normal", "--plan-style", "lean",
                     home=self.park_home, check=True)
        self.assertEqual(marker.read_text().strip(), "lean")
        self._park("2026-01-04-style", "normal")
        self.assertEqual(marker.read_text().strip(), "lean", "a park without the flag leaves .planStyle")
        self.run_cfq("park", str(self.parkrepo), "2026-01-04-style", "normal", "--plan-style", "detailed",
                     home=self.park_home, check=True)
        self.assertFalse(marker.exists(), "--plan-style detailed removes .planStyle")

    def test_park_invalid_plan_style_rejected(self):
        proc = self.run_cfq("park", str(self.parkrepo), "2026-01-04-bad", "normal", "--plan-style", "fancy",
                            home=self.park_home)
        self.assertNotEqual(proc.returncode, 0)

    def test_park_invalid_priority_rejected(self):
        proc = self.run_cfq(
            "park", str(self.parkrepo), "2026-01-03-bad", "nope", home=self.park_home,
        )
        self.assertNotEqual(proc.returncode, 0, "invalid priority should exit non-zero")

    # ---- planning-marker lifecycle (phase 01 of batch 043: the marker is born at `batch
    # allocate`, not at `park` -- these three cover park's remaining role, the fallback for a
    # caller that skips allocate) --------------------------------------------------------------

    def test_park_on_new_dir_writes_planning(self):
        # a caller that skips `batch allocate` and parks directly still gets a marker, since the
        # directory park creates itself is brand new
        batchdir = self.parkrepo / ".claude/cfq/impl/2026-01-10-freshpark"
        self.assertFalse(batchdir.exists(), "fixture must start without the batch directory")
        self._park("2026-01-10-freshpark", "normal")
        self.assertTrue(
            (batchdir / ".planning").is_file(), "park on a brand-new directory did not write .planning",
        )

    def test_park_refreshes_existing_planning(self):
        batchdir = self.parkrepo / ".claude/cfq/impl/2026-01-11-refresh"
        batchdir.mkdir(parents=True)
        old = "2026-01-01T00:00:00+00:00\n"
        (batchdir / ".planning").write_text(old)

        proc = self.run_cfq(
            "park", str(self.parkrepo), "2026-01-11-refresh", "normal", home=self.park_home,
        )
        self.assertEqual(proc.returncode, 0, f"park should exit 0: {proc.stderr}")
        self.assertEqual(
            proc.stdout.strip(), str(batchdir), f"stdout must be exactly the batch path: {proc.stdout!r}",
        )
        self.assertEqual(proc.stderr, "", f"refreshing an existing marker must not warn: {proc.stderr!r}")
        self.assertNotEqual(
            (batchdir / ".planning").read_text(), old, "park did not refresh the existing .planning marker",
        )

    def test_park_after_ready_does_not_resurrect_planning(self):
        batch = "2026-01-12-afterready"
        batchdir = self.parkrepo / ".claude/cfq/impl" / batch
        self._park(batch, "normal")
        self.assertTrue((batchdir / ".planning").exists(), "fixture setup: first park must write .planning")

        self.run_cfq("batch", "ready", str(batchdir), home=self.park_home, check=True)
        self.assertFalse((batchdir / ".planning").exists(), "fixture setup: batch ready must remove .planning")

        proc = self.run_cfq(
            "park", str(self.parkrepo), batch, "high", home=self.park_home,
        )
        self.assertEqual(proc.returncode, 0, f"re-park after ready should still exit 0: {proc.stderr}")
        self.assertEqual(
            proc.stdout.strip(), str(batchdir), f"stdout must be exactly the batch path: {proc.stdout!r}",
        )
        self.assertFalse(
            (batchdir / ".planning").exists(), "re-park after `batch ready` must not resurrect .planning",
        )
        self.assertIn("already ready", proc.stderr, f"stderr missing the already-ready warning: {proc.stderr!r}")
        self.assertEqual(
            (batchdir / ".priority").read_text().strip(), "high",
            ".priority must still be rewritten from the second call's arguments",
        )

    # ---- status.json follows the phase files (batch 051 phase 02) -----------------------------

    def _phase_status(self, batchdir):
        return {
            k: v["status"]
            for k, v in json.loads((batchdir / "status.json").read_text())["phases"].items()
        }

    def test_park_lists_adds_and_drops_phase_files(self):
        batch = "2026-01-14-statuspark"
        batchdir = self.parkrepo / ".claude/cfq/impl" / batch
        batchdir.mkdir(parents=True)
        (batchdir / "01-a.md").write_text("# A\n")
        (batchdir / "02-b.md").write_text("# B\n")
        self._park(batch, "normal")
        self.assertEqual(self._phase_status(batchdir), {"01-a": "open", "02-b": "open"})
        (batchdir / "03-c.md").write_text("# C\n")
        self._park(batch, "normal")
        self.assertEqual(
            self._phase_status(batchdir), {"01-a": "open", "02-b": "open", "03-c": "open"},
        )
        (batchdir / "02-b.md").unlink()
        self._park(batch, "normal")
        self.assertEqual(self._phase_status(batchdir), {"01-a": "open", "03-c": "open"})

    def test_park_without_allocate_still_ends_with_a_status_file(self):
        self._park("2026-01-15-noalloc", "normal")
        batchdir = self.parkrepo / ".claude/cfq/impl/2026-01-15-noalloc"
        self.assertEqual(self._phase_status(batchdir), {})

    def test_park_with_an_invalid_status_file_fails_and_keeps_it(self):
        batch = "2026-01-16-badstatus"
        batchdir = self.parkrepo / ".claude/cfq/impl" / batch
        batchdir.mkdir(parents=True)
        (batchdir / "status.json").write_text("{not json")
        proc = self.run_cfq("park", str(self.parkrepo), batch, "normal", home=self.park_home)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("STATUS_FILE_INVALID", proc.stderr)
        self.assertEqual((batchdir / "status.json").read_text(), "{not json")


class ParkFromPlanTest(CfqTestCase):
    """`park ... --from-plan <path>` consumes the plan-inbox entry `cfq note list` showed --
    see phase 05's .batch-context.md and
    .claude/cfq/impl/.../05-plan-inbox-list-and-consume.md."""

    def setUp(self):
        super().setUp()
        self.park_home = self._repos_dir / "parkhome-fromplan"
        self.park_home.mkdir()
        self.parkrepo = self.make_repo("parkrepo-fromplan")
        self.plan_dir = self.parkrepo / ".claude" / "cfq" / "plan"
        self.plan_dir.mkdir(parents=True)
        self.entry = self.plan_dir / "2026-01-01-finding.md"
        self.entry.write_text("# Finding\n\nsomething\n")

    def _park(self, batch, from_plan=None, priority="normal"):
        args = ["park", str(self.parkrepo), batch, priority]
        if from_plan is not None:
            entries = from_plan if isinstance(from_plan, (list, tuple)) else [from_plan]
            for entry in entries:
                args += ["--from-plan", str(entry)]
        return self.run_cfq(*args, home=self.park_home)

    def test_normal_move_into_plan_done(self):
        proc = self._park("2026-02-01-batch", from_plan=self.entry)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        moved = self.plan_dir / "done" / self.entry.name
        self.assertTrue(moved.is_file(), "entry should have moved into plan/done/")
        self.assertFalse(self.entry.exists(), "entry should no longer be at its original path")
        self.assertEqual(moved.read_text(), "# Finding\n\nsomething\n")

    def test_rerun_of_the_same_call_is_a_noop(self):
        self._park("2026-02-01-batch", from_plan=self.entry)
        moved = self.plan_dir / "done" / self.entry.name
        before = moved.read_text()

        proc = self._park("2026-02-01-batch", from_plan=self.entry)
        self.assertEqual(proc.returncode, 0, f"re-run must be a no-op, not an error: {proc.stderr}")
        self.assertEqual(moved.read_text(), before, "already-consumed entry must stay unchanged")

    def test_path_outside_plan_dir_is_rejected(self):
        outside = self._repos_dir / "outside.md"
        outside.write_text("not a plan entry\n")

        proc = self._park("2026-02-02-batch", from_plan=outside)
        self.assertNotEqual(proc.returncode, 0, "a path outside plan/ must be rejected")
        self.assertTrue(outside.exists(), "the outside file must be left untouched")
        self.assertFalse(
            (self.plan_dir / "done").exists(), "nothing should be moved on a rejected path",
        )

    def test_missing_plan_done_dir_is_created(self):
        done_dir = self.plan_dir / "done"
        self.assertFalse(done_dir.exists())
        proc = self._park("2026-02-03-batch", from_plan=self.entry)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(done_dir.is_dir())

    def test_name_collision_in_plan_done_gets_a_suffix(self):
        done_dir = self.plan_dir / "done"
        done_dir.mkdir(parents=True)
        entry = self.plan_dir / "2026-01-01-x.md"
        entry.write_text("B")
        (done_dir / "2026-01-01-x.md").write_text("A")

        proc = self._park("2026-02-04-batch", from_plan=entry)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual((done_dir / "2026-01-01-x.md").read_text(), "A")
        self.assertEqual((done_dir / "2026-01-01-x-2.md").read_text(), "B")
        self.assertFalse(entry.exists(), "the source must be gone")

    def test_second_collision_in_plan_done_gets_suffix_3(self):
        done_dir = self.plan_dir / "done"
        done_dir.mkdir(parents=True)
        entry = self.plan_dir / "2026-01-01-x.md"
        entry.write_text("C")
        (done_dir / "2026-01-01-x.md").write_text("A")
        (done_dir / "2026-01-01-x-2.md").write_text("B")

        proc = self._park("2026-02-04-batch", from_plan=entry)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual((done_dir / "2026-01-01-x.md").read_text(), "A")
        self.assertEqual((done_dir / "2026-01-01-x-2.md").read_text(), "B")
        self.assertEqual((done_dir / "2026-01-01-x-3.md").read_text(), "C")
        self.assertFalse(entry.exists())

    def test_one_collision_among_three_entries_holds_none_back(self):
        done_dir = self.plan_dir / "done"
        done_dir.mkdir(parents=True)
        first = self.plan_dir / "2026-01-01-a.md"
        middle = self.plan_dir / "2026-01-02-b.md"
        last = self.plan_dir / "2026-01-03-c.md"
        for f, body in ((first, "1"), (middle, "2"), (last, "3")):
            f.write_text(body)
        (done_dir / "2026-01-02-b.md").write_text("old")

        proc = self._park("2026-02-04-batch", from_plan=[first, middle, last])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        for f in (first, middle, last):
            self.assertFalse(f.exists(), f"{f.name} must be gone")
        self.assertEqual((done_dir / "2026-01-01-a.md").read_text(), "1")
        self.assertEqual((done_dir / "2026-01-02-b.md").read_text(), "old")
        self.assertEqual((done_dir / "2026-01-02-b-2.md").read_text(), "2")
        self.assertEqual((done_dir / "2026-01-03-c.md").read_text(), "3")

    def test_park_without_the_flag_is_unaffected(self):
        proc = self._park("2026-02-05-batch")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertFalse((self.plan_dir / "done").exists(), "no --from-plan means no move at all")
        self.assertTrue(self.entry.exists(), "the plan entry must be left untouched")

    def test_repeatable_flag_moves_every_valid_entry(self):
        second = self.plan_dir / "2026-01-02-second-finding.md"
        second.write_text("# Second finding\n\nsomething else\n")

        proc = self._park("2026-02-06-batch", from_plan=[self.entry, second])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        done = self.plan_dir / "done"
        self.assertTrue((done / self.entry.name).is_file(), "first entry should have moved")
        self.assertTrue((done / second.name).is_file(), "second entry should have moved")
        self.assertFalse(self.entry.exists(), "first entry should no longer be at its original path")
        self.assertFalse(second.exists(), "second entry should no longer be at its original path")

    def test_one_invalid_path_among_several_moves_nothing(self):
        outside = self._repos_dir / "outside-multi.md"
        outside.write_text("not a plan entry\n")

        proc = self._park("2026-02-07-batch", from_plan=[self.entry, outside])
        self.assertNotEqual(proc.returncode, 0, "an invalid path among several must be rejected")
        self.assertTrue(self.entry.exists(), "the valid entry must be left in place, not moved")
        self.assertTrue(outside.exists(), "the outside file must be left untouched")
        self.assertFalse(
            (self.plan_dir / "done").exists(),
            "nothing should be moved when any one of the paths is invalid",
        )

    def test_retried_park_with_entries_already_in_plan_done_is_a_noop(self):
        second = self.plan_dir / "2026-01-03-third-finding.md"
        second.write_text("# Third finding\n\nsomething else again\n")

        self._park("2026-02-08-batch", from_plan=[self.entry, second])
        done = self.plan_dir / "done"
        first_before = (done / self.entry.name).read_text()
        second_before = (done / second.name).read_text()

        proc = self._park("2026-02-08-batch", from_plan=[self.entry, second])
        self.assertEqual(proc.returncode, 0, f"retried park must be a no-op, not an error: {proc.stderr}")
        self.assertEqual((done / self.entry.name).read_text(), first_before, "first entry must stay unchanged")
        self.assertEqual((done / second.name).read_text(), second_before, "second entry must stay unchanged")

    # --- batch 050 phase 07: fromPlan ledger ---

    def _from_plan(self, batch):
        path = self.parkrepo / ".claude" / "cfq" / "impl" / batch / "report.json"
        return json.loads(path.read_text()).get("fromPlan")

    def test_single_entry_recorded(self):
        proc = self._park("2026-03-01-batch", from_plan=self.entry)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self._from_plan("2026-03-01-batch"), [self.entry.name])

    def test_two_entries_recorded_sorted(self):
        second = self.plan_dir / "2026-01-02-second-finding.md"
        second.write_text("# Second\n")
        self._park("2026-03-02-batch", from_plan=[second, self.entry])
        self.assertEqual(
            self._from_plan("2026-03-02-batch"), sorted([self.entry.name, second.name]),
        )

    def test_repeated_park_leaves_list_unchanged(self):
        self._park("2026-03-03-batch", from_plan=self.entry)
        proc = self._park("2026-03-03-batch", from_plan=self.entry)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self._from_plan("2026-03-03-batch"), [self.entry.name])

    def test_missing_report_json_gets_standard_skeleton(self):
        self._park("2026-03-04-batch", from_plan=self.entry)
        path = self.parkrepo / ".claude" / "cfq" / "impl" / "2026-03-04-batch" / "report.json"
        data = json.loads(path.read_text())
        self.assertEqual(data["batch"], "2026-03-04-batch")
        self.assertEqual(data["phases"], [])
        self.assertIn("started", data)

    def test_no_flag_creates_no_report_json(self):
        self._park("2026-03-05-batch")
        path = self.parkrepo / ".claude" / "cfq" / "impl" / "2026-03-05-batch" / "report.json"
        self.assertFalse(path.exists())


class ParsePhaseBodySectionBoundaryTest(unittest.TestCase):
    def test_routine_context_stays_unchanged(self):
        body = textwrap.dedent("""\
            # Some phase

            ## Context

            Line one.
            Line two.

            ## Affected Files

            - `/tmp/example/foo.sh`
            """)
        fields = parse_phase_body(body)
        self.assertEqual(fields["context"], "Line one. Line two. ")
        self.assertEqual(fields["files"], ["foo.sh"])

    def test_one_line_context_does_not_swallow_next_heading(self):
        body = textwrap.dedent("""\
            # Some phase

            ## Context

            Only line.

            ## Affected Files

            - `/tmp/example/foo.sh`
            """)
        fields = parse_phase_body(body)
        self.assertEqual(fields["context"], "Only line. ")
        self.assertNotIn("## Affected Files", fields["context"])
        self.assertEqual(fields["files"], ["foo.sh"])

    def test_one_line_context_heading_on_very_next_line(self):
        body = textwrap.dedent("""\
            # Some phase

            ## Context
            Only line.
            ## Affected Files
            - `/tmp/example/foo.sh`
            """)
        fields = parse_phase_body(body)
        self.assertEqual(fields["context"], "Only line. ")
        self.assertNotIn("## Affected Files", fields["context"])
        self.assertEqual(fields["files"], ["foo.sh"])

    def test_empty_context(self):
        body = textwrap.dedent("""\
            # Some phase

            ## Context
            ## Affected Files
            - `/tmp/example/foo.sh`
            """)
        fields = parse_phase_body(body)
        self.assertEqual(fields["context"], "")
        self.assertEqual(fields["files"], ["foo.sh"])

    def test_empty_size(self):
        body = textwrap.dedent("""\
            # Some phase

            ## Size

            ## Context

            Ctx line.
            """)
        fields = parse_phase_body(body)
        self.assertIsNone(fields["size"])
        self.assertEqual(fields["context"], "Ctx line. ")

    def test_size_then_verification_still_parses(self):
        body = textwrap.dedent("""\
            # Some phase

            ## Size

            S

            ## Verification

            ```bash
            echo ok
            ```
            """)
        fields = parse_phase_body(body)
        self.assertEqual(fields["size"], "S")
        self.assertEqual(fields["check"], "echo ok")

    def test_fenced_size_heading_is_not_the_size(self):
        body = textwrap.dedent("""\
            # Some phase

            ## Summary

            Example of a plan:

            ```markdown
            ## Size
            XL
            ```

            ## Size

            M
            """)
        fields = parse_phase_body(body)
        self.assertEqual(fields["size"], "M")
        self.assertEqual(fields["summary"], "Example of a plan: ```markdown ## Size XL ```")

    def test_fenced_context_heading_does_not_start_a_capture(self):
        body = textwrap.dedent("""\
            # Some phase

            ## Summary

            ```markdown
            ## Context
            Fake one.
            Fake two.
            ```

            ## Context

            Real one.
            Real two.

            ## Affected Files

            - `/tmp/example/foo.sh`
            """)
        fields = parse_phase_body(body)
        self.assertEqual(fields["context"], "Real one. Real two. ")
        self.assertEqual(fields["files"], ["foo.sh"])

    def test_fenced_heading_does_not_end_or_start_affected_files(self):
        body = textwrap.dedent("""\
            # Some phase

            ## Affected Files

            - `/tmp/example/foo.sh`

            ```markdown
            ## Verification
            ```

            - `/tmp/example/bar.sh`

            ## Verification

            ```bash
            echo ok
            ```
            """)
        fields = parse_phase_body(body)
        self.assertEqual(fields["files"], ["foo.sh", "bar.sh"])
        self.assertEqual(fields["check"], "echo ok")

    def test_fenced_title_line_is_not_the_title(self):
        body = textwrap.dedent("""\
            ```markdown
            # Not the title
            ```

            # Real title
            """)
        self.assertEqual(parse_phase_body(body)["title"], "Real title")

    def test_changes_steps_keep_a_fenced_heading_inside_the_first_step(self):
        body = textwrap.dedent("""\
            # Some phase

            ## Changes

            1. First step shows:
            ```markdown
            ## Example
            ```
            2. Second step.

            ## Verification

            ```bash
            echo ok
            ```
            """)
        steps = parse_phase_body(body)["steps"]
        self.assertEqual([s["lead"] for s in steps], ["First step shows:", "Second step."])
        self.assertEqual(steps[0]["details"], 1)


if __name__ == "__main__":
    unittest.main()


class PhaseModelHeadingTest(PhaseDirsStatus, CfqTestCase):
    """The optional `## Model` heading: parsed like `## Size`; the announcement names only the
    worker model its caller resolved."""

    def _batch(self, name, model_block):
        batch = self._repos_dir / name
        batch.mkdir(parents=True)
        (batch / "01-first.md").write_text(
            "# First phase\n\n## Size\n\nS\n\n" + model_block
            + "## Context\n\nCtx line.\n\n## Affected Files\n\n- `/tmp/example/foo.sh`\n"
        )
        return batch

    def test_routine_model_parses_and_is_not_part_of_the_announcement(self):
        fields = parse_phase_body("# P\n\n## Size\n\nS\n\n## Model\n\nhaiku\n\n## Context\n\nx\n")
        self.assertEqual(fields["model"], "haiku")
        self.assertEqual(render_phase("01", fields, 1), "PHASE 01/01 · P\n  Size S")

    def test_edge_empty_heading_gives_none_and_renders_like_no_heading(self):
        body = "# P\n\n## Size\n\nS\n\n## Model\n\n## Context\n\nx\n"
        fields = parse_phase_body(body)
        self.assertIsNone(fields["model"])
        self.assertEqual(fields["context"], "x ")
        plain = parse_phase_body("# P\n\n## Size\n\nS\n\n## Context\n\nx\n")
        self.assertIsNone(plain["model"])
        self.assertEqual(render_phase("01", fields, 1), render_phase("01", plain, 1))

    def test_edge_capitalised_model_is_lowercased(self):
        fields = parse_phase_body("# P\n\n## Model\n\nHaiku extra words\n")
        self.assertEqual(fields["model"], "haiku")

    def test_model_section_effort_and_reason_lines(self):
        body = (
            "# T\n\n## Size\n\nS\n\n## Model\n\nhaiku\nEffort: Medium\n"
            "Reason: every edit is spelled out\n\n## Context\n\nx\n"
        )
        fields = parse_phase_body(body)
        self.assertEqual(
            (fields["model"], fields["effort"], fields["reason"]),
            ("haiku", "medium", "every edit is spelled out"),
        )
        bare = parse_phase_body("# T\n\n## Size\n\nS\n\n## Model\n\nhaiku\n\n## Context\n\nx\n")
        self.assertIsNone(bare["effort"])
        self.assertIsNone(bare["reason"])
        none = parse_phase_body("# T\n\n## Size\n\nS\n\n## Context\n\nEffort: low\nReason: y\n")
        self.assertEqual((none["model"], none["effort"], none["reason"]), (None, None, None))
        empty = parse_phase_body("# T\n\n## Model\n\nhaiku\nEffort:\n")
        self.assertIsNone(empty["effort"])

    def test_classic_phase_output_names_no_worker_and_no_model(self):
        batch = self._batch("model-classic", "## Model\n\nhaiku\n\n")
        expected = ["PHASE 01/01 · First phase", "  Size S"]
        for extra in ((), ("--classic-fallback",)):
            out = self.run_cfq("brief", str(batch), "--phase", "01", *extra, check=True).stdout
            self.assertEqual(out.splitlines(), expected)
