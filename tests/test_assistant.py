"""Assistant « Demander à Aura » : compréhension des questions et réponses chiffrées."""
from datetime import date

import pytest

import app.main as main_module
from app.services.assistant import AssistantQuery, parse_question_rules

# Jeudi 19 novembre 2026, paie le 1er : cycle du 1er au 30 novembre
TODAY = date(2026, 11, 19)
CYCLE = (date(2026, 11, 1), date(2026, 11, 30))


def parse(text: str) -> AssistantQuery:
    return parse_question_rules(text, TODAY, *CYCLE)


# --------------------------------------------------------------------- dépenses

@pytest.mark.parametrize(
    "question, start, end",
    [
        ("Combien j'ai dépensé ce mois ?", date(2026, 11, 1), TODAY),
        ("combien j'ai dépensé ce mois-ci", date(2026, 11, 1), TODAY),
        ("Combien j'ai dépensé ces 3 jours ?", date(2026, 11, 17), TODAY),
        ("mes dépenses des 7 derniers jours", date(2026, 11, 13), TODAY),
        ("combien j'ai dépensé ces trois derniers jours", date(2026, 11, 17), TODAY),
        ("combien j'ai dépensé aujourd'hui", TODAY, TODAY),
        ("j'ai dépensé combien hier ?", date(2026, 11, 18), date(2026, 11, 18)),
        ("combien j'ai claqué cette semaine", date(2026, 11, 16), TODAY),
        ("combien j'ai dépensé la semaine dernière", date(2026, 11, 9), date(2026, 11, 15)),
        ("combien j'ai dépensé le mois dernier", date(2026, 10, 1), date(2026, 10, 31)),
        ("combien j'ai dépensé en octobre", date(2026, 10, 1), date(2026, 10, 31)),
        ("combien j'ai dépensé depuis la paie", date(2026, 11, 1), TODAY),
        ("combien j'ai dépensé depuis le 10", date(2026, 11, 10), TODAY),
        ("dépenses depuis le 5 octobre", date(2026, 10, 5), TODAY),
        ("combien j'ai dépensé cette année", date(2026, 1, 1), TODAY),
    ],
)
def test_spending_periods(question, start, end):
    q = parse(question)
    assert q.intent == "spending", question
    assert (q.start, q.end) == (start, end), question


def test_spending_without_period_defaults_to_current_cycle():
    q = parse("combien j'ai dépensé ?")
    assert q.intent == "spending"
    assert (q.start, q.end) == (date(2026, 11, 1), TODAY)


@pytest.mark.parametrize(
    "question, category",
    [
        ("combien j'ai dépensé en restos ce mois", "Dining"),
        ("combien en courses cette semaine", "Groceries"),
        ("mes dépenses de transport ce mois", "Transport"),
        ("combien j'ai dépensé en abonnements", "Subscriptions"),
        ("combien pour la pharmacie ce mois", "Health"),
    ],
)
def test_spending_category(question, category):
    q = parse(question)
    assert q.intent == "spending", question
    assert q.category == category, question


def test_spending_merchant():
    q = parse("combien j'ai dépensé chez Carrefour ce mois ?")
    assert q.intent == "spending"
    assert q.merchant == "carrefour"
    assert q.start == date(2026, 11, 1)


# ------------------------------------------------------------------- projection

@pytest.mark.parametrize(
    "question, target",
    [
        ("Combien j'aurai d'argent à ce rythme d'ici 2 semaines ?", date(2026, 12, 3)),
        ("combien j'aurai dans 3 mois", date(2027, 2, 19)),
        ("combien il me restera à la fin du mois", date(2026, 11, 30)),
        ("combien j'aurai à la paie", date(2026, 11, 30)),
        ("combien j'aurai le 15 décembre", date(2026, 12, 15)),
        ("combien il me restera fin décembre", date(2026, 12, 31)),
        ("quel sera mon solde dans 10 jours", date(2026, 11, 29)),
        ("combien j'aurai d'ici la fin de l'année", date(2026, 12, 31)),
    ],
)
def test_projection_targets(question, target):
    q = parse(question)
    assert q.intent == "projection", question
    assert q.target_date == target, question


# --------------------------------------------------------------- objectif / jour

