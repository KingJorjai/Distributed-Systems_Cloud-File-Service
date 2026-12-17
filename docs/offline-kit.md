# Offline Kit

The offline kit is a single ZIP for Ubuntu 22.04 containing the portable
server and desktop client. It needs no Internet and no Python installation.
`setup` requires `openssl`, which is present on Ubuntu 22.04.

## Download

Download the ready-made offline kit for Ubuntu 22.04 (Linux x64) from the
latest release:

- [CloudFS-Offline-0.11.11-linux-x64.zip](https://github.com/KingJorjai/Distributed-Systems_Cloud-File-Service/releases/download/v0.11.11/CloudFS-Offline-0.11.11-linux-x64.zip) (about 13.5 MB)
- [SHA256SUMS](https://github.com/KingJorjai/Distributed-Systems_Cloud-File-Service/releases/download/v0.11.11/SHA256SUMS) — checksums for every asset in the release
- [All releases](https://github.com/KingJorjai/Distributed-Systems_Cloud-File-Service/releases)

Building from source is only needed if you want to change the kit; see below.

Build it from the repository after building the demo bundles:

```sh
scripts/build_demo_bundles.sh
scripts/build_offline_kit.sh
```

The result is `demo/CloudFS-Offline-0.11.11-linux-x64.zip`.

## What it contains

```text
CloudFS/
  cloudfs
  _internal/
  config/
  certs/
  data/
  state/
  logs/
  packaging/
    tools/
  docs/
    installation.pdf
  README.txt
```

There are no `.desktop` launchers and no `start-*.sh` scripts. The single
`cloudfs` binary provides `setup`, `server`, `client` and `status`.

## First run

Extract the ZIP, open a terminal in the `CloudFS` folder and run:

```sh
./cloudfs setup
```

`setup` creates the configuration, the CA and the server certificate, the
data and state directories, and the administrator account. It prints the
administrator credentials; save them.

Then start the server and the client:

```sh
./cloudfs server          # terminal 1
./cloudfs client          # terminal 2
```

## Cluster (three machines)

```sh
./cloudfs setup --cluster 192.168.1.101,192.168.1.102,192.168.1.103
```

Copy each `cluster/serverN` directory to its machine and run
`./cloudfs server --config serverN/config.toml`. Each target machine also
needs the `cloudfs` binary and `_internal/`.

`setup --cluster` also writes `cluster/serverN/client.toml` with
`tls_ca_file = "certs/ca.crt"` resolved inside that node directory, so the
client on any machine can trust the private CA without editing anything:

```sh
./cloudfs client --config cluster/serverN/client.toml
```

See [Installation](installation.md), Path C, steps C.3-C.6.

Every server takes three consecutive ports (client, replication, admin) and
each following node takes the next three, all inside 50000-50100. With the
default `--base-port 50000`, server1 uses 50000/50001/50002, server2 uses
50003/50004/50005 and server3 uses 50006/50007/50008. Open each node's three
ports on its machine:

```sh
sudo ufw allow 50000/tcp
sudo ufw allow 50001/tcp
sudo ufw allow 50002/tcp
```

The replication port carries heartbeats, votes and replication. If it is
blocked (as the old 60000-range port is on the laboratory network), no node can
become primary: all three stay in `candidate` and the admin panel reports that
no primary is known. Do not move one port by editing a single field of
`config.toml`; regenerate with `--base-port <n>` and redistribute the bundle.

The admin panel is bound to `127.0.0.1` unless the bundle was generated with
`--admin-host 0.0.0.0`; only then open the admin port between machines. Check a
node before starting it with `./cloudfs doctor --config cluster/serverN/config.toml`.

## Cluster on one machine

All three nodes run on this machine with distinct ports. No warning is needed:
the published kit includes `--local`.

```sh
./cloudfs setup --cluster localhost,localhost,localhost --local
```

This creates three nodes on `localhost`; each takes the next three ports
(50000/50001/50002, 50003/50004/50005, 50006/50007/50008 with the default
base). Start each node in a separate terminal, from the kit root:

```sh
./cloudfs server --config cluster/server1/config.toml
./cloudfs server --config cluster/server2/config.toml
./cloudfs server --config cluster/server3/config.toml
```

The shared client config points at the primary on `127.0.0.1:50000`.

For a three-machine cluster instead, see [Installation](installation.md)
(Path C) and use `./cloudfs setup --cluster <ip1>,<ip2>,<ip3>`.

## Verify

From the kit root, point at a node (in a cluster each node has its own config):

```sh
./cloudfs status --config cluster/server1/config.toml
```

For a single-node kit, `./cloudfs status` is enough.

## Certificates

`setup` generates a private CA and a server certificate with the addresses
you provide (or the detected address plus `localhost`). The client trusts the
CA automatically. The admin browser shows the normal private-CA warning unless
you import `certs/ca.crt`.

## Logs

Server and daemon logs are written to `logs/`:

- `logs/server.log`
- `logs/daemon.log`
- `logs/gui.log`

The GUI has an **Open logs** button. Logs rotate at 5 MiB with three backups.

## Size and email

The ZIP is self-contained and has no external download step. Keep it below
the mail attachment limit; do not add development files, databases or test
data.
