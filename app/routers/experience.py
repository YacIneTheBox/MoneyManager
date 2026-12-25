"""
Routeur Expérience & Intelligence Financière v0.9 :
- Onboarding guidé au premier lancement & jeu de données de démonstration en 1 clic ;
- Plafonds d'enveloppes mensuels par catégorie (CategoryBudget) ;
- Dépenses partagées & avances de frais (Split Transaction & Settle Advance) ;
- Bilan récapitulatif de cycle (« Aura Replay / Wrapped »).
"""
from datetime import date, timedelta
import math
import re
import statistics
import uuid
from typing import Dict, List

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from app import models
from app.database import get_db
from app.schemas import (
    AdvanceSettleResponse,
    BudgetSettingsSchema,
    CategoryBudgetRead,
    CategoryBudgetUpsert,
    CycleRecapCategoryItem,
    CycleRecapDayItem,
    CycleRecapFixedBillItem,
    CycleRecapMerchantItem,
    CycleRecapResponse,
    CycleRecapTopItem,
    DemoSeedResponse,
    OnboardingCompleteRequest,
    OnboardingStatusResponse,
    TransactionRead,
    TransactionSplitRequest,
    TransactionSplitResponse,
    extract_tags_from_text,
)
from app.services.assistant import CATEGORY_LABELS, eur
from app.services.calculator import (
    BudgetEngine,
    budget_date_expr,
    budget_scope_filter,
    effective_budget_date,
    is_income_credit_tx,
    round_money,
)

router = APIRouter(tags=["experience"])


def _compute_category_budget_read(
    row: models.CategoryBudget, spent_by_cat: Dict[str, float]
) -> CategoryBudgetRead:
    limit_val = round_money(float(row.monthly_limit))
    spent = round_money(max(0.0, spent_by_cat.get(row.category, 0.0)))
    remaining = round_money(max(0.0, limit_val - spent))
    pct = round((spent / limit_val) * 100.0, 1) if limit_val > 0 else 0.0
    status = "overrun" if spent > limit_val else ("warning" if pct >= 80.0 else "ok")
    return CategoryBudgetRead(
        id=row.id,
        category=row.category,
        category_label=CATEGORY_LABELS.get(row.category, row.category).capitalize(),
        monthly_limit=limit_val,
        spent_this_cycle=spent,
        remaining=remaining,
        progress_percent=pct,
        status=status,
    )


def _cycle_spent_by_category(db: Session, cycle_start: date, cycle_end: date) -> Dict[str, float]:
    rows = (
        db.query(
            models.Transaction.category,
            models.Transaction.amount,
            models.Transaction.raw_text,
            models.Transaction.clean_merchant,
        )
        .filter(
            budget_date_expr() >= cycle_start,
            budget_date_expr() <= cycle_end,
            models.Transaction.is_recurring.is_(False),
            models.Transaction.amount.isnot(None),
            budget_scope_filter(),
        )
        .all()
    )
    totals: Dict[str, float] = {}
    for cat, amt, raw_t, merch in rows:
        val = float(amt)
        if is_income_credit_tx(raw_t, merch, val):
            continue
        totals[cat] = totals.get(cat, 0.0) + val
    return {cat: round_money(max(0.0, total)) for cat, total in totals.items()}


# ============================================================================
# 1. ONBOARDING & MODE DÉMO EN 1 CLIC
# ============================================================================

@router.get("/onboarding/status", response_model=OnboardingStatusResponse)
def get_onboarding_status(db: Session = Depends(get_db)):
    import app.main as _main

    row = _main._get_or_create_settings(db)
    tx_count = db.query(func.count(models.Transaction.id)).scalar() or 0
    bills_count = db.query(func.count(models.FixedBill.id)).scalar() or 0
    goals_count = db.query(func.count(models.SavingsGoal.id)).scalar() or 0
    has_data = (tx_count + bills_count + goals_count) > 0
    completed = bool(row.onboarding_completed) or has_data
    return OnboardingStatusResponse(
        needs_onboarding=not completed,
        has_data=has_data,
        onboarding_completed=bool(row.onboarding_completed),
    )


