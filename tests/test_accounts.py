from datetime import date


def _ingest(client, amount, account_id=None, merchant="Boulangerie Test", category="Dining"):
    payload = {
        "source_type": "image",
        "items": [
            {
                "date": date.today().isoformat(),
                "clean_merchant": merchant,
                "amount": amount,
                "category": category,
                "is_recurring": False,
                "raw_text": f"{merchant} {amount} EUR",
            }
        ],
    }
    if account_id is not None:
        payload["account_id"] = account_id
    res = client.post("/transactions/ingest/confirm", json=payload)
    assert res.status_code == 200, res.text
    return res.json()


def _accounts(client):
    return {a["name"]: a for a in client.get("/accounts").json()}


def test_primary_account_created_from_existing_balance(client):
    balance = client.get("/settings").json()["current_bank_balance"]
    accounts = client.get("/accounts").json()
    assert len(accounts) == 1
    primary = accounts[0]
    assert primary["is_primary"] and primary["include_in_budget"]
    assert primary["balance"] == balance


def test_savings_account_excluded_from_budget_balance(client):
    budget_before = client.get("/settings").json()["current_bank_balance"]
    res = client.post("/accounts", json={"name": "Livret A", "type": "livret_a", "balance": 5000})
    assert res.status_code == 200
    livret = res.json()
    assert livret["include_in_budget"] is False  # automatique selon le type

    assert client.get("/settings").json()["current_bank_balance"] == budget_before
    summary = client.get("/accounts/summary").json()
    assert summary["budget_balance"] == budget_before
    assert summary["savings_balance"] == 5000
    assert summary["net_worth"] == round(budget_before + 5000, 2)


def test_second_checking_account_adds_to_budget_balance(client):
    budget_before = client.get("/settings").json()["current_bank_balance"]
    client.post("/accounts", json={"name": "Compte joint", "type": "checking", "balance": 300})
    assert client.get("/settings").json()["current_bank_balance"] == round(budget_before + 300, 2)


def test_expense_debits_chosen_account_only(client):
    livret = client.post("/accounts", json={"name": "Épargne", "type": "savings", "balance": 1000}).json()
    budget_before = client.get("/settings").json()["current_bank_balance"]

    data = _ingest(client, 40.0, account_id=livret["id"])
    assert data["transactions"][0]["account_id"] == livret["id"]
    assert _accounts(client)["Épargne"]["balance"] == 960.0
    # Une dépense sur l'épargne ne touche pas le solde budgétaire
    assert data["new_bank_balance"] == budget_before

    data = _ingest(client, 12.5)
    primary = next(a for a in client.get("/accounts").json() if a["is_primary"])
    assert data["transactions"][0]["account_id"] == primary["id"]
    assert data["new_bank_balance"] == round(budget_before - 12.5, 2)


def test_savings_account_spending_ignored_by_budget_engine(client):
    from app.services.calculator import BudgetEngine

    settings = client.get("/settings").json()
    livret = client.post("/accounts", json={"name": "PEL", "type": "pel", "balance": 2000}).json()
    payday = settings["payday_day"]
    start, end = BudgetEngine.get_payday_cycle_bounds(date.today(), payday)

    from app.database import get_db
    from app.main import app

    db = next(app.dependency_overrides[get_db]())
    spent_before = BudgetEngine.get_cycle_spent_liquid(db, start, end)
    _ingest(client, 99.0, account_id=livret["id"], merchant="Achat PEL", category="Shopping")
    assert BudgetEngine.get_cycle_spent_liquid(db, start, end) == spent_before
    _ingest(client, 7.0, merchant="Café", category="Dining")
    assert BudgetEngine.get_cycle_spent_liquid(db, start, end) == round(spent_before + 7.0, 2)


