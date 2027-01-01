#!/usr/bin/env python3
"""Install or remove Caspian's per-user macOS login agent.

The agent launches Caspian.app's native executable directly so macOS attributes
microphone permission to the "Caspian" app bundle. It restarts after crashes
and stops cleanly when Caspian exits normally (for example "goodbye").
"""

import argparse
import os
import plistlib
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

LABEL = "com.g4rvitai.caspian-assistant"
PROJECT_ROOT = Path(__file__).resolve().parents[1]
APP_PATH = PROJECT_ROOT / "Caspian.app"
PLIST_PATH = Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"
LOG_DIR = Path.home() / "Library" / "Logs" / "Caspian"


def build_agent_plist(
    project_root: Path = PROJECT_ROOT,
    log_dir: Path = LOG_DIR,
    app_path: Path | None = None,
) -> dict[str, object]:
    app = Path(app_path) if app_path is not None else Path(project_root) / "Caspian.app"
    executable = app / "Contents" / "MacOS" / "Caspian"
    return {
        "Label": LABEL,
        "ProgramArguments": [str(executable)],
        "WorkingDirectory": str(project_root),
        "RunAtLoad": True,
        # Restart only after crashes/errors; a clean "goodbye" stops it.
        "KeepAlive": {"SuccessfulExit": False},
        "ThrottleInterval": 10,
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


def _build_app(python: Path) -> Path:
    try:
        from scripts.build_macos_app import build_app
    except ImportError:
        from build_macos_app import build_app
    return build_app(
        output=APP_PATH,
        project_root=PROJECT_ROOT,
        python_path=python,
        log_dir=LOG_DIR,
    )


def _stop_running_assistant() -> None:
    """Stop the assistant holding the single-instance lock, if it is running."""
    lock_path = Path(tempfile.gettempdir()) / "caspian-assistant.lock"
    try:
        pid = int(lock_path.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return
    command = subprocess.run(
        ["ps", "-p", str(pid), "-o", "command="],
        capture_output=True,
        text=True,
        check=False,
    ).stdout
    if "main.py" not in command:
        return
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    for _ in range(30):
        time.sleep(0.1)
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return


def install(python_path: Path | None = None) -> None:
    if sys.platform != "darwin":
        raise RuntimeError("Caspian's login agent can only be installed on macOS.")

    python = (python_path or PROJECT_ROOT / "venv" / "bin" / "python").expanduser()
    if not python.is_file():
        raise RuntimeError(
            f"Python interpreter not found at {python}. "
            "Install the project runtime dependencies for this interpreter first."
        )
    # Keep the venv symlink path; resolving it bypasses pyvenv.cfg and venv packages.
    python = python.absolute()

    PLIST_PATH.parent.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    _build_app(python)
    service = f"gui/{os.getuid()}/{LABEL}"
    if _launchctl("print", service, check=False).returncode == 0:
        _launchctl("bootout", service)
    _stop_running_assistant()

    temporary_path = PLIST_PATH.with_suffix(".plist.tmp")
    try:
        temporary_path.write_bytes(
            plistlib.dumps(build_agent_plist(project_root=PROJECT_ROOT, log_dir=LOG_DIR))
        )
        temporary_path.chmod(0o600)
        temporary_path.replace(PLIST_PATH)
    finally:
        temporary_path.unlink(missing_ok=True)

    # launchd can briefly reject a bootstrap while the old job is unloading.
    for attempt in range(6):
        try:
            _launchctl("bootstrap", f"gui/{os.getuid()}", str(PLIST_PATH))
            break
        except RuntimeError:
            if attempt == 5:
                raise
            time.sleep(0.5 * (attempt + 1))
    print("Caspian will start now and automatically at your next login.")
    print(f"Logs: {LOG_DIR}")
    print(
        "On first launch macOS asks for microphone access for 'Caspian'; click Allow. "
        "If no prompt appears, enable Caspian under System Settings > "
        "Privacy & Security > Microphone."
    )


def uninstall() -> None:
    service = f"gui/{os.getuid()}/{LABEL}"
    if _launchctl("print", service, check=False).returncode == 0:
        _launchctl("bootout", service)
    _stop_running_assistant()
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
        help="Python interpreter baked into Caspian.app (defaults to the project venv).",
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
