import contextlib
import io
import socket
import tempfile
import unittest
from pathlib import Path

from config import ServerConfig
from replication import parse_peers
from status import _check_peer, _resolve_config_path, run_status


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
        self.assertIn("--config", stderr.getvalue())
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
        self.assertIn("ConnectionRefusedError", error)

    def test_resolve_config_path_uses_explicit_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "server.toml"
            path.write_text("[server]\n", encoding="utf-8")

            self.assertEqual(_resolve_config_path(str(path), "server"), path)

    def test_resolve_config_path_returns_none_for_missing_file(self):
        with tempfile.TemporaryDirectory() as directory:
            missing = Path(directory) / "missing.toml"
            self.assertIsNone(_resolve_config_path(str(missing), "server"))


if __name__ == "__main__":
    unittest.main()
