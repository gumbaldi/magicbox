"""Tests for scripts/cfq_lib/flags.py -- the portal's deterministic flags and size baselines. Pure
functions over plain dict fixtures in the batch-payload shape, no filesystem.
"""

import sys
import unittest

from cfq_testlib import SCRIPTS_DIR

sys.path.insert(0, str(SCRIPTS_DIR))

from cfq_lib import flags as F  # noqa: E402

ROOT = "/repo"


def cost(turns, output):
    return {"total": {"turns": turns, "input": 0, "output": output, "cache_read": 0, "cache_creation": 0},
            "byModel": {}, "layers": {}, "agents": []}


def attempt(status="green", *, turns=10, output=1000, has_cost=True, **extra):
    a = {
        "status": status, "deviations": [], "observations": [], "errors": [], "triggers": [],
        "question": "", "commit": "abc123", "reopened": "", "diffstat": None, "filesTouched": [],
        "parkedPlanEntries": [], "settled": True,
        "cost": cost(turns, output) if has_cost else None,
        "skills": {"used": []},
    }
    a.update(extra)
    return a


def phase(slug="01-a", size="M", attempts=None, state="done", affected=(), **extra):
    p = {"slug": slug, "size": size, "state": state, "affectedFiles": list(affected),
         "attempts": [attempt()] if attempts is None else attempts, "flags": []}
    p.update(extra)
    return p


def batch(phases, name="001-b", **extra):
    b = {"name": name, "phases": phases, "closing": None, "planning": None, "flags": []}
    b.update(extra)
    return b


def codes(flag_list):
    return [(f["level"], f["code"]) for f in flag_list]


class SizePointsTest(unittest.TestCase):
    def test_point_sums_all_attempts_of_a_green_costed_phase(self):
        p = phase(attempts=[attempt("red", turns=4, output=400), attempt("green", turns=6, output=600)])
        pts = F.size_points([batch([p])])
        self.assertEqual(pts, [
            {"batch": "001-b", "phase": "01-a", "size": "M", "turns": 10, "output": 1000, "finished": ""},
        ])

    def test_no_cost_open_empty_size_or_non_green_make_no_point(self):
        phases = [
            phase("01-a", attempts=[attempt(has_cost=False)]),
            phase("02-b", state="open", attempts=[attempt()]),
            phase("03-c", size=""),
            phase("04-d", attempts=[attempt("red")]),
            phase("05-e", attempts=[]),
        ]
        self.assertEqual(F.size_points([batch(phases)]), [])

    def test_baselines_median_and_odd_even_counts(self):
        pts = [
            {"batch": "b", "phase": f"0{i}", "size": "S", "turns": t, "output": o}
            for i, (t, o) in enumerate([(2, 10), (4, 30), (9, 20)])
        ] + [
            {"batch": "b", "phase": f"1{i}", "size": "L", "turns": t, "output": 0} for i, t in enumerate([10, 20])
        ]
        self.assertEqual(F.baselines(pts), {
            "L": {"n": 2, "nAll": 2, "turnsMedian": 15, "outputMedian": 0,
                  "allTimeTurnsMedian": 15, "allTimeOutputMedian": 0},
            "S": {"n": 3, "nAll": 3, "turnsMedian": 4, "outputMedian": 20,
                  "allTimeTurnsMedian": 4, "allTimeOutputMedian": 20},
        })

    def test_points_sort_by_finish_time_not_by_batch_name(self):
        def done(name, until, output):
            return batch([phase("01-a", attempts=[attempt(output=output, time={"until": until})])], name=name)

        batches = [
            done("2026-08-17-legacy", "2026-08-17T10:00:00Z", 1),
            done("115-2026-11-01-new", "2026-11-01T10:00:00Z", 2),
            done("116-2026-11-02-newer", "2026-11-02T10:00:00Z", 3),
        ]
        pts = F.size_points(batches)
        self.assertEqual([pt["output"] for pt in pts], [1, 2, 3])
        self.assertEqual(pts[0]["finished"], "2026-08-17T10:00:00Z")
        old = F.BASELINE_WINDOW
        F.BASELINE_WINDOW = 2
        try:
            base = F.baselines(pts)["M"]
        finally:
            F.BASELINE_WINDOW = old
        self.assertEqual((base["n"], base["nAll"], base["outputMedian"], base["allTimeOutputMedian"]),
                         (2, 3, 2.5, 2))

    def test_rolling_baseline_covers_the_last_window_only(self):
        pts = [
            {"batch": "b", "phase": f"{i:02d}", "size": "M", "turns": 5, "output": 1000 if i < 30 else 10000,
             "finished": f"2026-01-01T00:{i:02d}:00Z"}
            for i in range(60)
        ]
        base = F.baselines(pts)["M"]
        self.assertEqual(F.BASELINE_WINDOW, 50)
        self.assertEqual((base["n"], base["nAll"]), (50, 60))
        self.assertEqual(base["outputMedian"], 10000)
        self.assertEqual(base["allTimeOutputMedian"], 5500)

    def test_baselines_only_for_sizes_with_points(self):
        self.assertEqual(F.baselines([]), {})


