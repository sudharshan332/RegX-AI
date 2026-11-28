"""Tests for per-user API key store used by User Settings."""
import os
import tempfile
import unittest

from user_keys import (
    clear_login_credential,
    get_ai_provider,
    get_login_credential,
    get_nai_model,
    get_user_key,
    get_user_keys_masked,
    mask_secret,
    reset_fernet_cache_for_tests,
    resolve_service_token,
    store_login_credential,
    upsert_user_keys,
)


class TestUserKeys(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self._path = os.path.join(self._tmpdir.name, "user_api_keys.json")
        self._fernet = os.path.join(self._tmpdir.name, "user_api_keys.fernet")
        self._login = os.path.join(self._tmpdir.name, "user_login_creds.json")
        os.environ["REGX_USER_KEYS_FILE"] = self._path
        os.environ["REGX_USER_KEYS_FERNET_FILE"] = self._fernet
        os.environ["REGX_LOGIN_CREDS_FILE"] = self._login
        os.environ.pop("SECRET_KEY", None)
        os.environ.pop("REGX_SECRET_KEY", None)
        os.environ.pop("REGX_USER_KEYS_SECRET", None)
        reset_fernet_cache_for_tests()

    def tearDown(self):
        self._tmpdir.cleanup()
        os.environ.pop("REGX_USER_KEYS_FILE", None)
        os.environ.pop("REGX_USER_KEYS_FERNET_FILE", None)
        os.environ.pop("REGX_LOGIN_CREDS_FILE", None)
        reset_fernet_cache_for_tests()

    def test_upsert_and_masked_roundtrip(self):
        masked = upsert_user_keys(
            "alice",
            {"atlassian_jira_token": "super-secret-jira-token-value"},
        )
        self.assertIn("****", masked["atlassian_jira_token"])
        self.assertNotIn("super-secret", masked["atlassian_jira_token"])
        raw = get_user_key("alice", "atlassian_jira_token")
        self.assertEqual(raw, "super-secret-jira-token-value")
        self.assertEqual(get_user_key("Alice", "atlassian_jira_token"), raw)

    def test_survives_secret_key_change(self):
        """Persisted fernet file keeps tokens readable without SECRET_KEY."""
        upsert_user_keys("carol", {"atlassian_jira_token": "jira-pat-abc-12345"})
        reset_fernet_cache_for_tests()
        os.environ["SECRET_KEY"] = "totally-different-random-secret"
        reset_fernet_cache_for_tests()
        self.assertEqual(
            get_user_key("carol", "atlassian_jira_token"),
            "jira-pat-abc-12345",
        )

    def test_skips_masked_values(self):
        upsert_user_keys("bob", {"cursor_api_key": "crsr_abcdefghijklmnop"})
        with self.assertRaises(ValueError):
            upsert_user_keys("bob", {"cursor_api_key": "crsr****mnop"})
        self.assertEqual(get_user_key("bob", "cursor_api_key"), "crsr_abcdefghijklmnop")

    def test_mask_shape(self):
        self.assertEqual(mask_secret("abcdefghij"), "abcd****ghij")
        view = get_user_keys_masked("nobody")
        self.assertEqual(view["atlassian_jira_token"], "")

    def test_login_credential_roundtrip_is_case_insensitive(self):
        store_login_credential("Swapnil.Wankhede", "secret-ldap-pass")
        self.assertEqual(get_login_credential("swapnil.wankhede"), "secret-ldap-pass")
        self.assertEqual(get_login_credential("Swapnil.Wankhede"), "secret-ldap-pass")

    def test_login_credential_survives_fernet_cache_reset(self):
        store_login_credential("alice", "ldap-password-value")
        reset_fernet_cache_for_tests()
        self.assertEqual(get_login_credential("alice"), "ldap-password-value")
        clear_login_credential("alice")
        self.assertIsNone(get_login_credential("alice"))

    def test_ai_provider_pref_and_nai_key(self):
        self.assertEqual(get_ai_provider("dave"), "cursor")
        masked = upsert_user_keys(
            "dave",
            {
                "ai_provider": "nai",
                "nai_api_key": "nai-access-key-value-1234",
                "nai_embed_api_key": "nai-embed-key-value-5678",
            },
        )
        self.assertEqual(masked["ai_provider"], "nai")
        self.assertIn("****", masked["nai_api_key"])
        self.assertIn("****", masked["nai_embed_api_key"])
        self.assertEqual(get_ai_provider("dave"), "nai")
        self.assertEqual(get_user_key("dave", "nai_api_key"), "nai-access-key-value-1234")
        self.assertEqual(get_user_key("dave", "nai_embed_api_key"), "nai-embed-key-value-5678")
        # Provider-only save (no new secrets) must succeed.
        again = upsert_user_keys("dave", {"ai_provider": "cursor"})
        self.assertEqual(again["ai_provider"], "cursor")
        self.assertEqual(get_ai_provider("dave"), "cursor")

    def test_nai_model_pref_roundtrip_and_unknown(self):
        default = "Nutanix Enterprise AI/muse-spark-816b"
        beam = "Nutanix Enterprise AI/ntnx-beam"
        self.assertEqual(get_nai_model("maya"), default)
        masked = upsert_user_keys("maya", {"nai_model": beam})
        self.assertEqual(masked["nai_model"], beam)
        self.assertEqual(get_nai_model("maya"), beam)
        self.assertEqual(get_user_keys_masked("Maya")["nai_model"], beam)
        unknown = upsert_user_keys("maya", {"nai_model": "claude-sonnet-4-5"})
        self.assertEqual(unknown["nai_model"], default)
        self.assertEqual(get_nai_model("Maya"), default)
        folded = upsert_user_keys("maya", {"nai_model": "nutanix enterprise ai/ntnx-muse-glimmer"})
        self.assertEqual(folded["nai_model"], "Nutanix Enterprise AI/ntnx-muse-glimmer")

    def test_service_token_user_overrides_env(self):
        os.environ["SOURCEGRAPH_TOKEN"] = "svc-sourcegraph"
        os.environ["JIRA_READONLY_TOKEN"] = "svc-jira-readonly"
        try:
            self.assertEqual(
                resolve_service_token("sourcegraph", username="erin"),
                "svc-sourcegraph",
            )
            upsert_user_keys("erin", {"sourcegraph_token": "user-sourcegraph-token"})
            self.assertEqual(
                resolve_service_token("sourcegraph", username="erin"),
                "user-sourcegraph-token",
            )
            self.assertEqual(
                resolve_service_token(
                    "sourcegraph", username="erin", explicit="request-token"
                ),
                "request-token",
            )
            self.assertEqual(
                resolve_service_token(
                    "sourcegraph", username="erin", explicit="sg****oken"
                ),
                "user-sourcegraph-token",
            )
            # Shared defaults are not stored on the user and stay off the masked view.
            masked = get_user_keys_masked("nobody")
            self.assertEqual(masked["sourcegraph_token"], "")
            # Write paths keep the personal Jira token; the read-only default is separate.
            self.assertIsNone(get_user_key("erin", "atlassian_jira_token"))
            self.assertEqual(
                resolve_service_token("jira_readonly", username="erin"),
                "svc-jira-readonly",
            )
        finally:
            os.environ.pop("SOURCEGRAPH_TOKEN", None)
            os.environ.pop("JIRA_READONLY_TOKEN", None)

    def test_service_token_empty_when_unset(self):
        os.environ.pop("SOURCEGRAPH_TOKEN", None)
        os.environ.pop("CONFLUENCE_TOKEN", None)
        os.environ.pop("GERRIT_HTTP_PASSWORD", None)
        self.assertEqual(resolve_service_token("sourcegraph", username="ghost"), "")
        self.assertEqual(resolve_service_token("confluence"), "")
        self.assertEqual(resolve_service_token("gerrit"), "")
        self.assertEqual(resolve_service_token("unknown-tool"), "")


if __name__ == "__main__":
    unittest.main()
