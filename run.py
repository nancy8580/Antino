"""One-command start: create .venv, install requirements, run the app.

Uses only the standard library, because it has to work before anything is
installed. Safe to run again: each step is skipped when it is already done.
"""

import os
import socket
import subprocess
import sys
import venv
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
VENV_DIR = PROJECT_ROOT / ".venv"
REQUIREMENTS = PROJECT_ROOT / "requirements.txt"
# Copy of requirements.txt saved after a successful install.
INSTALLED_MARKER = VENV_DIR / "installed-requirements.txt"
HOST = "127.0.0.1"
PORT = 8000


def check_python_version() -> None:
    """Stop early with a clear message if Python is too old for the app."""
    if sys.version_info < (3, 11):
        sys.exit(f"Python 3.11 or newer is needed; this is {sys.version.split()[0]}.")


def venv_python() -> Path:
    """Return the path of Python inside .venv, which differs on Windows."""
    if os.name == "nt":
        return VENV_DIR / "Scripts" / "python.exe"
    return VENV_DIR / "bin" / "python"


def ensure_venv() -> None:
    """Create .venv the first time; do nothing if it already exists."""
    if venv_python().exists():
        return
    print("Creating virtual environment in .venv ...")
    venv.create(VENV_DIR, with_pip=True)


def install_requirements() -> None:
    """Install requirements only when requirements.txt changed since the last install.

    Comparing against a saved copy keeps a second run fast and works offline.
    """
    wanted = REQUIREMENTS.read_text(encoding="utf-8")
    if INSTALLED_MARKER.exists() and INSTALLED_MARKER.read_text(encoding="utf-8") == wanted:
        return
    print("Installing requirements ...")
    command = [str(venv_python()), "-m", "pip", "install", "-r", str(REQUIREMENTS)]
    subprocess.run(command, check=True)
    INSTALLED_MARKER.write_text(wanted, encoding="utf-8")


def port_is_free() -> bool:
    """Check whether nothing is listening on the app's port yet."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(1)
        return probe.connect_ex((HOST, PORT)) != 0


def start_app() -> int:
    """Run the web server until it is stopped, and return its exit code."""
    print(f"Starting Northwind Labs HRMS on http://localhost:{PORT}  (Ctrl+C to stop)")
    command = [
        str(venv_python()), "-m", "uvicorn", "app.main:create_app", "--factory",
        "--host", HOST, "--port", str(PORT),
    ]
    return subprocess.run(command, cwd=PROJECT_ROOT).returncode


def main() -> None:
    """Run the setup steps in order, then start the app.

    The port is checked last, so a busy port never stops the first-run setup:
    .venv and the requirements are ready, and the next run starts at once.
    """
    check_python_version()
    ensure_venv()
    install_requirements()
    if not port_is_free():
        sys.exit(f"Port {PORT} is already in use. Is the app already running? "
                 f"Open http://localhost:{PORT} or stop the other program first.")
    try:
        sys.exit(start_app())
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
