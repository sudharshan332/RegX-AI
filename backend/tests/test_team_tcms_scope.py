"""TCMS team paths for CPDB and AHV, and testcase cache isolation."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from team_profile import build_tcms_url, profile_for_team  # noqa: E402


class TeamTcmsUrlTests(unittest.TestCase):
    def test_cpdb_and_ahv_urls_match_the_milestone_page(self):
        expected = {
            "CPDB_FT": "CPDB",
            "AHV_FT": "AHV",
        }
        for team_id, team in expected.items():
            profile = profile_for_team(team_id)
            self.assertEqual(profile["tcms_team"], team)
            self.assertEqual(profile["test_set_prefix"], "test_sets/milestones/7.7/%s/" % team)
            self.assertEqual(profile["lst_root"], "test_sets/milestones/7.7/%s" % team)
            self.assertNotIn("FunctionalTest", profile["test_set_prefix"])
            url = build_tcms_url(profile)
            self.assertIn("7.7%2F" + team, url)
            self.assertIn("test_sets%2Fmilestones%2F7.7%2F" + team + "%2F", url)
            self.assertNotIn(team + "%2FFunctionalTest", url)
            self.assertIn("category=FunctionalTest", url)
            self.assertIn("type=All", url)

    def test_cdp_keeps_the_functional_test_folder(self):
        profile = profile_for_team("CDP_FT")
        self.assertEqual(
            profile["test_set_prefix"],
            "test_sets/milestones/7.7/CDP/FunctionalTest/",
        )
        self.assertEqual(profile["lst_root"], "test_sets/milestones/7.7/CDP/FunctionalTest")


class TestcaseTeamCacheTests(unittest.TestCase):
    def test_aggregate_prefix_does_not_add_functional_test(self):
        import test_flask as tf

        payload = json.loads(tf._build_aggregate_payload(
            "7.7", "7.7", "CPDB", "test_sets/milestones/7.7/", 0, 10,
        ))
        encoded = json.dumps(payload)
        self.assertIn("test_sets/milestones/7.7/CPDB/", encoded)
        self.assertNotIn("CPDB/FunctionalTest", encoded)
        self.assertIn("7.7/CPDB", encoded)

    def test_other_team_does_not_read_flat_cdp_cache(self):
        import test_flask as tf

        legacy_root = tempfile.mkdtemp()
        team_dir = tempfile.mkdtemp()
        with open(os.path.join(legacy_root, "testcase_management_7.7_CDP.json"), "w", encoding="utf-8") as handle:
            json.dump({
                "last_updated": "2026-01-01T00:00:00+00:00",
                "testcases": [{"name": "cdp.only"}],
            }, handle)
        prev_dir = tf.TESTCASE_MGMT_DATA_DIR
        prev_env = os.environ.pop("REGX_TEAM_DATA_DIR", None)
        orig_data_dir = tf._testcase_mgmt_data_dir
        orig_legacy = tf._get_legacy_data_dir
        orig_default = tf._default_tcms_team
        tf.TESTCASE_MGMT_DATA_DIR = ""
        tf._testcase_mgmt_data_dir = lambda: team_dir
        tf._get_legacy_data_dir = lambda: legacy_root
        tf._default_tcms_team = lambda: "CPDB"
        try:
            paths = tf._tc_data_candidate_paths("7.7", "CDP")
            self.assertTrue(paths)
            self.assertFalse(any(os.path.abspath(path).startswith(os.path.abspath(legacy_root)) for path in paths))
            loaded = tf._load_tc_data("7.7", "CDP")
            self.assertEqual(loaded["testcases"], [])
            tf._default_tcms_team = lambda: "CDP"
            loaded_cdp = tf._load_tc_data("7.7", "CDP")
            self.assertEqual(loaded_cdp["testcases"][0]["name"], "cdp.only")
        finally:
            tf.TESTCASE_MGMT_DATA_DIR = prev_dir
            tf._testcase_mgmt_data_dir = orig_data_dir
            tf._get_legacy_data_dir = orig_legacy
            tf._default_tcms_team = orig_default
            if prev_env is None:
                os.environ.pop("REGX_TEAM_DATA_DIR", None)
            else:
                os.environ["REGX_TEAM_DATA_DIR"] = prev_env


if __name__ == "__main__":
    unittest.main()
