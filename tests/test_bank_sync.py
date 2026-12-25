from datetime import date, datetime, timedelta, timezone

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

import app.main as main_module
from app.services import bank_sync

TODAY = date.today()


def _pem_pair():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_pem = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode()
    public_pem = key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    ).decode()
    return private_pem, public_pem


def _bank_tx(ref, amount, label, days_ago=1, indicator="DBIT", status="BOOK", creditor=None):
    return {
        "entry_reference": ref,
        "transaction_amount": {"amount": str(amount), "currency": "EUR"},
        "credit_debit_indicator": indicator,
        "status": status,
        "booking_date": (TODAY - timedelta(days=days_ago)).isoformat(),
        "remittance_information": [label],
        "creditor": {"name": creditor} if creditor else None,
    }


class FakeBank:
    """Simule Enable Banking : une banque, un compte courant."""

    def __init__(self):
        self.transactions = [
            _bank_tx("T1", 23.40, "CB CARREFOUR MARKET", creditor="CARREFOUR"),
            _bank_tx("T2", 1800, "VIREMENT SALAIRE", indicator="CRDT"),
            _bank_tx("T3", 9.99, "PRLV NETFLIX", days_ago=2),
            _bank_tx("T4", 5.00, "CB BOULANGERIE", status="PDNG"),
        ]
        self.balance = 1234.56
        self.auth_calls = []
        self.deleted_sessions = []

    async def list_institutions(self, country):
        return [{"name": "Banque Test", "country": country, "logo": None, "max_consent_days": 180}]

    async def start_authorization(self, aspsp_name, country, redirect_url, state, valid_until):
        self.auth_calls.append({"aspsp": aspsp_name, "state": state, "redirect_url": redirect_url})
        return {"url": f"https://tilisy.enablebanking.com/auth?state={state}", "authorization_id": "A1"}

    async def create_session(self, code):
        assert code == "good-code"
        return {
            "session_id": "S1",
            "access": {"valid_until": (datetime.now(timezone.utc) + timedelta(days=90)).isoformat()},
            "accounts": [
                {"uid": "acc-uid-1", "name": "Compte Chèques", "account_id": {"iban": "FR7612345678901234567890123"},
                 "cash_account_type": "CACC", "currency": "EUR"}
            ],
        }

    async def delete_session(self, session_id):
        self.deleted_sessions.append(session_id)

    async def get_balances(self, uid):
        return [
            {"balance_type": "XPCD", "balance_amount": {"amount": "999.00"}},
            {"balance_type": "CLBD", "balance_amount": {"amount": str(self.balance)}},
        ]

    async def get_transactions(self, uid, date_from):
        return list(self.transactions)


@pytest.fixture
def fake_bank(monkeypatch):
    bank = FakeBank()
    monkeypatch.setattr(main_module, "_make_bank_client", lambda row: bank)
    # La synchronisation d'arrière-plan utilise la vraie base : désactivée en test
    monkeypatch.setattr(main_module, "_background_bank_sync", lambda connection_id, progress=None: None)
    monkeypatch.setattr(main_module, "_bank_sync_progress", {})
    return bank


def _connect(client, fake_bank):
    res = client.post("/bank/connections", json={"aspsp_name": "Banque Test", "country": "FR"})
    assert res.status_code == 200, res.text
    state = fake_bank.auth_calls[-1]["state"]
    cb = client.get(f"/bank/callback?state={state}&code=good-code")
    assert cb.status_code == 200, cb.text
    return res.json()["connection_id"]


# ------------------------------------------------------------- fonctions pures

def test_normalize_transaction_cases():
    debit = bank_sync.normalize_transaction(_bank_tx("R1", "12.50", "CB LIDL", creditor="LIDL"))
    assert debit["amount"] == 12.5 and debit["external_id"] == "R1" and debit["counterparty"] == "LIDL"
    credit = bank_sync.normalize_transaction(_bank_tx("R2", "100", "SALAIRE", indicator="CRDT"))
    assert credit["amount"] == -100
    assert bank_sync.normalize_transaction(_bank_tx("R3", "4", "X", status="PDNG")) is None
    no_id = _bank_tx(None, "7", "CB CAFE")
    no_id.pop("entry_reference")
    first = bank_sync.normalize_transaction(no_id)["external_id"]
    assert first.startswith("h:") and first == bank_sync.normalize_transaction(no_id)["external_id"]


