import asyncio
from datetime import date
import pytest

from app import models
from app.services.llm_client import extract_amount_from_text, extract_date_from_text


def test_extract_amount_and_date_from_text():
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
        assert extract_amount_from_text(raw) == expected_amount
        assert extract_date_from_text(raw, ref_date=ref) == expected_date


@pytest.mark.asyncio
async def test_deduplication_and_preview(db_session, ingestion_service):
    # Insérer une première transaction
    db_session.add(
        models.Transaction(
            date=date(2026, 10, 5),
            raw_text="VILLEJUIF SUPERM -0.50",
            clean_merchant="VILLEJUIF SUPERM",
            amount=0.50,
            category="Groceries",
            is_recurring=False,
        )
    )
    db_session.commit()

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
    preview = await ingestion_service.prepare_preview_items(
        raw_batch, db_session, ref_date=date(2026, 11, 1)
    )
    assert len(preview) == 2
    assert preview[0].is_duplicate is True
    assert preview[1].is_duplicate is False


@pytest.mark.asyncio
async def test_pdf_statement_summary_blacklist_filtering(db_session, ingestion_service):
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
    raw_items = ingestion_service.parse_text_lines(
        statement_text, ref_date=date(2026, 11, 1)
    )
    preview = await ingestion_service.prepare_preview_items(
        raw_items, db_session, ref_date=date(2026, 11, 1)
    )

    # Seules les 2 vraies dépenses sont retenues
    assert len(preview) == 2
    merchants = [p.clean_merchant.upper() for p in preview]
    amounts = [p.amount for p in preview]
    assert any("CARREFOUR" in m for m in merchants)
    assert any("PHARMACIE" in m for m in merchants)
    assert amounts == [34.50, 12.80]