@pytest.mark.parametrize(
    "question, amount, target",
    [
        ("Il faudrait que je dépense combien par jour ?", 0.0, date(2026, 11, 30)),
        ("combien je peux dépenser par jour pour garder 300 € à la paie", 300.0, date(2026, 11, 30)),
        ("combien par jour pour avoir 1 000 € fin décembre", 1000.0, date(2026, 12, 31)),
        ("je dois dépenser combien par jour pour qu'il me reste 150 euros le 25", 150.0, date(2026, 11, 25)),
    ],
)
def test_daily_target(question, amount, target):
    q = parse(question)
    assert q.intent == "daily_target", question
    assert q.target_amount == amount, question
    assert q.target_date == target, question


# -------------------------------------------------------------------- hors sujet

@pytest.mark.parametrize("question", ["quelle est la capitale de la France", "bonjour", "raconte une blague"])
def test_unknown_questions(question):
    assert parse(question).intent == "unknown"


# ======================================================================== API

@pytest.fixture
def today(monkeypatch):
    class FixedDate(date):
        @classmethod
        def today(cls):
            return TODAY

    monkeypatch.setattr(main_module, "date", FixedDate)
    return TODAY


@pytest.fixture
def setup(client, today, monkeypatch):
    # Pas d'IA réelle pendant les tests
    async def no_ai(*args, **kwargs):
        raise RuntimeError("IA indisponible")

    monkeypatch.setattr(main_module.llm_service, "_generate_json", no_ai)
    client.put(
        "/settings",
        json={
            "monthly_income": 2000,
            "savings_target_percent": 10,
            "fixed_bills": 0,
            "payday_day": 1,
            "rollover_mode": "smooth",
            "round_up_savings_enabled": False,
            "current_bank_balance": 1000,
        },
    )
    items = [
        ("2026-11-03", "Fnac", 100.0, "Shopping"),
        ("2026-11-17", "Le Bistrot", 30.0, "Dining"),
        ("2026-11-18", "Carrefour", 45.5, "Groceries"),
        ("2026-11-19", "Sushi Shop", 22.0, "Dining"),
        ("2026-10-20", "SNCF", 60.0, "Transport"),
    ]
    client.post(
        "/transactions/ingest/confirm",
        json={
            "items": [
                {"date": d, "raw_text": m, "clean_merchant": m, "amount": a, "category": c, "is_recurring": False}
                for d, m, a, c in items
            ]
        },
    )
    # 1000 - 257.50 = 742.50
    assert client.get("/settings").json()["current_bank_balance"] == 742.5


def ask(client, question):
    res = client.post("/assistant/ask", json={"question": question})
    assert res.status_code == 200, res.text
    return res.json()


def test_api_spending_last_three_days(client, setup):
    a = ask(client, "combien j'ai dépensé ces 3 jours ?")
    assert a["intent"] == "spending"
    assert a["value"] == 97.5  # 30 + 45.50 + 22
    assert a["transaction_count"] == 3
    assert a["source"] == "rules"
    assert "97,50" in a["answer"]


def test_api_spending_category(client, setup):
    a = ask(client, "combien en restos ce mois ?")
    assert a["value"] == 52.0
    assert a["transaction_count"] == 2


def test_api_spending_merchant(client, setup):
    a = ask(client, "combien chez carrefour ce mois")
    assert a["value"] == 45.5


def test_api_projection_until_payday(client, setup):
    a = ask(client, "combien j'aurai à la fin du mois à ce rythme ?")
    assert a["intent"] == "projection"
    assert a["value"] <= 742.5
    assert a["value"] == pytest.approx(742.5 - a["daily_pace"] * 11 - a["event_reserves"], abs=0.05)


def test_api_projection_crosses_payday_adds_income(client, setup):
    a = ask(client, "combien j'aurai le 15 décembre ?")
    # Une paie (+2000 €, sans charges) tombe le 1er décembre
    assert a["value"] == pytest.approx(742.5 + 2000 - a["daily_pace"] * 26 - a["event_reserves"], abs=0.05)


def test_api_daily_target_to_keep_amount(client, setup):
    a = ask(client, "combien par jour pour garder 300 € à la paie ?")
    assert a["intent"] == "daily_target"
    # (742,50 - 300 - sorties prévues) / 12 jours restants (du 19 au 30 inclus)
    assert a["value"] == pytest.approx((742.5 - 300 - a["event_reserves"]) / 12, abs=0.01)


def test_api_daily_target_unreachable(client, setup):
    a = ask(client, "combien par jour pour garder 5000 € à la paie ?")
    assert a["value"] == 0.0
    assert "pas possible" in a["answer"].lower()


