#!/usr/bin/env python3
"""Build a double-clickable Caspian.app launcher for this project.

The app is a tiny native macOS bundle (LSUIElement, no Dock icon) that starts
the project's venv Python as a child process. Running through an app bundle
lets macOS attribute microphone permission to "Caspian" instead of denying
microphone audio to a bare Python process started by launchd.

Requires the Xcode Command Line Tools (clang), which Homebrew also needs.
"""

import argparse
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = PROJECT_ROOT / "Caspian.app"
LOG_DIR = Path.home() / "Library" / "Logs" / "Caspian"


def app_info_plist() -> dict[str, object]:
    return {
        "CFBundleName": "Caspian",
        "CFBundleDisplayName": "Caspian",
        "CFBundleIdentifier": "com.g4rvitai.caspian-assistant",
        "CFBundleExecutable": "Caspian",
        "CFBundlePackageType": "APPL",
        "CFBundleShortVersionString": "1.0",
        "CFBundleVersion": "1",
        "LSUIElement": True,
        "LSMinimumSystemVersion": "12.0",
        "NSMicrophoneUsageDescription": (
            "Caspian listens for the wake word and your voice commands."
        ),
    }


def c_string(value: object) -> str:
    text = str(value)
    text = text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
    return f'"{text}"'


def launcher_source(
    project_root: Path, python_path: Path, log_dir: Path = LOG_DIR
) -> str:
    """Return the C source for the native app launcher."""
    main_py = Path(project_root) / "main.py"
    log_file = Path(log_dir) / "assistant.log"
    return f"""#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>

static const char *PROJECT_DIR = {c_string(project_root)};
static const char *PYTHON_PATH = {c_string(python_path)};
static const char *MAIN_PY = {c_string(main_py)};
static const char *LOG_DIR = {c_string(log_dir)};
static const char *LOG_FILE = {c_string(log_file)};

int main(void) {{
    mkdir(LOG_DIR, 0700);
    pid_t pid = fork();
    if (pid < 0) {{
        perror("fork");
        return 1;
    }}
    if (pid == 0) {{
        if (chdir(PROJECT_DIR) != 0) _exit(1);
        FILE *log = fopen(LOG_FILE, "a");
        if (log != NULL) {{
            dup2(fileno(log), STDOUT_FILENO);
            dup2(fileno(log), STDERR_FILENO);
            fclose(log);
        }}
        execl(PYTHON_PATH, PYTHON_PATH, MAIN_PY, (char *)NULL);
        _exit(127);
    }}
    int status = 0;
    while (waitpid(pid, &status, 0) < 0) {{
        if (errno != EINTR) return 1;
    }}
    if (WIFEXITED(status)) return WEXITSTATUS(status);
    if (WIFSIGNALED(status)) return 128 + WTERMSIG(status);
    return 1;
}}
"""


def build_app(
    output: Path = DEFAULT_OUTPUT,
    project_root: Path = PROJECT_ROOT,
    python_path: Path | None = None,
    log_dir: Path = LOG_DIR,
) -> Path:
    if sys.platform != "darwin":
        raise RuntimeError("Caspian.app can only be built on macOS.")
    marker = subprocess.run(
        ["xcode-select", "-p"], capture_output=True, text=True, check=False
    )
    if marker.returncode != 0:
        raise RuntimeError(
            "Xcode Command Line Tools are required to build Caspian.app. "
            "Install them with: xcode-select --install"
        )
    compiler = shutil.which("clang")
    if not compiler:
        raise RuntimeError("clang was not found on PATH.")

    project_root = Path(project_root).expanduser().absolute()
    # Keep the venv symlink path intact; resolving it would bypass pyvenv.cfg.
    python = (python_path or project_root / "venv" / "bin" / "python").expanduser()
    if not python.is_file():
        raise FileNotFoundError(
            f"Python interpreter not found at {python}. "
            "Create the project virtual environment first."
        )
    python = python.absolute()

    output = Path(output).expanduser()
    contents = output / "Contents"
    macos = contents / "MacOS"
    if macos.exists():
        shutil.rmtree(macos)
    macos.mkdir(parents=True, exist_ok=True)

    with open(contents / "Info.plist", "wb") as plist_file:
        plistlib.dump(app_info_plist(), plist_file)
    (contents / "PkgInfo").write_text("APPL????", encoding="utf-8")

    source_path = macos / "Caspian.c"
    source_path.write_text(
        launcher_source(project_root, python, Path(log_dir)), encoding="utf-8"
    )
    launcher = macos / "Caspian"
    compiled = subprocess.run(
        [compiler, "-O2", "-Wall", "-Wextra", "-o", str(launcher), str(source_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    source_path.unlink(missing_ok=True)
    if compiled.returncode != 0 or not launcher.is_file():
        raise RuntimeError(
            "Could not compile Caspian.app launcher: "
            + (compiled.stderr.strip() or "clang failed")
        )
    launcher.chmod(0o755)

    # iCloud adds com.apple.provenance xattrs, which block codesign.
    subprocess.run(
        ["xattr", "-cr", str(output)], capture_output=True, check=False
    )
    # Ad-hoc signature keeps local launches smooth on Apple Silicon.
    subprocess.run(
        ["codesign", "--force", "--deep", "--sign", "-", str(output)],
        capture_output=True,
        check=False,
    )
    return output


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help=f"Where to create the app bundle (default: {DEFAULT_OUTPUT}).",
    )
    args = parser.parse_args()
    try:
        output = build_app(args.output)
    except (FileNotFoundError, RuntimeError) as error:
        print(error, file=sys.stderr)
        return 1
    print(f"Built {output}")
    print("Double-click it in Finder, or drag it to /Applications or the Dock.")
    print("Logs: ~/Library/Logs/Caspian/assistant.log")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
