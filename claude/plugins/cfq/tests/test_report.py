"""Migrated from test-report.sh.

Self-test for scripts/cfq_report.py: append/set-commit/summary/last-failure/security/skills plus
the derivation helpers the portal shares.
"""

import argparse
import contextlib
import io
import json
import os
import re
import subprocess
import sys
import time
import unittest
from datetime import datetime, timezone
from unittest import mock

from cfq_testlib import CfqTestCase, SCRIPTS_DIR, write_status

sys.path.insert(0, str(SCRIPTS_DIR))

import cfq_report  # noqa: E402


class TestReport(CfqTestCase):
    def _batch(self, name):
        d = self._repos_dir / name
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _report_json(self, batch):
        return json.loads((batch / "report.json").read_text())

    def _summary(self, batch):
        return json.loads(self.run_cfq("report", "summary", str(batch), check=True).stdout)

    def _assert_layers_add_up(self, out):
        for key in ("turns", "output", "billable_in"):
            self.assertEqual(sum(layer[key] for layer in out["layers"].values()), out["totals"][key], key)

    def _append_raises(self, dir_, phase_json):
        """Calls append_phase() expecting its errors.die() validation to fire (SystemExit),
        capturing what it printed to stderr the same way a subprocess call's `proc.stderr` used
        to."""
        buf = io.StringIO()
        with contextlib.redirect_stderr(buf), self.assertRaises(SystemExit) as ctx:
            cfq_report.append_phase(dir_, phase_json, record_telemetry=False)
        self.assertNotEqual(ctx.exception.code, 0)
        return buf.getvalue()

    def test_set_commit_diffstat_stored_only_when_given(self):
        batch = self._batch("2026-01-02-diffstat")
        for slug in ("01-a", "02-b"):
            cfq_report.append_phase(
                str(batch),
                json.dumps({"phase": slug, "status": "green", "summary": "ok", "commit": ""}),
                record_telemetry=False,
            )
        stat = {"files": 1, "insertions": 2, "deletions": 0,
                "paths": [{"path": "a.txt", "added": 2, "deleted": 0}]}

        cfq_report.set_commit(str(batch), "01-a", "abc1234", diffstat=stat)
        cfq_report.set_commit(str(batch), "02-b", "def5678")

        phases = self._report_json(batch)["phases"]
        self.assertEqual(phases[0]["commit"], "abc1234")
        self.assertEqual(phases[0]["diffstat"], stat)
        self.assertEqual(phases[1]["commit"], "def5678")
        self.assertNotIn("diffstat", phases[1])

        self.run_cfq("report", "set-commit", str(batch), "02-b", "9999999")
        self.assertNotIn("diffstat", self._report_json(batch)["phases"][1])

    def test_observations_stored_and_validated(self):
        batch = self._batch("2026-01-03-observations")
        cfq_report.append_phase(
            str(batch),
            json.dumps({"phase": "01-a", "status": "green", "summary": "ok",
                        "observations": ["a", "b"]}),
            record_telemetry=False,
        )
        cfq_report.append_phase(
            str(batch),
            json.dumps({"phase": "02-b", "status": "green", "summary": "ok"}),
            record_telemetry=False,
        )
        phases = self._report_json(batch)["phases"]
        self.assertEqual(phases[0]["observations"], ["a", "b"])
        self.assertNotIn("observations", phases[1])

        before = (batch / "report.json").read_text()
        for bad in ('"text"', '["ok", 3]'):
            stderr = self._append_raises(
                str(batch), '{"phase":"03-c","status":"green","observations":%s}' % bad)
            self.assertIn("observations", stderr)
        self.assertEqual(before, (batch / "report.json").read_text())

    def test_append_and_set_commit(self):
        batch = self._batch("2026-01-01-demo")

        # record_telemetry=False mirrors the old fixture's empty HOME (append's automatic
        # telemetry call finding no transcript, fail-soft, no-op) -- this batch stays a "report
        # without telemetry" fixture on purpose.
        cfq_report.append_phase(
            str(batch),
            '{"phase":"01-a","status":"green","finished":"2026-01-01T10:00:00+01:00","summary":"ok",'
            '"deviations":["Plan sagte X, gebaut Y"],"errors":[],"verification":"tests -> PASS","commit":"abc1234"}',
            record_telemetry=False,
        )
        cfq_report.append_phase(
            str(batch),
            '{"phase":"02-b","status":"red","finished":"2026-01-01T11:00:00+01:00","summary":"fehlgeschlagen",'
            '"deviations":[],"errors":["Verifikation rot: 1 Test <failed>"],"verification":"tests -> FAIL","commit":""}',
            record_telemetry=False,
        )

        self.run_cfq("report", "set-commit", str(batch), "01-a", "def5678")
        c = self._report_json(batch)["phases"][0]["commit"]
        self.assertEqual(c, "def5678", f"set-commit did not update commit = {c}")

        # Unknown phase: set-commit must fail loudly instead of silently returning the file
        # unchanged. Passing the bare number where the report carries the full slug used to exit
        # 0 and leave the commit field null forever -- the whole reason this check exists.
        before = (batch / "report.json").read_text()
        proc = self.run_cfq("report", "set-commit", str(batch), "01", "9999999")
        self.assertNotEqual(proc.returncode, 0, "set-commit with an unknown phase should exit non-zero")
        self.assertTrue(len(proc.stderr) > 0, "set-commit gave no stderr message for an unknown phase")
        after = (batch / "report.json").read_text()
        self.assertEqual(before, after, "set-commit modified report.json despite an unknown phase")

        # A batch whose report.json has an empty phases array hits the same path, not a jq crash.
        emptyph = self._batch("2026-01-04-emptyphases")
        (emptyph / "report.json").write_text(
            '{"repo":"","batch":"2026-01-04-emptyphases","started":"2026-01-04T10:00:00+01:00","phases":[]}\n'
        )
        proc = self.run_cfq("report", "set-commit", str(emptyph), "01-a", "aaa1111")
        self.assertNotEqual(proc.returncode, 0, "set-commit on an empty phases array should exit non-zero")

        # The routine case still works after the change -- same phase, a second overwrite.
        self.run_cfq("report", "set-commit", str(batch), "01-a", "ccc3333")
        c = self._report_json(batch)["phases"][0]["commit"]
        self.assertEqual(c, "ccc3333", f"set-commit no longer updates a known phase = {c}")

        # append validates the phase field before anything is persisted: NN-slug only.
        badph = self._batch("2026-01-05-badphase")

        # bare number -- the batch-009 shape that started this
        stderr = self._append_raises(str(badph), '{"phase":"01","status":"green","summary":"x"}')
        self.assertTrue(len(stderr) > 0, "append gave no stderr message for a bare phase number")
        self.assertFalse((badph / "report.json").exists(), "append created report.json despite rejecting the phase value")

        # missing phase field entirely
        self._append_raises(str(badph), '{"status":"green","summary":"x"}')

        # empty phase field
        self._append_raises(str(badph), '{"phase":"","status":"green","summary":"x"}')

        # routine case still accepted, and it is what creates report.json
        cfq_report.append_phase(str(badph), '{"phase":"03-c","status":"green","summary":"x"}', record_telemetry=False)
        self.assertEqual(
            self._report_json(badph)["phases"][-1]["phase"], "03-c",
            "append no longer accepts a well-formed phase slug",
        )

        out = self._summary(batch)
        self.assertEqual(out["batch"], batch.name)
        self.assertEqual(out["finished"], "2026-01-01T11:00:00+01:00")
        self.assertEqual(out["phases"], {"total": 2, "green": 1, "red": 1, "skipped": 0})
        self.assertEqual(out["totals"], {"turns": 0, "output": 0, "billable_in": 0})
        self.assertEqual(out["deviations"], {"count": 1, "unique": [{"text": "Plan sagte X, gebaut Y", "count": 1}]})

        lf = self.json_out(self.run_cfq("report", "last-failure", str(batch), "02-b"))
        self.assertTrue(lf["found"], f"last-failure should find 02-b's red entry: {lf}")
        self.assertEqual(lf["note"], "fehlgeschlagen", f"last-failure note: {lf}")

        lf = self.json_out(self.run_cfq("report", "last-failure", str(batch), "01-a"))
        self.assertFalse(lf["found"], f"01-a is green, last-failure should be false: {lf}")

        noreport = self._batch("2026-01-03-noreport")
        lf = self.json_out(self.run_cfq("report", "last-failure", str(noreport), "01-a"))
        self.assertFalse(lf["found"], f"last-failure on missing report.json should be false, not crash: {lf}")

        self.run_cfq("report", "security", str(batch), '{"status":"ok","critical":0,"high":0}')
        self.run_cfq("report", "security", str(batch), '{"status":"ok","critical":0,"high":1}')
        sec = len(self._report_json(batch)["security"])
        self.assertEqual(sec, 2, f"security snapshots = {sec}, want 2")

        # security on a fresh batch must create report.json -- this is the planning-time path,
        # where no phase has been appended yet.
        fresh = self._batch("2026-01-02-fresh")
        self.run_cfq("report", "security", str(fresh), '{"available":false,"counts":{}}')
        self.assertTrue((fresh / "report.json").exists(), "security did not create report.json")
        fresh_report = self._report_json(fresh)
        self.assertEqual(len(fresh_report["security"]), 1, f"fresh security snapshots = {len(fresh_report['security'])}, want 1")
        self.assertEqual(fresh_report["batch"], "2026-01-02-fresh", f"batch = {fresh_report['batch']}")

    # ---- batch 051 phase 07: skip entries in the ledger ----------------------------------------

    def _skip_fixture(self, name, ledger, statuses):
        """A batch directory under a throwaway repo: plan files + status.json from `statuses`
        ({slug: status}), the given ledger written first, then phase 03-c skipped through a real
        `phase skip` call (which appends the skip entry)."""
        d = self._repos_dir / "repo-skip" / ".claude" / "cfq" / "impl" / name
        (d / "done").mkdir(parents=True)
        for slug in statuses:
            target = d / "done" if statuses[slug] == "done" else d
            (target / f"{slug}.md").write_text(f"# {slug}\n")
        (d / "03-c.md").write_text("# 03-c\n")
        write_status(d, statuses)
        (d / "report.json").write_text(json.dumps({
            "repo": "", "batch": name, "started": "2026-03-01T08:00:00+00:00", "phases": ledger,
        }))
        self.run_cfq("phase", "skip", str(d), "03", "--reason", "obsolete", check=True)
        return d

    def test_skip_entries_are_ignored_by_outcome_and_counted_separately(self):
        green = {"phase": "01-a", "status": "green", "finished": "2026-03-01T09:00:00+00:00"}
        d = self._skip_fixture("2026-03-01-skipgreen", [green], {"01-a": "done"})
        ledger = self._report_json(d)["phases"]
        self.assertEqual([p["status"] for p in ledger], ["green", "skipped"])
        self.assertEqual(cfq_report.outcome(ledger), "GREEN")
        phases = self._summary(d)["phases"]
        self.assertEqual(phases, {"total": 1, "green": 1, "red": 0, "skipped": 1})  # no skip entry in total

        red = {"phase": "02-b", "status": "red", "finished": "2026-03-01T09:30:00+00:00"}
        d2 = self._skip_fixture(
            "2026-03-02-skipred", [green, red], {"01-a": "done", "02-b": "error"},
        )
        self.assertEqual(cfq_report.outcome(self._report_json(d2)["phases"]), "RED")
        phases2 = self._summary(d2)["phases"]
        self.assertEqual((phases2["total"], phases2["green"], phases2["red"]), (2, 1, 1))

    def test_unskipped_entry_counts_nowhere(self):
        d = self._skip_fixture("2026-03-03-unskip", [], {"01-a": "done"})
        self.run_cfq("phase", "unskip", str(d), "03", check=True)
        ledger = self._report_json(d)["phases"]
        self.assertIn("unskipped", ledger[-1])
        self.assertEqual(self._summary(d)["phases"], {"total": 0, "green": 0, "red": 0, "skipped": 0})
        self.assertEqual(cfq_report.outcome(ledger), "GREEN")

    def test_summary_without_status_file_reports_zero_skipped(self):
        batch = self._batch("2026-03-04-nostatus")
        (batch / "report.json").write_text(json.dumps({
            "repo": "", "batch": "2026-03-04-nostatus", "started": "2026-03-04T08:00:00+00:00",
            "phases": [{"phase": "01-a", "status": "green", "finished": "2026-03-04T09:00:00+00:00"}],
        }))
        self.assertEqual(self._summary(batch)["phases"]["skipped"], 0)

    # ---- skills (`cfq report skills` lists the used skills from report.json's
    # telemetry.by_skill) ----------------------------------------------------------------------

    def test_skills_used_deduplicated_and_sorted(self):
        batch = self._batch("2026-01-05-skills")
        (batch / "report.json").write_text(json.dumps({
            "repo": "", "batch": "2026-01-05-skills", "started": "2026-01-05T10:00:00+01:00",
            "phases": [
                {
                    "phase": "01-a", "status": "green",
                    "telemetry": {
                        "by_skill": {"tdd": 5, "-": 2},
                    },
                },
                {
                    "phase": "02-b", "status": "green",
                    "telemetry": {
                        "by_skill": {"-": 3},
                    },
                },
            ],
        }))
        out = self.json_out(self.run_cfq("report", "skills", str(batch), check=True))
        self.assertEqual(out, {"used": ["tdd"]})

    def test_skills_phase_without_telemetry_is_skipped_not_a_crash(self):
        batch = self._batch("2026-01-06-no-telemetry")
        (batch / "report.json").write_text(json.dumps({
            "repo": "", "batch": "2026-01-06-no-telemetry", "started": "2026-01-06T10:00:00+01:00",
            "phases": [{"phase": "01-a", "status": "green"}],
        }))
        out = self.json_out(self.run_cfq("report", "skills", str(batch), check=True))
        self.assertEqual(out, {"used": []})

    def test_skills_empty_phases_array_both_lists_empty(self):
        batch = self._batch("2026-01-07-empty")
        (batch / "report.json").write_text(json.dumps({
            "repo": "", "batch": "2026-01-07-empty", "started": "2026-01-07T10:00:00+01:00",
            "phases": [],
        }))
        out = self.json_out(self.run_cfq("report", "skills", str(batch), check=True))
        self.assertEqual(out, {"used": []})

    # ---- `report summary`: one JSON object, planning kept apart from the batch's own layers ------

    def _write_report(self, name, report):
        batch = self._batch(name)
        report = dict(report, repo="", batch=name, started="2026-01-08T10:00:00+01:00")
        (batch / "report.json").write_text(json.dumps(report))
        return batch

    def test_summary_orchestrator_batch_with_planning_and_all_five_layers(self):
        batch = self._write_report("2026-01-11-five-layers", {
            "planning": {
                "totals": {"turns": 4, "output": 400, "billable_in": 150},
                "by_model": {"opus": {}}, "by_effort": {"high": {}},
            },
            "phases": [{
                "phase": "01-a", "status": "green", "finished": "2026-01-11T11:00:00+01:00",
                "telemetry": {
                    "schema": 3,
                    "layers": {
                        "main": {"turns": 3, "output": 300, "billable_in": 100},
                        "main_explore": {"turns": 1, "output": 50, "billable_in": 10},
                        "worker": {"turns": 6, "output": 700, "billable_in": 200},
                        "worker_explore": {"turns": 2, "output": 150, "billable_in": 20},
                    },
                    "by_model": {"sonnet": {}}, "by_effort": {"medium": {}},
                },
            }],
        })
        out = self._summary(batch)
        self.assertEqual(list(out), ["batch", "planStyle", "finished", "phases", "totals", "layers", "models",
                                     "efforts", "deviations", "checks"])
        self.assertEqual(out["planStyle"], "detailed")
        self.assertEqual(list(out["layers"]),
                         ["planning", "orchestrator", "worker", "tester", "explorer", "worker_explorer"])
        self.assertEqual(out["layers"], {
            "planning": {"turns": 4, "output": 400, "billable_in": 150},
            "orchestrator": {"turns": 3, "output": 300, "billable_in": 100},
            "worker": {"turns": 6, "output": 700, "billable_in": 200},
            "tester": {"turns": 0, "output": 0, "billable_in": 0},
            "explorer": {"turns": 1, "output": 50, "billable_in": 10},
            "worker_explorer": {"turns": 2, "output": 150, "billable_in": 20},
        })
        self.assertEqual(out["totals"], {"turns": 16, "output": 1600, "billable_in": 480})
        self._assert_layers_add_up(out)
        self.assertEqual(out["models"], ["opus", "sonnet"])
        self.assertEqual(out["efforts"], ["high", "medium"])
        self.assertEqual(out["finished"], "2026-01-11T11:00:00+01:00")

    def test_summary_carries_plan_style_of_a_lean_batch(self):
        batch = self._write_report("2026-01-13-lean", {"phases": []})
        (batch / ".planStyle").write_text("lean\n")
        self.assertEqual(self._summary(batch)["planStyle"], "lean")

    def test_summary_classic_batch_has_no_worker_layers(self):
        batch = self._write_report("2026-01-12-classic", {
            "phases": [{
                "phase": "01-a", "status": "green", "finished": "2026-01-12T11:00:00+01:00",
                "telemetry": {"totals": {"turns": 5, "output": 500, "billable_in": 300}},
            }],
        })
        out = self._summary(batch)
        self.assertEqual(out["layers"]["orchestrator"], {"turns": 5, "output": 500, "billable_in": 300})
        for name in ("worker", "worker_explorer", "explorer", "planning"):
            self.assertEqual(out["layers"][name], {"turns": 0, "output": 0, "billable_in": 0}, name)
        self.assertEqual(out["totals"], out["layers"]["orchestrator"])
        self.assertEqual((out["models"], out["efforts"]), ([], []))

    def test_summary_models_include_layer_models(self):
        batch = self._write_report("2026-01-15-layer-models", {
            "phases": [{
                "phase": "01-a", "status": "green",
                "telemetry": {
                    "schema": 3,
                    "layers": {
                        "main": {"turns": 1, "output": 10, "billable_in": 1},
                        "worker": {"turns": 1, "output": 10, "billable_in": 1,
                                   "models": ["claude-haiku-5-5"], "efforts": ["medium"]},
                        "tester": {"turns": 1, "output": 10, "billable_in": 1,
                                   "models": ["claude-haiku-5-5"], "efforts": ["high"]},
                    },
                    "by_model": {"claude-sonnet-5-5": {}}, "by_effort": {"high": {}},
                },
            }],
        })
        out = self._summary(batch)
        self.assertEqual(out["models"], ["claude-haiku-5-5", "claude-sonnet-5-5"])
        self.assertEqual(out["efforts"], ["high", "medium"])

    def test_summary_models_without_layers_unchanged(self):
        batch = self._write_report("2026-01-16-no-layer-models", {
            "phases": [{
                "phase": "01-a", "status": "green",
                "telemetry": {"totals": {"turns": 2, "output": 20, "billable_in": 5},
                              "by_model": {"claude-sonnet-5-5": {}}, "by_effort": {"high": {}}},
            }],
        })
        out = self._summary(batch)
        self.assertEqual(out["models"], ["claude-sonnet-5-5"])
        self.assertEqual(out["efforts"], ["high"])

    def test_summary_planning_layer_models(self):
        batch = self._write_report("2026-01-17-planning-layer-models", {
            "planning": {"layers": {
                "main": {"turns": 1, "output": 10, "billable_in": 1},
                "main_explore": {"turns": 1, "output": 10, "billable_in": 1,
                                 "models": ["claude-haiku-5-5"], "efforts": ["low"]},
            }, "by_model": {"opus": {}}, "by_effort": {"high": {}}},
            "phases": [],
        })
        out = self._summary(batch)
        self.assertEqual(out["models"], ["claude-haiku-5-5", "opus"])
        self.assertEqual(out["efforts"], ["high", "low"])

    def test_summary_without_planning_key_has_zero_planning(self):
        batch = self._write_report("2026-01-13-no-planning", {
            "phases": [{"phase": "01-a", "status": "green",
                        "telemetry": {"totals": {"turns": 2, "output": 20, "billable_in": 5}}}],
        })
        out = self._summary(batch)
        self.assertEqual(out["layers"]["planning"], {"turns": 0, "output": 0, "billable_in": 0})
        self._assert_layers_add_up(out)

    def test_summary_planning_explorers_count_as_planning_not_explorer(self):
        batch = self._write_report("2026-01-14-planning-explore", {
            "planning": {"layers": {
                "main": {"turns": 107, "output": 1000, "billable_in": 50},
                "main_explore": {"turns": 9, "output": 90, "billable_in": 5},
                "worker": {}, "worker_explore": {},
            }},
            "phases": [{"phase": "01-a", "status": "green",
                        "telemetry": {"totals": {"turns": 43, "output": 430, "billable_in": 20}}}],
        })
        out = self._summary(batch)
        self.assertEqual(out["layers"]["planning"], {"turns": 116, "output": 1090, "billable_in": 55})
        self.assertEqual(out["layers"]["orchestrator"]["turns"], 43)
        self.assertEqual(out["layers"]["explorer"]["turns"], 0)
        self.assertEqual(out["totals"]["turns"], 159)
        self._assert_layers_add_up(out)

    def test_summary_schema1_phase_without_layers_is_derived(self):
        # No `layers` key: main = totals, worker = subagent_worker (or the legacy collapsed
        # `subagent`), main_explore = subagent_explore, worker_explore = empty.
        batch = self._write_report("2026-01-15-schema1", {
            "phases": [
                {"phase": "01-a", "status": "green", "telemetry": {
                    "totals": {"turns": 10, "output": 1000},
                    "subagent": {"turns": 6, "output": 700}}},
                {"phase": "02-b", "status": "green", "telemetry": {
                    "totals": {"turns": 9, "output": 900, "billable_in": 40},
                    "subagent": {"turns": 88, "output": 8800},
                    "subagent_worker": {"turns": 86, "output": 8600},
                    "subagent_explore": {"turns": 2, "output": 200}}},
            ],
        })
        out = self._summary(batch)
        self.assertEqual(out["layers"]["orchestrator"], {"turns": 19, "output": 1900, "billable_in": 40})
        self.assertEqual(out["layers"]["worker"], {"turns": 92, "output": 9300, "billable_in": 0})
        self.assertEqual(out["layers"]["explorer"], {"turns": 2, "output": 200, "billable_in": 0})
        self.assertEqual(out["layers"]["worker_explorer"], {"turns": 0, "output": 0, "billable_in": 0})
        self.assertEqual(out["totals"]["turns"], 113)
        self._assert_layers_add_up(out)

    def test_summary_schema2_layers_win_over_bogus_totals(self):
        batch = self._write_report("2026-01-16-schema2-layers", {
            "phases": [{"phase": "01-a", "status": "green", "telemetry": {
                "schema": 2,
                "totals": {"turns": 999, "output": 99999, "billable_in": 99999},
                "layers": {"main": {"turns": 3, "output": 300, "billable_in": 100},
                           "main_explore": {}, "worker": {}, "worker_explore": {}},
            }}],
        })
        out = self._summary(batch)
        self.assertEqual(out["totals"], {"turns": 3, "output": 300, "billable_in": 100})

    def test_summary_deviations_are_counted_and_deduplicated(self):
        same = "Plan sagte X, gebaut Y"
        batch = self._write_report("2026-01-17-deviations", {
            "phases": [
                {"phase": "01-a", "status": "green", "deviations": [same, same, "zeta", " alpha "]},
                {"phase": "02-b", "status": "green", "deviations": [same, same, same, "alpha", "zeta"]},
                {"phase": "03-c", "status": "green", "deviations": [same, "beta"]},
            ],
        })
        dev = self._summary(batch)["deviations"]
        self.assertEqual(dev["count"], 11)
        self.assertEqual(dev["unique"], [
            {"text": same, "count": 6}, {"text": "alpha", "count": 2}, {"text": "zeta", "count": 2},
            {"text": "beta", "count": 1},
        ])

    def test_summary_nine_deviations_seven_identical(self):
        same = "identical complaint"
        batch = self._write_report("2026-01-18-seven-same", {
            "phases": [{"phase": f"0{i}-x", "status": "green", "deviations": [same]} for i in range(1, 8)]
                      + [{"phase": "08-y", "status": "green", "deviations": ["b", "a"]}],
        })
        dev = self._summary(batch)["deviations"]
        self.assertEqual(dev["count"], 9)
        self.assertEqual(dev["unique"], [
            {"text": same, "count": 7}, {"text": "a", "count": 1}, {"text": "b", "count": 1},
        ])

    def test_summary_without_deviations(self):
        batch = self._write_report("2026-01-19-no-deviations", {
            "phases": [{"phase": "01-a", "status": "green"}],
        })
        self.assertEqual(self._summary(batch)["deviations"], {"count": 0, "unique": []})

    def test_summary_counts_planned_and_skipped_checks_over_all_entries(self):
        batch = self._write_report("2026-01-22-checks", {
            "phases": [
                {"phase": "01-a", "status": "red", "checks": [
                    {"check": "unit", "status": "ran"}, {"check": "browser", "status": "skipped"}]},
                {"phase": "01-a", "status": "green", "checks": [
                    {"check": "unit", "status": "ran"}, {"check": "browser", "status": "skipped"},
                    "not an object", 3]},
                {"phase": "02-b", "status": "green", "checks": "unit ran"},
                {"phase": "03-c", "status": "green", "checks": {"status": "skipped"}},
                {"phase": "04-d", "status": "green"},
                "not a phase",
            ],
        })
        self.assertEqual(self._summary(batch)["checks"], {"total": 4, "skipped": 2})

    def test_summary_without_checks_gives_zeros(self):
        batch = self._write_report("2026-01-23-no-checks", {
            "phases": [{"phase": "01-a", "status": "green"}],
        })
        self.assertEqual(self._summary(batch)["checks"], {"total": 0, "skipped": 0})

    def test_summary_missing_report_json_exits_1_without_output(self):
        proc = self.run_cfq("report", "summary", str(self._batch("2026-01-20-missing")))
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(proc.stdout, "")

    def test_summary_models_and_efforts_are_sorted_json_arrays(self):
        batch = self._write_report("2026-01-21-models", {
            "phases": [
                {"phase": "01-a", "status": "green", "telemetry": {
                    "totals": {"turns": 10, "output": 1000},
                    "by_model": {"sonnet": {}}, "by_effort": {"medium": {}}}},
                {"phase": "02-b", "status": "green", "telemetry": {
                    "totals": {"turns": 1, "output": 10},
                    "by_model": {"haiku": {}, "sonnet": {}}, "by_effort": {"low": {}}}},
            ],
        })
        out = self._summary(batch)
        self.assertEqual(out["models"], ["haiku", "sonnet"])
        self.assertEqual(out["efforts"], ["low", "medium"])

    def _write_timed_report(self, directory, phases):
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "report.json").write_text(json.dumps({"phases": phases}))

    def _timed_phase(self, slug, finished, seconds):
        return {"phase": slug, "status": "green", "finished": finished, "checkSeconds": seconds,
                "checkTimings": [{"command": "pytest", "by": "main", "seconds": seconds, "runs": 1}]}

    def test_check_times_reads_open_and_done_batches(self):
        repo = self.make_repo("check-times")
        impl = repo / ".claude" / "cfq" / "impl"
        self._write_timed_report(impl / "001-2026-12-01-a", [
            self._timed_phase("02-b", "2026-12-05T10:00:00Z", 40.0),
            self._timed_phase("01-a", "2026-12-04T10:00:00Z", 20.0),
        ])
        self._write_timed_report(impl / "done" / "002-2026-12-03-b", [
            self._timed_phase("01-c", "2026-12-03T10:00:00Z", 60.0),
            {"phase": "02-d", "status": "green", "finished": "2026-12-06T10:00:00Z"},
        ])
        out = json.loads(self.run_cfq("report", "check-times", str(repo), check=True).stdout)
        self.assertEqual(out["status"], "OK")
        self.assertEqual(out["phases"], 3)
        self.assertEqual(out["commands"][0]["command"], "pytest")
        self.assertEqual(out["commands"][0]["phases"], 3)
        # file order (open batch, then done batch) would end on 60.0; finish order ends on 40.0
        self.assertEqual(out["commands"][0]["last"], 40.0)
        self.assertEqual(out["commands"][0]["total"], 120.0)
        self.assertEqual(out["phaseTotals"], {"phases": 3, "median": 40.0, "last": 40.0, "total": 120.0})

    def test_check_times_without_data_is_empty(self):
        repo = self.make_repo("check-times-empty")
        out = json.loads(self.run_cfq("report", "check-times", str(repo), check=True).stdout)
        self.assertEqual(out, {"status": "OK", "phases": 0, "phaseTotals": None,
                               "commands": [], "outliers": []})

    def test_check_times_rejects_a_missing_directory(self):
        proc = self.run_cfq("report", "check-times", str(self._repos_dir / "nope"))
        self.assertNotEqual(proc.returncode, 0)

    # ---- gates report -----------------------------------------------------------------------

    @staticmethod
    def _gl(turns=0, billable_in=0, count=None):
        layer = {"turns": turns, "output": 0, "billable_in": billable_in}
        if count is not None:
            layer["count"] = count
        return layer

    def _write_done_batch(self, repo, name, data):
        d = repo / ".claude" / "cfq" / "impl" / "done" / name
        d.mkdir(parents=True, exist_ok=True)
        (d / "report.json").write_text(data if isinstance(data, str) else json.dumps(data))

    def _full_gates_batch(self):
        gl = self._gl
        planning_layers = {
            "main": gl(10, 1000), "main_explore": gl(2, 200), "worker": {}, "worker_explore": {},
            "tester": {}, "proofread": gl(3, 300),
        }

        def phase(slug, tester_layer, tester):
            layers = {"main": gl(5, 400), "main_explore": {}, "worker": gl(20, 3000),
                      "worker_explore": {}, "tester": tester_layer, "proofread": {}}
            return {"phase": slug, "status": "green", "telemetry": {"layers": layers}, "tester": tester}

        return {
            "planning": {"layers": planning_layers, "critique_corrections": 2, "dry_run_hits": 1},
            "audit": [{"findings": 3, "applied": 2, "proofread": "ok"},
                      {"findings": 1, "applied": 0, "proofread": "skipped"}],
            "phases": [
                phase("01-a", gl(4, 600, count=1), {"rounds": 1, "fixRounds": 1, "planErrors": [{"item": "x"}],
                                                    "accepted": {"reason": "x"}}),
                phase("02-b", gl(6, 1000, count=2), {"rounds": 0, "fixRounds": 2, "planErrors": []}),
            ],
        }

    def _old_gates_batch(self):
        gl = self._gl
        layers = {"main": gl(5, 400), "main_explore": {}, "worker": gl(20, 3000),
                  "worker_explore": {}, "tester": {}}
        return {
            "planning": {"layers": {"main": gl(10, 1000)}},
            "audit": [{"findings": 2}],
            "phases": [{"phase": "01-a", "status": "green", "telemetry": {"layers": layers}},
                       {"phase": "02-b", "status": "green"}],
        }

    def _gates(self, repo, *extra):
        return json.loads(self.run_cfq("report", "gates", str(repo), "--json", *extra, check=True).stdout)

    def test_gates_json_reads_a_batch_with_all_fields(self):
        repo = self.make_repo("gates-full")
        self._write_done_batch(repo, "001-2026-12-01-a", self._full_gates_batch())
        out = self._gates(repo)
        self.assertEqual(out["last"], 8)
        self.assertEqual(out["batches"], [{
            "batch": "001-2026-12-01-a",
            "planning": {"turns": 15, "billable_in": 1500},
            "proofread": {"turns": 3, "billable_in": 300, "status": "skipped"},
            "audit": {"runs": 2, "findings": 4, "applied": 2},
            "critique": {"corrections": 2, "dryRunHits": 1},
            "tester": {"spawns": 3, "turns": 10, "billable_in": 1600, "share": 0.19,
                       "fixRounds": 3, "phasesWithFix": 1, "planErrors": 1, "accepted": 1, "phases": 2},
        }])

    def test_gates_shows_null_for_an_older_batch(self):
        repo = self.make_repo("gates-old")
        self._write_done_batch(repo, "001-2026-12-01-a", self._old_gates_batch())
        batch = self._gates(repo)["batches"][0]
        self.assertEqual(batch["proofread"], {"turns": None, "billable_in": None, "status": None})
        self.assertEqual(batch["audit"], {"runs": 1, "findings": 2, "applied": None})
        self.assertEqual(batch["critique"], {"corrections": None, "dryRunHits": None})
        self.assertEqual(batch["tester"]["fixRounds"], None)
        self.assertEqual(batch["tester"]["planErrors"], None)
        self.assertEqual(batch["tester"]["phasesWithFix"], None)
        self.assertIsNone(batch["tester"]["accepted"])
        self.assertEqual(batch["tester"]["phases"], 2)

    def test_gates_last_takes_the_newest_batches_by_name(self):
        repo = self.make_repo("gates-last")
        for name in ("003-2026-12-03-c", "001-2026-12-01-a", "002-2026-12-02-b"):
            self._write_done_batch(repo, name, self._old_gates_batch())
        out = self._gates(repo, "--last", "2")
        self.assertEqual(out["last"], 2)
        self.assertEqual([b["batch"] for b in out["batches"]], ["002-2026-12-02-b", "003-2026-12-03-c"])

    def test_gates_skips_an_unreadable_report(self):
        repo = self.make_repo("gates-bad")
        self._write_done_batch(repo, "001-2026-12-01-a", self._old_gates_batch())
        self._write_done_batch(repo, "002-2026-12-02-b", "not json")
        self.assertEqual([b["batch"] for b in self._gates(repo)["batches"]], ["001-2026-12-01-a"])

    def test_gates_text_prints_a_dash_for_missing_figures(self):
        repo = self.make_repo("gates-text")
        self._write_done_batch(repo, "001-2026-12-01-a", self._old_gates_batch())
        out = self.run_cfq("report", "gates", str(repo), check=True).stdout
        self.assertIn("tester_share", out)
        self.assertIn("001-2026-12-01-a", out)
        self.assertIn("-", out.splitlines()[-1])
        self.assertNotIn("None", out)

    # ---- compare report ---------------------------------------------------------------------

    def _compare_layers(self, main_models, worker_models=None):
        gl = self._gl
        layer = lambda turns, out, bin_, models: {  # noqa: E731
            "turns": turns, "output": out, "billable_in": bin_, "cache_read": 7,
            "by_model": {m: {"turns": turns, "output": out, "billable_in": bin_, "cache_read": 7}
                         for m in models}}
        return {"main": layer(10, 100, 1000, main_models),
                "main_explore": {}, "worker": layer(20, 200, 2000, worker_models or ["sonnet"]),
                "worker_explore": {}, "tester": gl(2, 50), "proofread": {}}

    def _compare_batch(self, name, style, goal_check, with_rework):
        batch = self._batch(name)
        if style == "lean":
            (batch / ".planStyle").write_text("lean")
        planning = {"layers": self._compare_layers(["opus"]), "active_s": 600}
        red = {"phase": "01-a", "status": "red", "telemetry": {"layers": self._compare_layers(["sonnet"]), "active_s": 50}}
        green = {"phase": "01-a", "status": "green", "deviations": ["d1", "d2"],
                 "telemetry": {"layers": self._compare_layers(["sonnet"]), "active_s": 100},
                 "tester": {"fixRounds": 1, "planErrors": [{"item": "x"}]} if with_rework else
                 {"fixRounds": 0, "planErrors": []}}
        phases = [red, green] if with_rework else [green]
        data = {"batch": name, "planning": planning, "phases": phases}
        if goal_check:
            data["finish"] = {"goalCheck": goal_check}
        (batch / "report.json").write_text(json.dumps(data))
        return batch

    def _compare(self, a, b, *extra):
        return self.run_cfq("report", "compare", str(a), str(b), *extra)

    def test_compare_json_puts_both_batches_side_by_side(self):
        lean = self._compare_batch("001-lean", "lean", "pass", True)
        detailed = self._compare_batch("002-detailed", "detailed", None, False)
        out = json.loads(self._compare(detailed, lean, "--json").stdout)
        self.assertEqual(set(out), {"a", "b"})
        a, b = out["a"], out["b"]
        self.assertEqual((a["batch"], a["planStyle"], a["goalCheck"]), ("002-detailed", "detailed", None))
        self.assertEqual((b["batch"], b["planStyle"], b["goalCheck"]), ("001-lean", "lean", "pass"))
        self.assertEqual(a["phases"], {"green": 1, "red": 0, "skipped": 0})
        self.assertEqual(b["phases"], {"green": 1, "red": 1, "skipped": 0})
        self.assertEqual(a["cost"]["planning"], {
            "turns": 32, "output": 300, "billable_in": 3050, "cache_read": 14,
            "byModel": {"opus": {"turns": 10, "output": 100, "billable_in": 1000, "cache_read": 7},
                        "sonnet": {"turns": 20, "output": 200, "billable_in": 2000, "cache_read": 7}}})
        impl_b = b["cost"]["implementation"]
        self.assertEqual((impl_b["turns"], impl_b["output"]), (64, 600))
        self.assertEqual(sorted(impl_b["byModel"]), ["sonnet"])
        self.assertEqual(b["rework"], {"redAttempts": 1, "fixRounds": 1, "escalations": 0,
                                       "planErrors": 1, "accepted": 0, "deviations": 2})
        self.assertEqual(a["rework"]["redAttempts"], 0)
        self.assertEqual(a["rework"]["fixRounds"], 0)
        self.assertEqual(a["activeSeconds"], {"planning": 600, "implementation": 100})
        self.assertEqual(b["activeSeconds"], {"planning": 600, "implementation": 150})

    def test_compare_shows_null_for_a_missing_figure(self):
        batch = self._batch("003-bare")
        (batch / "report.json").write_text(json.dumps({"batch": "003-bare", "phases": []}))
        side = json.loads(self._compare(batch, batch, "--json").stdout)["a"]
        self.assertIsNone(side["cost"]["planning"]["turns"])
        self.assertIsNone(side["cost"]["implementation"]["output"])
        self.assertIsNone(side["activeSeconds"]["planning"])
        self.assertIsNone(side["rework"]["redAttempts"])
        self.assertIsNone(side["goalCheck"])

    def test_compare_text_prints_one_aligned_table(self):
        lean = self._compare_batch("001-lean", "lean", "pass", True)
        detailed = self._compare_batch("002-detailed", "detailed", None, False)
        out = self._compare(detailed, lean).stdout
        lines = out.splitlines()
        self.assertIn("metric", lines[0])
        self.assertIn("a: 002-detailed", lines[0])
        self.assertIn("b: 001-lean", lines[0])
        goal = [ln for ln in lines if "goal check" in ln][0]
        self.assertTrue(goal.split()[-1] == "pass" and "-" in goal)
        self.assertNotIn("None", out)

    def test_compare_exits_1_when_a_report_is_missing(self):
        good = self._compare_batch("001-lean", "lean", "pass", False)
        empty = self._batch("004-empty")
        proc = self._compare(good, empty)
        self.assertEqual(proc.returncode, 1)
        self.assertIn(str(empty), proc.stderr)