def test_api_unknown_question_suggests_examples(client, setup):
    a = ask(client, "quelle est la capitale de la France ?")
    assert a["intent"] == "unknown"
    assert a["value"] is None
    assert len(a["suggestions"]) >= 3


def test_api_ai_fallback_parses_unusual_phrasing(client, setup, monkeypatch):
    async def fake_ai(prompt, model, timeout, images_b64=None):
        return {"intent": "spending", "start": "2026-11-17", "end": "2026-11-19", "category": "Dining"}

    async def fake_model(preferred=None):
        return "test-model"

    monkeypatch.setattr(main_module.llm_service, "_generate_json", fake_ai)
    monkeypatch.setattr(main_module.llm_service, "_resolve_text_model", fake_model)
    a = ask(client, "le resto ça m'a fait mal au porte-monnaie ces temps-ci ?")
    assert a["source"] == "ai"
    assert a["intent"] == "spending"
    assert a["value"] == 52.0


def test_api_ai_garbage_is_rejected(client, setup, monkeypatch):
    async def fake_ai(prompt, model, timeout, images_b64=None):
        return {"intent": "spending", "start": "pas une date", "category": "Inventée"}

    async def fake_model(preferred=None):
        return "test-model"

    monkeypatch.setattr(main_module.llm_service, "_generate_json", fake_ai)
    monkeypatch.setattr(main_module.llm_service, "_resolve_text_model", fake_model)
    a = ask(client, "le resto ça m'a fait mal au porte-monnaie ces temps-ci ?")
    # Réponse IA invalide : pas de chiffre inventé, on demande de reformuler
    assert a["intent"] == "unknown"
    assert a["value"] is None


def test_api_rejects_empty_question(client, setup):
    assert client.post("/assistant/ask", json={"question": "   "}).status_code == 422


# ------------------------------------------------- formulations relevées en essai réel

@pytest.mark.parametrize(
    "question, amount",
    [
        ("c'est quoi mon budget quotidien pour mettre 500 balles de côté d'ici fin décembre", 500.0),
        ("combien par jour pour mettre de côté 200 € à la paie", 200.0),
        ("combien par jour pour garder 2k", 2000.0),
    ],
)
def test_daily_target_amount_variants(question, amount):
    q = parse(question)
    assert q.intent == "daily_target"
    assert q.target_amount == amount


def test_labels_read_naturally():
    from app.services.assistant import period_label, projection_answer, understood_label

    assert period_label(date(2026, 11, 1), TODAY, TODAY) == "depuis le 1er nov."
    assert period_label(date(2026, 11, 17), date(2026, 11, 18), TODAY) == "du 17 nov. à hier"
    q = parse("Il faudrait que je dépense combien par jour ?")
    assert understood_label(q, TODAY) == "Budget par jour pour tenir jusqu'au 30 nov."


def test_api_answer_has_no_double_period(client, setup):
    a = ask(client, "combien j'aurai à la fin du mois ?")
    assert ".." not in a["answer"]


def test_food_group_and_eating_out():
    q = parse("combien j'ai dépensé en bouffe ce mois")
    assert q.categories == ["Groceries", "Dining"]
    q = parse("ce que la bouffe dehors m'a coûté ce mois")
    assert q.category == "Dining" and q.categories is None


# ---------------------------------------- v2 : cas qui échouaient lors de l'essai réel

@pytest.mark.parametrize(
    "question, intent",
    [
        ("est-ce que je peux m'acheter une veste à 90 €", "purchase"),
        ("je peux me payer un resto à 60 euros ?", "purchase"),
        ("combien il me reste ?", "balance"),
        ("c'est quoi mon solde", "balance"),
        ("combien j'ai sur mon compte", "balance"),
        ("combien je peux dépenser aujourd'hui", "allowance_today"),
        ("je peux encore dépenser combien ?", "allowance_today"),
        ("combien je peux dépenser cette semaine", "daily_target"),
        ("combien je peux dépenser d'ici la paie", "daily_target"),
        ("combien je dépense par jour en moyenne", "spending"),
        ("c'est quoi ma plus grosse dépense ce mois", "spending"),
        ("il me restera combien à la fin du mois", "projection"),
        ("est ce que je vais être à découvert", "projection"),
        ("il me reste combien par jour", "daily_target"),
    ],
)
def test_v2_intents(question, intent):
    assert parse(question).intent == intent, question


def test_purchase_extracts_item_and_amount():
    q = parse("est-ce que je peux m'acheter une veste à 90 € ?")
    assert q.amount == 90.0
    assert q.item == "une veste"


