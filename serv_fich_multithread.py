#!/usr/bin/env python3

import logging
import os
import socket
import sys
from pathlib import Path

from app_logging import configure, set_node
from config import discover_server_config_path, load_config
from replication import parse_peers
from server_runtime import create_server
from version import __version__


def _local_addresses():
    addresses = {"127.0.0.1", "::1", "localhost"}
    try:
        hostname = socket.gethostname()
    except OSError:
        return addresses
    addresses.add(hostname)
    try:
        for info in socket.getaddrinfo(hostname, None):
            addresses.add(info[4][0])
    except OSError:
        pass
    return addresses


def _wrong_node_warning(server_id, advertised_host, local_addresses):
    """Return a message when the advertised endpoint is not on this host."""
    if not advertised_host or advertised_host in local_addresses:
        return None
    try:
        resolved = {
            info[4][0] for info in socket.getaddrinfo(advertised_host, None)
        }
    except OSError:
        resolved = set()
    if resolved & set(local_addresses):
        return None
    return (
        "server_id={} advertises {}, which does not belong to this host "
        "({}). You may be running another node's configuration.".format(
            server_id,
            advertised_host,
            ", ".join(sorted(local_addresses)),
        )
    )


def main():
    if "--version" in sys.argv[1:]:
        print("cloud-file-server {}".format(__version__))
        return 0
    if getattr(sys, "frozen", False):
        os.chdir(Path(sys.executable).resolve().parent)
    configure("server")
    log = logging.getLogger("server")
    if not os.environ.get("CONFIG_FILE"):
        for candidate in (Path("config") / "server.toml", Path("config.toml")):
            if candidate.is_file():
                os.environ["CONFIG_FILE"] = str(candidate.resolve())
                break
    config = load_config(kind="server")
    set_node(config.server.server_id)
    effective_config = discover_server_config_path()
    log.info(
        "effective config: %s server_id=%s role=%s",
        effective_config if effective_config is not None else "(defaults)",
        config.server.server_id,
        config.server.role,
    )
    local_addresses = _local_addresses()
    own_endpoints = [
        peer
        for peer in parse_peers(config.server.client_addresses)
        if peer.server_id == config.server.server_id
    ]
    for peer in own_endpoints:
        warning = _wrong_node_warning(
            config.server.server_id, peer.host, local_addresses
        )
        if warning:
            log.warning(warning)
    runtime = create_server(config)
    runtime.start()
    message = "TLS server {} listening on port {} (role {}).".format(
        __version__, runtime.port, config.server.role
    )
    print(message)
    log.info(message)
    try:
        runtime.serve_forever()
    except KeyboardInterrupt:
        log.info("server interrupted")
        runtime.stop()
    finally:
        runtime.store.close()


if __name__ == "__main__":
    main()
