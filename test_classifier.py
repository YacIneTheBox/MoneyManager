import asyncio
from datetime import date
import unittest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import models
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

    def test_screenshot_vision_items_with_negative_amounts_are_saved(self):
        vision_extracted = [
            {
                "date": "05/10",
                "clean_merchant": "VILLEJUIF SUPERM",
                "amount": -0.5,
                "category": "Groceries",
                "is_recurring": False,
                "raw_text": "VILLEJUIF SUPERM 14h14 • 94800 VILLEJUIF",
            },
            {
                "date": "Lundi 5 octobre",
                "clean_merchant": "NEWWAI",
                "amount": "-9,80 €",
                "category": "Dining",
                "is_recurring": False,
                "raw_text": "NEWWAI 13h34 • 94800 VILLEJUIF",
            },
            {
                "date": "Vendredi 2 octobre",
                "clean_merchant": "VELIB METROPOLE",
                "amount": -0.37,
                "category": "Transport",
                "is_recurring": False,
                "raw_text": "VELIB METROPOLE 05h54",
            },
        ]
        saved, skipped = asyncio.run(
            self.ingestion.resolve_and_save_items(
                vision_extracted, self.db, ref_date=date(2026, 11, 1)
            )
        )
        self.assertEqual(skipped, 0)
        self.assertEqual(len(saved), 3)
        self.assertEqual(saved[0].amount, 0.50)
        self.assertEqual(saved[0].date, date(2026, 10, 5))
        self.assertEqual(saved[1].amount, 9.80)
        self.assertEqual(saved[1].date, date(2026, 10, 5))
        self.assertEqual(saved[2].amount, 0.37)
        self.assertEqual(saved[2].date, date(2026, 10, 2))

    def test_future_balance_prediction(self):
        ref = date(2026, 11, 1)
        req = BalancePredictionRequest(
            current_bank_balance=1500.0,
            target_date=date(2026, 12, 1),
            monthly_income=2000.0,
            savings_target_percent=20.0,
            fixed_bills=800.0,
            current_day=1,
        )
        res = BudgetEngine.predict_future_balance(req, self.db, ref_date=ref)
        self.assertEqual(res.days_until_target, 30)
        self.assertEqual(res.paydays_crossed, 1)
        # Avec 20% mis de côté (400€/mois), sur 1 cycle de 30 jours, le solde augmente de +400€ -> 1900€
        self.assertEqual(res.cumulative_savings_set_aside, 400.0)
        self.assertEqual(res.projected_balance_target_plan, 1900.0)

    def test_schema_normalizes_sign_and_unknown_category(self):
        res = TransactionClassifiedResponse(
            clean_merchant="Leroy Merlin",
            amount=-12.42,
            category="UnknownInventedCategory",
            is_recurring=False,
        )
        self.assertEqual(res.amount, 12.42)
        self.assertEqual(res.category, "Other")


if __name__ == "__main__":
    unittest.main(verbosity=2)
