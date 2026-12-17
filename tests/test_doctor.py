import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path

from doctor import run_doctor
from setup import main as setup_main


class DoctorTests(unittest.TestCase):
    def test_fresh_setup_has_private_key_and_reports_no_server(self):
        with tempfile.TemporaryDirectory() as directory:
            with contextlib.redirect_stdout(io.StringIO()):
                setup_main(["--root", directory, "--yes", "--host", "127.0.0.1"])
            config = Path(directory) / "config" / "server.toml"

            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                code = run_doctor(str(config))

        text = output.getvalue()
        self.assertEqual(code, 1)  # nothing is listening yet: PRIM fails
        if os.name != "nt":
            self.assertIn("[OK] private key mode: 600", text)
        self.assertIn("[OK] certificate:", text)
        self.assertIn("[FAIL] PRIM:", text)

    def test_missing_config_is_reported(self):
        with tempfile.TemporaryDirectory() as directory:
            missing = Path(directory) / "missing.toml"
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                code = run_doctor(str(missing))

        self.assertEqual(code, 2)
        self.assertIn(str(missing), stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
