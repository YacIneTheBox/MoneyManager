# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path

ROOT_DIR = Path(SPECPATH).resolve().parent

block_cipher = None

a = Analysis(
    [str(ROOT_DIR / "packaging" / "desktop_entry.py")],
    pathex=[str(ROOT_DIR)],
    binaries=[],
    datas=[
        (str(ROOT_DIR / "alembic"), "alembic"),
        (str(ROOT_DIR / "alembic.ini"), "."),
        (str(ROOT_DIR / "frontend" / "dist"), "frontend/dist"),
    ],
    hiddenimports=[
        "uvicorn.logging",
        "uvicorn.loops",
        "uvicorn.loops.auto",
        "uvicorn.protocols",
        "uvicorn.protocols.http",
        "uvicorn.protocols.http.auto",
        "uvicorn.protocols.websockets",
        "uvicorn.protocols.websockets.auto",
        "uvicorn.lifespan",
        "uvicorn.lifespan.on",
        "sqlalchemy.sql.default_comparator",
        "alembic",
        "app.db_crypto",
        "app.routers.auth",
        "app.routers.assistant",
        "app.routers.backup",
        "app.routers.catalog",
        "app.routers.experience",
        "app.routers.insights",
        "app.routers.profiles",
        "app.routers.weekly_planner",
        "sqlcipher3",
        "sqlcipher3.dbapi2",
        "jwt",
        "jwt.algorithms",
        "cryptography.hazmat.primitives.asymmetric.rsa",
        "cryptography.hazmat.primitives.ciphers.aead",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # Bibliothèques présentes dans l'environnement mais jamais utilisées par le moteur :
    # les embarquer alourdit le binaire, décompressé à chaque lancement.
    excludes=[
        "tkinter", "matplotlib", "scipy", "numpy", "pandas", "IPython",
        "weasyprint", "fontTools", "zopfli", "brotli", "brotlicffi", "pydyf", "tinycss2", "cssselect2",
        "pytest", "_pytest", "pluggy", "pytest_asyncio",
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="aura-engine",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