class PhaseFlagsTest(unittest.TestCase):
    def flags(self, p, base=None):
        return F.phase_flags(p, base or {}, ROOT)

    def test_plan_only_phase_has_no_flags(self):
        self.assertEqual(self.flags(phase(attempts=[], state="open")), [])

    def test_clean_green_phase_has_no_flags(self):
        self.assertEqual(self.flags(phase()), [])

    def test_red_attempt_counts_and_latest_red(self):
        earlier = self.flags(phase(attempts=[attempt("red"), attempt("green")]))
        self.assertEqual(codes(earlier), [("warn", "red-attempt")])
        self.assertEqual(earlier[0]["text"], "1 red attempt")
        self.assertEqual(earlier[0]["phase"], "01-a")
        latest = self.flags(phase(state="open", attempts=[attempt("red"), attempt("red")]))
        self.assertEqual(latest[0]["text"], "phase is red after 2 red attempts")

    def test_skipped_checks_warn(self):
        checks = [{"check": "pytest", "status": "ran", "result": "ok"},
                  {"check": "browser", "status": "skipped", "reason": "no browser"},
                  {"check": "playwright", "status": "skipped", "reason": "not started"}]
        found = self.flags(phase(attempts=[attempt(checks=checks)]))
        self.assertIn(("warn", "checks-skipped"), codes(found))
        flag = [f for f in found if f["code"] == "checks-skipped"][0]
        self.assertEqual(flag["text"], "2 planned checks not run")
        self.assertNotIn(("warn", "checks-skipped"), codes(self.flags(phase())))

    def test_question(self):
        self.assertIn(("warn", "question"), codes(self.flags(phase(state="open", attempts=[attempt("question")]))))
        self.assertNotIn(("warn", "question"), codes(self.flags(phase())))

    def test_reopened(self):
        p = phase(attempts=[attempt(reopened="2026-09-01T10:00:00Z")])
        self.assertIn(("warn", "reopened"), codes(self.flags(p)))

    def test_no_commit_only_for_done_green(self):
        self.assertIn(("warn", "no-commit"), codes(self.flags(phase(attempts=[attempt(commit="")]))))
        self.assertNotIn(("warn", "no-commit"), codes(self.flags(phase(state="open", attempts=[attempt(commit="")]))))
        self.assertNotIn(("warn", "no-commit"), codes(self.flags(phase(attempts=[attempt("red", commit="")]))))

    def test_no_telemetry_only_when_done(self):
        self.assertIn(("warn", "no-telemetry"), codes(self.flags(phase(attempts=[attempt(has_cost=False)]))))
        self.assertNotIn(("warn", "no-telemetry"),
                         codes(self.flags(phase(state="open", attempts=[attempt(has_cost=False)]))))
        self.assertNotIn(("warn", "no-telemetry"), codes(self.flags(phase())))

    def test_undeclared_files(self):
        stat = {"files": 2, "insertions": 1, "deletions": 0,
                "paths": [{"path": "a/in.py", "added": 1, "deleted": 0}, {"path": "b/out.py", "added": 1, "deleted": 0}]}
        p = phase(affected=["/repo/a/in.py"], attempts=[attempt(diffstat=stat)])
        found = [f for f in self.flags(p) if f["code"] == "undeclared-files"]
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["level"], "warn")
        self.assertIn("b/out.py", found[0]["text"])
        self.assertNotIn("a/in.py", found[0]["text"])

    def test_undeclared_files_relative_affected_paths_resolve_too(self):
        stat = {"files": 1, "insertions": 1, "deletions": 0, "paths": [{"path": "a/in.py", "added": 1, "deleted": 0}]}
        p = phase(affected=["a/in.py"], attempts=[attempt(diffstat=stat)])
        self.assertNotIn("undeclared-files", [f["code"] for f in self.flags(p)])

    def test_undeclared_files_not_raised_with_deviation_or_without_diffstat(self):
        stat = {"files": 1, "insertions": 1, "deletions": 0, "paths": [{"path": "x.py", "added": 1, "deleted": 0}]}
        declared = phase(attempts=[attempt(diffstat=stat, deviations=["touched x.py"])])
        self.assertNotIn("undeclared-files", [f["code"] for f in self.flags(declared)])
        self.assertNotIn("undeclared-files", [f["code"] for f in self.flags(phase())])

    def test_undeclared_files_names_five_paths_and_a_count(self):
        paths = [{"path": f"f{i}.py", "added": 1, "deleted": 0} for i in range(8)]
        stat = {"files": 8, "insertions": 8, "deletions": 0, "paths": paths}
        text = next(f["text"] for f in self.flags(phase(attempts=[attempt(diffstat=stat)])) if f["code"] == "undeclared-files")
        self.assertIn("f4.py", text)
        self.assertNotIn("f5.py", text)
        self.assertTrue(text.endswith("+3 more"))

    def test_cost_outlier_needs_five_samples(self):
        p = phase(attempts=[attempt(turns=30, output=1000)])
        few = {"M": {"n": 4, "turnsMedian": 10, "outputMedian": 1000}}
        enough = {"M": {"n": 5, "turnsMedian": 10, "outputMedian": 1000}}
        self.assertNotIn("cost-outlier", [f["code"] for f in self.flags(p, few)])
        found = [f for f in self.flags(p, enough) if f["code"] == "cost-outlier"]
        self.assertEqual(len(found), 1)
        self.assertIn("turns 3.0x", found[0]["text"])
        self.assertNotIn("output", found[0]["text"])
        self.assertEqual(found[0]["level"], "info")

    def test_cost_outlier_not_raised_at_or_under_the_factor(self):
        p = phase(attempts=[attempt(turns=20, output=2000)])
        base = {"M": {"n": 9, "turnsMedian": 10, "outputMedian": 1000}}
        self.assertNotIn("cost-outlier", [f["code"] for f in self.flags(p, base)])

    def test_cost_outlier_by_output(self):
        p = phase(attempts=[attempt(turns=5, output=5000)])
        base = {"M": {"n": 9, "turnsMedian": 10, "outputMedian": 1000}}
        text = next(f["text"] for f in self.flags(p, base) if f["code"] == "cost-outlier")
        self.assertIn("output 5.0x", text)

    def test_cost_outlier_is_an_info_note_naming_the_size_baseline(self):
        p = phase(attempts=[attempt(turns=5, output=3500)])
        base = {"M": {"n": 9, "turnsMedian": 10, "outputMedian": 1000}}
        found = [f for f in self.flags(p, base) if f["code"] == "cost-outlier"]
        self.assertEqual([(f["level"], f["text"]) for f in found], [("info", "output 3.5x the M baseline")])

    def test_info_flags(self):
        p = phase(attempts=[attempt(
            observations=["a", "b"], parkedPlanEntries=["plan/x.md"], triggers=["omitted"],
            settled=False,
        )])
        got = {f["code"]: f for f in self.flags(p)}
        self.assertEqual(sorted(got), ["observations", "parked-entries", "provisional", "triggers"])
        self.assertTrue(all(f["level"] == "info" for f in got.values()))
        self.assertEqual(got["observations"]["text"], "2 observations")

    def test_out_of_scope_findings_counter(self):
        p = phase(attempts=[attempt(outOfScope=[{"title": "a", "body": "x"}, {"title": "b", "body": "y"}])])
        got = {f["code"]: f for f in self.flags(p)}
        self.assertEqual(got["out-of-scope"]["level"], "info")
        self.assertEqual(got["out-of-scope"]["text"], "2 out-of-scope findings parked")

    def test_info_flags_negatives(self):
        p = phase(attempts=[attempt(skills={"used": ["tdd"]})])
        self.assertEqual(self.flags(p), [])

    def test_warn_sorts_before_info_then_code(self):
        p = phase(attempts=[attempt("red", observations=["x"]), attempt(observations=["y"], commit="")])
        self.assertEqual(codes(self.flags(p)), [("warn", "no-commit"), ("warn", "red-attempt"), ("info", "observations")])


