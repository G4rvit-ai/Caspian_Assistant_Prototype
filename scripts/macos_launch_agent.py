#!/usr/bin/env python3
"""Install or remove Caspian's per-user macOS login agent."""

import argparse
import os
import plistlib
import subprocess
import sys
from pathlib import Path

LABEL = "com.g4rvitai.caspian-assistant"
PROJECT_ROOT = Path(__file__).resolve().parents[1]
PLIST_PATH = Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"
LOG_DIR = Path.home() / "Library" / "Logs" / "Caspian"


def build_agent_plist(
    project_root: Path = PROJECT_ROOT,
    python_path: Path | None = None,
    log_dir: Path = LOG_DIR,
) -> dict[str, object]:
    python = python_path or project_root / "venv" / "bin" / "python"
    return {
        "Label": LABEL,
        "ProgramArguments": [str(python), str(project_root / "main.py")],
        "WorkingDirectory": str(project_root),
        "RunAtLoad": True,
        "KeepAlive": False,
        "EnvironmentVariables": {
            "PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
            "PYTHONUNBUFFERED": "1",
        },
        "StandardOutPath": str(log_dir / "assistant.log"),
        "StandardErrorPath": str(log_dir / "assistant-error.log"),
    }


def _launchctl(
    *arguments: str, check: bool = True
) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        ["/bin/launchctl", *arguments],
        capture_output=True,
        text=True,
        check=False,
    )
    if check and result.returncode:
        detail = result.stderr.strip() or result.stdout.strip()
        raise RuntimeError(f"launchctl {' '.join(arguments)} failed: {detail}")
    return result


def install(python_path: Path | None = None) -> None:
    if sys.platform != "darwin":
        raise RuntimeError("Caspian's login agent can only be installed on macOS.")

    python = (python_path or PROJECT_ROOT / "venv" / "bin" / "python").expanduser()
    if not python.is_file():
        raise RuntimeError(
            f"Python interpreter not found at {python}. "
            "Install the project runtime dependencies for this interpreter first."
        )
    python = python.resolve()

    PLIST_PATH.parent.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    service = f"gui/{os.getuid()}/{LABEL}"
    if _launchctl("print", service, check=False).returncode == 0:
        _launchctl("bootout", service)

    temporary_path = PLIST_PATH.with_suffix(".plist.tmp")
    try:
        temporary_path.write_bytes(
            plistlib.dumps(build_agent_plist(python_path=python))
        )
        temporary_path.chmod(0o600)
        temporary_path.replace(PLIST_PATH)
    finally:
        temporary_path.unlink(missing_ok=True)

    _launchctl("bootstrap", f"gui/{os.getuid()}", str(PLIST_PATH))
    print("Caspian will start now and automatically at your next login.")
    print(f"Logs: {LOG_DIR}")
    print(
        "If macOS blocks voice input, allow microphone access for the Python "
        "interpreter in System Settings > Privacy & Security > Microphone."
    )


def uninstall() -> None:
    service = f"gui/{os.getuid()}/{LABEL}"
    if _launchctl("print", service, check=False).returncode == 0:
        _launchctl("bootout", service)
    if PLIST_PATH.exists():
        PLIST_PATH.unlink()
    print("Caspian's login agent has been removed.")


def status() -> int:
    service = f"gui/{os.getuid()}/{LABEL}"
    result = _launchctl("print", service, check=False)
    if result.returncode:
        print("Caspian's login agent is not loaded.")
        return 1
    print(result.stdout)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("install", "uninstall", "status"))
    parser.add_argument(
        "--python",
        type=Path,
        help="Python interpreter to run Caspian with (defaults to the project venv).",
    )
    args = parser.parse_args()
    try:
        if args.action == "install":
            install(args.python)
            return 0
        if args.action == "uninstall":
            uninstall()
            return 0
        return status()
    except (OSError, RuntimeError) as error:
        parser.error(str(error))
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
