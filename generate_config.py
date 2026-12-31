import os
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request
import json
import base64
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
REQUEST_TIMEOUT_SECONDS = 30
SSL_FAILURE_MARKERS = (
    "CERTIFICATE_VERIFY_FAILED",
    "unable to get local issuer certificate",
)
SYSTEM_CA_FILES = (
    "/etc/ssl/cert.pem",
    "/etc/ssl/certs/ca-certificates.crt",
    "/etc/pki/tls/certs/ca-bundle.crt",
)

credentials_url = "https://api.nordvpn.com/v1/users/services/credentials"
recommendations_url = (
    "https://api.nordvpn.com/v1/servers/recommendations?"
    + urllib.parse.urlencode(
        {
            "filters[servers_technologies][identifier]": "wireguard_udp",
            "limit": "1",
        }
    )
)
config_template_path = SCRIPT_DIR / "wireguard_config.template"
output_config_path = SCRIPT_DIR / "wg0.conf"


def terminate_program(msg):
    print(msg)
    print("Program is terminating!")
    exit(1)


def resolve_api_token(environ=None, argv=None):
    environ = os.environ if environ is None else environ
    argv = sys.argv if argv is None else argv

    env_token = environ.get("NORDVPN_TOKEN")
    if env_token is not None and env_token.strip():
        return env_token.strip()

    if len(argv) > 1 and argv[1].strip():
        return argv[1].strip()

    return None


def extract_api_error_message(body):
    if not body:
        return None
    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        return None
    if not isinstance(payload, dict):
        return None

    errors = payload.get("errors")
    if isinstance(errors, dict):
        message = errors.get("message")
        if isinstance(message, str) and message.strip():
            return message.strip()

    message = payload.get("message")
    if isinstance(message, str) and message.strip():
        return message.strip()
    return None


def format_http_error(error):
    try:
        raw_body = error.read()
        body = raw_body.decode() if isinstance(raw_body, bytes) else str(raw_body)
    except OSError:
        body = ""

    api_message = extract_api_error_message(body)
    if api_message:
        return f"HTTP {error.code}: {api_message}"
    return f"HTTP {error.code}: request failed"


def format_url_error(error):
    reason = error.reason
    message = f"Failed to fetch data: {reason}"
    reason_text = str(reason)
    if any(marker in reason_text for marker in SSL_FAILURE_MARKERS):
        message += (
            " The local Python install may be missing CA certificates. "
            "On macOS python.org builds, run Install Certificates.command."
        )
    return message


def create_ssl_context():
    context = ssl.create_default_context()
    if context.cert_store_stats().get("x509_ca", 0) > 0:
        return context

    for cafile in SYSTEM_CA_FILES:
        try:
            context.load_verify_locations(cafile=cafile)
        except (OSError, ssl.SSLError):
            continue
        if context.cert_store_stats().get("x509_ca", 0) > 0:
            break
    return context


def fetch_data(url, headers):
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(
            request,
            timeout=REQUEST_TIMEOUT_SECONDS,
            context=create_ssl_context(),
        ) as response:
            data = response.read()
            return json.loads(data.decode())
    except urllib.error.HTTPError as error:
        terminate_program(format_http_error(error))
    except urllib.error.URLError as error:
        terminate_program(format_url_error(error))
    except json.JSONDecodeError:
        terminate_program("Failed to parse API response as JSON.")
    except TimeoutError:
        terminate_program("Request timed out while contacting the NordVPN API.")
    except OSError as error:
        terminate_program(f"Failed to fetch data: {error}")


def parse_credentials(payload):
    if not isinstance(payload, dict):
        terminate_program("Credentials response has an unexpected shape.")

    private_key = payload.get("nordlynx_private_key")
    if not private_key:
        terminate_program("Credentials failed to retrieve.")
    return private_key


def parse_recommended_server(payload):
    if not isinstance(payload, list):
        terminate_program("Recommendations response has an unexpected shape.")
    if not payload:
        terminate_program("No recommended servers were returned.")

    server = payload[0]
    if not isinstance(server, dict):
        terminate_program("Recommended server response has an unexpected shape.")

    server_name = server.get("name")
    server_ip = server.get("station")
    technologies = server.get("technologies")
    if not server_name:
        terminate_program("Recommended server is missing a name.")
    if not server_ip:
        terminate_program("Recommended server is missing a station address.")
    if not isinstance(technologies, list):
        terminate_program("Recommended server is missing technologies.")

    wireguard_technology = next(
        (
            tech
            for tech in technologies
            if isinstance(tech, dict) and tech.get("identifier") == "wireguard_udp"
        ),
        None,
    )
    if not wireguard_technology:
        terminate_program("WireGuard UDP not supported by the server.")

    metadata = wireguard_technology.get("metadata")
    if not isinstance(metadata, list):
        terminate_program("WireGuard UDP technology is missing metadata.")

    public_key = next(
        (
            item.get("value")
            for item in metadata
            if isinstance(item, dict) and item.get("name") == "public_key"
        ),
        None,
    )
    if not public_key:
        terminate_program("Public key not found in WireGuard UDP technology.")

    return {
        "name": server_name,
        "station": server_ip,
        "public_key": public_key,
    }


def main():
    api_token = resolve_api_token()
    if not api_token:
        print(
            "ERROR: NordVPN token is missing or empty. "
            "Set NORDVPN_TOKEN or pass the token as an argument."
        )
        exit(1)

    encoded_token = base64.b64encode(f"token:{api_token}".encode()).decode()
    auth_headers = {"Authorization": f"Basic {encoded_token}"}

    credentials_response = fetch_data(credentials_url, auth_headers)
    private_key = parse_credentials(credentials_response)
    print("Successfully retrieved the private key from NordVPN.")

    recommended_server_response = fetch_data(recommendations_url, {})
    server = parse_recommended_server(recommended_server_response)
    server_name = server["name"]
    server_ip = server["station"]
    public_key = server["public_key"]

    try:
        with open(config_template_path, "r") as file:
            config_template = file.read()
    except OSError as error:
        terminate_program(f"Failed to read WireGuard template: {error}")

    config = config_template.format(
        private_key=private_key, public_key=public_key, server_ip=server_ip
    )

    fd = os.open(
        output_config_path,
        os.O_WRONLY | os.O_CREAT | os.O_TRUNC,
        0o600,
    )
    with os.fdopen(fd, "w") as file:
        file.write(config)
    os.chmod(output_config_path, 0o600)

    print(f"Successfully created a WireGuard config for server: {server_name}")


if __name__ == "__main__":
    main()