class BatchFlagsTest(unittest.TestCase):
    def test_phase_flags_carry_their_slug_and_batch_flags_none(self):
        b = batch(
            [phase("02-b", attempts=[attempt(observations=["x"])]), phase("01-a", attempts=[attempt("red"), attempt()])],
            closing={"errors": ["boom"], "lang": {"issues": 2}, "security": {"new": {"high": 1}}},
            planning={"settled": False},
        )
        got = F.batch_flags(b, {}, ROOT)
        self.assertEqual([(f["phase"], f["level"], f["code"]) for f in got], [
            ("01-a", "warn", "red-attempt"),
            ("02-b", "info", "observations"),
            (None, "warn", "finish-errors"),
            (None, "warn", "lang-issues"),
            (None, "warn", "security-new"),
            (None, "info", "provisional"),
        ])

    def test_flags_carry_detail_and_attempt(self):
        p = phase(attempts=[attempt("red"), attempt("red", observations=["x"])])
        got = F.phase_flags(p, {}, ROOT)
        self.assertTrue(got)
        for f in got:
            self.assertEqual(f["attempt"], 2)
            self.assertIn("detail", f)
        b = batch([], closing={"errors": ["telemetry: x"], "lang": {}, "security": {}})
        flags = F.batch_flags(b, {}, ROOT)
        self.assertEqual([f["code"] for f in flags], ["finish-errors"])
        self.assertIsNone(flags[0]["attempt"])

    def test_skipped_checks_detail(self):
        checks = [
            {"check": "browser", "status": "skipped", "reason": "no browser"},
            {"check": "playwright", "status": "skipped", "reason": "not started"},
            {"check": "third", "status": "skipped"},
            {"check": "ok", "status": "ran", "result": "ok"},
        ]
        got = F.phase_flags(phase(attempts=[attempt(checks=checks)]), {}, ROOT)
        f = [x for x in got if x["code"] == "checks-skipped"][0]
        self.assertEqual(f["text"], "3 planned checks not run")
        self.assertEqual(f["detail"], "browser \u2014 no browser; playwright \u2014 not started +1 more")
        one = F.phase_flags(phase(attempts=[attempt(checks=[{"check": "x", "status": "skipped"}])]), {}, ROOT)
        self.assertEqual([x["detail"] for x in one if x["code"] == "checks-skipped"], ["x"])
        res = F.phase_flags(
            phase(attempts=[attempt(checks=[{"check": "y", "status": "skipped", "result": "not run"}])]), {}, ROOT)
        self.assertEqual([x["detail"] for x in res if x["code"] == "checks-skipped"], ["y \u2014 not run"])

    def test_red_detail(self):
        def red_detail(attempts):
            got = F.phase_flags(phase(attempts=attempts), {}, ROOT)
            return [f["detail"] for f in got if f["code"] == "red-attempt"]
        self.assertEqual(red_detail([attempt("red", errors=["boom: failed\nsecond line"])]), ["boom: failed"])
        self.assertEqual(red_detail([attempt("red", errors=[])]), [""])
        self.assertEqual(red_detail([attempt("red"), attempt("green")]), [""])

    def test_question_detail(self):
        got = F.phase_flags(phase(attempts=[attempt("question", question="Use A or B?")]), {}, ROOT)
        self.assertEqual([f["detail"] for f in got if f["code"] == "question"], ["Use A or B?"])
        long = F.phase_flags(phase(attempts=[attempt("question", question="q" * 300)]), {}, ROOT)
        detail = [f["detail"] for f in long if f["code"] == "question"][0]
        self.assertEqual(len(detail), 160)
        self.assertTrue(detail.endswith("\u2026"))

    def test_finish_errors_detail(self):
        def detail(errors):
            got = F.batch_flags(batch([], closing={"errors": errors, "lang": {}, "security": {}}), {}, ROOT)
            return [f["detail"] for f in got if f["code"] == "finish-errors"]
        self.assertEqual(detail(["telemetry: x", "report: y"]), ["telemetry: x (+1 more)"])
        self.assertEqual(detail(["telemetry: x"]), ["telemetry: x"])

    def test_closing_flags_negatives(self):
        clean = {"errors": [], "lang": {"issues": 0}, "security": {"new": {}}}
        self.assertEqual(F.batch_flags(batch([], closing=clean), {}, ROOT), [])
        self.assertEqual(F.batch_flags(batch([], closing=None), {}, ROOT), [])
        odd = {"errors": [], "lang": {"issues": 0}, "security": {"new": {"counts": {}}}}
        self.assertEqual(F.batch_flags(batch([], closing=odd), {}, ROOT), [])

    def test_planning_settled_raises_nothing_and_merged_is_ignored(self):
        b = batch([], planning={"settled": True}, merged=False)
        self.assertEqual(F.batch_flags(b, {}, ROOT), [])

    def test_order_is_deterministic(self):
        b = batch([phase("02-b", attempts=[attempt("red")]), phase("01-a", attempts=[attempt("red")])])
        self.assertEqual(F.batch_flags(b, {}, ROOT), F.batch_flags(b, {}, ROOT))
        self.assertEqual([f["phase"] for f in F.batch_flags(b, {}, ROOT)], ["01-a", "02-b"])


