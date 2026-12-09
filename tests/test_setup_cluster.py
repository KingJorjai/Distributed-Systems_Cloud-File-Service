import argparse
import tempfile
import unittest
from pathlib import Path

from config import _read_toml
from setup import _write_cluster


def cluster_args(**overrides):
    values = {
        "admin_user": "sar",
        "admin_password": "test-password",
        "reset_admin": False,
        "local": False,
        "port": 50022,
        "replication_port": 60022,
        "admin_port": 50090,
    }
    values.update(overrides)
    return argparse.Namespace(**values)


class ClusterSetupTests(unittest.TestCase):
    def test_non_local_cluster_honours_custom_ports(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _write_cluster(
                root,
                ["192.0.2.1", "192.0.2.2", "192.0.2.3"],
                cluster_args(),
            )

            secondary = _read_toml(root / "cluster" / "server2" / "config.toml")["server"]
            self.assertEqual(secondary["port"], 50022)
            self.assertEqual(secondary["replication_port"], 60022)
            self.assertEqual(secondary["admin_port"], 50090)
            self.assertIn("server1@192.0.2.1:60022", secondary["peers"])
            self.assertIn("server3@192.0.2.3:60022", secondary["peers"])
            self.assertEqual(secondary["primary"], "server1@192.0.2.1:60022")
            self.assertEqual(
                secondary["client_addresses"],
                "server1@192.0.2.1:50022,server2@192.0.2.2:50022,"
                "server3@192.0.2.3:50022",
            )

            readme = (root / "cluster" / "README.txt").read_text(encoding="utf-8")
            self.assertIn("60022/tcp", readme)
            self.assertIn("50022/tcp", readme)
            self.assertIn("cluster/serverN/config.toml", readme)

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

    def test_local_cluster_keeps_distinct_ports(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _write_cluster(
                root,
                ["127.0.0.1", "127.0.0.1", "127.0.0.1"],
                cluster_args(local=True),
            )

            first = _read_toml(root / "cluster" / "server1" / "config.toml")["server"]
            third = _read_toml(root / "cluster" / "server3" / "config.toml")["server"]
            self.assertEqual((first["port"], first["replication_port"]), (50022, 60022))
            self.assertEqual((third["port"], third["replication_port"]), (50024, 60024))


if __name__ == "__main__":
    unittest.main()
