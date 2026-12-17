"""Health check for a running Cloud File Service instance."""

from __future__ import annotations

import argparse
import hashlib
import http.client
import socket
import sqlite3
import ssl
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from config import (
    discover_client_config_path,
    discover_server_config_path,
    load_config,
)
from replication import PeerConnection, parse_peers


def _tls_context(ca_file: str):
    ctx = ssl.create_default_context(cafile=ca_file) if ca_file else ssl.create_default_context()
    ctx.check_hostname = False
    return ctx


def _target(value):
    return value if value and value != "0.0.0.0" else "127.0.0.1"


def _token_fingerprint(token):
    """Short, non-reversible fingerprint used to compare node tokens."""
    if not token:
        return "(empty)"
    return hashlib.sha256(token.encode("utf-8")).hexdigest()[:12]


def _resolve_config_path(config_path, kind):
    """Return the configuration file to check, or None if none was found."""
    if config_path:
        candidate = Path(config_path)
    elif kind == "client":
        candidate = discover_client_config_path()
    else:
        candidate = discover_server_config_path()
    if candidate is None:
        return None
    candidate = Path(candidate)
    return candidate if candidate.is_file() else None


def _parse_prim(response):
    """Parse an ``OKhost:port`` PRIM response into an endpoint."""
    if not response.startswith("OK"):
        return None
    host, _, port = response[2:].rpartition(":")
    try:
        return host, int(port)
    except ValueError:
        return None


def _advertised_owner(server, endpoint):
    """Return the server id that advertises ``endpoint``, if any."""
    if endpoint is None:
        return None
    for peer in parse_peers(server.client_addresses):
        if (peer.host, peer.port) == endpoint:
            return peer.server_id
    return None


def _replication_state(config):
    """Read the persisted election state of a node, if its DB exists."""
    server = getattr(config, "server", config)
    path = Path(server.files_path) / ".replication.sqlite3"
    if not path.is_file():
        return None
    try:
        connection = sqlite3.connect("file:{}?mode=ro".format(path), uri=True)
        try:
            rows = connection.execute("SELECT key, value FROM meta").fetchall()
        finally:
            connection.close()
    except sqlite3.Error:
        return None
    return dict(rows)


def _check_peer(server, peer):
    """Open a replication HELLO against one peer and return an error or None."""
    hello = {
        "id": server.server_id,
        "role": "status",
        "term": server.term,
        "last_term": 0,
        "last_index": 0,
        "commit_index": 0,
        "token": server.cluster_token,
    }
    connection = PeerConnection(server, peer, hello=hello)
    try:
        connection.connect()
    except Exception as error:  # diagnostics must never crash the check
        return "{}: {}".format(type(error).__name__, error)
    finally:
        connection.close()
    return None


def _check_peers(config):
    """Check every replication peer in parallel and return (peer, error) pairs."""
    server = getattr(config, "server", config)
    peers = parse_peers(server.peers)
    if not peers:
        return []
    with ThreadPoolExecutor(max_workers=len(peers)) as executor:
        errors = list(executor.map(lambda peer: _check_peer(server, peer), peers))
    return list(zip(peers, errors))


def _detected_configs():
    """List configuration files found around the current directory."""
    candidates = []
    for pattern in (
        "config/server.toml",
        "config/client.toml",
        "config.toml",
        "cluster/*/config.toml",
        "cluster/*/client.toml",
    ):
        candidates.extend(sorted(Path(".").glob(pattern)))
    return candidates