def test_pick_balance_prefers_booked_closing_balance():
    balances = [
        {"balance_type": "XPCD", "balance_amount": {"amount": "50"}},
        {"balance_type": "CLBD", "balance_amount": {"amount": "42.10"}},
    ]
    assert bank_sync.pick_balance(balances) == 42.10
    assert bank_sync.pick_balance([]) is None


def test_jwt_is_signed_with_application_key():
    private_pem, public_pem = _pem_pair()
    client = bank_sync.EnableBankingClient("app-123", private_pem)
    token = client._token()
    assert jwt.get_unverified_header(token)["kid"] == "app-123"
    claims = jwt.decode(token, public_pem, algorithms=["RS256"], audience="api.enablebanking.com")
    assert claims["iss"] == "enablebanking.com"
    with pytest.raises(bank_sync.BankProviderError):
        bank_sync.EnableBankingClient("app-123", "pas une clé")._token()


# ------------------------------------------------------------- configuration

def test_bank_config_never_returns_private_key(client):
    private_pem, _ = _pem_pair()
    res = client.put("/bank/config", json={"app_id": "app-123", "private_key": private_pem})
    assert res.status_code == 200
    assert res.json()["configured"] is True
    assert "PRIVATE KEY" not in res.text
    assert "PRIVATE KEY" not in client.get("/bank/config").text
    assert client.put("/bank/config", json={"private_key": "n'importe quoi"}).status_code == 422
    assert client.put("/bank/config", json={"redirect_url": "http://evil.example.com/cb"}).status_code == 422


def test_callback_is_reachable_without_vault_token():
    assert "/bank/callback" in main_module.PUBLIC_VAULT_PATHS


# ------------------------------------------------------------- flux complet

def test_connection_flow_and_state_protection(client, fake_bank):
    res = client.post("/bank/connections", json={"aspsp_name": "Banque Test", "country": "FR"})
    assert res.json()["auth_url"].startswith("https://")
    assert client.get("/bank/callback?state=forged&code=good-code").status_code == 400

    state = fake_bank.auth_calls[-1]["state"]
    assert client.get(f"/bank/callback?state={state}&code=good-code").status_code == 200
    # usage unique
    assert client.get(f"/bank/callback?state={state}&code=good-code").status_code == 400

    conns = client.get("/bank/connections").json()
    assert conns[0]["status"] == "active" and len(conns[0]["account_ids"]) == 1
    acc = next(a for a in client.get("/accounts").json() if a["bank_connection_id"] == conns[0]["id"])
    assert acc["name"] == "Compte Chèques ••0123"
    assert acc["institution"] == "Banque Test"


def test_user_refusal_marks_connection_error(client, fake_bank):
    client.post("/bank/connections", json={"aspsp_name": "Banque Test"})
    state = fake_bank.auth_calls[-1]["state"]
    res = client.get(f"/bank/callback?state={state}&error=access_denied")
    assert res.status_code == 400
    assert client.get("/bank/connections").json()[0]["status"] == "error"


def test_sync_imports_debits_once_and_takes_bank_balance(client, fake_bank):
    conn_id = _connect(client, fake_bank)
    first = client.post(f"/bank/connections/{conn_id}/sync").json()
    assert first["imported_count"] == 2  # Carrefour + Netflix ; salaire et opération en attente ignorés
    assert first["accounts_updated"] == 1

    txs = [t for t in client.get("/transactions").json() if t["account_id"]]
    bank_acc = next(a for a in client.get("/accounts").json() if a["bank_connection_id"] == conn_id)
    imported = [t for t in txs if t["account_id"] == bank_acc["id"]]
    assert sorted(t["amount"] for t in imported) == [9.99, 23.40]
    groceries = next(t for t in imported if t["amount"] == 23.40)
    assert groceries["category"] == "Groceries"
    assert bank_acc["balance"] == 1234.56  # solde CLBD de la banque

    # Deuxième synchronisation : aucun doublon
    fake_bank.transactions.append(_bank_tx("T5", 3.20, "CB CAFE DE LA GARE", days_ago=0))
    second = client.post(f"/bank/connections/{conn_id}/sync").json()
    assert second["imported_count"] == 1


