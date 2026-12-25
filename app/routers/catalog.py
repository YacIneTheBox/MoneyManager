"""Routeur de gestion des charges fixes, objectifs d'épargne (tirelires), règles commerçants et calendrier."""
from datetime import date, timedelta
import math
from typing import List, Optional
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import extract
from sqlalchemy.orm import Session

from app import models
from app.database import get_db
from app.schemas import (
    CalendarEventCreate,
    CalendarEventRead,
    CalendarEventUpdate,
    FixedBillCreate,
    FixedBillRead,
    FixedBillUpdate,
    MerchantRuleCreate,
    MerchantRuleRead,
    SavingsGoalCreate,
    SavingsGoalRead,
    SavingsGoalUpdate,
)
from app.services.calculator import round_money

router = APIRouter(tags=["catalog"])


@router.get("/fixed-bills", response_model=List[FixedBillRead])
def list_fixed_bills(db: Session = Depends(get_db)):
    return db.query(models.FixedBill).order_by(models.FixedBill.id.asc()).all()


@router.post("/fixed-bills", response_model=FixedBillRead)
def create_fixed_bill(payload: FixedBillCreate, db: Session = Depends(get_db)):
    import app.main as _main

    bill = models.FixedBill(
        name=payload.name.strip(),
        amount=round_money(abs(payload.amount)),
        category=payload.category,
        is_active=payload.is_active,
    )
    db.add(bill)
    db.commit()
    db.refresh(bill)
    _main._sync_fixed_bills_total(db)
    return bill


@router.patch("/fixed-bills/{bill_id}", response_model=FixedBillRead)
def update_fixed_bill(
    bill_id: int, payload: FixedBillUpdate, db: Session = Depends(get_db)
):
    import app.main as _main

    bill = db.query(models.FixedBill).filter(models.FixedBill.id == bill_id).first()
    if not bill:
        raise HTTPException(status_code=404, detail="Charge fixe introuvable")
    if payload.name is not None:
        bill.name = payload.name.strip()
    if payload.amount is not None:
        bill.amount = round_money(abs(payload.amount))
    if payload.category is not None:
        bill.category = payload.category
    if payload.is_active is not None:
        bill.is_active = payload.is_active
    db.commit()
    db.refresh(bill)
    _main._sync_fixed_bills_total(db)
    return bill


@router.delete("/fixed-bills/{bill_id}")
def delete_fixed_bill(bill_id: int, db: Session = Depends(get_db)):
    import app.main as _main

    bill = db.query(models.FixedBill).filter(models.FixedBill.id == bill_id).first()
    if not bill:
        raise HTTPException(status_code=404, detail="Charge fixe introuvable")
    db.delete(bill)
    db.commit()
    new_total = _main._sync_fixed_bills_total(db)
    if new_total is None:
        settings_row = _main._get_or_create_settings(db)
        settings_row.fixed_bills = 0.0
        db.commit()
        new_total = 0.0
    return {"status": "deleted", "id": bill_id, "fixed_bills_total": new_total}


def _compute_goal_read(
    goal: models.SavingsGoal, settings_row: models.BudgetSettings
) -> SavingsGoalRead:
    remaining = max(0.0, round_money(goal.target_amount - goal.current_saved))
    progress = (
        min(100.0, round((goal.current_saved / goal.target_amount) * 100.0, 1))
        if goal.target_amount > 0
        else 100.0
    )

    monthly_savings = settings_row.monthly_income * (settings_row.savings_target_percent / 100.0)
    daily_savings_rate = monthly_savings / 30.0

    if remaining <= 0:
        days_needed: Optional[int] = 0
        completion_date: Optional[date] = date.today()
    elif daily_savings_rate > 0:
        days_needed = int(math.ceil(remaining / daily_savings_rate))
        completion_date = date.today() + timedelta(days=days_needed)
    else:
        days_needed = None
        completion_date = None

    return SavingsGoalRead(
        id=goal.id,
        name=goal.name,
        target_amount=round_money(goal.target_amount),
        current_saved=round_money(goal.current_saved),
        remaining_needed=remaining,
        progress_percent=progress,
        days_to_reach=days_needed,
        estimated_completion_date=completion_date,
    )


