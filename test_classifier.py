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

    def test_smart_rollover_and_round_up_savings(self):
        # Créer des transactions dans le cycle en cours pour tester l'arrondi et le rollover
        today = date(2026, 11, 5)
        self.db.add(
            models.Transaction(
                date=today,
                raw_text="CAFE 2.40 EUR",
                clean_merchant="CAFE",
                amount=2.40,
                category="Dining",
                is_recurring=False,
            )
        )
        self.db.add(
            models.Transaction(
                date=today,
                raw_text="BOULANGERIE 1.25 EUR",
                clean_merchant="BOULANGERIE",
                amount=1.25,
                category="Dining",
                is_recurring=False,
            )
        )
        self.db.commit()

        # Arrondi : (3.00 - 2.40) + (2.00 - 1.25) = 0.60 + 0.75 = 1.35 €
        cycle_start, cycle_end = BudgetEngine.get_payday_cycle_bounds(today, payday_day=1)
        round_up = BudgetEngine.get_cycle_round_up_savings(
            self.db, cycle_start=cycle_start, cycle_end=cycle_end
        )
        self.assertAlmostEqual(round_up, 1.35, places=2)

        # Tester les 3 modes de rollover
        for mode in ("smooth", "carry_over", "sweep_to_savings"):
            res = BudgetEngine.calculate_daily_limit(
                BudgetCalculationRequest(
                    monthly_income=2000.0,
                    fixed_bills=500.0,
                    savings_target_percent=20.0,
                    payday_day=1,
                    days_in_month=30,
                    current_day=5,
                    already_spent_liquid=3.65,
                    rollover_mode=mode,
                    round_up_savings_enabled=True,
                ),
                ref_date=today,
                round_up_savings=round_up,
            )
            self.assertEqual(res.rollover_mode, mode)
            self.assertAlmostEqual(res.round_up_savings_total, 1.35, places=2)
            self.assertGreater(res.daily_liquid_limit, 0.0)

    def test_median_daily_burn_rate_with_bulk_groceries(self):
        # Scénario utilisateur : début de cycle (4 jours écoulés), 3 jours de petites dépenses
        # courantes (~6€) et 1 gros plein de courses exceptionnel (120€) fait hier.
        self.db.add_all(
            [
                models.Transaction(
                    date=date(2026, 11, 1),
                    raw_text="BOULANGERIE 5.90",
                    clean_merchant="BOULANGERIE",
                    amount=5.90,
                    category="Dining",
                    is_recurring=False,
                ),
                models.Transaction(
                    date=date(2026, 11, 2),
                    raw_text="TRAMWAY 6.60",
                    clean_merchant="TRAMWAY",
                    amount=6.60,
                    category="Transport",
                    is_recurring=False,
                ),
                models.Transaction(
                    date=date(2026, 11, 3),
                    raw_text="CAFE REPAS 6.50",
                    clean_merchant="CAFE REPAS",
                    amount=6.50,
                    category="Dining",
                    is_recurring=False,
                ),
                models.Transaction(
                    date=date(2026, 11, 3),
                    raw_text="CARREFOUR PLEIN COURSES 120.00",
                    clean_merchant="CARREFOUR",
                    amount=120.00,
                    category="Groceries",
                    is_recurring=False,
                ),
            ]
        )
        self.db.commit()

        stats = BudgetEngine.get_daily_burn_rate_stats(
            self.db, ref_date=date(2026, 11, 4), payday_day=1
        )
        # Médiane des 3 jours courants [5.90, 6.50, 6.60] = 6.50 €/j
        self.assertAlmostEqual(stats["median_daily_spend"], 6.50, places=2)
        # Courses de 120€ amorties sur 30 jours = 4.00 €/j
        self.assertAlmostEqual(stats["amortized_bulk_daily"], 4.00, places=2)
        # Rythme médian lissé = 6.50 + 4.00 = 10.50 €/j (au lieu de la moyenne brute 139/4 = 34.75 €/j !)
        self.assertAlmostEqual(stats["smart_burn_rate"], 10.50, places=2)
        self.assertAlmostEqual(stats["raw_mean_daily_spend"], 34.75, places=2)
        self.assertLess(stats["smart_burn_rate"], stats["raw_mean_daily_spend"])

    def test_api_purchase_simulator_and_stress_test(self):
        client = TestClient(app)

        # Créer une tirelire temporaire pour vérifier le calcul de retard en jours
        r_goal = client.post(
            "/savings-goals",
            json={"name": "PC Portable", "target_amount": 1000.0, "current_saved": 250.0},
        )
        goal_id = r_goal.json()["id"]

        try:
            # 1. Simulateur d'achat ("Puis-je me le permettre ?")
            r_sim = client.post(
                "/budget/purchase-check",
                json={"item_name": "Casque Audio", "amount": 120.0},
            )
            self.assertEqual(r_sim.status_code, 200)
            sim_data = r_sim.json()
            self.assertIn(sim_data["verdict"], ["comfortable", "tight", "danger"])
            self.assertLess(
                sim_data["new_daily_limit"], sim_data["current_daily_limit"]
            )
            self.assertAlmostEqual(
                sim_data["bank_balance_after_purchase"],
                sim_data["current_bank_balance"] - 120.0,
                places=2,
            )
            self.assertTrue(len(sim_data["goals_impact"]) >= 1)
            self.assertGreater(sim_data["goals_impact"][0]["delay_days"], 0)

            # 2. Stress-Test Financier & Scénarios What-If
            r_stress = client.post(
                "/budget/stress-test",
                json={
                    "scenario_name": "Panne Voiture + Inflation",
                    "unexpected_expense": 500.0,
                    "fixed_bills_delta": 50.0,
                    "income_delta": -100.0,
                    "horizon_days": 60,
                },
            )
            self.assertEqual(r_stress.status_code, 200)
            stress_data = r_stress.json()
            self.assertLess(
                stress_data["stressed_daily_limit"],
                stress_data["baseline_daily_limit"],
            )
            self.assertTrue(len(stress_data["timeline"]) > 0)
            self.assertTrue(len(stress_data["recommendations"]) > 0)
        finally:
            client.delete(f"/savings-goals/{goal_id}")

    def test_pdf_statement_summary_blacklist_filtering(self):
        # Simule le texte brut d'un relevé bancaire PDF contenant des lignes récapitulatives
        statement_text = """
        RELEVÉ DE COMPTE N° 2026-10
        IBAN : FR76 3000 4000 0500 0012 3456 789
        Solde précédent au 30/09/2026 : 1 850,00 €
        05/10/2026 CB CARREFOUR CITY -34,50 €
        06/10/2026 PHARMACIE CENTRALE -12,80 €
        10/10/2026 VIREMENT RECU SALAIRE +2 000,00 €
        Débit sur le mois : -1 450,20 €
        Débits sur le mois 820,50 EUR
        Total des débits du mois : 1 450,20 €
        Total des opérations : -1 450,20 €
        Cumul des débits : 990,00 €
        Plafond carte bancaire : 2 500,00 €
        Plafond de retrait : 500,00 €
        Autorisation de découvert : 400,00 €
        Nouveau solde au 31/10/2026 : 2 402,70 €
        Solde créditeur : 2 402,70 €
        """
        raw_items = self.ingestion.parse_text_lines(
            statement_text, ref_date=date(2026, 11, 1)
        )
        preview = asyncio.run(
            self.ingestion.prepare_preview_items(
                raw_items, self.db, ref_date=date(2026, 11, 1)
            )
        )

        # Seules les 2 vraies dépenses doivent être extraites (aucun "Débit sur le mois", ni solde, ni salaire)
        self.assertEqual(len(preview), 2)
        merchants = [p.clean_merchant.upper() for p in preview]
        amounts = [p.amount for p in preview]
        self.assertTrue(any("CARREFOUR" in m for m in merchants))
        self.assertTrue(any("PHARMACIE" in m for m in merchants))
        self.assertEqual(amounts, [34.50, 12.80])


if __name__ == "__main__":
    unittest.main(verbosity=2)
