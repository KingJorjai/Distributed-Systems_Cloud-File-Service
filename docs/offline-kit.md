# Offline Kit

The offline kit is a single ZIP for Ubuntu 22.04 containing the portable
server and desktop client. It needs no Internet and no Python installation.
`setup` requires `openssl`, which is present on Ubuntu 22.04.

## Download

Download the ready-made offline kit for Ubuntu 22.04 (Linux x64) from the
latest release:

- [CloudFS-Offline-0.11.6-linux-x64.zip](https://github.com/KingJorjai/Distributed-Systems_Cloud-File-Service/releases/download/v0.11.6/CloudFS-Offline-0.11.6-linux-x64.zip) (about 13.5 MB)
- [SHA256SUMS](https://github.com/KingJorjai/Distributed-Systems_Cloud-File-Service/releases/download/v0.11.6/SHA256SUMS) — expected SHA256 for the ZIP: `7c326d5ee7868345836268f0bb8725b761a9826ab2a0e5a518f37ae0364c478b`
- [All releases](https://github.com/KingJorjai/Distributed-Systems_Cloud-File-Service/releases)

Building from source is only needed if you want to change the kit; see below.

Build it from the repository after building the demo bundles:

```sh
scripts/build_demo_bundles.sh
scripts/build_offline_kit.sh
```

The result is `demo/CloudFS-Offline-0.11.6-linux-x64.zip`.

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
needs the `cloudfs` binary and `_internal/`; the client needs its own copy
of the kit plus `certs/ca.crt` (see [Installation](installation.md),
Path C, steps C.3-C.6).

Every machine must accept the other nodes on the client port (`50012`), the
replication port (`60012`) and the admin port (`50080`):

```sh
sudo ufw allow 50012/tcp
sudo ufw allow 60012/tcp
sudo ufw allow 50080/tcp
```

`60012` carries heartbeats, votes and replication. If it is blocked, no node can
become primary: all three stay in `candidate` and the admin panel reports that
no primary is known.

## Cluster on one machine

!!! warning
    The `--local` flag is not present in the published v0.11.6 kit. It is
    available in builds that include the same-machine cluster support; until
    then, run the three nodes on three machines (see Installation, Path C).

```sh
./cloudfs setup --cluster localhost,localhost,localhost --local
```

This creates three nodes on `localhost` with distinct ports (50012/50013/50014,
60012/60013/60014, 50080/50081/50082). Start each node in a separate terminal, from the kit root:

```sh
./cloudfs server --config cluster/server1/config.toml
./cloudfs server --config cluster/server2/config.toml
./cloudfs server --config cluster/server3/config.toml
```

The shared client config points at the primary on `127.0.0.1:50012`.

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
