import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import daemon_client


class EnsureDaemonTests(unittest.TestCase):
    def test_daemon_receives_an_absolute_config_and_a_writable_cwd(self):
        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / "node" / "client.toml"
            client = MagicMock()
            client.request.return_value = {"ok": True}
            attempts = {"count": 0}

            def fake_connect(path=None):
                attempts["count"] += 1
                if attempts["count"] == 1:
                    raise ConnectionError("not running")
                return client

            with patch("daemon_client.connect", side_effect=fake_connect), \
                    patch("daemon_client.subprocess.Popen") as popen:
                result = daemon_client.ensure_daemon(str(config_path))

        self.assertIs(result, client)
        command = popen.call_args[0][0]
        config_index = command.index("--config")
        self.assertEqual(command[config_index + 1], str(config_path.resolve()))
        cwd = Path(popen.call_args[1]["cwd"])
        self.assertNotEqual(cwd.name, "_internal")


if __name__ == "__main__":
    unittest.main()