@router.post("/onboarding/skip")
def skip_onboarding(db: Session = Depends(get_db)):
    import app.main as _main

    row = _main._get_or_create_settings(db)
    row.onboarding_completed = True
    db.commit()
    return {"status": "skipped", "onboarding_completed": True}


@router.post("/onboarding/complete", response_model=BudgetSettingsSchema)
def complete_onboarding(payload: OnboardingCompleteRequest, db: Session = Depends(get_db)):
    import app.main as _main

    row = _main._get_or_create_settings(db)
    primary = _main._ensure_primary_account(db)
    primary.balance = round_money(payload.current_bank_balance)

    if payload.savings_account_balance is not None and payload.savings_account_balance > 0:
        existing_livret = (
            db.query(models.Account)
            .filter(models.Account.include_in_budget.is_(False), models.Account.is_archived.is_(False))
            .first()
        )
        if existing_livret:
            existing_livret.balance = round_money(payload.savings_account_balance)
        else:
            db.add(
                models.Account(
                    name="Livret A",
                    type="livret_a",
                    balance=round_money(payload.savings_account_balance),
                    include_in_budget=False,
                    is_primary=False,
                )
            )

    row.monthly_income = round_money(payload.monthly_income)
    row.payday_day = max(1, min(31, int(payload.payday_day)))
    row.savings_target_percent = float(payload.savings_target_percent)
    row.onboarding_completed = True

    existing_bill_names = {b.name.strip().lower() for b in db.query(models.FixedBill).all()}
    for item in payload.fixed_bills_items:
        b_name = item.name.strip()
        if b_name and b_name.lower() not in existing_bill_names:
            existing_bill_names.add(b_name.lower())
            db.add(
                models.FixedBill(
                    name=b_name,
                    amount=round_money(abs(item.amount)),
                    category=item.category,
                    is_active=True,
                )
            )

    db.flush()
    if db.query(func.count(models.FixedBill.id)).scalar():
        _main._sync_fixed_bills_total(db)
    _main._sync_budget_balance(db)
    db.commit()
    db.refresh(row)
    return BudgetSettingsSchema(
        current_bank_balance=row.current_bank_balance,
        monthly_income=row.monthly_income,
        savings_target_percent=row.savings_target_percent,
        fixed_bills=row.fixed_bills,
        payday_day=row.payday_day,
        rollover_mode=row.rollover_mode or "smooth",
        round_up_savings_enabled=bool(row.round_up_savings_enabled),
        preferred_llm_model=row.preferred_llm_model,
        preferred_vision_model=row.preferred_vision_model,
        onboarding_completed=bool(row.onboarding_completed),
        auto_lock_minutes=int(row.auto_lock_minutes or 0),
    )