# ---- phase 01: derivation helpers cfq_report.py's summary and the portal funnel through --
# pure functions over a phase dict, no batch directory, no subprocess.

class BatchContextFenceTest(CfqTestCase):
    def test_fenced_heading_stays_inside_its_section(self):
        d = self._repos_dir / "ctx"
        d.mkdir(parents=True)
        (d / ".batch-context.md").write_text(
            "# Batch Context\n\n## Approach\nDo this:\n```markdown\n## Goal\nfake\n```\nDone.\n\n"
            "## Goal\nThe real goal.\n"
        )
        ctx = cfq_report.read_batch_context(str(d))
        self.assertEqual(ctx["goal"], "The real goal.")
        self.assertIn("## Goal\nfake", ctx["approach"])
        self.assertEqual(sorted(ctx), ["approach", "goal"])


class TestDerivations(unittest.TestCase):
    def setUp(self):
        # parse_ts goes through datetime.astimezone(), which reads the machine's
        # local timezone -- pinned to UTC for the run so the results are portable.
        self._orig_tz = os.environ.get("TZ")
        os.environ["TZ"] = "UTC"
        time.tzset()

    def tearDown(self):
        if self._orig_tz is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = self._orig_tz
        time.tzset()

    # -- phase_summary --------------------------------------------------------------------

    def test_phase_summary_only_implemented(self):
        self.assertEqual(cfq_report.phase_summary({"implemented": "built X"}), "built X")

    def test_phase_summary_only_summary(self):
        self.assertEqual(cfq_report.phase_summary({"summary": "did Y"}), "did Y")

    def test_phase_summary_both_implemented_wins(self):
        self.assertEqual(
            cfq_report.phase_summary({"implemented": "built X", "summary": "did Y"}), "built X",
        )

    def test_phase_summary_neither_is_empty_string_not_none(self):
        self.assertEqual(cfq_report.phase_summary({}), "")

    # -- phase_finished / batch_finished ---------------------------------------------------

    def test_phase_finished_prefers_finished_field(self):
        self.assertEqual(
            cfq_report.phase_finished({"finished": "2026-01-01T10:00:00+01:00"}),
            "2026-01-01T10:00:00+01:00",
        )

    def test_phase_finished_falls_back_to_telemetry_until(self):
        self.assertEqual(
            cfq_report.phase_finished({"telemetry": {"until": "2026-01-01T11:00:00Z"}}),
            "2026-01-01T11:00:00Z",
        )

    def test_phase_finished_neither_is_empty_string(self):
        self.assertEqual(cfq_report.phase_finished({}), "")

    def test_batch_finished_is_the_maximum_not_the_last_element(self):
        # Written out of time order: 01-a's retry (latest) sits in the middle of the array.
        data = {
            "started": "2026-01-01T00:00:00+01:00",
            "phases": [
                {"phase": "02-b", "finished": "2026-01-01T09:00:00+01:00"},
                {"phase": "01-a", "finished": "2026-01-01T12:00:00+01:00"},
                {"phase": "03-c", "finished": "2026-01-01T10:00:00+01:00"},
            ],
        }
        self.assertEqual(cfq_report.batch_finished(data), "2026-01-01T12:00:00+01:00")

    def test_batch_finished_falls_back_to_started_with_no_timestamps(self):
        data = {
            "started": "2026-01-02T00:00:00+01:00",
            "phases": [{"phase": "01-a"}, {"phase": "02-b"}],
        }
        self.assertEqual(cfq_report.batch_finished(data), "2026-01-02T00:00:00+01:00")

    # -- outcome ----------------------------------------------------------------------------

    def test_outcome_green_red_and_mixed(self):
        green = {"phase": "01-a", "status": "green"}
        red = {"phase": "01-a", "status": "red"}
        other_red = {"phase": "02-b", "status": "red"}
        self.assertEqual(cfq_report.outcome([green]), "GREEN")
        self.assertEqual(cfq_report.outcome([red]), "RED")
        self.assertEqual(cfq_report.outcome([green, other_red]), "RED")
        # a phase that went red and was retried green is MIXED, not RED
        self.assertEqual(cfq_report.outcome([red, green]), "MIXED")

    # -- parse_ts -----------------------------------------------------------

    def test_parse_ts_z_with_fractional_seconds(self):
        self.assertEqual(
            cfq_report.parse_ts("2026-09-21T13:16:49.329Z"),
            datetime(2026, 9, 21, 13, 16, 49, tzinfo=timezone.utc),
        )

    def test_parse_ts_offset_timestamp(self):
        parsed = cfq_report.parse_ts("2026-01-01T10:30:00+02:00")
        self.assertEqual(parsed, datetime(2026, 1, 1, 8, 30, tzinfo=timezone.utc))
        self.assertIsNotNone(parsed.tzinfo)

    def test_parse_ts_empty_string_returns_none(self):
        self.assertIsNone(cfq_report.parse_ts(""))

    def test_parse_ts_malformed_returns_none_not_an_exception(self):
        self.assertIsNone(cfq_report.parse_ts("not-a-date"))


