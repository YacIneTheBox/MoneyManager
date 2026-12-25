import shutil
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import models
from app.database import get_db
from app.main import app, calendar_service
from app.services.auth_service import vault_rate_limiter, vault_sessions
from app.services.calendar_service import DEFAULT_ICS_PATH
from app.services.ingestion_service import IngestionService
from app.services.llm_client import LLMService


@pytest.fixture(scope="session")
def test_engine():
    """Crée un moteur SQLite en mémoire partagée pour la session de test."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    models.Base.metadata.create_all(bind=engine)
    return engine


@pytest.fixture
def db_session(test_engine):
    """Fournit une session de base de données isolée avec rollback pour chaque test."""
    connection = test_engine.connect()
    transaction = connection.begin()
    SessionLocal = sessionmaker(bind=connection)
    session = SessionLocal()

    yield session

    session.close()
    transaction.rollback()
    connection.close()


@pytest.fixture
def client(db_session, tmp_path):
    """Fournit un TestClient FastAPI isolé (BDD en mémoire + fichier .ics temporaire)."""
    temp_ics = tmp_path / "test_calendar.ics"
    if DEFAULT_ICS_PATH.exists():
        shutil.copyfile(DEFAULT_ICS_PATH, temp_ics)

    original_ics_path = calendar_service.ics_file_path
    calendar_service.ics_file_path = temp_ics

    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    vault_rate_limiter.reset()
    vault_sessions.revoke_all()
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()
        vault_rate_limiter.reset()
        vault_sessions.revoke_all()
        calendar_service.ics_file_path = original_ics_path


@pytest.fixture
def ingestion_service():
    """Instance de service d'ingestion avec LLM."""
    return IngestionService(llm_service=LLMService())
