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

- `CloudFS-Offline-0.11.4-linux-x64.zip` - the offline kit: the single
  `cloudfs` executable (server, client, setup and status), the packaging
  tools and this guide. Used by both paths.

The single `cloudfs` executable runs as `cloudfs server`, `cloudfs client`
(which opens the GUI), `cloudfs setup` and `cloudfs status`.

Every archive also contains:

- `docs/installation.pdf` - this guide.
- `packaging/` - `make-certs.sh` and the systemd units (reference only).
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

```sh
unzip CloudFS-Offline-0.11.4-linux-x64.zip -d ~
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
TLS server 0.11.4 listening on port 50012 (role primary).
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

Open `https://localhost:50080/` in a browser. Your browser warns about the
private CA. Two options:

- **Accept the warning once:** Advanced → Proceed to localhost.
- **Import the CA (recommended):** in Firefox, go to Settings → Privacy &
  Security → Certificates → View Certificates → Authorities → Import, select
  `certs/ca.crt`, check "Trust this CA to identify websites" and confirm.
  Chrome/Chromium: Settings → Privacy and security → Security → Manage
  certificates → Authorities → Import.

Log in as `sar`. You can create users, share folders and inspect the
(single-node) cluster.

![Admin panel](assets/lab/05-admin-panel.png)

## A.6 Verify

```sh
./cloudfs status
```

Expected: `PRIM: OK127.0.0.1:50012` and `Panel: HTTP 303 See Other`.

![Status check](assets/lab/06-status.png)

## A.7 Stop

Press `Ctrl+C` in the server terminal. Close the client from its window.

# Path C - laboratory (no sudo, replicated cluster)

Use this path when you have no root access and want a replicated cluster
for the demonstration. Everything runs from your home directory; there is no
systemd and no permanent installation. The three servers run on three
different machines with fixed IP addresses.

## C.1 Plan addresses

| Node | Address | Client port | Replication port | Admin port |
| --- | --- | --- | --- | --- |
| `server1` | `192.168.1.101` | `50012` | `60012` | `50080` |
| `server2` | `192.168.1.102` | `50012` | `60012` | `50080` |
| `server3` | `192.168.1.103` | `50012` | `60012` | `50080` |

Every node uses the same ports because each runs on its own machine. Clients
use any node as a seed.

## C.2 Generate the cluster bundle (once, on any machine)

```sh
unzip CloudFS-Offline-0.11.4-linux-x64.zip -d ~
cd ~/CloudFS
./cloudfs setup --cluster 192.168.1.101,192.168.1.102,192.168.1.103
```

`setup` creates `cluster/server1`, `cluster/server2` and `cluster/server3`,
each with its own `config.toml`, `certs/` and `data/`, plus a shared CA and
admin password. It prints the administrator credentials; save them.

![Cluster setup](assets/lab/07-cluster-setup.png)

## C.3 Copy each node to its machine

Copy `cluster/server1` to `server1`, `cluster/server2` to `server2` and
`cluster/server3` to `server3`. A USB stick or a shared folder is enough;
`scp` works if SSH is available:

```sh
scp -r cluster/server2 user@192.168.1.102:~/CloudFS/
scp -r cluster/server3 user@192.168.1.103:~/CloudFS/
```

On each machine the folder must sit next to the `cloudfs` binary, or you pass
`--config` with the full path.

## C.4 Start the servers

Start the primary first, wait three seconds, then the secondaries:

```sh
# on server1
cd ~/CloudFS
./cloudfs server --config server1/config.toml

# on server2, after server1 is up
cd ~/CloudFS
./cloudfs server --config server2/config.toml

# on server3
cd ~/CloudFS
./cloudfs server --config server3/config.toml
```

Expected output:

```text
TLS server 0.11.4 listening on port 50012 (role primary).
TLS server 0.11.4 listening on port 50012 (role secondary).
TLS server 0.11.4 listening on port 50012 (role secondary).
```

![Server 1 startup](assets/lab/08-server1.png)
![Server 2 startup](assets/lab/09-server2.png)
![Server 3 startup](assets/lab/10-server3.png)

## C.5 Client configuration

On each client machine, extract the kit and create `config/client.toml`:

