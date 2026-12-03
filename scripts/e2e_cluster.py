"""End-to-end smoke test for a 3-node replicated cluster on one machine.

Runs against the *source* tree. Validates the flow the course demonstration
relies on:

  * cluster setup on one machine with three loopback addresses/ports,
  * all three servers reach primary/secondary,
  * PRIM reports the primary,
  * failover (stop the primary, elect a new one, restart the old one).

Usage::

    python scripts/e2e_cluster.py [--workdir /tmp/e2e] [--keep]

Exit code 0 on success, non-zero on any failure.
"""

from __future__ import annotations

import argparse
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PYTHON = sys.executable
MAKE_CERTS = ROOT / "packaging" / "tools" / "make-certs.sh"


def _run(cmd, cwd=None, env=None, check=True, timeout=60):
    result = subprocess.run(
        cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout
    )
    if check and result.returncode != 0:
        raise RuntimeError(
            "command failed ({}): {}\nstdout: {}\nstderr: {}".format(
                result.returncode, " ".join(cmd), result.stdout, result.stderr
            )
        )
    return result


def _prim(host, port, ca_file):
    import ssl

    ctx = ssl.create_default_context(cafile=ca_file)
    ctx.check_hostname = False
    with socket.create_connection((host, port), timeout=5) as sock:
        with ctx.wrap_socket(sock, server_hostname=None) as tls:
            tls.sendall(b"PRIM\r\n")
            data = b""
            while b"\n" not in data and len(data) < 256:
                chunk = tls.recv(64)
                if not chunk:
                    break
                data += chunk
    return data.decode("utf-8", "replace").strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workdir", default=None)
    parser.add_argument("--keep", action="store_true")
    args = parser.parse_args()

    tmp = Path(args.workdir) if args.workdir else Path(tempfile.mkdtemp(prefix="e2e-cluster-"))
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)

    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT) + os.pathsep + env.get("PYTHONPATH", "")

    try:
        # 1. Generate certs
        print("== generate certs ==")
        cert_dir = tmp / "certs"
        cert_dir.mkdir()
        _run(["bash", str(MAKE_CERTS), "--out", str(cert_dir),
              "--host", "127.0.0.1", "--host", "localhost"], cwd=str(tmp))
        # copy certs to each node
        for i in (1, 2, 3):
            (tmp / "node{}".format(i) / "certs").mkdir(parents=True, exist_ok=True)
            (tmp / "node{}".format(i) / "data").mkdir(parents=True, exist_ok=True)
            for name in ("ca.crt", "server.crt", "server.key"):
                shutil.copy2(cert_dir / name, tmp / "node{}".format(i) / "certs" / name)

        # 2. Create configs (single-machine: different ports)
        print("== create configs ==")
        token = "e2e-test-token"
        client_addrs = "server1@127.0.0.1:50012,server2@127.0.0.1:50013,server3@127.0.0.1:50014"
        admin_addrs = "server1@127.0.0.1:50080,server2@127.0.0.1:50081,server3@127.0.0.1:50082"
        for i in (1, 2, 3):
            cport = 50011 + i
            rport = 60011 + i
            aport = 50079 + i
            peers = ",".join(
                "server{}@127.0.0.1:{}".format(j, 60011 + j)
                for j in (1, 2, 3) if j != i
            )
            role = "primary" if i == 1 else "secondary"
            cfg = tmp / "node{}".format(i) / "config.toml"
            cfg.write_text("""[server]
host = "0.0.0.0"
port = {cport}
files_path = "data"
tls_cert_file = "certs/server.crt"
tls_key_file = "certs/server.key"
tls_ca_file = "certs/ca.crt"
registration_enabled = true
server_id = "server{i}"
role = "{role}"
peers = "{peers}"
primary = ""
replication_host = "0.0.0.0"
replication_port = {rport}
cluster_token = "{token}"
term = 1
replication_timeout = 2.0
heartbeat_interval = 0.5
failure_timeout = 2.0
election_timeout = 1.0
client_addresses = "{client_addrs}"
admin_enabled = true
admin_host = "0.0.0.0"
admin_port = {aport}
admin_addresses = "{admin_addrs}"
allow_admin_failover = true
admin_session_timeout = 3600.0
""".format(i=i, cport=cport, rport=rport, aport=aport, role=role,
           peers=peers, token=token, client_addrs=client_addrs,
           admin_addrs=admin_addrs))

        # 3. Start all three servers
        print("== start servers ==")
        procs = []
        for i in (1, 2, 3):
            p = subprocess.Popen(
                [PYTHON, str(ROOT / "serv_fich_multithread.py")],
                cwd=str(tmp / "node{}".format(i)),
                env={**env, "CONFIG_FILE": str((tmp / "node{}".format(i) / "config.toml").resolve()),
                     "APP_PASSWORD_SAR": "demo-password", "APP_PASSWORD_SZA": "demo-password"},
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            procs.append(p)
        time.sleep(8)
        for i, p in enumerate(procs, 1):
            if p.poll() is not None:
                raise RuntimeError("server{} exited early (code {})".format(i, p.returncode))

        # 4. PRIM should report primary on port 50012
        print("== PRIM (initial) ==")
        prim = _prim("127.0.0.1", 50012, str(tmp / "node1" / "certs" / "ca.crt"))
        print("   ", prim)
        if prim != "OK127.0.0.1:50012":
            raise RuntimeError("unexpected PRIM: {}".format(prim))

        # 5. Failover: kill primary, wait, check new primary
        print("== failover ==")
        procs[0].terminate()
        procs[0].wait(timeout=10)
        time.sleep(7)
        new_prim = None
        for port, ca in ((50013, tmp / "node2" / "certs" / "ca.crt"),
                         (50014, tmp / "node3" / "certs" / "ca.crt")):
            try:
                r = _prim("127.0.0.1", port, str(ca))
                if r.startswith("OK"):
                    new_prim = r
                    break
            except Exception:
                pass
        print("   new primary:", new_prim)
        if new_prim is None or "50012" in (new_prim or ""):
            raise RuntimeError("failover did not elect a new primary: {}".format(new_prim))

        # 6. Restart old primary, verify it rejoins (PRIM still points to new primary)
        print("== rejoin ==")
        p = subprocess.Popen(
            [PYTHON, str(ROOT / "serv_fich_multithread.py")],
            cwd=str(tmp / "node1"),
            env={**env, "CONFIG_FILE": str((tmp / "node1" / "config.toml").resolve()),
                 "APP_PASSWORD_SAR": "demo-password", "APP_PASSWORD_SZA": "demo-password"},
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        procs[0] = p
        time.sleep(6)
        # PRIM on new primary should still point to new primary
        check = _prim("127.0.0.1", int(new_prim.split(":")[1]), str(tmp / "node2" / "certs" / "ca.crt"))
        print("   PRIM after rejoin:", check)
        if check != new_prim:
            raise RuntimeError("rejoin changed primary unexpectedly: {} vs {}".format(check, new_prim))

        print("\nE2E CLUSTER TEST PASSED")
        return 0
    except Exception as exc:
        print("\nE2E CLUSTER TEST FAILED: {}".format(exc), file=sys.stderr)
        return 1
    finally:
        for p in procs:
            try:
                p.terminate()
                p.wait(timeout=5)
            except Exception:
                p.kill()
        if not args.keep and args.workdir is None:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
