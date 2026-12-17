import contextlib
import io
import socket
import tempfile
import unittest
from pathlib import Path

from config import ServerConfig
from replication import ReplicationLog, parse_peers
from status import (
    _advertised_owner,
    _check_peer,
    _parse_prim,
    _replication_state,
    _resolve_config_path,
    run_status,
)


def free_port():
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    listener.close()
    return port


class StatusTests(unittest.TestCase):
    def test_missing_config_reports_actionable_error(self):
        with tempfile.TemporaryDirectory() as directory:
            missing = Path(directory) / "missing.toml"
            stdout = io.StringIO()
            stderr = io.StringIO()
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                code = run_status(str(missing))

        self.assertEqual(code, 2)
        self.assertIn("NOT FOUND", stderr.getvalue())
        self.assertIn(str(missing), stderr.getvalue())
        self.assertIn(str(Path.cwd()), stderr.getvalue())
        self.assertNotIn("Errno 2", stdout.getvalue())

    def test_unreachable_replication_peer_is_reported(self):
        port = free_port()
        config = ServerConfig(
            server_id="server1",
            peers="server2@127.0.0.1:{}".format(port),
            replication_timeout=0.2,
        )
        peer = parse_peers(config.peers)[0]

        error = _check_peer(config, peer)

        self.assertIsNotNone(error)
        self.assertTrue(error)

    def test_resolve_config_path_uses_explicit_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "server.toml"
            path.write_text("[server]\n", encoding="utf-8")

            self.assertEqual(_resolve_config_path(str(path), "server"), path)

    def test_client_kind_uses_the_client_port_and_skips_the_panel(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "client.toml"
            path.write_text(
                '[client]\nserver = "127.0.0.1"\nport = 51234\n',
                encoding="utf-8",
            )
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                run_status(str(path), kind="client")

        text = stdout.getvalue()
        self.assertIn("Server:    127.0.0.1:51234", text)
        self.assertNotIn("Panel:", text)

    def test_parse_prim_response(self):
        self.assertEqual(_parse_prim("OK127.0.0.1:50000"), ("127.0.0.1", 50000))
        self.assertIsNone(_parse_prim("ER13no primary"))
        self.assertIsNone(_parse_prim("OKwithout-port"))

    def test_advertised_owner_maps_endpoint_to_server_id(self):
        config = ServerConfig(
            client_addresses=(
                "server1@10.0.0.1:50000,server2@10.0.0.2:50003"
            )
        )

        self.assertEqual(
            _advertised_owner(config, ("10.0.0.2", 50003)), "server2"
        )
        self.assertIsNone(_advertised_owner(config, ("10.0.0.9", 50000)))
        self.assertIsNone(_advertised_owner(config, None))

    def test_replication_state_reads_the_node_database(self):
        with tempfile.TemporaryDirectory() as directory:
            log = ReplicationLog(Path(directory) / ".replication.sqlite3")
            try:
                log.advance_term(7)
                log.set_voted_for("server2")
                log.set_meta("commit_index", "4")
            finally:
                log.close()
            config = ServerConfig(files_path=directory)

            state = _replication_state(config)
            self.assertEqual(state["term"], "7")
            self.assertEqual(state["voted_for"], "server2")
            self.assertEqual(state["commit_index"], "4")

    def test_replication_state_without_database_is_none(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertIsNone(
                _replication_state(ServerConfig(files_path=directory))
            )

    def test_resolve_config_path_returns_none_for_missing_file(self):
        with tempfile.TemporaryDirectory() as directory:
            missing = Path(directory) / "missing.toml"
            self.assertIsNone(_resolve_config_path(str(missing), "server"))


if __name__ == "__main__":
    unittest.main()
