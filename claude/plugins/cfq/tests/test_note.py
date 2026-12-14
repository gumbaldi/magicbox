"""Behavior tests for bin/cfq note plan|todo (scripts/cfq_note.py).

Replaces the agent composing `plan/<YYYY-MM-DD>-<slug>.md` / `todo/<YYYY-MM-DD>-<slug>.md`
itself -- date, slug normalisation and target directory are convention (see phase 04's
.batch-context.md and .claude/cfq/impl/.../04-note-ready-probe-and-skills.md).
"""

import datetime
import json
import pathlib
import subprocess
import time
import unittest

from cfq_testlib import CFQ_BIN, CfqTestCase
from cfq_lib import phase_state
from cfq_lib import text as cfq_text


class NoteTest(CfqTestCase):
    def setUp(self):
        super().setUp()
        self.repo = self.make_repo()
        self.today = datetime.date.today().isoformat()

    def _body_file(self, content="# Title\n\nbody\n"):
        f = self._repos_dir / "body.md"
        f.write_text(content)
        return f

    def _run_cfq_stdin(self, *args, stdin_text, check=False):
        # subprocess input= piping -- run_cfq itself has no stdin support, and adding it there is
        # out of this phase's scope (cfq_testlib.py is not in Affected Files).
        env = self._base_env()
        env["HOME"] = str(self.home)
        return subprocess.run(
            [str(CFQ_BIN), *args], input=stdin_text, capture_output=True, text=True,
            env=env, check=check,
        )

    def test_plan_entry_written_at_expected_path(self):
        body = self._body_file("# Finding\n\nsomething noticed\n")
        out = self.run_cfq(
            "note", "plan", str(self.repo), "Merge Batch 019", str(body), check=True,
        ).stdout.strip()

        expected = self.repo / ".claude" / "cfq" / "plan" / f"{self.today}-merge-batch-019.md"
        self.assertEqual(out, str(expected))
        self.assertEqual(expected.read_text(), "# Finding\n\nsomething noticed\n")

        inbox = self.home / ".claude" / "cfq" / "framework-inbox"
        self.assertFalse(
            inbox.exists(), "note plan without --framework must never create the inbox directory"
        )

    def test_todo_entry_written_at_expected_path(self):
        body = self._body_file("# Do the thing\n\none sentence.\n\ncheck: true\n")
        out = self.run_cfq(
            "note", "todo", str(self.repo), "follow up", str(body), check=True,
        ).stdout.strip()

        expected = self.repo / ".claude" / "cfq" / "todo" / f"{self.today}-follow-up.md"
        self.assertEqual(out, str(expected))
        self.assertEqual(
            expected.read_text(), "# Do the thing\n\none sentence.\n\ncheck: true\n"
        )

    def test_slug_normalisation_spaces_capitals_trailing_period(self):
        body = self._body_file("# Title\n\nbody\n\ncheck: true\n")
        out = self.run_cfq(
            "note", "todo", str(self.repo), "Merge  Batch. ", str(body), check=True,
        ).stdout.strip()
        expected = self.repo / ".claude" / "cfq" / "todo" / f"{self.today}-merge-batch.md"
        self.assertEqual(out, str(expected))

    def test_slug_normalising_to_empty_string_is_an_error(self):
        body = self._body_file("# Title\n\nbody\n\ncheck: true\n")
        proc = self.run_cfq("note", "todo", str(self.repo), "...", str(body))
        self.assertNotEqual(proc.returncode, 0, "an empty-after-normalisation slug must fail")
        target_dir = self.repo / ".claude" / "cfq" / "todo"
        self.assertFalse(
            any(target_dir.glob(f"{self.today}-*.md")) if target_dir.is_dir() else False,
            "no file should have been written for an empty slug",
        )

    def test_existing_target_fails_and_leaves_it_unchanged(self):
        body = self._body_file()
        self.run_cfq("note", "plan", str(self.repo), "dup", str(body), check=True)
        target = self.repo / ".claude" / "cfq" / "plan" / f"{self.today}-dup.md"
        before = target.read_text()

        body2 = self._body_file("different content\n")
        proc = self.run_cfq("note", "plan", str(self.repo), "dup", str(body2))
        self.assertNotEqual(proc.returncode, 0, "writing onto an existing entry must fail")
        self.assertIn("EXISTS", proc.stderr)
        self.assertEqual(target.read_text(), before, "existing entry's bytes must be unchanged")

    def test_missing_body_file_fails(self):
        missing = self._repos_dir / "does-not-exist.md"
        proc = self.run_cfq("note", "plan", str(self.repo), "whatever", str(missing))
        self.assertNotEqual(proc.returncode, 0, "a missing body file must fail")

    # `-` reads the body from stdin instead of a file -- the fix for a planning session unable to
    # write a body anywhere a write-guard hook allows (see .batch-context.md / this phase's
    # Context §1).
    def test_plan_with_stdin_body_writes_entry(self):
        proc = self._run_cfq_stdin(
            "note", "plan", str(self.repo), "stdin finding", "-",
            stdin_text="# Stdin finding\n\nfound via stdin\n", check=True,
        )
        expected = self.repo / ".claude" / "cfq" / "plan" / f"{self.today}-stdin-finding.md"
        self.assertEqual(proc.stdout.strip(), str(expected))
        self.assertEqual(expected.read_text(), "# Stdin finding\n\nfound via stdin\n")

    def test_todo_with_stdin_body_writes_entry(self):
        proc = self._run_cfq_stdin(
            "note", "todo", str(self.repo), "stdin todo", "-",
            stdin_text="# Stdin todo\n\ncheck: true\n", check=True,
        )
        expected = self.repo / ".claude" / "cfq" / "todo" / f"{self.today}-stdin-todo.md"
        self.assertEqual(proc.stdout.strip(), str(expected))
        self.assertEqual(expected.read_text(), "# Stdin todo\n\ncheck: true\n")

    def test_stdin_body_empty_fails_with_empty_body(self):
        proc = self._run_cfq_stdin(
            "note", "plan", str(self.repo), "empty stdin", "-", stdin_text="",
        )
        self.assertNotEqual(proc.returncode, 0, "an empty stdin body must fail")
        self.assertIn("EMPTY_BODY", proc.stderr)
        target_dir = self.repo / ".claude" / "cfq" / "plan"
        self.assertFalse(
            any(target_dir.glob(f"{self.today}-*.md")) if target_dir.is_dir() else False,
            "no file should have been written for an empty stdin body",
        )

    # A slug that already carries a (repeated) date prefix -- e.g. copied from another entry's
    # filename -- must not double up in the written filename.
    def test_slug_with_repeated_date_prefix_is_stripped(self):
        body = self._body_file("# Title\n\nbody\n")
        out = self.run_cfq(
            "note", "plan", str(self.repo), "2026-09-23-2026-09-23-foo", str(body), check=True,
        ).stdout.strip()
        expected = self.repo / ".claude" / "cfq" / "plan" / f"{self.today}-foo.md"
        self.assertEqual(out, str(expected))

    # A body with no `# ` title must never be rejected -- a title is derived from the slug and
    # prepended, with a stderr warning naming it.
    def test_body_without_h1_gets_derived_title_and_warning(self):
        body = self._body_file("no title here\n\nbody text\n")
        proc = self.run_cfq(
            "note", "plan", str(self.repo), "some finding", str(body), check=True,
        )
        expected = self.repo / ".claude" / "cfq" / "plan" / f"{self.today}-some-finding.md"
        self.assertEqual(proc.stdout.strip(), str(expected))
        content = expected.read_text()
        self.assertTrue(content.startswith("# Some finding\n\n"), content)
        self.assertIn("no title here", content)
        self.assertIn("derived", proc.stderr)

    # Inverted: a body that already opens with `# ` gets no derived title and no warning.
    def test_body_with_h1_gets_no_derived_title_or_warning(self):
        body = self._body_file("# Already titled\n\nbody text\n")
        proc = self.run_cfq(
            "note", "plan", str(self.repo), "already titled", str(body), check=True,
        )
        expected = self.repo / ".claude" / "cfq" / "plan" / f"{self.today}-already-titled.md"
        self.assertEqual(expected.read_text(), "# Already titled\n\nbody text\n")
        self.assertEqual(proc.stderr, "")

    # `note todo` with neither a `check:` nor a `due:` line is refused: nothing could ever close
    # or remind anyone of such an entry.
    def test_todo_without_check_or_due_is_refused(self):
        body = self._body_file("# Do the thing\n\none sentence, no check line.\n")
        proc = self.run_cfq("note", "todo", str(self.repo), "no check", str(body))
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("check:", proc.stderr)
        self.assertIn("due:", proc.stderr)
        target_dir = self.repo / ".claude" / "cfq" / "todo"
        self.assertFalse(any(target_dir.glob("*.md")) if target_dir.is_dir() else False)

    def test_todo_with_due_is_accepted(self):
        body = self._body_file("# Do the thing\n\nwait for it.\n\ndue: 2099-01-01\n")
        proc = self.run_cfq("note", "todo", str(self.repo), "has due", str(body))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        expected = self.repo / ".claude" / "cfq" / "todo" / f"{self.today}-has-due.md"
        self.assertEqual(proc.stdout.strip(), str(expected))
        self.assertIn("due: 2099-01-01", expected.read_text())

    # Inverted: a body that does carry a check: line prints no warning at all.
    def test_todo_with_check_line_has_no_warning(self):
        body = self._body_file("# Do the thing\n\none sentence.\n\ncheck: true\n")
        proc = self.run_cfq("note", "todo", str(self.repo), "has check", str(body), check=True)
        self.assertEqual(proc.stderr, "")

    # Edge case: an indented check: line must still be recognised -- the warning has to match
    # what _sweep_card actually executes, which strips the line before matching CHECK_RE.
    def test_todo_with_indented_check_line_has_no_warning(self):
        body = self._body_file("# Do the thing\n\none sentence.\n\n    check: true\n")
        proc = self.run_cfq(
            "note", "todo", str(self.repo), "indented check", str(body), check=True,
        )
        self.assertEqual(proc.stderr, "")

    def test_plan_with_no_check_line_has_no_warning(self):
        body = self._body_file("# Finding\n\nsomething noticed, no check line.\n")
        proc = self.run_cfq("note", "plan", str(self.repo), "a finding", str(body), check=True)
        self.assertEqual(proc.stderr, "")

    def _inbox_dir(self):
        return self.home / ".claude" / "cfq" / "framework-inbox"

    # frameworkRepo unset: --framework always lands in the global inbox, never the repo's own
    # plan/.
    def test_framework_flag_unset_writes_to_global_inbox(self):
        body = self._body_file("# cfq finding\n\nabout cfq itself\n")
        out = self.run_cfq(
            "note", "plan", "--framework", str(self.repo), "cfq finding", str(body), check=True,
        ).stdout.strip()

        expected = self._inbox_dir() / f"{self.today}-cfq-finding.md"
        self.assertEqual(out, str(expected))
        self.assertEqual(expected.read_text(), "# cfq finding\n\nabout cfq itself\n")

        repo_plan_dir = self.repo / ".claude" / "cfq" / "plan"
        self.assertFalse(
            any(repo_plan_dir.glob("*.md")) if repo_plan_dir.is_dir() else False,
            "no entry should land in the repo's own plan/ when frameworkRepo is unset",
        )

    # frameworkRepo set to the repo itself: --framework writes the ordinary plan/ entry, nothing
    # in the inbox.
    def test_framework_flag_when_repo_is_framework_repo_writes_ordinary_plan_entry(self):
        self.run_cfq(
            "settings", "set", "frameworkRepo", str(self.repo), home=self.home, check=True
        )
        body = self._body_file("# cfq finding\n\nabout cfq itself\n")
        out = self.run_cfq(
            "note", "plan", "--framework", str(self.repo), "cfq finding", str(body), check=True,
        ).stdout.strip()

        expected = self.repo / ".claude" / "cfq" / "plan" / f"{self.today}-cfq-finding.md"
        self.assertEqual(out, str(expected))
        self.assertEqual(expected.read_text(), "# cfq finding\n\nabout cfq itself\n")

        inbox = self._inbox_dir()
        self.assertFalse(
            any(inbox.glob("*.md")) if inbox.is_dir() else False,
            "nothing should land in the inbox when the target repo is frameworkRepo",
        )

    # frameworkRepo set to a *different* repo: the entry still goes to the inbox, never into the
    # other repo -- the cross-repo write stays impossible.
    def test_framework_flag_with_different_framework_repo_still_uses_inbox(self):
        other = self.make_repo("framework-repo")
        self.run_cfq("settings", "set", "frameworkRepo", str(other), home=self.home, check=True)

        body = self._body_file("# cfq finding\n\nabout cfq itself\n")
        out = self.run_cfq(
            "note", "plan", "--framework", str(self.repo), "cfq finding", str(body), check=True,
        ).stdout.strip()

        expected = self._inbox_dir() / f"{self.today}-cfq-finding.md"
        self.assertEqual(out, str(expected))

        other_plan_dir = other / ".claude" / "cfq" / "plan"
        self.assertFalse(
            any(other_plan_dir.glob("*.md")) if other_plan_dir.is_dir() else False,
            "the cross-repo write must stay impossible -- a session never writes into a second repo",
        )
        repo_plan_dir = self.repo / ".claude" / "cfq" / "plan"
        self.assertFalse(
            any(repo_plan_dir.glob("*.md")) if repo_plan_dir.is_dir() else False,
        )

    # note import <repo> with frameworkRepo == <repo> and two inbox entries: both files move into
    # <repo>/.claude/cfq/plan/, the inbox is empty afterwards.
    def test_import_moves_entries_when_repo_is_framework_repo(self):
        body1 = self._body_file("# finding one\n\nbody one\n")
        self.run_cfq(
            "note", "plan", "--framework", str(self.repo), "finding one", str(body1), check=True,
        )
        body2 = self._body_file("# finding two\n\nbody two\n")
        self.run_cfq(
            "note", "plan", "--framework", str(self.repo), "finding two", str(body2), check=True,
        )

        inbox = self._inbox_dir()
        self.assertEqual(
            len(list(inbox.glob("*.md"))), 2, "both entries should be in the inbox before import"
        )

        self.run_cfq(
            "settings", "set", "frameworkRepo", str(self.repo), home=self.home, check=True
        )

        out = self.json_out(
            self.run_cfq("note", "import", str(self.repo), check=True)
        )
        expected_one = self.repo / ".claude" / "cfq" / "plan" / f"{self.today}-finding-one.md"
        expected_two = self.repo / ".claude" / "cfq" / "plan" / f"{self.today}-finding-two.md"
        self.assertEqual(out["status"], "OK")
        self.assertCountEqual(out["imported"], [str(expected_one), str(expected_two)])
        self.assertEqual(expected_one.read_text(), "# finding one\n\nbody one\n")
        self.assertEqual(expected_two.read_text(), "# finding two\n\nbody two\n")
        self.assertEqual(list(inbox.glob("*.md")), [], "inbox must be empty after import")

    # note import <repo> with frameworkRepo unset or pointing elsewhere: exit 0, nothing moved.
    def test_import_skips_when_repo_is_not_framework_repo(self):
        out = self.json_out(self.run_cfq("note", "import", str(self.repo), check=True))
        self.assertEqual(out, {"status": "OK", "imported": [], "skipped": "not frameworkRepo"})

        other = self.make_repo("elsewhere")
        self.run_cfq("settings", "set", "frameworkRepo", str(other), home=self.home, check=True)
        out = self.json_out(self.run_cfq("note", "import", str(self.repo), check=True))
        self.assertEqual(out, {"status": "OK", "imported": [], "skipped": "not frameworkRepo"})

    # Collision case: an inbox entry whose filename already exists in plan/ stays in the inbox
    # and is reported in errors; the other entries still import. Nothing is ever overwritten.
    def test_import_collision_stays_in_inbox_others_still_import(self):
        body1 = self._body_file("# finding\n\ninbox body\n")
        self.run_cfq(
            "note", "plan", "--framework", str(self.repo), "finding", str(body1), check=True,
        )
        body2 = self._body_file("# other finding\n\nother body\n")
        self.run_cfq(
            "note", "plan", "--framework", str(self.repo), "other finding", str(body2), check=True,
        )
        self.run_cfq(
            "settings", "set", "frameworkRepo", str(self.repo), home=self.home, check=True
        )

        plan_dir = self.repo / ".claude" / "cfq" / "plan"
        plan_dir.mkdir(parents=True, exist_ok=True)
        colliding = plan_dir / f"{self.today}-finding.md"
        colliding.write_text("already there\n")

        out = self.json_out(self.run_cfq("note", "import", str(self.repo), check=True))
        expected_other = plan_dir / f"{self.today}-other-finding.md"
        self.assertEqual(out["status"], "OK")
        self.assertEqual(out["imported"], [str(expected_other)])
        self.assertIn(str(colliding), out.get("errors", []))
        self.assertEqual(colliding.read_text(), "already there\n", "existing entry must not be overwritten")
        self.assertEqual(expected_other.read_text(), "# other finding\n\nother body\n")

        inbox = self._inbox_dir()
        remaining = list(inbox.glob("*.md"))
        self.assertEqual(len(remaining), 1, "the colliding entry must stay in the inbox")
        self.assertEqual(remaining[0].name, f"{self.today}-finding.md")

    # The merge entry is gone: merging a batch branch is the user's own step, so the verb is
    # not part of `note` and writes nothing.
    def test_merge_todo_verb_is_rejected_and_writes_nothing(self):
        proc = self.run_cfq("note", "merge-todo", str(self.repo), "cfq/030-x")
        self.assertNotEqual(proc.returncode, 0)
        todo = self.repo / ".claude" / "cfq" / "todo"
        self.assertEqual(list(todo.rglob("*")) if todo.exists() else [], [])

    # Empty/missing inbox directory: exit 0, imported: [], no directory created as a side effect.
    def test_import_with_missing_inbox_directory(self):
        self.run_cfq(
            "settings", "set", "frameworkRepo", str(self.repo), home=self.home, check=True
        )
        inbox = self._inbox_dir()
        self.assertFalse(inbox.exists(), "inbox must not exist yet for this test to be meaningful")

        out = self.json_out(self.run_cfq("note", "import", str(self.repo), check=True))
        self.assertEqual(out["status"], "OK")
        self.assertEqual(out["imported"], [])
        self.assertFalse(inbox.exists(), "importing must not create the inbox directory")


