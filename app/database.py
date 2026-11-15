import logging
import os
import sys
from pathlib import Path
from alembic import command
from alembic.config import Config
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


def _build_engine():
    if not DB_ENCRYPTION_ENABLED:
        logger.warning("AURA_ALLOW_PLAINTEXT_DB=1 : base de données NON chiffrée.")
        return create_engine(SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False})

    if not db_crypto.is_available():
        raise RuntimeError(
            "Le module 'sqlcipher3' est requis pour chiffrer la base de données "
            "(pip install sqlcipher3-binary). Pour forcer une base en clair : AURA_ALLOW_PLAINTEXT_DB=1."
        )

    hex_key = db_crypto.load_or_create_key()
    if db_crypto.is_plaintext_database(DB_PATH):
        logger.warning("Base en clair détectée : chiffrement SQLCipher de %s ...", DB_PATH)
        db_crypto.encrypt_plaintext_database(DB_PATH, hex_key)
        logger.warning("Base chiffrée avec succès.")

    # QueuePool explicite : l'URL "sqlite://" ferait choisir à SQLAlchemy un SingletonThreadPool
    # (prévu pour une base en mémoire mono-thread). Celui-ci partage une connexion entre requêtes
    # async concurrentes et ferme des connexions encore utilisées par d'autres threads, ce qui
    # provoque des segfaults / blocages de SQLCipher dès que le frontend lance des requêtes en parallèle.
    return create_engine(
        "sqlite://",
        creator=lambda: db_crypto.connect(DB_PATH, hex_key),
        poolclass=QueuePool,
        pool_size=5,
        max_overflow=10,
        pool_timeout=15,
    )


engine = _build_engine()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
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
