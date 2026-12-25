from sqlalchemy import create_engine, inspect, text
from app.database import run_database_migrations


def test_security_headers_and_cors_restriction(client):
    """Vérifie la présence des en-têtes de sécurité HTTP et le rejet des origines CORS tierces."""
    res = client.get(
        "/health",
        headers={"Origin": "https://malicious-site.example.com"},
    )
    assert res.status_code == 200
    assert res.headers.get("X-Content-Type-Options") == "nosniff"
    assert res.headers.get("X-Frame-Options") == "DENY"
    assert "Content-Security-Policy" in res.headers
    # Une origine non autorisée ne doit jamais recevoir Access-Control-Allow-Origin
    assert "access-control-allow-origin" not in {k.lower() for k in res.headers.keys()}

    # Une origine locale autorisée reçoit bien l'en-tête CORS
    res_allowed = client.get(
        "/health",
        headers={"Origin": "http://localhost:8000"},
    )
    assert res_allowed.headers.get("access-control-allow-origin") == "http://localhost:8000"


def test_aura_vault_lifecycle(client):
    """
    Teste le cycle complet du coffre-fort Aura Vault :
    1. Par défaut non configuré et déverrouillé
    2. Configuration d'un mot de passe maître (/auth/setup)
    3. Verrouillage (/auth/lock) -> les routes financières renvoient 401
    4. Tentative de déverrouillage avec mauvais mot de passe -> 401
    5. Déverrouillage avec bon mot de passe -> jeton valide -> accès 200 aux routes
    6. Changement de mot de passe et désactivation
    """
    # 1. État initial : pas de mot de passe
    st = client.get("/auth/status")
    assert st.status_code == 200
    assert st.json() == {"has_password": False, "is_locked": False}

    # 2. Configuration du mot de passe maître
    setup_res = client.post("/auth/setup", json={"password": "MonSecretBancaire2026!"})
    assert setup_res.status_code == 200
    token = setup_res.json()["token"]
    assert len(token) >= 32

    # Tant qu'on fournit le token, le coffre est déverrouillé
    st_auth = client.get("/auth/status", headers={"Authorization": f"Bearer {token}"})
    assert st_auth.json() == {"has_password": True, "is_locked": False}

    # Sans token, les endpoints protégés renvoient 401
    unauth_settings = client.get("/settings")
    assert unauth_settings.status_code == 401

    # Avec le token, l'accès fonctionne
    auth_settings = client.get("/settings", headers={"Authorization": f"Bearer {token}"})
    assert auth_settings.status_code == 200

    # 3. Verrouillage explicite du coffre
    lock_res = client.post("/auth/lock", headers={"Authorization": f"Bearer {token}"})
    assert lock_res.status_code == 200

    # Le token révoqué ne donne plus accès
    after_lock = client.get("/settings", headers={"Authorization": f"Bearer {token}"})
    assert after_lock.status_code == 401

    # 4. Mauvais mot de passe -> 401
    bad_unlock = client.post("/auth/unlock", json={"password": "MauvaisPassword"})
    assert bad_unlock.status_code == 401

    # 5. Bon mot de passe -> nouveau token
    good_unlock = client.post("/auth/unlock", json={"password": "MonSecretBancaire2026!"})
    assert good_unlock.status_code == 200
    new_token = good_unlock.json()["token"]

    # 6. Changement de mot de passe
    chg_res = client.post(
        "/auth/change-password",
        json={
            "current_password": "MonSecretBancaire2026!",
            "new_password": "NouveauSecret9999!",
        },
        headers={"Authorization": f"Bearer {new_token}"},
    )
    assert chg_res.status_code == 200

    # 7. Désactivation du mot de passe maître
    dis_res = client.post(
        "/auth/disable",
        json={"current_password": "NouveauSecret9999!"},
        headers={"Authorization": f"Bearer {new_token}"},
    )
    assert dis_res.status_code == 200

    # L'application est de nouveau accessible sans token
    final_settings = client.get("/settings")
    assert final_settings.status_code == 200


def test_alembic_migrations_fresh_and_idempotent(tmp_path):
    """Vérifie que les migrations Alembic s'appliquent proprement et de façon idempotente."""
    db_file = tmp_path / "test_alembic.db"
    temp_engine = create_engine(f"sqlite:///{db_file}")

    run_database_migrations(temp_engine)
    # Deuxième exécution idempotente
    run_database_migrations(temp_engine)

    with temp_engine.connect() as conn:
        version = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
        assert version == "0010"
        cols = [c["name"] for c in inspect(conn).get_columns("budget_settings")]
        assert "vault_password_hash" in cols
        assert "vault_salt" in cols
        assert "vault_pin_enabled" in cols
        assert "bank_include_pending" in cols
        tx_cols = [c["name"] for c in inspect(conn).get_columns("transactions")]
        assert "exclude_from_budget" in tx_cols
        assert "budget_date" in tx_cols


def test_csp_forbids_inline_scripts_and_eval(client):
    csp = client.get("/health").headers["Content-Security-Policy"]
    script_src = next(d for d in csp.split(";") if d.strip().startswith("script-src"))
    assert "'unsafe-inline'" not in script_src
    assert "'unsafe-eval'" not in csp
    assert "frame-ancestors 'none'" in csp


def test_assets_route_blocks_path_traversal(client):
    for path in ("/assets/../../../app/main.py", "/assets/%2e%2e/%2e%2e/%2e%2e/budget.db"):
        assert client.get(path).status_code == 404


def test_plaintext_database_is_encrypted_without_data_loss(tmp_path):
    import os
    import sqlite3

    import pytest
    from app import db_crypto

    if not db_crypto.is_available():
        pytest.skip("sqlcipher3 non installé")

    db_path = tmp_path / "budget.db"
    plain = sqlite3.connect(db_path)
    plain.execute("CREATE TABLE transactions (id INTEGER PRIMARY KEY, label TEXT)")
    plain.executemany("INSERT INTO transactions (label) VALUES (?)", [("CB CARREFOUR",), ("LOYER",)])
    plain.commit()
    plain.close()
    assert db_crypto.is_plaintext_database(db_path)

    key_path = tmp_path / "cfg" / "db.key"
    os.environ.pop(db_crypto.KEY_ENV_VAR, None)
    key = db_crypto.load_or_create_key(key_path)
    assert oct(key_path.stat().st_mode & 0o777) == "0o600"
    assert db_crypto.load_or_create_key(key_path) == key  # clé stable entre lancements

    db_crypto.encrypt_plaintext_database(db_path, key)
    assert not db_crypto.is_plaintext_database(db_path)
    assert b"CARREFOUR" not in db_path.read_bytes()

    conn = db_crypto.connect(db_path, key)
    assert conn.execute("SELECT label FROM transactions ORDER BY id").fetchall() == [
        ("CB CARREFOUR",),
        ("LOYER",),
    ]
    conn.close()

    with pytest.raises(Exception):
        sqlite3.connect(db_path).execute("SELECT * FROM transactions").fetchall()
    with pytest.raises(Exception):
        db_crypto.connect(db_path, "0" * 64)


def test_engine_pool_is_thread_safe():
    """Régression : un SingletonThreadPool partage/ferme des connexions SQLCipher entre
    requêtes concurrentes et fait planter (segfault) ou figer le moteur."""
    from sqlalchemy.pool import SingletonThreadPool, StaticPool

    from app.database import engine

    assert not isinstance(engine.pool, (SingletonThreadPool, StaticPool))