def ab(name, status="in_progress", flags=(), **extra):
    b = {"name": name, "status": status, "flags": list(flags), "unknownDeps": [], "audit": False}
    b.update(extra)
    return b


def wflag(code="red-attempt", phase_slug="01-a", level="warn"):
    return {"level": level, "code": code, "text": f"{code} text", "phase": phase_slug}


def ackable_flag(**over):
    flag = {"level": "warn", "code": "checks-skipped", "text": "1 planned check not run", "detail": "x",
            "attempt": 1, "phase": "01-a"}
    flag.update(over)
    return flag


def ack_of(flag, **over):
    rec = {k: flag[k] for k in ("code", "phase", "text", "detail", "attempt")}
    rec.update({"at": "2026-12-02T10:00:00", "note": "seen"})
    rec.update(over)
    return rec


class AttentionItemsTest(unittest.TestCase):
    def test_done_batch_counts_only_inside_recent_names(self):
        done = ab("001-b", "done", [wflag()])
        self.assertEqual(F.attention_items([done], []), [])
        got = F.attention_items([done], ["001-b"])
        self.assertEqual(got, [{"level": "warn", "code": "red-attempt", "batch": "001-b",
                                "phase": "01-a", "text": "red-attempt text", "detail": "",
                                "ackable": True}])

    def test_items_carry_detail(self):
        with_detail = dict(wflag(), detail="d")
        got = F.attention_items([ab("001-b", flags=[with_detail, wflag("question", None)])], [])
        self.assertEqual({i["code"]: i["detail"] for i in got}, {"red-attempt": "d", "question": ""})
        waiting = F.attention_items([ab("002-b", "planned", unknownDeps=["x"]), ab("003-c", "planning", audit=True)], [])
        self.assertEqual([i["detail"] for i in waiting], ["", ""])

    def test_info_flags_are_not_listed(self):
        self.assertEqual(F.attention_items([ab("001-b", flags=[wflag("cost-outlier", level="info")])], []), [])

    def test_open_batch_lists_its_warnings(self):
        got = F.attention_items([ab("001-b", flags=[wflag(), wflag("question", None)])], [])
        self.assertEqual([(i["code"], i["phase"]) for i in got], [("question", None), ("red-attempt", "01-a")])

    def test_waiting_batches(self):
        got = F.attention_items([
            ab("001-a", "awaiting_review"),
            ab("002-b", "planned", unknownDeps=["x-batch"]),
            ab("003-c", "planning", audit=True),
        ], [])
        self.assertEqual([(i["level"], i["code"], i["batch"]) for i in got], [
            ("warn", "unknown-dependency", "002-b"),
            ("plan", "audit-running", "003-c"),
        ])
        by_code = {i["code"]: i["text"] for i in got}
        self.assertNotIn("review", by_code)
        self.assertEqual(by_code["audit-running"], "post-write audit still running")

    def test_sorted_warn_first_then_batch_descending_then_phase(self):
        got = F.attention_items([
            ab("001-a", "awaiting_review", [wflag(phase_slug="02-b"), wflag(phase_slug="01-a")]),
            ab("002-b", flags=[wflag()]),
        ], [])
        self.assertEqual([(i["level"], i["batch"], i["phase"]) for i in got], [
            ("warn", "002-b", "01-a"), ("warn", "001-a", "01-a"), ("warn", "001-a", "02-b"),
        ])

    def test_cap_adds_a_more_item_and_none_returns_everything(self):
        batches = [ab(f"{i:03d}-b", flags=[wflag()]) for i in range(25)]
        capped = F.attention_items(batches, [])
        self.assertEqual(F.ATTENTION_CAP, 20)
        self.assertEqual(len(capped), 21)
        self.assertEqual(capped[-1], {"code": "more", "text": "5 more"})
        self.assertEqual(len(F.attention_items(batches, [], cap=None)), 25)
        self.assertEqual(len(F.attention_items(batches[:20], [])), 20)


