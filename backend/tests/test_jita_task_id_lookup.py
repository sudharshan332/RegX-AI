"""Unit tests for Testcase Management Jita task id / manual runner labels."""

import json
import os
import unittest
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse


def _load_helpers():
    path = os.path.join(os.path.dirname(__file__), "..", "test_flask.py")
    with open(path, encoding="utf-8") as fh:
        src = fh.read()
    start = src.index("def _extract_mongo_oid(")
    end = src.index("def _parse_tcms_target(")
    oid_chunk = src[start:end]
    start = src.index("_TCMS_RESULT_EXCLUDED_STATUSES = (")
    end = src.index("def _apply_latest_result(")
    chunk = src[start:end]
    ns = {
        "re": __import__("re"),
        "json": json,
        "urllib": __import__("urllib"),
        "requests": SimpleNamespace(get=None),
    }

    def _tcms_auth():
        return ("u", "p")

    ns["_tcms_auth"] = _tcms_auth
    exec(oid_chunk, ns)  # noqa: S102
    exec(chunk, ns)  # noqa: S102
    return ns


OID = "6acdec052bc0c49f136acc67"


class TestJitaTaskIdFromResult(unittest.TestCase):
    def test_jita_runner_uses_additional_data_oid(self):
        fn = _load_helpers()["_jita_task_id_from_result"]
        row = {
            "status": "succeeded",
            "runner": "jita",
            "additional_data": {"jita_task_id": {"$oid": OID}},
        }
        self.assertEqual(fn(row), OID)

    def test_engineer_runner_is_manual_label(self):
        fn = _load_helpers()["_jita_task_id_from_result"]
        row = {
            "status": "succeeded",
            "runner": "sudharshan.musali",
            "additional_data": {},
        }
        self.assertEqual(fn(row), "manual_update_by_sudharshan.musali")

    def test_engineer_email_uses_local_part(self):
        fn = _load_helpers()["_jita_task_id_from_result"]
        self.assertEqual(
            fn({"runner": "sudharshan.musali@nutanix.com"}),
            "manual_update_by_sudharshan.musali",
        )

    def test_missing_runner_still_reads_oid(self):
        fn = _load_helpers()["_jita_task_id_from_result"]
        row = {"additional_data": {"jita_task_id": {"$oid": OID}}}
        self.assertEqual(fn(row), OID)

    def test_always_uses_first_history_row(self):
        ns = _load_helpers()
        pick = ns["_pick_result_row"]
        label = ns["_jita_task_id_from_result"]
        rows = [
            {
                "status": "succeeded",
                "runner": "sudharshan.musali",
                "additional_data": {},
            },
            {
                "status": "failed",
                "runner": "jita",
                "additional_data": {"jita_task_id": {"$oid": OID}},
            },
        ]
        chosen = pick(rows)
        self.assertEqual(chosen["runner"], "sudharshan.musali")
        self.assertEqual(chosen["status"], "succeeded")
        self.assertEqual(label(chosen), "manual_update_by_sudharshan.musali")

    def test_latest_jita_without_id_does_not_use_older_oid(self):
        ns = _load_helpers()
        rows = [
            {"runner": "jita", "status": "succeeded", "additional_data": {}},
            {"runner": "jita", "additional_data": {"jita_task_id": {"$oid": OID}}},
        ]
        chosen = ns["_pick_result_row"](rows)
        self.assertEqual(ns["_jita_task_id_from_result"](chosen), "")


class TestLatestTestResultQuery(unittest.TestCase):
    def test_primary_query_includes_succeeded_and_service(self):
        ns = _load_helpers()
        captured = {}

        class Resp:
            status_code = 200

            def json(self):
                return {"data": [{
                    "runner": "jita",
                    "status": "succeeded",
                    "additional_data": {"jita_task_id": {"$oid": OID}},
                }]}

        def fake_get(url, auth=None, verify=None, timeout=None):
            captured["url"] = url
            return Resp()

        ns["requests"].get = fake_get
        row = ns["_latest_test_result"](
            "cdp.gflag_whitelist.test_gflag_whitelisting.GflagWhitelistingTest.test_whitelisting_gflags",
            "ganges-7.6-stable",
        )
        query = json.loads(parse_qs(urlparse(captured["url"]).query)["raw_query"][0])
        self.assertEqual(query["test_case.service"], "NutestPy3Tests")
        self.assertEqual(query["test_case.package_type"], "tar")
        self.assertEqual(query["test_case.repo_branch"], "ganges-7.6-stable")
        self.assertNotIn("succeeded", query["status"]["$nin"])
        self.assertIn("pending", query["status"]["$nin"])
        self.assertIn("sort=-start_time", captured["url"])
        self.assertEqual(ns["_jita_task_id_from_result"](row), OID)

    def test_falls_back_when_primary_is_empty(self):
        ns = _load_helpers()
        calls = []

        class Resp:
            def __init__(self, rows):
                self.status_code = 200
                self._rows = rows

            def json(self):
                return {"data": self._rows}

        def fake_get(url, auth=None, verify=None, timeout=None):
            calls.append(url)
            if len(calls) == 1:
                return Resp([])
            return Resp([{
                "runner": "jita",
                "status": "failed",
                "additional_data": {"jita_task_id": {"$oid": OID}},
            }])

        ns["requests"].get = fake_get
        row = ns["_latest_test_result"]("some.test", "ganges-7.6-stable")
        self.assertEqual(len(calls), 2)
        self.assertIn("sort=-end_time", calls[1])
        fallback = json.loads(parse_qs(urlparse(calls[1]).query)["raw_query"][0])
        self.assertEqual(fallback["test_case.framework"], "nutest-py3-tests")
        self.assertEqual(ns["_jita_task_id_from_result"](row), OID)

    def test_api_list_uses_history_1_when_engineer_triggered(self):
        ns = _load_helpers()

        class Resp:
            status_code = 200

            def json(self):
                return {"data": [
                    {
                        "status": "succeeded",
                        "runner": "sudharshan.musali",
                        "additional_data": {},
                    },
                    {
                        "status": "failed",
                        "runner": "jita",
                        "additional_data": {"jita_task_id": {"$oid": OID}},
                    },
                ]}

        ns["requests"].get = lambda *a, **k: Resp()
        row = ns["_latest_test_result"](
            "cdp.curator.goldsuite.test_curator_gold_suite.CuratorGoldSuiteTest.test_gold___node_disk_rebuild_eta_ei",
            "ganges-7.6-stable",
        )
        self.assertEqual(row["runner"], "sudharshan.musali")
        self.assertEqual(row["status"], "succeeded")
        self.assertEqual(ns["_jita_task_id_from_result"](row), "manual_update_by_sudharshan.musali")


if __name__ == "__main__":
    unittest.main()
