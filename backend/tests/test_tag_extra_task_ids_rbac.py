"""JITA tag task-ID writes are limited to Branch owner and above."""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from auth import create_jwt  # noqa: E402


class TestTagExtraTaskIdsRole(unittest.TestCase):
    def setUp(self):
        import test_flask as tf

        self.client = tf.app.test_client()
        self.tmp = tempfile.mkdtemp()
        self.path = os.path.join(self.tmp, "access_control.json")
        self._prev = os.environ.get("REGX_ACCESS_CONTROL_FILE")
        os.environ["REGX_ACCESS_CONTROL_FILE"] = self.path
        with open(self.path, "w", encoding="utf-8") as handle:
            json.dump({
                "super_admins": ["super.user"],
                "teams": {
                    "CDP_FT": {
                        "admins": ["admin.user"],
                        "branch_owners": ["branch.user"],
                        "team_members": ["member.user"],
                    },
                },
            }, handle)
        self.member = self._headers("member.user")
        self.branch = self._headers("branch.user")
        self.view = self._headers("view.user")

    def tearDown(self):
        if self._prev is None:
            os.environ.pop("REGX_ACCESS_CONTROL_FILE", None)
        else:
            os.environ["REGX_ACCESS_CONTROL_FILE"] = self._prev
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _headers(self, username):
        token = create_jwt(username, username, "", "CDP_FT")
        return {"Authorization": "Bearer %s" % token, "Content-Type": "application/json"}

    def test_team_member_and_view_member_cannot_change_task_ids(self):
        body = {"tag": "cdp_master_full_reg", "task_ids": ["not-a-task-id"]}
        for headers in (self.member, self.view):
            resp = self.client.post(
                "/mcp/regression/config/tag-extra-task-ids",
                json=body,
                headers=headers,
            )
            self.assertEqual(resp.status_code, 403, resp.get_json())

    def test_branch_owner_passes_the_role_gate(self):
        resp = self.client.post(
            "/mcp/regression/config/tag-extra-task-ids",
            json={"tag": "cdp_master_full_reg", "task_ids": ["not-a-task-id"]},
            headers=self.branch,
        )
        self.assertEqual(resp.status_code, 400, resp.get_json())
        self.assertIn("24-char", resp.get_json().get("error", ""))

    def test_get_stays_open_below_branch_owner(self):
        resp = self.client.get(
            "/mcp/regression/config/tag-extra-task-ids",
            headers=self.member,
        )
        self.assertEqual(resp.status_code, 400, resp.get_json())
        self.assertEqual(resp.get_json().get("error"), "tag is required")