@router.post("/onboarding/demo", response_model=DemoSeedResponse)
def seed_demo_data(db: Session = Depends(get_db)):
    """Charge un jeu de données réaliste pour explorer toutes les fonctionnalités en 1 clic."""
    import app.main as _main

    today = _main.date.today()
    row = _main._get_or_create_settings(db)
    row.monthly_income = 2650.0
    row.savings_target_percent = 18.0
    row.payday_day = 1
    row.rollover_mode = "smooth"
    row.round_up_savings_enabled = True
    row.onboarding_completed = True

    primary = _main._ensure_primary_account(db)
    primary.name = "Compte courant BoursoBank"
    primary.balance = 1680.0

    accounts_created = 0
    if not db.query(models.Account).filter(models.Account.type == "livret_a").first():
        db.add(
            models.Account(
                name="Livret A",
                type="livret_a",
                institution="BoursoBank",
                balance=4200.0,
                include_in_budget=False,
                is_primary=False,
            )
        )
        accounts_created += 1

    bills_seed = [
        ("Loyer & Charges", 780.0, "Utilities"),
        ("Électricité EDF", 68.0, "Utilities"),
        ("Fibre & Mobile", 39.99, "Utilities"),
        ("Netflix", 13.49, "Subscriptions"),
    ]
    existing_bills = {b.name.lower() for b in db.query(models.FixedBill).all()}
    bills_created = 0
    for name, amt, cat in bills_seed:
        if name.lower() not in existing_bills:
            db.add(models.FixedBill(name=name, amount=amt, category=cat, is_active=True))
            bills_created += 1

    goals_seed = [
        ("Voyage Japon", 2400.0, 950.0),
        ("Coussin de sécurité", 5000.0, 3200.0),
    ]
    existing_goals = {g.name.lower() for g in db.query(models.SavingsGoal).all()}
    goals_created = 0
    for name, target, saved in goals_seed:
        if name.lower() not in existing_goals:
            db.add(models.SavingsGoal(name=name, target_amount=target, current_saved=saved))
            goals_created += 1

    cycle_start, cycle_end = BudgetEngine.get_payday_cycle_bounds(today, 1)
    prev_start, _ = BudgetEngine.get_payday_cycle_bounds(cycle_start - timedelta(days=1), 1)

    def _d(base: date, offset_days: int) -> date:
        return min(today, base + timedelta(days=offset_days))

    tx_seed = [
        # Cycle précédent (pour activer les comparaisons et la détection d'abonnements)
        (prev_start + timedelta(days=4), "SPOTIFY ABONNEMENT", "Spotify", 10.99, "Subscriptions", True, False),
        (prev_start + timedelta(days=6), "CARREFOUR MARKET", "Carrefour Market", 88.40, "Groceries", False, False),
        (prev_start + timedelta(days=11), "LE PETIT BISTROT", "Le Petit Bistrot", 34.00, "Dining", False, False),
        (prev_start + timedelta(days=18), "SNCF CONNECT", "SNCF Connect", 49.00, "Transport", False, False),
        # Cycle en cours
        (_d(cycle_start, 0), "CARREFOUR PLEIN COURSES #courses", "Carrefour Market", 96.80, "Groceries", False, False),
        (_d(cycle_start, 1), "BOULANGERIE PAUL", "Boulangerie Paul", 4.30, "Dining", False, False),
        (_d(cycle_start, 2), "SPOTIFY ABONNEMENT", "Spotify", 12.99, "Subscriptions", True, False),
        (_d(cycle_start, 3), "NAVIGO RATP", "Navigo RATP", 18.40, "Transport", False, False),
        (_d(cycle_start, 4), "TRATTORIA ROMA (Ma part) #partage", "Trattoria Roma", 28.00, "Dining", False, False),
        (_d(cycle_start, 4), "Avance · Trattoria Roma (Lucas & Emma) #avance", "Avance · Trattoria Roma", 56.00, "Dining", False, True),
        (_d(cycle_start, 5), "PICARD SURGELES #courses", "Picard", 31.50, "Groceries", False, False),
        (_d(cycle_start, 6), "PHARMACIE CENTRALE", "Pharmacie Centrale", 14.20, "Health", False, False),
        (_d(cycle_start, 7), "DECATHLON #sport", "Decathlon", 44.90, "Shopping", False, False),
    ]

    txs_created = 0
    total_current_debits = 0.0
    for tx_d, raw, merch, amt, cat, is_rec, excl in tx_seed:
        db.add(
            models.Transaction(
                date=tx_d,
                raw_text=raw,
                clean_merchant=merch,
                amount=amt,
                category=cat,
                is_recurring=is_rec,
                account_id=primary.id,
                exclude_from_budget=excl,
            )
        )
        txs_created += 1
        if tx_d >= cycle_start:
            total_current_debits += amt

    primary.balance = round_money(primary.balance - total_current_debits)

    # Plafonds d'enveloppes par catégorie
    envelopes_seed = [
        ("Groceries", 320.0),
        ("Dining", 140.0),
        ("Shopping", 120.0),
        ("Entertainment", 90.0),
    ]
    existing_cats = {c.category for c in db.query(models.CategoryBudget).all()}
    cat_budgets_created = 0
    for cat, lim in envelopes_seed:
        if cat not in existing_cats:
            db.add(models.CategoryBudget(category=cat, monthly_limit=lim))
            cat_budgets_created += 1

    # Événements calendrier à venir
    events_created = 0
    for title, delta_d, cost in [
        ("Dîner anniversaire Claire", 4, 45.0),
        ("Week-end famille train", 9, 65.0),
    ]:
        ev_date = min(cycle_end, today + timedelta(days=delta_d))
        exists = (
            db.query(models.CalendarEvent)
            .filter(models.CalendarEvent.title == title, models.CalendarEvent.date == ev_date)
            .first()
        )
        if not exists:
            db.add(
                models.CalendarEvent(
                    uid=f"demo-{uuid.uuid4().hex[:10]}@auramoney.local",
                    title=title,
                    date=ev_date,
                    estimated_cost=cost,
                )
            )
            events_created += 1

    db.flush()
    _main._sync_fixed_bills_total(db)
    new_bal = _main._sync_budget_balance(db)
    db.commit()

    return DemoSeedResponse(
        accounts_created=accounts_created,
        transactions_created=txs_created,
        fixed_bills_created=bills_created,
        savings_goals_created=goals_created,
        events_created=events_created,
        category_budgets_created=cat_budgets_created,
        new_bank_balance=new_bal,
    )