class AcknowledgeTest(unittest.TestCase):
    def test_matching_ack_marks_the_flag(self):
        flag = ackable_flag()
        got = F.apply_acks([flag], [ack_of(flag)])
        self.assertEqual(got[0]["acked"], {"at": "2026-12-02T10:00:00", "note": "seen"})

    def test_any_changed_value_brings_it_back(self):
        flag = ackable_flag()
        for over in ({"text": "2 planned checks not run"}, {"detail": "y"}, {"attempt": 2}, {"phase": "02-b"}):
            got = F.apply_acks([flag], [ack_of(flag, **over)])
            self.assertNotIn("acked", got[0], over)

    def test_only_ackable_warn_flags(self):
        sec = ackable_flag(code="security-new")
        info = ackable_flag(level="info")
        got = F.apply_acks([sec, info], [ack_of(sec), ack_of(info)])
        self.assertTrue(all("acked" not in f for f in got))

    def test_malformed_acks_are_ignored(self):
        flags = [ackable_flag()]
        self.assertEqual(F.apply_acks(flags, None), flags)
        self.assertEqual(F.apply_acks(flags, ["x", 3]), flags)

    def test_attention_skips_acked_and_marks_ackable(self):
        acked = dict(ackable_flag(), acked={"at": "t", "note": ""})
        got = F.attention_items([ab("001-b", flags=[acked, ackable_flag(phase="02-b")]),
                                 ab("002-b", "planned", unknownDeps=["x"])], [])
        by_batch = {(i["batch"], i["phase"]): i for i in got}
        self.assertNotIn(("001-b", "01-a"), by_batch)
        self.assertIs(by_batch[("001-b", "02-b")]["ackable"], True)
        self.assertIs(by_batch[("002-b", None)]["ackable"], False)

    def test_acked_items(self):
        acked = dict(ackable_flag(), acked={"at": "t", "note": "n"})
        open_b = ab("001-b", flags=[acked, ackable_flag(phase="02-b")])
        done_b = ab("002-b", "done", flags=[acked])
        self.assertEqual(F.acked_items([open_b, done_b], []), [
            {"level": "warn", "code": "checks-skipped", "batch": "001-b", "phase": "01-a",
             "text": "1 planned check not run", "detail": "x", "at": "t", "note": "n"}])
        self.assertEqual(len(F.acked_items([open_b, done_b], ["002-b"])), 2)