def test_sync_links_manually_entered_duplicate(client, fake_bank):
    client.post(
        "/transactions/ingest/confirm",
        json={"source_type": "image", "items": [{
            "date": (TODAY - timedelta(days=1)).isoformat(), "clean_merchant": "Carrefour",
            "amount": 23.40, "category": "Groceries", "raw_text": "Carrefour 23,40",
        }]},
    )
    conn_id = _connect(client, fake_bank)
    result = client.post(f"/bank/connections/{conn_id}/sync").json()
    assert result["matched_count"] == 1
    assert result["imported_count"] == 1  # seul Netflix est nouveau
    carrefour = [t for t in client.get("/transactions").json() if t["amount"] == 23.40]
    assert len(carrefour) == 1


def test_expired_consent_blocks_sync(client, fake_bank):
    conn_id = _connect(client, fake_bank)
    from app.database import get_db
    from app import models

    db = next(main_module.app.dependency_overrides[get_db]())
    conn = db.get(models.BankConnection, conn_id)
    conn.valid_until = datetime.now(timezone.utc) - timedelta(days=1)
    db.commit()
    res = client.post(f"/bank/connections/{conn_id}/sync")
    assert res.status_code == 400 and "expiré" in res.json()["detail"]
    assert client.get("/bank/connections").json()[0]["status"] == "expired"


def test_merge_bank_account_into_existing_manual_account(client, fake_bank):
    conn_id = _connect(client, fake_bank)
    client.post(f"/bank/connections/{conn_id}/sync")
    accounts = client.get("/accounts").json()
    primary = next(a for a in accounts if a["is_primary"])
    bank_acc = next(a for a in accounts if a["bank_connection_id"] == conn_id)

    res = client.post(f"/accounts/{bank_acc['id']}/merge-into/{primary['id']}")
    assert res.status_code == 200, res.text
    merged = res.json()
    assert merged["bank_connection_id"] == conn_id
    assert merged["balance"] == 1234.56
    assert [a["id"] for a in client.get("/accounts").json()] == [primary["id"]]
    assert client.get("/settings").json()["current_bank_balance"] == 1234.56
    # Les synchronisations suivantes alimentent désormais le compte principal
    fake_bank.transactions.append(_bank_tx("T9", 4.10, "CB KIOSQUE", days_ago=0))
    assert client.post(f"/bank/connections/{conn_id}/sync").json()["imported_count"] == 1
    assert any(t["amount"] == 4.10 and t["account_id"] == primary["id"] for t in client.get("/transactions").json())


def test_disconnect_revokes_and_keeps_history(client, fake_bank):
    conn_id = _connect(client, fake_bank)
    client.post(f"/bank/connections/{conn_id}/sync")
    assert client.delete(f"/bank/connections/{conn_id}").json()["status"] == "revoked"
    assert fake_bank.deleted_sessions == ["S1"]
    assert client.get("/bank/connections").json() == []
    accounts = client.get("/accounts").json()
    assert all(a["bank_connection_id"] is None for a in accounts)
    assert any(t["amount"] == 23.40 for t in client.get("/transactions").json())


# ------------------------------------------------- synchronisation en arrière-plan

def test_start_sync_runs_in_background_and_reports_progress(client, fake_bank, db_session, monkeypatch):
    from app import models

    conn_id = _connect(client, fake_bank)

    async def run_with_test_db(connection_id, progress, profile_id=None):
        conn = db_session.query(models.BankConnection).filter_by(id=connection_id).one()
        progress.result = await main_module._sync_bank_connection(db_session, conn, progress)
        progress.status = "done"
        progress.phase = "finished"

    monkeypatch.setattr(main_module, "_background_bank_sync", run_with_test_db)

    started = client.post(f"/bank/connections/{conn_id}/sync/start")
    assert started.status_code == 200, started.text
    assert started.json()["status"] == "running"  # réponse envoyée avant la fin de la synchro

    progress = next(p for p in client.get("/bank/sync/progress").json() if p["connection_id"] == conn_id)
    assert progress["status"] == "done"
    assert progress["total"] == 2 and progress["done"] == 2  # Carrefour + Netflix
    assert progress["result"]["imported_count"] == 2


