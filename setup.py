"""First-run setup for Cloud File Service.

The module is intentionally dependency-light: it uses only the standard
library plus ``openssl`` (available on every supported Linux distribution)
and the project's own :mod:`config` / :mod:`file_store` helpers.
"""

from __future__ import annotations

import argparse
import ipaddress
import secrets
import socket
import subprocess
import sys
from pathlib import Path

from config import (
    ClientConfig,
    ServerConfig,
    save_client_config,
    save_server_config,
)
from file_store import FileStore
from version import __version__


def _is_ip(value: str) -> bool:
    try:
        ipaddress.ip_address(value)
        return True
    except ValueError:
        return False


def generate_certificates(cert_dir: Path, hosts: list[str]) -> None:
    """Create a CA and a server certificate with SANs for ``hosts``."""
    cert_dir.mkdir(parents=True, exist_ok=True)
    ca_key = cert_dir / "ca.key"
    ca_cert = cert_dir / "ca.crt"
    server_key = cert_dir / "server.key"
    server_csr = cert_dir / "server.csr"
    server_cert = cert_dir / "server.crt"
    ext_file = cert_dir / "server.ext"

    subprocess.run(
        ["openssl", "genrsa", "-out", str(ca_key), "2048"],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    subprocess.run(
        ["openssl", "req", "-x509", "-new", "-nodes", "-key", str(ca_key),
         "-sha256", "-days", "3650", "-out", str(ca_cert),
         "-subj", "/CN=Cloud File Service CA",
         "-addext", "basicConstraints=critical,CA:TRUE",
         "-addext", "keyUsage=critical,keyCertSign,cRLSign",
         "-addext", "subjectKeyIdentifier=hash"],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )

    subprocess.run(
        ["openssl", "genrsa", "-out", str(server_key), "2048"],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    # The private key must not be readable by other users.
    server_key.chmod(0o600)

    alt_names = []
    for i, host in enumerate(hosts, start=1):
        if _is_ip(host):
            alt_names.append("IP.{} = {}".format(i, host))
        else:
            alt_names.append("DNS.{} = {}".format(i, host))

    ext_file.write_text(
        "[req]\n"
        "distinguished_name = req_distinguished_name\n"
        "req_extensions = v3_req\n"
        "prompt = no\n"
        "[req_distinguished_name]\n"
        "CN = Cloud File Service\n"
        "[v3_req]\n"
        "keyUsage = critical, digitalSignature, keyEncipherment\n"
        "extendedKeyUsage = serverAuth, clientAuth\n"
        "basicConstraints = critical, CA:FALSE\n"
        "subjectKeyIdentifier = hash\n"
        "subjectAltName = @alt_names\n"
        "[v3_cert]\n"
        "keyUsage = critical, digitalSignature, keyEncipherment\n"
        "extendedKeyUsage = serverAuth, clientAuth\n"
        "basicConstraints = critical, CA:FALSE\n"
        "subjectKeyIdentifier = hash\n"
        "authorityKeyIdentifier = keyid,issuer\n"
        "subjectAltName = @alt_names\n"
        "[alt_names]\n" + "\n".join(alt_names) + "\n",
        encoding="utf-8",
    )

    subprocess.run(
        ["openssl", "req", "-new", "-key", str(server_key), "-out", str(server_csr),
         "-config", str(ext_file)],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    subprocess.run(
        ["openssl", "x509", "-req", "-in", str(server_csr),
         "-CA", str(ca_cert), "-CAkey", str(ca_key), "-CAcreateserial",
         "-out", str(server_cert), "-days", "825", "-sha256",
         "-extfile", str(ext_file), "-extensions", "v3_cert"],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )

    for leftover in (server_csr, ext_file, cert_dir / "ca.srl", ca_key):
        try:
            leftover.unlink()
        except FileNotFoundError:
            pass


def _detect_host() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"


def _admin_url_host(admin_host: str, fallback: str) -> str:
    """Host to show in admin URLs for a bind address (0.0.0.0 is not one)."""
    return fallback if admin_host in ("", "0.0.0.0") else admin_host


def _admin_password(provided: str | None) -> str:
    if provided:
        return provided
    return secrets.token_urlsafe(16)


PORT_RANGE_MIN = 50000
PORT_RANGE_MAX = 50100
PORTS_PER_NODE = 3
DEFAULT_BASE_PORT = 50000


def _validate_base_port(base_port, node_count=1):
    """Ensure a base port keeps every generated port inside the lab range."""
    if isinstance(base_port, bool) or not isinstance(base_port, int):
        raise ValueError("--base-port must be an integer.")
    if node_count < 1:
        raise ValueError("At least one node is required.")
    last_port = base_port + PORTS_PER_NODE * node_count - 1
    if base_port < PORT_RANGE_MIN or last_port > PORT_RANGE_MAX:
        raise ValueError(
            "--base-port {} is out of range for {} node(s): generated ports "
            "must stay within {}-{}.".format(base_port, node_count, PORT_RANGE_MIN, PORT_RANGE_MAX)
        )
    return base_port


def _resolve_base_port(args, node_count=1):
    base_port = getattr(args, "base_port", DEFAULT_BASE_PORT)
    if base_port is None:
        base_port = DEFAULT_BASE_PORT
    return _validate_base_port(base_port, node_count)


def _node_ports(base_port, index):
    """Return the three consecutive ports for zero-based node ``index``.

    Order is client, replication, admin. Node 1 gets ``base..base+2``, the
    next node the following three, and so on, with no overlap between nodes.
    """
    start = base_port + PORTS_PER_NODE * index
    return (start, start + 1, start + 2)


def _validate_setup_port(port, name):
    if isinstance(port, bool) or not isinstance(port, int):
        raise ValueError("{} must be an integer.".format(name))
    if not PORT_RANGE_MIN <= port <= PORT_RANGE_MAX:
        raise ValueError(
            "{} {} is outside the {}-{} port range.".format(
                name, port, PORT_RANGE_MIN, PORT_RANGE_MAX
            )
        )
    return port


def _single_ports(args):
    """Resolve the three ports for a single-node setup."""
    base_port = _resolve_base_port(args, 1)
    defaults = _node_ports(base_port, 0)
    ports = (
        getattr(args, "port", None) if getattr(args, "port", None) is not None else defaults[0],
        getattr(args, "replication_port", None)
        if getattr(args, "replication_port", None) is not None
        else defaults[1],
        getattr(args, "admin_port", None)
        if getattr(args, "admin_port", None) is not None
        else defaults[2],
    )
    names = ("--port", "--replication-port", "--admin-port")
    for name, port in zip(names, ports):
        _validate_setup_port(port, name)
    if len(set(ports)) != len(ports):
        raise ValueError("Server ports must all be different: {}.".format(", ".join(str(p) for p in ports)))
    return ports


def _write_single(root: Path, hosts: list[str], args) -> str:
    client_port, replication_port, admin_port = _single_ports(args)
    root = root.resolve()
    config_dir = root / "config"
    cert_dir = root / "certs"
    data_dir = root / "data"
    state_dir = root / "state"
    logs_dir = root / "logs"
    for directory in (config_dir, cert_dir, data_dir, state_dir, logs_dir):
        directory.mkdir(parents=True, exist_ok=True)

    primary_host = hosts[0]
    generate_certificates(cert_dir, hosts)

    admin_user = args.admin_user
    admin_password = _admin_password(args.admin_password)

    server_config = ServerConfig(
        host="0.0.0.0",
        port=client_port,
        files_path=str(data_dir),
        tls_cert_file=str(cert_dir / "server.crt"),
        tls_key_file=str(cert_dir / "server.key"),
        tls_ca_file=str(cert_dir / "ca.crt"),
        registration_enabled=True,
        server_id=args.server_id,
        role="primary",
        peers="",
        primary="",
        replication_host="0.0.0.0",
        replication_port=replication_port,
        cluster_token=secrets.token_urlsafe(24),
        admin_enabled=True,
        admin_host=args.admin_host,
        admin_port=admin_port,
        admin_addresses="{}@{}:{}".format(args.server_id, primary_host, admin_port),
        client_addresses="{}@{}:{}".format(args.server_id, primary_host, client_port),
        allow_admin_failover=False,
        admin_session_timeout=3600.0,
    )
    client_config = ClientConfig(
        server=primary_host,
        port=client_port,
        local_path=str(root / "client_files"),
        tls_ca_file=str(cert_dir / "ca.crt"),
        tls_server_name="",
        state_dir=str(state_dir),
        peers="",
    )

    save_server_config(config_dir / "server.toml", server_config)
    save_client_config(config_dir / "client.toml", client_config)

    # Bootstrap the admin account directly in the store.
    store = FileStore(str(data_dir))
    try:
        existing = store.get_user(admin_user)
    except Exception:
        existing = None
    if existing is None:
        store.ensure_bootstrap_user(
            admin_user, admin_password, "admin",
            created_at="1970-01-01T00:00:00+00:00",
        )
    elif args.reset_admin:
        store.set_password(admin_user, admin_password)
    store.close()

    return admin_user, admin_password, primary_host, client_port, admin_port


def _write_cluster(root: Path, hosts: list[str], args) -> str:
    for flag in ("port", "replication_port", "admin_port"):
        if getattr(args, flag, None) is not None:
            raise ValueError(
                "--{} cannot be used with --cluster; cluster ports come from "
                "--base-port (three consecutive ports per node).".format(
                    flag.replace("_", "-")
                )
            )
    base_port = _resolve_base_port(args, len(hosts))
    node_ports = [_node_ports(base_port, index) for index in range(len(hosts))]
    root = root.resolve()
    cluster_dir = root / "cluster"
    cluster_dir.mkdir(parents=True, exist_ok=True)

    admin_user = args.admin_user
    admin_password = _admin_password(args.admin_password)

    # A cluster whose nodes all run on this machine uses distinct ports.
    local = getattr(args, "local", False) or all(
        h in ("localhost", "127.0.0.1") for h in hosts
    )
    if local:
        # Use the loopback IP (not the "localhost" name) so replication and
        # client connections do not resolve to IPv6 while servers listen on IPv4.
        node_hosts = ["127.0.0.1" for _ in hosts]
    else:
        node_hosts = list(hosts)

    # One CA and one server certificate shared by every node.
    shared_cert_dir = cluster_dir / "shared-certs"
    cert_hosts = []
    for host in node_hosts + ["localhost", "127.0.0.1"]:
        if host not in cert_hosts:
            cert_hosts.append(host)
    generate_certificates(shared_cert_dir, cert_hosts)
    try:
        (shared_cert_dir / "ca.key").unlink()
    except FileNotFoundError:
        pass

    cluster_token = secrets.token_urlsafe(24)

    node_dirs = []
    for index, host in enumerate(node_hosts, start=1):
        node_id = "server{}".format(index)
        node_dir = cluster_dir / node_id
        cert_dir = node_dir / "certs"
        data_dir = node_dir / "data"
        logs_dir = node_dir / "logs"
        for directory in (cert_dir, data_dir, logs_dir):
            directory.mkdir(parents=True, exist_ok=True)
        for name in ("ca.crt", "server.crt", "server.key"):
            (cert_dir / name).write_bytes((shared_cert_dir / name).read_bytes())
        (cert_dir / "server.key").chmod(0o600)

        # Every node takes the next three consecutive ports: client,
        # replication, admin. The same scheme is used on one machine and on
        # separate machines, so the generated configs cannot disagree.
        client_port, replication_port, admin_port = node_ports[index - 1]

        peer_list = []
        for j, h in enumerate(node_hosts, start=1):
            if j == index:
                continue
            peer_list.append(
                "server{}@{}:{}".format(j, h, node_ports[j - 1][1])
            )
        peers = ",".join(peer_list)

        client_addresses = ",".join(
            "server{}@{}:{}".format(j, h, node_ports[j - 1][0])
            for j, h in enumerate(node_hosts, start=1)
        )
        admin_addresses = ",".join(
            "server{}@{}:{}".format(j, h, node_ports[j - 1][2])
            for j, h in enumerate(node_hosts, start=1)
        )

        # Secondaries point at the primary's replication endpoint.
        primary = (
            ""
            if index == 1
            else "server1@{}:{}".format(node_hosts[0], node_ports[0][1])
        )

        server_config = ServerConfig(
            host="0.0.0.0",
            port=client_port,
            files_path="data",
            tls_cert_file="certs/server.crt",
            tls_key_file="certs/server.key",
            tls_ca_file="certs/ca.crt",
            registration_enabled=True,
            server_id=node_id,
            role="primary" if index == 1 else "secondary",
            peers=peers,
            primary=primary,
            replication_host="0.0.0.0",
            replication_port=replication_port,
            cluster_token=cluster_token,
            admin_enabled=True,
            admin_host=args.admin_host,
            admin_port=admin_port,
            admin_addresses=admin_addresses,
            allow_admin_failover=True,
            admin_session_timeout=3600.0,
            client_addresses=client_addresses,
        )
        save_server_config(node_dir / "config.toml", server_config)

        store = FileStore(str(data_dir))
        try:
            existing = store.get_user(admin_user)
        except Exception:
            existing = None
        if existing is None:
            store.ensure_bootstrap_user(
                admin_user, admin_password, "admin",
                created_at="1970-01-01T00:00:00+00:00",
            )
        elif args.reset_admin:
            store.set_password(admin_user, admin_password)
        store.close()

        node_dirs.append((index, host, node_dir, client_port, replication_port, admin_port))

    # Shared client config at the root.
    cert_root = root / "certs"
    cert_root.mkdir(parents=True, exist_ok=True)
    for name in ("ca.crt",):
        (cert_root / name).write_bytes((shared_cert_dir / name).read_bytes())
    client_port0 = node_ports[0][0]
    peer_list_client = ",".join(
        "{}:{}".format(h, ports[0]) for h, ports in zip(node_hosts, node_ports)
    )
    client_config = ClientConfig(
        server="127.0.0.1" if local else hosts[0],
        port=client_port0,
        local_path=str(root / "client_files"),
        tls_ca_file=str(cert_root / "ca.crt"),
        tls_server_name="",
        state_dir=str(root / "state"),
        peers=peer_list_client,
    )
    config_dir = root / "config"
    config_dir.mkdir(parents=True, exist_ok=True)
    save_client_config(config_dir / "client.toml", client_config)

    # A per-node client config makes every copied node directory usable on its
    # own: the relative CA path resolves against the node's config file, so a
    # machine that only receives cluster/serverN still trusts the cluster CA.
    node_client_config = ClientConfig(
        server=client_config.server,
        port=client_config.port,
        local_path="client_files",
        tls_ca_file="certs/ca.crt",
        tls_server_name="",
        state_dir="state",
        peers=peer_list_client,
    )
    for _, _, node_dir, *_ in node_dirs:
        save_client_config(node_dir / "client.toml", node_client_config)

    # Per-node README.
    readme = cluster_dir / "README.txt"
    lines = [
        "Cloud File Service - cluster bundle",
        "University of the Basque Country (UPV/EHU) - Distributed Systems",
        "",
        "Admin user: {}".format(admin_user),
        "Admin password: {}".format(admin_password),
        "",
    ]
    if local:
        lines.append("All nodes run on this machine; each uses its own ports.")
        lines.append("")
        lines.append("Start each node in a separate terminal:")
        lines.append("")
        for index, host, node_dir, client_port, replication_port, admin_port in node_dirs:
            lines.append("  node {} (client {}, replication {}, admin {}):".format(
                index, client_port, replication_port, admin_port))
            lines.append("    cd {} && ../cloudfs server --config config.toml".format(
                node_dir.relative_to(root)))
            lines.append("")
        lines.append("Client (this machine):")
        lines.append("  ./cloudfs client --config cluster/server1/client.toml")
        lines.append("  Panel: https://{}:{}/".format(
            _admin_url_host(args.admin_host, "localhost"), node_ports[0][2]))
    else:
        lines.append("Each node uses three consecutive ports (client, replication, admin);")
        lines.append("every following node takes the next three:")
        lines.append("")
        for index, host, node_dir, client_port, replication_port, admin_port in node_dirs:
            lines.append("  node {} ({}): client {}, replication {}, admin {}".format(
                index, host, client_port, replication_port, admin_port))
        lines.append("")
        lines.append("Open those three TCP ports on each machine before starting the")
        lines.append("servers (for example with ufw on the machine that runs the node):")
        lines.append("")
        for index, host, node_dir, client_port, replication_port, admin_port in node_dirs:
            lines.append("  # node {} on {}".format(index, host))
            lines.append("  sudo ufw allow {}/tcp".format(client_port))
            lines.append("  sudo ufw allow {}/tcp".format(replication_port))
            lines.append("  sudo ufw allow {}/tcp".format(admin_port))
        lines.append("")
        lines.append("Copy each node directory to its machine and run the server:")
        lines.append("")
        for index, host, node_dir, client_port, replication_port, admin_port in node_dirs:
            lines.append("  node {} -> {}:".format(index, host))
            lines.append("    scp -r {} user@{}:~/cloudfs/".format(
                node_dir.name, host))
            lines.append(
                "    ssh user@{} 'cd ~/cloudfs/{} && ../cloudfs server --config config.toml'".format(
                    host, node_dir.name))
            lines.append("")
        lines.append("Or copy the whole cluster/ folder to every machine and run only its node:")
        lines.append("  ./cloudfs server --config cluster/serverN/config.toml")
        lines.append("")
        lines.append("Client (any machine):")
        lines.append("  ./cloudfs client --config cluster/serverN/client.toml")
        lines.append("  Panel: https://{}:{}/".format(
            _admin_url_host(args.admin_host, hosts[0]), node_ports[0][2]))
    readme.write_text("\n".join(lines) + "\n", encoding="utf-8")

    # Clean up shared cert staging? Keep it; it is small.
    return admin_user, admin_password


def _parse_hosts(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="cloudfs setup", description="Set up Cloud File Service.")
    parser.add_argument("--root", default=".", help="Target directory (default: current).")
    parser.add_argument("--cluster", default=None,
                        help="Comma-separated list of node IPs/hostnames for a replicated cluster.")
    parser.add_argument("--local", action="store_true", dest="local",
                        help="Run every cluster node on this machine using distinct ports.")
    parser.add_argument("--host", action="append", default=None,
                        help="Address (IP or hostname) to include as a certificate SAN. Repeatable.")
    parser.add_argument("--base-port", type=int, default=DEFAULT_BASE_PORT, dest="base_port",
                        help="First port of the 50000-50100 range (default 50000). Each server "
                             "takes three consecutive ports: client, replication, admin.")
    parser.add_argument("--port", type=int, default=None,
                        help="Client port for a single-node setup (default: --base-port).")
    parser.add_argument("--replication-port", type=int, default=None, dest="replication_port",
                        help="Replication port for a single-node setup (default: --base-port + 1).")
    parser.add_argument("--admin-host", default="127.0.0.1", dest="admin_host",
                        help="Admin panel bind address (default: 127.0.0.1; "
                             "use 0.0.0.0 for remote access and restrict it "
                             "with a firewall).")
    parser.add_argument("--admin-port", type=int, default=None, dest="admin_port",
                        help="Admin port for a single-node setup (default: --base-port + 2).")
    parser.add_argument("--server-id", default="server1", dest="server_id")
    parser.add_argument("--admin-user", default="sar", dest="admin_user")
    parser.add_argument("--admin-password", default=None, dest="admin_password")
    parser.add_argument("--reset-admin", action="store_true", dest="reset_admin")
    parser.add_argument("--yes", action="store_true", help="Non-interactive (accept defaults).")
    args = parser.parse_args(argv)

    root = Path(args.root)
    root.mkdir(parents=True, exist_ok=True)

    if args.cluster:
        hosts = _parse_hosts(args.cluster)
        if len(hosts) < 1:
            print("At least one host is required for --cluster.", file=sys.stderr)
            return 2
        try:
            admin_user, admin_password = _write_cluster(root, hosts, args)
        except ValueError as error:
            print("error: {}".format(error), file=sys.stderr)
            return 2
        print("")
        print("Cluster bundle created in {}/cluster/".format(root))
        print("Admin user:     {}".format(admin_user))
        print("Admin password: {}".format(admin_password))
        print("")
        if getattr(args, "local", False) or all(
            h in ("localhost", "127.0.0.1") for h in hosts
        ):
            print("Start each node in a separate terminal:")
            print("  ./cloudfs server --config cluster/server1/config.toml")
            print("  ./cloudfs server --config cluster/server2/config.toml")
            print("  ./cloudfs server --config cluster/server3/config.toml")
        else:
            base_port = _resolve_base_port(args, len(hosts))
            print("Each node takes three consecutive ports from port {}:".format(base_port))
            for index in range(len(hosts)):
                client_p, replication_p, admin_p = _node_ports(base_port, index)
                print("  server{}: client {}  replication {}  admin {}".format(
                    index + 1, client_p, replication_p, admin_p))
            print("Open each node's three ports on its machine (ufw, firewalld or the lab firewall).")
            print("")
            print("Copy each cluster/serverN directory next to the cloudfs binary and run:")
            print("  ./cloudfs server --config serverN/config.toml")
            print("Or keep the whole cluster/ folder on every machine and run:")
            print("  ./cloudfs server --config cluster/serverN/config.toml")
            print("")
            print("Check replication reachability from each node:")
            print("  ./cloudfs status --config cluster/serverN/config.toml")
        return 0

    hosts = args.host or []
    if not hosts:
        detected = _detect_host()
        hosts = [detected, "localhost", "127.0.0.1"]
        if not args.yes:
            print("No --host given; using detected address {} plus localhost.".format(detected))
    # de-duplicate while preserving order
    seen = set()
    unique_hosts = []
    for h in hosts:
        if h not in seen:
            seen.add(h)
            unique_hosts.append(h)
    hosts = unique_hosts

    try:
        admin_user, admin_password, primary_host, port, admin_port = _write_single(
            root, hosts, args
        )
    except ValueError as error:
        print("error: {}".format(error), file=sys.stderr)
        return 2

    print("")
    print("Cloud File Service {} is ready.".format(__version__))
    print("")
    print("  Root:       {}".format(root.resolve()))
    print("  Config:     {}/config/server.toml".format(root))
    print("  Data:       {}/data".format(root))
    print("  Certs:      {}/certs".format(root))
    print("")
    print("  Admin user:     {}".format(admin_user))
    print("  Admin password: {}".format(admin_password))
    print("")
    print("Start the server:")
    print("  ./cloudfs server")
    print("")
    print("Open the admin panel:")
    print("  https://{}:{}/".format(
        _admin_url_host(args.admin_host, primary_host), admin_port))
    if args.admin_host not in ("0.0.0.0", ""):
        print("  (bound to {}; use --admin-host 0.0.0.0 for remote access)"
              .format(args.admin_host))
    print("")
    print("Start the desktop client (another terminal):")
    print("  ./cloudfs client")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
