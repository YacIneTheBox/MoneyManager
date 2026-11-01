import asyncio
from datetime import date
import unittest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import models
from app.main import app
from app.schemas import (
    BalancePredictionRequest,
    BudgetCalculationRequest,
    TransactionClassifiedResponse,
)
from app.services.calculator import BudgetEngine
from app.services.calendar_service import CalendarService
from app.services.ingestion_service import IngestionService
from app.services.llm_client import LLMService, extract_amount_from_text, extract_date_from_text


class MoneyManagerTestSuite(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        models.Base.metadata.create_all(bind=self.engine)
        SessionTesting = sessionmaker(bind=self.engine)
        self.db = SessionTesting()
        self.ingestion = IngestionService(llm_service=LLMService())

    def tearDown(self):
        self.db.close()

    def test_extract_amount_and_date_from_raw_strings(self):
        ref = date(2026, 11, 1)
        cases = [
            ("CB 028/10 CARREFOUR CITY -6.44 EUR", 6.44, date(2026, 10, 28)),
            ("CB 026/10 LEROY MERLIN -12.42 EUR", 12.42, date(2026, 10, 26)),
            ("le joker bar 5.9 euro 27/10", 5.90, date(2026, 10, 27)),
            ("angers irigo tram 6.60 euro 25/10", 6.60, date(2026, 10, 25)),
            ("cb food Rayan's 6.50 26/10", 6.50, date(2026, 10, 26)),
            ("Lundi 5 octobre VILLEJUIF SUPERM 14h14 94800 -0,50 €", 0.50, date(2026, 10, 5)),
            ("Vendredi 2 octobre VELIB METROPOLE 05h54 -0,37 €", 0.37, date(2026, 10, 2)),
        ]
        for raw, expected_amount, expected_date in cases:
            self.assertEqual(extract_amount_from_text(raw), expected_amount, msg=raw)
            self.assertEqual(extract_date_from_text(raw, ref_date=ref), expected_date, msg=raw)

    def test_payday_cycle_bounds_and_paydays_crossed(self):
        # Si on est le 1er novembre 2026 et qu'on reçoit son salaire le 27 du mois :
        # Le cycle en cours a commencé le 27 octobre 2026 et finit le 26 novembre 2026
        start, end = BudgetEngine.get_payday_cycle_bounds(date(2026, 11, 1), payday_day=27)
        self.assertEqual(start, date(2026, 10, 27))
        self.assertEqual(end, date(2026, 11, 26))

        # D'ici le 28 novembre 2026, on traverse 1 jour de paie (le 27 novembre)
        crossed = BudgetEngine.count_paydays_between(
            date(2026, 11, 1), date(2026, 11, 28), payday_day=27
        )
        self.assertEqual(crossed, 1)

        # D'ici le 20 novembre 2026, on n'a pas encore traversé le jour de paie du 27
        crossed_before = BudgetEngine.count_paydays_between(
            date(2026, 11, 1), date(2026, 11, 20), payday_day=27
        )
        self.assertEqual(crossed_before, 0)

    def test_deduplication_and_preview(self):
        # Insérer une première transaction en base
        self.db.add(
            models.Transaction(
                date=date(2026, 10, 5),
                raw_text="VILLEJUIF SUPERM -0.50",
                clean_merchant="VILLEJUIF SUPERM",
                amount=0.50,
                category="Groceries",
                is_recurring=False,
            )
        )
        self.db.commit()

        raw_batch = [
            {
                "date": "05/10/2026",
                "clean_merchant": "VILLEJUIF SUPERM",
                "amount": -0.50,
                "category": "Groceries",
                "raw_text": "VILLEJUIF SUPERM -0,50 €",
            },
            {
                "date": "05/10/2026",
                "clean_merchant": "NEWWAI",
                "amount": -9.80,
                "category": "Dining",
                "raw_text": "NEWWAI -9,80 €",
            },
        ]
        preview = asyncio.run(
            self.ingestion.prepare_preview_items(raw_batch, self.db, ref_date=date(2026, 11, 1))
        )
        self.assertEqual(len(preview), 2)
        self.assertTrue(preview[0].is_duplicate)
        self.assertFalse(preview[1].is_duplicate)

    def test_api_savings_goals_interactive_calendar_and_balance_decrement(self):
        client = TestClient(app)

        # 1. Créer un objectif d'épargne (Tirelire)
        r_goal = client.post(
            "/savings-goals",
            json={"name": "Vacances Été", "target_amount": 800.0, "current_saved": 200.0},
        )
        self.assertEqual(r_goal.status_code, 200)
        goal_data = r_goal.json()
        self.assertEqual(goal_data["remaining_needed"], 600.0)
        self.assertEqual(goal_data["progress_percent"], 25.0)
        self.assertIsNotNone(goal_data["estimated_completion_date"])
        client.delete(f"/savings-goals/{goal_data['id']}")

        # 2. Ajouter un événement dans le calendrier interactif
        r_ev = client.post(
            "/calendar/events",
            json={"title": "Soirée Karting", "date": "2026-11-15", "estimated_cost": 35.0},
        )
        self.assertEqual(r_ev.status_code, 200)
        ev_id = r_ev.json()["id"]
        self.assertEqual(r_ev.json()["estimated_cost"], 35.0)

        # Vérifier qu'il apparaît dans la liste du mois
        r_list = client.get("/calendar/events?year=2026&month=11")
        self.assertTrue(any(e["id"] == ev_id for e in r_list.json()))
        client.delete(f"/calendar/events/{ev_id}")

        # 3. Tester la confirmation d'import et la décrémentation automatique du solde bancaire
        bal_before = client.get("/settings").json()["current_bank_balance"]
        r_conf = client.post(
            "/transactions/ingest/confirm",
            json={
                "source_type": "image",
                "items": [
                    {
                        "date": "2026-10-30",
                        "clean_merchant": "Test Boulangerie",
                        "amount": 10.0,
                        "category": "Dining",
                        "is_recurring": False,
                        "raw_text": "Test Boulangerie 10.00 EUR",
                        "is_duplicate": False,
                    }
                ],
            },
        )
        self.assertEqual(r_conf.status_code, 200)
        conf_data = r_conf.json()
        self.assertAlmostEqual(conf_data["new_bank_balance"], bal_before - 10.0, places=2)

        # Supprimer la transaction restaure le solde bancaire
        tx_id = conf_data["transactions"][0]["id"]
        r_del = client.delete(f"/transactions/{tx_id}")
        self.assertAlmostEqual(r_del.json()["new_bank_balance"], bal_before, places=2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
