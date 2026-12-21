"""Migrated from test-settings.sh.

Covers cfq-settings.sh's three-tier resolution (defaults, global file, repo file, CFQ_* env
override) -- the logic batch 014 ports to Python first, so this suite is the safety net that port
is verified against.
"""

import contextlib
import json
import os
import pathlib
import re
import subprocess
import tempfile
import unittest

from cfq_testlib import CFQ_BIN, SCRIPTS_DIR, CfqTestCase

import cfq_settings  # noqa: E402  (cfq_testlib puts scripts/ on sys.path)


class SettingsTest(CfqTestCase):
    @contextlib.contextmanager
    def _home_as(self, home):
        # run_clean always uses self.home; swap it for calls against a different HOME.
        old = self.home
        self.home = pathlib.Path(home)
        try:
            yield
        finally:
            self.home = old

    # 1. Fresh install: list has telemetrySyncRepo, not planPreferredPlugins
    def test_01_fresh_install_list(self):
        out = self.json_out(self.run_cfq("settings", "list", home=self.home))
        self.assertTrue(
            "telemetrySyncRepo" in out, msg="fresh install missing telemetrySyncRepo"
        )
        self.assertFalse(
            "planPreferredPlugins" in out, msg="fresh install still has planPreferredPlugins"
        )

    # 2. Legacy settings.json: has planPreferredPlugins, lacks telemetrySyncRepo
    def test_02_legacy_settings_json(self):
        with tempfile.TemporaryDirectory() as legacy_home:
            legacy_dir = f"{legacy_home}/.claude/cfq"

            pathlib.Path(legacy_dir).mkdir(parents=True, exist_ok=True)
            pathlib.Path(f"{legacy_dir}/settings.json").write_text(
                '{"stopUsed":42,"planPreferredPlugins":["x"]}'
            )

            with self._home_as(legacy_home):
                got = self.run_clean(
                    str(CFQ_BIN), "settings", "get", "telemetrySyncRepo"
                ).stdout.strip()
            self.assertEqual(got, "", msg=f"legacy telemetrySyncRepo = '{got}', want empty")

            got = self.run_cfq(
                "settings", "get", "stopUsed", home=legacy_home
            ).stdout.strip()
            self.assertEqual(
                got, "42", msg=f"legacy stopUsed = '{got}', want 42 (normal key, file value honored)"
            )

            legacy_list = self.json_out(self.run_cfq("settings", "list", home=legacy_home))
            self.assertFalse(
                "planPreferredPlugins" in legacy_list,
                msg="legacy list still shows planPreferredPlugins",
            )

    # 3. set telemetrySyncRepo: absolute writes, empty disables, relative fails
    def test_03_set_telemetry_sync_repo(self):
        self.run_cfq("settings", "set", "telemetrySyncRepo", "/tmp/x", home=self.home, check=True)
        got = self.run_cfq(
            "settings", "get", "telemetrySyncRepo", home=self.home
        ).stdout.strip()
        self.assertEqual(got, "/tmp/x", msg=f"set absolute path -> got '{got}'")

        self.run_cfq("settings", "set", "telemetrySyncRepo", "", home=self.home, check=True)
        got = self.run_cfq(
            "settings", "get", "telemetrySyncRepo", home=self.home
        ).stdout.strip()
        self.assertEqual(got, "", msg=f"set empty -> got '{got}'")

        proc = self.run_cfq("settings", "set", "telemetrySyncRepo", "relativ", home=self.home)
        self.assertNotEqual(proc.returncode, 0, msg="set relative path should fail")

    # 4. Env override beats file
    def test_04_env_override_beats_file(self):
        got = self.run_cfq(
            "settings",
            "get",
            "telemetrySyncRepo",
            home=self.home,
            env={"CFQ_TELEMETRY_SYNC_REPO": "/tmp/y"},
        ).stdout.strip()
        self.assertEqual(got, "/tmp/y", msg=f"env override -> got '{got}'")

    # 5. Unrelated assertions still hold
    def test_05_unrelated_assertions_still_hold(self):
        got = self.run_clean(
            str(CFQ_BIN), "settings", "get", "stopUsed"
        ).stdout.strip()
        self.assertEqual(got, "125000", msg=f"default stopUsed = '{got}', want 125000")

        proc = self.run_cfq("settings", "set", "grillMode", "klassisch", home=self.home)
        self.assertNotEqual(proc.returncode, 0, msg="set grillMode klassisch should fail")

    # 5b. stopUsed: default, set/round-trip, special values -1 and 0, malformed env falls back, list
    def test_05b_stop_used_lifecycle(self):
        got = self.run_clean(
            str(CFQ_BIN), "settings", "get", "stopUsed"
        ).stdout.strip()
        self.assertEqual(got, "125000", msg=f"default stopUsed = '{got}', want 125000")

        with tempfile.TemporaryDirectory() as fresh_home, self._home_as(fresh_home):
            got = self.run_clean(
                str(CFQ_BIN), "settings", "get", "stopUsed"
            ).stdout.strip()
            self.assertEqual(
                got, "125000", msg=f"default stopUsed on fresh HOME = '{got}', want 125000"
            )

        self.run_cfq("settings", "set", "stopUsed", "50000", home=self.home, check=True)
        got = self.run_cfq("settings", "get", "stopUsed", home=self.home).stdout.strip()
        self.assertEqual(got, "50000", msg=f"set stopUsed 50000 -> got '{got}'")

        # routine case
        self.run_cfq("settings", "set", "stopUsed", "250000", home=self.home, check=True)
        got = self.run_cfq("settings", "get", "stopUsed", home=self.home).stdout.strip()
        self.assertEqual(got, "250000", msg=f"set stopUsed 250000 -> got '{got}'")

        # edge case: 0 (always stop after a phase) is valid, not rejected
        self.run_cfq("settings", "set", "stopUsed", "0", home=self.home, check=True)
        got = self.run_cfq("settings", "get", "stopUsed", home=self.home).stdout.strip()
        self.assertEqual(got, "0", msg=f"set stopUsed 0 -> got '{got}'")

        # edge case: -1 (never stop) is valid, not rejected
        self.run_cfq("settings", "set", "stopUsed", "-1", home=self.home, check=True)
        got = self.run_cfq("settings", "get", "stopUsed", home=self.home).stdout.strip()
        self.assertEqual(got, "-1", msg=f"set stopUsed -1 -> got '{got}'")

        # failure case: below -1 is rejected
        proc = self.run_cfq("settings", "set", "stopUsed", "-2", home=self.home)
        self.assertNotEqual(proc.returncode, 0, msg="set stopUsed -2 should fail")

        self.run_cfq("settings", "set", "stopUsed", "100000", home=self.home, check=True)

        got = self.run_cfq(
            "settings", "get", "stopUsed", home=self.home, env={"CFQ_STOP_USED": "75000"}
        ).stdout.strip()
        self.assertEqual(got, "75000", msg=f"env override stopUsed -> got '{got}'")

        got = self.run_cfq(
            "settings", "get", "stopUsed", home=self.home, env={"CFQ_STOP_USED": "abc"}
        ).stdout.strip()
        self.assertEqual(
            got, "100000", msg=f"malformed CFQ_STOP_USED -> got '{got}', want 100000"
        )

        out = self.json_out(self.run_cfq("settings", "list", home=self.home))
        self.assertEqual(
            out["stopUsed"], 100000, msg=f"list stopUsed on fresh install = '{out['stopUsed']}', want 100000"
        )

        # phaseContextGrowth is gone
        got = self.run_cfq("settings", "get", "phaseContextGrowth", home=self.home).stdout.strip()
        self.assertEqual(got, "null", msg=f"phaseContextGrowth still present, got '{got}'")

    # 5d. CFQ_SCAN_ROOTS is comma-delimited now (uniform array env delimiter)
    def test_05d_scan_roots_comma_delimited(self):
        got = self.run_cfq(
            "settings", "get", "scanRoots", home=self.home, env={"CFQ_SCAN_ROOTS": "a,b"}
        ).stdout.strip()
        self.assertEqual(got, "a,b", msg=f"CFQ_SCAN_ROOTS comma round-trip -> got '{got}'")

    # 5e. gitStatePolicy: default, set, invalid
    def test_05e_git_state_policy(self):
        got = self.run_clean(
            str(CFQ_BIN), "settings", "get", "gitStatePolicy"
        ).stdout.strip()
        self.assertEqual(got, "local", msg=f"default gitStatePolicy = '{got}', want local")

        self.run_cfq("settings", "set", "gitStatePolicy", "trackable", home=self.home, check=True)
        got = self.run_cfq("settings", "get", "gitStatePolicy", home=self.home).stdout.strip()
        self.assertEqual(got, "trackable", msg=f"set gitStatePolicy trackable -> got '{got}'")

        proc = self.run_cfq("settings", "set", "gitStatePolicy", "bogus", home=self.home)
        self.assertNotEqual(proc.returncode, 0, msg="set gitStatePolicy bogus should fail")

    # 5f. Regression guard: every pre-existing key's default is unchanged by the schema rewrite.
    def test_05f_regression_defaults_unchanged(self):
        want = {
            "grillMode": "stepwise",
            "planModels": "opus,fable",
            "implModels": "sonnet,haiku",
            "orchestratorMode": "true",
            "strictWorkerReport": "true",
            "testerStrictReport": "true",
            "testerCommitGate": "refuse",
            "baseBranchStrategy": "chainTip",
            "orchestratorModels": "sonnet",
            "planExploreModel": "haiku",
            "implExploreModel": "haiku",
            "allowAnyModel": "false",
            "scanRoots": "~/git",
            "useMattpocockGrilling": "true",
            "usePonytailAudit": "true",
            "codeLanguage": "en",
            "docLanguages": "",
            "docLevel": "minimal",
            "maintenanceEvery": "50",
            "branchPerBatch": "true",
            "changelogFile": ".claude/cfq/changelog.yml",
            "htmlReport": "true",
            "planBlockedPlugins": "",
            "implBlockedPlugins": "",
            "telemetrySyncRepo": "",
        }
        with tempfile.TemporaryDirectory() as reg_home, self._home_as(reg_home):
            for key, expected in want.items():
                got = self.run_clean(
                    str(CFQ_BIN), "settings", "get", key
                ).stdout.strip()
                self.assertEqual(
                    got, expected, msg=f"regression default {key} = '{got}', want '{expected}'"
                )

    # 5g-bis. baseBranchStrategy: default, repo round-trip, env, set rejects an unknown value
    def test_05g_base_branch_strategy(self):
        got = self.run_clean(
            str(CFQ_BIN), "settings", "get", "baseBranchStrategy"
        ).stdout.strip()
        self.assertEqual(got, "chainTip", msg=f"default baseBranchStrategy = '{got}'")

        with tempfile.TemporaryDirectory() as fixture_s:
            fixture = pathlib.Path(fixture_s)
            self.run_cfq(
                "settings", "set", "--repo", str(fixture), "baseBranchStrategy", "newest",
                home=self.home, check=True,
            )
            got = self.run_cfq(
                "settings", "get", "--repo", str(fixture), "baseBranchStrategy", home=self.home
            ).stdout.strip()
            self.assertEqual(got, "newest", msg=f"repo set baseBranchStrategy -> got '{got}'")

            got = self.run_cfq(
                "settings", "get", "--repo", str(fixture), "baseBranchStrategy", home=self.home,
                env={"CFQ_BASE_BRANCH_STRATEGY": "chainTip"},
            ).stdout.strip()
            self.assertEqual(got, "chainTip", msg=f"env override -> got '{got}'")

            bad = self.run_cfq(
                "settings", "set", "--repo", str(fixture), "baseBranchStrategy", "bogus",
                home=self.home,
            )
            self.assertNotEqual(bad.returncode, 0, msg="set baseBranchStrategy bogus should fail")

    # 5h. phaseCommitCommand: empty default, repo round-trip, no env override, global write refused
    def test_05h_phase_commit_command(self):
        got = self.run_clean(str(CFQ_BIN), "settings", "get", "phaseCommitCommand").stdout.strip()
        self.assertEqual(got, "", msg=f"default phaseCommitCommand = '{got}'")

        with tempfile.TemporaryDirectory() as fixture_s:
            fixture = pathlib.Path(fixture_s)
            self.run_cfq(
                "settings", "set", "--repo", str(fixture), "phaseCommitCommand",
                "npm run bump-buildversion", home=self.home, check=True,
            )
            got = self.run_cfq(
                "settings", "get", "--repo", str(fixture), "phaseCommitCommand", home=self.home,
                env={"CFQ_PHASE_COMMIT_COMMAND": "evil"},
            ).stdout.strip()
            self.assertEqual(got, "npm run bump-buildversion", msg=f"repo round-trip -> '{got}'")

            bad = self.run_cfq("settings", "set", "phaseCommitCommand", "x", home=self.home)
            self.assertNotEqual(bad.returncode, 0, msg="a global write of a repo-only key must fail")
            self.assertIn("repo-only", bad.stderr)
            got = self.run_cfq(
                "settings", "get", "--global", "phaseCommitCommand", home=self.home
            ).stdout.strip()
            self.assertEqual(got, "", msg="the refused write must leave the global tier empty")

    # 5g. orchestratorMode: default, round-trip through global and repo, env, set rejects
    def test_05g_orchestrator_mode(self):
        got = self.run_clean(
            str(CFQ_BIN), "settings", "get", "orchestratorMode"
        ).stdout.strip()
        self.assertEqual(got, "true", msg=f"default orchestratorMode = '{got}', want true")

        with tempfile.TemporaryDirectory() as fixture_s:
            fixture = pathlib.Path(fixture_s)

            self.run_cfq("settings", "set", "orchestratorMode", "true", home=self.home, check=True)
            got = self.run_cfq(
                "settings", "get", "orchestratorMode", home=self.home
            ).stdout.strip()
            self.assertEqual(got, "true", msg=f"global set orchestratorMode -> got '{got}'")

            self.run_cfq(
                "settings", "set", "--repo", str(fixture), "orchestratorMode", "false",
                home=self.home, check=True,
            )
            got = self.run_cfq(
                "settings", "get", "--repo", str(fixture), "orchestratorMode", home=self.home
            ).stdout.strip()
            self.assertEqual(got, "false", msg=f"repo set orchestratorMode -> got '{got}'")

            got = self.run_cfq(
                "settings", "get", "orchestratorMode", home=self.home,
                env={"CFQ_ORCHESTRATOR_MODE": "1"},
            ).stdout.strip()
            self.assertEqual(got, "true", msg=f"CFQ_ORCHESTRATOR_MODE=1 -> got '{got}', want true")

            got = self.run_cfq(
                "settings", "get", "orchestratorMode", home=self.home,
                env={"CFQ_ORCHESTRATOR_MODE": "yes"},
            ).stdout.strip()
            self.assertEqual(
                got, "false", msg=f"CFQ_ORCHESTRATOR_MODE=yes -> got '{got}', want false"
            )

        proc = self.run_cfq("settings", "set", "orchestratorMode", "yes", home=self.home)
        self.assertNotEqual(proc.returncode, 0, msg="set orchestratorMode yes should fail")

    def test_05g1_preflight_injection(self):
        listed = json.loads(self.run_cfq("settings", "list", home=self.home, check=True).stdout)
        self.assertIn("preflightInjection", listed, msg="settings list lacks preflightInjection")
        got = self.run_cfq("settings", "get", "preflightInjection", home=self.home).stdout.strip()
        self.assertEqual(got, "true", msg=f"default preflightInjection = '{got}', want true")

        with tempfile.TemporaryDirectory() as fixture_s:
            self.run_cfq(
                "settings", "set", "--repo", fixture_s, "preflightInjection", "false",
                home=self.home, check=True,
            )
            got = self.run_cfq(
                "settings", "get", "--repo", fixture_s, "preflightInjection", home=self.home
            ).stdout.strip()
            self.assertEqual(got, "false", msg=f"repo set preflightInjection -> got '{got}'")

        got = self.run_cfq(
            "settings", "get", "preflightInjection", home=self.home,
            env={"CFQ_PREFLIGHT_INJECTION": "0"},
        ).stdout.strip()
        self.assertEqual(got, "false", msg=f"CFQ_PREFLIGHT_INJECTION=0 -> got '{got}', want false")

    # 5g2. strictWorkerReport: default true, round-trip through global and repo, env
    def test_05g2_strict_worker_report(self):
        got = self.run_clean(str(CFQ_BIN), "settings", "get", "strictWorkerReport").stdout.strip()
        self.assertEqual(got, "true")
        with tempfile.TemporaryDirectory() as fixture_s:
            self.run_cfq("settings", "set", "strictWorkerReport", "false", home=self.home, check=True)
            self.assertEqual(self.run_cfq("settings", "get", "strictWorkerReport", home=self.home).stdout.strip(), "false")
            self.run_cfq("settings", "set", "--repo", fixture_s, "strictWorkerReport", "true", home=self.home, check=True)
            self.assertEqual(self.run_cfq(
                "settings", "get", "--repo", fixture_s, "strictWorkerReport", home=self.home).stdout.strip(), "true")
            got = self.run_cfq("settings", "get", "strictWorkerReport", home=self.home,
                               env={"CFQ_STRICT_WORKER_REPORT": "1"}).stdout.strip()
            self.assertEqual(got, "true")
        proc = self.run_cfq("settings", "set", "strictWorkerReport", "yes", home=self.home)
        self.assertNotEqual(proc.returncode, 0)

    # 5g3. testerStrictReport: default true, repo round-trip, env, bool validation
    def test_05g3_tester_strict_report(self):
        got = self.run_clean(str(CFQ_BIN), "settings", "get", "testerStrictReport").stdout.strip()
        self.assertEqual(got, "true")
        with tempfile.TemporaryDirectory() as fixture_s:
            self.run_cfq("settings", "set", "--repo", fixture_s, "testerStrictReport", "false", home=self.home, check=True)
            self.assertEqual(self.run_cfq(
                "settings", "get", "--repo", fixture_s, "testerStrictReport", home=self.home).stdout.strip(), "false")
            got = self.run_cfq("settings", "get", "testerStrictReport", home=self.home,
                               env={"CFQ_TESTER_STRICT_REPORT": "0"}).stdout.strip()
            self.assertEqual(got, "false")
        proc = self.run_cfq("settings", "set", "testerStrictReport", "yes", home=self.home)
        self.assertNotEqual(proc.returncode, 0)

    # 5g4. testerCommitGate: default refuse, repo round-trip, env, enum validation
    def test_05g4_tester_commit_gate(self):
        got = self.run_clean(str(CFQ_BIN), "settings", "get", "testerCommitGate").stdout.strip()
        self.assertEqual(got, "refuse")
        with tempfile.TemporaryDirectory() as fixture_s:
            for value in ("warn", "off"):
                self.run_cfq("settings", "set", "--repo", fixture_s, "testerCommitGate", value, home=self.home, check=True)
                self.assertEqual(self.run_cfq(
                    "settings", "get", "--repo", fixture_s, "testerCommitGate", home=self.home).stdout.strip(), value)
        got = self.run_cfq("settings", "get", "testerCommitGate", home=self.home,
                           env={"CFQ_TESTER_COMMIT_GATE": "off"}).stdout.strip()
        self.assertEqual(got, "off")
        proc = self.run_cfq("settings", "set", "testerCommitGate", "maybe", home=self.home)
        self.assertNotEqual(proc.returncode, 0)

    # 5i. batchReview / batchReviewFindings: default, every allowed value (global and repo),
    # rejection outside the enum, env override
    def test_05i_batch_review_settings(self):
        cases = {
            "batchReview": ("off", ["off", "low", "medium", "high"], "CFQ_BATCH_REVIEW"),
            "batchReviewFindings": ("auto", ["park", "fix", "auto"], "CFQ_BATCH_REVIEW_FINDINGS"),
        }
        for key, (default, values, env_name) in cases.items():
            with self.subTest(key=key):
                got = self.run_clean(str(CFQ_BIN), "settings", "get", key).stdout.strip()
                self.assertEqual(got, default, msg=f"default {key} = '{got}', want {default}")

                for value in values:
                    self.run_cfq("settings", "set", key, value, home=self.home, check=True)
                    got = self.run_cfq("settings", "get", key, home=self.home).stdout.strip()
                    self.assertEqual(got, value, msg=f"global set {key} {value} -> got '{got}'")
                    with tempfile.TemporaryDirectory() as fixture:
                        self.run_cfq(
                            "settings", "set", "--repo", fixture, key, value,
                            home=self.home, check=True,
                        )
                        got = self.run_cfq(
                            "settings", "get", "--repo", fixture, key, home=self.home
                        ).stdout.strip()
                        self.assertEqual(
                            got, value, msg=f"repo set {key} {value} -> got '{got}'"
                        )

                proc = self.run_cfq("settings", "set", key, "bogus", home=self.home)
                self.assertNotEqual(proc.returncode, 0, msg=f"set {key} bogus should fail")

                self.run_cfq("settings", "set", key, values[0], home=self.home, check=True)
                got = self.run_cfq(
                    "settings", "get", key, home=self.home, env={env_name: values[-1]}
                ).stdout.strip()
                self.assertEqual(got, values[-1], msg=f"env override {key} -> got '{got}'")

    # 5j. planSessionEffort / implSessionEffort: default high, every allowed value, rejection
    def test_05j_session_effort_settings(self):
        values = ["off", "low", "medium", "high", "xhigh", "max"]
        for key in ("planSessionEffort", "implSessionEffort"):
            with self.subTest(key=key):
                listed = self.json_out(self.run_cfq("settings", "list", home=self.home))
                self.assertEqual(listed[key], "high", msg=f"list {key} = {listed.get(key)!r}")
                for value in values:
                    self.run_cfq("settings", "set", key, value, home=self.home, check=True)
                    got = self.run_cfq("settings", "get", key, home=self.home).stdout.strip()
                    self.assertEqual(got, value, msg=f"set {key} {value} -> got '{got}'")
                proc = self.run_cfq("settings", "set", key, "ultra", home=self.home)
                self.assertNotEqual(proc.returncode, 0, msg=f"set {key} ultra should fail")

    # 5k. workerModels / workerEffort / testerModel / testerEffort / explore efforts / planProofRead
    def test_05k_worker_tester_explore_settings(self):
        listed = self.json_out(self.run_cfq("settings", "list", home=self.home))
        self.assertEqual(listed["workerModels"], ["sonnet", "haiku"])
        self.assertEqual(listed["workerEffort"], "high")
        self.assertEqual(listed["testerModel"], "haiku")
        self.assertEqual(listed["testerEffort"], "high")
        self.assertEqual(listed["exploreEffort"], "medium")
        self.assertEqual(listed["exploreEffortComplex"], "high")
        self.assertIs(listed["planProofRead"], True)

    # 5l. planStyle / leanOrchestratorModels
    def test_05l_plan_style_and_lean_orchestrator_models(self):
        listed = self.json_out(self.run_cfq("settings", "list", home=self.home))
        self.assertEqual(listed["planStyle"], "detailed")
        self.assertEqual(listed["leanOrchestratorModels"], ["opus", "fable"])
        for key, env in (("planStyle", "CFQ_PLAN_STYLE"),
                         ("leanOrchestratorModels", "CFQ_LEAN_ORCHESTRATOR_MODELS")):
            with self.subTest(key=key):
                desc = self.json_out(self.run_cfq("settings", "describe", key, home=self.home))
                self.assertEqual(desc["scope"], ["global", "repo"])
                self.assertEqual(desc["env"], env)
        self.run_cfq("settings", "set", "planStyle", "lean", home=self.home, check=True)
        self.assertEqual(self.run_cfq("settings", "get", "planStyle", home=self.home).stdout.strip(), "lean")
        proc = self.run_cfq("settings", "set", "planStyle", "fancy", home=self.home)
        self.assertNotEqual(proc.returncode, 0, msg="set planStyle fancy should fail")

        efforts = ["low", "medium", "high", "xhigh", "max"]
        for key in ("workerEffort", "testerEffort", "exploreEffort", "exploreEffortComplex"):
            with self.subTest(key=key):
                for value in efforts:
                    self.run_cfq("settings", "set", key, value, home=self.home, check=True)
                    got = self.run_cfq("settings", "get", key, home=self.home).stdout.strip()
                    self.assertEqual(got, value, msg=f"set {key} {value} -> got '{got}'")
                for value in ("off", "ultra"):
                    proc = self.run_cfq("settings", "set", key, value, home=self.home)
                    self.assertNotEqual(proc.returncode, 0, msg=f"set {key} {value} should fail")

        self.run_cfq("settings", "set", "testerModel", "off", home=self.home, check=True)
        got = self.run_cfq("settings", "get", "testerModel", home=self.home).stdout.strip()
        self.assertEqual(got, "off", msg=f"set testerModel off -> got '{got}'")
        proc = self.run_cfq("settings", "set", "testerModel", "Haiku 5", home=self.home)
        self.assertNotEqual(proc.returncode, 0, msg="testerModel 'Haiku 5' should fail")

        listed = self.json_out(
            self.run_cfq(
                "settings", "list", home=self.home,
                env={"CFQ_WORKER_MODELS": "haiku,sonnet"},
            )
        )
        self.assertEqual(listed["workerModels"], ["haiku", "sonnet"])

    # 5l. dialogLines: int, default 15, below 1 switches the splitting off, env override
    def test_05l_dialog_lines(self):
        listed = self.json_out(self.run_cfq("settings", "list", home=self.home))
        self.assertEqual(listed["dialogLines"], 15, msg=f"default dialogLines = {listed.get('dialogLines')!r}")
        self.assertIsInstance(listed["dialogLines"], int)

        for value in ("20", "-1", "0"):
            with self.subTest(value=value):
                self.run_cfq("settings", "set", "dialogLines", value, home=self.home, check=True)
                got = self.run_cfq("settings", "get", "dialogLines", home=self.home).stdout.strip()
                self.assertEqual(got, value, msg=f"set dialogLines {value} -> got '{got}'")

        for value in ("-2", "abc"):
            with self.subTest(rejected=value):
                proc = self.run_cfq("settings", "set", "dialogLines", value, home=self.home)
                self.assertNotEqual(proc.returncode, 0, msg=f"set dialogLines {value} should fail")

        self.run_cfq("settings", "set", "dialogLines", "20", home=self.home, check=True)
        got = self.run_cfq(
            "settings", "get", "dialogLines", home=self.home, env={"CFQ_DIALOG_LINES": "7"}
        ).stdout.strip()
        self.assertEqual(got, "7", msg=f"env override dialogLines -> got '{got}'")

    # 5h. orchestratorModels: default, round-trip, env comma split, repo overrides global
    def test_05h_orchestrator_models(self):
        got = self.run_clean(
            str(CFQ_BIN), "settings", "get", "orchestratorModels"
        ).stdout.strip()
        self.assertEqual(got, "sonnet", msg=f"default orchestratorModels = '{got}', want sonnet")

        with tempfile.TemporaryDirectory() as fixture_s:
            fixture = pathlib.Path(fixture_s)

            got = self.run_cfq(
                "settings", "get", "orchestratorModels", home=self.home,
                env={"CFQ_ORCHESTRATOR_MODELS": "sonnet,opus"},
            ).stdout.strip()
            self.assertEqual(
                got, "sonnet,opus", msg=f"CFQ_ORCHESTRATOR_MODELS env split -> got '{got}'"
            )

            self.run_cfq(
                "settings", "set", "orchestratorModels", "opus", home=self.home, check=True
            )
            got = self.run_cfq(
                "settings", "get", "orchestratorModels", home=self.home
            ).stdout.strip()
            self.assertEqual(got, "opus", msg=f"global set orchestratorModels -> got '{got}'")

            self.run_cfq(
                "settings", "set", "--repo", str(fixture), "orchestratorModels", "sonnet",
                home=self.home, check=True,
            )
            got = self.run_cfq(
                "settings", "get", "--repo", str(fixture), "orchestratorModels", home=self.home
            ).stdout.strip()
            self.assertEqual(
                got, "sonnet", msg=f"repo overrides global orchestratorModels -> got '{got}'"
            )

    # 6. maintenanceEvery: default, set 0, invalid, env override
    def test_06_maintenance_every(self):
        got = self.run_clean(
            str(CFQ_BIN), "settings", "get", "maintenanceEvery"
        ).stdout.strip()
        self.assertEqual(got, "50", msg=f"default maintenanceEvery = '{got}', want 50")

        self.run_cfq("settings", "set", "maintenanceEvery", "0", home=self.home, check=True)
        got = self.run_cfq("settings", "get", "maintenanceEvery", home=self.home).stdout.strip()
        self.assertEqual(got, "0", msg=f"set maintenanceEvery 0 -> got '{got}'")

        proc = self.run_cfq("settings", "set", "maintenanceEvery", "abc", home=self.home)
        self.assertNotEqual(proc.returncode, 0, msg="set maintenanceEvery abc should fail")

        got = self.run_cfq(
            "settings", "get", "maintenanceEvery", home=self.home, env={"CFQ_MAINTENANCE_EVERY": "10"}
        ).stdout.strip()
        self.assertEqual(got, "10", msg=f"env override maintenanceEvery -> got '{got}'")

    def test_conversation_level_enum_default_env(self):
        got = self.run_clean(str(CFQ_BIN), "settings", "get", "conversationLevel").stdout.strip()
        self.assertEqual(got, "admin", msg=f"default conversationLevel = '{got}', want admin")

        listed = self.run_cfq("settings", "list", home=self.home, check=True).stdout
        self.assertIn("conversationLevel", listed)
        self.assertIn("admin", [ln for ln in listed.splitlines() if "conversationLevel" in ln][0])

        self.run_cfq("settings", "set", "conversationLevel", "eli5", home=self.home, check=True)
        got = self.run_cfq("settings", "get", "conversationLevel", home=self.home).stdout.strip()
        self.assertEqual(got, "eli5", msg=f"set conversationLevel eli5 -> got '{got}'")

        proc = self.run_cfq("settings", "set", "conversationLevel", "junior", home=self.home)
        self.assertNotEqual(proc.returncode, 0, msg="set conversationLevel junior should fail")

        got = self.run_cfq(
            "settings", "get", "conversationLevel", home=self.home,
            env={"CFQ_CONVERSATION_LEVEL": "expert"},
        ).stdout.strip()
        self.assertEqual(got, "expert", msg=f"env override conversationLevel -> got '{got}'")

        with tempfile.TemporaryDirectory() as fixture_s:
            self.run_cfq(
                "settings", "set", "--repo", fixture_s, "conversationLevel", "developer",
                home=self.home, check=True,
            )
            got = self.run_cfq(
                "settings", "get", "--repo", fixture_s, "conversationLevel", home=self.home
            ).stdout.strip()
            self.assertEqual(got, "developer", msg=f"repo set conversationLevel -> got '{got}'")

    def test_todo_stale_days_int_default_env(self):
        got = self.run_clean(str(CFQ_BIN), "settings", "get", "todoStaleDays").stdout.strip()
        self.assertEqual(got, "30", msg=f"default todoStaleDays = '{got}', want 30")

        proc = self.run_cfq("settings", "set", "todoStaleDays", "0", home=self.home)
        self.assertNotEqual(proc.returncode, 0, msg="set todoStaleDays 0 should fail")

        got = self.run_cfq(
            "settings", "get", "todoStaleDays", home=self.home, env={"CFQ_TODO_STALE_DAYS": "7"}
        ).stdout.strip()
        self.assertEqual(got, "7", msg=f"env override todoStaleDays -> got '{got}'")

    # 7. codeLanguage, docLanguages, docLevel: defaults, set, invalid, env override, gone key
    def test_07_code_language_doc_languages_doc_level(self):
        got = self.run_clean(
            str(CFQ_BIN), "settings", "get", "codeLanguage"
        ).stdout.strip()
        self.assertEqual(got, "en", msg=f"default codeLanguage = '{got}', want en")

        got = self.run_clean(
            str(CFQ_BIN), "settings", "get", "docLanguages"
        ).stdout.strip()
        self.assertEqual(got, "", msg=f"default docLanguages = '{got}', want empty")

        got = self.run_clean(
            str(CFQ_BIN), "settings", "get", "docLevel"
        ).stdout.strip()
        self.assertEqual(got, "minimal", msg=f"default docLevel = '{got}', want minimal")

        # edge: a CFQ_* var exported by the caller must not leak into an isolated default read
        os.environ["CFQ_DOC_LEVEL"] = "standard"
        try:
            got = self.run_cfq("settings", "get", "docLevel", home=self.home).stdout.strip()
        finally:
            del os.environ["CFQ_DOC_LEVEL"]
        self.assertEqual(
            got, "minimal", msg=f"default docLevel under leaked CFQ_DOC_LEVEL = '{got}', want minimal"
        )

        self.run_cfq("settings", "set", "docLevel", "standard", home=self.home, check=True)
        got = self.run_cfq("settings", "get", "docLevel", home=self.home).stdout.strip()
        self.assertEqual(got, "standard", msg=f"set docLevel standard -> got '{got}'")

        proc = self.run_cfq("settings", "set", "docLevel", "bogus", home=self.home)
        self.assertNotEqual(proc.returncode, 0, msg="set docLevel bogus should fail")

        # docLevel lost its `full` value -- rejected like any other invalid enum value now
        proc = self.run_cfq("settings", "set", "docLevel", "full", home=self.home)
        self.assertNotEqual(proc.returncode, 0, msg="set docLevel full should fail (full was removed)")

        # fallback: a pre-existing global settings.json with the removed "full" value reads back
        # as "standard", with no error and without rewriting the file
        with tempfile.TemporaryDirectory() as legacy_home:
            legacy_dir = f"{legacy_home}/.claude/cfq"
            pathlib.Path(legacy_dir).mkdir(parents=True, exist_ok=True)
            legacy_settings = pathlib.Path(f"{legacy_dir}/settings.json")
            legacy_settings.write_text('{"docLevel":"full"}')

            got = self.run_cfq("settings", "get", "docLevel", home=legacy_home).stdout.strip()
            self.assertEqual(
                got, "standard", msg=f"stored docLevel=full -> got '{got}', want standard"
            )
            self.assertEqual(
                legacy_settings.read_text(),
                '{"docLevel":"full"}',
                msg="stored docLevel=full must not rewrite the settings file",
            )

        # same fallback, repo tier
        with tempfile.TemporaryDirectory() as fixture_s:
            fixture = pathlib.Path(fixture_s)
            repo_settings = fixture / ".claude" / "cfq" / "settings.json"
            repo_settings.parent.mkdir(parents=True, exist_ok=True)
            repo_settings.write_text('{"docLevel":"full"}')

            got = self.run_cfq(
                "settings", "get", "--repo", str(fixture), "docLevel", home=self.home
            ).stdout.strip()
            self.assertEqual(
                got, "standard", msg=f"repo-stored docLevel=full -> got '{got}', want standard"
            )
            self.assertEqual(
                repo_settings.read_text(),
                '{"docLevel":"full"}',
                msg="repo-stored docLevel=full must not rewrite the settings file",
            )

        self.run_cfq("settings", "set", "codeLanguage", "de", home=self.home, check=True)
        got = self.run_cfq("settings", "get", "codeLanguage", home=self.home).stdout.strip()
        self.assertEqual(got, "de", msg=f"set codeLanguage de -> got '{got}'")

        proc = self.run_cfq("settings", "set", "codeLanguage", "de DE", home=self.home)
        self.assertNotEqual(proc.returncode, 0, msg="set codeLanguage 'de DE' should fail")

        self.run_cfq("settings", "set", "docLanguages", "de,fr", home=self.home, check=True)
        got = self.run_cfq("settings", "get", "docLanguages", home=self.home).stdout.strip()
        self.assertEqual(got, "de,fr", msg=f"set docLanguages de,fr -> got '{got}'")

        got = self.run_cfq(
            "settings", "get", "codeLanguage", home=self.home, env={"CFQ_CODE_LANGUAGE": "pt-BR"}
        ).stdout.strip()
        self.assertEqual(got, "pt-BR", msg=f"env override codeLanguage -> got '{got}'")

        got = self.run_cfq(
            "settings", "get", "docLanguages", home=self.home, env={"CFQ_DOC_LANGUAGES": "es"}
        ).stdout.strip()
        self.assertEqual(got, "es", msg=f"env override docLanguages -> got '{got}'")

        got = self.run_cfq(
            "settings", "get", "docLevel", home=self.home, env={"CFQ_DOC_LEVEL": "full"}
        ).stdout.strip()
        self.assertEqual(got, "full", msg=f"env override docLevel -> got '{got}'")

        got = self.run_cfq("settings", "get", "ponytailAuditEvery", home=self.home).stdout.strip()
        self.assertEqual(got, "null", msg=f"ponytailAuditEvery still present, got '{got}'")

    # 8. branchPerBatch, changelogFile, htmlReport: defaults, boolean validation, arbitrary string
    def test_08_branch_per_batch_changelog_file_html_report(self):
        out = self.json_out(
            self.run_clean(str(CFQ_BIN), "settings", "list")
        )
        self.assertEqual(
            out["branchPerBatch"], True, msg=f"default branchPerBatch = {out['branchPerBatch']}, want true"
        )
        self.assertEqual(
            out["changelogFile"],
            ".claude/cfq/changelog.yml",
            msg=f"default changelogFile = {out['changelogFile']}, want .claude/cfq/changelog.yml",
        )
        self.assertEqual(
            out["htmlReport"], True, msg=f"default htmlReport = {out['htmlReport']}, want true"
        )

        proc = self.run_cfq("settings", "set", "branchPerBatch", "nope", home=self.home)
        self.assertNotEqual(proc.returncode, 0, msg="set branchPerBatch nope should fail")
        proc = self.run_cfq("settings", "set", "htmlReport", "nope", home=self.home)
        self.assertNotEqual(proc.returncode, 0, msg="set htmlReport nope should fail")

        self.run_cfq("settings", "set", "branchPerBatch", "false", home=self.home, check=True)
        got = self.run_cfq("settings", "get", "branchPerBatch", home=self.home).stdout.strip()
        self.assertEqual(got, "false", msg=f"set branchPerBatch false -> got '{got}'")

        self.run_cfq("settings", "set", "htmlReport", "true", home=self.home, check=True)
        got = self.run_cfq("settings", "get", "htmlReport", home=self.home).stdout.strip()
        self.assertEqual(got, "true", msg=f"set htmlReport true -> got '{got}'")

        self.run_cfq(
            "settings", "set", "changelogFile", "my.changelog.yml", home=self.home, check=True
        )
        got = self.run_cfq("settings", "get", "changelogFile", home=self.home).stdout.strip()
        self.assertEqual(got, "my.changelog.yml", msg=f"set changelogFile -> got '{got}'")

        self.run_cfq("settings", "set", "changelogFile", "", home=self.home, check=True)
        got = self.run_cfq("settings", "get", "changelogFile", home=self.home).stdout.strip()
        self.assertEqual(got, "", msg=f"set changelogFile empty -> got '{got}'")

    # 9. planExploreModel: default, set, env override
    def test_09_plan_explore_model(self):
        got = self.run_clean(
            str(CFQ_BIN), "settings", "get", "planExploreModel"
        ).stdout.strip()
        self.assertEqual(got, "haiku", msg=f"default planExploreModel = '{got}', want haiku")

        self.run_cfq("settings", "set", "planExploreModel", "opus", home=self.home, check=True)
        got = self.run_cfq("settings", "get", "planExploreModel", home=self.home).stdout.strip()
        self.assertEqual(got, "opus", msg=f"set planExploreModel opus -> got '{got}'")

        got = self.run_cfq(
            "settings",
            "get",
            "planExploreModel",
            home=self.home,
            env={"CFQ_PLAN_EXPLORE_MODEL": "haiku-fast"},
        ).stdout.strip()
        self.assertEqual(got, "haiku-fast", msg=f"env override planExploreModel -> got '{got}'")

    # 9b. implExploreModel: default, set, env override
    def test_09b_impl_explore_model(self):
        got = self.run_clean(
            str(CFQ_BIN), "settings", "get", "implExploreModel"
        ).stdout.strip()
        self.assertEqual(got, "haiku", msg=f"default implExploreModel = '{got}', want haiku")

        self.run_cfq("settings", "set", "implExploreModel", "opus", home=self.home, check=True)
        got = self.run_cfq("settings", "get", "implExploreModel", home=self.home).stdout.strip()
        self.assertEqual(got, "opus", msg=f"set implExploreModel opus -> got '{got}'")

        got = self.run_cfq(
            "settings",
            "get",
            "implExploreModel",
            home=self.home,
            env={"CFQ_IMPL_EXPLORE_MODEL": "haiku-fast"},
        ).stdout.strip()
        self.assertEqual(got, "haiku-fast", msg=f"env override implExploreModel -> got '{got}'")

    # 9b (regression). An unrelated global `get` (e.g. cfq-runtime.sh's internal `get
    # ctxWindowLimits` call inside cfq-dash.sh) must not make every other untouched key report
    # source "global" afterwards -- ensure() only ever materializes an empty {}, never a full copy
    # of the defaults.
    def test_09c_unrelated_global_get_does_not_pollute_source(self):
        with tempfile.TemporaryDirectory() as marker_home, self._home_as(marker_home):
            self.run_clean(
                str(CFQ_BIN), "settings", "get", "ctxWindowLimits", check=True
            )
            got = self.run_clean(
                str(CFQ_BIN),
                "settings",
                "get",
                "--source",
                "maintenanceEvery",
            ).stdout.strip()
            self.assertEqual(
                got,
                '{"value":50,"source":"default"}',
                msg=f"untouched key after unrelated get -> got '{got}', want source default",
            )

    # 10. Repo-scoped settings: precedence chain, scope rejection, unset fall-through, the
    # plain env block. Fresh HOME and a throwaway fixture repo -- never the real repo.
    def test_10_repo_scoped_settings_precedence(self):
        with tempfile.TemporaryDirectory() as repo_home, tempfile.TemporaryDirectory() as fixture_s:
            fixture = pathlib.Path(fixture_s)

            with self._home_as(repo_home):
                got = self.run_clean(
                    str(CFQ_BIN),
                    "settings",
                    "get",
                    "--repo",
                    str(fixture),
                    "--source",
                    "maintenanceEvery",
                ).stdout.strip()
            self.assertEqual(
                got, '{"value":50,"source":"default"}', msg=f"precedence step 1 (default) -> got '{got}'"
            )

            self.run_cfq(
                "settings", "set", "maintenanceEvery", "20", home=repo_home, check=True
            )
            got = self.run_cfq(
                "settings", "get", "--repo", str(fixture), "--source", "maintenanceEvery", home=repo_home
            ).stdout.strip()
            self.assertEqual(
                got, '{"value":20,"source":"global"}', msg=f"precedence step 2 (global) -> got '{got}'"
            )

            self.run_cfq(
                "settings",
                "set",
                "--repo",
                str(fixture),
                "maintenanceEvery",
                "5",
                home=repo_home,
                check=True,
            )
            got = self.run_cfq(
                "settings", "get", "--repo", str(fixture), "--source", "maintenanceEvery", home=repo_home
            ).stdout.strip()
            self.assertEqual(
                got, '{"value":5,"source":"repo"}', msg=f"precedence step 3 (repo) -> got '{got}'"
            )

            got = self.run_cfq(
                "settings",
                "get",
                "--repo",
                str(fixture),
                "--source",
                "maintenanceEvery",
                home=repo_home,
                env={"CFQ_MAINTENANCE_EVERY": "99"},
            ).stdout.strip()
            self.assertEqual(
                got,
                '{"value":99,"source":"env:process"}',
                msg=f"precedence step 4 (env) -> got '{got}'",
            )

            # scanRoots is global-only; --repo set must fail
            proc = self.run_cfq(
                "settings", "set", "--repo", str(fixture), "scanRoots", "/tmp", home=repo_home
            )
            self.assertNotEqual(
                proc.returncode, 0, msg="set scanRoots --repo should fail (global-only scope)"
            )

            # unset --repo falls through to the global value
            self.run_cfq(
                "settings", "unset", "--repo", str(fixture), "maintenanceEvery", home=repo_home, check=True
            )
            got = self.run_cfq(
                "settings", "get", "--repo", str(fixture), "--source", "maintenanceEvery", home=repo_home
            ).stdout.strip()
            self.assertEqual(
                got, '{"value":20,"source":"global"}', msg=f"unset --repo fall-through -> got '{got}'"
            )

            # A repo's own .claude/settings.json "env" block is no longer special: a value
            # that differs from the tiered result is plain process env.
            (fixture / ".claude").mkdir(parents=True, exist_ok=True)
            (fixture / ".claude" / "settings.json").write_text(
                '{"env":{"CFQ_DOC_LEVEL":"standard"}}'
            )
            out = self.json_out(
                self.run_cfq(
                    "settings",
                    "list",
                    "--repo",
                    str(fixture),
                    "--sources",
                    home=repo_home,
                    env={"CFQ_DOC_LEVEL": "standard"},
                )
            )
            got_source = out["docLevel"]
            self.assertEqual(
                got_source,
                {"value": "standard", "source": "env:process"},
                msg=f"env block no longer detected -> got '{got_source}'",
            )

            # The one-time conversion verb is gone: the settings script rejects it.
            proc = self.run_cfq("settings", "migrate", str(fixture), home=repo_home)
            self.assertNotEqual(proc.returncode, 0, msg="the removed verb must fail")

    # 11. describe: well-formed JSON with type/default/scope/env/description, single key and all keys
    def test_11_describe(self):
        out = self.json_out(
            self.run_cfq("settings", "describe", "stopPct", home=self.home)
        )
        for field in ("type", "default", "scope", "env", "description"):
            self.assertIn(field, out, msg=f"describe stopPct missing field '{field}'")

        out = self.json_out(self.run_cfq("settings", "describe", home=self.home))
        for key, entry in out.items():
            for field in ("type", "default", "scope", "env", "description"):
                self.assertIn(
                    field, entry, msg=f"describe (all keys) missing field '{field}' for '{key}'"
                )

    # 12. state store: separate schema-less key/value file, distinct from settings.json
    def test_12_state_store(self):
        with tempfile.TemporaryDirectory() as state_home:
            got = self.run_cfq(
                "settings", "state", "get", "anything", home=state_home
            ).stdout.strip()
            self.assertEqual(got, "null", msg=f"state get on missing key -> got '{got}', want null")

            self.run_cfq(
                "settings", "state", "set", "setupDone", "true", home=state_home, check=True
            )
            got = self.run_cfq(
                "settings", "state", "get", "setupDone", home=state_home
            ).stdout.strip()
            self.assertEqual(got, "true", msg=f"state set/get setupDone round-trip -> got '{got}'")

            # touch settings.json too, then confirm both files exist independently
            self.run_cfq(
                "settings", "set", "maintenanceEvery", "10", home=state_home, check=True
            )

            self.assertTrue(
                pathlib.Path(f"{state_home}/.claude/cfq/settings.json").is_file(),
                msg="settings.json missing after set",
            )
            self.assertTrue(
                pathlib.Path(f"{state_home}/.claude/cfq/state.json").is_file(),
                msg="state.json missing after state set",
            )

            # setupDone is fully gone from the settings schema -- get falls through to its
            # existing unknown-key convention (bare "null"), same as any other key absent from
            # $schema
            got = self.run_cfq(
                "settings", "get", "setupDone", home=state_home
            ).stdout.strip()
            self.assertEqual(
                got, "null", msg=f"get setupDone (removed key) -> got '{got}', want null"
            )

            proc = self.run_cfq("settings", "set", "setupDone", "true", home=state_home)
            self.assertNotEqual(
                proc.returncode, 0, msg="set setupDone should fail (removed from schema)"
            )

            out = self.json_out(self.run_cfq("settings", "list", home=state_home))
            self.assertFalse("setupDone" in out, msg="list still shows setupDone")

    # 13. securityTimeoutSeconds / securityFindingsCap: documented defaults
    def test_13_security_timeout_and_findings_cap(self):
        got = self.run_clean(
            str(CFQ_BIN), "settings", "get", "securityTimeoutSeconds"
        ).stdout.strip()
        self.assertEqual(got, "30", msg=f"default securityTimeoutSeconds = '{got}', want 30")

        got = self.run_clean(
            str(CFQ_BIN), "settings", "get", "securityFindingsCap"
        ).stdout.strip()
        self.assertEqual(got, "20", msg=f"default securityFindingsCap = '{got}', want 20")

    # 14. onePhasePerSession: default, list, set/unset round-trip, invalid value, env override
    def test_14_one_phase_per_session(self):
        got = self.run_clean(
            str(CFQ_BIN), "settings", "get", "onePhasePerSession"
        ).stdout.strip()
        self.assertEqual(got, "true", msg=f"default onePhasePerSession = '{got}', want true")

        out = self.json_out(
            self.run_clean(str(CFQ_BIN), "settings", "list")
        )
        self.assertEqual(
            out["onePhasePerSession"], True, msg=f"list onePhasePerSession = '{out['onePhasePerSession']}', want true"
        )

        proc = self.run_cfq("settings", "set", "onePhasePerSession", "nope", home=self.home)
        self.assertNotEqual(proc.returncode, 0, msg="set onePhasePerSession nope should fail")

        self.run_cfq(
            "settings", "set", "onePhasePerSession", "false", home=self.home, check=True
        )
        got = self.run_cfq(
            "settings", "get", "onePhasePerSession", home=self.home
        ).stdout.strip()
        self.assertEqual(got, "false", msg=f"set onePhasePerSession false -> got '{got}'")

        self.run_cfq("settings", "unset", "onePhasePerSession", home=self.home, check=True)
        got = self.run_clean(
            str(CFQ_BIN), "settings", "get", "onePhasePerSession"
        ).stdout.strip()
        self.assertEqual(
            got, "true", msg=f"unset onePhasePerSession -> got '{got}', want default true"
        )

        got = self.run_cfq(
            "settings",
            "get",
            "onePhasePerSession",
            home=self.home,
            env={"CFQ_ONE_PHASE_PER_SESSION": "false"},
        ).stdout.strip()
        self.assertEqual(got, "false", msg=f"env override onePhasePerSession -> got '{got}'")

    # 15. i18nExcludePatterns: default, list, set/unset round-trip
    def test_15_i18n_exclude_patterns(self):
        default_i18n = "*/locales/*,*/locale/*,*/i18n/*,*/lang/*,*/translations/*"
        got = self.run_clean(
            str(CFQ_BIN), "settings", "get", "i18nExcludePatterns"
        ).stdout.strip()
        self.assertEqual(
            got, default_i18n, msg=f"default i18nExcludePatterns = '{got}', want '{default_i18n}'"
        )

        out = self.json_out(
            self.run_clean(str(CFQ_BIN), "settings", "list")
        )
        got = ",".join(out["i18nExcludePatterns"])
        self.assertEqual(
            got, default_i18n, msg=f"list i18nExcludePatterns = '{got}', want '{default_i18n}'"
        )

        self.run_cfq(
            "settings",
            "set",
            "i18nExcludePatterns",
            "*/vendor/*,*/gen/*",
            home=self.home,
            check=True,
        )
        got = self.run_cfq(
            "settings", "get", "i18nExcludePatterns", home=self.home
        ).stdout.strip()
        self.assertEqual(
            got, "*/vendor/*,*/gen/*", msg=f"set i18nExcludePatterns -> got '{got}'"
        )

        self.run_cfq("settings", "unset", "i18nExcludePatterns", home=self.home, check=True)
        got = self.run_clean(
            str(CFQ_BIN), "settings", "get", "i18nExcludePatterns"
        ).stdout.strip()
        self.assertEqual(
            got, default_i18n, msg=f"unset i18nExcludePatterns -> got '{got}', want default"
        )

    # 16. stopFiveHourPct / stopSevenDayPct: defaults, set/round-trip, -1 (disabled) is valid,
    # below -1 rejected, env override, malformed env falls back to default, list
    def test_16_stop_five_hour_and_seven_day_pct(self):
        got = self.run_clean(
            str(CFQ_BIN), "settings", "get", "stopFiveHourPct"
        ).stdout.strip()
        self.assertEqual(got, "70", msg=f"default stopFiveHourPct = '{got}', want 70")

        got = self.run_clean(
            str(CFQ_BIN), "settings", "get", "stopSevenDayPct"
        ).stdout.strip()
        self.assertEqual(got, "95", msg=f"default stopSevenDayPct = '{got}', want 95")

        self.run_cfq("settings", "set", "stopFiveHourPct", "60", home=self.home, check=True)
        got = self.run_cfq("settings", "get", "stopFiveHourPct", home=self.home).stdout.strip()
        self.assertEqual(got, "60", msg=f"set stopFiveHourPct 60 -> got '{got}'")

        self.run_cfq("settings", "set", "stopFiveHourPct", "-1", home=self.home, check=True)
        got = self.run_cfq("settings", "get", "stopFiveHourPct", home=self.home).stdout.strip()
        self.assertEqual(got, "-1", msg=f"set stopFiveHourPct -1 -> got '{got}'")

        proc = self.run_cfq("settings", "set", "stopFiveHourPct", "-2", home=self.home)
        self.assertNotEqual(proc.returncode, 0, msg="set stopFiveHourPct -2 should fail")
        self.run_cfq("settings", "set", "stopFiveHourPct", "70", home=self.home, check=True)

        self.run_cfq("settings", "set", "stopSevenDayPct", "-1", home=self.home, check=True)
        got = self.run_cfq("settings", "get", "stopSevenDayPct", home=self.home).stdout.strip()
        self.assertEqual(got, "-1", msg=f"set stopSevenDayPct -1 -> got '{got}'")

        proc = self.run_cfq("settings", "set", "stopSevenDayPct", "-2", home=self.home)
        self.assertNotEqual(proc.returncode, 0, msg="set stopSevenDayPct -2 should fail")
        self.run_cfq("settings", "set", "stopSevenDayPct", "95", home=self.home, check=True)

        got = self.run_cfq(
            "settings", "get", "stopFiveHourPct", home=self.home, env={"CFQ_STOP_FIVE_HOUR_PCT": "50"}
        ).stdout.strip()
        self.assertEqual(got, "50", msg=f"env override stopFiveHourPct -> got '{got}'")

        got = self.run_cfq(
            "settings",
            "get",
            "stopFiveHourPct",
            home=self.home,
            env={"CFQ_STOP_FIVE_HOUR_PCT": "abc"},
        ).stdout.strip()
        self.assertEqual(
            got, "70", msg=f"malformed CFQ_STOP_FIVE_HOUR_PCT -> got '{got}', want 70"
        )

        got = self.run_cfq(
            "settings", "get", "stopSevenDayPct", home=self.home, env={"CFQ_STOP_SEVEN_DAY_PCT": "50"}
        ).stdout.strip()
        self.assertEqual(got, "50", msg=f"env override stopSevenDayPct -> got '{got}'")

        got = self.run_cfq(
            "settings",
            "get",
            "stopSevenDayPct",
            home=self.home,
            env={"CFQ_STOP_SEVEN_DAY_PCT": "abc"},
        ).stdout.strip()
        self.assertEqual(
            got, "95", msg=f"malformed CFQ_STOP_SEVEN_DAY_PCT -> got '{got}', want 95"
        )

        out = self.json_out(self.run_cfq("settings", "list", home=self.home))
        self.assertEqual(
            out["stopFiveHourPct"], 70, msg=f"list stopFiveHourPct = '{out['stopFiveHourPct']}', want 70"
        )
        self.assertEqual(
            out["stopSevenDayPct"], 95, msg=f"list stopSevenDayPct = '{out['stopSevenDayPct']}', want 95"
        )

    # 17. HOME unset in the environment (Windows Git Bash sometimes doesn't set it): falls back
    # to pathlib.Path.home() instead of raising KeyError.
    def test_17_home_removed_from_env(self):
        env = {k: v for k, v in os.environ.items() if k != "HOME" and not k.startswith("CFQ_")}
        proc = subprocess.run(
            [str(CFQ_BIN), "settings", "get", "docLevel"], capture_output=True, text=True, env=env,
        )
        self.assertEqual(proc.returncode, 0, msg=f"settings get docLevel without HOME: {proc.stderr}")
        self.assertIn(
            proc.stdout.strip(), ("minimal", "standard"),
            msg=f"unexpected docLevel without HOME: {proc.stdout!r}",
        )


    # 18. Global `set` writes only the key being set -- no materialization of the full merged
    # tier (schema defaults + existing file) into the global settings file.
    def test_18_global_set_writes_only_key(self):
        global_settings = self.home / ".claude" / "cfq" / "settings.json"

        # routine: no global file exists yet
        self.run_cfq("settings", "set", "grillMode", "classic", home=self.home, check=True)
        got = json.loads(global_settings.read_text())
        self.assertEqual(
            got, {"grillMode": "classic"},
            msg=f"routine global set -> got {got}, want only the set key",
        )

        # edge: global file already holds an unrelated explicit key
        global_settings.write_text('{"docLevel":"standard"}')
        self.run_cfq("settings", "set", "grillMode", "classic", home=self.home, check=True)
        got = json.loads(global_settings.read_text())
        self.assertEqual(
            got, {"docLevel": "standard", "grillMode": "classic"},
            msg=f"edge global set -> got {got}, want existing key kept, no defaults added",
        )

        # default change takes effect: a schema default change is visible even though this
        # global file was written by a prior `set` -- proves no frozen value exists
        global_settings.write_text('{"grillMode":"classic"}')
        got = self.run_cfq(
            "settings", "get", "changelogFile", home=self.home
        ).stdout.strip()
        self.assertEqual(
            got, ".claude/cfq/changelog.yml",
            msg=f"changelogFile after unrelated set -> got '{got}', want schema default",
        )

        # failure: an invalid set must not touch the file at all (validate before any write)
        before = global_settings.read_text()
        proc = self.run_cfq("settings", "set", "grillMode", "bogus", home=self.home)
        self.assertNotEqual(proc.returncode, 0, msg="set grillMode bogus should fail")
        after = global_settings.read_text()
        self.assertEqual(
            before, after, msg="failed global set must not modify the settings file"
        )

    # 19. frameworkRepo: default, absolute set, relative rejected, global-only scope
    def test_19_framework_repo(self):
        got = self.run_clean(
            str(CFQ_BIN), "settings", "get", "frameworkRepo"
        ).stdout.strip()
        self.assertEqual(got, "", msg=f"default frameworkRepo = '{got}', want empty")

        self.run_cfq(
            "settings", "set", "frameworkRepo", "/tmp/framework-repo", home=self.home, check=True
        )
        got = self.run_cfq(
            "settings", "get", "frameworkRepo", home=self.home
        ).stdout.strip()
        self.assertEqual(got, "/tmp/framework-repo", msg=f"set absolute path -> got '{got}'")

        proc = self.run_cfq("settings", "set", "frameworkRepo", "relative", home=self.home)
        self.assertNotEqual(proc.returncode, 0, msg="set relative frameworkRepo should fail")

        with tempfile.TemporaryDirectory() as fixture_s:
            fixture = pathlib.Path(fixture_s)
            proc = self.run_cfq(
                "settings", "set", "--repo", str(fixture), "frameworkRepo", "/tmp/x",
                home=self.home,
            )
            self.assertNotEqual(
                proc.returncode, 0, msg="set frameworkRepo --repo should fail (global-only scope)"
            )


    # 19a. the three absolute-path settings accept a Windows drive path, never a relative or UNC one
    def test_absolute_path_settings_accept_drive_letters(self):
        good = ["/abs/dir", "C:\\Users\\me\\x", "C:/Users/me/x", "d:\\x", ""]
        bad = ["relative/dir", "C:", "C:rel", "\\\\server\\share"]
        cases = [
            ("reportDir", "global"),
            ("reportDir", "repo"),
            ("telemetrySyncRepo", "global"),
            ("telemetrySyncRepo", "repo"),
            ("frameworkRepo", "global"),
        ]
        with tempfile.TemporaryDirectory() as repo_s:
            for key, scope in cases:
                scope_args = ["--repo", repo_s] if scope == "repo" else []
                for val in good:
                    with self.subTest(key=key, scope=scope, value=val):
                        self.run_cfq(
                            "settings", "set", *scope_args, key, val, home=self.home, check=True
                        )
                        got = self.run_cfq(
                            "settings", "get", *scope_args, key, home=self.home
                        ).stdout.strip()
                        self.assertEqual(got, val)
                for val in bad:
                    with self.subTest(key=key, scope=scope, rejected=val):
                        proc = self.run_cfq(
                            "settings", "set", *scope_args, key, val, home=self.home
                        )
                        self.assertNotEqual(proc.returncode, 0)
                        self.assertIn("does not match the required pattern", proc.stderr)

    # 19b. editor: default, valid set, rejected values, repo scope allowed
    def test_19b_editor(self):
        got = self.run_cfq("settings", "get", "editor", home=self.home).stdout.strip()
        self.assertEqual(got, "vscode", msg=f"default editor = '{got}'")

        self.run_cfq("settings", "set", "editor", "cursor", home=self.home, check=True)
        got = self.run_cfq("settings", "get", "editor", home=self.home).stdout.strip()
        self.assertEqual(got, "cursor")
        self.run_cfq("settings", "set", "editor", "off", home=self.home, check=True)

        for bad in ("Bad Scheme", "Cursor", "1code"):
            proc = self.run_cfq("settings", "set", "editor", bad, home=self.home)
            self.assertNotEqual(proc.returncode, 0, msg=f"set editor '{bad}' should fail")

        with tempfile.TemporaryDirectory() as fixture:
            self.run_cfq(
                "settings", "set", "--repo", fixture, "editor", "kiro", home=self.home, check=True
            )
            got = self.run_cfq(
                "settings", "get", "--repo", fixture, "editor", home=self.home
            ).stdout.strip()
            self.assertEqual(got, "kiro", msg="editor is repo-scoped")

    # 19c. hostPlatform: default, valid set, rejected value, global-only
    def test_19c_host_platform(self):
        got = self.run_cfq("settings", "get", "hostPlatform", home=self.home).stdout.strip()
        self.assertEqual(got, "auto", msg=f"default hostPlatform = '{got}'")

        self.run_cfq("settings", "set", "hostPlatform", "wsl", home=self.home, check=True)
        got = self.run_cfq("settings", "get", "hostPlatform", home=self.home).stdout.strip()
        self.assertEqual(got, "wsl")

        proc = self.run_cfq("settings", "set", "hostPlatform", "linux", home=self.home)
        self.assertNotEqual(proc.returncode, 0, msg="set hostPlatform linux should fail")

        with tempfile.TemporaryDirectory() as fixture:
            proc = self.run_cfq(
                "settings", "set", "--repo", fixture, "hostPlatform", "posix", home=self.home
            )
            self.assertNotEqual(proc.returncode, 0, msg="hostPlatform --repo should fail (global-only)")

    # 19d. wslDistro: default, valid set, rejected value, global-only
    def test_19d_wsl_distro(self):
        got = self.run_cfq("settings", "get", "wslDistro", home=self.home).stdout.strip()
        self.assertEqual(got, "", msg=f"default wslDistro = '{got}'")

        self.run_cfq("settings", "set", "wslDistro", "AlmaLinux9", home=self.home, check=True)
        got = self.run_cfq("settings", "get", "wslDistro", home=self.home).stdout.strip()
        self.assertEqual(got, "AlmaLinux9")

        proc = self.run_cfq("settings", "set", "wslDistro", "a/b", home=self.home)
        self.assertNotEqual(proc.returncode, 0, msg="set wslDistro a/b should fail")

        with tempfile.TemporaryDirectory() as fixture:
            proc = self.run_cfq(
                "settings", "set", "--repo", fixture, "wslDistro", "Ubuntu", home=self.home
            )
            self.assertNotEqual(proc.returncode, 0, msg="wslDistro --repo should fail (global-only)")

    # 20. settings menu: every key in exactly one group, fixed group order and titles.
    def test_20_menu_groups_cover_every_key_once_in_fixed_order(self):
        want_group_keys = {
            "models": {
                "planModels", "implModels", "orchestratorModels", "allowAnyModel",
                "planExploreModel", "planExploreModelComplex", "implExploreModel",
                "implExploreModelComplex", "planSessionEffort", "implSessionEffort",
                "workerModels", "workerEffort", "testerModel", "testerEffort",
                "exploreEffort", "exploreEffortComplex", "leanOrchestratorModels",
            },
            "planning": {"grillMode", "useMattpocockGrilling", "planBlockedPlugins", "auditBarrier", "preflightInjection", "planProofRead", "dialogLines", "planStyle"},
            "implementation": {
                "orchestratorMode", "strictWorkerReport", "testerStrictReport", "testerCommitGate", "onePhasePerSession", "branchPerBatch", "baseBranchStrategy",
                "implBlockedPlugins",
                "phaseCommitCommand",
                "batchReview", "batchReviewFindings", "requiredTools",
            },
            "limits": {
                "stopUsed", "stopFiveHourPct", "stopSevenDayPct", "ctxWindowLimits",
                "sessionStaleSeconds", "todoStaleDays",
            },
            "language": {"codeLanguage", "docLanguages", "docLevel", "conversationLevel", "i18nExcludePatterns"},
            "maintenance": {
                "maintenanceEvery", "usePonytailAudit", "securityTimeoutSeconds",
                "securityFindingsCap",
            },
            "reports": {
                "htmlReport", "reportDir", "telemetrySyncRepo", "changelogFile", "editor",
                "hostPlatform", "wslDistro",
            },
            "repo": {"gitStatePolicy", "scanRoots", "frameworkRepo"},
        }
        want_order = [
            "models", "planning", "implementation", "limits", "language", "maintenance",
            "reports", "repo",
        ]
        want_titles = {
            "models": "Models",
            "planning": "Planning",
            "implementation": "Implementation",
            "limits": "Limits & handoff",
            "language": "Language & docs",
            "maintenance": "Maintenance & security",
            "reports": "Reports & telemetry",
            "repo": "Repo & git",
        }

        out = self.json_out(
            self.run_cfq("settings", "menu", "--format", "json", home=self.home)
        )
        groups = out["groups"]

        self.assertEqual(
            [g["id"] for g in groups], want_order, msg="menu group order is not fixed"
        )

        seen_keys = {}
        all_schema_keys = self.json_out(
            self.run_cfq("settings", "describe", home=self.home)
        ).keys()
        for g in groups:
            self.assertEqual(
                g["title"], want_titles[g["id"]], msg=f"wrong title for group '{g['id']}'"
            )
            got_keys = {k["key"] for k in g["keys"]}
            self.assertTrue(got_keys, msg=f"group '{g['id']}' is empty")
            self.assertEqual(
                got_keys, want_group_keys[g["id"]],
                msg=f"group '{g['id']}' keys = {got_keys}, want {want_group_keys[g['id']]}",
            )
            for key in got_keys:
                self.assertNotIn(
                    key, seen_keys, msg=f"key '{key}' appears in more than one group"
                )
                seen_keys[key] = g["id"]

        self.assertEqual(
            set(seen_keys), set(all_schema_keys),
            msg="menu groups do not cover exactly the schema's keys",
        )

    # 21. settings menu (text, no --group): header, legend, non-default keys listed first inside
    # each affected group, with the right markers.
    def test_21_menu_overview_text_markers_and_ordering(self):
        with tempfile.TemporaryDirectory() as fixture_s:
            fixture = pathlib.Path(fixture_s)

            self.run_cfq(
                "settings", "set", "maintenanceEvery", "10", home=self.home, check=True
            )
            self.run_cfq(
                "settings", "set", "--repo", str(fixture), "docLevel", "standard",
                home=self.home, check=True,
            )

            out = self.run_cfq(
                "settings", "menu", "--repo", str(fixture), home=self.home
            ).stdout
            lines = out.splitlines()

            self.assertEqual(lines[0], f"SETTINGS · {fixture.name}")
            self.assertEqual(
                lines[1], "[D] default  [G] global  [R] repo  [E] env"
            )
            for line in lines:
                self.assertNotIn("&nbsp;", line)
                self.assertEqual(line, line.rstrip(), msg=f"trailing whitespace: {line!r}")

            lang_idx = lines.index("5. Language & docs")
            self.assertIn("[R]  docLevel      standard", lines[lang_idx + 1])
            self.assertTrue(
                lines[lang_idx + 1].strip().startswith("[R]"),
                msg="non-default docLevel is not listed first in Language & docs",
            )

            maint_idx = lines.index("6. Maintenance & security")
            self.assertIn("[G]  maintenanceEvery  10", lines[maint_idx + 1])
            self.assertTrue(
                lines[maint_idx + 1].strip().startswith("[G]"),
                msg="non-default maintenanceEvery is not listed first in Maintenance & security",
            )

    # 22. settings menu --group <id> (text): every key, marker/value/type/range/scope note.
    def test_22_menu_group_text_range_and_scope_note(self):
        out = self.run_cfq(
            "settings", "menu", "--group", "limits", home=self.home
        ).stdout
        self.assertIn("SETTINGS · global · Limits & handoff", out)
        stop_used_line = next(l for l in out.splitlines() if "stopUsed" in l)
        self.assertIn(">= -1", stop_used_line, msg=f"stopUsed range info missing: {stop_used_line!r}")

        out = self.run_cfq(
            "settings", "menu", "--group", "repo", home=self.home
        ).stdout
        scan_roots_line = next(l for l in out.splitlines() if "scanRoots" in l)
        self.assertIn(
            "global only", scan_roots_line, msg=f"scanRoots missing 'global only': {scan_roots_line!r}"
        )
        for line in out.splitlines():
            self.assertEqual(line, line.rstrip(), msg=f"trailing whitespace: {line!r}")

    # 22b. settings menu --group: an env var shadowing a key shows marker E.
    def test_22b_menu_group_env_shadow_marker(self):
        out = self.run_cfq(
            "settings", "menu", "--group", "maintenance", home=self.home,
            env={"CFQ_MAINTENANCE_EVERY": "99"},
        ).stdout
        maint_line = next(l for l in out.splitlines() if "maintenanceEvery" in l)
        self.assertTrue(
            maint_line.strip().startswith("[E]"), msg=f"env-shadowed key not marked E: {maint_line!r}"
        )

    # 23. settings menu --group nope: UNKNOWN_GROUP, non-zero exit.
    def test_23_menu_unknown_group(self):
        proc = self.run_cfq("settings", "menu", "--group", "nope", home=self.home)
        self.assertNotEqual(proc.returncode, 0, msg="menu --group nope should fail")
        err = self.json_out_stderr(proc)
        self.assertEqual(err["status"], "UNKNOWN_GROUP", msg=f"got {err}")

    # 24. A read without a tier flag answers for the repository of the working directory.
    def _tier_fixture(self):
        r = self.make_repo("r")
        self.run_cfq("settings", "set", "stopUsed", "90000", check=True)
        self.run_cfq("settings", "set", "--repo", str(r), "stopUsed", "50000", check=True)
        return r

    def _get(self, *args, cwd, lookup=True, env=None):
        run_env = {"CFQ_SETTINGS_AUTO_REPO": "1"} if lookup else {}
        run_env.update(env or {})
        return self.run_cfq("settings", *args, cwd=str(cwd), env=run_env)

    def test_24_effective_value_by_default(self):
        r = self._tier_fixture()
        r2 = self.make_repo("r2")
        sub = r / "a" / "b"
        sub.mkdir(parents=True)
        cases = [
            ("routine", ("get", "stopUsed"), r, True, None, "50000"),
            ("sub-directory", ("get", "stopUsed"), sub, True, None, "50000"),
            ("global flag", ("get", "--global", "stopUsed"), r, True, None, "90000"),
            ("default flag", ("get", "--default", "stopUsed"), r, True, None, "125000"),
            ("explicit repo wins over cwd", ("get", "--repo", str(r2), "stopUsed"), r, True, None, "90000"),
            ("outside a repo", ("get", "stopUsed"), self.home, True, None, "90000"),
            ("suite default", ("get", "stopUsed"), r, False, None, "90000"),
            ("env beats repo", ("get", "stopUsed"), r, True, {"CFQ_STOP_USED": "70000"}, "70000"),
            ("default ignores env", ("get", "--default", "stopUsed"), r, True, {"CFQ_STOP_USED": "70000"}, "125000"),
        ]
        for name, args, cwd, lookup, env, want in cases:
            with self.subTest(name):
                proc = self._get(*args, cwd=cwd, lookup=lookup, env=env)
                self.assertEqual(proc.stdout.strip(), want, msg=proc.stderr)

    def test_24b_list_scopes(self):
        r = self._tier_fixture()
        for args, want in ((("list",), 50000), (("list", "--global"), 90000), (("list", "--default"), 125000)):
            with self.subTest(args):
                out = self.json_out(self._get(*args, cwd=r))
                self.assertEqual(out["stopUsed"], want)

    def test_24c_source_follows_scope(self):
        r = self._tier_fixture()
        for flag, want in ((None, "repo"), ("--global", "global"), ("--default", "default")):
            with self.subTest(flag):
                args = ["get", "--source"] + ([flag] if flag else []) + ["stopUsed"]
                out = self.json_out(self._get(*args, cwd=r))
                self.assertEqual(out["source"], want)

    def test_24d_conflicting_flags_fail(self):
        r = self._tier_fixture()
        for a, b in (("--repo", "--global"), ("--global", "--default"), ("--repo", "--default")):
            with self.subTest((a, b)):
                args = ["get"]
                for flag in (a, b):
                    args.append(flag)
                    if flag == "--repo":
                        args.append(str(r))
                args.append("stopUsed")
                proc = self._get(*args, cwd=r)
                self.assertNotEqual(proc.returncode, 0)
                self.assertIn(a, proc.stderr)
                self.assertIn(b, proc.stderr)

    def test_24e_set_shadow_note(self):
        r = self._tier_fixture()
        repo_file = r / ".claude" / "cfq" / "settings.json"
        proc = self._get("set", "stopUsed", "80000", cwd=r)
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        self.assertEqual(proc.stdout, "")
        glob = json.loads((self.home / ".claude" / "cfq" / "settings.json").read_text())
        self.assertEqual(glob["stopUsed"], 80000)
        self.assertEqual(json.loads(repo_file.read_text())["stopUsed"], 50000)
        self.assertIn("stopUsed", proc.stderr)
        self.assertIn(str(repo_file), proc.stderr)
        # explicit --repo write: no note
        proc = self._get("set", "--repo", str(r), "stopUsed", "60000", cwd=r)
        self.assertEqual(proc.stderr, "")
        # lookup off: no note
        proc = self._get("set", "stopUsed", "81000", cwd=r, lookup=False)
        self.assertEqual(proc.stderr, "")

    def test_24f_unset_touches_global_only(self):
        r = self._tier_fixture()
        repo_file = r / ".claude" / "cfq" / "settings.json"
        proc = self._get("unset", "stopUsed", cwd=r)
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        glob = json.loads((self.home / ".claude" / "cfq" / "settings.json").read_text())
        self.assertNotIn("stopUsed", glob)
        self.assertEqual(json.loads(repo_file.read_text())["stopUsed"], 50000)

    def test_24g_suite_switches_lookup_off(self):
        self.assertEqual(self._base_env()["CFQ_SETTINGS_AUTO_REPO"], "0")

    # 25. Nine more keys carry an env variable.
    def test_25_env_variables_for_simple_keys(self):
        rows = [
            ("branchPerBatch", "CFQ_BRANCH_PER_BATCH", "0", "false"),
            ("changelogFile", "CFQ_CHANGELOG_FILE", "docs/CHANGES.yml", "docs/CHANGES.yml"),
            ("htmlReport", "CFQ_HTML_REPORT", "0", "false"),
            ("planBlockedPlugins", "CFQ_PLAN_BLOCKED_PLUGINS", "a,b", "a,b"),
            ("implBlockedPlugins", "CFQ_IMPL_BLOCKED_PLUGINS", "a,b", "a,b"),
            ("securityTimeoutSeconds", "CFQ_SECURITY_TIMEOUT_SECONDS", "5", "5"),
            ("securityFindingsCap", "CFQ_SECURITY_FINDINGS_CAP", "3", "3"),
            ("gitStatePolicy", "CFQ_GIT_STATE_POLICY", "trackable", "trackable"),
            ("i18nExcludePatterns", "CFQ_I18N_EXCLUDE_PATTERNS", "*/x/*,*/y/*", "*/x/*,*/y/*"),
        ]
        for key, var, value, want in rows:
            with self.subTest(key):
                proc = self.run_cfq("settings", "get", key, env={var: value})
                self.assertEqual(proc.stdout.strip(), want, msg=proc.stderr)
                src = self.json_out(self.run_cfq("settings", "get", "--source", key, env={var: value}))
                self.assertEqual(src["source"], "env:process")
                desc = self.json_out(self.run_cfq("settings", "describe", key))
                self.assertEqual(desc["env"], var)

    def test_25b_malformed_integer_env_keeps_tiered_value(self):
        self.run_cfq("settings", "set", "securityFindingsCap", "7", check=True)
        proc = self.run_cfq("settings", "get", "securityFindingsCap", env={"CFQ_SECURITY_FINDINGS_CAP": "abc"})
        self.assertEqual(proc.stdout.strip(), "7")

    def test_25c_ctx_window_limits_has_no_env_variable(self):
        desc = self.json_out(self.run_cfq("settings", "describe", "ctxWindowLimits"))
        self.assertIsNone(desc["env"])

    # 26. Keys cfq does not know are reported, never edited.
    def _unknown_fixture(self):
        r = self.make_repo("unk")
        gfile = self.home / ".claude" / "cfq" / "settings.json"
        gfile.parent.mkdir(parents=True, exist_ok=True)
        gfile.write_text(json.dumps({"stopPct": 0, "stopUsed": 1}))
        rfile = r / ".claude" / "cfq" / "settings.json"
        rfile.parent.mkdir(parents=True, exist_ok=True)
        rfile.write_text(json.dumps({"madeUpKey": True}))
        return r, gfile, rfile

    _STOPPCT_HINT = "replaced by stopUsed (absolute tokens, not percent)"

    def test_26_unknown_keys_by_scope(self):
        r, gfile, rfile = self._unknown_fixture()
        glob_entry = {"key": "stopPct", "tier": "global", "file": str(gfile), "hint": self._STOPPCT_HINT}
        repo_entry = {"key": "madeUpKey", "tier": "repo", "file": str(rfile), "hint": ""}
        out = self.json_out(self.run_cfq("settings", "unknown", "--global"))
        self.assertEqual(out, [glob_entry])
        out = self.json_out(self.run_cfq("settings", "unknown", "--repo", str(r)))
        self.assertEqual(out, [glob_entry, repo_entry])

    def test_26b_unknown_keys_clean_and_broken_files(self):
        r, gfile, rfile = self._unknown_fixture()
        cases = [
            ("clean", '{"stopUsed": 1}', '{"docLevel": "standard"}'),
            ("broken", "this is not json", "{"),
            ("list", "[1, 2]", '["x"]'),
        ]
        for name, gtext, rtext in cases:
            with self.subTest(name):
                gfile.write_text(gtext)
                rfile.write_text(rtext)
                proc = self.run_cfq("settings", "unknown", "--repo", str(r))
                self.assertEqual(proc.returncode, 0, msg=proc.stderr)
                self.assertEqual(self.json_out(proc), [])

    def test_26c_unknown_keys_flag_conflict(self):
        r, _, _ = self._unknown_fixture()
        proc = self.run_cfq("settings", "unknown", "--repo", str(r), "--global")
        self.assertNotEqual(proc.returncode, 0)

    def test_26d_menu_ends_with_unknown_key_lines(self):
        r, gfile, rfile = self._unknown_fixture()
        want_tail = (
            f"\n\n⚠️ unknown key 'stopPct' in {gfile} — ignored ({self._STOPPCT_HINT})"
            f"\n⚠️ unknown key 'madeUpKey' in {rfile} — ignored"
        )
        for extra in ((), ("--group", "limits")):
            with self.subTest(extra):
                out = self.run_cfq("settings", "menu", "--repo", str(r), *extra).stdout.rstrip("\n")
                self.assertTrue(out.endswith(want_tail), msg=out)
        data = self.json_out(self.run_cfq("settings", "menu", "--repo", str(r), "--format", "json"))
        self.assertEqual([u["key"] for u in data["unknownKeys"]], ["stopPct", "madeUpKey"])
        self.assertIn("groups", data)

    def test_26e_menu_without_unknown_keys_is_unchanged(self):
        r = self.make_repo("clean")
        out = self.run_cfq("settings", "menu", "--repo", str(r)).stdout
        self.assertNotIn("unknown key", out)
        data = self.json_out(self.run_cfq("settings", "menu", "--repo", str(r), "--format", "json"))
        self.assertEqual(data["unknownKeys"], [])

    # 27. requiredTools: default empty, settable per repo, listed.
    def test_27_required_tools(self):
        out = self.json_out(self.run_cfq("settings", "list", home=self.home))
        self.assertEqual(out["requiredTools"], [], msg=f"default requiredTools = {out.get('requiredTools')}")

        r = self.make_repo("required-tools")
        self.run_cfq(
            "settings", "set", "--repo", str(r), "requiredTools", "py:pytest", home=self.home,
            check=True,
        )
        out = self.json_out(self.run_cfq("settings", "list", "--repo", str(r), home=self.home))
        self.assertEqual(out["requiredTools"], ["py:pytest"])
        got = self.run_cfq(
            "settings", "get", "--repo", str(r), "requiredTools", home=self.home
        ).stdout.strip()
        self.assertEqual(got, "py:pytest")

    def json_out_stderr(self, proc):
        try:
            return json.loads(proc.stderr)
        except json.JSONDecodeError:
            self.fail(f"could not parse JSON, raw stderr: {proc.stderr!r}")


