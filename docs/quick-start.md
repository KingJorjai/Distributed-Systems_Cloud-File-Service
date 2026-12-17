# Quick Start

Looking for a ready-to-run kit? Download
[CloudFS-Offline-0.11.12-linux-x64.zip](https://github.com/KingJorjai/Distributed-Systems_Cloud-File-Service/releases/download/v0.11.12/CloudFS-Offline-0.11.12-linux-x64.zip)
(13.5 MB, Ubuntu 22.04 x64) or see the [Offline Kit](offline-kit.md) and the
[Installation guide](installation.md). This page covers running from source.

## Requirements

- Python 3.10 or newer.
- A virtual environment.
- A local TCP port available for the server.
- A TLS certificate and key.

## Desktop client

Download the client GUI bundle for your OS, extract it, and run
`cloud-file-client-gui` (or `cloud-file-client-gui.exe`). The first-run wizard
asks for the server, optional CA, local folder, and registration/login. The GUI
starts the background daemon and can be closed to the system tray.

See [Desktop Client](gui.md) for autostart, tray behavior, and CLI control.

## Install from source

From the repository root:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip install -r requirements-dev.txt
```

The second requirements file is needed for the development certificate
generator and the documentation tooling.

## Create development certificates

```sh
python scripts/generate_dev_cert.py --output certs
export TLS_CERT_FILE=certs/server.crt
export TLS_KEY_FILE=certs/server.key
export CLIENT_TLS_CA_FILE=certs/ca.crt
```

## Start the server

In the first terminal:

```sh
source .venv/bin/activate
cp config.toml.example config.toml
export TLS_CERT_FILE=certs/server.crt
export TLS_KEY_FILE=certs/server.key
export APP_PASSWORD_SAR='set-a-local-password'
export APP_PASSWORD_SZA='set-another-local-password'
python serv_fich_multithread.py
```

Without `config.toml`, the server and client resolve their paths against
`~/.config/cloudfs` instead of `./files` and `./client_files`.

The server listens on port `50012` by default. It refuses plaintext
connections.

## Start the client

In a second terminal:

```sh
source .venv/bin/activate
export CLIENT_TLS_CA_FILE=certs/ca.crt
python cli_fich.py
```

`cli_fich.py` starts an interactive session (it asks for the username and
password; server, port and folder come from `config.toml` or environment
variables) or runs a single command such as `python cli_fich.py status`.
See [Desktop Client](gui.md) for the GUI and daemon workflow. The default
local folder is `client_files`.

## Register an account

Use the desktop client to register interactively, or the protocol:

```text
REGIalice?password123
USERalice
PASSpassword123
```

Send the lines over a TLS connection (for example with
`openssl s_client`) terminated by CRLF. Passwords must be at least 8
characters (`auth.py`). Registration is controlled by the replicated setting, initialized from
`ALLOW_REGISTRATION`.

## Verify synchronization

1. Authenticate with a registered account or one of the bootstrap passwords.
2. Create or edit a file in `client_files`.
3. Wait briefly for the file to stabilize.
4. Check the corresponding file under `files/<user>/` on the server.

Restarting the client reconciles both sides. Files created or modified on the
server are downloaded, tombstones remove local copies, and concurrent edits
produce conflict copies on both sides.

The anonymous user can download known files but cannot upload, create
directories, share files, or delete files. `SYNC` returns the manifest of
owned and shared files for authenticated users; `anonimous` receives an empty
manifest.
