#!/usr/bin/env python3
"""Unified offline entrypoint for the server and desktop client."""

import os
import sys
from pathlib import Path


def _chdir_to_exe():
    if getattr(sys, "frozen", False):
        os.chdir(Path(sys.executable).resolve().parent)


def _resolve_config_path(value, cwd):
    """Resolve --config against the caller's directory, before any chdir."""
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = Path(cwd) / path
    return path.resolve()


def _resolve_config_argument(arguments, cwd):
    """Return arguments with a relative --config resolved against cwd."""
    resolved = []
    i = 0
    while i < len(arguments):
        if arguments[i] == "--config" and i + 1 < len(arguments):
            resolved.extend(
                ["--config", str(_resolve_config_path(arguments[i + 1], cwd))]
            )
            i += 2
            continue
        resolved.append(arguments[i])
        i += 1
    return resolved


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    original_cwd = Path.cwd()

    if args and args[0] == "--daemon":
        from client_daemon import main as daemon_main

        return daemon_main(args[1:])

    if not args:
        args = ["client"]

    command = args[0]
    rest = args[1:]

    if command == "setup":
        from setup import main as setup_main

        return setup_main(rest)

    if command == "status":
        from status import main as status_main

        return status_main(rest)

    if command == "doctor":
        from doctor import main as doctor_main

        return doctor_main(rest)

    if command == "server":
        # Allow --config to be passed through to the server. Resolve it
        # before _chdir_to_exe(): a frozen bundle changes the working
        # directory, and a relative path must keep meaning what the caller
        # typed, not what it becomes next to the executable.
        config_path = None
        filtered = []
        i = 0
        while i < len(rest):
            if rest[i] == "--config" and i + 1 < len(rest):
                config_path = rest[i + 1]
                i += 2
                continue
            filtered.append(rest[i])
            i += 1
        if config_path is not None:
            os.environ["CONFIG_FILE"] = str(
                _resolve_config_path(config_path, original_cwd)
            )
        _chdir_to_exe()
        from config import ConfigurationError
        from serv_fich_multithread import main as server_main

        try:
            return server_main()
        except ConfigurationError as error:
            print("error: {}".format(error), file=sys.stderr)
            return 2

    if command == "client":
        # Same rule as the server: --config means what the caller typed,
        # not what it becomes next to the executable.
        rest = _resolve_config_argument(rest, original_cwd)
        _chdir_to_exe()
        from gui_fich import main as client_main

        return client_main(rest)

    if command in {"-h", "--help"}:
        print("Usage: cloudfs {setup|server|client|status|doctor} [options]")
        return 0
    if command == "--version":
        from version import __version__

        print("cloudfs {}".format(__version__))
        return 0

    # Backwards compatibility: treat unknown first token as client args.
    _chdir_to_exe()
    from gui_fich import main as client_main

    return client_main(args)


if __name__ == "__main__":
    raise SystemExit(main())
