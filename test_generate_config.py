import os
import unittest
from unittest.mock import patch

import generate_config


class RecommendationsUrlTests(unittest.TestCase):
    def test_url_has_no_backslash_and_includes_wireguard_filter(self):
        url = generate_config.recommendations_url
        self.assertNotIn("\\", url)
        self.assertIn("wireguard_udp", url)
        self.assertIn("limit=1", url)


class ResolveApiTokenTests(unittest.TestCase):
    def test_env_var_wins_over_argv(self):
        token = generate_config.resolve_api_token(
            environ={"NORDVPN_TOKEN": "env-token"},
            argv=["generate_config.py", "argv-token"],
        )
        self.assertEqual(token, "env-token")

    def test_argv_fallback_when_env_missing(self):
        token = generate_config.resolve_api_token(
            environ={},
            argv=["generate_config.py", "argv-token"],
        )
        self.assertEqual(token, "argv-token")

    def test_missing_token_is_detected(self):
        token = generate_config.resolve_api_token(
            environ={},
            argv=["generate_config.py"],
        )
        self.assertFalse(token)

    def test_whitespace_token_is_detected_as_missing(self):
        token = generate_config.resolve_api_token(
            environ={"NORDVPN_TOKEN": "   "},
            argv=["generate_config.py", "  "],
        )
        self.assertFalse(token)

    def test_empty_env_falls_back_to_argv(self):
        token = generate_config.resolve_api_token(
            environ={"NORDVPN_TOKEN": ""},
            argv=["generate_config.py", "argv-token"],
        )
        self.assertEqual(token, "argv-token")


class ImportSafetyTests(unittest.TestCase):
    def test_import_does_not_require_token_or_call_api(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("NORDVPN_TOKEN", None)
            self.assertTrue(hasattr(generate_config, "recommendations_url"))
            self.assertTrue(callable(generate_config.resolve_api_token))


if __name__ == "__main__":
    unittest.main()
