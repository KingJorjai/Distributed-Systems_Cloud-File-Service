"""Pre-flight checks for a Cloud File Service deployment."""

from __future__ import annotations

import argparse
import os
import socket
import sys
from pathlib import Path

from config import load_config
from replication import parse_peers
from status import (
    _advertised_owner,
    _check_peer,
    _parse_prim,
    _replication_state,
    _resolve_config_path,
    _target,
    _tls_context,
    _token_fingerprint,
)

FAILURES = 0


def _report(level, check, detail):
    global FAILURES
    print("[{}] {}: {}".format(level, check, detail))
    if level == "FAIL":
        FAILURES += 1


def check_tls_files(server):
    for label, value in (
        ("certificate", server.tls_cert_file),
        ("private key", server.tls_key_file),
        ("CA", server.tls_ca_file),
    ):
        path = Path(value)
        if path.is_file():
            _report("OK", label, str(path))
        else:
            _report("FAIL", label, "missing: {}".format(path))
    key = Path(server.tls_key_file)
    if key.is_file() and os.name != "nt":
        # Windows has no POSIX modes; its protection comes from ACLs.
        mode = key.stat().st_mode & 0o777
        if mode == 0o600:
            _report("OK", "private key mode", "600")
        else:
            _report("WARN", "private key mode", "{:o} (expected 600)".format(mode))


def check_ports(server):
    for label, port in (
        ("client", server.port),
        ("replication", server.replication_port),
        ("admin", server.admin_port),
    ):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind(("0.0.0.0", port))
            except OSError:
                _report("WARN", label, "port {} already in use".format(port))
            else:
                _report("OK", label, "port {} free".format(port))


def check_prim(client, server):
    """Return the advertised leader endpoint, or None."""
    host = _target(client.server or server.host)
    try:
        context = _tls_context(client.tls_ca_file or server.tls_ca_file)
        with socket.create_connection((host, server.port), timeout=5) as sock:
            with context.wrap_socket(
                sock, server_hostname=client.tls_server_name or None
            ) as tls:
                tls.sendall(b"PRIM\r\n")
                response = b""
                while b"\n" not in response and len(response) < 256:
                    chunk = tls.recv(64)
                    if not chunk:
                        break
                    response += chunk
    except Exception as error:
        _report("FAIL", "PRIM", str(error))
        return None
    text = response.decode("utf-8", "replace").strip()
    endpoint = _parse_prim(text)
    _report("OK" if endpoint else "FAIL", "PRIM", text)
    return endpoint


def check_peers(server):
    for peer in parse_peers(server.peers):
        error = _check_peer(server, peer)
        label = "{}@{}:{}".format(peer.server_id, peer.host, peer.port)
        if error is None:
            _report("OK", "peer", label)
        else:
            _report("FAIL", "peer", "{} ({})".format(label, error))


def check_election(server, endpoint):
    state = _replication_state(server)
    if state is None:
        _report("WARN", "election", "no replication database yet")
        return
    leader = _advertised_owner(server, endpoint)
    node_count = len(parse_peers(server.peers)) + 1
    _report(
        "OK",
        "election",
        "leader={} term={} voted_for={} commit={} quorum={}/{}".format(
            leader or "-",
            state.get("term", "?"),
            state.get("voted_for") or "-",
            state.get("commit_index", "?"),
            node_count // 2 + 1,
            node_count,
        ),
    )


def run_doctor(config_path=None, kind="server") -> int:
    global FAILURES
    FAILURES = 0
    path = _resolve_config_path(config_path, kind)
    if path is None:
        if config_path:
            print(
                "Config:    NOT FOUND: {} (current directory: {})".format(
                    Path(config_path), Path.cwd()
                ),
                file=sys.stderr,
            )
        else:
            print(
                "Config:    NOT FOUND. Pass the node configuration, for "
                "example:",
                file=sys.stderr,
            )
            print(
                "           ./cloudfs doctor --config cluster/server1/config.toml",
                file=sys.stderr,
            )
        return 2
    config = load_config(path, kind=kind)
    server = config.server
    client = config.client
    print("Config:    {}".format(path))
    print("Token:     {}".format(_token_fingerprint(server.cluster_token)))
    check_tls_files(server)
    check_ports(server)
    endpoint = check_prim(client, server)
    check_peers(server)
    check_election(server, endpoint)
    return 1 if FAILURES else 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="cloudfs doctor",
        description="Check a Cloud File Service configuration before starting it.",
    )
    parser.add_argument("--config", default=None, help="Path to a TOML config file.")
    parser.add_argument("--kind", default="server", choices=("server", "client"))
    args = parser.parse_args(argv)
    return run_doctor(args.config, args.kind)


if __name__ == "__main__":
    raise SystemExit(main())
