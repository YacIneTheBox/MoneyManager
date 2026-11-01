from datetime import date
import unittest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import models
from app.schemas import BudgetCalculationRequest, TransactionClassifiedResponse
from app.services.calculator import BudgetEngine
from app.services.calendar_service import CalendarService
from app.services.llm_client import extract_amount_from_text, extract_date_from_text


class MoneyManagerTestSuite(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        models.Base.metadata.create_all(bind=self.engine)
        SessionTesting = sessionmaker(bind=self.engine)
        self.db = SessionTesting()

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
        ]
        for raw, expected_amount, expected_date in cases:
            self.assertEqual(extract_amount_from_text(raw), expected_amount, msg=raw)
            self.assertEqual(extract_date_from_text(raw, ref_date=ref), expected_date, msg=raw)

    def test_schema_normalizes_sign_and_unknown_category(self):
        res = TransactionClassifiedResponse(
            clean_merchant="Leroy Merlin",
            amount=-12.42,
            category="UnknownInventedCategory",
            is_recurring=False,
        )
        self.assertEqual(res.amount, 12.42)
        self.assertEqual(res.category, "Other")

        res_synonym = TransactionClassifiedResponse(
            clean_merchant="Bistrot",
            amount="55,00 €",
            category="Restaurant",
            is_recurring=False,
        )
        self.assertEqual(res_synonym.amount, 55.0)
        self.assertEqual(res_synonym.category, "Dining")

    def test_budget_engine_ignores_recurring_and_uses_abs_amounts(self):
        self.db.add_all(
            [
                models.Transaction(
                    date=date(2026, 10, 10),
                    raw_text="Carrefour -20.00",
                    clean_merchant="Carrefour",
                    amount=-20.0,
                    category="Groceries",
                    is_recurring=False,
                ),
                models.Transaction(
                    date=date(2026, 10, 12),
                    raw_text="Bistrot +30.00",
                    clean_merchant="Bistrot",
                    amount=30.0,
                    category="Dining",
                    is_recurring=False,
                ),
                models.Transaction(
                    date=date(2026, 10, 15),
                    raw_text="Netflix 15.00",
                    clean_merchant="Netflix",
                    amount=15.0,
                    category="Subscriptions",
                    is_recurring=True,
                ),
            ]
        )
        self.db.commit()

        spent = BudgetEngine.get_monthly_spent_liquid(self.db, date(2026, 10, 20))
        self.assertEqual(spent, 50.0)

        calc = BudgetEngine.calculate_daily_limit(
            BudgetCalculationRequest(
                monthly_income=2000,
                savings_target_percent=20,
                fixed_bills=800,
                days_in_month=31,
                current_day=22,
                already_spent_liquid=spent,
                upcoming_event_reserves=50.0,
            )
        )
        # Base pool = 2000 - 400 - 800 = 800; remaining = 800 - 50 - 50 = 700; 10 days left -> 70/day
        self.assertEqual(calc.total_savings_amount, 400.0)
        self.assertEqual(calc.remaining_liquid_pool, 700.0)
        self.assertEqual(calc.daily_liquid_limit, 70.0)

    def test_calendar_extraction(self):
        cal_service = CalendarService()
        events = cal_service.extract_month_events(date(2026, 10, 25))
        titles = [e.title for e in events]
        self.assertIn("Going to Angers", titles)
        self.assertIn("Movie at home with friends", titles)
        self.assertIn("Running at the park", titles)


if __name__ == "__main__":
    unittest.main(verbosity=2)