def worker(model, *, output=100, agent_type="cfq:cfq-phase-worker"):
    return {"type": agent_type, "layer": "worker",
            "byModel": {model: {"turns": 1, "input": 0, "output": output, "cache_read": 0, "cache_creation": 0}}}


def run(agents, status="green", *, turns=10, output=100, input_tokens=0, cache_creation=0, **extra):
    a = attempt(status, turns=turns, output=output, **extra)
    a["cost"]["total"]["input"] = input_tokens
    a["cost"]["total"]["cache_creation"] = cache_creation
    a["cost"]["agents"] = list(agents)
    return a


class WorkerModelComparisonTest(unittest.TestCase):
    def test_routine_groups_by_planned_family_with_medians(self):
        phases = [
            phase("01-a", attempts=[run([worker("claude-sonnet-5-5")], turns=10, output=100)]),
            phase("02-b", attempts=[run([worker("claude-sonnet-5-5")], turns=30, output=300)]),
            phase("03-c", attempts=[run([worker("claude-haiku-5")], turns=14, output=90)]),
        ]
        got = F.worker_model_comparison([batch(phases)])
        self.assertEqual(got["sonnet"]["phases"], 2)
        self.assertEqual(got["sonnet"]["outputMedian"], 200)
        self.assertEqual(got["sonnet"]["turnsMedian"], 20)
        self.assertEqual(got["sonnet"]["firstAttemptGreen"], 1.0)
        self.assertEqual(got["haiku"]["phases"], 1)
        self.assertEqual(list(got), ["haiku", "sonnet"])

    def test_escalated_haiku_then_sonnet_counts_for_haiku(self):
        p = phase("01-a", attempts=[
            run([worker("claude-haiku-5")], status="red"),
            run([worker("claude-sonnet-5-5")]),
        ])
        got = F.worker_model_comparison([batch([p])])
        self.assertEqual(got["haiku"]["escalated"], 1.0)
        self.assertEqual(got["haiku"]["firstAttemptGreen"], 0.0)
        self.assertNotIn("sonnet", got)

    def test_two_attempts_are_not_first_attempt_green(self):
        p = phase("01-a", attempts=[
            run([worker("claude-sonnet-5-5")], status="red"),
            run([worker("claude-sonnet-5-5")]),
        ])
        got = F.worker_model_comparison([batch([p])])
        self.assertEqual(got["sonnet"]["phases"], 1)
        self.assertEqual(got["sonnet"]["firstAttemptGreen"], 0.0)
        self.assertEqual(got["sonnet"]["escalated"], 0.0)

    def test_tester_checked_and_found(self):
        with_tester = phase("01-a", attempts=[run([worker("claude-sonnet-5-5")], tester={"rounds": 1})])
        without = phase("02-b", attempts=[run([worker("claude-sonnet-5-5")])])
        got = F.worker_model_comparison([batch([with_tester, without])])
        self.assertEqual(got["sonnet"]["testerChecked"], 1)
        self.assertEqual(got["sonnet"]["testerFound"], 1.0)

    def test_tester_found_is_none_when_no_phase_has_one(self):
        p = phase("01-a", attempts=[run([worker("claude-sonnet-5-5")])])
        got = F.worker_model_comparison([batch([p])])
        self.assertEqual(got["sonnet"]["testerChecked"], 0)
        self.assertIsNone(got["sonnet"]["testerFound"])

    def test_skipped_phases_are_not_counted(self):
        explore_only = phase("01-a", attempts=[run([worker("claude-sonnet-5-5", agent_type="Explore")])])
        red_last = phase("02-b", attempts=[run([worker("claude-sonnet-5-5")], status="red")])
        self.assertEqual(F.worker_model_comparison([batch([explore_only, red_last])]), {})

    def test_empty_input_gives_empty_dict(self):
        self.assertEqual(F.worker_model_comparison([]), {})

    def test_billable_sums_input_and_cache_creation_over_attempts(self):
        p = phase("01-a", attempts=[
            run([worker("claude-sonnet-5-5")], status="red", input_tokens=10, cache_creation=20),
            run([worker("claude-sonnet-5-5")], input_tokens=5, cache_creation=5),
        ])
        got = F.worker_model_comparison([batch([p])])
        self.assertEqual(got["sonnet"]["billableMedian"], 40)


if __name__ == "__main__":
    unittest.main()
