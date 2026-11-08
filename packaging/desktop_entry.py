#!/usr/bin/env python3
"""
Point d'entrée autonome pour le sidecar backend compilé (PyInstaller / Tauri).
Écoute exclusivement sur 127.0.0.1 pour garantir l'isolation réseau locale.
"""
import os
import signal
import sys
from pathlib import Path

import uvicorn

# S'assurer que le dossier racine est dans sys.path
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.main import app  # noqa: E402


def main() -> None:
    host = "127.0.0.1"
    port = int(os.environ.get("AURA_PORT", "8000"))

    config = uvicorn.Config(
        app=app,
        host=host,
        port=port,
        log_level="info",
        access_log=False,
    )
    server = uvicorn.Server(config)

    def _handle_shutdown(signum, frame):
        server.should_exit = True

    signal.signal(signal.SIGTERM, _handle_shutdown)
    signal.signal(signal.SIGINT, _handle_shutdown)

    server.run()


if __name__ == "__main__":
    main()
