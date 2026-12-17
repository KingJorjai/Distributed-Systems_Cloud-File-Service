# Changelog

All notable changes are recorded here. The project uses `MAJOR.MINOR.PATCH`:

- `0.x.y` while it is a proof of concept;
- a new minor for each milestone;
- a patch for fixes and maintenance;
- `1.0.0` only when the final delivery is validated end to end.

Build metadata is kept outside Git tags, for example
`cloud-file-service-...-v0.11.3-build.42.zip`.

## [0.11.12] - 2026-12-17

- The desktop client now starts its synchronization daemon from the
  executable's directory instead of `_internal/`, and passes it an absolute
  `--config` path. A relative path was resolved against the bundle internals,
  so the daemon could not write its log there or load the node configuration;
  the GUI reported "The synchronization daemon did not start." and the client
  could silently fall back to `localhost` defaults.
- `cloudfs client --config` resolves the path before the bundle changes the
  working directory, matching `cloudfs server`.
- Two regression tests cover the argument resolution and the daemon launch.

## [0.11.11] - 2026-12-17

- `cloudfs server --config <missing>` now prints
  `error: configuration file not found: <path> (current directory: <cwd>)` and
  exits with code 2 instead of a PyInstaller traceback. The fallback to
  defaults was already removed in 0.11.10.
- `cloudfs status` shows `0` for a missing last index/term instead of `?`.

## [0.11.10] - 2026-12-17

- `--config` is resolved against the caller's directory before a frozen
  bundle changes the working directory, so `cd cluster/server2 && ../../cloudfs
  server --config config.toml` can no longer load `server1` by default.
- An explicitly requested configuration file that does not exist now raises a
  clear error with the path and current directory; it never falls back to the
  built-in defaults. The server logs the effective config, `server_id` and
  `role` at startup, and every log line carries the node id.
- Election safety: a clustered primary must win an election instead of assuming
  leadership at startup, and a `COORD` message can no longer promote a node to
  leader. A single node cannot win a two-node election.
- `setup` writes `server.key` with mode `0600` and binds the admin panel to
  `127.0.0.1` by default; `--admin-host 0.0.0.0` exposes it explicitly.
- `cloudfs status` adds effective role, leader, term, voted-for, quorum and
  commit index from the node database, labels `PRIM` as the advertised leader
  endpoint, and lists detected configurations when none is given.
- New `cloudfs doctor` command: checks TLS files, private-key mode, port
  availability, peer reachability, token fingerprint, PRIM and election state.
- The server warns when the configured `server_id` advertises an address that
  does not belong to the local host (wrong node config on this machine).

## [0.11.9] - 2026-12-17

- Cluster setup now writes `cluster/serverN/client.toml` for every node, with
  `tls_ca_file = "certs/ca.crt"` resolved inside that node directory, the same
  peer list as the server and portable `client_files`/`state` paths. A machine
  that only receives `cluster/serverN` can start the client with
  `./cloudfs client --config cluster/serverN/client.toml` and trust the private
  cluster CA without editing anything. The generated README uses that command.
- TLS certificate verification failures now raise `TlsConfigurationError` with
  an actionable message: it names the endpoint and says to set `tls_ca_file`
  (GUI field `TLS CA`) to the cluster `ca.crt`.
- The GUI label is `TLS CA` instead of `TLS CA (optional)`.
- Installation and offline-kit docs describe the per-node client config, and
  two regression tests cover the generated files and the TLS error.

## [0.11.8] - 2026-12-11

- `cloudfs setup` now allocates ports in blocks of three consecutive ports per
  server (client, replication, admin) from `--base-port`, by default 50000.
  Every generated port stays inside the 50000-50100 range that the laboratory
  network allows, so the replication port no longer needs the blocked 60012.
  The next node takes the next three ports; this also makes the same-machine
  (`--local`) layout use exactly the same scheme as a three-machine cluster.
- In cluster mode the port flags are `--base-port` only; passing
  `--port`/`--replication-port`/`--admin-port` with `--cluster` is rejected
  with a clear error instead of silently generating inconsistent configs.
  Editing one port field by hand in a generated `config.toml` breaks peer
  addressing; regenerate the bundle with `setup` instead.
- `scripts/demo_lan_config.py` uses the same three-port blocks by default.

## [0.11.7] - 2026-12-10

- Cluster setup now writes one shared `cluster_token` to every node. The
  released 0.11.6/0.12.0 kits generated a different token per node, so all
  replication handshakes were rejected: every node stayed `candidate`, the term
  kept increasing, no primary existed, and the admin panel could not create
  users ("requires the primary, but its URL is unknown").