# ============================================================================
# 2. VRAIS PLAFONDS D'ENVELOPPES PAR CATÉGORIE
# ============================================================================

@router.get("/category-budgets", response_model=List[CategoryBudgetRead])
def list_category_budgets(db: Session = Depends(get_db)):
    import app.main as _main

    today = _main.date.today()
    settings_row = _main._get_or_create_settings(db)
    cycle_start, cycle_end = BudgetEngine.get_payday_cycle_bounds(today, settings_row.payday_day)
    spent_by_cat = _cycle_spent_by_category(db, cycle_start, cycle_end)

    rows = db.query(models.CategoryBudget).order_by(models.CategoryBudget.monthly_limit.desc()).all()
    return [_compute_category_budget_read(r, spent_by_cat) for r in rows]


@router.put("/category-budgets", response_model=CategoryBudgetRead)
def upsert_category_budget(payload: CategoryBudgetUpsert, db: Session = Depends(get_db)):
    import app.main as _main

    today = _main.date.today()
    settings_row = _main._get_or_create_settings(db)
    cycle_start, cycle_end = BudgetEngine.get_payday_cycle_bounds(today, settings_row.payday_day)

    row = (
        db.query(models.CategoryBudget)
        .filter(models.CategoryBudget.category == payload.category)
        .first()
    )
    if not row:
        row = models.CategoryBudget(
            category=payload.category,
            monthly_limit=round_money(payload.monthly_limit),
        )
        db.add(row)
    else:
        row.monthly_limit = round_money(payload.monthly_limit)
    db.commit()
    db.refresh(row)

    spent_by_cat = _cycle_spent_by_category(db, cycle_start, cycle_end)
    return _compute_category_budget_read(row, spent_by_cat)


@router.delete("/category-budgets/{category}")
def delete_category_budget(category: str, db: Session = Depends(get_db)):
    row = (
        db.query(models.CategoryBudget)
        .filter(models.CategoryBudget.category == category)
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="Plafond de catégorie introuvable.")
    db.delete(row)
    db.commit()
    return {"status": "deleted", "category": category}


# ============================================================================
# 3. DÉPENSES PARTAGÉES & AVANCES DE FRAIS (SPLIT TRANSACTION)
# ============================================================================

