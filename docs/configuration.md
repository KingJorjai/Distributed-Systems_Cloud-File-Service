# Configuration

The desktop client and CLI load settings from the standard per-user
configuration directory:

- Windows: `%APPDATA%\CloudFileService\config.toml`
- Linux: `$XDG_CONFIG_HOME/cloudfs/config.toml` or `~/.config/cloudfs/config.toml`

In the offline kit the client reads `config/client.toml` next to the binary
instead. `CONFIG_FILE` overrides the path. A local `config.toml` can still be
used for development. The GUI writes the standard per-user file (not the kit
file).

Configuration is discovered in this order:

1. `--config <path>` (or `CONFIG_FILE`).
2. `config/server.toml` or `config/client.toml` in the current directory.
3. `config.toml` in the current directory.
4. The standard per-user path above.

Configuration precedence is:

1. Environment variables.
2. Values in `config.toml`.
3. Built-in defaults.

## Application file

```toml
[client]
server = "localhost"
port = 50012
local_path = "client_files"
tls_ca_file = ""
tls_server_name = ""
state_dir = ""
peers = ""

[server]
host = ""
port = 50012
files_path = "files"
tls_cert_file = "certs/server.crt"
tls_key_file = "certs/server.key"
tls_ca_file = "certs/ca.crt"
registration_enabled = true
max_file_size = 10485760
space_margin = 52428800
```

## Client options

`cli_fich.py` is a command-line frontend over the daemon's IPC socket. Run it
with no arguments for an interactive session, or with a single action:

```sh
python cli_fich.py [status | login <user> | shares | ...]
```

Configuration comes from `config.toml` (see `CLIENT_*` keys) plus these
environment variables:

| Variable | Meaning |
| --- | --- |
| `CLIENT_SERVER` | Server hostname or IP address. |
| `CLIENT_PORT` | Server TCP port. |
| `CLIENT_LOCAL_PATH` | Folder watched by the automatic synchronizer. |
| `CLIENT_PEERS` | Comma-separated `host:port` bootstrap seeds. |
| `CLIENT_TLS_CA_FILE` | CA bundle (empty = system store). |
| `CLIENT_TLS_SERVER_NAME` | TLS SNI name (empty when endpoints differ). |
| `CLIENT_STATE_DIR` | Override the durable state directory. |

`CLIENT_PEERS` is a comma-separated `host:port` list used as bootstrap seeds.
The client asks `PRIM` for the current primary and redirects if necessary. Leave
`CLIENT_TLS_SERVER_NAME` empty when the endpoints use different hostnames.

- `CLIENT_TLS_CA_FILE` empty means “use the operating system CA store”. Set it
  to the generated `ca.crt` when using a development certificate.
- `CLIENT_TLS_SERVER_NAME` overrides the hostname used for certificate
  verification. Usually it is empty and the server host is used.
- `CLIENT_STATE_DIR` overrides the platform-specific state directory.

## Server settings

`serv_fich_multithread.py` uses:

| Setting | Default | Description |
| --- | --- | --- |
| `SERVER_HOST` | all interfaces | Listening address. |
| `SERVER_PORT` | `50012` | Listening TCP port. |
| `SERVER_FILES_PATH` | `files` | Root storage directory. |
| `TLS_CERT_FILE` | `certs/server.crt` | PEM server certificate. |
| `TLS_KEY_FILE` | `certs/server.key` | PEM private key. |
| `TLS_CA_FILE` | `certs/ca.crt` | CA used for replication and private-CA client trust. |
| `ALLOW_REGISTRATION` | `true` | Enables `REGI`. |
| `SERVER_ID` | `server1` | Cluster identity. |
| `SERVER_ROLE` | `primary` | `primary` or `secondary`. |
| `SERVER_PEERS` | empty | Comma-separated `id@host:port` replication peers. |
| `SERVER_PRIMARY` | empty | Primary address used by a secondary. |
| `SERVER_REPLICATION_HOST` | same as host | Replication listener address. |
| `SERVER_REPLICATION_PORT` | `60012` | Replication listener port. |
| `SERVER_CLIENT_ADDRESSES` | empty | `id@host:port,...` client endpoints used by `PRIM`. |
| `SERVER_ADMIN_ENABLED` | `false` | Enables the HTTPS admin panel. |
| `SERVER_ADMIN_HOST` | `127.0.0.1` | Admin listener address. |
| `SERVER_ADMIN_PORT` | `50080` | Admin HTTPS port. |
| `SERVER_ADMIN_ADDRESSES` | empty | `id@host:port,...` admin URLs for primary redirects. |
| `ALLOW_ADMIN_FAILOVER` | `false` | Enables the demo step-down button. |
| `ADMIN_SESSION_TIMEOUT` | `3600` | Admin session lifetime in seconds. |
| `CLUSTER_TOKEN` | empty | Shared cluster handshake token. |
| `SERVER_TERM` | `1` | Initial replication term. |
| `REPLICATION_TIMEOUT` | `2.0` | Per-peer ACK timeout in seconds. |
| `HEARTBEAT_INTERVAL` | `0.5` | Leader heartbeat interval in seconds. |
| `FAILURE_TIMEOUT` | `2.0` | Time without heartbeat before election. |
| `ELECTION_TIMEOUT` | `1.0` | Base election retry interval. |
| `MAX_FILE_SIZE` | 10 MiB | Maximum upload size. |
| `SPACE_MARGIN` | 50 MiB | Required free-space margin. |