# -- guard: a script that holds a repository path must name it when it reads a setting --------

_SETTINGS_READ = re.compile(r'"settings",\s*"(get|list)"')
_STRING_LITERAL = re.compile(r'"([^"\\]*)"')
# The two documented callers that have no repository path to pass: each may make one flagless
# read, answered for the repository of the working directory.
_FLAGLESS_FALLBACK_FILES = {"ctx_usage.py", "cfq_runtime.py"}


def _enclosing_call(text, pos):
    """The `( ... )` text of the innermost call that contains the character at `pos`."""
    depth = 0
    start = None
    for i in range(pos - 1, -1, -1):
        if text[i] == ")":
            depth += 1
        elif text[i] == "(":
            if depth == 0:
                start = i
                break
            depth -= 1
    if start is None:
        return text[pos:]
    depth = 0
    for j in range(start, len(text)):
        if text[j] == "(":
            depth += 1
        elif text[j] == ")":
            depth -= 1
            if depth == 0:
                return text[start:j + 1]
    return text[start:]


def find_unscoped_settings_reads(name, source, fallback_used=None):
    """Returns `(violations, total)` for one source file: every call with the adjacent literals
    `"settings", "get"` or `"settings", "list"` is counted; a violation is one that names no
    repository (`"--repo"`, `"--global"` or `*repo_args`), does not read a global-only key and is
    not the single documented flagless fallback of its file. `fallback_used` is the set of file
    names whose fallback is already spent."""
    fallback_used = set() if fallback_used is None else fallback_used
    global_only = {k for k, v in cfq_settings.SCHEMA.items() if v.get("scope") == ["global"]}
    text = re.sub(r"\s+", " ", source)
    violations = []
    total = 0
    for match in _SETTINGS_READ.finditer(text):
        total += 1
        call = _enclosing_call(text, match.start())
        if '"--repo"' in call or '"--global"' in call or "*repo_args" in call:
            continue
        literals = _STRING_LITERAL.findall(call)
        if match.group(1) == "get" and literals and literals[-1] in global_only:
            continue
        if name in _FLAGLESS_FALLBACK_FILES and name not in fallback_used:
            fallback_used.add(name)
            continue
        violations.append(f"{name}: {call}")
    return violations, total


