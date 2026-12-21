"""A team must not cache another team's Home tag."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from auth import create_jwt  # noqa: E402


class TestTeamTagCatalog(unittest.TestCase):
    def setUp(self):
        import test_flask as tf

        self.tf = tf
        self.client = tf.app.test_client()
        self.token = create_jwt("alice", "Alice", "alice@nutanix.com", team="CPDB_FT")
        self.headers = {"Authorization": "Bearer %s" % self.token}
        self.tmpdir = tempfile.mkdtemp()
        self._prev_override = os.environ.get("REGX_TEAM_DATA_DIR")
        os.environ["REGX_TEAM_DATA_DIR"] = self.tmpdir
        with open(os.path.join(self.tmpdir, "regression_config.json"), "w", encoding="utf-8") as fh:
            json.dump({
                "input_mode": "tag",
                "default_tag": None,
                "added_tags": ["77_RSS_11Nov"],
                "tag": "",
                "task_ids": [],
            }, fh)

    def tearDown(self):
        if self._prev_override is None:
            os.environ.pop("REGX_TEAM_DATA_DIR", None)
        else:
            os.environ["REGX_TEAM_DATA_DIR"] = self._prev_override

    def test_catalog_accepts_only_this_teams_tags(self):
        self.assertTrue(self.tf.tag_in_team_catalog("77_RSS_11Nov"))
        self.assertFalse(self.tf.tag_in_team_catalog("cdp_master_full_reg"))
        self.assertFalse(self.tf.tag_in_team_catalog("7.6.1_RC"))

    def test_foreign_tag_is_rejected_and_not_cached(self):
        response = self.client.get(
            "/mcp/regression/triage-accuracy?tag=cdp_master_full_reg",
            headers=self.headers,
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("not saved for this team", response.get_json()["error"])
        self.assertFalse(os.path.exists(
            os.path.join(self.tmpdir, "triage_accuracy_data_cdp_master_full_reg.json")
        ))

    def test_save_skips_a_tag_outside_the_catalog(self):
        self.tf.save_triage_accuracy_data({"tag": "7.6.1_RC", "testcases": []}, "7.6.1_RC")
        self.assertFalse(os.path.exists(
            os.path.join(self.tmpdir, "triage_accuracy_data_7.6.1_RC.json")
        ))

    def test_home_load_without_a_tag_does_not_create_taskids_file(self):
        response = self.client.post(
            "/mcp/regression/triage-accuracy",
            headers=self.headers,
            json={"task_ids": ["6b0d3eda8e79ce18244a02d0"]},
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(os.path.exists(
            os.path.join(self.tmpdir, "triage_accuracy_data_taskids.json")
        ))

    def test_saved_tag_cache_uses_the_tag_filename(self):
        self.tf.save_triage_accuracy_data(
            {"tag": "77_RSS_11Nov", "testcases": []},
            "77_RSS_11Nov",
        )
        self.assertTrue(os.path.exists(
            os.path.join(self.tmpdir, "triage_accuracy_data_77_RSS_11Nov.json")
        ))
        self.assertFalse(os.path.exists(
            os.path.join(self.tmpdir, "triage_accuracy_data_taskids.json")
        ))
