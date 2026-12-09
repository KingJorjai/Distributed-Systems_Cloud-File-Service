"""Health check for a running Cloud File Service instance."""

from __future__ import annotations

import argparse
import hashlib
import http.client
import socket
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


def run_status(config_path=None, kind="server") -> int:
    path = _resolve_config_path(config_path, kind)
    if path is None:
        print(
            "Config:    NOT FOUND. Pass the node configuration, for example:",
            file=sys.stderr,
        )
        print(
            "           ./cloudfs status --config cluster/server1/config.toml",
            file=sys.stderr,
        )
        return 2
    config = load_config(path, kind=kind)
    server = config.server
    client = config.client

    failures = 0
    print("Config:    {}".format(path))
    if kind == "server":
        print("Token:     {}".format(_token_fingerprint(server.cluster_token)))

    host = _target(client.server or server.host)
    port = server.port or client.port

    # 1. PRIM over TLS.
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
        print("PRIM:      {}".format(response.decode("utf-8", "replace").strip()))
        if not response.startswith(b"OK"):
            # ER13 means this node does not know a primary: no leader exists.
            failures += 1
    except Exception as error:
        print("PRIM:      FAILED ({})".format(error))
        failures += 1

    # 2. Admin panel.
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
