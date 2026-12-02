"""Behavior tests for bin/cfq flag ack|unack|list (scripts/cfq_flag.py).

An acknowledgement is a record in the batch's `report.json` (`acks`), fingerprinted from the flag as
the portal's batch data file shows it; the next portal sync hides the matching warning from every count.
"""

import json
import re
import unittest

from cfq_testlib import CfqTestCase

BATCH = "001-2026-12-01-demo"
PHASE = "01-a"
CHECKS = [{"check": "npm run e2e", "status": "skipped", "reason": "no browser here", "result": ""}]
DATA_FILE_RE = re.compile(r"\] = (?P<payload>.*);\n\Z", re.S)


class FlagCliTest(CfqTestCase):
    auto_status = True

    def setUp(self):
        super().setUp()
        self.repo = self.make_repo()
        self.batch_dir = self.repo / ".claude" / "cfq" / "impl" / BATCH
        (self.batch_dir / "done").mkdir(parents=True)
        (self.batch_dir / ".batch-context.md").write_text("# Batch Context\n\n## Goal\nDemo.\n")
        (self.batch_dir / "done" / f"{PHASE}.md").write_text("# A\n\n## Size\n\nS\n")
        self.report = self.batch_dir / "report.json"
        self.report.write_text(json.dumps({
            "repo": str(self.repo), "batch": BATCH, "started": "2026-12-01T09:00:00+00:00",
            "phases": [{
                "phase": PHASE, "status": "green", "implemented": "x", "verification": "ok", "deviations": [],
                "errors": [], "triggers": [], "filesTouched": [], "parkedPlanEntries": [], "commit": "abc",
                "checks": CHECKS,
            }],
        }))
        self.sync()

    def sync(self):
        self.run_cfq("portal", "sync", str(self.repo), check=True)

    def data(self, key):
        path = self.repo / ".claude" / "cfq" / "reports" / "data" / f"{key}.js"
        return json.loads(DATA_FILE_RE.search(path.read_text()).group("payload"))

    def flag_of_data(self, code="checks-skipped"):
        return next(f for f in self.data(f"batch/{BATCH}")["flags"] if f["code"] == code)

    def ack(self, *extra, code="checks-skipped", check=True):
        return self.run_cfq("flag", "ack", str(self.repo), BATCH, "--code", code, *extra, check=check)

    def acks(self):
        return json.loads(self.report.read_text()).get("acks", [])

    def test_ack_stores_the_fingerprint(self):
        proc = self.ack("--phase", PHASE, "--note", "seen")
        self.assertEqual(self.json_out(proc)["status"], "OK")
        flag = self.flag_of_data()
        (rec,) = self.acks()
        self.assertEqual((rec["text"], rec["detail"], rec["attempt"]), (flag["text"], flag["detail"], flag["attempt"]))
        self.assertEqual((rec["code"], rec["phase"], rec["note"]), ("checks-skipped", PHASE, "seen"))
        self.assertTrue(rec["at"])

    def test_ack_twice_keeps_one_record(self):
        self.ack("--phase", PHASE)
        self.ack("--phase", PHASE, "--note", "again")
        (rec,) = self.acks()
        self.assertEqual(rec["note"], "again")

    def test_ack_hides_the_warning_after_sync(self):
        self.ack("--phase", PHASE)
        self.sync()
        queue = self.data("queue")
        self.assertNotIn("checks-skipped", [i["code"] for i in queue["attention"]])
        self.assertEqual([(i["code"], i["batch"], i["phase"]) for i in queue["acked"]],
                         [("checks-skipped", BATCH, PHASE)])
        self.assertIn("acked", self.flag_of_data())

    def test_ack_unknown_flag_fails(self):
        before = self.report.read_text()
        proc = self.ack("--phase", PHASE, code="red-attempt", check=False)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("NO_SUCH_FLAG", proc.stderr)
        self.assertEqual(self.report.read_text(), before)

    def test_ack_refuses_security(self):
        proc = self.ack(code="security-new", check=False)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("NOT_ACKABLE", proc.stderr)

    def test_ack_without_portal_data_fails(self):
        (self.repo / ".claude" / "cfq" / "reports" / "data" / "batch" / f"{BATCH}.js").unlink()
        proc = self.ack("--phase", PHASE, check=False)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("NO_PORTAL_DATA", proc.stderr)
        self.assertIn("cfq portal sync", proc.stderr)

    def test_unack_removes_and_is_idempotent(self):
        self.ack("--phase", PHASE)
        first = self.run_cfq("flag", "unack", str(self.repo), BATCH, "--code", "checks-skipped",
                             "--phase", PHASE, check=True)
        self.assertEqual(self.json_out(first)["removed"], 1)
        second = self.run_cfq("flag", "unack", str(self.repo), BATCH, "--code", "checks-skipped",
                              "--phase", PHASE, check=True)
        self.assertEqual(self.json_out(second)["removed"], 0)
        self.assertEqual(self.acks(), [])

    def test_list_json(self):
        self.ack("--phase", PHASE, "--note", "seen")
        listing = self.json_out(self.run_cfq("flag", "list", str(self.repo), "--json", check=True))
        self.assertEqual(len(listing), 1)
        self.assertEqual(set(listing[0]), {"batch", "code", "phase", "text", "detail", "attempt", "at", "note"})
        self.assertEqual(listing[0]["batch"], BATCH)


if __name__ == "__main__":
    unittest.main()