def test_spending_modes():
    assert parse("combien je dépense par jour en moyenne").mode == "average"
    assert parse("c'est quoi ma plus grosse dépense ce mois").mode == "top"
    assert parse("combien j'ai dépensé ce mois").mode == "total"


def test_budget_scopes():
    assert parse("combien je peux dépenser cette semaine").scope == "week"
    assert parse("combien je peux dépenser d'ici la paie").scope == "total"
    assert parse("combien je peux dépenser par jour").scope == "day"


@pytest.mark.parametrize(
    "question, start, end",
    [
        ("combien j'ai dépensé depuis lundi", date(2026, 11, 16), TODAY),
        ("mes dépenses du week-end", date(2026, 11, 14), date(2026, 11, 15)),
        ("combien j'ai dépensé depuis le début du mois", date(2026, 11, 1), TODAY),
    ],
)
def test_v2_periods(question, start, end):
    q = parse(question)
    assert (q.start, q.end) == (start, end), question


def test_api_balance(client, setup):
    a = ask(client, "combien il me reste ?")
    assert a["intent"] == "balance"
    assert a["value"] == 742.5


def test_api_allowance_today_matches_dashboard_logic(client, setup):
    a = ask(client, "combien je peux dépenser aujourd'hui ?")
    assert a["intent"] == "allowance_today"
    assert a["value"] is not None and a["value"] >= 0
    assert any("Déjà dépensé aujourd'hui : 22,00" in d for d in a["details"])  # Sushi Shop du 19


def test_api_purchase_uses_simulator(client, setup):
    a = ask(client, "est-ce que je peux m'acheter une veste à 90 € ?")
    assert a["intent"] == "purchase"
    assert a["verdict"] in ("comfortable", "tight", "danger")
    assert a["value_suffix"] == " / jour après l'achat"


def test_api_purchase_without_price_asks_for_it(client, setup):
    a = ask(client, "est-ce que je peux m'acheter une veste ?")
    assert a["intent"] == "purchase"
    assert a["value"] is None
    assert "prix" in a["answer"]


def test_api_average_and_top(client, setup):
    a = ask(client, "c'est quoi ma plus grosse dépense ce mois")
    assert a["value"] == 100.0  # Fnac
    assert "Fnac" in a["answer"]
    a = ask(client, "combien je dépense par jour en moyenne ce mois")
    assert a["value"] == pytest.approx(197.5 / 19, abs=0.01)
    assert a["value_suffix"] == " / jour"


def test_api_week_scope(client, setup):
    a = ask(client, "combien je peux dépenser cette semaine")
    assert a["intent"] == "daily_target"
    assert a["value_suffix"] == ""
    assert "dimanche" in a["answer"]


@pytest.mark.parametrize(
    "question, intent",
    [
        ("je peux encore claquer combien aujourd'hui", "allowance_today"),
        ("combien je peux me permettre de dépenser jusqu'à la fin du mois", "daily_target"),
    ],
)
def test_v2_benchmark_regressions(question, intent):
    assert parse(question).intent == intent, question


def test_api_default_daily_budget_matches_dashboard_allowance(client, setup):
    """Sans objectif chiffré, « combien par jour » = la dotation du tableau de bord (un seul chiffre)."""
    per_day = ask(client, "combien je peux dépenser par jour ?")
    today = ask(client, "combien je peux dépenser aujourd'hui ?")
    dotation = next(d for d in today["details"] if d.startswith("Budget du jour"))
    assert f"{per_day['value']:.2f}".replace(".", ",") in dotation
    assert "épargne protégée" in per_day["answer"]


def test_api_purchase_answer_is_french_and_informal(client, setup):
    a = ask(client, "est-ce que je peux m'acheter une veste à 90 € ?")
    assert "€88" not in a["answer"] and "/j" not in a["answer"]  # plus de format anglais
    assert "votre" not in a["answer"].lower()                    # tutoiement, comme le reste de l'app
    assert "par jour pendant" in a["answer"]


def test_no_double_period_anywhere(client, setup):
    for q in ["combien il me reste ?", "combien j'aurai à la fin du mois ?", "combien je peux dépenser par jour ?",
              "est-ce que je peux m'acheter une veste à 90 € ?", "combien j'ai dépensé ce mois"]:
        a = ask(client, q)
        assert ".." not in a["answer"], q
        assert all(".." not in d for d in a["details"]), q
