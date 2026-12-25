"""
Routeur d'intelligence budgétaire :
- Détection automatique des abonnements et hausses de tarifs ;
- Alertes d'enveloppes et de dérive par catégorie sur le cycle en cours ;
- Synthèse des étiquettes (#tags) et des remboursements ;
- Actions par lot (bulk actions) sur les transactions.
"""
from datetime import timedelta
from typing import Dict, List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app import models
from app.database import get_db
from app.schemas import (
    BudgetInsightsResponse,
    CategoryPaceAlert,
    DetectedSubscription,
    PendingAdvanceItem,
    TagSpendSummary,
    TransactionBulkActionRequest,
    TransactionBulkActionResponse,
    extract_tags_from_text,
)
from app.services.assistant import CATEGORY_LABELS, eur
from app.services.calculator import (
    BudgetEngine,
    effective_budget_date,
    is_income_credit_tx,
    round_money,
)

router = APIRouter(tags=["insights"])


@router.get("/budget/insights", response_model=BudgetInsightsResponse)
def get_budget_insights(db: Session = Depends(get_db)):
    import app.main as _main

    today = _main.date.today()
    settings_row = _main._get_or_create_settings(db)
    cycle_start, cycle_end = BudgetEngine.get_payday_cycle_bounds(today, settings_row.payday_day)
    prev_start, prev_end = BudgetEngine.get_payday_cycle_bounds(
        cycle_start - timedelta(days=1), settings_row.payday_day
    )

    days_in_cycle = max(1, (cycle_end - cycle_start).days + 1)
    days_elapsed = max(1, (today - cycle_start).days + 1)

    all_txs = (
        db.query(models.Transaction)
        .order_by(models.Transaction.date.asc(), models.Transaction.id.asc())
        .all()
    )
    fixed_bill_names = {
        b.name.strip().lower()
        for b in db.query(models.FixedBill).filter(models.FixedBill.is_active.is_(True)).all()
    }

    budget_acc_ids = {
        a.id
        for a in db.query(models.Account).filter(models.Account.include_in_budget.is_(True)).all()
    }

    def _in_budget_accounts(tx: models.Transaction) -> bool:
        return tx.account_id is None or tx.account_id in budget_acc_ids

    # 1. Détection d'abonnements & charges récurrentes
    by_merchant: Dict[str, List[models.Transaction]] = {}
    for tx in all_txs:
        amt = float(tx.amount)
        if tx.exclude_from_budget or not _in_budget_accounts(tx):
            continue
        if amt <= 0 or is_income_credit_tx(tx.raw_text, tx.clean_merchant, amt):
            continue
        key = (tx.clean_merchant or "").strip().lower()
        if not key or key == "inconnu":
            continue
        by_merchant.setdefault(key, []).append(tx)

    detected_subs: List[DetectedSubscription] = []
    for key, txs in by_merchant.items():
        distinct_months = {(t.date.year, t.date.month) for t in txs}
        is_explicit_sub = any(t.is_recurring or t.category == "Subscriptions" for t in txs)
        amounts = [float(t.amount) for t in txs]
        avg_amt = sum(amounts) / len(amounts)
        max_dev = max(abs(a - avg_amt) for a in amounts) / avg_amt if avg_amt > 0 else 1.0
        is_monthly_pattern = len(distinct_months) >= 2 and max_dev <= 0.35

        if not (is_explicit_sub or is_monthly_pattern):
            continue

        last_tx = txs[-1]
        last_amt = round_money(float(last_tx.amount))
        prev_avg = sum(amounts[:-1]) / len(amounts[:-1]) if len(amounts) > 1 else last_amt
        increase_pct = None
        if len(amounts) > 1 and prev_avg > 0 and last_amt > prev_avg * 1.03:
            increase_pct = round(((last_amt - prev_avg) / prev_avg) * 100.0, 1)

        already_tracked = any(key in fb or fb in key for fb in fixed_bill_names)
        detected_subs.append(
            DetectedSubscription(
                merchant=last_tx.clean_merchant,
                category=last_tx.category,
                average_amount=round_money(avg_amt),
                last_amount=last_amt,
                occurrence_count=len(txs),
                already_in_fixed_bills=already_tracked,
                price_increase_percent=increase_pct,
            )
        )

    detected_subs.sort(key=lambda s: (s.already_in_fixed_bills, -s.last_amount))

    # 2. Alertes d'enveloppes par catégorie & remboursements du cycle
    cur_by_cat: Dict[str, float] = {}
    prev_by_cat: Dict[str, float] = {}
    refunds_cycle = 0.0
    tags_map: Dict[str, List[float]] = {}
    pending_advances: List[PendingAdvanceItem] = []

    cat_ceilings = {
        row.category: float(row.monthly_limit)
        for row in db.query(models.CategoryBudget).all()
    }

    for tx in all_txs:
        amt = float(tx.amount)
        tx_tags = extract_tags_from_text(tx.raw_text, tx.clean_merchant)

        # Les avances de frais (#avance) sont créées volontairement hors-budget : on garde leur suivi ici
        if "avance" in tx_tags and "avance_remboursee" not in tx_tags and amt > 0:
            pending_advances.append(
                PendingAdvanceItem(
                    id=tx.id,
                    date=tx.date,
                    clean_merchant=tx.clean_merchant,
                    amount=round_money(amt),
                )
            )

        if tx.exclude_from_budget or not _in_budget_accounts(tx):
            continue
        if is_income_credit_tx(tx.raw_text, tx.clean_merchant, amt):
            continue

        for tag in tx_tags:
            if amt > 0:
                tags_map.setdefault(tag, []).append(amt)

        eff_d = effective_budget_date(tx)
        if cycle_start <= eff_d <= cycle_end:
            if amt < 0:
                refunds_cycle += abs(amt)
            else:
                cur_by_cat[tx.category] = cur_by_cat.get(tx.category, 0.0) + amt
        elif prev_start <= eff_d <= prev_end and amt > 0:
            prev_by_cat[tx.category] = prev_by_cat.get(tx.category, 0.0) + amt

    all_tracked_cats = set(cur_by_cat.keys()) | set(cat_ceilings.keys())
    category_alerts: List[CategoryPaceAlert] = []
    pace_factor = min(3.0, float(days_in_cycle) / float(max(3, days_elapsed)))
    for cat in sorted(all_tracked_cats, key=lambda c: -cur_by_cat.get(c, 0.0)):
        cur_val = round_money(cur_by_cat.get(cat, 0.0))
        prev_val = round_money(prev_by_cat.get(cat, 0.0))
        proj_val = round_money(cur_val * pace_factor)
        label = CATEGORY_LABELS.get(cat, cat).capitalize()
        ceiling = cat_ceilings.get(cat)

        if ceiling and ceiling > 0:
            delta_pct = round(((cur_val - ceiling) / ceiling) * 100.0, 1)
            if cur_val > ceiling:
                status = "overrun"
                msg = f"{label} : plafond dépassé ({eur(cur_val)} / {eur(ceiling)}, +{delta_pct} %)."
            elif cur_val >= ceiling * 0.8:
                status = "warning"
                msg = f"{label} : {round((cur_val / ceiling) * 100)} % du plafond consommé ({eur(cur_val)} / {eur(ceiling)})."
            else:
                status = "ok"
                msg = f"{label} : {eur(cur_val)} / {eur(ceiling)} ({eur(ceiling - cur_val)} restants)."
        elif prev_val > 0:
            delta_pct = round(((cur_val - prev_val) / prev_val) * 100.0, 1)
            if cur_val > prev_val:
                status = "overrun"
                msg = f"{label} : {eur(cur_val)} dépensés (+{delta_pct} % vs cycle dernier à {eur(prev_val)})."
            elif proj_val > prev_val * 1.15 and cur_val >= 20.0:
                status = "warning"
                msg = f"{label} : rythme élevé ({eur(cur_val)} à ce stade, projection à {eur(proj_val)} contre {eur(prev_val)} au cycle dernier)."
            else:
                status = "ok"
                msg = f"{label} : {eur(cur_val)} maîtrisés ({eur(prev_val)} au cycle dernier)."
        else:
            delta_pct = 0.0
            status = "ok"
            msg = f"{label} : {eur(cur_val)} sur ce cycle."

        category_alerts.append(
            CategoryPaceAlert(
                category=cat,
                category_label=label,
                current_cycle_spent=cur_val,
                previous_cycle_spent=ceiling if ceiling else prev_val,
                projected_cycle_spent=proj_val,
                delta_percent=delta_pct,
                status=status,
                message=msg,
            )
        )

    tags_summary = [
        TagSpendSummary(tag=tag, total=round_money(sum(vals)), count=len(vals))
        for tag, vals in sorted(tags_map.items(), key=lambda x: -sum(x[1]))
    ]
    pending_advances.sort(key=lambda a: a.date, reverse=True)
    adv_total = round_money(sum(a.amount for a in pending_advances))

    return BudgetInsightsResponse(
        detected_subscriptions=detected_subs[:10],
        category_alerts=category_alerts,
        refunds_total_cycle=round_money(refunds_cycle),
        tags_summary=tags_summary,
        pending_advances=pending_advances,
        pending_advances_total=adv_total,
    )


