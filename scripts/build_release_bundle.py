"""Build a self-contained PyInstaller bundle for one application component."""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMPONENTS = {
    "server": {
        "entrypoint": "serv_fich_multithread.py",
        "executable": "cloud-file-server",
        "readme": "README-server.txt",
        "data_directory": "files",
    },
    "client": {
        "entrypoint": "cli_fich.py",
        "executable": "cloud-file-client",
        "readme": "README-client.txt",
        "data_directory": "client_files",
        "hidden_imports": ["client_daemon", "daemon_service"],
    },
    "cloudfs": {
        "entrypoint": "cloudfs.py",
        "executable": "cloudfs",
        "readme": "README-client-gui.txt",
        "data_directory": "files",
        "hidden_imports": [
            "serv_fich_multithread",
            "gui_fich",
            "gui_app",
            "client_daemon",
            "daemon_service",
            "theme",
            "setup",
            "status",
            "config",
            "file_store",
            "server_runtime",
            "version",
            "app_logging",
            "tkinter",
            "_tkinter",
            "branding",
        ],
        "exclude_modules": ["PIL", "pystray", "tray"],
    },
    "client-gui-lite": {
        "entrypoint": "gui_fich.py",
        "executable": "cloud-file-client-gui",
        "readme": "README-client-gui.txt",
        "data_directory": "client_files",
        "windowed": True,
        "hidden_imports": [
            "client_daemon",
            "daemon_service",
            "gui_app",
            "theme",
        ],
        "exclude_modules": ["PIL", "pystray", "tray", "branding"],
    },
    "client-gui": {
        "entrypoint": "gui_fich.py",
        "executable": "cloud-file-client-gui",
        "readme": "README-client-gui.txt",
        "data_directory": "client_files",
        "windowed": True,
        "extra_data": ["docs/assets/brand/ehu-mark.png"],
        "hidden_imports": [
            "client_daemon",
            "daemon_service",
            "gui_app",
            "tray",
            "PIL",
            "pystray",
            "theme",
            "branding",
        ],
    },
}


def build_bundle(component: str, output_directory: Path, archive_format: str) -> Path:
    settings = COMPONENTS[component]
    work_directory = output_directory / "build"
    dist_directory = output_directory / "dist"
    staging_directory = output_directory / settings["executable"]
    work_directory.mkdir(parents=True, exist_ok=True)
    dist_directory.mkdir(parents=True, exist_ok=True)

    extra_binaries = []
    if sys.platform.startswith("linux") and (
        settings.get("windowed") or "gui_fich" in settings.get("hidden_imports", [])
    ):
        lib_directory = Path(sys.base_prefix) / "lib"
        for pattern in ("libtcl*.so*", "libtk*.so*"):
            for library in sorted(lib_directory.glob(pattern)):
                extra_binaries.extend(["--add-binary", "{}:.".format(library)])

    subprocess.run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "--clean",
            "--noconfirm",
            "--onedir",
            "--name",
            settings["executable"],
            "--paths",
            str(ROOT),
            "--distpath",
            str(dist_directory),
            "--workpath",
            str(work_directory),
            "--specpath",
            str(output_directory),
            *[
                item
                for module in settings.get("hidden_imports", [])
                for item in ("--hidden-import", module)
            ],
            *[
                item
                for module in settings.get("exclude_modules", [])
                for item in ("--exclude-module", module)
            ],
            *(["--windowed"] if settings.get("windowed") else []),
            *extra_binaries,
            *[
                item
                for data in settings.get("extra_data", [])
                for item in ("--add-data", "{}:{}".format(ROOT / data, Path(data).parent.as_posix()))
            ],
            str(ROOT / settings["entrypoint"]),
        ],
        check=True,
        cwd=ROOT,
    )

    built_directory = dist_directory / settings["executable"]
    if staging_directory.exists():
        shutil.rmtree(staging_directory)
    shutil.copytree(built_directory, staging_directory)
    if settings.get("extra_data"):
        for data in settings["extra_data"]:
            source = ROOT / data
            destination = staging_directory / Path(data).relative_to(".")
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)
    shutil.copy2(ROOT / "config.toml.example", staging_directory / "config.toml.example")
    shutil.copy2(
        ROOT / "distribution" / settings["readme"],
        staging_directory / settings["readme"],
    )
    (staging_directory / settings["data_directory"]).mkdir()

    archive_base = output_directory / settings["executable"]
    archive_path = Path(
        shutil.make_archive(
            str(archive_base),
            archive_format,
            root_dir=output_directory,
            base_dir=settings["executable"],
        )
    )
    return archive_path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("component", choices=sorted(COMPONENTS))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--archive-format", choices=("zip", "gztar"), required=True)
    args = parser.parse_args()

    args.output.mkdir(parents=True, exist_ok=True)
    archive = build_bundle(args.component, args.output, args.archive_format)
    print(archive)


if __name__ == "__main__":
    main()