The defaults above apply when a value is absent from the configuration file.
`cloudfs setup` writes explicit ports instead: every server takes three
consecutive ports from `--base-port` (default 50000) — client, replication,
admin — and the next node takes the next three, so generated ports stay inside
50000-50100. `setup` also writes `admin_host`; it defaults to `127.0.0.1` and
`--admin-host 0.0.0.0` exposes the panel.

When a configuration file is requested explicitly (`--config` or
`CONFIG_FILE`) and does not exist, loading fails with the path and the current
directory instead of falling back to the defaults above.

### Replication example

Primary (generated by `setup --cluster ...` with the default base port):

```toml
[server]
server_id = "server1"
role = "primary"
port = 50000
replication_port = 50001
admin_port = 50002
peers = "server2@server2:50004,server3@server3:50007"
client_addresses = "server1@server1:50000,server2@server2:50003,server3@server3:50006"
admin_addresses = "server1@server1:50002,server2@server2:50005,server3@server3:50008"
cluster_token = "change-me"
```

Secondary:

```toml
[server]
server_id = "server2"
role = "secondary"
port = 50003
replication_port = 50004
admin_port = 50005
peers = "server1@server1:50001,server3@server3:50007"
client_addresses = "server1@server1:50000,server2@server2:50003,server3@server3:50006"
admin_addresses = "server1@server1:50002,server2@server2:50005,server3@server3:50008"
cluster_token = "change-me"
```

The replication listener requires mutual TLS. The server certificate and key are
also used as the client certificate when connecting to peers; the cluster CA is
`TLS_CA_FILE`. An empty `SERVER_PEERS` keeps a primary in standalone mode with
quorum 1. In a three-server cluster, every node lists the other two nodes in
`SERVER_PEERS`; `SERVER_CLIENT_ADDRESSES` lets `PRIM` return the current primary
client endpoint after a failover.

The server refuses to start without a valid certificate and key. There is no
plaintext mode.

## TLS certificates

For local development:

```sh
python -m pip install -r requirements-dev.txt
python scripts/generate_dev_cert.py --output certs
export TLS_CERT_FILE=certs/server.crt
export TLS_KEY_FILE=certs/server.key
export CLIENT_TLS_CA_FILE=certs/ca.crt
```

For a real deployment use a certificate from a public CA (for example through
Caddy, nginx, or Let’s Encrypt) and leave `CLIENT_TLS_CA_FILE` empty so clients
use the system trust store. See [Security](security.md).

## Users

| User | Password source | Permissions |
| --- | --- | --- |
| `anonimous` | empty | Download only; cannot upload, share, or change passwords. |
| `sar` | `APP_PASSWORD_SAR` | Bootstrap administrator. |
| `sza` | `APP_PASSWORD_SZA` | Bootstrap administrator. |

Registered accounts are stored in `files/.cloudfs.sqlite3`. An empty
`APP_PASSWORD_SAR`/`APP_PASSWORD_SZA` disables that bootstrap account.

## Local data

`client_files/`, `files/`, `certs/`, `.venv/`, `__pycache__/`, and Ruff’s cache
are local or generated data and should not be committed. Password hashes are
stored in the server database; passwords themselves are never stored.