@router.post("/transactions/{tx_id}/split", response_model=TransactionSplitResponse)
def split_transaction_advance(
    tx_id: int, payload: TransactionSplitRequest, db: Session = Depends(get_db)
):
    """
    Découpe une dépense payée pour plusieurs personnes (ex. 120 € au resto) en :
    1) Ta part personnelle comptée dans ton budget (ex. 30 €) ;
    2) L'avance hors-budget en attente de remboursement (ex. 90 € #avance).
    Le total débité sur le compte bancaire ne change pas (120 € sont bien sortis).
    """
    tx = db.query(models.Transaction).filter(models.Transaction.id == tx_id).first()
    if not tx:
        raise HTTPException(status_code=404, detail="Transaction introuvable.")
    total_amt = round_money(float(tx.amount))
    if total_amt <= 0:
        raise HTTPException(status_code=400, detail="Seule une dépense positive peut être partagée.")

    my_share = round_money(payload.my_share)
    if my_share >= total_amt:
        raise HTTPException(
            status_code=400,
            detail="Ta part personnelle doit être strictement inférieure au montant total de la dépense.",
        )

    advanced_amt = round_money(total_amt - my_share)
    base_merchant = re.sub(r"\s*\(Ma part\)$", "", tx.clean_merchant).strip()
    note_clean = (payload.person_or_note or "").strip()

    # 1. Mise à jour de la part personnelle
    tx.amount = my_share
    tx.clean_merchant = f"{base_merchant} (Ma part)"
    existing_tags = extract_tags_from_text(tx.raw_text, tx.clean_merchant)
    if "partage" not in existing_tags:
        tx.raw_text = f"{tx.raw_text.strip()} #partage"

    # 2. Création de la ligne d'avance hors-budget (#avance)
    adv_label = f"Avance · {base_merchant}" + (f" ({note_clean})" if note_clean else "")
    adv_raw = f"{adv_label} #avance"
    adv_tx = models.Transaction(
        date=tx.date,
        raw_text=adv_raw,
        clean_merchant=adv_label,
        amount=advanced_amt,
        category=tx.category,
        is_recurring=False,
        account_id=tx.account_id,
        exclude_from_budget=True,
    )
    db.add(adv_tx)
    db.commit()
    db.refresh(tx)
    db.refresh(adv_tx)

    return TransactionSplitResponse(
        personal_transaction=TransactionRead.model_validate(tx),
        advance_transaction=TransactionRead.model_validate(adv_tx),
        advanced_amount=advanced_amt,
    )


@router.post("/transactions/{tx_id}/settle-advance", response_model=AdvanceSettleResponse)
def settle_advance_transaction(tx_id: int, db: Session = Depends(get_db)):
    """
    Marque une avance (#avance) comme remboursée :
    - Crée l'entrée de remboursement (-montant, hors-budget) qui recrédite le compte bancaire ;
    - Marque l'avance initiale comme #avance_remboursee.
    """
    import app.main as _main

    adv_tx = db.query(models.Transaction).filter(models.Transaction.id == tx_id).first()
    if not adv_tx:
        raise HTTPException(status_code=404, detail="Avance introuvable.")
    tags = extract_tags_from_text(adv_tx.raw_text, adv_tx.clean_merchant)
    if "avance_remboursee" in tags:
        raise HTTPException(status_code=400, detail="Cette avance a déjà été marquée comme remboursée.")

    adv_amount = round_money(abs(float(adv_tx.amount)))
    target_account = _main._resolve_account(db, adv_tx.account_id, for_write=False)

    # Marquer l'avance d'origine comme soldée
    adv_tx.raw_text = re.sub(r"#avance\b", "#avance_remboursee", adv_tx.raw_text)
    if "#avance_remboursee" not in adv_tx.raw_text:
        adv_tx.raw_text = f"{adv_tx.raw_text.strip()} #avance_remboursee"

    reimb_tx = models.Transaction(
        date=_main.date.today(),
        raw_text=f"Remboursement reçu · {adv_tx.clean_merchant} #remboursement",
        clean_merchant=f"Remboursement · {adv_tx.clean_merchant.replace('Avance · ', '')}",
        amount=-adv_amount,
        category=adv_tx.category,
        is_recurring=False,
        account_id=target_account.id,
        exclude_from_budget=True,
    )
    db.add(reimb_tx)
    new_bal = _main._apply_balance_delta(db, target_account, adv_amount)
    db.commit()
    db.refresh(adv_tx)
    db.refresh(reimb_tx)

    return AdvanceSettleResponse(
        settled_advance=TransactionRead.model_validate(adv_tx),
        reimbursement_transaction=TransactionRead.model_validate(reimb_tx),
        new_bank_balance=new_bal,
    )


# ============================================================================
# 4. BILAN DE FIN DE CYCLE (« AURA REPLAY / WRAPPED »)
# ============================================================================

