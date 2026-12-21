"""Owners, roles, LST compare buckets, and team onboard."""

import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import access_control
import regression_owners
import team_profile
from access_control import (
    ROLE_ADMIN,
    ROLE_BRANCH,
    ROLE_SUPER,
    ROLE_VIEW,
    assign_role,
    is_view_member_mutation,
    resolve_role,
)
from regression_owners import (
    OwnerStoreError,
    assign_owner,
    compare_name_sets,
    delete_owner_entries,
    import_csv_once,
    load_owner_mapping,
    parse_testcase_text,
    resolve_owner,
)
from team_profile import create_team, qi_context, scaffold_team_dir


class TestRoles(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.path = os.path.join(self.tmp, "access_control.json")
        os.environ["REGX_ACCESS_CONTROL_FILE"] = self.path
        with open(self.path, "w", encoding="utf-8") as handle:
            json.dump({
                "super_admins": ["sudharshan.musali", "sudharshan.musali@nutanix.com"],
                "teams": {
                    "CDP_FT": {"admins": ["swapnil.wankhede"], "branch_owners": [], "team_members": []},
                    "CDP_ST": {"admins": ["swapnil.wankhede"], "branch_owners": [], "team_members": []},
                },
            }, handle)

    def tearDown(self):
        os.environ.pop("REGX_ACCESS_CONTROL_FILE", None)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_super_admin_matches_username_or_email(self):
        self.assertEqual(resolve_role("sudharshan.musali", "", "CDP_FT"), ROLE_SUPER)
        self.assertEqual(resolve_role("someone", "sudharshan.musali@nutanix.com", "CDP_ST"), ROLE_SUPER)
        self.assertEqual(resolve_role("swapnil.wankhede", "", "CDP_FT"), ROLE_ADMIN)
        self.assertEqual(resolve_role("new.user", "", "CDP_FT"), ROLE_VIEW)

    def test_admin_can_assign_branch_owner_but_not_admin_or_onboard_role(self):
        assign_role("swapnil.wankhede", "", "CDP_FT", "branch.owner", ROLE_BRANCH, "CDP_FT")
        self.assertEqual(resolve_role("branch.owner", "", "CDP_FT"), ROLE_BRANCH)
        with self.assertRaises(access_control.AccessError):
            assign_role("swapnil.wankhede", "", "CDP_FT", "other.admin", ROLE_ADMIN, "CDP_FT")
        assign_role("sudharshan.musali", "", "CDP_FT", "team.admin", ROLE_ADMIN, "CDP_ST")
        self.assertEqual(resolve_role("team.admin", "", "CDP_ST"), ROLE_ADMIN)

    def test_view_member_mutation_gate(self):
        self.assertTrue(is_view_member_mutation("/mcp/regression/config/tags", "POST"))
        self.assertTrue(is_view_member_mutation("/mcp/regression/handover-record", "POST"))
        self.assertTrue(is_view_member_mutation("/mcp/regression/configuration/onboard", "POST"))
        self.assertFalse(is_view_member_mutation("/mcp/regression/configuration/owners/compare", "POST"))
        self.assertFalse(is_view_member_mutation("/mcp/regression/handover-records", "POST"))
        self.assertFalse(is_view_member_mutation("/mcp/regression/user-keys", "PUT"))
        self.assertTrue(is_view_member_mutation("/mcp/regression/run-plan/abc", "DELETE"))


class TestOwners(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.environ["REGX_DATA_ROOT"] = self.tmp
        os.makedirs(os.path.join(self.tmp, "CPDB"), exist_ok=True)
        csv_path = os.path.join(self.tmp, "CPDB", "regression_owners.csv")
        with open(csv_path, "w", encoding="utf-8") as handle:
            handle.write("name,Regression_Owner\n")
            handle.write("acropolis.tests.foo~~~disk,Ann Owner\n")
            handle.write("acropolis.tests.bar,Ann Owner\n")
        other = os.path.join(self.tmp, "CDP_FT")
        os.makedirs(other, exist_ok=True)
        with open(os.path.join(other, "regression_owners.csv"), "w", encoding="utf-8") as handle:
            handle.write("name,Regression_Owner\nsecret.test,Other Team\n")

    def tearDown(self):
        os.environ.pop("REGX_DATA_ROOT", None)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_one_time_csv_import_and_resolve(self):
        mapping = import_csv_once("CPDB")
        self.assertEqual(mapping["acropolis.tests.foo~~~disk"], "Ann Owner")
        load_owner_mapping("CPDB")
        self.assertEqual(resolve_owner("acropolis.tests.foo~~~disk"), "Ann Owner")
        self.assertEqual(resolve_owner("acropolis.tests.foo"), "Ann Owner")
        self.assertNotEqual(resolve_owner("secret.test"), "Other Team")
        with self.assertRaises(OwnerStoreError):
            import_csv_once("CPDB")

    def test_manual_paste_moves_owner(self):
        import_csv_once("CPDB")
        parsed = parse_testcase_text("a, b\nc d; e")
        self.assertEqual(parsed, ["a", "b", "c", "d", "e"])
        result = assign_owner("CPDB", "New Owner", "a, b\nc d; e")
        self.assertEqual(result["parsed_count"], 5)
        load_owner_mapping("CPDB")
        self.assertEqual(resolve_owner("a"), "New Owner")
        moved = assign_owner("CPDB", "Next Owner", "a b")
        self.assertEqual(moved["moved"], 2)
        load_owner_mapping("CPDB")
        self.assertEqual(resolve_owner("a"), "Next Owner")
        self.assertEqual(resolve_owner("c"), "New Owner")

    def test_compare_buckets(self):
        import_csv_once("CPDB")
        load_owner_mapping("CPDB")
        summary = compare_name_sets(
            ["acropolis.tests.foo~~~disk", "only.owner"],
            ["acropolis.tests.foo", "only.lst"],
        )
        self.assertEqual(summary["counts"]["matched"], 1)
        matched = summary["matched"][0]
        self.assertEqual(matched["testcase"], "acropolis.tests.foo")
        self.assertEqual(matched["stored_name"], "acropolis.tests.foo~~~disk")
        self.assertEqual(matched["owner"], "Ann Owner")
        self.assertEqual(summary["in_lst_no_owner"], ["only.lst"])
        self.assertIn("only.owner", summary["in_owner_list_not_in_lst"])

    def test_bulk_delete_removes_only_selected_names(self):
        import_csv_once("CPDB")
        result = delete_owner_entries("CPDB", [
            {"owner": "Ann Owner", "testcase": "acropolis.tests.foo~~~disk"},
            {"owner": "", "testcase": "acropolis.tests.bar"},
        ])
        self.assertEqual(result["removed"], 1)
        load_owner_mapping("CPDB")
        self.assertEqual(resolve_owner("acropolis.tests.foo"), "Unknown user")
        self.assertEqual(resolve_owner("acropolis.tests.bar"), "Ann Owner")
        with self.assertRaises(OwnerStoreError):
            delete_owner_entries("CPDB", [])


class TestOnboard(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.teams = os.path.join(self.tmp, "teams.json")
        self.data = os.path.join(self.tmp, "data")
        self.access = os.path.join(self.tmp, "access.json")
        os.makedirs(self.data, exist_ok=True)
        with open(self.teams, "w", encoding="utf-8") as handle:
            json.dump({"teams": [], "default_team": None}, handle)
        os.environ["REGX_TEAMS_FILE"] = self.teams
        os.environ["REGX_DATA_ROOT"] = self.data
        os.environ["REGX_ACCESS_CONTROL_FILE"] = self.access
        with open(self.access, "w", encoding="utf-8") as handle:
            json.dump({"super_admins": ["sudharshan.musali"], "teams": {}}, handle)

    def tearDown(self):
        for key in ("REGX_TEAMS_FILE", "REGX_DATA_ROOT", "REGX_ACCESS_CONTROL_FILE"):
            os.environ.pop(key, None)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_cpdb_directory_and_qi_filter(self):
        profile = create_team({
            "id": "CPDB",
            "name": "CPDB",
            "milestone": "7.7",
            "tcms_team": "CPDB",
            "test_set_prefix": "test_sets/milestones/7.7/CPDB/",
            "type": "All",
            "category": "FunctionalTest",
            "time": "overall",
            "sourcegraph_rev": "ganges-7.7-stable",
            "lst_root": "test_sets/milestones/7.7/CPDB",
        })
        self.assertTrue(os.path.isdir(os.path.join(self.data, "CPDB")))
        self.assertTrue(os.path.isfile(os.path.join(self.data, "CPDB", "CPDB_Regression_Owner.json")))
        self.assertFalse(os.path.isdir(os.path.join(self.data, "CDP_FT")))
        qi = qi_context(profile, "7.7", "all")
        self.assertEqual(qi["team_value"], "7.7/CPDB")
        self.assertEqual(qi["test_set_prefix"], "test_sets/milestones/7.7/CPDB/")
        self.assertEqual(qi["feat_type"], "all")
        self.assertEqual(qi["category"], "FunctionalTest")
        self.assertIn("7.7%2FCPDB", profile["tcms_url"])
        scaffold_team_dir("CPDB")
        self.assertTrue(os.path.isfile(os.path.join(self.data, "CPDB", "regression_config.json")))


if __name__ == "__main__":
    unittest.main()
