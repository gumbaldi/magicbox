"""Tests for scripts/cfq_lib/check_stats.py -- the pure statistics behind `report check-times`.
Plain dicts in, one dict out, no files.
"""

import sys
import unittest

from cfq_testlib import SCRIPTS_DIR

sys.path.insert(0, str(SCRIPTS_DIR))

from cfq_lib import check_stats  # noqa: E402

analyze = check_stats.analyze


def point(n, timings, seconds="sum"):
    """One phase point; `timings` is a list of (command, role, seconds) tuples."""
    entries = [{"command": c, "by": by, "seconds": s, "runs": 1} for c, by, s in timings]
    return {
        "batch": "b",
        "phase": "%02d-x" % n,
        "finished": "2026-12-01T10:%02d:00Z" % (n % 60),
        "timings": entries,
        "seconds": sum(s for _, _, s in timings) if seconds == "sum" else seconds,
    }


def series(command, values, start=0):
    """One point per value, each carrying only `command`."""
    return [point(start + i, [(command, "main", v)]) for i, v in enumerate(values)]


class CheckStatsTest(unittest.TestCase):
    def test_median_total_and_share_per_command(self):
        points = series("A", [10.0, 20.0, 30.0]) + [point(3, [("B", "main", 60.0)])]
        out = analyze(points)
        by_cmd = {c["command"]: c for c in out["commands"]}
        a = by_cmd["A"]
        self.assertEqual(a["phases"], 3)
        self.assertEqual(a["median"], 20.0)
        self.assertEqual(a["total"], 60.0)
        self.assertEqual(a["share"], 0.5)
        self.assertEqual(a["last"], 30.0)
        self.assertEqual(by_cmd["B"]["share"], 0.5)

    def test_one_value_per_phase_is_the_slowest_role(self):
        out = analyze([point(0, [("c", "main", 10.0), ("c", "tester", 25.0)])])
        self.assertEqual(len(out["commands"]), 1)
        c = out["commands"][0]
        self.assertEqual(c["phases"], 1)
        self.assertEqual(c["last"], 25.0)
        self.assertEqual(c["total"], 25.0)

    def test_jump_is_flagged(self):
        out = analyze(series("c", [30.0, 32.0, 31.0, 29.0, 33.0, 100.0]))
        self.assertEqual(len(out["outliers"]), 1)
        o = out["outliers"][0]
        self.assertEqual(o["kind"], "jump")
        self.assertEqual(o["command"], "c")
        self.assertEqual(o["median"], 31.0)
        self.assertEqual(o["last"], 100.0)
        self.assertEqual(o["factor"], 3.23)

    def test_jump_needs_five_samples_and_sixty_seconds(self):
        self.assertEqual(analyze(series("c", [5.0, 5.0, 5.0, 5.0, 5.0, 20.0]))["outliers"], [])
        self.assertEqual(analyze(series("d", [100.0, 300.0]))["outliers"], [])

    def test_drift_is_flagged(self):
        out = analyze(series("c", [100.0] * 20 + [160.0] * 5))
        self.assertEqual(len(out["outliers"]), 1)
        o = out["outliers"][0]
        self.assertEqual(o["kind"], "drift")
        self.assertEqual(o["recent"], 160.0)
        self.assertNotIn("last", o)
        self.assertEqual(o["median"], 100.0)
        self.assertEqual(o["factor"], 1.6)

    def test_at_most_three_outliers_one_per_command(self):
        points = []
        n = 0
        for i, last in enumerate([130.0, 150.0, 170.0, 190.0, 210.0]):
            vals = [60.0] * 5 + [last]
            points += series("cmd%d" % i, vals, start=n)
            n += len(vals)
        out = analyze(points)
        self.assertEqual([o["command"] for o in out["outliers"]], ["cmd4", "cmd3", "cmd2"])
        self.assertTrue(all(o["kind"] == "jump" for o in out["outliers"]))

        both = analyze(series("c", [100.0] * 20 + [160.0] * 4 + [300.0]))
        self.assertEqual(len(both["outliers"]), 1)
        self.assertEqual(both["outliers"][0]["kind"], "jump")

    def test_phase_totals(self):
        points = [point(0, [("c", "main", 10.0)], seconds=10.0),
                  point(1, [("c", "main", 30.0)], seconds=30.0),
                  point(2, [("c", "main", 20.0)], seconds=20.0),
                  point(3, [], seconds=None)]
        totals = analyze(points)["phaseTotals"]
        self.assertEqual(totals, {"phases": 3, "median": 20.0, "last": 20.0, "total": 60.0})
        self.assertIsNone(analyze([point(0, [], seconds=None)])["phaseTotals"])

    def test_empty_input(self):
        self.assertEqual(analyze([]), {"phases": 0, "phaseTotals": None, "commands": [], "outliers": []})


if __name__ == "__main__":
    unittest.main()