@router.get("/savings-goals", response_model=List[SavingsGoalRead])
def list_savings_goals(db: Session = Depends(get_db)):
    import app.main as _main

    settings_row = _main._get_or_create_settings(db)
    goals = db.query(models.SavingsGoal).order_by(models.SavingsGoal.id.asc()).all()
    return [_compute_goal_read(g, settings_row) for g in goals]


@router.post("/savings-goals", response_model=SavingsGoalRead)
def create_savings_goal(payload: SavingsGoalCreate, db: Session = Depends(get_db)):
    import app.main as _main

    settings_row = _main._get_or_create_settings(db)
    goal = models.SavingsGoal(
        name=payload.name.strip(),
        target_amount=round_money(abs(payload.target_amount)),
        current_saved=round_money(abs(payload.current_saved)),
    )
    db.add(goal)
    db.commit()
    db.refresh(goal)
    return _compute_goal_read(goal, settings_row)


@router.patch("/savings-goals/{goal_id}", response_model=SavingsGoalRead)
def update_savings_goal(
    goal_id: int, payload: SavingsGoalUpdate, db: Session = Depends(get_db)
):
    import app.main as _main

    settings_row = _main._get_or_create_settings(db)
    goal = db.query(models.SavingsGoal).filter(models.SavingsGoal.id == goal_id).first()
    if not goal:
        raise HTTPException(status_code=404, detail="Objectif d'épargne introuvable")
    if payload.name is not None:
        goal.name = payload.name.strip()
    if payload.target_amount is not None:
        goal.target_amount = round_money(abs(payload.target_amount))
    if payload.current_saved is not None:
        goal.current_saved = round_money(abs(payload.current_saved))
    db.commit()
    db.refresh(goal)
    return _compute_goal_read(goal, settings_row)


@router.delete("/savings-goals/{goal_id}")
def delete_savings_goal(goal_id: int, db: Session = Depends(get_db)):
    goal = db.query(models.SavingsGoal).filter(models.SavingsGoal.id == goal_id).first()
    if not goal:
        raise HTTPException(status_code=404, detail="Objectif d'épargne introuvable")
    db.delete(goal)
    db.commit()
    return {"status": "deleted", "id": goal_id}


@router.get("/merchant-rules", response_model=List[MerchantRuleRead])
def list_merchant_rules(db: Session = Depends(get_db)):
    return db.query(models.MerchantRule).order_by(models.MerchantRule.merchant_key.asc()).all()


@router.post("/merchant-rules", response_model=MerchantRuleRead)
def upsert_merchant_rule(payload: MerchantRuleCreate, db: Session = Depends(get_db)):
    key = payload.merchant_key.strip().lower()
    rule = (
        db.query(models.MerchantRule)
        .filter(models.MerchantRule.merchant_key == key)
        .first()
    )
    if not rule:
        rule = models.MerchantRule(
            merchant_key=key,
            clean_merchant=payload.clean_merchant.strip(),
            category=payload.category,
            is_recurring=payload.is_recurring,
        )
        db.add(rule)
    else:
        rule.clean_merchant = payload.clean_merchant.strip()
        rule.category = payload.category
        rule.is_recurring = payload.is_recurring
    db.commit()
    db.refresh(rule)
    return rule


@router.delete("/merchant-rules/{rule_id}")
def delete_merchant_rule(rule_id: int, db: Session = Depends(get_db)):
    rule = (
        db.query(models.MerchantRule).filter(models.MerchantRule.id == rule_id).first()
    )
    if not rule:
        raise HTTPException(status_code=404, detail="Règle commerçant introuvable")
    db.delete(rule)
    db.commit()
    return {"status": "deleted", "id": rule_id}


