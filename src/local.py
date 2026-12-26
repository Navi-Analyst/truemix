"""
local.py: start TrueMix on your own PC, safely (local mode, 2026-12-20).

Run:  python -m src.local            (or double-click TrueMix.bat in the project folder)

What it does: starts the dashboard with the "Run" page switched on, and only on this computer:
  - listens on 127.0.0.1 (this PC) only, so nobody else on your Wi-Fi or office network can open it;
  - keeps Streamlit's protections on (cross-site request checks), unlike the online code-space setup;
  - limits uploads to 200 MB per file;
  - opens your browser at http://localhost:8501.
The Run page itself only runs fixed TrueMix commands (never anything typed in), one at a time.

Plain `streamlit run app.py` still works, but without the Run page: local mode needs both the
TRUEMIX_LOCAL switch this launcher sets AND the server listening on this PC only.
"""

import os
import socket
import subprocess
import sys
import webbrowser

from src.core.paths import PROJECT_ROOT

PORT = 8501
MAX_UPLOAD_MB = 200


def command(port=PORT):
    """The exact command the launcher runs (a list, never a shell string)."""
    return [sys.executable, "-m", "streamlit", "run", str(PROJECT_ROOT / "app.py"),
            "--server.address=127.0.0.1", f"--server.port={port}",
            "--server.enableXsrfProtection=true", "--server.enableCORS=true",
            f"--server.maxUploadSize={MAX_UPLOAD_MB}", "--server.headless=false",
            "--browser.gatherUsageStats=false"]


def already_running(port=PORT):
    """True when something on this PC already listens on TrueMix's port (usually TrueMix in another window)."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", port)) == 0


def main():
    if already_running():
        print(f"TrueMix is already running in another window: opening it in your browser (http://localhost:{PORT}).")
        print("To load the newest version, close that other TrueMix window first, then double-click TrueMix.bat again.")
        webbrowser.open(f"http://localhost:{PORT}")
        return 0
    env = {**os.environ, "TRUEMIX_LOCAL": "1"}
    env.pop("TRUEMIX_READ_ONLY", None)
    print(f"Starting TrueMix on this PC only: http://localhost:{PORT}  (close this window to stop it)")
    return subprocess.call(command(), cwd=PROJECT_ROOT, env=env)


if __name__ == "__main__":
    sys.exit(main())
