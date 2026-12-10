"""Color rules for the read-only release dashboard."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import release_dashboard as rd  # noqa: E402


def _row(name, paths, status="", issue_type="", tickets=None):
    last_result = []
    if status or issue_type or tickets:
        last_result = [{
            "pass_name": "overall",
            "run": {
                "status": status,
                "issue_type": issue_type,
                "tickets": tickets or [],
            },
        }]
    return {
        "name": name,
        "test_case": {
            "name": name,
            "test_sets": paths,
            "owners": ["owner@nutanix.com"],
        },
        "last_result": last_result,
    }


FEAT = "test_sets/milestones/7.7/CDP/FunctionalTest/FEATS/Kronos-FEAT-1/suite.lst"
REG = "test_sets/milestones/7.7/CDP/FunctionalTest/REGRESSION/official.lst"
TRANSIT = "test_sets/intransit/CDP/FunctionalTest/FEATS/Kronos-FEAT-1/suite.lst"
OTHER_RELEASE = "test_sets/milestones/7.6/CDP/REGRESSION/official.lst"


class ReleaseDashboardColorTests(unittest.TestCase):
    def test_black_when_nothing_is_in_regression(self):
        data = rd.build_dashboard([
            _row("cdp.a.Test.t1", [FEAT]),
            _row("cdp.a.Test.t2", [FEAT, TRANSIT, OTHER_RELEASE]),
        ], "7.7")
        feat = data["feats"][0]
        self.assertEqual(feat["name"], "Kronos-FEAT-1")
        self.assertEqual(feat["color"], "black")
        self.assertEqual(feat["handed_over"], 0)
        self.assertEqual(feat["total"], 2)

    def test_regression_owned_official_lst_counts_as_handover(self):
        data = rd.build_dashboard([
            _row(
                "cdp.stargate.encryption.aes_xts.test_aes_xts_encryption_upgrade."
                "TestAesXtsEncryptionUpgrade.test_enable_sw_dare_then_upgrade___janus",
                [FEAT],
                status="Succeeded",
            ),
        ], "7.7")
        self.assertEqual(data["feats"][0]["handed_over"], 0)
        owned = (
            "test_sets/milestones/7.7/CDP/FunctionalTest/REGRESSION/onprem/"
            "Regression_team_owned_lst"
        )
        lst = owned + "/regression.cdp_nutest_official_data_intransit_encryption.lst"
        text = (
            '"cdp.stargate.encryption.aes_xts.test_aes_xts_encryption_upgrade.'
            'TestAesXtsEncryptionUpgrade.test_enable_sw_dare_then_upgrade___janus",\n'
        )

        tree = {
            "test_sets/milestones/7.7": [("CDP", True)],
            "test_sets/milestones/7.7/CDP": [("FunctionalTest", True)],
            "test_sets/milestones/7.7/CDP/FunctionalTest": [("FEATS", True), ("REGRESSION", True)],
            "test_sets/milestones/7.7/CDP/FunctionalTest/REGRESSION": [("onprem", True)],
            "test_sets/milestones/7.7/CDP/FunctionalTest/REGRESSION/onprem": [("Regression_team_owned_lst", True)],
            owned: [("regression.cdp_nutest_official_data_intransit_encryption.lst", False)],
        }

        def list_entries(folder, branch, token):
            self.assertEqual(branch, "ganges-7.7-stable")
            return [
                {"name": name, "path": folder + "/" + name, "isDirectory": is_dir}
                for name, is_dir in tree.get(folder, [])
            ]

        def read_file(path, branch, token, limit=8000):
            self.assertEqual(path, lst)
            return text

        rd.attach_regression_lst_handover(
            data, list_entries=list_entries, read_file=read_file, token="tok",
        )
        feat = data["feats"][0]
        self.assertEqual(feat["handed_over"], 1)
        self.assertTrue(feat["tests"][0]["in_regression"])
        self.assertEqual(feat["color"], "green")

    def test_owned_lst_scan_keeps_only_cdp_nutest_official_files(self):
        root = "test_sets/milestones/7.6/CDP"
        reg = root + "/REGRESSION"

        def list_entries(folder, branch, token):
            if folder == "test_sets/milestones/7.6":
                return [{"name": "CDP", "path": root, "isDirectory": True}]
            if folder == root:
                return [
                    {"name": "FEATS", "path": root + "/FEATS", "isDirectory": True},
                    {"name": "REGRESSION", "path": reg, "isDirectory": True},
                ]
            if folder == reg:
                return [
                    {"name": "draft.lst", "path": reg + "/draft.lst", "isDirectory": False},
                    {"name": "regression.official.lst", "path": reg + "/regression.official.lst", "isDirectory": False},
                    {
                        "name": "regression.cdp_nutest_official_core.lst",
                        "path": reg + "/regression.cdp_nutest_official_core.lst",
                        "isDirectory": False,
                    },
                    {
                        "name": "Regression_cdp_nutest_official_extra.lst",
                        "path": reg + "/Regression_cdp_nutest_official_extra.lst",
                        "isDirectory": False,
                    },
                ]
            return []

        paths = rd.regression_owned_lst_paths(root, "ganges-7.6-stable", "tok", list_entries, milestone="7.6")
        self.assertEqual(paths, [
            reg + "/regression.cdp_nutest_official_core.lst",
            reg + "/Regression_cdp_nutest_official_extra.lst",
        ])

    def test_each_release_finds_official_lst_in_its_own_layout(self):
        layouts = {
            "7.6": "test_sets/milestones/7.6/CDP/REGRESSION/regression.cdp_nutest_official_a.lst",
            "7.6.1": "test_sets/milestones/7.6.1/CDP/REGRESSION/regression.cdp_nutest_official_a.lst",
            "7.7": (
                "test_sets/milestones/7.7/CDP/FunctionalTest/REGRESSION/onprem/"
                "Regression_team_owned_lst/regression.cdp_nutest_official_a.lst"
            ),
            "master": (
                "test_sets/milestones/master/cdp/REGRESSION/onprem/"
                "Regression_team_owned_lst/Regression_cdp_nutest_official_a.lst"
            ),
            "7.5.2": (
                "test_sets/milestones/7.5.2/cdp/onprem/"
                "Regression_team_owned_lst/regression.cdp_nutest_official_a.lst"
            ),
        }

        def list_entries_for(target):
            parts = target.split("/")
            folders = {"/".join(parts[:i]): [] for i in range(1, len(parts))}

            def add(path, name, is_dir):
                folders.setdefault(path, []).append(
                    {"name": name, "path": path + "/" + name, "isDirectory": is_dir}
                )

            for i in range(1, len(parts) - 1):
                add("/".join(parts[:i]), parts[i], True)
            add("/".join(parts[:-1]), parts[-1], False)

            def list_entries(folder, branch, token):
                return folders.get(folder, [])

            return list_entries

        for milestone, path in layouts.items():
            branch = rd._handover_branch(milestone)
            root = "test_sets/milestones/%s/cdp" % milestone
            found = rd.regression_owned_lst_paths(
                root, branch, "tok", list_entries_for(path), milestone=milestone,
            )
            self.assertEqual(found, [path], milestone)
            if milestone == "7.6.1":
                self.assertEqual(branch, "ganges-7.6-stable")

    def test_761_uses_76_branch_and_761_folder_only(self):
        root = "test_sets/milestones/7.6.1/CDP"
        seen = []

        def list_entries(folder, branch, token):
            seen.append((folder, branch))
            if folder == "test_sets/milestones/7.6.1":
                return [{"name": "CDP", "path": root, "isDirectory": True}]
            if folder == root:
                return [
                    {"name": "FEATS", "path": root + "/FEATS", "isDirectory": True},
                    {"name": "REGRESSION", "path": root + "/REGRESSION", "isDirectory": True},
                ]
            if folder == root + "/REGRESSION":
                owned = folder + "/Regression_team_owned_lst"
                return [{"name": "Regression_team_owned_lst", "path": owned, "isDirectory": True}]
            if folder.endswith("Regression_team_owned_lst"):
                return [{
                    "name": "regression.official.lst",
                    "path": folder + "/regression.official.lst",
                    "isDirectory": False,
                }]
            return []

        data = rd.build_dashboard(
            [_row("cdp.a.Test.t1", [root + "/FEATS/FEAT-1/suite.lst"])],
            "7.6.1",
            root=root,
            branch="ganges-7.6-stable",
        )
        rd.attach_regression_lst_handover(
            data, list_entries=list_entries, read_file=lambda *a, **k: "", token="tok",
        )
        self.assertTrue(seen)
        self.assertTrue(all(branch == "ganges-7.6-stable" for _, branch in seen))
        self.assertTrue(all(folder.startswith("test_sets/milestones/7.6.1") for folder, _ in seen))
        self.assertFalse(any(folder.endswith("/FEATS") or "/FEATS/" in folder for folder, _ in seen))
        self.assertFalse(any("/milestones/7.6/" in folder for folder, _ in seen))

    def test_official_lst_search_stays_on_this_milestone(self):
        query = rd.official_lst_search_query(
            rd._REPO, "ganges-7.6-stable", "test_sets/milestones/7.6",
        )
        self.assertIn("rev:ganges-7.6-stable", query)
        self.assertIn("test_sets/milestones/7\\.6/", query)
        self.assertNotIn("7.6.1", query)

        def fake_graphql(query_text, variables, token):
            return {"search": {"results": {"results": [
                {"file": {"path": "test_sets/milestones/7.6/CDP/REGRESSION/regression.cdp_nutest_official_a.lst"}},
                {"file": {"path": "test_sets/milestones/7.6.1/CDP/REGRESSION/regression.cdp_nutest_official_a.lst"}},
                {"file": {"path": "test_sets/milestones/7.6/CDP/REGRESSION/draft.lst"}},
            ]}}}

        original = rd._graphql
        rd._graphql = fake_graphql
        try:
            paths = rd.search_official_regression_lsts(
                "test_sets/milestones/7.6/CDP", "ganges-7.6-stable", "tok", milestone="7.6",
            )
        finally:
            rd._graphql = original
        self.assertEqual(
            paths,
            ["test_sets/milestones/7.6/CDP/REGRESSION/regression.cdp_nutest_official_a.lst"],
        )

    def test_black_when_handover_is_partial(self):
        data = rd.build_dashboard([
            _row("cdp.a.Test.t1", [FEAT, REG], status="Succeeded"),
            _row("cdp.a.Test.t2", [FEAT]),
        ], "7.7")
        feat = data["feats"][0]
        self.assertEqual(feat["color"], "black")
        self.assertEqual(feat["handed_over"], 1)
        self.assertEqual(feat["total"], 2)

    def test_same_test_name_in_a_separate_regression_row_counts(self):
        data = rd.build_dashboard([
            _row("cdp.a.Test.t1", [FEAT]),
            _row("cdp.a.Test.t1", [REG], status="Succeeded"),
        ], "7.7")
        feat = data["feats"][0]
        self.assertEqual(feat["color"], "green")
        self.assertEqual(feat["total"], 1)
        self.assertEqual(feat["tests"][0]["status"], "Succeeded")

    def test_green_when_every_matched_test_passed(self):
        data = rd.build_dashboard([
            _row("cdp.a.Test.t1", [FEAT, REG], status="Succeeded"),
            _row("cdp.a.Test.t2", [FEAT, REG], status="Passed"),
        ], "7.7")
        self.assertEqual(data["feats"][0]["color"], "green")
        self.assertEqual(data["feats"][0]["pass_rate"], 100)

    def test_yellow_when_pass_rate_is_above_80(self):
        rows = [
            _row("cdp.a.Test.t%s" % i, [FEAT, REG], status="Succeeded")
            for i in range(9)
        ]
        rows.append(_row(
            "cdp.a.Test.fail",
            [FEAT, REG],
            status="Failed",
            issue_type="Product",
            tickets=["ENG-1"],
        ))
        feat = rd.build_dashboard(rows, "7.7")["feats"][0]
        self.assertEqual(feat["color"], "yellow")
        self.assertEqual(feat["pass_rate"], 90)
        failed = feat["tests"][0]
        self.assertEqual(failed["name"], "cdp.a.Test.fail")
        self.assertEqual(failed["issue_type"], "Product")
        self.assertEqual(failed["tickets"], ["ENG-1"])

    def test_red_when_pass_rate_is_80_or_below(self):
        rows = [
            _row("cdp.a.Test.p%s" % i, [FEAT, REG], status="Succeeded")
            for i in range(8)
        ]
        rows.extend(
            _row("cdp.a.Test.f%s" % i, [FEAT, REG], status="Failed")
            for i in range(2)
        )
        feat = rd.build_dashboard(rows, "7.7")["feats"][0]
        self.assertEqual(feat["color"], "red")
        self.assertEqual(feat["pass_rate"], 80)

    def test_lst_owner_comes_from_the_feat_file_header(self):
        data = rd.build_dashboard([
            _row("cdp.a.Test.t1", [FEAT, REG]),
        ], "7.7")
        feat = data["feats"][0]
        self.assertEqual(feat["lst_files"], [FEAT])
        self.assertEqual(feat["lst_owner"], "")
        folder = "test_sets/milestones/7.7/CDP/FunctionalTest/FEATS/Kronos-FEAT-1"

        def list_lsts(folder_path, branch, token):
            self.assertEqual(folder_path, folder)
            self.assertEqual(branch, "ganges-7.7-stable")
            return [folder + "/suite.lst"]

        def read_file(path, branch, token):
            self.assertEqual(path, folder + "/suite.lst")
            self.assertEqual(branch, "ganges-7.7-stable")
            return "summary: Kronos-FEAT-1\nassignee: Ada Lovelace\ntestcases: [\ncdp.a.Test.t1\n]\n"

        rd.attach_lst_owners(data, read_file=read_file, list_lsts=list_lsts, token="test-token")
        self.assertEqual(feat["lst_owner"], "Ada Lovelace")

    def test_html_shell_is_not_treated_as_an_lst(self):
        self.assertFalse(rd._looks_like_lst("<!doctype html><html></html>"))
        self.assertTrue(rd._looks_like_lst("summary: FEAT\nassignee: a@nutanix.com\n"))

    def test_lst_owner_is_the_assignee_line(self):
        text = "summary: FEAT-13874\nassignee: siddhant.hazari@nutanix.com\ntestcases: [\ncdp.a.Test.t1\n]\n"
        self.assertEqual(rd.lst_owner_from_text(text), "siddhant.hazari@nutanix.com")
        self.assertEqual(rd.lst_owner_from_text('summary: x\nassignee: "Zhijun Zhao"\n'), "Zhijun Zhao")
        self.assertEqual(rd.lst_owner_from_text("summary: x\nAda Lovelace\n"), "Ada Lovelace")
        self.assertEqual(rd.lst_owner_from_text("no assignee\ncdp.a.Test.t1\n"), "")

    def test_regression_folder_is_not_listed_as_a_feat(self):
        data = rd.build_dashboard([
            _row("cdp.a.Test.t1", [FEAT]),
            _row("cdp.a.Test.t2", [REG], status="Failed"),
        ], "7.7")
        self.assertEqual([feat["name"] for feat in data["feats"]], ["Kronos-FEAT-1"])
        self.assertEqual(data["root"], "test_sets/milestones/7.7/CDP/FunctionalTest")
        self.assertIn("ganges-7.7-stable", data["sourcegraph"])

    def test_nested_feat_folders_are_separate_rows(self):
        data = rd.build_dashboard([
            _row("cdp.a.Test.a", [
                "test_sets/milestones/7.7/CDP/FunctionalTest/FEATS/FEAT-19686/FEAT-17396/a.lst",
            ]),
            _row("cdp.a.Test.b", [
                "test_sets/milestones/7.7/CDP/FunctionalTest/FEATS/FEAT-19686/FEAT-18094/b.lst",
            ]),
            _row("cdp.a.Test.c", [
                "test_sets/milestones/7.7/CDP/FunctionalTest/FEATS/FEAT-19506/c.lst",
            ]),
            _row("cdp.a.Test.reg", [REG], status="Failed"),
        ], "7.7")
        self.assertEqual(
            [feat["name"] for feat in data["feats"]],
            ["FEAT-19506", "FEAT-19686/FEAT-17396", "FEAT-19686/FEAT-18094"],
        )

    def test_7_6_groups_each_feat_under_feats(self):
        data = rd.build_dashboard([
            _row("cdp.a.Test.t1", [
                "test_sets/milestones/7.6/CDP/FEATS/Janus-FEAT-1/suite.lst",
                "test_sets/milestones/7.6/CDP/REGRESSION/official.lst",
            ], status="Succeeded"),
        ], "7.6")
        self.assertEqual(data["feats"][0]["name"], "Janus-FEAT-1")
        self.assertEqual(data["feats"][0]["color"], "green")
        self.assertEqual(data["root"], "test_sets/milestones/7.6/CDP")
        self.assertIn("ganges-7.6-stable", data["sourcegraph"])

    def test_overall_success_is_ignored_when_this_branch_did_not_run(self):
        row = _row("cdp.a.Test.t1", [FEAT, REG])
        row["last_result"] = [
            {"pass_name": "overall", "run": {"status": "Succeeded"}},
            {"pass_name": "RC1", "run": {"status": ""}},
            {"pass_name": "RC2", "run": {"status": ""}},
            {"pass_name": "RC3", "run": {"status": ""}},
        ]
        data = rd.build_dashboard([row], "7.7")
        feat = data["feats"][0]
        self.assertEqual(feat["tests"][0]["status"], "Not run")
        self.assertEqual(feat["color"], "not_run")

    def test_latest_branch_pass_wins_over_overall(self):
        row = _row("cdp.a.Test.t1", [FEAT, REG])
        row["last_result"] = [
            {"pass_name": "overall", "run": {"status": "Succeeded"}},
            {"pass_name": "RC1", "run": {"status": "Succeeded"}},
            {"pass_name": "RC3", "run": {"status": "Failed"}},
        ]
        data = rd.build_dashboard([row], "7.7")
        self.assertEqual(data["feats"][0]["tests"][0]["status"], "Failed")
        self.assertEqual(data["feats"][0]["color"], "red")

    def test_newer_branch_pass_wins_even_when_its_number_is_lower(self):
        row = _row("cdp.a.Test.t1", [FEAT, REG])
        row["last_result"] = [
            {"pass_name": "overall", "run": {"status": "Succeeded", "end_time": {"$date": 300}}},
            {"pass_name": "RC3", "run": {"status": "Succeeded", "end_time": {"$date": 100}}},
            {"pass_name": "RC1", "run": {"status": "Failed", "end_time": {"$date": 200}}},
        ]
        data = rd.build_dashboard([row], "7.7")
        self.assertEqual(data["feats"][0]["tests"][0]["status"], "Failed")

    def test_result_from_another_product_branch_is_not_run(self):
        row = _row("cdp.a.Test.t1", [FEAT, REG], status="Succeeded")
        row["target_branch"] = "ncc-6.1.0-release"
        data = rd.build_dashboard([row], "7.7")
        self.assertEqual(data["feats"][0]["tests"][0]["status"], "Not run")

    def test_pc_branch_matches_the_release_and_ncc_does_not(self):
        self.assertTrue(rd._branch_matches_release(
            "ganges-7.6-stable-pc", "ganges-7.6-stable", "7.6",
        ))
        self.assertTrue(rd._branch_matches_release(
            "ganges-7.6.1-stable", "ganges-7.6-stable", "7.6.1",
        ))
        self.assertFalse(rd._branch_matches_release(
            "ganges-7.6.1-stable", "ganges-7.6-stable", "7.6",
        ))
        self.assertFalse(rd._branch_matches_release(
            "ncc-6.0.0-release", "ganges-7.6-stable", "7.6",
        ))
        self.assertFalse(rd._branch_matches_release(
            "ncc-7.6-release", "ganges-7.6-stable", "7.6",
        ))
        self.assertTrue(rd._branch_matches_release(
            "ganges-7.6.1-stable-pc", "ganges-7.6-stable", "7.6.1",
        ))
        self.assertTrue(rd._branch_matches_release(
            "AOS-ganges-7.6-stable-tar", "ganges-7.6-stable", "7.6",
        ))
        self.assertFalse(rd._branch_matches_release("", "ganges-7.6-stable", "7.6"))

    def test_not_run_when_handover_is_complete_but_a_test_has_no_result(self):
        data = rd.build_dashboard([
            _row("cdp.a.Test.t1", [FEAT, REG], status="Succeeded"),
            _row("cdp.a.Test.t2", [FEAT, REG]),
        ], "7.7")
        self.assertEqual(data["feats"][0]["color"], "not_run")
        self.assertIsNone(data["feats"][0]["pass_rate"])


class ReleaseBranchTests(unittest.TestCase):
    def test_patch_versions_use_the_train_branch(self):
        self.assertEqual(rd.nutest_branch_for("7.6.1"), {
            "milestone": "7.6.1",
            "branch": "ganges-7.6-stable",
        })
        self.assertEqual(rd.nutest_branch_for("7.5.1"), {
            "milestone": "7.5.1",
            "branch": "ganges-7.5-stable",
        })
        self.assertEqual(rd.nutest_branch_for("master")["branch"], "master")
        self.assertEqual(rd.nutest_branch_for("ganges-7.6-stable")["milestone"], "7.6")

    def test_added_version_uses_its_milestone_folder_and_train_branch(self):
        info = rd.lookup_release("7.6.1")
        self.assertEqual(info["root"], "test_sets/milestones/7.6.1/CDP")
        self.assertEqual(info["branch"], "ganges-7.6-stable")

    def test_custom_root_groups_a_release_that_is_not_built_in(self):
        root = "test_sets/milestones/7.6.1/CDP"
        data = rd.build_dashboard([
            _row("cdp.a.Test.t1", [
                root + "/FEATS/FEAT-18439/suite.lst",
                root + "/REGRESSION/official.lst",
            ], status="Succeeded"),
        ], "7.6.1", root=root, branch="ganges-7.6-stable")
        self.assertEqual(data["feats"][0]["name"], "FEAT-18439")
        self.assertEqual(data["feats"][0]["color"], "green")
        self.assertEqual(data["branch"], "ganges-7.6-stable")
        self.assertEqual(data["root"], root)

    def test_known_releases_skip_the_search(self):
        info = rd.lookup_release("7.6")
        self.assertEqual(info["branch"], "ganges-7.6-stable")
        self.assertEqual(info["root"], "test_sets/milestones/7.6/CDP")

    def test_7_5_and_its_maintenance_releases_use_the_cdp_folder(self):
        info = rd.lookup_release("7.5")
        self.assertEqual(info["root"], "test_sets/milestones/7.5/cdp")
        self.assertEqual(info["branch"], "ganges-7.5-stable")
        patch = rd.lookup_release("7.5.1")
        self.assertEqual(patch["root"], "test_sets/milestones/7.5.1/cdp")
        self.assertEqual(patch["branch"], "ganges-7.5-stable")
        older = rd.lookup_release("7.3.1")
        self.assertEqual(older["root"], "test_sets/milestones/7.3.1/cdp")
        self.assertEqual(older["branch"], "ganges-7.3-stable")

    def test_flat_cdp_lst_name_is_the_feat(self):
        root = "test_sets/milestones/7.5/cdp"
        feat, handover = rd.classify_path(root + "/FEAT-17081.lst", "7.5")
        self.assertEqual((feat, handover), ("FEAT-17081", False))
        nested, nested_reg = rd.classify_path(
            root + "/from_iris/feat_14492_zk_reactive_approach.lst", "7.5",
        )
        self.assertEqual((nested, nested_reg), ("FEAT-14492", False))
        reg_feat, is_reg = rd.classify_path(
            root + "/onprem/Regression_team_owned_lst/official.lst", "7.5",
        )
        self.assertEqual((reg_feat, is_reg), ("", True))
        other, other_reg = rd.classify_path(root + "/cdp_gold_suite_tests.lst", "7.5")
        self.assertEqual((other, other_reg), ("", False))

    def test_flat_cdp_owner_is_the_assignee_in_that_folder(self):
        root = "test_sets/milestones/7.5/cdp"
        data = {
            "root": root,
            "branch": "ganges-7.5-stable",
            "feats": [{"name": "FEAT-17081", "lst_owner": ""}, {"name": "FEAT-14492", "lst_owner": ""}],
        }

        def list_entries(folder, branch, token):
            self.assertEqual(folder, root)
            self.assertEqual(branch, "ganges-7.5-stable")
            return [
                {"name": "FEAT-17081.lst", "path": root + "/FEAT-17081.lst", "isDirectory": False},
                {"name": "from_iris", "path": root + "/from_iris", "isDirectory": True},
                {"name": "onprem", "path": root + "/onprem", "isDirectory": True},
            ]

        def list_lsts(folder, branch, token):
            if folder.endswith("/from_iris"):
                return [folder + "/feat_14492_zk_reactive_approach.lst"]
            return []

        def read_file(path, branch, token):
            if path.endswith("FEAT-17081.lst"):
                return "summary: x\nassignee: nidhi.bhardwa@nutanix.com\n"
            if path.endswith("feat_14492_zk_reactive_approach.lst"):
                return "summary: y\nassignee: ada@nutanix.com\n"
            self.fail(path)

        rd.attach_lst_owners(
            data, read_file=read_file, list_lsts=list_lsts, list_entries=list_entries, token="t",
        )
        self.assertEqual(data["feats"][0]["lst_owner"], "nidhi.bhardwa@nutanix.com")
        self.assertEqual(data["feats"][1]["lst_owner"], "ada@nutanix.com")

    def test_bad_versions_and_roots_are_rejected(self):
        self.assertIsNone(rd.nutest_branch_for(""))
        self.assertIsNone(rd.nutest_branch_for("7"))
        self.assertIsNone(rd.nutest_branch_for("7.6.1/../../etc"))
        with self.assertRaises(rd.DashboardError):
            rd.lookup_release("nope")
        self.assertEqual(rd._safe_root("test_sets/milestones/7.6/../secret"), "")
        empty = rd.build_dashboard(
            [_row("cdp.a.Test.t1", [FEAT], status="Succeeded")],
            "7.7",
            root="test_sets/milestones/7.7/../secret",
        )
        self.assertEqual(empty["feats"], [])

    def test_matching_branch_row_beats_an_earlier_other_product_row(self):
        first = _row("cdp.a.Test.t1", [FEAT], status="Succeeded")
        first["target_branch"] = "ncc-7.7-release"
        second = _row("cdp.a.Test.t1", [REG])
        second["target_branch"] = "ganges-7.7-stable"
        second["last_result"] = [{
            "pass_name": "RC1",
            "run": {"status": "Failed", "end_time": {"$date": 50}, "tickets": ["ENG-9"]},
        }]
        data = rd.build_dashboard([first, second], "7.7")
        test = data["feats"][0]["tests"][0]
        self.assertEqual(test["status"], "Failed")
        self.assertEqual(test["tickets"], ["ENG-9"])
        self.assertTrue(test["in_regression"])
        self.assertEqual(data["feats"][0]["color"], "red")

    def test_later_not_run_on_this_branch_beats_an_older_failure(self):
        older = _row("cdp.a.Test.t1", [FEAT, REG])
        older["target_branch"] = "ganges-7.7-stable"
        older["last_result"] = [{
            "pass_name": "RC1",
            "run": {"status": "Failed", "end_time": {"$date": 10}},
        }]
        newer = _row("cdp.a.Test.t1", [FEAT, REG])
        newer["target_branch"] = "ganges-7.7-stable-pc"
        newer["last_result"] = [{
            "pass_name": "RC2",
            "run": {"status": "Not run", "end_time": {"$date": 20}},
        }]
        data = rd.build_dashboard([older, newer], "7.7")
        self.assertEqual(data["feats"][0]["tests"][0]["status"], "Not run")
        self.assertEqual(data["feats"][0]["color"], "not_run")

    def test_missing_target_branch_still_uses_the_result(self):
        data = rd.build_dashboard([
            _row("cdp.a.Test.t1", [FEAT, REG], status="Succeeded"),
        ], "7.7")
        self.assertEqual(data["feats"][0]["tests"][0]["status"], "Succeeded")
        self.assertEqual(data["feats"][0]["color"], "green")

    def test_displayed_pass_rate_matches_the_color_band(self):
        rows = [
            _row("cdp.a.Test.p%s" % i, [FEAT, REG], status="Succeeded")
            for i in range(804)
        ]
        rows.extend(
            _row("cdp.a.Test.f%s" % i, [FEAT, REG], status="Error")
            for i in range(196)
        )
        feat = rd.build_dashboard(rows, "7.7")["feats"][0]
        self.assertEqual(feat["pass_rate"], 80)
        self.assertEqual(feat["color"], "red")
        self.assertEqual(feat["failed"], 196)

    def test_one_test_in_two_feat_folders_is_listed_on_both(self):
        data = rd.build_dashboard([
            _row("cdp.a.Test.shared", [
                "test_sets/milestones/7.7/CDP/FunctionalTest/FEATS/Alpha/a.lst",
                "test_sets/milestones/7.7/CDP/FunctionalTest/FEATS/Beta/b.lst",
                REG,
            ], status="Succeeded"),
        ], "7.7")
        self.assertEqual([feat["name"] for feat in data["feats"]], ["Alpha", "Beta"])
        self.assertEqual(data["feats"][0]["total"], 1)
        self.assertEqual(data["feats"][1]["total"], 1)

    def test_owners_and_tickets_from_dicts_are_kept(self):
        row = _row("cdp.a.Test.t1", [FEAT, REG], status="Failed")
        row["test_case"]["owners"] = [{"email": "a@nutanix.com"}, "b@nutanix.com", {"email": "a@nutanix.com"}]
        row["last_result"][0]["run"]["tickets"] = [{"key": "eng-4"}, "ENG-4", "ENG-5"]
        test = rd.build_dashboard([row], "7.7")["feats"][0]["tests"][0]
        self.assertEqual(test["owners"], ["a@nutanix.com", "b@nutanix.com"])
        self.assertEqual(test["tickets"], ["ENG-4", "ENG-5"])

    def test_feat_qi_comes_from_tcms_summary_search(self):
        row = _row("cdp.a.Test.t1", [FEAT])
        data = rd.build_dashboard([row], "7.7")
        seen = {}

        def fetch(milestone, feat_name):
            seen["milestone"] = milestone
            seen["feat"] = feat_name
            return 90.0

        rd.attach_feat_qi(data, fetch_qi=fetch)
        feat = data["feats"][0]
        self.assertEqual(seen["milestone"], "7.7")
        self.assertEqual(seen["feat"], "Kronos-FEAT-1")
        self.assertEqual(feat["qi"], 90.0)
        self.assertEqual(feat["qi_tone"], "green")
        self.assertEqual(feat["qi_source"], "tcms_summary")

    def test_feat_qi_search_token_prefers_feat_id(self):
        self.assertEqual(rd.feat_qi_search_token("Kronos-FEAT-1"), "FEAT-1")
        self.assertEqual(rd.feat_qi_search_token("FEAT-14656"), "FEAT-14656")
        self.assertEqual(rd.feat_qi_search_token("FEAT-17626/FEAT-15474"), "FEAT-17626")
        self.assertEqual(rd.feat_qi_search_token("Alpha"), "Alpha")

    def test_feat_summary_qi_filters_match_tcms_page(self):
        captured = {}

        class FakeResponse:
            status_code = 200

            @staticmethod
            def json():
                return {
                    "data": [{
                        "_id": "overall",
                        "average_total_op_success_percentage": 72.0,
                        "total": 8,
                    }],
                }

        def fake_get(url, params=None, headers=None, verify=None, timeout=None):
            captured["url"] = url
            captured["params"] = params or {}
            return FakeResponse()

        original = rd.requests.get
        rd.requests.get = fake_get
        try:
            qi = rd.fetch_feat_summary_qi("7.6.1", "FEAT-14656")
        finally:
            rd.requests.get = original

        self.assertEqual(qi, 72.0)
        filters = json.loads(captured["params"]["filters"])
        clauses = filters["$and"]
        self.assertIn({"test_case.deprecated": False}, clauses)
        self.assertIn({"additional_data.team": "7.6.1/CDP"}, clauses)
        regexes = [
            c["test_case.test_sets"]["$regex"]
            for c in clauses
            if isinstance(c, dict) and isinstance(c.get("test_case.test_sets"), dict)
        ]
        self.assertTrue(any("milestones" in rx and "CDP" in rx for rx in regexes))
        self.assertTrue(any("FEAT" in rx and "14656" in rx for rx in regexes))


ROOT_761 = "test_sets/milestones/7.6.1/CDP"
FEAT_761 = ROOT_761 + "/FEATS/FEAT-1/suite.lst"
REG_761 = ROOT_761 + "/REGRESSION/official.lst"


def _summary_row(name, paths, status="", component="Stargate", components=None, qi=None, tickets=None, triaged=False):
    published = {}
    if qi is not None:
        published = {"operation_success_percentage": qi}
    metadata = {"primary_component": component}
    if components is not None:
        metadata["components"] = components
    last_result = [{
        "pass_name": "overall",
        "run": {"status": status, "tickets": tickets or [], "is_triaged": triaged},
        "published": published,
    }]
    return {
        "name": name,
        "test_case": {
            "name": name,
            "test_sets": paths,
            "owners": [],
            "metadata": metadata,
        },
        "last_result": last_result,
    }


class ReleaseSummaryTests(unittest.TestCase):
    def test_all_scope_has_no_release_or_tag_exclusion(self):
        clauses = rd.summary_match("7.6.1", "all")["$and"]
        self.assertIn({"target_milestone": "7.6.1"}, clauses)
        self.assertIn({"additional_data.team": "7.6.1/CDP"}, clauses)
        self.assertIn({"deleted": False}, clauses)
        self.assertFalse(any("release_name" in clause for clause in clauses))
        self.assertFalse(any("test_case.metadata.tags" in clause for clause in clauses))

    def test_feat_keeps_this_release_and_drops_longevity_tags(self):
        clauses = rd.summary_match("7.6.1", "Feat")["$and"]
        self.assertIn({"release_name": "7.6.1"}, clauses)
        self.assertIn(
            {"test_case.metadata.tags": {"$nin": ["SYSTEST_LONGEVITY", "LIMITED_RUNS"]}},
            clauses,
        )

    def test_regression_excludes_this_release(self):
        clauses = rd.summary_match("7.6.1", "regression")["$and"]
        self.assertIn({"release_name": {"$ne": "7.6.1"}}, clauses)
        self.assertIn(
            {"test_case.metadata.tags": {"$nin": ["SYSTEST_LONGEVITY", "LIMITED_RUNS"]}},
            clauses,
        )

    def test_tcms_links_follow_the_milestone_page(self):
        overall = rd.tcms_page_url("7.6.1", "all")
        feat = rd.tcms_page_url("7.6.1", "feat")
        regression = rd.tcms_page_url("7.6.1", "regression")
        self.assertIn("type=All", overall)
        self.assertIn("tab=package_type", overall)
        self.assertIn("type=Feat", feat)
        self.assertNotIn("tab=package_type", feat)
        self.assertIn("type=Regression", regression)
        self.assertIn("7.6.1%2FCDP", overall)

    def test_summary_counts_handover_and_component_qi(self):
        rows = [
            _summary_row("cdp.a.Test.pending", [FEAT_761], component="Stargate", qi=50),
            _summary_row("cdp.a.Test.passed", [FEAT_761, REG_761], status="Succeeded", component="Stargate", qi=100),
            _summary_row("cdp.a.Test.failed", [REG_761], status="Failed", component="Curator", qi=0),
        ]
        summary = rd.build_summary(rows, "7.6.1", "all", root=ROOT_761, branch="ganges-7.6-stable")
        self.assertTrue(summary["show_regression"])
        self.assertTrue(summary["show_handover"])
        self.assertEqual(summary["execution"]["total"], 3)
        self.assertEqual(summary["execution"]["passed"], 1)
        self.assertEqual(summary["execution"]["failed"], 1)
        self.assertEqual(summary["execution"]["not_run"], 1)
        self.assertEqual(summary["handover"]["pending_feats"], 1)
        self.assertEqual(summary["handover"]["tests_not_handed_over"], 1)
        self.assertEqual(summary["handover"]["tests_not_run"], 1)
        stargate = next(row for row in summary["components"] if row["component"] == "Stargate")
        self.assertEqual(stargate["passed"], 1)
        self.assertEqual(stargate["total"], 2)
        self.assertEqual(stargate["qi"], 75.0)
        regression = rd.build_summary(rows, "7.6.1", "regression", root=ROOT_761, branch="ganges-7.6-stable")
        self.assertIsNone(regression["handover"])
        self.assertFalse(regression["show_handover"])
        feat = rd.build_summary(rows, "7.6.1", "feat", root=ROOT_761, branch="ganges-7.6-stable")
        self.assertFalse(feat["show_regression"])
        self.assertEqual(feat["handover"]["pending_feats"], 1)

    def test_metrics_qi_replaces_the_row_average(self):
        present = {
            "execution": {
                "qi": 94.73,
                "qi_source": "tcms_rows",
                "total": 10,
                "passed": 9,
                "failed": 1,
                "not_run": 0,
                "run_percentage": 100,
            },
        }
        rd.apply_metrics_qi(present, {
            "qi": 70,
            "total": 1833,
            "run": 1447,
            "passed": 1125,
            "failed": 322,
            "not_run": 386,
            "run_percentage": 79,
            "triage_percentage": 92,
            "total_triaged": 297,
        })
        execution = present["execution"]
        self.assertEqual(execution["qi"], 70)
        self.assertEqual(execution["qi_source"], "tcms_metrics")
        self.assertEqual(execution["total"], 1833)
        self.assertEqual(execution["passed"], 1125)
        self.assertEqual(execution["failed"], 322)
        self.assertEqual(execution["not_run"], 386)
        self.assertEqual(execution["run_percentage"], 79)
        self.assertEqual(execution["triage_percentage"], 92)
        self.assertEqual(execution["total_triaged"], 297)

    def test_component_table_lists_every_component_and_colors_qi(self):
        rows = [
            _summary_row(
                "cdp.a.both", [FEAT_761], status="Failed", component="Stargate",
                components=["Stargate", "Curator"], qi=84, tickets=["ENG-1"], triaged=True,
            ),
            _summary_row(
                "cdp.a.yellow", [FEAT_761], status="Failed", component="Curator",
                qi=87, tickets=["eng-2"], triaged=False,
            ),
            _summary_row("cdp.a.green", [REG_761], status="Succeeded", component="Stargate", qi=92),
            _summary_row("cdp.a.red", [REG_761], status="Failed", component="Cassandra", qi=84),
        ]
        summary = rd.build_summary(rows, "7.6.1", "regression", root=ROOT_761, branch="ganges-7.6-stable")
        by_name = {row["component"]: row for row in summary["components"]}
        stargate = by_name["Stargate"]
        self.assertEqual(stargate["total"], 2)
        self.assertEqual(stargate["passed"], 1)
        self.assertEqual(stargate["failed"], 1)
        self.assertEqual(stargate["run"], 2)
        self.assertEqual(stargate["not_run"], 0)
        self.assertEqual(stargate["qi"], 88.0)
        self.assertEqual(stargate["qi_tone"], "yellow")
        self.assertEqual(stargate["triaged_percentage"], 100.0)
        self.assertEqual(stargate["open_bugs"], ["ENG-1"])
        curator = by_name["Curator"]
        self.assertEqual(curator["total"], 2)
        self.assertEqual(curator["failed"], 2)
        self.assertEqual(curator["triaged_percentage"], 50.0)
        self.assertEqual(curator["open_bug_count"], 2)
        self.assertEqual(curator["open_bugs"], ["ENG-1", "ENG-2"])
        self.assertEqual(by_name["Cassandra"]["qi_tone"], "red")
        self.assertIn("tab=bugs", curator["bugs_url"])
        self.assertIn("Curator", curator["bugs_url"])
        self.assertIn("bug_types=product,test,framework,infra,other", curator["bugs_url"])
        self.assertIn("tab=test_case.metadata.components", summary["components_url"])
        self.assertEqual(rd.qi_tone(84.9), "red")
        self.assertEqual(rd.qi_tone(85), "yellow")
        self.assertEqual(rd.qi_tone(90), "green")
        self.assertEqual(rd.qi_tone(None), "")

    def test_component_metrics_keep_the_exact_tcms_qi(self):
        components = [
            {"component": "Curator", "qi": 85.0, "qi_tone": "yellow", "qi_source": "tcms_rows"},
            {"component": "Stargate", "qi": 80.0, "qi_tone": "red", "qi_source": "tcms_rows"},
            {"component": "Cassandra", "qi": 91.0, "qi_tone": "green", "qi_source": "tcms_rows"},
        ]
        rows = rd.apply_component_metrics(components, [
            {
                "_id": {"pass_name": "overall", "field_name": "Curator"},
                "average_total_op_success_percentage": 62,
                "total": 224,
                "run": 180,
                "not_run": 44,
                "passed": 100,
                "failed": 80,
                "triage_percentage": 90,
                "total_triaged": 72,
                "openBugs": 5,
                "unique_tickets": ["ENG-1", "ENG-2"],
            },
            {"name": "Stargate", "average_total_op_success_percentage": 89.5, "total": 1017},
            {"test_case.metadata.components": "Cassandra", "average_total_op_success_percentage": 90},
        ])
        by_name = {row["component"]: row for row in rows}
        self.assertEqual(by_name["Curator"]["qi"], 62.0)
        self.assertEqual(by_name["Curator"]["qi_tone"], "red")
        self.assertEqual(by_name["Curator"]["qi_source"], "tcms_metrics")
        self.assertEqual(by_name["Curator"]["total"], 224)
        self.assertEqual(by_name["Curator"]["run"], 180)
        self.assertEqual(by_name["Curator"]["not_run"], 44)
        self.assertEqual(by_name["Curator"]["passed"], 100)
        self.assertEqual(by_name["Curator"]["failed"], 80)
        self.assertEqual(by_name["Curator"]["triaged_percentage"], 90.0)
        self.assertEqual(by_name["Curator"]["total_triaged"], 72)
        self.assertEqual(by_name["Curator"]["open_bug_count"], 5)
        self.assertEqual(by_name["Curator"]["open_bugs"], ["ENG-1", "ENG-2"])
        self.assertEqual(by_name["Stargate"]["qi"], 89.5)
        self.assertEqual(by_name["Stargate"]["qi_tone"], "yellow")
        self.assertEqual(by_name["Stargate"]["total"], 1017)
        self.assertEqual(by_name["Cassandra"]["qi"], 90.0)
        self.assertEqual(by_name["Cassandra"]["qi_tone"], "green")
        self.assertEqual(by_name["Cassandra"]["qi_source"], "tcms_metrics")
        self.assertEqual(rows[0]["component"], "Stargate")
        untouched = [{"component": "Curator", "qi": 70.0, "qi_tone": "red"}]
        rd.apply_component_metrics(untouched, None)
        self.assertEqual(untouched[0]["qi"], 70.0)
        self.assertEqual(untouched[0]["qi_source"], "tcms_rows")
        match = rd.component_metrics_match("7.6.1", "regression")["$and"]
        self.assertIn({"additional_data.team": "7.6.1/CDP"}, match)
        self.assertIn({"release_name": {"$ne": "7.6.1"}}, match)

    def test_active_bugs_follow_the_latest_jita_ticket(self):
        records = [
            {"name": "same_case", "result": "fail", "qi": 80, "tickets": ["ENG-1"], "components": ["Curator"]},
            {"name": "diff_case", "result": "fail", "qi": 40, "tickets": ["ENG-2"], "components": ["Curator"]},
            {"name": "missing_case", "result": "fail", "qi": 10, "tickets": ["ENG-3"], "components": ["Curator"]},
        ]
        latest = rd.latest_jita_by_test([
            {"label": "Full regression", "tag": "full", "tests": [
                {"name": "same_case", "status": "Failed", "jira_tickets": ["ENG-1"], "task_time": 10, "agave_task_id": "old"},
                {"name": "diff_case", "status": "Failed", "jira_tickets": ["ENG-1"], "task_time": 10, "agave_task_id": "old-diff"},
            ]},
            {"label": "Upgrade", "tag": "upgrade", "tests": [
                {"name": "diff_case", "status": "Failed", "jira_tickets": ["ENG-9"], "task_time": 30, "agave_task_id": "new"},
            ]},
        ])
        self.assertEqual(latest["diff_case"]["tickets"], ["ENG-9"])
        self.assertEqual(latest["same_case"]["tickets"], ["ENG-1"])
        self.assertNotIn("missing_case", latest)
        curator = rd.active_bugs_by_component(records, latest)[0]
        active = {bug["ticket"]: bug for bug in curator["active_bugs"]}
        self.assertEqual(active["ENG-1"]["match"], "same")
        self.assertEqual(active["ENG-1"]["tests"], ["same_case"])
        self.assertEqual(active["ENG-1"]["testcase_count"], 1)
        self.assertEqual(active["ENG-1"]["mismatches"], [])
        self.assertEqual(active["ENG-9"]["match"], "different")
        self.assertEqual(active["ENG-9"]["tests"], ["diff_case"])
        self.assertEqual(active["ENG-9"]["testcase_count"], 1)
        self.assertEqual(active["ENG-9"]["mismatches"], [{
            "test": "diff_case",
            "tcms_tickets": ["ENG-2"],
            "jita_tickets": ["ENG-9"],
        }])
        self.assertEqual(curator["test_names"], ["same_case", "diff_case", "missing_case"])
        self.assertNotIn("ENG-2", active)
        self.assertNotIn("ENG-3", active)
        self.assertEqual(
            [bug["ticket"] for bug in curator["top_qi"]],
            ["ENG-3", "ENG-9", "ENG-1"],
        )

    def test_component_bug_details_sorts_by_overall_qi(self):
        seen = {}

        def qi(grouped, test_data, tag=None):
            seen["tag"] = tag
            seen["names"] = [row["test"]["name"] for row in test_data]
            return {"bulk_issues_with_qi": {
                "ENG-1": {"average_qi": 90, "qi_impact": -10, "overall_qi_impact": -1},
                "ENG-9": {"average_qi": 10, "qi_impact": -90, "overall_qi_impact": -9},
            }}

        def jira(ids):
            self.assertEqual(ids, ["ENG-1", "ENG-9"])
            return {
                "ENG-1": {"status": "Open", "bug_type": "Product Bug", "issue_type": "Bug"},
                "ENG-9": {"status": "In Progress", "bug_type": "Test Bug", "issue_type": "Test Bug"},
            }, True

        payload = rd.component_bug_details(
            [{"ticket": "ENG-1", "tests": ["a"]}, {"ticket": "ENG-9", "tests": ["b", "c"]}],
            ["a", "b", "c", "d"],
            qi,
            "7.7",
            jira_details=jira,
        )
        self.assertEqual([bug["ticket"] for bug in payload["bugs"]], ["ENG-9", "ENG-1"])
        self.assertEqual(payload["bugs"][0]["bug_type"], "Test Bug")
        self.assertEqual(payload["bugs"][0]["status"], "In Progress")
        self.assertEqual(payload["bugs"][0]["testcase_count"], 2)
        self.assertEqual(payload["bugs"][0]["overall_qi_impact"], -9)
        self.assertTrue(payload["jira_available"])
        self.assertEqual(seen["tag"], "7.7")
        self.assertEqual(seen["names"], ["a", "b", "c", "d"])

        quiet = rd.component_bug_details(
            [{"ticket": "ENG-1", "tests": ["a"]}],
            ["a"],
            qi,
            "7.7",
            jira_details=lambda ids: ({}, False),
        )
        self.assertIsNone(quiet["bugs"][0]["status"])
        self.assertIsNone(quiet["bugs"][0]["bug_type"])
        self.assertEqual(quiet["bugs"][0]["overall_qi_impact"], -1)
        self.assertFalse(quiet["jira_available"])

    def test_comparison_uses_the_latest_run(self):
        tcms = [
            {"name": "cdp.sync", "status": "", "result": "other", "tickets": []},
            {"name": "cdp.mismatch", "status": "Failed", "result": "fail", "tickets": []},
            {"name": "cdp.match", "status": "Succeeded", "result": "pass", "tickets": []},
            {"name": "cdp.missing", "status": "Succeeded", "result": "pass", "tickets": []},
        ]
        report = rd.build_comparison(tcms, [{
            "label": "Full regression",
            "tag": "full",
            "task_count": 3,
            "tests": [
                {"name": "cdp.sync", "status": "Succeeded"},
                {"name": "cdp.mismatch", "status": "Succeeded"},
                {"name": "cdp.match", "status": "Succeeded"},
                {"name": "cdp.outside", "status": "Failed"},
            ],
        }])
        self.assertEqual([item["name"] for item in report["sync_gap"]["items"]], ["cdp.sync"])
        self.assertEqual([item["name"] for item in report["status_mismatch"]["items"]], ["cdp.mismatch"])
        self.assertEqual([item["name"] for item in report["not_triggered"]["items"]], ["cdp.missing"])
        self.assertEqual([item["name"] for item in report["outside_tcms"]["items"]], ["cdp.outside"])
        self.assertEqual(report["matched_count"], 1)
        self.assertEqual(report["per_tag"][0]["task_count"], 3)

        latest_on_tag = rd.build_comparison(
            [{"name": "cdp.a", "status": "Failed", "result": "fail", "tickets": []}],
            [{
                "label": "Full regression",
                "tag": "full",
                "task_count": 2,
                "tests": [
                    {"name": "cdp.a", "status": "Succeeded", "task_time": 10, "agave_task_id": "old"},
                    {"name": "cdp.a", "status": "Failed", "task_time": 30, "agave_task_id": "new"},
                ],
            }],
        )
        self.assertEqual(latest_on_tag["per_tag"][0]["failed"], 1)
        self.assertEqual(latest_on_tag["per_tag"][0]["passed"], 0)
        self.assertEqual(latest_on_tag["status_mismatch"]["count"], 0)
        self.assertEqual(latest_on_tag["matched_count"], 1)

        newer_fail = rd.build_comparison(
            [{"name": "cdp.a", "status": "Succeeded", "result": "pass", "tickets": [], "run_time": 1}],
            [
                {"label": "Full regression", "tag": "full", "task_count": 1, "tests": [
                    {"name": "cdp.a", "status": "Succeeded", "task_time": 10, "agave_task_id": "old"},
                ]},
                {"label": "Upgrade", "tag": "upgrade", "task_count": 1, "tests": [
                    {"name": "cdp.a", "status": "Failed", "task_time": 30, "agave_task_id": "new"},
                ]},
            ],
        )
        self.assertEqual(newer_fail["combined"]["failed"], 1)
        self.assertEqual(newer_fail["status_mismatch"]["count"], 1)
        self.assertEqual(newer_fail["status_mismatch"]["items"][0]["jita_status"], "Failed")
        self.assertEqual(newer_fail["status_mismatch"]["items"][0]["jita_tags"], ["Upgrade"])
        self.assertEqual(newer_fail["per_tag"][0]["passed"], 1)
        self.assertEqual(newer_fail["per_tag"][1]["failed"], 1)

        newer_pass = rd.build_comparison(
            [{"name": "cdp.a", "status": "Succeeded", "result": "pass", "tickets": []}],
            [
                {"label": "Full regression", "tag": "full", "task_count": 1, "tests": [
                    {"name": "cdp.a", "status": "Failed", "task_time": 10, "agave_task_id": "old"},
                ]},
                {"label": "Upgrade", "tag": "upgrade", "task_count": 1, "tests": [
                    {"name": "cdp.a", "status": "Succeeded", "task_time": 30, "agave_task_id": "new"},
                ]},
            ],
        )
        self.assertEqual(newer_pass["combined"]["passed"], 1)
        self.assertEqual(newer_pass["status_mismatch"]["count"], 0)
        self.assertEqual(newer_pass["matched_count"], 1)
        self.assertEqual(newer_pass["per_tag"][0]["failed"], 1)
        self.assertEqual(newer_pass["per_tag"][1]["passed"], 1)

        newer_tcms = rd.build_comparison(
            [
                {"name": "cdp.a", "status": "Succeeded", "result": "pass", "tickets": [], "run_time": 10},
                {"name": "cdp.a", "status": "Failed", "result": "fail", "tickets": ["ENG-9"], "run_time": 40},
            ],
            [{
                "label": "Full regression",
                "tag": "full",
                "tests": [{"name": "cdp.a", "status": "Failed", "task_time": 40, "agave_task_id": "t"}],
            }],
        )
        self.assertEqual(newer_tcms["matched_count"], 1)
        self.assertEqual(newer_tcms["status_mismatch"]["count"], 0)

        equal_time = rd.build_comparison(
            [
                {"name": "cdp.a", "status": "Failed", "result": "fail", "tickets": [], "run_time": 10},
                {"name": "cdp.a", "status": "Succeeded", "result": "pass", "tickets": [], "run_time": 10},
            ],
            [{
                "label": "Full regression",
                "tag": "full",
                "tests": [{"name": "cdp.a", "status": "Failed", "task_time": 10, "agave_task_id": "t"}],
            }],
        )
        self.assertEqual(equal_time["status_mismatch"]["count"], 1)
        self.assertEqual(equal_time["status_mismatch"]["items"][0]["tcms_status"], "Succeeded")

    def test_bulk_tickets_need_more_than_five_failed_tests(self):
        records = [
            {"name": "t%s" % index, "result": "fail", "tickets": ["ENG-1"]}
            for index in range(6)
        ]
        self.assertEqual(len(rd.bulk_tickets(records)["ENG-1"]), 6)
        self.assertEqual(rd.bulk_tickets(records[:5]), {})
        records.append({"name": "passed", "result": "pass", "tickets": ["ENG-2"]})
        self.assertNotIn("ENG-2", rd.bulk_tickets(records))

    def test_jita_tags_are_saved_per_milestone(self):
        import tempfile
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, "release_dashboard_jita_tags.json")
        saved = rd.save_jita_tags("7.6.1", [
            {"label": "Full regression", "tag": "full-reg"},
            {"label": "Full regression", "tag": "full-reg"},
            {"label": "Upgrade", "tag": "upgrade-tag"},
        ], path=path)
        self.assertEqual(saved, [
            {"label": "Full regression", "tag": "full-reg"},
            {"label": "Upgrade", "tag": "upgrade-tag"},
        ])
        self.assertEqual(rd.load_jita_tags("7.6.1", path=path), saved)
        self.assertEqual(rd.load_jita_tags("7.7", path=path), [])

    def test_qi_comes_from_the_pass_that_supplied_the_status(self):
        row = _summary_row("cdp.a.Test.t1", [FEAT_761, REG_761], status="Succeeded", qi=99)
        row["last_result"] = [
            {"pass_name": "overall", "run": {"status": "Succeeded"}, "published": {"operation_success_percentage": 99}},
            {"pass_name": "RC2", "run": {"status": "Failed", "end_time": {"$date": 5}}, "published": {"operation_success_percentage": 40}},
        ]
        summary = rd.build_summary([row], "7.6.1", "all", root=ROOT_761, branch="ganges-7.6-stable")
        self.assertEqual(summary["execution"]["failed"], 1)
        self.assertEqual(summary["execution"]["qi"], 40.0)
        blank = _summary_row("cdp.a.Test.t2", [FEAT_761], qi=99)
        blank["last_result"] = [
            {"pass_name": "overall", "run": {"status": "Succeeded"}, "published": {"operation_success_percentage": 99}},
            {"pass_name": "RC1", "run": {"status": ""}},
        ]
        quiet = rd.build_summary([blank], "7.6.1", "feat", root=ROOT_761, branch="ganges-7.6-stable")
        self.assertEqual(quiet["execution"]["not_run"], 1)
        self.assertIsNone(quiet["execution"]["qi"])

    def test_comparison_and_bugs_skip_rows_without_a_name(self):
        report = rd.build_comparison(
            [{"status": "Failed", "result": "fail"}, None, {"name": "cdp.a", "status": "Failed", "result": "fail", "tickets": []}],
            [{"label": "Full regression", "tag": "full", "tests": [None, {"status": "Failed"}, {"name": "cdp.a", "status": "Failed"}]}],
        )
        self.assertEqual(report["matched_count"], 1)
        bugs = rd.active_bugs_by_component(
            [{"result": "fail", "tickets": ["ENG-1"], "components": ["Curator"]}, {"name": "cdp.a", "result": "fail", "qi": 1, "tickets": ["ENG-1"], "components": ["Curator"]}],
            {},
        )
        self.assertEqual(bugs[0]["component"], "Curator")
        self.assertEqual(len(bugs[0]["top_qi"]), 1)
        with self.assertRaises(rd.DashboardError):
            rd.normalize_tags([{"label": "Full regression", "tag": "bad\ntag"}])


if __name__ == "__main__":
    unittest.main()