def test_start_sync_refuses_expired_consent(client, fake_bank, db_session):
    from app import models

    conn_id = _connect(client, fake_bank)
    conn = db_session.query(models.BankConnection).filter_by(id=conn_id).one()
    conn.status = "expired"
    db_session.commit()
    res = client.post(f"/bank/connections/{conn_id}/sync/start")
    assert res.status_code == 400
    assert "reconnectez" in res.json()["detail"]


def test_sync_asks_ai_once_per_merchant(client, fake_bank, monkeypatch):
    from app.schemas import TransactionClassifiedResponse

    calls = []

    async def fake_classify(raw, ref_date=None, model_override=None):
        calls.append(raw)
        return TransactionClassifiedResponse(clean_merchant="Zxq Techno", amount=1.0, category="Shopping")

    monkeypatch.setattr(main_module.ingestion_service.llm_service, "classify_transaction", fake_classify)
    fake_bank.transactions = [
        _bank_tx(f"Z{i}", 10 + i, f"CB ZXQ TECHNO SARL {i:02d}/11", days_ago=i + 1, creditor="ZXQ TECHNO SARL")
        for i in range(5)
    ]
    conn_id = _connect(client, fake_bank)
    result = client.post(f"/bank/connections/{conn_id}/sync").json()

    assert result["imported_count"] == 5
    assert len(calls) == 1  # les 4 suivantes réutilisent la classification du commerçant
    cats = {t["category"] for t in client.get("/transactions").json() if t["clean_merchant"] == "Zxq Techno"}
    assert cats == {"Shopping"}


def test_bank_redirect_url_preserves_trailing_slash_and_allows_https(client):
    res = client.put("/bank/config", json={"redirect_url": "https://localhost/bank/callback/"})
    assert res.status_code == 200
    assert res.json()["redirect_url"] == "https://localhost/bank/callback/"
    assert res.json()["recommended_https_redirect_url"] == "https://localhost/bank/callback"
    assert client.put("/bank/config", json={"redirect_url": "http://evil.example.com/cb"}).status_code == 422


def test_bank_config_test_endpoint_ok_and_error(client, fake_bank, monkeypatch):
    # Par défaut http:// -> ok mais avec avertissement Restricted production HTTPS
    res_http = client.post("/bank/config/test", json={"country": "FR"})
    assert res_http.status_code == 200
    body_http = res_http.json()
    assert body_http["ok"] is True
    assert body_http["institutions_count"] == 1
    assert body_http["redirect_is_https"] is False
    assert len(body_http["warnings"]) == 1

    # En HTTPS -> aucun avertissement
    client.put("/bank/config", json={"redirect_url": "https://localhost/bank/callback"})
    res_https = client.post("/bank/config/test", json={"country": "FR"})
    assert res_https.status_code == 200
    assert res_https.json()["redirect_is_https"] is True
    assert res_https.json()["warnings"] == []

    # En erreur Enable Banking -> ok=False avec le détail réel
    async def failing_institutions(country):
        raise bank_sync.BankProviderError("Accès refusé par Enable Banking (Invalid kid)")

    monkeypatch.setattr(fake_bank, "list_institutions", failing_institutions)
    res_err = client.post("/bank/config/test", json={"country": "FR"})
    assert res_err.status_code == 200
    assert res_err.json()["ok"] is False
    assert "Invalid kid" in res_err.json()["message"]


