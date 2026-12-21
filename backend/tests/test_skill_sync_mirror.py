"""Skill sync replaces triage-cdp-test-failure with the Sourcegraph tree."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from test_flask import (  # noqa: E402
    _relative_skill_path,
    _write_sourcegraph_skill_files,
)


class TestCdpSkillExactMirror(unittest.TestCase):
    def test_cdp_sync_overwrites_edits_and_deletes_local_only_files(self):
        with tempfile.TemporaryDirectory() as root:
            skills_root = os.path.join(root, "skills")
            target = os.path.join(skills_root, "triage-cdp-test-failure")
            custom_dir = os.path.join(target, "flows", "custom")
            os.makedirs(custom_dir)
            skill_md = os.path.join(target, "SKILL.md")
            with open(skill_md, "w", encoding="utf-8") as handle:
                handle.write("LOCAL CUSTOM SKILL\n")
            custom_file = os.path.join(custom_dir, "local-only.md")
            with open(custom_file, "w", encoding="utf-8") as handle:
                handle.write("keep me\n")
            sibling = os.path.join(skills_root, "glean-search")
            os.makedirs(sibling)
            with open(os.path.join(sibling, "SKILL.md"), "w", encoding="utf-8") as handle:
                handle.write("OTHER SKILL\n")

            source_dir = ".cursor/skills/triage-cdp-test-failure"
            source_files = [
                source_dir + "/SKILL.md",
                source_dir + "/flows/stargate-flows.md",
            ]
            bodies = {
                source_files[0]: "SOURCEGRAPH SKILL\n",
                source_files[1]: "SOURCEGRAPH FLOW\n",
            }
            synced, removed = _write_sourcegraph_skill_files(
                source_dir,
                target,
                skills_root,
                source_files,
                lambda path: bodies[path],
                exact_mirror=True,
            )

            with open(skill_md, encoding="utf-8") as handle:
                self.assertEqual(handle.read(), "SOURCEGRAPH SKILL\n")
            flow = os.path.join(target, "flows", "stargate-flows.md")
            with open(flow, encoding="utf-8") as handle:
                self.assertEqual(handle.read(), "SOURCEGRAPH FLOW\n")
            self.assertFalse(os.path.exists(custom_file))
            self.assertFalse(os.path.isdir(custom_dir))
            self.assertTrue(os.path.isdir(os.path.join(target, "flows")))
            self.assertEqual(removed, ["flows/custom/local-only.md"])
            self.assertEqual(len(synced), 2)
            with open(os.path.join(sibling, "SKILL.md"), encoding="utf-8") as handle:
                self.assertEqual(handle.read(), "OTHER SKILL\n")

    def test_other_skills_keep_local_only_files(self):
        with tempfile.TemporaryDirectory() as root:
            skills_root = os.path.join(root, "skills")
            target = os.path.join(skills_root, "glean-search")
            os.makedirs(target)
            extra = os.path.join(target, "notes.md")
            with open(extra, "w", encoding="utf-8") as handle:
                handle.write("local note\n")
            source_dir = ".cursor/skills/glean-search"
            synced, removed = _write_sourcegraph_skill_files(
                source_dir,
                target,
                skills_root,
                [source_dir + "/SKILL.md"],
                lambda path: "GLEAN\n",
                exact_mirror=False,
            )
            self.assertEqual(removed, [])
            self.assertEqual(len(synced), 1)
            self.assertTrue(os.path.isfile(extra))

    def test_rejects_paths_outside_the_skill(self):
        with tempfile.TemporaryDirectory() as root:
            skills_root = os.path.join(root, "skills")
            target = os.path.join(skills_root, "triage-cdp-test-failure")
            with self.assertRaises(RuntimeError):
                _write_sourcegraph_skill_files(
                    ".cursor/skills/triage-cdp-test-failure",
                    target,
                    skills_root,
                    ["../secrets.env"],
                    lambda path: "nope\n",
                    exact_mirror=True,
                )
            self.assertFalse(os.path.exists(os.path.join(root, "secrets.env")))
            self.assertTrue(
                _relative_skill_path(
                    ".cursor/skills/triage-cdp-test-failure/SKILL.md",
                    ".cursor/skills/triage-cdp-test-failure",
                )
                == "SKILL.md"
            )


if __name__ == "__main__":
    unittest.main()
