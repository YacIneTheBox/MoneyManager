from datetime import datetime, timezone
import json
import logging
import os
import secrets
import sys
import threading
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from alembic import command
from alembic.config import Config
from fastapi import Request
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker, DeclarativeBase
from sqlalchemy.pool import QueuePool

from app import db_crypto

logger = logging.getLogger(__name__)

# Ressources embarquées (alembic, frontend/dist) : dossier du projet ou bundle PyInstaller
BASE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))


def _resolve_data_dir() -> Path:
    """
    Dossier des données utilisateur.
    - AURA_DATA_DIR si défini ;
    - application packagée : dossier de données utilisateur de l'OS (le bundle PyInstaller
      est extrait dans un dossier temporaire supprimé à chaque fermeture) ;
    - développement : racine du projet.
    """
    env_dir = os.environ.get("AURA_DATA_DIR")
    if env_dir:
        return Path(env_dir).expanduser()
    if getattr(sys, "frozen", False):
        return db_crypto.user_data_dir()
    return Path(__file__).resolve().parent.parent


DATA_DIR = _resolve_data_dir()
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / "budget.db"
SQLALCHEMY_DATABASE_URL = f"sqlite:///{DB_PATH}"

# Chiffrement au repos SQLCipher. Désactivable uniquement de façon explicite (déconseillé).
DB_ENCRYPTION_ENABLED = os.environ.get("AURA_ALLOW_PLAINTEXT_DB") != "1"


def _build_engine_for_path(db_path: Path):
    db_path.parent.mkdir(parents=True, exist_ok=True)
    db_url = f"sqlite:///{db_path}"
    if not DB_ENCRYPTION_ENABLED:
        logger.warning("AURA_ALLOW_PLAINTEXT_DB=1 : base de données NON chiffrée (%s).", db_path)
        return create_engine(db_url, connect_args={"check_same_thread": False})

    if not db_crypto.is_available():
        raise RuntimeError(
            "Le module 'sqlcipher3' est requis pour chiffrer la base de données "
            "(pip install sqlcipher3-binary). Pour forcer une base en clair : AURA_ALLOW_PLAINTEXT_DB=1."
        )

    hex_key = db_crypto.load_or_create_key()
    if db_crypto.is_plaintext_database(db_path):
        logger.warning("Base en clair détectée : chiffrement SQLCipher de %s ...", db_path)
        db_crypto.encrypt_plaintext_database(db_path, hex_key)
        logger.warning("Base chiffrée avec succès.")

    # QueuePool explicite : l'URL "sqlite://" ferait choisir à SQLAlchemy un SingletonThreadPool
    # (prévu pour une base en mémoire mono-thread). Celui-ci partage une connexion entre requêtes
    # async concurrentes et ferme des connexions encore utilisées par d'autres threads, ce qui
    # provoque des segfaults / blocages de SQLCipher dès que le frontend lance des requêtes en parallèle.
    return create_engine(
        "sqlite://",
        creator=lambda path=db_path, key=hex_key: db_crypto.connect(path, key),
        poolclass=QueuePool,
        pool_size=5,
        max_overflow=10,
        pool_timeout=15,
    )


def _build_engine():
    return _build_engine_for_path(DB_PATH)


engine = _build_engine()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

DEFAULT_PROFILE_ID = "default"
DEFAULT_PROFILE_NAME = "Profil 1"


