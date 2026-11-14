"""
Chiffrement au repos de la base SQLite via SQLCipher (AES-256).

- La clé brute (256 bits) provient de la variable d'environnement AURA_DB_KEY (64 caractères hex)
  ou, à défaut, d'un fichier de clé généré au premier lancement dans le dossier de configuration
  utilisateur (permissions 0600), volontairement séparé du fichier de base de données :
  une copie de budget.db (sauvegarde, cloud, clé USB) est illisible sans ce fichier.
- Une base existante en clair est convertie automatiquement (sqlcipher_export) puis vérifiée
  table par table avant de remplacer l'original.
"""
import os
import secrets
import sys
from pathlib import Path
from typing import Optional

APP_DIR_NAME = "AuraMoney"
KEY_ENV_VAR = "AURA_DB_KEY"
PLAINTEXT_HEADER = b"SQLite format 3\x00"

try:
    import sqlcipher3  # type: ignore
except ImportError:  # pragma: no cover - dépend de l'environnement
    sqlcipher3 = None


def is_available() -> bool:
    return sqlcipher3 is not None


def user_config_dir() -> Path:
    if sys.platform.startswith("win"):
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / APP_DIR_NAME


def user_data_dir() -> Path:
    if sys.platform.startswith("win"):
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / APP_DIR_NAME


def _validate_hex_key(value: str) -> str:
    value = value.strip().lower()
    if len(value) != 64 or any(c not in "0123456789abcdef" for c in value):
        raise RuntimeError(
            f"{KEY_ENV_VAR} doit contenir exactement 64 caractères hexadécimaux (clé 256 bits)."
        )
    return value


def load_or_create_key(key_path: Optional[Path] = None) -> str:
    """Retourne la clé SQLCipher (hex). La crée de façon sécurisée si elle n'existe pas."""
    env_key = os.environ.get(KEY_ENV_VAR)
    if env_key:
        return _validate_hex_key(env_key)

    key_path = key_path or Path(os.environ.get("AURA_DB_KEY_FILE") or user_config_dir() / "db.key")
    if key_path.exists():
        return _validate_hex_key(key_path.read_text(encoding="utf-8"))

    key_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(key_path.parent, 0o700)
    except OSError:
        pass
    new_key = secrets.token_hex(32)
    # O_EXCL : ne jamais écraser une clé existante (perte définitive des données)
    fd = os.open(str(key_path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(new_key)
    return new_key


def _key_pragma(hex_key: str) -> str:
    return f"\"x'{hex_key}'\""


def connect(db_path: Path, hex_key: str):
    """Ouvre une connexion SQLCipher déverrouillée (utilisée comme `creator` SQLAlchemy)."""
    conn = sqlcipher3.connect(str(db_path), check_same_thread=False)
    conn.execute(f"PRAGMA key = {_key_pragma(hex_key)}")
    conn.execute("PRAGMA foreign_keys = ON")
    # Lecture test : échoue immédiatement si la clé est incorrecte
    conn.execute("SELECT count(*) FROM sqlite_master").fetchone()
    return conn


def is_plaintext_database(db_path: Path) -> bool:
    if not db_path.exists() or db_path.stat().st_size == 0:
        return False
    with open(db_path, "rb") as fh:
        return fh.read(16) == PLAINTEXT_HEADER


def _table_counts(conn, schema: str = "main") -> dict:
    tables = [
        r[0]
        for r in conn.execute(
            f"SELECT name FROM {schema}.sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
    ]
    return {t: conn.execute(f'SELECT count(*) FROM {schema}."{t}"').fetchone()[0] for t in tables}


def encrypt_plaintext_database(db_path: Path, hex_key: str) -> None:
    """Convertit une base SQLite en clair en base SQLCipher, en vérifiant l'intégrité."""
    tmp_path = db_path.with_name(db_path.name + ".encrypting")
    if tmp_path.exists():
        tmp_path.unlink()

    src = sqlcipher3.connect(str(db_path))
    try:
        src.execute(f"ATTACH DATABASE ? AS encrypted KEY {_key_pragma(hex_key)}", (str(tmp_path),))
        src.execute("SELECT sqlcipher_export('encrypted')")
        user_version = src.execute("PRAGMA main.user_version").fetchone()[0]
        src.execute(f"PRAGMA encrypted.user_version = {int(user_version)}")
        if _table_counts(src, "main") != _table_counts(src, "encrypted"):
            raise RuntimeError("Vérification échouée : le contenu chiffré diffère de l'original.")
        src.execute("DETACH DATABASE encrypted")
    except Exception:
        src.close()
        if tmp_path.exists():
            tmp_path.unlink()
        raise
    src.close()

    # Contrôle final avec une connexion indépendante, puis remplacement atomique
    check = connect(tmp_path, hex_key)
    check.execute("PRAGMA integrity_check").fetchone()
    check.close()
    os.replace(tmp_path, db_path)
    for suffix in ("-journal", "-wal", "-shm"):
        leftover = db_path.with_name(db_path.name + suffix)
        if leftover.exists():
            leftover.unlink()
