import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import cloudfs


class ResolveConfigPathTests(unittest.TestCase):
    def test_relative_path_uses_the_caller_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            cwd = Path(directory)

            self.assertEqual(
                cloudfs._resolve_config_path("cluster/server2/config.toml", cwd),
                (cwd / "cluster" / "server2" / "config.toml").resolve(),
            )

    def test_absolute_path_is_kept(self):
        with tempfile.TemporaryDirectory() as directory:
            absolute = Path(directory) / "config.toml"

            self.assertEqual(
                cloudfs._resolve_config_path(str(absolute), "/"),
                absolute.resolve(),
            )


class ResolveConfigArgumentTests(unittest.TestCase):
    def test_relative_config_is_resolved_and_other_arguments_kept(self):
        with tempfile.TemporaryDirectory() as directory:
            cwd = Path(directory)

            self.assertEqual(
                cloudfs._resolve_config_argument(
                    ["--config", "node/client.toml", "--debug"], cwd
                ),
                [
                    "--config",
                    str((cwd / "node" / "client.toml").resolve()),
                    "--debug",
                ],
            )

    def test_arguments_without_config_are_unchanged(self):
        self.assertEqual(
            cloudfs._resolve_config_argument(["one", "two"], "/tmp"),
            ["one", "two"],
        )


class MainConfigTests(unittest.TestCase):
    def test_server_config_is_resolved_before_chdir(self):
        with tempfile.TemporaryDirectory() as caller, tempfile.TemporaryDirectory() as exe:
            original_cwd = Path.cwd()
            captured = {}

            def fake_chdir():
                os.chdir(exe)

            def fake_server_main():
                captured["config_file"] = os.environ.get("CONFIG_FILE")
                captured["cwd"] = Path.cwd()
                return 0

            try:
                os.chdir(caller)
                with patch.object(cloudfs, "_chdir_to_exe", side_effect=fake_chdir), \
                        patch("serv_fich_multithread.main", side_effect=fake_server_main), \
                        patch.dict(os.environ, {}, clear=False):
                    os.environ.pop("CONFIG_FILE", None)
                    code = cloudfs.main(
                        ["server", "--config", "cluster/server2/config.toml"]
                    )
            finally:
                os.chdir(original_cwd)
                os.environ.pop("CONFIG_FILE", None)

            self.assertEqual(code, 0)
            self.assertEqual(
                captured["config_file"],
                str((Path(caller) / "cluster" / "server2" / "config.toml").resolve()),
            )
            self.assertEqual(Path(captured["cwd"]).resolve(), Path(exe).resolve())

    def test_client_config_is_resolved_before_chdir(self):
        with tempfile.TemporaryDirectory() as caller, tempfile.TemporaryDirectory() as exe:
            original_cwd = Path.cwd()
            captured = {}

            def fake_chdir():
                os.chdir(exe)

            def fake_client_main(arguments):
                captured["arguments"] = list(arguments)
                return 0

            try:
                os.chdir(caller)
                with patch.object(cloudfs, "_chdir_to_exe", side_effect=fake_chdir), \
                        patch("gui_fich.main", side_effect=fake_client_main):
                    code = cloudfs.main(
                        ["client", "--config", "cluster/server1/client.toml"]
                    )
            finally:
                os.chdir(original_cwd)

            self.assertEqual(code, 0)
            self.assertEqual(
                captured["arguments"],
                [
                    "--config",
                    str(
                        (
                            Path(caller) / "cluster" / "server1" / "client.toml"
                        ).resolve()
                    ),
                ],
            )

    def test_missing_server_config_reports_a_clean_error(self):
        with tempfile.TemporaryDirectory() as directory:
            original_cwd = Path.cwd()
            missing = Path(directory) / "missing.toml"
            previous = os.environ.pop("CONFIG_FILE", None)
            stderr = io.StringIO()
            try:
                os.chdir(directory)
                # No file handlers: an open log file cannot be removed on
                # Windows and this test is about the error message.
                with patch("serv_fich_multithread.configure", return_value=None), \
                        contextlib.redirect_stderr(stderr):
                    code = cloudfs.main(["server", "--config", str(missing)])
            finally:
                os.chdir(original_cwd)
                os.environ.pop("CONFIG_FILE", None)
                if previous is not None:
                    os.environ["CONFIG_FILE"] = previous

        self.assertEqual(code, 2)
        self.assertIn("configuration file not found", stderr.getvalue())
        # --config is resolved, so compare the resolved path: on Windows
        # TemporaryDirectory may hand out an 8.3 short name.
        self.assertIn(str(missing.resolve()), stderr.getvalue())
        self.assertNotIn("Traceback", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
