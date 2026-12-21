"""JITA log directory uses the View Log redirect host, not a fixed filer."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from test_flask import (  # noqa: E402
    JITA_LOG_FILER_BASE,
    build_jita_logs_directory,
)


VIEW_LOG = (
    "https://jita.eng.nutanix.com/api/v2/log?log_type=test_log"
    "&url=/logs/6b1277878e79ce3fb6abc4f5/6b1277878e79ce3fb6abc4fc"
    "&lab=phx1&infra=central_regression_reno"
)
TESTCASE = (
    "cdp.stargate.tilting.test_merged_vblocks.MergedVblockTests"
    ".test_io_integrity___snapshot_mixed_with_ei"
)
RAW_PATH = "/logs/6b1277878e79ce3fb6abc4f5/6b1277878e79ce3fb6abc4fc"
CASE_PATH = (
    "cdp/stargate/tilting/test_merged_vblocks/MergedVblockTests"
    "/test_io_integrity___snapshot_mixed_with_ei/"
)
RESOLVED = "http://10.163.48.1" + RAW_PATH + "/" + CASE_PATH


class _Resp(object):
    def __init__(self, location="", text="", status_code=302):
        self.headers = {"Location": location} if location else {}
        self.text = text
        self.status_code = status_code


class TestJitaLogFilerHost(unittest.TestCase):
    def test_redirect_location_replaces_hardcoded_filer(self):
        calls = []

        def getter(url):
            calls.append(url)
            return _Resp(
                location="http://10.163.48.1" + RAW_PATH + "/",
            )

        directory = build_jita_logs_directory(VIEW_LOG, TESTCASE, filer_getter=getter)
        self.assertEqual(directory, RESOLVED)
        self.assertEqual(calls, [VIEW_LOG])
        self.assertNotIn("10.40.234.216", directory)

    def test_html_body_filer_ip_is_used_when_there_is_no_location(self):
        def getter(url):
            return _Resp(
                text="<html><a href='http://10.163.48.1" + RAW_PATH + "/'>logs</a></html>",
                status_code=200,
            )

        directory = build_jita_logs_directory(VIEW_LOG, TESTCASE, filer_getter=getter)
        self.assertEqual(directory, RESOLVED)

    def test_failed_lookup_keeps_the_fallback_filer(self):
        def getter(url):
            raise RuntimeError("jita down")

        directory = build_jita_logs_directory(VIEW_LOG, TESTCASE, filer_getter=getter)
        self.assertTrue(directory.startswith(JITA_LOG_FILER_BASE + RAW_PATH + "/"))
        self.assertTrue(directory.endswith(CASE_PATH))

    def test_direct_filer_url_is_not_rewritten_and_does_not_call_jita(self):
        calls = []

        def getter(url):
            calls.append(url)
            raise AssertionError("JITA should not be called")

        direct = "http://10.163.48.1" + RAW_PATH + "/" + CASE_PATH
        directory = build_jita_logs_directory(direct, TESTCASE, filer_getter=getter)
        self.assertEqual(directory, direct if direct.endswith("/") else direct + "/")
        self.assertEqual(directory, RESOLVED)
        self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