class TimestampTest(CfqTestCase):
    def _dir(self, name):
        d = self._repos_dir / name
        d.mkdir(parents=True, exist_ok=True)
        return d

    def test_append_phase_stamps_finished(self):
        d = self._dir("stamp-batch")
        cfq_report.append_phase(str(d), json.dumps({"phase": "01-a", "status": "green"}),
                                record_telemetry=False)
        cfq_report.append_phase(
            str(d), json.dumps({"phase": "02-b", "status": "green", "finished": "2026-02-02T01:02:03+00:00"}),
            record_telemetry=False)
        phases = json.loads((d / "report.json").read_text())["phases"]
        self.assertIsNotNone(cfq_report.parse_ts(phases[0]["finished"]))
        self.assertEqual(phases[1]["finished"], "2026-02-02T01:02:03+00:00")

    def test_timestamps_do_not_start_date(self):
        real_run = subprocess.run

        def guarded(argv, *args, **kwargs):
            if argv and argv[0] == "date":
                raise AssertionError("report timestamps must not start `date`")
            return real_run(argv, *args, **kwargs)

        pattern = r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d\d:\d\d$"
        d = self._dir("ts-started")
        with mock.patch.object(subprocess, "run", side_effect=guarded), contextlib.redirect_stdout(io.StringIO()):
            cfq_report.ensure_report(str(d))
            cfq_report.cmd_security(argparse.Namespace(dir=str(d), snap='{"status":"ok"}'))
        report = json.loads((d / "report.json").read_text())
        self.assertRegex(report["started"], pattern)
        self.assertRegex(report["security"][-1]["at"], pattern)


if __name__ == "__main__":
    unittest.main()
