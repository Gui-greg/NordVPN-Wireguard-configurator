import io
import json
import os
import ssl
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError, URLError

import generate_config


SECRET_TOKEN = "super-secret-token-value"
SECRET_PRIVATE_KEY = "super-secret-private-key-value"
SECRET_USERNAME = "super-secret-username"
SECRET_PASSWORD = "super-secret-password"


def _http_error(status, body, url="https://api.nordvpn.com/v1/users/services/credentials"):
    payload = body if isinstance(body, bytes) else body.encode()
    return HTTPError(url, status, "Error", hdrs=None, fp=io.BytesIO(payload))


def _valid_server():
    return {
        "name": "Hungary #1",
        "station": "1.2.3.4",
        "technologies": [
            {
                "identifier": "wireguard_udp",
                "metadata": [{"name": "public_key", "value": "server-public-key"}],
            }
        ],
    }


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


class ScriptPathTests(unittest.TestCase):
    def test_template_and_output_paths_resolve_from_script_directory(self):
        script_dir = Path(generate_config.__file__).resolve().parent
        template_path = Path(generate_config.config_template_path)
        output_path = Path(generate_config.output_config_path)

        self.assertTrue(template_path.is_absolute())
        self.assertTrue(output_path.is_absolute())
        self.assertEqual(template_path, script_dir / "wireguard_config.template")
        self.assertEqual(output_path, script_dir / "wg0.conf")
        self.assertTrue(template_path.is_file())
        self.assertEqual(script_dir, Path(__file__).resolve().parent)


class PayloadShapeTests(unittest.TestCase):
    def _assert_clean_failure(self, helper, payload):
        with self.assertRaises(SystemExit) as raised:
            with patch("sys.stdout", new_callable=io.StringIO) as stdout:
                helper(payload)
        self.assertEqual(raised.exception.code, 1)
        output = stdout.getvalue()
        self.assertTrue(output.strip())
        self.assertNotIn("Traceback", output)
        self.assertNotIn(SECRET_PRIVATE_KEY, output)
        self.assertNotIn(SECRET_TOKEN, output)
        return output

    def test_empty_recommendations_terminate_cleanly(self):
        output = self._assert_clean_failure(
            generate_config.parse_recommended_server, []
        )
        self.assertIn("recommend", output.lower())

    def test_non_list_recommendations_terminate_cleanly(self):
        self._assert_clean_failure(
            generate_config.parse_recommended_server, {"name": "Hungary #1"}
        )

    def test_missing_server_name_terminates_cleanly(self):
        server = _valid_server()
        del server["name"]
        self._assert_clean_failure(generate_config.parse_recommended_server, [server])

    def test_missing_station_terminates_cleanly(self):
        server = _valid_server()
        del server["station"]
        self._assert_clean_failure(generate_config.parse_recommended_server, [server])

    def test_missing_technologies_terminates_cleanly(self):
        server = _valid_server()
        del server["technologies"]
        self._assert_clean_failure(generate_config.parse_recommended_server, [server])

    def test_missing_metadata_terminates_cleanly(self):
        server = _valid_server()
        del server["technologies"][0]["metadata"]
        self._assert_clean_failure(generate_config.parse_recommended_server, [server])

    def test_missing_public_key_terminates_cleanly(self):
        server = _valid_server()
        server["technologies"][0]["metadata"] = [{"name": "other", "value": "x"}]
        self._assert_clean_failure(generate_config.parse_recommended_server, [server])

    def test_valid_recommendation_returns_server_fields(self):
        parsed = generate_config.parse_recommended_server([_valid_server()])
        self.assertEqual(parsed["name"], "Hungary #1")
        self.assertEqual(parsed["station"], "1.2.3.4")
        self.assertEqual(parsed["public_key"], "server-public-key")

    def test_non_dict_credentials_terminate_cleanly(self):
        self._assert_clean_failure(
            generate_config.parse_credentials, ["not", "a", "dict"]
        )

    def test_missing_private_key_terminates_without_printing_body(self):
        payload = {
            "username": SECRET_USERNAME,
            "password": SECRET_PASSWORD,
            "nordlynx_private_key": "",
        }
        output = self._assert_clean_failure(generate_config.parse_credentials, payload)
        self.assertNotIn(SECRET_USERNAME, output)
        self.assertNotIn(SECRET_PASSWORD, output)
        self.assertNotIn(str(payload), output)

    def test_valid_credentials_return_private_key(self):
        private_key = generate_config.parse_credentials(
            {"nordlynx_private_key": SECRET_PRIVATE_KEY}
        )
        self.assertEqual(private_key, SECRET_PRIVATE_KEY)


