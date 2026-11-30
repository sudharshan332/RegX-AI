"""NAI AI Skill triage for failed tests includes the full local CDP skill."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from test_flask import _build_nai_ai_skill_prompt, _load_cdp_skill_for_nai  # noqa: E402


PAST_CUT_MARKER = "ARCHIVED_LOGS_WORKFLOW_PAST_16K"
REFERENCE_MARKER = "ARCHIVED_LOGS_REFERENCE_BODY"


class TestNaiCdpSkillPrompt(unittest.TestCase):
    def _write_skill(self, root):
        skill_dir = os.path.join(root, "triage-cdp-test-failure")
        os.makedirs(skill_dir)
        skill_body = ("A" * 16000) + "\n### Step 3: Archived Logs Mode\n" + PAST_CUT_MARKER + "\n"
        with open(os.path.join(skill_dir, "SKILL.md"), "w", encoding="utf-8") as handle:
            handle.write(skill_body)
        with open(os.path.join(skill_dir, "archived-logs-reference.md"), "w", encoding="utf-8") as handle:
            handle.write(REFERENCE_MARKER + "\n")
        return skill_dir

    def test_failed_prompt_includes_skill_past_16k_and_archived_logs_reference(self):
        with tempfile.TemporaryDirectory() as root:
            skill_dir = self._write_skill(root)
            skill_text, loaded_dir = _load_cdp_skill_for_nai(skill_dir)
            self.assertTrue(skill_text)
            self.assertEqual(loaded_dir, skill_dir)
            self.assertIn(PAST_CUT_MARKER, skill_text)
            self.assertGreater(skill_text.find(PAST_CUT_MARKER), 16000)

            prompt = _build_nai_ai_skill_prompt(
                "failed",
                "triage-cdp-test-failure",
                skill_text,
                skill_dir,
                "test_failure",
                "TEST_BODY",
                "http://logs.example/test",
                "assert failed",
                "Traceback",
                "",
                "ENG-1",
                ["ENG-1"],
                "step error",
                "nutest line",
            )
            self.assertIn(PAST_CUT_MARKER, prompt)
            self.assertIn("# archived-logs-reference.md", prompt)
            self.assertIn(REFERENCE_MARKER, prompt)
            self.assertIn("Archived Logs Mode", prompt)
            self.assertIn("no MCP tools", prompt)
            self.assertNotIn("sourcegraph__read_file", prompt)

    def test_skipped_prompt_is_not_the_cdp_archived_logs_prompt(self):
        prompt = _build_nai_ai_skill_prompt(
            "skipped",
            "triage-rdm-deployment-failure",
            "RDM SKILL ONLY",
            "/tmp/triage-rdm-deployment-failure",
            "test_skipped",
            "CLASS_SETUP",
            "http://rdm.example/deploy",
            "deployment failed",
            "RDM error",
            "RDM error",
            "",
            [],
            "",
            "",
        )
        self.assertIn("RDM SKILL ONLY", prompt)
        self.assertIn("Skill id: triage-rdm-deployment-failure", prompt)
        self.assertNotIn(PAST_CUT_MARKER, prompt)
        self.assertNotIn("Archived Logs Mode", prompt)
        self.assertNotIn("# archived-logs-reference.md", prompt)


if __name__ == "__main__":
    unittest.main()