```toml
[client]
server = "192.168.1.101"
port = 50012
local_path = "client_files"
tls_ca_file = "certs/ca.crt"
tls_server_name = ""
state_dir = "state"
peers = "192.168.1.101:50012,192.168.1.102:50012,192.168.1.103:50012"
```

Copy `certs/ca.crt` from any node into the client's `certs/` folder, or use
the one shipped with the kit after regenerating it for your addresses.

![Client configuration](assets/lab/11-client-config.png)

## C.6 Start the clients

```sh
cd ~/CloudFS
./cloudfs client
```

Log in as `alice` or `bob` (create them from the admin panel first) or
register a new account.

![Client login](assets/lab/12-client-connect.png)

## C.7 Verification

```sh
./cloudfs status
```

Expected: `PRIM: OK192.168.1.101:50012` and `Panel: HTTP 303 See Other`.

From any machine:

```sh
printf 'PRIM\r\n' | openssl s_client -quiet -connect 192.168.1.101:50012 -CAfile certs/ca.crt 2>/dev/null
```

Expected: `OK192.168.1.101:50012`.

Admin panel: open `https://192.168.1.101:50080/` in a browser. The browser
warns about the private CA. Import `certs/ca.crt` (see Path A, section A.5)
or accept the warning once.

![Verification](assets/lab/14-verificacion.png)

## C.8 Failover test

1. Stop the primary (`Ctrl+C` in its terminal on `server1`).
2. Wait 3-5 seconds.
3. Run `./cloudfs status` (or `PRIM`); it returns a different node.
4. Upload a file from a client.
5. Restart `server1`; it rejoins as a follower.

![Failover](assets/lab/13-failover.png)

## C.7b What a successful setup looks like

When everything works, you should see:

- `./cloudfs status` on any node returns `PRIM: OK192.168.1.101:50012` and
  `Panel: HTTP 303 See Other`.
- The admin panel at `https://192.168.1.101:50080/` shows all three nodes as
  healthy, with `server1` as primary.
- A file created in `client_files/` on one client appears under
  `data/<username>/` on the server and propagates to other clients that share
  it.
- The client GUI shows a green "Synchronized" status.

## C.9 Stop everything

```sh
pkill -f "cloudfs server"
pkill -f "cloudfs --daemon"
```

# Verification

Run these checks from any machine after installation.

Ports are listening:

```sh
ss -tlnp | grep -E ':(50012|60012|50080)'
```

TLS handshake and certificate:

```sh
openssl s_client -connect 192.168.1.101:50012 -CAfile certs/ca.crt -brief </dev/null
```

Expected: `Verification: OK` and `Protocol: TLSv1.3`.

Ask the cluster who the primary is:

```sh
printf 'PRIM\r\n' | openssl s_client -quiet -connect 192.168.1.101:50012 -CAfile certs/ca.crt 2>/dev/null
```

Expected: `OK192.168.1.101:50012`.

Admin panel responds:

```sh
curl --cacert certs/ca.crt -sI https://192.168.1.101:50080/ | head -1
```

Expected: `HTTP/1.0 200 OK` or `HTTP/1.1 200 OK`.

Client and server status:

```sh
./cloudfs status
```

Expected: `PRIM: OK...` and `Panel: HTTP 303 See Other`.

# Everyday operation

Restart the server (Path A):

```sh
# Press Ctrl+C in the server terminal, then:
./cloudfs server
```

Restart a cluster node:

```sh
# Press Ctrl+C in the node's terminal, then:
./cloudfs server --config server1/config.toml
```

Follow the server log:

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

Back up at least the `data/` folder and the client `client_files/` folder.
The administrator password is not stored on disk; keep it safe.

# Troubleshooting

- **TLS error / certificate verify failed.** Every server address must be in
  the certificate SAN. Regenerate with `./cloudfs setup` (single machine) or
  `./cloudfs setup --cluster` (three machines), then restart.
- **Connection refused.** Check the process and the configured ports.
  `ss -tlnp` shows what is listening.
- **No primary.** Check `PRIM`, the server logs and that `cluster_token` is
  identical on every node.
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

# Known limitations

- Passwords are not stored on disk; log in again after a reboot.
- Python 3.10 is end-of-life. This guide targets the Ubuntu 22.04
  demonstration environment.
- The admin panel is HTTPS-only and uses the same server certificate.
- Versioning is `0.11.4`; this is not a 1.0 release.
