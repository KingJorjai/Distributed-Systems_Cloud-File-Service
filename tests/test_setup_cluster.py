import argparse
import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path

from config import _read_toml
from setup import (
    _node_ports,
    _single_ports,
    _validate_base_port,
    _write_cluster,
)
from setup import (
    main as setup_main,
)


def cluster_args(**overrides):
    values = {
        "admin_user": "sar",
        "admin_password": "test-password",
        "reset_admin": False,
        "local": False,
        "base_port": 50030,
        "port": None,
        "replication_port": None,
        "admin_port": None,
        "admin_host": "127.0.0.1",
    }
    values.update(overrides)
    return argparse.Namespace(**values)


def single_args(**overrides):
    values = {
        "base_port": 50000,
        "port": None,
        "replication_port": None,
        "admin_port": None,
    }
    values.update(overrides)
    return argparse.Namespace(**values)


class PortAllocationTests(unittest.TestCase):
    def test_each_node_takes_the_next_three_consecutive_ports(self):
        self.assertEqual(_node_ports(50000, 0), (50000, 50001, 50002))
        self.assertEqual(_node_ports(50000, 1), (50003, 50004, 50005))
        self.assertEqual(_node_ports(50000, 2), (50006, 50007, 50008))

    def test_base_port_must_keep_generated_ports_in_range(self):
        self.assertEqual(_validate_base_port(50000, 3), 50000)
        self.assertEqual(_validate_base_port(50092, 3), 50092)
        for base_port, count in ((49999, 3), (50093, 3), (50099, 1), (60012, 1)):
            with self.assertRaises(ValueError):
                _validate_base_port(base_port, count)

    def test_single_ports_default_to_the_first_block(self):
        self.assertEqual(_single_ports(single_args()), (50000, 50001, 50002))

    def test_single_ports_honour_explicit_overrides(self):
        self.assertEqual(
            _single_ports(single_args(port=50012)),
            (50012, 50001, 50002),
        )
        with self.assertRaises(ValueError):
            _single_ports(single_args(replication_port=60012))
        with self.assertRaises(ValueError):
            _single_ports(single_args(port=50001))

    def test_cluster_rejects_granular_port_flags(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                _write_cluster(
                    Path(directory),
                    ["192.0.2.1", "192.0.2.2"],
                    cluster_args(port=50012),
                )

    def test_cli_rejects_out_of_range_base_port_without_traceback(self):
        with tempfile.TemporaryDirectory() as directory:
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                code = setup_main(
                    [
                        "--root",
                        directory,
                        "--cluster",
                        "192.0.2.1,192.0.2.2,192.0.2.3",
                        "--base-port",
                        "49999",
                    ]
                )

            self.assertEqual(code, 2)
            self.assertIn("--base-port", stderr.getvalue())
            self.assertNotIn("Traceback", stderr.getvalue())
            self.assertFalse((Path(directory) / "cluster").exists())


class ClusterSetupTests(unittest.TestCase):
    def test_non_local_cluster_uses_consecutive_port_blocks(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _write_cluster(
                root,
                ["192.0.2.1", "192.0.2.2", "192.0.2.3"],
                cluster_args(),
            )

            secondary = _read_toml(root / "cluster" / "server2" / "config.toml")["server"]
            self.assertEqual(secondary["port"], 50033)
            self.assertEqual(secondary["replication_port"], 50034)
            self.assertEqual(secondary["admin_port"], 50035)
            self.assertIn("server1@192.0.2.1:50031", secondary["peers"])
            self.assertIn("server3@192.0.2.3:50037", secondary["peers"])
            self.assertEqual(secondary["primary"], "server1@192.0.2.1:50031")
            self.assertEqual(
                secondary["client_addresses"],
                "server1@192.0.2.1:50030,server2@192.0.2.2:50033,"
                "server3@192.0.2.3:50036",
            )
            self.assertEqual(
                secondary["admin_addresses"],
                "server1@192.0.2.1:50032,server2@192.0.2.2:50035,"
                "server3@192.0.2.3:50038",
            )

            readme = (root / "cluster" / "README.txt").read_text(encoding="utf-8")
            self.assertIn("50031/tcp", readme)
            self.assertIn("50033/tcp", readme)
            self.assertIn("cluster/serverN/config.toml", readme)

    def test_default_base_port_is_50000(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _write_cluster(
                root,
                ["192.0.2.1", "192.0.2.2", "192.0.2.3"],
                cluster_args(base_port=50000),
            )

            configs = [
                _read_toml(root / "cluster" / "server{}".format(index) / "config.toml")["server"]
                for index in (1, 2, 3)
            ]
            self.assertEqual(
                [(c["port"], c["replication_port"], c["admin_port"]) for c in configs],
                [(50000, 50001, 50002), (50003, 50004, 50005), (50006, 50007, 50008)],
            )

            client = _read_toml(root / "config" / "client.toml")["client"]
            self.assertEqual(client["port"], 50000)
            self.assertEqual(
                client["peers"],
                "192.0.2.1:50000,192.0.2.2:50003,192.0.2.3:50006",
            )

    def test_each_node_gets_a_client_config_that_trusts_its_ca(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _write_cluster(
                root,
                ["192.0.2.1", "192.0.2.2", "192.0.2.3"],
                cluster_args(),
            )

            for index in (1, 2, 3):
                node_dir = root / "cluster" / "server{}".format(index)
                client = _read_toml(node_dir / "client.toml")["client"]
                self.assertEqual(client["server"], "192.0.2.1")
                self.assertEqual(client["port"], 50030)
                self.assertEqual(client["tls_ca_file"], "certs/ca.crt")
                self.assertEqual(client["local_path"], "client_files")
                self.assertEqual(client["state_dir"], "state")
                self.assertEqual(
                    client["peers"],
                    "192.0.2.1:50030,192.0.2.2:50033,192.0.2.3:50036",
                )
                self.assertTrue((node_dir / "certs" / "ca.crt").is_file())

            readme = (root / "cluster" / "README.txt").read_text(encoding="utf-8")
            self.assertIn("cluster/serverN/client.toml", readme)

    @unittest.skipIf(os.name == "nt", "Windows has no POSIX file modes")
    def test_node_private_keys_are_owner_only(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _write_cluster(
                root,
                ["192.0.2.1", "192.0.2.2", "192.0.2.3"],
                cluster_args(),
            )

            for index in (1, 2, 3):
                key = root / "cluster" / "server{}".format(index) / "certs" / "server.key"
                self.assertEqual(key.stat().st_mode & 0o777, 0o600)

    def test_admin_binds_to_loopback_by_default(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _write_cluster(root, ["192.0.2.1", "192.0.2.2", "192.0.2.3"], cluster_args())

            config = _read_toml(root / "cluster" / "server1" / "config.toml")["server"]
            self.assertEqual(config["admin_host"], "127.0.0.1")

    def test_admin_host_can_be_opened_explicitly(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _write_cluster(
                root,
                ["192.0.2.1", "192.0.2.2", "192.0.2.3"],
                cluster_args(admin_host="0.0.0.0"),
            )

            config = _read_toml(root / "cluster" / "server1" / "config.toml")["server"]
            self.assertEqual(config["admin_host"], "0.0.0.0")
            readme = (root / "cluster" / "README.txt").read_text(encoding="utf-8")
            self.assertIn("https://192.0.2.1:", readme)

    def test_all_nodes_share_one_cluster_token(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _write_cluster(
                root,
                ["192.0.2.1", "192.0.2.2", "192.0.2.3"],
                cluster_args(),
            )

            tokens = {
                _read_toml(
                    root / "cluster" / "server{}".format(index) / "config.toml"
                )["server"]["cluster_token"]
                for index in (1, 2, 3)
            }

            self.assertEqual(len(tokens), 1)
            self.assertTrue(tokens.pop())

    def test_local_cluster_uses_the_same_port_blocks(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _write_cluster(
                root,
                ["127.0.0.1", "127.0.0.1", "127.0.0.1"],
                cluster_args(local=True),
            )

            first = _read_toml(root / "cluster" / "server1" / "config.toml")["server"]
            third = _read_toml(root / "cluster" / "server3" / "config.toml")["server"]
            self.assertEqual(
                (first["port"], first["replication_port"], first["admin_port"]),
                (50030, 50031, 50032),
            )
            self.assertEqual(
                (third["port"], third["replication_port"], third["admin_port"]),
                (50036, 50037, 50038),
            )


if __name__ == "__main__":
    unittest.main()