@router.get("/budget/cycle-recap", response_model=CycleRecapResponse)
def get_cycle_recap(
    offset: int = Query(default=0, ge=-24, le=0, description="0 = cycle en cours, -1 = cycle précédent"),
    db: Session = Depends(get_db),
):
    import app.main as _main

    today = _main.date.today()
    settings_row = _main._get_or_create_settings(db)
    payday = settings_row.payday_day

    cycle_start, cycle_end = BudgetEngine.get_payday_cycle_bounds(today, payday)
    for _ in range(abs(offset)):
        cycle_start, cycle_end = BudgetEngine.get_payday_cycle_bounds(
            cycle_start - timedelta(days=1), payday
        )

    prev_start, prev_end = BudgetEngine.get_payday_cycle_bounds(
        cycle_start - timedelta(days=1), payday
    )

    is_complete = cycle_end < today
    effective_end = min(today, cycle_end)
    days_total = max(1, (cycle_end - cycle_start).days + 1)
    if is_complete:
        days_elapsed = days_total
        days_remaining = 0
    elif today < cycle_start:
        days_elapsed = 0
        days_remaining = days_total
    else:
        days_elapsed = max(1, (effective_end - cycle_start).days + 1)
        days_remaining = max(0, (cycle_end - today).days)

    # Opérations comptées dans le cycle (strictement hors « Hors budget » et sur comptes budget)
    all_cycle_txs = (
        db.query(models.Transaction)
        .filter(
            budget_date_expr() >= cycle_start,
            budget_date_expr() <= effective_end,
            models.Transaction.amount.isnot(None),
            budget_scope_filter(),
        )
        .all()
    )

    variable_txs = [
        t
        for t in all_cycle_txs
        if not t.is_recurring
        and not is_income_credit_tx(t.raw_text, t.clean_merchant, float(t.amount))
    ]
    recurring_transactions_total = round_money(
        sum(
            float(t.amount)
            for t in all_cycle_txs
            if t.is_recurring and float(t.amount) > 0
        )
    )

    expenses = [t for t in variable_txs if float(t.amount) > 0]
    refund_txs = [t for t in variable_txs if float(t.amount) < 0]
    refunds = round_money(sum(abs(float(t.amount)) for t in refund_txs))
    gross_spent = round_money(sum(float(t.amount) for t in expenses))
    net_spent = round_money(max(0.0, gross_spent - refunds))

    by_day_amount: Dict[date, float] = {}
    by_day_count: Dict[date, int] = {}
    by_merchant: Dict[str, Dict[str, object]] = {}
    cat_gross: Dict[str, float] = {}
    cat_refunds: Dict[str, float] = {}
    cat_counts: Dict[str, int] = {}

    for t in variable_txs:
        amt = float(t.amount)
        d = effective_budget_date(t)
        if amt > 0:
            by_day_amount[d] = by_day_amount.get(d, 0.0) + amt
            by_day_count[d] = by_day_count.get(d, 0) + 1
            cat_gross[t.category] = cat_gross.get(t.category, 0.0) + amt
            cat_counts[t.category] = cat_counts.get(t.category, 0) + 1
            m = (t.clean_merchant or "Inconnu").strip()
            entry = by_merchant.get(m)
            if entry is None:
                by_merchant[m] = {"amount": amt, "count": 1, "cat_totals": {t.category: amt}}
            else:
                entry["amount"] = float(entry["amount"]) + amt
                entry["count"] = int(entry["count"]) + 1
                ct = entry["cat_totals"]
                assert isinstance(ct, dict)
                ct[t.category] = ct.get(t.category, 0.0) + amt
        else:
            cat_refunds[t.category] = cat_refunds.get(t.category, 0.0) + abs(amt)

    median_daily = (
        round_money(float(statistics.median(by_day_amount.values()))) if by_day_amount else 0.0
    )
    round_up = BudgetEngine.get_cycle_round_up_savings(db, cycle_start, effective_end)

    # Série journalière complète de cycle_start à effective_end
    daily_spending: List[CycleRecapDayItem] = []
    zero_spend_days = 0
    biggest_day_date: date | None = None
    biggest_day_spent = 0.0
    if effective_end >= cycle_start:
        cur_d = cycle_start
        while cur_d <= effective_end:
            day_amt = round_money(by_day_amount.get(cur_d, 0.0))
            day_cnt = by_day_count.get(cur_d, 0)
            if day_amt == 0.0:
                zero_spend_days += 1
            elif day_amt > biggest_day_spent:
                biggest_day_spent = day_amt
                biggest_day_date = cur_d
            daily_spending.append(
                CycleRecapDayItem(date=cur_d, amount=day_amt, transaction_count=day_cnt)
            )
            cur_d += timedelta(days=1)

    # Charges fixes actives
    active_bills = (
        db.query(models.FixedBill)
        .filter(models.FixedBill.is_active.is_(True))
        .order_by(models.FixedBill.amount.desc(), models.FixedBill.name.asc())
        .all()
    )
    fixed_bills_items = [
        CycleRecapFixedBillItem(
            id=b.id,
            name=b.name,
            category=b.category,
            category_label=CATEGORY_LABELS.get(b.category, b.category).capitalize(),
            amount=round_money(float(b.amount)),
        )
        for b in active_bills
    ]

    income = round_money(float(settings_row.monthly_income or 0.0))
    fixed = round_money(float(settings_row.fixed_bills or 0.0))
    target_sav_pct = float(settings_row.savings_target_percent or 0.0)
    target_sav_amount = round_money(income * (target_sav_pct / 100.0)) if income > 0 else 0.0
    initial_variable_pool = round_money(max(0.0, income - fixed - target_sav_amount))
    remaining_variable_pool = round_money(initial_variable_pool - net_spent)

    net_savings = round_money(income - fixed - net_spent)
    savings_rate = round((net_savings / income) * 100.0, 1) if income > 0 else 0.0
    average_daily_spent = round_money(net_spent / days_elapsed) if days_elapsed > 0 else 0.0
    projected_total_spent = (
        net_spent if is_complete else round_money(net_spent + average_daily_spent * days_remaining)
    )
    projected_net_savings = round_money(income - fixed - projected_total_spent)

    prev_spent = BudgetEngine.get_cycle_spent_liquid(db, prev_start, prev_end)
    prev_by_cat = _cycle_spent_by_category(db, prev_start, prev_end)
    vs_prev_pct = None
    if prev_spent > 0:
        vs_prev_pct = round(((net_spent - prev_spent) / prev_spent) * 100.0, 1)

    cat_ceilings = {
        row.category: round_money(float(row.monthly_limit))
        for row in db.query(models.CategoryBudget).all()
    }

    all_cats = set(cat_gross.keys()) | set(cat_refunds.keys()) | set(prev_by_cat.keys()) | set(cat_ceilings.keys())
    categories_breakdown: List[CycleRecapCategoryItem] = []
    for cat in all_cats:
        g_val = round_money(cat_gross.get(cat, 0.0))
        r_val = round_money(cat_refunds.get(cat, 0.0))
        net_cat = round_money(max(0.0, g_val - r_val))
        prev_cat = round_money(prev_by_cat.get(cat, 0.0))
        ceiling = cat_ceilings.get(cat)
        limit_pct = round((net_cat / ceiling) * 100.0, 1) if ceiling and ceiling > 0 else None
        cat_vs_prev = round(((net_cat - prev_cat) / prev_cat) * 100.0, 1) if prev_cat > 0 else None
        share_pct = round((g_val / gross_spent) * 100.0, 1) if gross_spent > 0 else 0.0
        categories_breakdown.append(
            CycleRecapCategoryItem(
                category=cat,
                category_label=CATEGORY_LABELS.get(cat, cat).capitalize(),
                amount=net_cat,
                gross_amount=g_val,
                refunded_amount=r_val,
                transaction_count=cat_counts.get(cat, 0),
                share_percent=share_pct,
                monthly_limit=ceiling,
                limit_progress_percent=limit_pct,
                previous_cycle_amount=prev_cat,
                vs_previous_percent=cat_vs_prev,
            )
        )
    categories_breakdown.sort(
        key=lambda c: (-c.amount, -c.gross_amount, -(c.monthly_limit or 0.0), c.category_label)
    )

    merchants_breakdown: List[CycleRecapMerchantItem] = []
    for merch_name, info in sorted(by_merchant.items(), key=lambda x: -float(x[1]["amount"]))[:12]:
        m_amt = round_money(float(info["amount"]))
        ct = info["cat_totals"]
        assert isinstance(ct, dict)
        primary_cat = max(ct.items(), key=lambda kv: kv[1])[0]
        merchants_breakdown.append(
            CycleRecapMerchantItem(
                merchant=merch_name,
                category=primary_cat,
                category_label=CATEGORY_LABELS.get(primary_cat, primary_cat).capitalize(),
                amount=m_amt,
                transaction_count=int(info["count"]),
                share_percent=round((m_amt / gross_spent) * 100.0, 1) if gross_spent > 0 else 0.0,
            )
        )

    # Score de régularité sur 100 : compare le respect de l'épargne cible et la maîtrise des pics
    score = 82
    if savings_rate >= target_sav_pct:
        score += 12
    else:
        score -= int(min(35, max(0.0, target_sav_pct - savings_rate) * 1.5))
    if vs_prev_pct is not None and vs_prev_pct < 0:
        score += 6
    regularity_score = max(15, min(100, score))

    top_merchants = [
        CycleRecapTopItem(label=m.merchant, amount=m.amount, share_percent=m.share_percent)
        for m in merchants_breakdown[:3]
    ]
    top_categories = [
        CycleRecapTopItem(label=c.category_label, amount=c.gross_amount, share_percent=c.share_percent)
        for c in sorted(categories_breakdown, key=lambda x: -x.gross_amount)[:3]
        if c.gross_amount > 0
    ]

    if len(expenses) == 0:
        highlight = "Aucune dépense budgétée enregistrée sur ce cycle."
    elif savings_rate >= target_sav_pct:
        highlight = (
            f"Objectif d'épargne tenu ({savings_rate} % du revenu mis à l'abri, soit {eur(net_savings)}) !"
        )
    else:
        highlight = (
            f"Épargne dégagée estimée à {eur(net_savings)} ({savings_rate} % du revenu) pour un objectif de {target_sav_pct:.0f} %."
        )

    sorted_txs = sorted(
        variable_txs, key=lambda t: (effective_budget_date(t), t.id), reverse=True
    )
    cycle_transactions = [TransactionRead.model_validate(t) for t in sorted_txs]

    return CycleRecapResponse(
        cycle_start=cycle_start,
        cycle_end=cycle_end,
        offset=offset,
        is_complete=is_complete,
        reference_date=effective_end,
        days_elapsed=days_elapsed,
        days_total=days_total,
        days_remaining=days_remaining,
        zero_spend_days=zero_spend_days,
        monthly_income=income,
        fixed_bills_total=fixed,
        fixed_bills_items=fixed_bills_items,
        recurring_transactions_total=recurring_transactions_total,
        target_savings_percent=target_sav_pct,
        target_savings_amount=target_sav_amount,
        initial_variable_pool=initial_variable_pool,
        gross_spent=gross_spent,
        remaining_variable_pool=remaining_variable_pool,
        average_daily_spent=average_daily_spent,
        projected_total_spent=projected_total_spent,
        projected_net_savings=projected_net_savings,
        biggest_day_date=biggest_day_date,
        biggest_day_spent=biggest_day_spent,
        total_spent=net_spent,
        transaction_count=len(expenses),
        median_daily_spend=median_daily,
        net_savings_achieved=net_savings,
        savings_rate_achieved=savings_rate,
        round_up_savings=round_up,
        refunds_received=refunds,
        previous_cycle_spent=prev_spent,
        vs_previous_percent=vs_prev_pct,
        regularity_score=regularity_score,
        top_merchants=top_merchants,
        top_categories=top_categories,
        categories_breakdown=categories_breakdown,
        merchants_breakdown=merchants_breakdown,
        daily_spending=daily_spending,
        transactions=cycle_transactions,
        highlight=highlight,
    )
