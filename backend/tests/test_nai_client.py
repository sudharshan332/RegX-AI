"""Unit tests for NAI client helpers (no live network)."""
import os
import unittest
from unittest.mock import patch

import nai_client


class TestNaiClient(unittest.TestCase):
    def test_resolve_model_catalog_and_legacy_fallback(self):
        beam = "Nutanix Enterprise AI/ntnx-beam"
        default = "nemotron3-fp4-uni"
        self.assertEqual(nai_client.resolve_model(beam), beam)
        self.assertEqual(nai_client.resolve_model(beam.upper()), beam)
        self.assertEqual(nai_client.resolve_model(None), default)
        self.assertEqual(nai_client.resolve_model("hack-reason"), default)
        self.assertEqual(nai_client.resolve_model("nemotron-3-fp4-04"), default)
        self.assertEqual(nai_client.resolve_model("claude-sonnet-4-5"), default)
        self.assertEqual(nai_client.reasoning_request_model(beam), default)

    @patch("user_keys.get_nai_model", return_value="Nutanix Enterprise AI/ntnx-muse-spark")
    def test_resolve_model_uses_saved_preference(self, _mock_get):
        self.assertEqual(
            nai_client.resolve_model("hack-reason", username="dave"),
            "Nutanix Enterprise AI/ntnx-muse-spark",
        )
        self.assertEqual(
            nai_client.resolve_model("Nutanix Enterprise AI/ntnx-beam", username="dave"),
            "Nutanix Enterprise AI/ntnx-beam",
        )

    @patch("user_keys.get_user_key", return_value="user-settings-token")
    def test_resolve_api_key_prefers_env_over_user_settings(self, _mock_user):
        with patch.dict(os.environ, {"NAI_Reasoning_API_KEY": "env-reason-token"}, clear=False):
            self.assertEqual(
                nai_client.resolve_api_key(username="sudharshan.musali", purpose="chat"),
                "env-reason-token",
            )
        with patch.dict(
            os.environ,
            {
                "NAI_REASONING_API_KEY": "",
                "NAI_Reasoning_API_KEY": "",
                "NAI_API_KEY": "",
                "AI_API_KEY": "",
            },
            clear=False,
        ):
            self.assertEqual(
                nai_client.resolve_api_key(username="sudharshan.musali", purpose="chat"),
                "user-settings-token",
            )

    def test_env_key_names(self):
        with unittest.mock.patch.dict(
            os.environ,
            {"NAI_Reasoning_API_KEY": "reason-token", "NAI_API_KEY": "legacy"},
            clear=False,
        ):
            self.assertEqual(nai_client.env_api_key(), "reason-token")
        with unittest.mock.patch.dict(
            os.environ,
            {"NAI_Embedding_API_KEY": "embed-token", "NAI_Reasoning_API_KEY": "reason-token"},
            clear=False,
        ):
            self.assertEqual(nai_client.env_embed_api_key(), "embed-token")

    def test_sanitize_api_key_strips_bearer_and_quotes(self):
        self.assertEqual(
            nai_client.sanitize_api_key('Bearer  abc-123 '),
            "abc-123",
        )
        self.assertEqual(nai_client.sanitize_api_key('"abc-123"'), "abc-123")
        self.assertEqual(nai_client.sanitize_api_key("crsr****mnop"), "")

    def test_access_key_format_error_detects_truncated_uuid(self):
        full = "4f990cff-bbcc-4d15-aa19-9436ce3b8308"
        short = full[:-1]
        self.assertEqual(nai_client.access_key_format_error(full), "")
        message = nai_client.access_key_format_error(short)
        self.assertIn("8-4-4-4-11", message)
        self.assertIn("NAI_Reasoning_API_KEY", message)

    def test_looks_like_key_name(self):
        self.assertTrue(nai_client.looks_like_key_name("CDP-DPRO-5192-AINTNX-1047"))
        self.assertFalse(nai_client.looks_like_key_name("4f990cff-bbcc-4d15-aa19-9436ce3b8308"))

    def test_cosine_similarity(self):
        self.assertAlmostEqual(nai_client.cosine_similarity([1, 0], [1, 0]), 1.0)
        self.assertAlmostEqual(nai_client.cosine_similarity([1, 0], [0, 1]), 0.0)

    def test_parse_json_object(self):
        self.assertEqual(
            nai_client.parse_json_object('{"root_cause": "x", "classification": "Test Issue"}'),
            {"root_cause": "x", "classification": "Test Issue"},
        )
        self.assertEqual(
            nai_client.parse_json_object('noise ```json\n{"a": 1}\n```'),
            {"a": 1},
        )

    @patch.object(nai_client, "chat_completions")
    def test_chat_text(self, mock_chat):
        mock_chat.return_value = {
            "choices": [{"message": {"content": " hello "}}],
        }
        self.assertEqual(
            nai_client.chat_text("sys", "user", api_key="test-key"),
            "hello",
        )
        args, kwargs = mock_chat.call_args
        self.assertEqual(kwargs["api_key"], "test-key")
        self.assertEqual(args[0][0]["role"], "system")

    @patch.object(nai_client, "_validate_embed_key")
    @patch.object(nai_client, "_validate_chat_key")
    def test_validate_api_key_reports_both(self, mock_chat, mock_embed):
        mock_chat.return_value = {"valid": False, "message": "Unauthorized on Reasoning"}
        mock_embed.return_value = {"valid": True, "message": "Embedding OK"}
        result = nai_client.validate_api_key("chat-key", embed_api_key="embed-key")
        self.assertFalse(result["valid"])
        self.assertIn("Reasoning:", result["message"])
        self.assertIn("Embedding:", result["message"])
        self.assertTrue(result["embedding"]["valid"])
        # Embed validated first, then chat (and retry with embed key).
        self.assertGreaterEqual(mock_embed.call_count, 1)
        self.assertGreaterEqual(mock_chat.call_count, 1)

    def test_headers_both_style_includes_authorization(self):
        headers = nai_client._headers("abc-123", auth_style="both")
        self.assertEqual(headers.get("Authorization"), "Bearer abc-123")
        self.assertEqual(headers.get("api-key"), "abc-123")

    def test_gateway_model_id_strips_catalog_prefix(self):
        self.assertEqual(
            nai_client.gateway_model_id("Nutanix Enterprise AI/ntnx-nemotron3-super"),
            "ntnx-nemotron3-super",
        )
        self.assertEqual(nai_client.gateway_model_id("ntnx-beam"), "ntnx-beam")
        names = nai_client.catalog_gateway_models("Nutanix Enterprise AI/ntnx-beam")
        self.assertEqual(names[0], "ntnx-beam")
        self.assertIn("muse-spark-816b", names)
        self.assertEqual(len(names), len(set(names)))

    @patch.object(nai_client, "_post_with_failover")
    def test_chat_completions_sends_unified_endpoint_name(self, mock_post):
        mock_post.return_value = {"choices": [{"message": {"content": "ok"}}]}
        nai_client.chat_completions(
            [{"role": "user", "content": "hi"}],
            model="Nutanix Enterprise AI/ntnx-nemotron3-super",
            api_key="4f990cff-bbcc-4d15-aa19-9436ce3b8308",
            max_tokens=None,
        )
        payload = mock_post.call_args[0][1]
        self.assertEqual(payload["model"], "nemotron3-fp4-uni")
        self.assertNotIn("max_tokens", payload)

    @patch.object(nai_client, "_probe_corp_chat")
    def test_validate_chat_key_uses_nemotron_model(self, mock_probe):
        mock_probe.return_value = {"choices": [{"message": {"content": "hello"}}]}
        result = nai_client._validate_chat_key(
            "4f990cff-bbcc-4d15-aa19-9436ce3b8308",
            model="Nutanix Enterprise AI/ntnx-nemotron3-super",
        )
        self.assertTrue(result["valid"])
        self.assertEqual(result["model"], "nemotron3-fp4-uni")
        self.assertEqual(mock_probe.call_count, 1)
        self.assertEqual(mock_probe.call_args[0][1], "nemotron3-fp4-uni")

    @patch.object(nai_client, "_probe_corp_chat")
    def test_validate_chat_key_tries_catalog_endpoints_on_multi_endpoint_401(self, mock_probe):
        """When the saved model fails with a multi-endpoint 401, try other catalog models."""
        default_key = "4f990cff-bbcc-4d15-aa19-9436ce3b8308"
        # First call (nemotron3-fp4-uni) → 401 multi-endpoint; second (ntnx-beam) → ok.
        multi_endpoint_error = nai_client.NaiError(
            "NAI HTTP 401: failed to validate API Key against multi-endpoint types",
            status=401,
            body='{"error":{"code":"401","message":"failed to validate API Key against multi-endpoint types"}}',
        )

        def side_effect(_key, model_name, timeout=45):
            if model_name == "nemotron3-fp4-uni":
                raise multi_endpoint_error
            return {"choices": [{"message": {"content": "hello"}}]}

        mock_probe.side_effect = side_effect
        result = nai_client._validate_chat_key(default_key, model=default_key)

        self.assertTrue(result["valid"])
        # Should have tried at least 2 endpoints (nemotron3-fp4-uni, then a catalog model).
        self.assertGreaterEqual(mock_probe.call_count, 2)
        # The first attempt was the default model.
        self.assertEqual(mock_probe.call_args_list[0][0][1], "nemotron3-fp4-uni")
        # The successful attempt was a different catalog endpoint.
        self.assertNotEqual(mock_probe.call_args[0][1], "nemotron3-fp4-uni")

    def test_chat_base_candidates_corp_first(self):
        nai_client._WORKING_EMBED["base"] = (
            "https://nai-dre.beta.p10y.ntnxdpro.com/enterpriseai/v1"
        )
        nai_client._WORKING_CHAT["base"] = ""
        bases = nai_client._chat_base_candidates()
        self.assertTrue(bases[0].startswith("https://nai-dre.corp."))
        self.assertIn("/gateway/v1", bases[0])
        # Beta must not be preferred just because embeddings authenticated there.
        self.assertNotIn("nai-dre.beta.", bases[0])


if __name__ == "__main__":
    unittest.main()
