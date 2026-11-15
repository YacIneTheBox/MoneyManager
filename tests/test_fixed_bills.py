"""Charges fixes : le total déduit du budget suit toujours la liste des charges."""


def _settings(client):
    return client.get("/settings").json()


def _add_bill(client, name, amount, active=True):
    res = client.post(
        "/fixed-bills", json={"name": name, "amount": amount, "category": "Utilities", "is_active": active}
    )
    assert res.status_code == 200, res.text
    return res.json()["id"]


def test_total_follows_add_toggle_delete(client):
    a = _add_bill(client, "Loyer", 600)
    b = _add_bill(client, "Mobile", 9.99)
    assert _settings(client)["fixed_bills"] == 609.99

    client.patch(f"/fixed-bills/{b}", json={"is_active": False})
    assert _settings(client)["fixed_bills"] == 600.0

    client.delete(f"/fixed-bills/{a}")
    assert _settings(client)["fixed_bills"] == 0.0  # Mobile est désactivée


def test_deleting_last_bill_resets_total_to_zero(client):
    only = _add_bill(client, "Netflix", 13.49)
    assert _settings(client)["fixed_bills"] == 13.49
    res = client.delete(f"/fixed-bills/{only}")
    assert res.status_code == 200
    assert res.json()["fixed_bills_total"] == 0.0
    assert _settings(client)["fixed_bills"] == 0.0


def test_settings_save_cannot_override_bills_total(client):
    _add_bill(client, "Loyer", 600)
    stale = {**_settings(client), "fixed_bills": 800}
    res = client.put("/settings", json=stale)
    assert res.status_code == 200
    assert res.json()["fixed_bills"] == 600.0
    assert _settings(client)["fixed_bills"] == 600.0


def test_manual_total_still_editable_without_bills(client):
    res = client.put("/settings", json={**_settings(client), "fixed_bills": 450})
    assert res.json()["fixed_bills"] == 450.0