def test_transfer_moves_money_without_creating_expense(client):
    livret = client.post("/accounts", json={"name": "Livret A", "type": "livret_a", "balance": 0}).json()
    primary = next(a for a in client.get("/accounts").json() if a["is_primary"])
    tx_count = len(client.get("/transactions").json())

    res = client.post(
        "/accounts/transfers",
        json={"from_account_id": primary["id"], "to_account_id": livret["id"], "amount": 150, "label": "Épargne"},
    )
    assert res.status_code == 200
    transfer = res.json()

    accounts = _accounts(client)
    assert accounts["Livret A"]["balance"] == 150.0
    assert accounts[primary["name"]]["balance"] == round(primary["balance"] - 150, 2)
    assert client.get("/settings").json()["current_bank_balance"] == round(primary["balance"] - 150, 2)
    assert len(client.get("/transactions").json()) == tx_count  # pas une dépense

    assert client.delete(f"/accounts/transfers/{transfer['id']}").status_code == 200
    assert _accounts(client)["Livret A"]["balance"] == 0.0
    assert client.get("/settings").json()["current_bank_balance"] == primary["balance"]


def test_transfer_validation(client):
    primary = client.get("/accounts").json()[0]
    same = client.post(
        "/accounts/transfers",
        json={"from_account_id": primary["id"], "to_account_id": primary["id"], "amount": 10},
    )
    assert same.status_code == 400
    missing = client.post(
        "/accounts/transfers", json={"from_account_id": primary["id"], "to_account_id": 9999, "amount": 10}
    )
    assert missing.status_code == 404


def test_moving_transaction_between_accounts(client):
    joint = client.post("/accounts", json={"name": "Joint", "type": "checking", "balance": 100}).json()
    tx = _ingest(client, 20.0)["transactions"][0]
    primary_before = next(a for a in client.get("/accounts").json() if a["is_primary"])["balance"]

    res = client.patch(f"/transactions/{tx['id']}", json={"account_id": joint["id"]})
    assert res.status_code == 200
    assert res.json()["account_id"] == joint["id"]
    accounts = _accounts(client)
    assert accounts["Joint"]["balance"] == 80.0
    assert next(a for a in accounts.values() if a["is_primary"])["balance"] == round(primary_before + 20, 2)

    only_joint = client.get(f"/transactions?account_id={joint['id']}").json()
    assert [t["id"] for t in only_joint] == [tx["id"]]


def test_settings_balance_edit_adjusts_primary_account(client):
    client.post("/accounts", json={"name": "Joint", "type": "checking", "balance": 200})
    settings = client.get("/settings").json()
    settings["current_bank_balance"] = 1000.0
    assert client.put("/settings", json=settings).json()["current_bank_balance"] == 1000.0
    accounts = _accounts(client)
    assert accounts["Joint"]["balance"] == 200.0
    assert next(a for a in accounts.values() if a["is_primary"])["balance"] == 800.0


def test_primary_account_rules_and_archiving(client):
    primary = client.get("/accounts").json()[0]
    assert client.delete(f"/accounts/{primary['id']}").status_code == 400
    assert client.patch(f"/accounts/{primary['id']}", json={"is_archived": True}).status_code == 400

    other = client.post("/accounts", json={"name": "Nouveau", "type": "checking", "balance": 50}).json()
    _ingest(client, 5.0, account_id=other["id"])
    # Compte avec historique : archivé, pas supprimé
    assert client.delete(f"/accounts/{other['id']}").json()["status"] == "archived"
    assert "Nouveau" not in _accounts(client)
    archived = client.get("/accounts?include_archived=true").json()
    assert any(a["name"] == "Nouveau" and a["is_archived"] for a in archived)
    # Un compte archivé ne reçoit plus d'opérations
    res = client.post(
        "/transactions/ingest/confirm",
        json={"source_type": "image", "account_id": other["id"], "items": []},
    )
    assert res.status_code == 400

    empty = client.post("/accounts", json={"name": "Vide", "type": "cash"}).json()
    assert client.delete(f"/accounts/{empty['id']}").json()["status"] == "deleted"

    # Changement de compte principal
    joint = client.post("/accounts", json={"name": "Joint2", "type": "checking"}).json()
    client.patch(f"/accounts/{joint['id']}", json={"is_primary": True})
    primaries = [a for a in client.get("/accounts").json() if a["is_primary"]]
    assert [a["name"] for a in primaries] == ["Joint2"]
