from pathlib import Path
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker, DeclarativeBase

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BASE_DIR / "budget.db"
SQLALCHEMY_DATABASE_URL = f"sqlite:///{DB_PATH}"

engine = create_engine(
    SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False}
)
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

    with active_engine.begin() as conn:
        alembic_cfg.attributes["connection"] = conn
        inspector = inspect(conn)
        table_names = inspector.get_table_names()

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
