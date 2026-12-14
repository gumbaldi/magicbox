"""Tests for scripts/cfq_lib/check_timings.py -- pairs Bash tool calls with their results and
summarizes how long a phase's check commands ran. Pure functions over literal dicts, no files.
"""

import sys
import unittest

from cfq_testlib import SCRIPTS_DIR

sys.path.insert(0, str(SCRIPTS_DIR))

from cfq_lib import check_timings  # noqa: E402


def use_line(stamp, tool_id, command, name="Bash", **extra):
    tool_input = {"command": command}
    tool_input.update(extra)
    return {
        "type": "assistant",
        "timestamp": stamp,
        "message": {
            "content": [{"type": "tool_use", "id": tool_id, "name": name, "input": tool_input}]
        },
    }


def result_line(stamp, tool_id):
    return {
        "type": "user",
        "timestamp": stamp,
        "message": {
            "content": [{"type": "tool_result", "tool_use_id": tool_id, "content": "ok"}]
        },
    }


class ParseIsoTest(unittest.TestCase):
    def test_parse_iso_keeps_milliseconds(self):
        delta = check_timings.parse_iso("2026-11-30T14:04:20.626Z") - check_timings.parse_iso(
            "2026-11-30T14:04:20.000Z"
        )
        self.assertAlmostEqual(delta, 0.626, places=3)

    def test_parse_iso_rejects_garbage(self):
        self.assertIsNone(check_timings.parse_iso("bogus"))
        self.assertIsNone(check_timings.parse_iso(None))


class BashCallsTest(unittest.TestCase):
    def test_bash_calls_pairs_use_and_result(self):
        entries = [
            use_line("2026-12-01T10:00:00.000Z", "t1", "python3 -m unittest x"),
            result_line("2026-12-01T10:00:12.500Z", "t1"),
        ]
        self.assertEqual(
            check_timings.bash_calls(entries),
            [{"command": "python3 -m unittest x", "seconds": 12.5}],
        )

    def test_bash_calls_skips_other_tools_background_and_unanswered(self):
        entries = [
            use_line("2026-12-01T10:00:00.000Z", "t1", "ls", name="Read"),
            result_line("2026-12-01T10:00:01.000Z", "t1"),
            use_line("2026-12-01T10:00:02.000Z", "t2", "sleep 9", run_in_background=True),
            result_line("2026-12-01T10:00:02.100Z", "t2"),
            use_line("2026-12-01T10:00:03.000Z", "t3", "never answered"),
        ]
        self.assertEqual(check_timings.bash_calls(entries), [])

    def test_bash_calls_ignores_calls_at_or_before_since(self):
        entries = [
            use_line("2026-12-01T10:00:00.000Z", "t1", "old"),
            result_line("2026-12-01T10:00:05.000Z", "t1"),
            use_line("2026-12-01T10:00:01.000Z", "t2", "new"),
            result_line("2026-12-01T10:00:04.000Z", "t2"),
        ]
        self.assertEqual(
            check_timings.bash_calls(entries, since="2026-12-01T10:00:00.000Z"),
            [{"command": "new", "seconds": 3.0}],
        )


class SummarizeTest(unittest.TestCase):
    def test_summarize_matches_a_command_inside_a_wrapped_call_and_keeps_the_last_run(self):
        calls = {
            "main": [
                {"command": "cd /r && pytest -q 2>&1 | tail -3", "seconds": 40.0},
                {"command": "pytest  -q", "seconds": 42.04},
            ]
        }
        self.assertEqual(
            check_timings.summarize(calls, ["pytest -q"]),
            {
                "checkTimings": [{"command": "pytest -q", "by": "main", "seconds": 42.0, "runs": 2}],
                "checkSeconds": 42.0,
            },
        )

    def test_summarize_one_entry_per_role_and_sums_them(self):
        calls = {
            "tester": [{"command": "pytest -q", "seconds": 20.5}],
            "main": [{"command": "pytest -q", "seconds": 10.0}],
        }
        result = check_timings.summarize(calls, ["pytest -q"])
        self.assertEqual([e["by"] for e in result["checkTimings"]], ["main", "tester"])
        self.assertEqual(result["checkSeconds"], 30.5)

    def test_summarize_without_a_match_is_empty(self):
        calls = {"main": [{"command": "ls", "seconds": 1.0}]}
        self.assertEqual(check_timings.summarize(calls, ["pytest -q"]), {})
        self.assertEqual(check_timings.summarize(calls, []), {})

    def test_summarize_limits_entries_and_truncates_commands(self):
        commands = ["cmd%02d" % i for i in range(12)]
        calls = {"main": [{"command": c, "seconds": 1.0} for c in commands]}
        result = check_timings.summarize(calls, commands)
        self.assertEqual(len(result["checkTimings"]), 10)

        long_command = "x" * 200
        calls = {"main": [{"command": long_command, "seconds": 1.0}]}
        result = check_timings.summarize(calls, [long_command])
        self.assertEqual(result["checkTimings"][0]["command"], "x" * 120)


if __name__ == "__main__":
    unittest.main()
