#!/usr/bin/env python3
"""
Point d'entrée autonome pour le sidecar backend compilé (PyInstaller / Tauri).
Écoute exclusivement sur 127.0.0.1 pour garantir l'isolation réseau locale.
"""
import os
import signal
import sys
import threading
import time
from pathlib import Path

import uvicorn

# S'assurer que le dossier racine est dans sys.path
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.main import app  # noqa: E402


def _process_alive(pid: int) -> bool:
    if sys.platform.startswith("win"):
        import ctypes

        SYNCHRONIZE = 0x00100000
        handle = ctypes.windll.kernel32.OpenProcess(SYNCHRONIZE, False, pid)
        if not handle:
            return False
        try:
            # WAIT_TIMEOUT (0x102) => le processus tourne encore
            return ctypes.windll.kernel32.WaitForSingleObject(handle, 0) == 0x102
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _watch_parent(server: uvicorn.Server) -> None:
    """
    Arrête le serveur si l'application Tauri parente disparaît (fermeture, crash, kill).
    Indispensable avec PyInstaller --onefile : le kill du sidecar ne tue que le bootloader
    et laisserait sinon ce processus orphelin, port 8000 toujours occupé.
    """
    raw_pid = os.environ.get("AURA_PARENT_PID")
    if not raw_pid or not raw_pid.isdigit():
        return
    parent_pid = int(raw_pid)

    def _loop() -> None:
        while not server.should_exit:
            if not _process_alive(parent_pid):
                server.should_exit = True
                # Si le serveur est bloqué, l'arrêt propre n'aboutit jamais et le port 8000
                # resterait occupé par un moteur figé : on force la sortie après un délai.
                time.sleep(5)
                os._exit(0)
            time.sleep(1.5)

    threading.Thread(target=_loop, name="aura-parent-watchdog", daemon=True).start()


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
    _watch_parent(server)

    server.run()


if __name__ == "__main__":
    main()