def run_status(config_path=None, kind="server") -> int:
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
                "Config:    NOT FOUND. Pass the node configuration, for example:",
                file=sys.stderr,
            )
            print(
                "           ./cloudfs status --config cluster/server1/config.toml",
                file=sys.stderr,
            )
        detected = _detected_configs()
        if detected:
            print("Detected configurations:", file=sys.stderr)
            for candidate in detected:
                print("           {}".format(candidate), file=sys.stderr)
        return 2
    config = load_config(path, kind=kind)
    server = config.server
    client = config.client

    failures = 0
    print("Config:    {}".format(path))
    if kind == "server":
        print("Token:     {}".format(_token_fingerprint(server.cluster_token)))

    host = _target(client.server or server.host)
    # A client config has no usable [server] section: its port is the
    # client port, and the admin panel does not exist on client machines.
    port = client.port if kind == "client" else server.port

    # 1. PRIM over TLS.
    prim_endpoint = None
    try:
        ctx = _tls_context(client.tls_ca_file or server.tls_ca_file)
        with socket.create_connection((host, port), timeout=5) as sock:
            with ctx.wrap_socket(sock, server_hostname=client.tls_server_name or None) as tls_sock:
                tls_sock.sendall(b"PRIM\r\n")
                response = b""
                while b"\n" not in response and len(response) < 256:
                    chunk = tls_sock.recv(64)
                    if not chunk:
                        break
                    response += chunk
        prim_text = response.decode("utf-8", "replace").strip()
        prim_endpoint = _parse_prim(prim_text)
        print("PRIM:      {} (advertised leader endpoint)".format(prim_text))
        if not response.startswith(b"OK"):
            # ER13 means this node does not know a primary: no leader exists.
            failures += 1
    except Exception as error:
        print("PRIM:      FAILED ({})".format(error))
        failures += 1

    # 2. Admin panel (it only exists on server machines).
    if kind == "server":
        try:
            ctx = _tls_context(client.tls_ca_file or server.tls_ca_file)
            conn = http.client.HTTPSConnection(
                _target(server.admin_host or client.server),
                server.admin_port,
                context=ctx,
                timeout=5,
            )
            conn.request("GET", "/")
            reply = conn.getresponse()
            print("Panel:     HTTP {} {}".format(reply.status, reply.reason))
            conn.close()
            if reply.status >= 400 and reply.status != 303:
                failures += 1
        except Exception as error:
            print("Panel:     FAILED ({})".format(error))
            failures += 1

    # 3. Replication peers. A cluster cannot elect a primary when the
    # replication port is unreachable, so report each peer explicitly.
    if kind == "server":
        try:
            checks = _check_peers(config)
        except Exception as error:
            print("Peers:     FAILED ({})".format(error))
            failures += 1
        else:
            for peer, error in checks:
                label = "{}@{}:{}".format(peer.server_id, peer.host, peer.port)
                if error is None:
                    print("Peer:      {} OK".format(label))
                else:
                    print("Peer:      {} FAILED ({})".format(label, error))
                    failures += 1

    # 4. Persisted election state. The static role/primary in the config is
    # bootstrap metadata; the election state is what the cluster follows.
    if kind == "server":
        state = _replication_state(config)
        if state is not None:
            leader_id = _advertised_owner(server, prim_endpoint)
            effective = (
                "leader"
                if leader_id == server.server_id
                else "follower" if leader_id else "unknown"
            )
            node_count = len(parse_peers(server.peers)) + 1
            print(
                "Role:      static={} effective={}".format(
                    server.role, effective
                )
            )
            print("Leader:    {}".format(leader_id or "-"))
            print("Term:      {}".format(state.get("term", "?")))
            print("Voted for: {}".format(state.get("voted_for") or "-"))
            print(
                "Quorum:    {} of {} node(s)".format(
                    node_count // 2 + 1, node_count
                )
            )
            print(
                "Commit:    {} (last index {} term {})".format(
                    state.get("commit_index", "?"),
                    state.get("last_index", "?"),
                    state.get("last_term", "?"),
                )
            )

    print("Server:    {}:{}".format(host, port))
    print("Admin:     {}:{}".format(_target(server.admin_host or client.server), server.admin_port))

    return 1 if failures else 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="cloudfs status", description="Check a Cloud File Service instance.")
    parser.add_argument("--config", default=None, help="Path to a TOML config file.")
    parser.add_argument("--kind", default="server", choices=("server", "client"))
    args = parser.parse_args(argv)
    return run_status(args.config, args.kind)


if __name__ == "__main__":
    raise SystemExit(main())