@router.get("/calendar/events", response_model=List[CalendarEventRead])
def list_calendar_events(
    year: Optional[int] = Query(default=None),
    month: Optional[int] = Query(default=None, ge=1, le=12),
    db: Session = Depends(get_db),
):
    import app.main as _main

    _main.calendar_service.sync_ics_to_db(db)
    query = db.query(models.CalendarEvent)
    if year is not None:
        query = query.filter(extract("year", models.CalendarEvent.date) == year)
    if month is not None:
        query = query.filter(extract("month", models.CalendarEvent.date) == month)
    return query.order_by(models.CalendarEvent.date.asc(), models.CalendarEvent.id.asc()).all()


@router.post("/calendar/events", response_model=CalendarEventRead)
async def create_calendar_event(
    payload: CalendarEventCreate, db: Session = Depends(get_db)
):
    import app.main as _main

    _main.calendar_service.sync_ics_to_db(db)
    settings_row = _main._get_or_create_settings(db)
    title_clean = payload.title.strip()

    cost: float
    if payload.estimated_cost is not None:
        cost = round_money(abs(float(payload.estimated_cost)))
    else:
        cached = (
            db.query(models.EventCostCache)
            .filter(models.EventCostCache.event_title == title_clean)
            .first()
        )
        if cached:
            cost = cached.estimated_cost
        else:
            try:
                cost = await _main.llm_service.estimate_event_cost(
                    title_clean, model_override=settings_row.preferred_llm_model
                )
            except Exception:
                cost = 0.0

    cached_row = (
        db.query(models.EventCostCache)
        .filter(models.EventCostCache.event_title == title_clean)
        .first()
    )
    if not cached_row:
        db.add(models.EventCostCache(event_title=title_clean, estimated_cost=cost))
    else:
        cached_row.estimated_cost = cost

    ev = models.CalendarEvent(
        uid=f"mm-{uuid.uuid4().hex[:12]}@moneymanager.local",
        title=title_clean,
        date=payload.date,
        estimated_cost=cost,
    )
    db.add(ev)
    db.commit()
    db.refresh(ev)

    _main.calendar_service.export_db_to_ics(db)
    return ev


@router.patch("/calendar/events/{event_id}", response_model=CalendarEventRead)
def update_calendar_event(
    event_id: int, payload: CalendarEventUpdate, db: Session = Depends(get_db)
):
    import app.main as _main

    ev = (
        db.query(models.CalendarEvent)
        .filter(models.CalendarEvent.id == event_id)
        .first()
    )
    if not ev:
        raise HTTPException(status_code=404, detail="Événement introuvable")

    if payload.title is not None and payload.title.strip():
        ev.title = payload.title.strip()
    if payload.date is not None:
        ev.date = payload.date
    if payload.estimated_cost is not None:
        ev.estimated_cost = round_money(abs(float(payload.estimated_cost)))
        cached = (
            db.query(models.EventCostCache)
            .filter(models.EventCostCache.event_title == ev.title)
            .first()
        )
        if not cached:
            db.add(
                models.EventCostCache(
                    event_title=ev.title, estimated_cost=ev.estimated_cost
                )
            )
        else:
            cached.estimated_cost = ev.estimated_cost

    db.commit()
    db.refresh(ev)
    _main.calendar_service.export_db_to_ics(db)
    return ev


@router.delete("/calendar/events/{event_id}")
def delete_calendar_event(event_id: int, db: Session = Depends(get_db)):
    import app.main as _main

    ev = (
        db.query(models.CalendarEvent)
        .filter(models.CalendarEvent.id == event_id)
        .first()
    )
    if not ev:
        raise HTTPException(status_code=404, detail="Événement introuvable")
    db.delete(ev)
    db.commit()
    _main.calendar_service.export_db_to_ics(db)
    return {"status": "deleted", "id": event_id}