class RepoScopedReadGuardTest(unittest.TestCase):
    def test_no_script_reads_a_repo_scoped_key_without_naming_the_repo(self):
        files = sorted(SCRIPTS_DIR.glob("*.py")) + sorted((SCRIPTS_DIR / "cfq_lib").glob("*.py"))
        violations = []
        total = 0
        fallback_used = set()
        for path in files:
            found, count = find_unscoped_settings_reads(path.name, path.read_text(), fallback_used)
            violations.extend(found)
            total += count
        self.assertGreaterEqual(total, 10, msg=f"the scan found only {total} settings reads")
        self.assertEqual(
            violations, [],
            msg="settings read without --repo/--global for a repo-scoped key:\n" + "\n".join(violations),
        )

    def test_scanner_flags_a_repo_scoped_key_and_spares_a_global_only_one(self):
        violations, total = find_unscoped_settings_reads("x.py", 'cfq_run("settings", "get", "stopUsed")')
        self.assertEqual((len(violations), total), (1, 1), msg=f"stopUsed not flagged: {violations}")
        violations, total = find_unscoped_settings_reads("x.py", 'cfq_run("settings", "get", "scanRoots")')
        self.assertEqual((violations, total), ([], 1), msg=f"scanRoots flagged: {violations}")
        spread = 'cfq_run(\n    "settings", "list",\n    "--repo", repo)'
        self.assertEqual(find_unscoped_settings_reads("x.py", spread), ([], 1))
        self.assertEqual(find_unscoped_settings_reads("x.py", 'cfq_run("settings", "state", "get", "k")'), ([], 0))


if __name__ == "__main__":
    unittest.main()
