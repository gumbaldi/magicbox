"""Unit tests for cfq_lib/tools.py, the `requiredTools` checker (batch 059 phase 04). Entries are
tool names that are only looked up, never executed -- the marker-file case pins that down."""

import json
import pathlib
import shlex
import sys
import tempfile
import unittest

from cfq_testlib import SCRIPTS_DIR, CfqTestCase

sys.path.insert(0, str(SCRIPTS_DIR))

from cfq_lib import tools  # noqa: E402


class CheckTest(unittest.TestCase):
    def test_python_module_present(self):
        self.assertEqual(tools.check(["py:json"]), {"entries": ["py:json"], "missing": []})

    def test_python_module_missing(self):
        got = tools.check(["py:cfq_no_such_module"])
        self.assertEqual(got["missing"], ["py:cfq_no_such_module"])

    def test_path_lookup_present(self):
        self.assertEqual(tools.check(["sh"])["missing"], [])

    def test_path_lookup_missing(self):
        self.assertEqual(tools.check(["cfq-no-such-tool"])["missing"], ["cfq-no-such-tool"])

    def test_command_is_missing_and_never_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            marker = pathlib.Path(tmp) / "marker"
            entry = f"touch {marker}"
            got = tools.check([entry])
            self.assertEqual(got["missing"], [entry])
            self.assertFalse(marker.exists(), msg="an entry was executed")

    def test_malformed_python_entries_are_missing(self):
        got = tools.check(["py:a.b", "py:"])
        self.assertEqual(got["missing"], ["py:a.b", "py:"])

    def test_shell_characters_and_slashes_are_missing(self):
        entries = ["a;b", "/bin/sh", "a b", "$(x)"]
        self.assertEqual(tools.check(entries)["missing"], entries)

    def test_entries_stripped_order_kept_empties_dropped(self):
        got = tools.check([" py:json ", "", "cfq-no-such-tool", "  "])
        self.assertEqual(got["entries"], ["py:json", "cfq-no-such-tool"])
        self.assertEqual(got["missing"], ["cfq-no-such-tool"])

    def test_empty_and_none(self):
        self.assertEqual(tools.check([]), {"entries": [], "missing": []})
        self.assertEqual(tools.check(None), {"entries": [], "missing": []})

    def test_find_spec_error_counts_as_missing(self):
        # a submodule-less name whose parent import would raise cannot occur without a dot; patch
        # find_spec itself to prove the guard.
        import importlib.util
        real = importlib.util.find_spec
        importlib.util.find_spec = lambda name: (_ for _ in ()).throw(ValueError("boom"))
        try:
            self.assertEqual(tools.check(["py:json"])["missing"], ["py:json"])
        finally:
            importlib.util.find_spec = real


class StatusEntryTest(unittest.TestCase):
    def test_no_entries_is_none(self):
        self.assertIsNone(tools.status_entry(tools.check([]), blocking=True))
        self.assertIsNone(tools.status_entry(tools.check([]), blocking=False))

    def test_all_present(self):
        e = tools.status_entry(tools.check(["py:json", "sh"]), blocking=True)
        self.assertEqual((e["label"], e["icon"], e["detail"]), ("Required Tools", "done", "2 present"))

    def test_missing_blocking(self):
        result = tools.check(["py:json", "cfq-no-a", "cfq-no-b"])
        e = tools.status_entry(result, blocking=True)
        self.assertEqual(e["icon"], "fail")
        self.assertEqual(e["detail"], "missing: cfq-no-a, cfq-no-b · install them, then re-run /ifq")

    def test_missing_warning(self):
        e = tools.status_entry(tools.check(["cfq-no-a"]), blocking=False)
        self.assertEqual(e["icon"], "warn")
        self.assertEqual(e["detail"], "missing: cfq-no-a · /ifq stops until they are installed")

    def test_interpreter_suffix_when_present(self):
        e = tools.status_entry(tools.check(["py:json", "sh"]), True, interpreter="/x/python3")
        self.assertEqual(e["detail"], "2 present · /x/python3")

    def test_interpreter_suffix_when_missing(self):
        result = tools.check(["cfq-no-a"])
        e = tools.status_entry(result, True, interpreter="/x/python3")
        self.assertEqual(
            e["detail"],
            "missing: cfq-no-a · /x/python3 · install them, then re-run /ifq",
        )
        e = tools.status_entry(result, False, interpreter="/x/python3")
        self.assertEqual(
            e["detail"],
            "missing: cfq-no-a · /x/python3 · /ifq stops until they are installed",
        )


class ProbeCommandTest(unittest.TestCase):
    def test_none_without_python_entry(self):
        for entries in ([], None, ["sh", "cfq-no-such-tool"]):
            self.assertIsNone(tools.probe_command(entries, "ifq", "/repo"))

    def test_command_names_module_mode_and_repo(self):
        command = tools.probe_command(["sh", " py:json "], "pfq", "/some repo/x")
        self.assertTrue(command.startswith("python3 "), msg=command)
        self.assertEqual(
            shlex.split(command),
            ["python3", str(SCRIPTS_DIR / "cfq_lib" / "tools.py"), "pfq", "/some repo/x"],
        )

    def test_command_carries_no_settings_string(self):
        command = tools.probe_command(["py:cfq_marker_name"], "ifq", "/repo")
        self.assertNotIn("cfq_marker_name", command)


class ScriptModeTest(CfqTestCase):
    """The probe run as a script, as the session shell runs it."""

    def _probe(self, entries, mode="ifq", cwd=None):
        repo = self.make_repo(f"repo-{mode}")
        proc = self.run_clean(
            sys.executable, str(SCRIPTS_DIR / "cfq_lib" / "tools.py"), mode, str(repo),
            env={"CFQ_REQUIRED_TOOLS": entries}, cwd=cwd,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        return self.json_out(proc)

    def test_present_module(self):
        out = self._probe("py:json")
        self.assertEqual(out["entries"], ["py:json"])
        self.assertEqual(out["missing"], [])
        self.assertEqual(out["interpreter"], sys.executable)
        self.assertEqual([e["icon"] for e in out["statusLines"]], ["done"])
        self.assertIn(sys.executable, out["statusLines"][0]["detail"])
        self.assert_status_lines_shape(out["statusLines"])

    def test_cfq_lib_file_names_are_not_modules(self):
        self.assertEqual(self._probe("py:effort")["missing"], ["py:effort"])

    def test_missing_module_fails_ifq_and_warns_pfq(self):
        for mode, icon in (("ifq", "fail"), ("pfq", "warn")):
            out = self._probe("py:cfq_no_such_module", mode=mode)
            self.assertEqual(out["missing"], ["py:cfq_no_such_module"])
            self.assertEqual([e["icon"] for e in out["statusLines"]], [icon])

    def test_working_directory_is_not_searched(self):
        cwd = self._repos_dir / "planted"
        cwd.mkdir()
        (cwd / "cfq_planted.py").write_text("")
        out = self._probe("py:cfq_planted", cwd=cwd)
        self.assertEqual(out["missing"], ["py:cfq_planted"])


if __name__ == "__main__":
    unittest.main()
