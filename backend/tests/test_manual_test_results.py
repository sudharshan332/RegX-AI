"""Manual TCMS test-result updates: role gate, payload, and success body."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from auth import create_jwt  # noqa: E402


class _Resp:
    def __init__(self, status, body):
        self.status_code = status
        self._body = body
        self.content = json.dumps(body).encode()
        self.text = json.dumps(body)

    def json(self):
        return self._body


class TestManualTestResults(unittest.TestCase):
    def setUp(self):
        import test_flask as tf

        self.tf = tf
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
        self.branch_owner = self._headers("branch.user")
        self.admin = self._headers("admin.user")

    def tearDown(self):
        if self._prev is None:
            os.environ.pop("REGX_ACCESS_CONTROL_FILE", None)
        else:
            os.environ["REGX_ACCESS_CONTROL_FILE"] = self._prev
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _headers(self, username):
        token = create_jwt(username, username, "", "CDP_FT")
        return {"Authorization": "Bearer %s" % token, "Content-Type": "application/json"}

    def test_team_member_and_branch_owner_cannot_post(self):
        body = {
            "names": ["cdp.example.test"],
            "runner": "member.user",
            "commit_id": "abc123",
            "status": "succeeded",
        }
        for headers in (self.member, self.branch_owner):
            resp = self.client.post(
                "/mcp/regression/testcase-mgmt/manual-results",
                json=body,
                headers=headers,
            )
            self.assertEqual(resp.status_code, 403, resp.get_json())

    def test_admin_passes_the_role_gate(self):
        resp = self.client.post(
            "/mcp/regression/testcase-mgmt/manual-results",
            json={"names": ["cdp.example.test"]},
            headers=self.admin,
        )
        self.assertEqual(resp.status_code, 400, resp.get_json())
        self.assertIn("runner is required", resp.get_json().get("error", ""))

    def test_failed_status_includes_tickets_and_succeeded_does_not(self):
        common = dict(
            runner="sudharshan.musali",
            commit_id="9b29d3eecea0a35dcfd2f7cc23cc7126bb0a371f",
            test_case={"name": "cdp.example.test", "service": "NutestPy3Tests"},
            service="PC",
            repo_branch="ganges-7.7-stable-pc",
            package_type="tar",
            now_ms=1797409160961,
        )
        failed = self.tf._build_manual_test_result_payload(
            gbn="1792674103",
            status="failed",
            tickets=["ENG-1", "ENG-2"],
            note="Ops issue",
            **common,
        )
        self.assertEqual(failed["test_set"], "manual")
        self.assertEqual(failed["triage"]["tickets"], ["ENG-1", "ENG-2"])
        self.assertEqual(failed["additional_data"]["gbn"], "1792674103")
        self.assertEqual(failed["additional_data"]["custom_data"]["operation_success_percentage"], 0)
        self.assertEqual(failed["triage"]["notes"][0]["note"], "Ops issue")
        self.assertEqual(failed["triage"]["notes"][0]["date"], 1797409160961)
        self.assertEqual(failed["start_time"], {"$date": 1797409160961})

        succeeded = self.tf._build_manual_test_result_payload(
            gbn="",
            status="succeeded",
            tickets=["ENG-9"],
            note="",
            **common,
        )
        self.assertEqual(succeeded["triage"]["tickets"], [])
        self.assertEqual(succeeded["triage"]["notes"], [])
        self.assertNotIn("gbn", succeeded["additional_data"])
        self.assertEqual(succeeded["additional_data"]["custom_data"]["successful_operations"], 1)
        self.assertEqual(succeeded["service"], "PC")
        self.assertEqual(succeeded["repo_branch"], "ganges-7.7-stable-pc")
        self.assertEqual(succeeded["package_type"], "tar")

    def test_success_body_and_failed_row_still_posts_the_next_name(self):
        cache = {
            "testcases": [
                {
                    "name": "pc.test",
                    "target": "PC-ganges-7.7-stable-pc-tar",
                    "target_service": "PC",
                },
                {
                    "name": "missing.test",
                    "target": "AOS-ganges-7.7-stable-tar",
                    "target_service": "AOS",
                },
                {
                    "name": "aos.test",
                    "target": "AOS-ganges-7.7-stable-tar",
                    "target_service": "AOS",
                },
            ]
        }
        # Drop missing.test from the cache the loader returns.
        loaded = {
            "testcases": [cache["testcases"][0], cache["testcases"][2]],
        }
        posted = []

        def fake_get(url, **kwargs):
            return _Resp(200, {
                "data": [{
                    "_id": {"$oid": "aaaaaaaaaaaaaaaaaaaaaaaa"},
                    "test_case": {
                        "_id": {"$oid": "bbbbbbbbbbbbbbbbbbbbbbbb"},
                        "name": "from-tcms",
                        "service": "NutestPy3Tests",
                        "repo_branch": "ganges-7.7-stable",
                        "package_type": "tar",
                    },
                }],
            })

        def fake_post(url, **kwargs):
            posted.append(kwargs.get("json") or {})
            if len(posted) == 1:
                return _Resp(200, {"success": False, "message": "rejected", "data": []})
            return _Resp(201, {
                "message": "Successfully created an entry for TestResult",
                "success": True,
                "data": [{
                    "_id": {"$oid": "6b224989d2f9897d60f1e7ac"},
                    "service": "AOS",
                    "repo_branch": "ganges-7.7-stable",
                    "package_type": "tar",
                    "target": "AOS-ganges-7.7-stable-tar",
                    "source": "NutestPy3Tests-ganges-7.7-stable-tar",
                }],
            })

        with patch.object(self.tf, "_load_tc_data", return_value=loaded), \
                patch.object(self.tf.requests, "get", side_effect=fake_get), \
                patch.object(self.tf.requests, "post", side_effect=fake_post):
            results = self.tf._apply_manual_test_results(
                "7.7", "CDP",
                ["pc.test", "missing.test", "aos.test"],
                "sudharshan.musali",
                "9b29d3eecea0a35dcfd2f7cc23cc7126bb0a371f",
                "",
                "failed",
                ["ENG-1"],
                "",
            )

        self.assertEqual(len(posted), 2)
        self.assertEqual(posted[0]["service"], "PC")
        self.assertEqual(posted[0]["repo_branch"], "ganges-7.7-stable-pc")
        self.assertEqual(posted[0]["package_type"], "tar")
        self.assertEqual(posted[0]["triage"]["tickets"], ["ENG-1"])
        self.assertEqual(posted[1]["service"], "AOS")
        self.assertEqual(posted[1]["repo_branch"], "ganges-7.7-stable")
        self.assertEqual(posted[1]["package_type"], "tar")
        self.assertFalse(results[0]["success"])
        self.assertEqual(results[0]["message"], "rejected")
        self.assertFalse(results[1]["success"])
        self.assertIn("branch cache", results[1]["message"])
        self.assertTrue(results[2]["success"])
        self.assertEqual(results[2]["message"], "Successfully created an entry for TestResult")
        self.assertEqual(results[2]["tcms_id"], "6b224989d2f9897d60f1e7ac")
        self.assertEqual(results[2]["target"], "AOS-ganges-7.7-stable-tar")
        self.assertEqual(results[2]["source"], "NutestPy3Tests-ganges-7.7-stable-tar")

    def test_empty_data_is_not_a_successful_update(self):
        outcome = self.tf._interpret_manual_result_response(_Resp(200, {
            "message": "Successfully created an entry for TestResult",
            "success": True,
            "data": [],
        }))
        self.assertFalse(outcome["success"])
        self.assertEqual(outcome["tcms_id"], "")
