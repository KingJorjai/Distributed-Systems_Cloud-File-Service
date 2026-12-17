# Installation Guide

This guide installs Cloud File Service on Ubuntu 22.04. It needs no Internet
access after the ZIP archive and this guide are available. All commands are
copy-paste ready; replace the example IP addresses with the addresses of your
machines.

The guide offers two routes:

- **Path A - one machine.** About ten minutes. No root access, no systemd.
  Good for evaluating the product. Uses the offline kit.
- **Path C - laboratory.** No root access, three machines, replicated
  cluster with automatic failover. The recommended path for the course
  demonstration.

Read Path A first: it explains the concepts that Path C relies on.

## What you receive

- [CloudFS-Offline-0.11.11-linux-x64.zip](https://github.com/KingJorjai/Distributed-Systems_Cloud-File-Service/releases/download/v0.11.11/CloudFS-Offline-0.11.11-linux-x64.zip) -
  the offline kit: the single `cloudfs` executable (server, client, setup and
  status), the packaging tools and this guide. Used by both paths. Its SHA256 is
  listed in [SHA256SUMS](https://github.com/KingJorjai/Distributed-Systems_Cloud-File-Service/releases/download/v0.11.11/SHA256SUMS)
  (and in [offline-kit.md](offline-kit.md)).

The single `cloudfs` executable runs as `cloudfs server`, `cloudfs client`
(which opens the GUI), `cloudfs setup` and `cloudfs status`.

The ZIP also contains:

- `docs/installation.pdf` - this guide.
- `packaging/` - `tools/make-certs.sh` and the systemd units (reference only).
- `README.txt` - the short version of this guide.

## Requirements

- Ubuntu 22.04 on every machine (desktop or server edition).
- No Internet access is required.
- The following tools are already present on Ubuntu 22.04:
  `python3`, `openssl`, `unzip` or `tar`, `curl`, `ss`.
  If `unzip` is missing, extract with `python3 -m zipfile -e file.zip .`.
- A browser on the machine from which you will open the admin panel.
- Fixed IP addresses or hostnames for the servers.

## Example layout

| Node | Role | Example address |
| --- | --- | --- |
| `server1` | Primary | `192.168.1.101` |
| `server2` | Secondary | `192.168.1.102` |
| `server3` | Secondary | `192.168.1.103` |
| `client1` | `alice` | `192.168.1.111` |
| `client2` | `bob` | `192.168.1.112` |

Path A uses `127.0.0.1` for everything.

The quorum for `N` servers is `floor(N / 2) + 1`:

- 1 server: standalone, no failover.
- 2 servers: quorum 2, so there is **no** failover when one stops.
- 3 servers: recommended for a demonstration.
- More than 3: supported, use an odd number.

# Path A - one machine

This path uses the offline kit. No root access, no systemd, no Internet.

## A.1 Extract

Download the ZIP from the [latest release](https://github.com/KingJorjai/Distributed-Systems_Cloud-File-Service/releases)
(direct link: [CloudFS-Offline-0.11.11-linux-x64.zip](https://github.com/KingJorjai/Distributed-Systems_Cloud-File-Service/releases/download/v0.11.11/CloudFS-Offline-0.11.11-linux-x64.zip)), then:

```sh
unzip CloudFS-Offline-0.11.11-linux-x64.zip -d ~
cd ~/CloudFS
```

The ZIP creates a `CloudFS/` folder. Work from inside it.

![Extracted kit](assets/lab/01-extract.png)

## A.2 First run (once)

```sh
./cloudfs setup
```

`setup` creates `config/`, `certs/`, `data/`, `state/` and `logs/`, generates
a private CA and a server certificate for this machine, and prints the
administrator credentials. Save the password; it is not stored in plain text
afterwards.

![First run setup](assets/lab/02-setup.png)

## A.3 Start the server

```sh
./cloudfs server
```

Expected output:

```text
TLS server 0.11.11 listening on port 50000 (role primary).
```

![Server started](assets/lab/03-server-start.png)

Keep that terminal open; the server runs in the foreground.

## A.4 Open the client

In a second terminal:

```sh
./cloudfs client
```

The GUI opens. Log in as `sar` with the password printed by `setup`, or
register a new account if registration is enabled.

![Client login](assets/lab/04-client-login.png)

## A.5 Open the admin panel

Open `https://localhost:50002/` in a browser. (`setup` gives the server the
first three-port block, 50000-50002.) Your browser warns about the
private CA. Two options:

- **Accept the warning once:** Advanced → Proceed to localhost.
- **Import the CA (recommended):** in Firefox, go to Settings → Privacy &
  Security → Certificates → View Certificates → Authorities → Import, select
  `certs/ca.crt`, check "Trust this CA to identify websites" and confirm.
  Chrome/Chromium: Settings → Privacy and security → Security → Manage
  certificates → Authorities → Import.

Log in as `sar`. You can create users, revoke shares, change registration
settings, and inspect the (single-node) cluster.

![Admin panel](assets/lab/05-admin-panel.png)

## A.6 Verify

```sh
./cloudfs status
```

Expected (the address is the one printed by `setup`):

```text
Token:     0123456789ab
PRIM:      OK192.168.1.20:50000
Panel:     HTTP 303 See Other
```

The `Token` line is a short fingerprint of the cluster token; in a cluster it
must be identical on every node.

![Status check](assets/lab/06-status.png)

## A.7 Stop

Press `Ctrl+C` in the server terminal. Closing the client window only
minimizes it (the kit has no tray); synchronization keeps running. To stop
the client, terminate the GUI/daemon process.

## Path C - laboratory (no sudo, replicated cluster)

Use this path when you have no root access and want a replicated cluster
for the demonstration. Everything runs from your home directory; there is no
systemd and no permanent installation. The three servers run on three
different machines with fixed IP addresses.

## C.1 Plan addresses

| Node | Address | Client port | Replication port | Admin port |
| --- | --- | --- | --- | --- |
| `server1` | `192.168.1.101` | `50000` | `50001` | `50002` |
| `server2` | `192.168.1.102` | `50003` | `50004` | `50005` |
| `server3` | `192.168.1.103` | `50006` | `50007` | `50008` |

Every server takes three consecutive ports (client, replication, admin) and
each following node takes the next three, all inside the laboratory range
50000-50100. Change the start of the range with `--base-port` (default
`50000`) if a different block is free on your machines. Clients use any node
as a seed.

## C.2 Generate the cluster bundle (once, on any machine)

```sh
unzip -o CloudFS-Offline-0.11.11-linux-x64.zip -d ~
cd ~/CloudFS
./cloudfs setup --cluster 192.168.1.101,192.168.1.102,192.168.1.103
```

`setup` creates `cluster/server1`, `cluster/server2` and `cluster/server3`,
each with its own `config.toml`, `certs/`, `data/`, `logs/` and `shared-certs/`,
plus a shared CA and admin password. It prints the administrator credentials;
save them.

!!! warning
    All three `config.toml` files must contain the same `cluster_token`; the
    nodes reject each other otherwise and no primary is ever elected. `setup`
    writes one shared token. Re-running `setup` generates a new token and new
    certificates, so redistribute **all** node directories afterwards (or copy
    the token to the other two configs and restart every server).

![Cluster setup](assets/lab/07-cluster-setup.png)

## C.3 Copy the cluster to each machine

Each machine runs only its own node, but it needs the whole `cluster/` folder so
that the paths in the commands below are identical everywhere. A USB stick or a
shared folder is enough; `scp` works if SSH is available:

```sh
scp -r cluster user@192.168.1.102:~/CloudFS/
scp -r cluster user@192.168.1.103:~/CloudFS/
```

On `server1` the folder is already at `~/CloudFS/cluster`.

### C.3.1 Open the ports between nodes

Each machine must accept the other nodes on **its own three ports** from the
table above. For server1 that is client `50000`, replication `50001` and admin
`50002`:

```sh
sudo ufw allow 50000/tcp
sudo ufw allow 50001/tcp
sudo ufw allow 50002/tcp
```

Repeat with `50003-50005` on server2's machine and `50006-50008` on server3's.
Every generated port stays inside 50000-50100, which the laboratory network
allows; the old replication port in the 60000 range is not reachable there.
Without the replication port the nodes cannot vote: all of them stay in
`candidate` and the admin panel shows no primary (and cannot create users).

`setup` binds the admin panel to `127.0.0.1` by default, so the admin port only
needs opening if you generate the bundle with `--admin-host 0.0.0.0`. Keep that
exposure narrow (firewall or a management interface).

!!! warning
    Do not move a single port by editing one field of `config.toml`. A port
    appears as the node's own listener (`port`/`replication_port`/`admin_port`)
    **and** inside the other nodes' `peers`, `primary`, `client_addresses` and
    `admin_addresses`. Change the block with `setup ... --base-port <n>` and
    redistribute the whole bundle instead.

## C.4 Start the servers

Start the primary first, wait three seconds, then the secondaries:

```sh
# on server1
cd ~/CloudFS
./cloudfs server --config cluster/server1/config.toml

# on server2, after server1 is up
cd ~/CloudFS
./cloudfs server --config cluster/server2/config.toml

# on server3
cd ~/CloudFS
./cloudfs server --config cluster/server3/config.toml
```

Expected output:

```text
TLS server 0.11.11 listening on port 50000 (role primary).
TLS server 0.11.11 listening on port 50003 (role secondary).
TLS server 0.11.11 listening on port 50006 (role secondary).
```

![Server 1 startup](assets/lab/08-server1.png)
![Server 2 startup](assets/lab/09-server2.png)
![Server 3 startup](assets/lab/10-server3.png)

## C.5 Client configuration

On each client machine, extract the kit and create `config/client.toml`:

```toml
[client]
server = "192.168.1.101"
port = 50000
local_path = "../client_files"
tls_ca_file = "../certs/ca.crt"
tls_server_name = ""
state_dir = "../state"
peers = "192.168.1.101:50000,192.168.1.102:50003,192.168.1.103:50006"
```

Relative paths are resolved against the directory that contains `config.toml`
(`config/`), so use `../` to reach the kit root. Absolute paths also work.

Copy `certs/ca.crt` from any node into the client's `certs/` folder. The
kit's `certs/` directory is empty by default.

If the kit was generated with `setup --cluster`, every node directory already
contains a ready-to-use `client.toml` that trusts its own `certs/ca.crt`.
In that case you can skip creating the file above and start the GUI with
`./cloudfs client --config cluster/serverN/client.toml`.

![Client configuration](assets/lab/11-client-config.png)

## C.6 Start the clients

```sh
cd ~/CloudFS
./cloudfs client --config cluster/serverN/client.toml
```

Use the `client.toml` generated inside the node directory you copied; it
points at the CA bundled with that node. Log in as `alice` or `bob` (create
them from the admin panel first) or register a new account.

![Client login](assets/lab/12-client-connect.png)

## C.7 Verification

From the kit root, point at any node:

```sh
./cloudfs status --config cluster/server1/config.toml
```

Expected output: `Token:` (identical on all three nodes), `PRIM:` pointing at
the current primary and one `Peer:      serverN@...:<replication port> OK` line per peer.
For example:

```text
Token:     0123456789ab
PRIM:      OK192.168.1.101:50000
Panel:     HTTP 303 See Other
Peer:      server2@192.168.1.102:50004 OK
Peer:      server3@192.168.1.103:50007 OK
```

A `Peer: ... FAILED` line means the replication port is blocked or the
`cluster_token` differs between the nodes. The same output includes the
effective role, leader, term, voted-for, quorum and commit index read from the
node database; the static `role`/`primary` in `config.toml` is only bootstrap
metadata, the election state is what the cluster follows.

For a pre-flight check before starting a node (TLS files, key permissions, port
availability, peers, PRIM coherence):

```sh
./cloudfs doctor --config cluster/server1/config.toml
```

If `--config` points to a file that does not exist, the server exits with
`configuration file not found: <path> (current directory: <cwd>)` instead of
silently starting with the defaults.

!!! note
    The screenshots below come from a three-node rehearsal on one machine, so
    they show loopback addresses (`127.0.0.x`). On the laboratory machines the
    same output shows the addresses from the table in C.1.

From any machine:

```sh
timeout 3 bash -c "printf 'PRIM\\r\\n' | openssl s_client -quiet -connect 192.168.1.101:50000 -CAfile certs/ca.crt" 2>/dev/null
```

Expected: `OK192.168.1.101:50000`.

Admin panel: open `https://192.168.1.101:50002/` in a browser. The browser
warns about the private CA. Import `certs/ca.crt` (see Path A, section A.5)
or accept the warning once.

![Verification](assets/lab/14-verificacion.png)

## C.8 Failover test

1. Stop the primary (`Ctrl+C` in its terminal on `server1`).
2. Wait 3-5 seconds.
3. Run `./cloudfs status --config cluster/serverN/config.toml` on a surviving
   node (or send `PRIM`); it returns a different primary.
4. Upload a file from a client.
5. Restart `server1`; it rejoins as a follower.

![Failover](assets/lab/13-failover.png)

## C.9 What a successful setup looks like

When everything works, you should see:

- `./cloudfs status --config cluster/serverN/config.toml` on any node shows the
  same `Token:` fingerprint, a `PRIM:` line pointing at the current primary,
  `Panel: HTTP 303 See Other` and every `Peer:` line `OK`.
- The admin panel at `https://192.168.1.101:50002/` shows the local node's
  role and term, the commit index, the peer list and the current primary
  (`server1`).
- A file created in `client_files/` on one client appears under
  `data/<username>/` on the server and propagates to other clients that share
  it.
- The client GUI status pill shows `Connected` or `Syncing` in green.

## C.10 Stop everything

```sh
pkill -f "cloudfs server"
pkill -f "cloudfs --daemon"
```

## Verification

Run these checks from any machine after installation.

Ports are listening:

```sh
ss -tlnp | grep -E ':(5000[0-8]|5009[0-9]|50100)'
```

TLS handshake and certificate:

```sh
openssl s_client -connect 192.168.1.101:50000 -CAfile certs/ca.crt -brief </dev/null
```

Expected: `Verification: OK` and `Protocol: TLSv1.3`.

Ask the cluster who the primary is:

```sh
printf 'PRIM\r\n' | openssl s_client -quiet -connect 192.168.1.101:50000 -CAfile certs/ca.crt 2>/dev/null
```

Expected: `OK192.168.1.101:50000`.

Admin panel responds (a GET to `/` redirects to login with 303):

```sh
curl --cacert certs/ca.crt -s -o /dev/null -w '%{http_code}\n' https://192.168.1.101:50002/healthz
```

Expected: `200`.

Client and server status:

```sh
./cloudfs status
```

Expected: `PRIM:      OK...` and `Panel:     HTTP 303 See Other`.

## Everyday operation

Restart the server (Path A):

```sh
# Press Ctrl+C in the server terminal, then:
./cloudfs server
```

Restart a cluster node:

```sh
# Press Ctrl+C in the node's terminal, then:
./cloudfs server --config cluster/server1/config.toml
```

Follow the server log (single node: `logs/server.log`; cluster node:
`serverN/logs/server.log`):

```sh
tail -f logs/server.log
```

Follow the client log:

```sh
tail -f logs/daemon.log
```

Update to a new version: stop the processes, replace the `cloudfs` binary and
the `_internal/` folder, restart. Keep `config/`, `certs/`, `data/` and
`state/`.

Back up at least the `data/` (or `serverN/data/` in a cluster) folder and the
client `client_files/` folder.
The administrator password is not stored on disk; keep it safe.

## Troubleshooting

- **TLS error / certificate verify failed.** Every server address must be in
  the certificate SAN. Regenerate with `./cloudfs setup` (single machine) or
  `./cloudfs setup --cluster` (three machines); re-running `setup` does not
  replace stored passwords, and `./cloudfs setup --reset-admin` resets the
  admin password.
- **Connection refused.** Check the process and the configured ports.
  `ss -tlnp` shows what is listening.
- **No primary / "This operation requires the primary, but its URL is
  unknown."** First compare the `Token:` fingerprint printed by
  `./cloudfs status --config cluster/serverN/config.toml` on every node: all
  three must be identical. A mismatch means the nodes were generated with
  different `cluster_token` values (older kits generated one token per node);
  copy the `cluster_token` from `server1` into the other two `config.toml`
  files and restart all three servers. If the fingerprints match, check the
  `Peer:` lines: every peer must be `OK`. If one says `FAILED (timed out)`,
  open each node's three generated ports (50000-50100, see `--base-port`) between the three
  machines. The server log prints the rejected peer and
  `cluster_token_mismatch`, and the admin panel shows a `peer_status` row.
- **Moved one port by hand and the cluster died.** A port lives both in the
  node's own `port`/`replication_port`/`admin_port` and in every other node's
  `peers`/`primary`/`client_addresses`/`admin_addresses`. Regenerate with
  `setup --cluster ... --base-port <n>` and redistribute all node directories.
- **Files copied directly into `data/<user>/` do not replicate.** Uploads go
  through the client protocol, which records the file metadata; use the desktop
  client instead of copying files into the server directory.
- **Secondary admin redirect.** Set `admin_addresses` to browser-reachable URLs
  on every node.
- **Client does not synchronize.** Open the GUI and log in; the daemon needs
  credentials in memory. Check `logs/daemon.log`.
- **Tray missing.** The compact kit minimizes to the taskbar; the full GUI
  bundle still contains the tray.
- **Bundle fails on Ubuntu 22.04.** The bundle was built on a newer glibc.
  Use the kit provided by the project or rebuild with PyInstaller on
  Ubuntu 22.04.
- **Two-node cluster has no failover.** Quorum is 2, so a single failure
  stops writes. Use three nodes.

## Known limitations

See [Limitations](limitations.md) for the full list. In short:

- Passwords are not stored in clear text (only a PBKDF2 hash is); log in again
  after a daemon restart.
- Python 3.10 is end-of-life; this guide targets the Ubuntu 22.04
  demonstration environment.
- The admin panel is HTTPS-only and uses the same server certificate.
- Versioning is `0.11.11`; this is not a 1.0 release.