class NoteLedgerTest(CfqTestCase):
    """`note plan|todo` record the entry in the origin batch's report.json `notes`
    list (batch 050 phase 07): zero model tokens, entries written before it get no link."""

    BATCH = "050-2026-10-04-ledger"

    def setUp(self):
        super().setUp()
        self.repo = self.make_repo()
        self.impl = self.repo / ".claude" / "cfq" / "impl"
        self.batch_dir = self.impl / self.BATCH
        self.batch_dir.mkdir(parents=True)
        (self.batch_dir / "02-b.md").write_text("# B\n")
        (self.batch_dir / "03-c.md").write_text("# C\n")
        phase_state.init(self.batch_dir)
        phase_state.sync_files(self.batch_dir)
        (self.batch_dir / "report.json").write_text(
            json.dumps({"repo": str(self.repo), "batch": self.BATCH, "phases": []})
        )

    def _lock(self, session="s1", batch=None):
        (self.repo / ".claude" / "cfq" / ".lock").write_text(
            json.dumps({"session_id": session, "batch": batch or self.BATCH, "at": "x"})
        )

    def _notes(self, batch_dir=None):
        data = json.loads(((batch_dir or self.batch_dir) / "report.json").read_text())
        return data.get("notes")

    def _note(self, kind, slug, body, *extra, session="s1", batch_flag=None):
        args = ["note", kind, str(self.repo), slug, "-", *extra]
        if batch_flag:
            args += ["--batch", batch_flag]
        env = {"CLAUDE_CODE_SESSION_ID": session} if session else {}
        run_env = self._base_env()
        run_env["HOME"] = str(self.home)
        run_env.pop("CLAUDE_CODE_SESSION_ID", None)
        run_env.update(env)
        return subprocess.run(
            [str(CFQ_BIN), *args], input=body, capture_output=True, text=True, env=run_env,
        )

    def test_plan_recorded_for_lock_holder(self):
        self._lock()
        proc = self._note("plan", "a finding", "# Found it\n\nbody\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        written = pathlib.Path(proc.stdout.strip())
        notes = self._notes()
        self.assertEqual(len(notes), 1)
        self.assertEqual(
            {k: v for k, v in notes[0].items() if k != "at"},
            {"kind": "plan", "file": written.name, "title": "Found it", "phase": "02-b",
             "framework": False},
        )
        self.assertTrue(notes[0]["at"])

    def test_todo_recorded_for_lock_holder(self):
        self._lock()
        proc = self._note("todo", "do it", "# Do it\n\ncheck: true\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        notes = self._notes()
        self.assertEqual(notes[0]["kind"], "todo")
        self.assertEqual(notes[0]["phase"], "02-b")
        self.assertEqual(notes[0]["title"], "Do it")

    def test_second_note_appends(self):
        self._lock()
        self._note("plan", "one", "# One\n")
        self._note("plan", "two", "# Two\n")
        self.assertEqual([n["title"] for n in self._notes()], ["One", "Two"])

    def test_other_session_or_no_lock_records_nothing(self):
        self._lock(session="other")
        proc = self._note("plan", "a finding", "# F\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIsNone(self._notes())
        (self.repo / ".claude" / "cfq" / ".lock").unlink()
        proc = self._note("plan", "another", "# F2\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIsNone(self._notes())
        self.assertTrue(any((self.repo / ".claude" / "cfq" / "plan").glob("*-another.md")))

    def test_explicit_batch_without_open_phase_has_null_phase(self):
        phase_state.transition(self.batch_dir, "02-b", "done")
        phase_state.transition(self.batch_dir, "03-c", "done")
        proc = self._note("todo", "late", "# Late\n\ncheck: true\n", session=None, batch_flag=self.BATCH)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIsNone(self._notes()[0]["phase"])

    def test_errored_phase_is_the_open_phase(self):
        phase_state.transition(self.batch_dir, "02-b", "error")
        self._lock()
        proc = self._note("plan", "after error", "# After error\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self._notes()[0]["phase"], "02-b")

    def test_skipped_phase_moves_the_open_phase_on(self):
        phase_state.transition(self.batch_dir, "02-b", "skipped", reason="not needed")
        self._lock()
        proc = self._note("plan", "after skip", "# After skip\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self._notes()[0]["phase"], "03-c")

    def test_missing_status_file_records_null_phase(self):
        (self.batch_dir / "status.json").unlink()
        self._lock()
        proc = self._note("plan", "no status", "# No status\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIsNone(self._notes()[0]["phase"])

    def test_explicit_batch_found_in_impl_done(self):
        done = self.impl / "done"
        done.mkdir()
        self.batch_dir.rename(done / self.BATCH)
        proc = self._note("todo", "late", "# Late\n\ncheck: true\n", session=None, batch_flag=self.BATCH)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(len(self._notes(done / self.BATCH)), 1)

    def test_framework_inbox_entry_recorded_with_framework_true(self):
        self._lock()
        proc = self._note("plan", "cfq thing", "# Cfq thing\n", "--framework")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(self._notes()[0]["framework"])

    def test_missing_report_json_creates_nothing(self):
        (self.batch_dir / "report.json").unlink()
        self._lock()
        proc = self._note("plan", "a finding", "# F\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertFalse((self.batch_dir / "report.json").exists())

    def test_unknown_explicit_batch_warns_but_writes_entry(self):
        proc = self._note("plan", "a finding", "# F\n", session=None, batch_flag="nope")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("nope", proc.stderr)
        self.assertEqual(len(proc.stderr.strip().splitlines()), 1)
        self.assertTrue(any((self.repo / ".claude" / "cfq" / "plan").glob("*-a-finding.md")))


class NoteCloseTest(CfqTestCase):
    """Behavior tests for `bin/cfq note close` -- the plan-inbox close path for an entry whose fix
    landed incidentally rather than through `park --from-plan`. See phase 02's .batch-context.md
    and .claude/cfq/impl/038-2026-09-23-framework-bugfixes/02-note-stdin-close-writer.md."""

    def setUp(self):
        super().setUp()
        self.repo = self.make_repo()
        self.plan_dir = self.repo / ".claude" / "cfq" / "plan"
        self.today = datetime.date.today().isoformat()

    def _write_entry(self, filename, content, directory=None):
        d = directory if directory is not None else self.plan_dir
        d.mkdir(parents=True, exist_ok=True)
        f = d / filename
        f.write_text(content)
        return f

    def test_close_moves_entry_and_appends_closed_section(self):
        entry = self._write_entry(f"{self.today}-fixed.md", "# Fixed\n\nsomething noticed.\n")

        out = self.json_out(
            self.run_cfq(
                "note", "close", str(self.repo), entry.name,
                "--reason", "fixed incidentally in phase 01", check=True,
            )
        )
        self.assertEqual(out["status"], "OK")

        done = self.plan_dir / "done" / entry.name
        self.assertEqual(out["closed"], [str(done)])
        self.assertFalse(entry.exists())
        self.assertTrue(done.exists())

        content = done.read_text()
        self.assertIn("# Fixed\n\nsomething noticed.\n", content)
        self.assertIn("## Closed", content)
        self.assertIn("fixed incidentally in phase 01", content)
        self.assertIn(self.today, content)

    def test_close_two_entries_in_one_call(self):
        one = self._write_entry(f"{self.today}-one.md", "# One\n\nbody\n")
        two = self._write_entry(f"{self.today}-two.md", "# Two\n\nbody\n")

        out = self.json_out(
            self.run_cfq(
                "note", "close", str(self.repo), one.name, two.name,
                "--reason", "both landed already", check=True,
            )
        )
        done_dir = self.plan_dir / "done"
        self.assertCountEqual(
            out["closed"], [str(done_dir / one.name), str(done_dir / two.name)],
        )
        self.assertFalse(one.exists())
        self.assertFalse(two.exists())
        self.assertTrue((done_dir / one.name).exists())
        self.assertTrue((done_dir / two.name).exists())
        for f in (done_dir / one.name, done_dir / two.name):
            self.assertIn("both landed already", f.read_text())

    def test_close_accepts_absolute_path(self):
        entry = self._write_entry(f"{self.today}-abs.md", "# Abs\n\nbody\n")

        out = self.json_out(
            self.run_cfq(
                "note", "close", str(self.repo), str(entry), "--reason", "closed by path", check=True,
            )
        )
        self.assertEqual(out["status"], "OK")
        self.assertTrue((self.plan_dir / "done" / entry.name).exists())

    def test_close_on_path_outside_plan_fails_invalid_path(self):
        todo_dir = self.repo / ".claude" / "cfq" / "todo"
        entry = self._write_entry(f"{self.today}-todo.md", "# Todo\n\nbody\n", directory=todo_dir)

        proc = self.run_cfq(
            "note", "close", str(self.repo), str(entry), "--reason", "wrong queue",
        )
        self.assertNotEqual(proc.returncode, 0, "closing a todo/ entry must fail")
        self.assertIn("INVALID_PATH", proc.stderr)
        self.assertTrue(entry.exists(), "the todo/ entry must be left untouched")

    def test_close_on_missing_entry_fails_not_found(self):
        proc = self.run_cfq(
            "note", "close", str(self.repo), "does-not-exist.md", "--reason", "gone",
        )
        self.assertNotEqual(proc.returncode, 0, "closing a missing entry must fail")
        self.assertIn("NOT_FOUND", proc.stderr)

    def test_close_with_name_taken_in_plan_done_gets_a_suffix(self):
        done_dir = self.plan_dir / "done"
        earlier = self._write_entry("2026-01-01-x.md", "A", directory=done_dir)
        entry = self._write_entry("2026-01-01-x.md", "# X\n\nbody\n")

        out = self.json_out(
            self.run_cfq("note", "close", str(self.repo), entry.name, "--reason", "r", check=True)
        )
        suffixed = done_dir / "2026-01-01-x-2.md"
        self.assertEqual(out["closed"], [str(suffixed)])
        self.assertFalse(entry.exists())
        self.assertTrue(suffixed.read_text().rstrip("\n").endswith("r"))
        self.assertIn("## Closed", suffixed.read_text())
        self.assertEqual(earlier.read_text(), "A", "the earlier archived file must stay as it was")

    def test_close_several_entries_one_colliding_closes_every_entry(self):
        done_dir = self.plan_dir / "done"
        earlier = self._write_entry("2026-01-02-b.md", "A", directory=done_dir)
        one = self._write_entry("2026-01-01-a.md", "# A\n\nbody\n")
        two = self._write_entry("2026-01-02-b.md", "# B\n\nbody\n")
        three = self._write_entry("2026-01-03-c.md", "# C\n\nbody\n")

        out = self.json_out(
            self.run_cfq(
                "note", "close", str(self.repo), one.name, two.name, three.name,
                "--reason", "r", check=True,
            )
        )
        self.assertEqual(
            out["closed"],
            [
                str(done_dir / "2026-01-01-a.md"),
                str(done_dir / "2026-01-02-b-2.md"),
                str(done_dir / "2026-01-03-c.md"),
            ],
        )
        for f in (one, two, three):
            self.assertFalse(f.exists())
        self.assertEqual(earlier.read_text(), "A")

    def test_close_never_touches_todo(self):
        # A close call naming only a plan/ entry must never create or touch todo/done/.
        entry = self._write_entry(f"{self.today}-plan-only.md", "# Plan only\n\nbody\n")
        self.run_cfq(
            "note", "close", str(self.repo), entry.name, "--reason", "done", check=True,
        )
        todo_done = self.repo / ".claude" / "cfq" / "todo" / "done"
        self.assertFalse(todo_done.exists())


class NoteListTest(CfqTestCase):
    """Behavior tests for `bin/cfq note list` -- renders the plan/ inbox without consuming it,
    see phase 05's .batch-context.md and .claude/cfq/impl/.../05-plan-inbox-list-and-consume.md."""

    def setUp(self):
        super().setUp()
        self.repo = self.make_repo()
        self.plan_dir = self.repo / ".claude" / "cfq" / "plan"

    def _write_entry(self, filename, content):
        self.plan_dir.mkdir(parents=True, exist_ok=True)
        f = self.plan_dir / filename
        f.write_text(content)
        return f

    def test_three_entries_mixed_creation_order_sorted_output(self):
        # Written out of filename order on purpose -- the listing must sort by filename, not by
        # creation order.
        self._write_entry("2026-01-03-third.md", "# Third\n\nbody\n")
        self._write_entry("2026-01-01-first.md", "# First\n\nbody\n")
        self._write_entry("2026-01-02-second.md", "# Second\n\nbody\n")

        out = self.json_out(self.run_cfq("note", "list", str(self.repo), check=True))
        self.assertEqual(
            [e["filename"] for e in out],
            ["2026-01-01-first.md", "2026-01-02-second.md", "2026-01-03-third.md"],
        )
        self.assertEqual(out[0]["date"], "2026-01-01")
        self.assertEqual(out[0]["slug"], "first")
        self.assertEqual(out[0]["title"], "First")
        self.assertEqual(out[0]["path"], str(self.plan_dir / "2026-01-01-first.md"))

    def test_entry_with_no_heading_falls_back_to_first_non_empty_line(self):
        self._write_entry("2026-01-01-noheading.md", "\nJust a plain first line.\n\nMore body.\n")
        out = self.json_out(self.run_cfq("note", "list", str(self.repo), check=True))
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["title"], "Just a plain first line.")
        self.assertEqual(out[0]["excerpt"], "More body.")

    def test_single_long_paragraph_excerpt_is_truncated_with_ellipsis(self):
        long_line = " ".join(f"word{i}" for i in range(60))
        self.assertGreater(len(long_line), 200)
        self._write_entry("2026-01-01-long.md", f"# Long finding\n\n{long_line}\n")

        out = self.json_out(self.run_cfq("note", "list", str(self.repo), check=True))
        excerpt = out[0]["excerpt"]
        self.assertLessEqual(len(excerpt), 201, f"excerpt too long: {excerpt!r}")
        self.assertTrue(excerpt.endswith("…"), f"excerpt must end in an ellipsis: {excerpt!r}")
        self.assertTrue(long_line.startswith(excerpt[:-1].rstrip()), f"cut text must be a prefix: {excerpt!r}")

    def test_plan_done_entry_is_not_listed(self):
        self._write_entry("2026-01-01-visible.md", "# Visible\n\nbody\n")
        done_dir = self.plan_dir / "done"
        done_dir.mkdir(parents=True)
        (done_dir / "2026-01-01-consumed.md").write_text("# Consumed\n\nbody\n")

        out = self.json_out(self.run_cfq("note", "list", str(self.repo), check=True))
        self.assertEqual([e["filename"] for e in out], ["2026-01-01-visible.md"])

    def test_empty_plan_dir_returns_empty_list(self):
        self.plan_dir.mkdir(parents=True)
        proc = self.run_cfq("note", "list", str(self.repo))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self.json_out(proc), [])

    def test_missing_plan_dir_returns_empty_list(self):
        self.assertFalse(self.plan_dir.exists())
        proc = self.run_cfq("note", "list", str(self.repo))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self.json_out(proc), [])

    def test_text_rendering_lists_date_title_and_excerpt(self):
        self._write_entry("2026-01-01-first.md", "# First finding\n\nsomething noticed here.\n")
        out = self.run_cfq(
            "note", "list", str(self.repo), "--text", check=True,
        ).stdout
        self.assertIn("2026-01-01  First finding  something noticed here.", out.splitlines())
        self.assertNotIn("&nbsp;", out, "padding must use real spaces, never HTML entities")

    def test_text_rendering_empty_inbox(self):
        self.plan_dir.mkdir(parents=True)
        out = self.run_cfq(
            "note", "list", str(self.repo), "--text", check=True,
        ).stdout
        self.assertIn("No planning requests waiting in the queue.", out)

    def _inbox_dir(self):
        return self.home / ".claude" / "cfq" / "framework-inbox"

    # Routine: two plan/ entries, no frameworkRepo configured -- header counts only them, one
    # row per entry (date + title, no excerpt), rows in filename order (oldest first).
    def test_overview_two_entries_no_excerpt_oldest_first(self):
        self._write_entry("2026-01-02-second.md", "# Second finding\n\nsome body text.\n")
        self._write_entry("2026-01-01-first.md", "# First finding\n\nsome body text.\n")

        out = self.run_cfq(
            "note", "list", str(self.repo), "--overview", check=True,
        ).stdout

        expected_rows = cfq_text.table(
            [["2026-01-01", "First finding"], ["2026-01-02", "Second finding"]]
        )
        self.assertEqual(
            out.splitlines(), ["INBOX  2 entries"] + expected_rows,
        )
        self.assertNotIn("some body text", out, "the overview must never carry the excerpt")

    # Edge, empty: no plan/ dir at all (and no frameworkRepo configured) -- exactly one line.
    def test_overview_empty_inbox_is_a_single_line(self):
        self.assertFalse(self.plan_dir.exists())
        out = self.run_cfq(
            "note", "list", str(self.repo), "--overview", check=True,
        ).stdout
        self.assertEqual(out, "INBOX  empty\n")

    # Edge, framework repo: repo is frameworkRepo, one plan/ entry plus one file in the global
    # framework inbox -- the header counts both, names the framework count, the framework row
    # carries the `framework` tag, and the inbox file is untouched afterwards (read-only).
    def test_overview_in_framework_repo_lists_framework_inbox_too(self):
        self.run_cfq(
            "settings", "set", "frameworkRepo", str(self.repo), home=self.home, check=True,
        )
        self._write_entry("2026-01-01-first.md", "# First finding\n\nbody\n")

        inbox = self._inbox_dir()
        inbox.mkdir(parents=True)
        fw_file = inbox / "2026-01-02-fw-finding.md"
        fw_file.write_text("# FW finding\n\nabout cfq itself\n")

        out = self.run_cfq(
            "note", "list", str(self.repo), "--overview", check=True,
        ).stdout

        expected_rows = cfq_text.table([
            ["2026-01-01", "First finding"],
            ["2026-01-02", "FW finding", "framework"],
        ])
        self.assertEqual(
            out.splitlines(),
            ["INBOX  2 entries · 1 framework not imported"] + expected_rows,
        )
        self.assertTrue(fw_file.exists(), "--overview must never move or consume the entry")
        self.assertEqual(fw_file.read_text(), "# FW finding\n\nabout cfq itself\n")

    # Fallback, other repo: same global framework-inbox file, this repo is not frameworkRepo --
    # the framework entry never shows up and the header has no framework part.
    def test_overview_in_non_framework_repo_hides_framework_inbox(self):
        other = self.make_repo("framework-repo")
        self.run_cfq("settings", "set", "frameworkRepo", str(other), home=self.home, check=True)

        self._write_entry("2026-01-01-first.md", "# First finding\n\nbody\n")
        inbox = self._inbox_dir()
        inbox.mkdir(parents=True)
        (inbox / "2026-01-02-fw-finding.md").write_text("# FW finding\n\nabout cfq itself\n")

        out = self.run_cfq(
            "note", "list", str(self.repo), "--overview", check=True,
        ).stdout

        expected_rows = cfq_text.table([["2026-01-01", "First finding"]])
        self.assertEqual(out.splitlines(), ["INBOX  1 entries"] + expected_rows)
        self.assertNotIn("framework", out)
        self.assertNotIn("FW finding", out)

    # --overview and --text are mutually exclusive: passing both is a usage error, not a silent
    # pick of one over the other.
    def test_overview_and_text_together_is_a_usage_error(self):
        proc = self.run_cfq("note", "list", str(self.repo), "--overview", "--text")
        self.assertNotEqual(proc.returncode, 0)

    # ---- --detail (batch 044 phase 07) ---------------------------------------------------------

    # Routine: an entry shaped like the real ones (# Title, ## Finding, paragraph, ## Location, ...)
    # -- the header matches --overview's, then date/title, the absolute path, and the ## Finding
    # paragraph wrapped and indented.
    def test_detail_renders_date_title_path_and_excerpt(self):
        body = (
            "# Title\n\n"
            "## Finding\n\n"
            "This is what happened, described in enough words to be a real paragraph.\n\n"
            "## Location\n\n"
            "somewhere/file.py:10\n"
        )
        entry = self._write_entry("2026-01-01-first.md", body)

        out = self.run_cfq("note", "list", str(self.repo), "--detail", check=True).stdout
        expected_excerpt = cfq_text.wrap(
            "This is what happened, described in enough words to be a real paragraph.",
            width=68, indent="    ", max_lines=4,
        )
        expected = "\n".join(
            ["INBOX  1 entries", "  2026-01-01  Title", f"    {entry}"] + expected_excerpt
        ) + "\n"
        self.assertEqual(out, expected)
        self.assertNotIn("&nbsp;", out, "padding must use real spaces, never HTML entities")

    # Edge: an entry with no ## headings (plain paragraphs after the title) -- its first paragraph.
    def test_detail_with_no_subheadings_uses_first_paragraph(self):
        body = "# Plain title\n\nJust a plain first paragraph here.\n\nA second paragraph, unused.\n"
        self._write_entry("2026-01-01-plain.md", body)

        out = self.run_cfq("note", "list", str(self.repo), "--detail", check=True).stdout
        lines = out.splitlines()
        self.assertEqual(lines[3], "    Just a plain first paragraph here.")
        self.assertNotIn("A second paragraph", out)

    # Edge: title only, empty body -- header plus date/title/path lines, no excerpt, no crash.
    def test_detail_title_only_empty_body_has_no_excerpt(self):
        entry = self._write_entry("2026-01-01-empty.md", "# Title only\n")

        out = self.run_cfq("note", "list", str(self.repo), "--detail", check=True).stdout
        self.assertEqual(
            out, f"INBOX  1 entries\n  2026-01-01  Title only\n    {entry}\n",
        )

    # Excerpt capped at 4 lines, ending in an ellipsis, reusing cfq_text.wrap's max_lines.
    def test_detail_excerpt_capped_at_four_lines_with_ellipsis(self):
        long_para = " ".join(f"word{i}" for i in range(80))
        self._write_entry("2026-01-01-long.md", f"# Long\n\n## Finding\n\n{long_para}\n")

        out = self.run_cfq("note", "list", str(self.repo), "--detail", check=True).stdout
        excerpt_lines = out.splitlines()[3:]
        self.assertEqual(len(excerpt_lines), 4)
        self.assertTrue(excerpt_lines[-1].endswith("…"), excerpt_lines[-1])

    # Two entries: a blank line separates them, and the header count matches both.
    def test_detail_two_entries_separated_by_blank_line(self):
        p1 = self._write_entry("2026-01-01-first.md", "# First\n\n## Finding\n\nFirst body text.\n")
        p2 = self._write_entry(
            "2026-01-02-second.md", "# Second\n\n## Finding\n\nSecond body text.\n"
        )

        out = self.run_cfq("note", "list", str(self.repo), "--detail", check=True).stdout
        expected = "\n".join([
            "INBOX  2 entries",
            "  2026-01-01  First",
            f"    {p1}",
            "    First body text.",
            "",
            "  2026-01-02  Second",
            f"    {p2}",
            "    Second body text.",
        ]) + "\n"
        self.assertEqual(out, expected)

    # Empty inbox -- identical to --overview's empty rendering.
    def test_detail_empty_inbox_matches_overview(self):
        out = self.run_cfq("note", "list", str(self.repo), "--detail", check=True).stdout
        self.assertEqual(out, "INBOX  empty\n")

    # --detail is mutually exclusive with --overview and --text alike.
    def test_detail_and_overview_together_is_a_usage_error(self):
        proc = self.run_cfq("note", "list", str(self.repo), "--detail", "--overview")
        self.assertNotEqual(proc.returncode, 0)

    def test_detail_and_text_together_is_a_usage_error(self):
        proc = self.run_cfq("note", "list", str(self.repo), "--detail", "--text")
        self.assertNotEqual(proc.returncode, 0)


class NoteSweepTest(CfqTestCase):
    """Behavior tests for `bin/cfq note sweep` -- runs every `todo/` card's `check:` line and
    classifies it green/red/unresolvable/manual; a bare call only reports, `--apply` additionally
    moves the green cards into `todo/done/`. See phase 01's .batch-context.md and
    .claude/cfq/impl/033-2026-09-21-todo-queue-sweep/01-note-sweep-verb.md."""

    def setUp(self):
        super().setUp()
        self.repo = self.make_repo()
        self.todo_dir = self.repo / ".claude" / "cfq" / "todo"
        self.done_dir = self.todo_dir / "done"
        self.today = datetime.date.today().isoformat()

    def _write_card(self, filename, content):
        self.todo_dir.mkdir(parents=True, exist_ok=True)
        f = self.todo_dir / filename
        f.write_text(content)
        return f

    def _card_by_file(self, out, filename):
        for c in out["cards"]:
            if c["file"] == filename:
                return c
        self.fail(f"no card named {filename!r} in {out['cards']!r}")

    def test_bare_sweep_classifies_and_does_not_move(self):
        self._write_card(f"{self.today}-green.md", "# Green\n\nbody\n\ncheck: true\n")
        self._write_card(f"{self.today}-red.md", "# Red\n\nbody\n\ncheck: false\n")
        self._write_card(f"{self.today}-manual.md", "# Manual\n\nbody, no check line.\n")

        out = self.json_out(self.run_cfq("note", "sweep", str(self.repo), check=True))
        self.assertEqual(out["status"], "OK")
        self.assertEqual(self._card_by_file(out, f"{self.today}-green.md")["state"], "green")
        self.assertEqual(self._card_by_file(out, f"{self.today}-red.md")["state"], "red")
        self.assertEqual(self._card_by_file(out, f"{self.today}-manual.md")["state"], "manual")
        self.assertEqual(
            out["counts"],
            {"green": 1, "red": 1, "unresolvable": 0, "manual": 1, "moved": 0, "errors": 0},
        )
        self.assertFalse(any(self.done_dir.glob("*.md")) if self.done_dir.is_dir() else False)
        for c in out["cards"]:
            self.assertFalse(c["moved"])

    def test_apply_moves_only_green_card(self):
        self._write_card(f"{self.today}-green.md", "# Green\n\nbody\n\ncheck: true\n")
        self._write_card(f"{self.today}-red.md", "# Red\n\nbody\n\ncheck: false\n")
        self._write_card(f"{self.today}-manual.md", "# Manual\n\nbody, no check line.\n")

        out = self.json_out(
            self.run_cfq("note", "sweep", str(self.repo), "--apply", check=True)
        )
        green = self._card_by_file(out, f"{self.today}-green.md")
        self.assertTrue(green["moved"])
        self.assertTrue((self.done_dir / f"{self.today}-green.md").exists())
        self.assertFalse((self.todo_dir / f"{self.today}-green.md").exists())
        self.assertTrue((self.todo_dir / f"{self.today}-red.md").exists())
        self.assertTrue((self.todo_dir / f"{self.today}-manual.md").exists())

    def test_unresolvable_command_reports_exit_127_not_red(self):
        self._write_card(
            f"{self.today}-broken.md",
            "# Broken\n\nbody\n\ncheck: this-command-does-not-exist-xyz\n",
        )
        out = self.json_out(self.run_cfq("note", "sweep", str(self.repo), check=True))
        card = self._card_by_file(out, f"{self.today}-broken.md")
        self.assertEqual(card["state"], "unresolvable")
        self.assertEqual(card["exit"], 127)

    def test_stale_marker_depends_on_age_and_stale_days_override(self):
        old = (datetime.date.today() - datetime.timedelta(days=40)).isoformat()
        self._write_card(f"{old}-oldfail.md", "# Old fail\n\nbody\n\ncheck: false\n")
        self._write_card(f"{self.today}-newfail.md", "# New fail\n\nbody\n\ncheck: false\n")
        self._write_card(f"{self.today}-newgreen.md", "# New green\n\nbody\n\ncheck: true\n")

        out = self.json_out(self.run_cfq("note", "sweep", str(self.repo), check=True))
        self.assertTrue(self._card_by_file(out, f"{old}-oldfail.md")["stale"])
        self.assertFalse(self._card_by_file(out, f"{self.today}-newfail.md")["stale"])
        self.assertFalse(
            self._card_by_file(out, f"{self.today}-newgreen.md")["stale"],
            "green cards never carry a stale mark",
        )

        out90 = self.json_out(
            self.run_cfq("note", "sweep", str(self.repo), "--stale-days", "90", check=True)
        )
        self.assertFalse(self._card_by_file(out90, f"{old}-oldfail.md")["stale"])

    def test_check_runs_with_cwd_set_to_repo_root(self):
        self._write_card(
            f"{self.today}-marker.md", "# Marker\n\nbody\n\ncheck: test -f marker.txt\n"
        )

        out = self.json_out(self.run_cfq("note", "sweep", str(self.repo), check=True))
        self.assertEqual(self._card_by_file(out, f"{self.today}-marker.md")["state"], "red")

        # Placing the marker inside todo/ must not satisfy the check -- cwd is the repo root.
        (self.todo_dir / "marker.txt").write_text("wrong place\n")
        out = self.json_out(self.run_cfq("note", "sweep", str(self.repo), check=True))
        self.assertEqual(self._card_by_file(out, f"{self.today}-marker.md")["state"], "red")

        (self.repo / "marker.txt").write_text("right place\n")
        out = self.json_out(self.run_cfq("note", "sweep", str(self.repo), check=True))
        self.assertEqual(self._card_by_file(out, f"{self.today}-marker.md")["state"], "green")

    def test_todo_done_card_is_never_swept(self):
        self._write_card(f"{self.today}-visible.md", "# Visible\n\nbody\n\ncheck: true\n")
        self.done_dir.mkdir(parents=True)
        (self.done_dir / f"{self.today}-already-done.md").write_text("# Done\n\nbody\n")

        out = self.json_out(self.run_cfq("note", "sweep", str(self.repo), check=True))
        self.assertEqual([c["file"] for c in out["cards"]], [f"{self.today}-visible.md"])

    def test_missing_todo_dir_returns_empty_list(self):
        self.assertFalse(self.todo_dir.exists())
        out = self.json_out(self.run_cfq("note", "sweep", str(self.repo), check=True))
        self.assertEqual(out["status"], "OK")
        self.assertEqual(out["cards"], [])

    def test_close_moves_named_card_regardless_of_state(self):
        self._write_card(f"{self.today}-manual.md", "# Manual\n\nbody, no check line.\n")

        out = self.json_out(
            self.run_cfq(
                "note", "sweep", str(self.repo), "--close", f"{self.today}-manual.md", check=True,
            )
        )
        card = self._card_by_file(out, f"{self.today}-manual.md")
        self.assertTrue(card["moved"])
        self.assertTrue((self.done_dir / f"{self.today}-manual.md").exists())

    def test_apply_alone_leaves_the_no_check_card_in_place(self):
        self._write_card(f"{self.today}-manual.md", "# Manual\n\nbody, no check line.\n")

        self.run_cfq("note", "sweep", str(self.repo), "--apply", check=True)
        self.assertTrue((self.todo_dir / f"{self.today}-manual.md").exists())
        self.assertFalse((self.done_dir / f"{self.today}-manual.md").exists())

    def test_close_naming_missing_file_is_an_error_moves_nothing_else(self):
        self._write_card(f"{self.today}-green.md", "# Green\n\nbody\n\ncheck: true\n")

        out = self.json_out(
            self.run_cfq(
                "note", "sweep", str(self.repo), "--close", "does-not-exist.md", check=True,
            )
        )
        self.assertEqual(out["counts"]["errors"], 1)
        self.assertTrue((self.todo_dir / f"{self.today}-green.md").exists())
        self.assertFalse((self.done_dir / f"{self.today}-green.md").exists())

    def test_second_check_line_is_never_executed(self):
        self._write_card(
            f"{self.today}-double.md",
            "# Double\n\nbody\n\ncheck: true\ncheck: touch second-ran.txt\n",
        )
        out = self.json_out(self.run_cfq("note", "sweep", str(self.repo), check=True))
        card = self._card_by_file(out, f"{self.today}-double.md")
        self.assertEqual(card["state"], "green")
        self.assertEqual(card["extraChecks"], 1)
        self.assertFalse((self.repo / "second-ran.txt").exists())

    def test_apply_collision_leaves_card_in_place_others_still_move(self):
        self._write_card(f"{self.today}-green.md", "# Green\n\nbody\n\ncheck: true\n")
        self._write_card(f"{self.today}-othergreen.md", "# Other green\n\nbody\n\ncheck: true\n")
        self.done_dir.mkdir(parents=True)
        (self.done_dir / f"{self.today}-green.md").write_text("already there\n")

        out = self.json_out(
            self.run_cfq("note", "sweep", str(self.repo), "--apply", check=True)
        )
        collided = self._card_by_file(out, f"{self.today}-green.md")
        self.assertFalse(collided["moved"])
        self.assertNotEqual(collided["error"], "")
        self.assertTrue((self.todo_dir / f"{self.today}-green.md").exists())
        self.assertEqual((self.done_dir / f"{self.today}-green.md").read_text(), "already there\n")

        other = self._card_by_file(out, f"{self.today}-othergreen.md")
        self.assertTrue(other["moved"])
        self.assertTrue((self.done_dir / f"{self.today}-othergreen.md").exists())

    def test_timeout_reports_red_with_reason_and_returns_promptly(self):
        self._write_card(f"{self.today}-slow.md", "# Slow\n\nbody\n\ncheck: sleep 5\n")

        start = time.monotonic()
        out = self.json_out(
            self.run_cfq("note", "sweep", str(self.repo), "--timeout", "1", check=True)
        )
        elapsed = time.monotonic() - start
        self.assertLess(elapsed, 4, "sweep must not wait for the full sleep duration")

        card = self._card_by_file(out, f"{self.today}-slow.md")
        self.assertEqual(card["state"], "red")
        self.assertEqual(card["reason"], "timeout")


class NoteTodoDueTest(CfqTestCase):
    """`note todos`, `note snooze` and `note schedule` over `todo/` entries carrying a `due:` line."""

    def setUp(self):
        super().setUp()
        self.repo = self.make_repo()
        self.todo_dir = self.repo / ".claude" / "cfq" / "todo"
        self.today = datetime.date.today()

    def _fixtures(self):
        self.todo_dir.mkdir(parents=True, exist_ok=True)
        (self.todo_dir / "2026-01-01-a.md").write_text("# Entry A\n\ncheck: true\n")
        (self.todo_dir / "2026-02-01-b.md").write_text("# Entry B\n\ndue: 2099-01-01\n")
        (self.todo_dir / "2026-03-01-c.md").write_text("# Entry C\n\nno date, no check.\n")

    def test_todos_counts_waiting_snoozed_stale(self):
        self._fixtures()
        out = json.loads(self.run_cfq("note", "todos", str(self.repo), check=True).stdout)
        self.assertEqual(out["waiting"], 2)
        self.assertEqual(out["snoozed"], 1)
        self.assertEqual(out["stale"], 2)
        self.assertEqual(out["unscheduled"], 1)
        self.assertEqual(out["nextDue"], "2099-01-01")
        self.assertEqual(out["staleDays"], 30)
        self.assertEqual(out["oldestTitle"], "Entry A")
        self.assertEqual(out["oldestDays"], (self.today - datetime.date(2026, 1, 1)).days)

        # an entry in todo/done/ is never read
        (self.todo_dir / "done").mkdir()
        (self.todo_dir / "done" / "2025-01-01-old.md").write_text("# Old\n")
        again = json.loads(self.run_cfq("note", "todos", str(self.repo), check=True).stdout)
        self.assertEqual(again["waiting"], 2)

    def test_todos_without_todo_directory_counts_nothing(self):
        out = json.loads(self.run_cfq("note", "todos", str(self.repo), check=True).stdout)
        for key in ("waiting", "snoozed", "stale", "unscheduled"):
            self.assertEqual(out[key], 0, key)
        self.assertIsNone(out["oldestDays"])

    def test_snooze_sets_and_replaces_due(self):
        self._fixtures()
        entry = self.todo_dir / "2026-03-01-c.md"
        out = json.loads(self.run_cfq(
            "note", "snooze", str(self.repo), "2026-03-01-c.md", "--until", "2099-06-01",
            check=True,
        ).stdout)
        self.assertEqual(out, {"file": "2026-03-01-c.md", "due": "2099-06-01"})
        self.assertEqual(entry.read_text().count("due:"), 1)
        self.assertIn("due: 2099-06-01", entry.read_text())

        self.run_cfq(
            "note", "snooze", str(self.repo), str(entry), "--until", "2099-07-01", check=True,
        )
        lines = [ln for ln in entry.read_text().splitlines() if ln.startswith("due:")]
        self.assertEqual(lines, ["due: 2099-07-01"])

    def test_snooze_rejects_past_date_and_unknown_file(self):
        self._fixtures()
        for until in (self.today.isoformat(), "2020-01-01", "2099-13-45"):
            proc = self.run_cfq(
                "note", "snooze", str(self.repo), "2026-03-01-c.md", "--until", until,
            )
            self.assertNotEqual(proc.returncode, 0, until)
            self.assertIn("INVALID_DATE", proc.stderr)
        proc = self.run_cfq(
            "note", "snooze", str(self.repo), "2026-03-01-zzz.md", "--until", "2099-01-01",
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("NO_SUCH_FILE", proc.stderr)

    def test_schedule_gives_unscheduled_entries_a_due_date_once(self):
        self._fixtures()
        before_a = (self.todo_dir / "2026-01-01-a.md").read_text()
        before_b = (self.todo_dir / "2026-02-01-b.md").read_text()
        due = (self.today + datetime.timedelta(days=30)).isoformat()
        out = json.loads(self.run_cfq("note", "schedule", str(self.repo), check=True).stdout)
        self.assertEqual(out, {"scheduled": ["2026-03-01-c.md"], "due": due})
        self.assertIn(f"due: {due}", (self.todo_dir / "2026-03-01-c.md").read_text())
        self.assertEqual((self.todo_dir / "2026-01-01-a.md").read_text(), before_a)
        self.assertEqual((self.todo_dir / "2026-02-01-b.md").read_text(), before_b)

        again = json.loads(self.run_cfq("note", "schedule", str(self.repo), check=True).stdout)
        self.assertEqual(again["scheduled"], [])


class NoteFollowupTest(CfqTestCase):
    """`note followup`: one growing `plan/` entry per batch."""

    BATCH = "001-2026-01-01-x"

    def setUp(self):
        super().setUp()
        self.repo = self.make_repo()
        self.batch_dir = self.repo / ".claude" / "cfq" / "impl" / self.BATCH
        self.batch_dir.mkdir(parents=True)
        (self.batch_dir / "report.json").write_text(json.dumps({"batch": self.BATCH, "phases": []}))
        self.plan_dir = self.repo / ".claude" / "cfq" / "plan"
        self.entry = self.plan_dir / f"{datetime.date.today().isoformat()}-follow-ups-{self.BATCH}.md"

    def _followup(self, *items):
        return self.run_cfq(
            "note", "followup", str(self.repo), "--batch", self.BATCH, *items, check=True,
        ).stdout.strip()

    def _finding(self):
        text = self.entry.read_text()
        return text.split("## Finding\n", 1)[1].split("\n## ", 1)[0].strip().splitlines()

    def test_first_call_creates_the_entry(self):
        self.assertEqual(self._followup("Check the lock."), str(self.entry))
        text = self.entry.read_text()
        self.assertTrue(text.startswith(f"# Follow-ups from batch {self.BATCH}\n"), text)
        self.assertEqual(self._finding(), ["- Check the lock."])
        self.assertIn("## Why Not Here\n\nThese points came up", text)
        self.assertIn("A decision on each of them is open.", text)
        self.assertIn(self.BATCH, text.split("## Origin", 1)[1])

    def test_second_call_appends_below_and_never_repeats_an_item(self):
        self._followup("First.", "First.")
        self.assertEqual(self._followup("Second.", "First."), str(self.entry))
        self.assertEqual(self._finding(), ["- First.", "- Second."])
        self.assertEqual(self._followup("Second."), str(self.entry))
        self.assertEqual(self._finding(), ["- First.", "- Second."])
        self.assertEqual(list(self.plan_dir.glob("*.md")), [self.entry])

    def test_a_closed_entry_leads_to_a_new_file(self):
        self._followup("First.")
        self.run_cfq("note", "close", str(self.repo), self.entry.name, "--reason", "done", check=True)
        self.assertEqual(self._followup("Second."), str(self.entry))
        self.assertEqual(self._finding(), ["- Second."])

    def test_an_item_with_newlines_becomes_one_line(self):
        self._followup("A check\nfailed.\n\n## Not a heading")
        self.assertEqual(self._finding(), ["- A check failed. ## Not a heading"])

    def test_only_the_creation_is_recorded_in_the_ledger(self):
        self._followup("First.")
        self._followup("Second.")
        notes = json.loads((self.batch_dir / "report.json").read_text())["notes"]
        self.assertEqual([(n["kind"], n["file"]) for n in notes], [("plan", self.entry.name)])

    def test_a_plan_dir_that_cannot_be_written_fails_with_a_code(self):
        self.plan_dir.parent.mkdir(parents=True, exist_ok=True)
        self.plan_dir.write_text("not a directory\n")
        proc = self.run_cfq("note", "followup", str(self.repo), "--batch", self.BATCH, "First.")
        self.assertNotEqual(proc.returncode, 0)
        self.assertNotIn("Traceback", proc.stderr)
        self.assertEqual(json.loads(proc.stderr)["status"], "WRITE_FAILED")


if __name__ == "__main__":
    unittest.main()