- `cloudfs status` checks each replication peer, prints a token fingerprint for
  comparison across machines, and fails with an actionable message when no
  configuration is found.
- Replication logs the unreachable peer and reports `cluster_token_mismatch`;
  the admin panel shows a `peer_status` row.
- Three-machine clusters honour `--port`, `--replication-port` and
  `--admin-port`; setup prints the required ports and startup commands.
- Documentation: corrected cluster paths, required firewall ports, a
  no-primary troubleshooting procedure and a full walkthrough screenshot
  refresh.
- CI: fix shellcheck warnings in the release workflow and make the Windows test
  suite pass again (path canonicalisation and peer-error assertions).

## [0.11.6] - 2026-12-04

- CI GLIBC guard and E2E cluster tests.
- Same-machine cluster support (`--local`) in `cloudfs setup`.
- PDF image path fix for the offline bundle.

## [0.11.5] - 2026-12-03

- Linux builds on Ubuntu 22.04 (glibc 2.35) so bundles run on lab machines.

## [0.11.4] - 2026-12-02

- Self-contained setup, unified guide, offline kit fixes.

## [0.11.3] - 2026-10-23

- Include `version.py` in the server and client Docker images.
- Verify the Docker failover, post-failover upload, and rejoin demo again.
- Fall back to minimizing the window when the Linux tray cannot dock.

## [0.11.2] - 2026-10-23

- Stabilize the replication convergence test timings on slow CI runners.

## [0.11.1] - 2026-10-23

M8 delivery fixes.

- Serialize replication snapshots with applied commits so a transient
  heartbeat snapshot cannot erase newer replica state.
- Ignore snapshots at or below a replica's already applied index.
- Make replication tests deterministic under slower CI runners.
- Close failed runtimes and stores before temporary-directory cleanup on
  Windows.
- Pin `pymdown-extensions` to a version compatible with the installed
  `mkdocstrings` release.

## [0.11.0] - 2026-10-23

M8 — final delivery preparation.

- Final English report with architecture, decisions, tests, results, and
  pending work.
- Beamer presentation and `scripts/build_slides.sh`.
- Reproducible local and Docker failover demos.
- Documentation/PDF integration for report, demo, and presentation.
- Versioning policy and release checks.

## [0.10.0] - 2026-10-23

M7 — HTTPS server administration.

- Replicated admin operations for users, shares, registration settings, and
  demo step-down.
- HTTPS panel with server-side sessions, CSRF protection, audit log, and
  secondary redirects.
- Disabled-user enforcement and active-session status.

## [0.9.0] - 2026-10-23

M6 — desktop client and daemon.

- Tkinter GUI, tray, autostart, and single-instance handling.
- Background daemon over authenticated Unix socket/named pipe IPC.
- CLI control of the same daemon.
- Portable GUI/client/server bundles.

## [0.8.0] - 2026-10-23

M5 — shares and notifications.

- Cross-user `ro`/`rw` shares and directory prefixes.
- `SHAR`, `UNSH`, `SHRS`, `SUBS`, and `UPDT`.
- Shared local namespace, conflict copies, revocation, and reconnect
  reconciliation.

## [0.7.0] - 2026-10-23

M4 — election, failover, and rejoin.

- Heartbeats, persistent terms, majority election, and fencing.
- `PRIM` client redirection and post-failover reconciliation.
- Automatic snapshot rejoin for returning nodes.

## [0.6.0] - 2026-10-23

M3 — passive replication.

- Deterministic operations, durable `(term, index)` log, and 2/3 quorum.
- mTLS replication, commit/apply separation, and snapshot foundations.
- Three-server Docker cluster.

## [0.5.0] - 2026-10-23

M2 — reconciliation and conflicts.

- Startup manifest reconciliation and tombstones.
- Conflict copies for stale uploads and deletes.
- Durable client identity and local conflict preservation.

## [0.4.0] - 2026-10-23

M1 — foundations.

- TLS transport, strict certificate verification, and development cert script.
- SQLite users/files/shares/settings with ACLs.
- Registration, login, manifest, client state, and durable outbox.

## [0.3.0] - 2026-10-20

M0 — baseline.

- Course references and internal roadmap.
- MkDocs exclusions and CI baseline.
- Reproducible development environment.

## [0.2.1] - 2026-10-07

- Fix client CLI ignoring the port with three arguments.

## [0.2.0] - 2026-10-07

- Self-contained client/server bundles and release pipeline.

## [0.1.0] - 2026-10-02

- Initial documented synchronization client/server baseline.