def test_complete_callback_with_https_url_and_raw_code(client, fake_bank):
    # 1. Collage d'une URL complète HTTPS
    r1 = client.post("/bank/connections", json={"aspsp_name": "Banque Test", "country": "FR"})
    assert r1.status_code == 200
    state1 = fake_bank.auth_calls[-1]["state"]

    # État forgé rejeté
    bad = client.post(
        "/bank/callback/complete",
        json={"callback_url_or_code": "https://localhost/bank/callback?code=good-code&state=forged"},
    )
    assert bad.status_code == 400

    ok1 = client.post(
        "/bank/callback/complete",
        json={"callback_url_or_code": f"https://localhost/bank/callback?code=good-code&state={state1}"},
    )
    assert ok1.status_code == 200, ok1.text
    assert ok1.json()["status"] == "active" and ok1.json()["account_count"] == 1

    # 2. Collage du code brut + connection_id
    r2 = client.post("/bank/connections", json={"aspsp_name": "Banque Test", "country": "FR"})
    conn2_id = r2.json()["connection_id"]
    ok2 = client.post(
        "/bank/callback/complete",
        json={"callback_url_or_code": "good-code", "connection_id": conn2_id},
    )
    assert ok2.status_code == 200, ok2.text
    assert ok2.json()["connection_id"] == conn2_id

    # 3. URL avec error=access_denied -> marque la connexion en erreur
    r3 = client.post("/bank/connections", json={"aspsp_name": "Banque Test", "country": "FR"})
    conn3_id = r3.json()["connection_id"]
    state3 = fake_bank.auth_calls[-1]["state"]
    refused = client.post(
        "/bank/callback/complete",
        json={"callback_url_or_code": f"https://localhost/bank/callback?error=access_denied&state={state3}"},
    )
    assert refused.status_code == 400
    conn3 = next(c for c in client.get("/bank/connections").json() if c["id"] == conn3_id)
    assert conn3["status"] == "error"


def test_include_pending_imports_pdng_and_upgrades_to_booked_without_duplicate(client, fake_bank):
    client.put("/bank/config", json={"include_pending": True})
    assert client.get("/bank/config").json()["include_pending"] is True

    # Au 1er passage, T4 (CB BOULANGERIE, 5.00€, status=PDNG) est importé en pdng:T4
    fake_bank.transactions = [_bank_tx("T4", 5.00, "CB BOULANGERIE", days_ago=1, status="PDNG")]
    conn_id = _connect(client, fake_bank)
    sync1 = client.post(f"/bank/connections/{conn_id}/sync").json()
    assert sync1["imported_count"] == 1

    bank_acc = next(a for a in client.get("/accounts").json() if a["bank_connection_id"] == conn_id)
    txs1 = [t for t in client.get("/transactions").json() if t["account_id"] == bank_acc["id"]]
    assert len(txs1) == 1
    assert txs1[0]["amount"] == 5.00

    # Au 2e passage, l'opération passe en BOOK avec nouvelle référence et date +1 jour -> zéro doublon !
    fake_bank.transactions = [_bank_tx("T4-BOOKED", 5.00, "CB BOULANGERIE", days_ago=0, status="BOOK")]
    sync2 = client.post(f"/bank/connections/{conn_id}/sync").json()
    assert sync2["imported_count"] == 0
    assert sync2["matched_count"] == 1

    txs2 = [t for t in client.get("/transactions").json() if t["account_id"] == bank_acc["id"]]
    assert len(txs2) == 1
    assert txs2[0]["date"] == TODAY.isoformat()


@pytest.mark.asyncio
async def test_enable_banking_client_preserves_json_error_detail(monkeypatch):
    import httpx

    private_pem, _ = _pem_pair()
    eb_client = bank_sync.EnableBankingClient("app-123", private_pem)

    class FakeResponse:
        status_code = 403
        content = b'{"message": "Redirect URL is not allowed"}'
        text = '{"message": "Redirect URL is not allowed"}'

        def json(self):
            return {"message": "Redirect URL is not allowed"}

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def request(self, method, url, **kwargs):
            return FakeResponse()

    monkeypatch.setattr(httpx, "AsyncClient", FakeAsyncClient)
    with pytest.raises(bank_sync.BankProviderError) as exc_info:
        await eb_client.list_institutions("FR")
    assert "Redirect URL is not allowed" in str(exc_info.value)