class ProfileDatabaseManager:
    """
    Gère des profils totalement isolés, chacun stocké dans son propre fichier SQLite/SQLCipher.
    - Le profil par défaut ("default", affiché "Profil 1") pointe vers budget.db.
    - Chaque nouveau profil possède sa propre base dans profiles/<profile_id>.db.
    """

    def __init__(self, data_dir: Path, reuse_default_engine: bool = False) -> None:
        self.data_dir = Path(data_dir)
        self.registry_path = self.data_dir / "profiles.json"
        self.profiles_dir = self.data_dir / "profiles"
        self._reuse_default_engine = reuse_default_engine
        self._lock = threading.RLock()
        self._engines: Dict[str, object] = {}
        self._session_factories: Dict[str, sessionmaker] = {}
        self._migrated: set[str] = set()

    def _default_registry(self) -> dict:
        return {
            "active_profile_id": DEFAULT_PROFILE_ID,
            "profiles": [
                {
                    "id": DEFAULT_PROFILE_ID,
                    "name": DEFAULT_PROFILE_NAME,
                    "db_file": "budget.db",
                    "is_default": True,
                    "created_at": datetime.now(timezone.utc).isoformat(),
                }
            ],
        }

    def _write_registry(self, registry: dict) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        tmp_path = self.registry_path.with_name(self.registry_path.name + ".tmp")
        tmp_path.write_text(json.dumps(registry, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp_path, self.registry_path)

    def _load_registry(self) -> dict:
        with self._lock:
            if not self.registry_path.exists():
                return self._default_registry()
            try:
                raw = json.loads(self.registry_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                return self._default_registry()

            profiles = raw.get("profiles")
            if not isinstance(profiles, list) or not profiles:
                return self._default_registry()

            # Garantit la présence du profil par défaut ("budget.db")
            if not any(p.get("id") == DEFAULT_PROFILE_ID for p in profiles):
                profiles.insert(0, self._default_registry()["profiles"][0])
                raw["profiles"] = profiles
            active_id = raw.get("active_profile_id")
            if not any(p.get("id") == active_id for p in profiles):
                raw["active_profile_id"] = DEFAULT_PROFILE_ID
            return raw

    def _find_entry(self, registry: dict, profile_id: str) -> Optional[dict]:
        for entry in registry.get("profiles", []):
            if entry.get("id") == profile_id:
                return entry
        return None

    def _validate_name(self, name: str) -> str:
        clean = (name or "").strip()
        if not clean:
            raise ValueError("Le nom du profil ne peut pas être vide.")
        if len(clean) > 60:
            raise ValueError("Le nom du profil ne peut pas dépasser 60 caractères.")
        return clean

    def list_profiles(self) -> Tuple[str, List[dict]]:
        with self._lock:
            registry = self._load_registry()
            return registry["active_profile_id"], [dict(p) for p in registry["profiles"]]

    def get_active_profile_id(self) -> str:
        with self._lock:
            return self._load_registry()["active_profile_id"]

    def resolve_profile_id(self, requested_id: Optional[str] = None) -> str:
        with self._lock:
            registry = self._load_registry()
            if requested_id:
                clean = requested_id.strip()
                if clean and self._find_entry(registry, clean) is not None:
                    return clean
            return registry["active_profile_id"]

    def get_db_path(self, profile_id: str) -> Path:
        with self._lock:
            registry = self._load_registry()
            entry = self._find_entry(registry, profile_id)
            if entry is None:
                raise KeyError(f"Profil introuvable : {profile_id}")
            root_resolved = self.data_dir.resolve()
            if profile_id == DEFAULT_PROFILE_ID:
                target = (self.data_dir / "budget.db").resolve()
            else:
                db_file = Path(str(entry["db_file"])).name
                target = (self.profiles_dir / db_file).resolve()
            if not target.is_relative_to(root_resolved):
                raise ValueError("Chemin de base de données de profil invalide.")
            return target

    def get_engine(self, profile_id: Optional[str] = None):
        with self._lock:
            pid = self.resolve_profile_id(profile_id)
            if pid in self._engines:
                return self._engines[pid]

            db_path = self.get_db_path(pid)
            use_module_engine = self._reuse_default_engine and pid == DEFAULT_PROFILE_ID
            eng = engine if use_module_engine else _build_engine_for_path(db_path)
            if pid not in self._migrated:
                run_database_migrations(eng)
                self._migrated.add(pid)
            self._engines[pid] = eng
            self._session_factories[pid] = (
                SessionLocal
                if use_module_engine
                else sessionmaker(autocommit=False, autoflush=False, bind=eng)
            )
            return eng

    def get_session_factory(self, profile_id: Optional[str] = None) -> sessionmaker:
        with self._lock:
            pid = self.resolve_profile_id(profile_id)
            if pid not in self._session_factories:
                self.get_engine(pid)
            return self._session_factories[pid]

    def create_profile(self, name: str, activate: bool = True) -> dict:
        clean_name = self._validate_name(name)
        with self._lock:
            registry = self._load_registry()
            profile_id = f"profile_{secrets.token_hex(6)}"
            db_file = f"{profile_id}.db"
            self.profiles_dir.mkdir(parents=True, exist_ok=True)
            entry = {
                "id": profile_id,
                "name": clean_name,
                "db_file": db_file,
                "is_default": False,
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
            registry["profiles"].append(entry)
            if activate:
                registry["active_profile_id"] = profile_id
            self._write_registry(registry)
            try:
                self.get_engine(profile_id)
            except Exception:
                # Annule l'enregistrement si l'initialisation/migration échoue
                registry["profiles"] = [p for p in registry["profiles"] if p["id"] != profile_id]
                if registry.get("active_profile_id") == profile_id:
                    registry["active_profile_id"] = DEFAULT_PROFILE_ID
                self._write_registry(registry)
                raise
            return dict(entry)

    def rename_profile(self, profile_id: str, new_name: str) -> dict:
        clean_name = self._validate_name(new_name)
        with self._lock:
            registry = self._load_registry()
            entry = self._find_entry(registry, profile_id)
            if entry is None:
                raise KeyError(f"Profil introuvable : {profile_id}")
            entry["name"] = clean_name
            self._write_registry(registry)
            return dict(entry)

    def activate_profile(self, profile_id: str) -> dict:
        with self._lock:
            registry = self._load_registry()
            entry = self._find_entry(registry, profile_id)
            if entry is None:
                raise KeyError(f"Profil introuvable : {profile_id}")
            self.get_engine(profile_id)
            registry["active_profile_id"] = profile_id
            self._write_registry(registry)
            return dict(entry)

    def delete_profile(self, profile_id: str) -> str:
        with self._lock:
            if profile_id == DEFAULT_PROFILE_ID:
                raise ValueError("Le profil principal ne peut pas être supprimé (vous pouvez le renommer).")
            registry = self._load_registry()
            entry = self._find_entry(registry, profile_id)
            if entry is None:
                raise KeyError(f"Profil introuvable : {profile_id}")

            db_path = self.get_db_path(profile_id)
            eng = self._engines.pop(profile_id, None)
            self._session_factories.pop(profile_id, None)
            self._migrated.discard(profile_id)
            if eng is not None:
                eng.dispose()

            for candidate in [
                db_path,
                db_path.with_name(db_path.name + "-wal"),
                db_path.with_name(db_path.name + "-shm"),
                db_path.with_name(db_path.name + "-journal"),
            ]:
                if candidate.exists():
                    candidate.unlink()

            registry["profiles"] = [p for p in registry["profiles"] if p["id"] != profile_id]
            if registry.get("active_profile_id") == profile_id:
                registry["active_profile_id"] = DEFAULT_PROFILE_ID
            self._write_registry(registry)
            return registry["active_profile_id"]

    def dispose_all(self) -> None:
        with self._lock:
            for pid, eng in list(self._engines.items()):
                if self._reuse_default_engine and pid == DEFAULT_PROFILE_ID:
                    continue
                eng.dispose()
            self._engines.clear()
            self._session_factories.clear()
            self._migrated.clear()


profile_manager = ProfileDatabaseManager(DATA_DIR, reuse_default_engine=True)


def get_request_profile_id(request: Optional[Request] = None) -> str:
    requested = request.headers.get("X-Profile-Id") if request is not None else None
    return profile_manager.resolve_profile_id(requested)


class Base(DeclarativeBase):
    pass


def get_db(request: Request = None):
    pid = get_request_profile_id(request)
    factory = profile_manager.get_session_factory(pid)
    db = factory()
    try:
        yield db
    finally:
        db.close()


def run_database_migrations(target_engine=None) -> None:
    """
    Exécute automatiquement les migrations Alembic au démarrage.
    Si une base budget.db pré-Alembic existe déjà, la tamponne (stamp) à la révision 0001
    sans perte de données avant d'appliquer les nouvelles révisions vers 'head'.
    """
    active_engine = target_engine or engine
    alembic_ini_path = BASE_DIR / "alembic.ini"

    if not alembic_ini_path.exists():
        Base.metadata.create_all(bind=active_engine)
        return

    alembic_cfg = Config(str(alembic_ini_path))
    alembic_cfg.set_main_option("script_location", str(BASE_DIR / "alembic"))
    alembic_cfg.attributes["configure_logger"] = False

    with active_engine.connect() as conn:
        # Les migrations "batch" de SQLite recréent les tables : la vérification des clés
        # étrangères doit être suspendue (hors transaction), puis vérifiée à la fin.
        conn.exec_driver_sql("PRAGMA foreign_keys=OFF")
        conn.commit()
        try:
            with conn.begin():
                _run_migrations_on_connection(conn, alembic_cfg)
            violations = conn.exec_driver_sql("PRAGMA foreign_key_check").fetchall()
            if violations:
                raise RuntimeError(f"Migration : clés étrangères incohérentes {violations[:5]}")
        finally:
            conn.exec_driver_sql("PRAGMA foreign_keys=ON")
            conn.commit()


def _run_migrations_on_connection(conn, alembic_cfg: Config) -> None:
    alembic_cfg.attributes["connection"] = conn
    inspector = inspect(conn)
    table_names = inspector.get_table_names()
    # Restes d'une migration "batch" interrompue (tables temporaires vides d'Alembic)
    for leftover in [t for t in table_names if t.startswith("_alembic_tmp_")]:
        conn.exec_driver_sql(f'DROP TABLE "{leftover}"')

    if "budget_settings" in table_names and "alembic_version" not in table_names:
        cols = [c["name"] for c in inspector.get_columns("budget_settings")]
        # Harmoniser d'éventuelles bases très anciennes avant de tamponner 0001
        legacy_columns = {
            "current_bank_balance": "FLOAT DEFAULT 1500.0 NOT NULL",
            "payday_day": "INTEGER DEFAULT 1 NOT NULL",
            "rollover_mode": "VARCHAR DEFAULT 'smooth' NOT NULL",
            "round_up_savings_enabled": "BOOLEAN DEFAULT 1 NOT NULL",
            "preferred_llm_model": "VARCHAR DEFAULT 'qwen2.5:7b-instruct' NOT NULL",
            "preferred_vision_model": "VARCHAR DEFAULT 'gemma4:e2b' NOT NULL",
        }
        for col_name, col_def in legacy_columns.items():
            if col_name not in cols:
                conn.execute(
                    text(f"ALTER TABLE budget_settings ADD COLUMN {col_name} {col_def}")
                )

        if "vault_password_hash" in cols:
            command.stamp(alembic_cfg, "0002")
        else:
            command.stamp(alembic_cfg, "0001")

    command.upgrade(alembic_cfg, "head")