@router.post("/transactions/bulk", response_model=TransactionBulkActionResponse)
def bulk_update_transactions(
    payload: TransactionBulkActionRequest, db: Session = Depends(get_db)
):
    """Exécute une opération groupée sur plusieurs transactions (suppression, catégorie, portée, tag)."""
    import app.main as _main

    settings_row = _main._get_or_create_settings(db)
    txs = (
        db.query(models.Transaction)
        .filter(models.Transaction.id.in_(payload.transaction_ids))
        .all()
    )
    if not txs:
        raise HTTPException(status_code=404, detail="Aucune transaction correspondante trouvée.")

    affected = 0
    if payload.action == "delete":
        for tx in txs:
            acc = _main._resolve_account(db, tx.account_id, for_write=False)
            _main._apply_balance_delta(db, acc, float(tx.amount))
            db.delete(tx)
            affected += 1
    elif payload.action == "set_category":
        if not payload.category:
            raise HTTPException(status_code=400, detail="Catégorie requise pour l'action set_category.")
        for tx in txs:
            tx.category = payload.category
            affected += 1
    elif payload.action == "set_budget_scope":
        if not payload.budget_scope:
            raise HTTPException(status_code=400, detail="Mode de portée requis pour set_budget_scope.")
        payday = settings_row.payday_day
        for tx in txs:
            tx.exclude_from_budget = payload.budget_scope == "excluded"
            if payload.budget_scope in ("previous_cycle", "next_cycle"):
                c_start, c_end = BudgetEngine.get_payday_cycle_bounds(tx.date, payday)
                tx.budget_date = (
                    c_start - timedelta(days=1)
                    if payload.budget_scope == "previous_cycle"
                    else c_end + timedelta(days=1)
                )
            else:
                tx.budget_date = None
            affected += 1
    elif payload.action == "add_tag":
        clean_tag = (payload.tag or "").strip().lstrip("#").lower()
        if not clean_tag or len(clean_tag) < 2:
            raise HTTPException(status_code=400, detail="Tag invalide (minimum 2 caractères).")
        for tx in txs:
            existing_tags = extract_tags_from_text(tx.raw_text, tx.clean_merchant)
            if clean_tag not in existing_tags:
                tx.raw_text = f"{tx.raw_text.strip()} #{clean_tag}"
                affected += 1

    db.commit()
    new_bal = _main._sync_budget_balance(db)
    db.commit()
    return TransactionBulkActionResponse(
        affected_count=affected,
        action=payload.action,
        new_bank_balance=new_bal,
    )
