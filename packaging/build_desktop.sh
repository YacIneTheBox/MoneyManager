#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

echo "=================================================================="
echo "  Aura Money — Pipeline de Packaging Desktop Natif (Phase 1)"
echo "=================================================================="

# 1. Compilation du Frontend React + TypeScript + Tailwind
echo "[1/3] Compilation du Frontend (Vite + TypeScript)..."
(cd "$ROOT_DIR/frontend" && npm run build)

# 2. Compilation du Sidecar Python (PyInstaller)
echo "[2/3] Compilation du Sidecar Backend FastAPI (aura-engine)..."
if ! "$ROOT_DIR/.venv/bin/python" -c "import PyInstaller" 2>/dev/null; then
    echo "Installation de PyInstaller dans .venv..."
    "$ROOT_DIR/.venv/bin/pip" install pyinstaller
fi

"$ROOT_DIR/.venv/bin/pyinstaller" --clean --noconfirm "$ROOT_DIR/packaging/aura-engine.spec"

mkdir -p "$ROOT_DIR/frontend/src-tauri/binaries"
ARCH_TRIPLE="$(uname -m)-unknown-linux-gnu"
cp "$ROOT_DIR/dist/aura-engine" "$ROOT_DIR/frontend/src-tauri/binaries/aura-engine-$ARCH_TRIPLE"
cp "$ROOT_DIR/dist/aura-engine" "$ROOT_DIR/frontend/src-tauri/binaries/aura-engine"
echo "Sidecar généré : frontend/src-tauri/binaries/aura-engine-$ARCH_TRIPLE"

# 3. Packaging Tauri (si Rust/Cargo est installé)
echo "[3/3] Vérification de la chaîne de compilation Rust / Tauri..."
if command -v cargo >/dev/null 2>&1; then
    echo "Rust détecté ($(rustc --version)). Lancement du build Tauri..."
    (cd "$ROOT_DIR/frontend" && npx @tauri-apps/cli build)
else
    echo "------------------------------------------------------------------"
    echo "NOTE : Le binaire autonome 'dist/aura-engine' est prêt !"
    echo "Pour compiler en plus l'installeur Tauri (.deb / .AppImage), installez Rust :"
    echo "  sudo pacman -S rust webkit2gtk-4.1   (Manjaro / Arch)"
    echo "ou utilisez immédiatement le lanceur natif : ./scripts/run_desktop.py"
    echo "------------------------------------------------------------------"
fi