class HttpErrorFormattingTests(unittest.TestCase):
    def test_http_error_includes_status_and_api_message(self):
        error = _http_error(
            401,
            json.dumps({"errors": {"message": "Unauthorized", "code": 101301}}),
        )
        message = generate_config.format_http_error(error)
        self.assertIn("401", message)
        self.assertIn("Unauthorized", message)

    def test_http_error_does_not_include_secrets(self):
        error = _http_error(
            401,
            json.dumps(
                {
                    "errors": {"message": "Unauthorized", "code": 101301},
                    "token": SECRET_TOKEN,
                    "nordlynx_private_key": SECRET_PRIVATE_KEY,
                    "username": SECRET_USERNAME,
                    "password": SECRET_PASSWORD,
                }
            ),
        )
        message = generate_config.format_http_error(error)
        self.assertIn("401", message)
        self.assertIn("Unauthorized", message)
        self.assertNotIn(SECRET_TOKEN, message)
        self.assertNotIn(SECRET_PRIVATE_KEY, message)
        self.assertNotIn(SECRET_USERNAME, message)
        self.assertNotIn(SECRET_PASSWORD, message)

    def test_ssl_verify_failure_includes_ca_hint(self):
        error = URLError(
            "[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: "
            "unable to get local issuer certificate"
        )
        message = generate_config.format_url_error(error)
        self.assertIn("CERTIFICATE_VERIFY_FAILED", message)
        self.assertIn("CA", message)


class SslContextTests(unittest.TestCase):
    def test_empty_ca_store_loads_system_certificates_without_disabling_verify(self):
        empty = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        empty.verify_mode = ssl.CERT_REQUIRED
        empty.check_hostname = True
        self.assertEqual(empty.cert_store_stats()["x509_ca"], 0)

        system_ca_files = [
            path
            for path in generate_config.SYSTEM_CA_FILES
            if os.path.isfile(path)
        ]
        if not system_ca_files:
            self.skipTest("No system CA bundle is available")

        with patch(
            "generate_config.ssl.create_default_context", return_value=empty
        ):
            context = generate_config.create_ssl_context()

        self.assertGreater(context.cert_store_stats()["x509_ca"], 0)
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(context.check_hostname)

    def test_default_context_keeps_tls_verification_enabled(self):
        context = generate_config.create_ssl_context()
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(context.check_hostname)
        self.assertNotEqual(context.verify_mode, ssl.CERT_NONE)


class FetchDataTests(unittest.TestCase):
    def test_urlopen_uses_30_second_timeout(self):
        response = MagicMock()
        response.read.return_value = json.dumps({"ok": True}).encode()
        response.__enter__.return_value = response
        response.__exit__.return_value = False

        with patch(
            "generate_config.urllib.request.urlopen", return_value=response
        ) as urlopen:
            payload = generate_config.fetch_data("https://example.invalid", {})

        self.assertEqual(payload, {"ok": True})
        urlopen.assert_called_once()
        _args, kwargs = urlopen.call_args
        timeout = kwargs.get("timeout")
        if timeout is None and len(_args) > 1:
            timeout = _args[1]
        self.assertEqual(timeout, 30)

    def test_urlopen_uses_verifying_ssl_context(self):
        response = MagicMock()
        response.read.return_value = json.dumps({"ok": True}).encode()
        response.__enter__.return_value = response
        response.__exit__.return_value = False

        with patch(
            "generate_config.urllib.request.urlopen", return_value=response
        ) as urlopen:
            generate_config.fetch_data("https://example.invalid", {})

        _args, kwargs = urlopen.call_args
        context = kwargs.get("context")
        self.assertIsNotNone(context)
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(context.check_hostname)

    def test_http_error_terminates_with_status_and_message(self):
        error = _http_error(
            401,
            json.dumps({"errors": {"message": "Unauthorized", "code": 101301}}),
        )
        with patch("generate_config.urllib.request.urlopen", side_effect=error):
            with self.assertRaises(SystemExit) as raised:
                with patch("sys.stdout", new_callable=io.StringIO) as stdout:
                    generate_config.fetch_data(
                        "https://api.nordvpn.com/v1/users/services/credentials",
                        {"Authorization": f"Basic {SECRET_TOKEN}"},
                    )
        self.assertEqual(raised.exception.code, 1)
        output = stdout.getvalue()
        self.assertIn("401", output)
        self.assertIn("Unauthorized", output)
        self.assertNotIn(SECRET_TOKEN, output)
        self.assertNotIn("Traceback", output)

    def test_invalid_json_terminates_cleanly(self):
        response = MagicMock()
        response.read.return_value = b"not-json"
        response.__enter__.return_value = response
        response.__exit__.return_value = False

        with patch("generate_config.urllib.request.urlopen", return_value=response):
            with self.assertRaises(SystemExit) as raised:
                with patch("sys.stdout", new_callable=io.StringIO) as stdout:
                    generate_config.fetch_data("https://example.invalid", {})
        self.assertEqual(raised.exception.code, 1)
        self.assertNotIn("Traceback", stdout.getvalue())
        self.assertTrue(stdout.getvalue().strip())

    def test_timeout_terminates_cleanly(self):
        with patch(
            "generate_config.urllib.request.urlopen",
            side_effect=TimeoutError("timed out"),
        ):
            with self.assertRaises(SystemExit) as raised:
                with patch("sys.stdout", new_callable=io.StringIO) as stdout:
                    generate_config.fetch_data("https://example.invalid", {})
        self.assertEqual(raised.exception.code, 1)
        self.assertNotIn("Traceback", stdout.getvalue())
        self.assertTrue(stdout.getvalue().strip())


if __name__ == "__main__":
    unittest.main()
