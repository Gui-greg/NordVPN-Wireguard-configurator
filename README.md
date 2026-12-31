# Unofficial NordVPN WireGuard Config Generator

This is an unofficial helper that builds a WireGuard/NordLynx `wg0.conf` from a NordVPN access token and NordVPN APIs.

NordVPN now also offers official WireGuard config downloads from Nord Account: log in, open **NordVPN**, go to **Advanced settings**, choose **Set up NordVPN manually**, pick a server, select **WireGuard**, then **Download config**.

This script is still useful when you want token-based generation without clicking through the account UI.

## Prerequisites

- Python 3 (standard library only; no pip packages)
- Bash
- An active NordVPN subscription
- A NordVPN access token

## Installation

Clone the repository and change into it:

```bash
git clone https://github.com/gui-greg/nordvpn-wireguard-configurator.git
cd nordvpn-wireguard-configurator
```

`run.sh` and `generate_config.py` are already executable in git. If needed:

```bash
chmod +x run.sh
```

## Usage

```bash
./run.sh
```

The scripts resolve their own directory, so `run.sh` can also be started from another working directory.

The script:

1. Finds Python 3
2. Prompts for the NordVPN access token with hidden input
3. Fetches the account NordLynx private key and one recommended WireGuard UDP server for the current connection/location
4. Writes `wg0.conf`

## Keys

The script does not generate a local key pair.

- The private key comes from the NordVPN account (`nordlynx_private_key`).
- The peer public key comes from the chosen server.

## Server selection

The script requests one recommended `wireguard_udp` server. There is no country or hostname picker. The recommendation follows the current public IP/location.

## Output

`wg0.conf` is written in the repo directory from `wireguard_config.template`. The current template uses:

- Address: `10.5.0.2/32`
- DNS: `103.86.96.100, 103.86.99.100`
- MTU: `1420`
- Endpoint port: `51820`
- AllowedIPs: `0.0.0.0/0, ::/0`
- PersistentKeepalive: `25`

## Security

`wg0.conf` contains a private key. It is gitignored and written with mode `0600`. Do not commit or share it.

Token input is hidden. The token is passed to Python through the `NORDVPN_TOKEN` environment variable.

## Obtaining a NordVPN access token

1. Open [Nord Account access tokens](https://my.nordaccount.com/dashboard/nordvpn/access-tokens/).
2. Go to **Nord Account** → **NordVPN** → **Advanced settings** → **Get access token**.
3. Verify your email if prompted.
4. Click **Generate new token**.
5. Choose a 30-day token or a non-expiring token.
6. Click **Generate token**.
7. Copy the token immediately. It is shown only once.

## Troubleshooting

On macOS, `CERTIFICATE_VERIFY_FAILED` usually means the Python install is missing CA certificates. python.org builds often ship an empty OpenSSL store, so the generator loads the system bundle at `/etc/ssl/cert.pem` when that happens. TLS verification stays enabled. If a request still fails, run the python.org **Install Certificates** command or use Homebrew Python.

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE).

## Support

If this script was beneficial and saved you time, consider supporting me with a coffee

https://www.paypal.com/donate/?hosted_button_id=ED85ESV6EDWV4
