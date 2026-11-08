#!/usr/bin/env python3
"""
Lanceur Desktop Natif Aura Money (Zéro Terminal).
Démarre automatiquement le backend FastAPI sur 127.0.0.1:8000, attend qu'il soit prêt,
ouvre une fenêtre applicative dédiée sans barre d'adresse, et éteint proprement le
serveur à la fermeture de l'application.
"""
import atexit
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
VENV_PYTHON = ROOT_DIR / ".venv" / "bin" / "python"
PYTHON_BIN = str(VENV_PYTHON) if VENV_PYTHON.exists() else sys.executable
APP_URL = "http://127.0.0.1:8000"
HEALTH_URL = f"{APP_URL}/health"


def is_backend_healthy() -> bool:
    try:
        with urllib.request.urlopen(HEALTH_URL, timeout=1.0) as resp:
            return resp.status == 200
    except Exception:
        return False


def wait_for_backend(timeout_sec: float = 15.0) -> bool:
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        if is_backend_healthy():
            return True
        time.sleep(0.15)
    return False


def find_app_browser() -> list[str] | None:
    """Recherche un moteur supportant le mode fenêtre native (--app=URL sans barre d'outils)."""
    candidates = [
        "chromium",
        "google-chrome-stable",
        "google-chrome",
        "brave",
        "brave-browser",
        "vivaldi",
        "microsoft-edge",
    ]
    for bin_name in candidates:
        path = shutil.which(bin_name)
        if path:
            return [path, f"--app={APP_URL}", "--window-size=1340,880"]
    return None


def main() -> int:
    backend_proc: subprocess.Popen | None = None

    if not is_backend_healthy():
        backend_proc = subprocess.Popen(
            [PYTHON_BIN, str(ROOT_DIR / "packaging" / "desktop_entry.py")],
            cwd=str(ROOT_DIR),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        def _cleanup() -> None:
            if backend_proc and backend_proc.poll() is None:
                backend_proc.terminate()
                try:
                    backend_proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    backend_proc.kill()

        atexit.register(_cleanup)

        if not wait_for_backend():
            print("Erreur : Le moteur local Aura Money n'a pas pu démarrer sur 127.0.0.1:8000.", file=sys.stderr)
            return 1

    # 1. Essayer pywebview si installé
    try:
        import webview  # type: ignore

        webview.create_window(
            "Aura Money — Budget Dynamique & Coffre-fort Local",
            APP_URL,
            width=1340,
            height=880,
            min_size=(960, 640),
        )
        webview.start()
        return 0
    except ImportError:
        pass

    # 2. Mode fenêtre applicative native (--app)
    app_cmd = find_app_browser()
    if app_cmd:
        win_proc = subprocess.Popen(app_cmd)
        try:
            win_proc.wait()
        except KeyboardInterrupt:
            win_proc.terminate()
        return 0

    # 3. Fallback : ouverture navigateur standard + maintien du serveur actif
    import webbrowser

    webbrowser.open(APP_URL)
    if backend_proc:
        try:
            backend_proc.wait()
        except KeyboardInterrupt:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
