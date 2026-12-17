# Cloud File Service

Automatic file synchronization from a local client folder to a multithreaded server, with server-side changes downloaded on the next reconciliation.

[Get started](quick-start.md){ .md-button .md-button--primary }
[Explore the architecture](architecture.md){ .md-button }
[Download offline kit (Ubuntu 22.04 x64)](https://github.com/KingJorjai/Distributed-Systems_Cloud-File-Service/releases/download/v0.11.10/CloudFS-Offline-0.11.10-linux-x64.zip){ .md-button }

## What it does

The client watches a local folder with [`watchdog`](https://python-watchdog.readthedocs.io/) and sends file changes to the server over TLS. The server stores each authenticated user's files in a separate directory.

## Key properties

- Client-to-server synchronization.
- TLS-encrypted TCP connections with mandatory certificate verification.
- Durable client outbox that retries pending changes after restart.
- Debounced file events and retries after transient connection failures.
- Atomic server-side uploads and tombstones for deletes.
- Recursive synchronization of files below the local folder (empty directories
  are not tracked).
- Passive replication with a primary and configurable secondaries, quorum-confirmed mutations, durable logs, election, failover, and automatic rejoin.
- Cross-user file and directory sharing with `ro`/`rw` ACLs and live change notifications.
- Desktop GUI with background daemon, system tray, autostart, and CLI control.
- Optional HTTPS server administration panel with users, shares, registration settings, replication status, and step-down demo.

!!! warning
    Changes made on the server are not pushed to clients in real time; they are
    downloaded on the next client reconciliation. Bidirectional conflict
    resolution is outside the current scope.

## Documentation map

| Section | Covers |
| --- | --- |
| [Quick Start](quick-start.md) | Install and run the service. |
| [Installation](installation.md) | Path A (one machine) and Path C (cluster). |
| [Offline Kit](offline-kit.md) | Single-file Ubuntu 22.04 client/server kit. |
| [Configuration](configuration.md) | Ports, folders, users, and limits. |
| [Security](security.md) | TLS, passwords, sharing, admin panel. |
| [Desktop GUI](gui.md) | Tkinter GUI, daemon, tray, CLI. |
| [Server Administration](server-admin.md) | HTTPS admin panel. |
| [Docker](docker.md) | Compose-based cluster. |
| [Architecture](architecture.md) | Watcher, queue, network worker, and server. |
| [Protocol](protocol.md) | TCP commands, replication, and sharing. |
| [Limitations](limitations.md) | Known limits and non-goals. |
| [Final Report](report.md) | Problem, architecture, decisions, tests, and pending work. |
| [Demo](demo.md) | Local and Docker failover demonstrations. |
| [Release Policy](release.md) | Versioning and published artifacts. |
| [Presentation](presentation/outline.md) | 15-minute talk outline and timing. |
| [API Reference](api/sync-client.md) | Python classes and functions generated from docstrings. |
