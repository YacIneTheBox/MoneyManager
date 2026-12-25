"""
Routeur Budgets Hebdomadaires, Menus de la Semaine & Liste de Courses.
Gère :
- Les plafonds hebdomadaires (semaines ISO lundi -> dimanche) pour ALL, FOOD ou une catégorie ;
- Le calcul en direct du dépensé, du reste, de la dotation journalière restante et des équivalents mensuels ;
- La grille de menus (Lundi..Dimanche x Matin/Midi/Soir) avec copie semaine précédente et modèle Excel ;
- La liste de courses générée depuis les ingrédients des repas et la validation en dépense réelle.
"""
from datetime import date, timedelta
import re
from typing import Dict, List, Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app import models
from app.database import get_db
from app.schemas import (
    MealCopyPreviousRequest,
    MealPlanEntryRead,
    MealPlanUpsert,
    MealWeekActionRequest,
    TransactionRead,
    WeeklyBudgetCreate,
    WeeklyBudgetRead,
    WeeklyBudgetUpdate,
    WeeklyDayBreakdownItem,
    WeeklyFoodKPI,
    WeeklyOverviewResponse,
    WeeklyShoppingCheckoutRequest,
    WeeklyShoppingCheckoutResponse,
    WeeklyShoppingFromMealsResponse,
    WeeklyShoppingItemCreate,
    WeeklyShoppingItemRead,
    WeeklyShoppingItemUpdate,
)
from app.services.assistant import CATEGORY_LABELS
from app.services.calculator import (
    budget_date_expr,
    budget_scope_filter,
    effective_budget_date,
    is_income_credit_tx,
    round_money,
)

router = APIRouter(prefix="/weekly", tags=["weekly"])

DAY_LABELS_FR = ("Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche")
SLOT_ORDER = {"morning": 0, "noon": 1, "evening": 2}

WEEKLY_SCOPE_LABELS: Dict[str, str] = {
    "ALL": "Toutes dépenses variables",
    "FOOD": "Nourriture (Courses + Repas)",
    **{k: v.capitalize() for k, v in CATEGORY_LABELS.items()},
}

EXCEL_STARTER_MEALS = (
    (0, "morning", "Thé & Biscuits", "home", 0.50, "thé, biscuits"),
    (0, "noon", "CROUS 1€", "crous", 1.00, None),
    (0, "evening", "Riz poulet", "home", 2.20, "riz, poulet"),
    (1, "evening", "Pâtes pesto", "home", 1.50, "pâtes, pesto"),
    (2, "evening", "Pommes de terre", "home", 1.30, "pommes de terre"),
)


def _today() -> date:
    import app.main as _main

    return _main.date.today()


def normalize_week_start(target: Optional[date] = None) -> date:
    """Ramène n'importe quelle date au lundi de sa semaine ISO."""
    d = target if target is not None else _today()
    return d - timedelta(days=d.weekday())


def _week_bounds(target: Optional[date] = None) -> Tuple[date, date, bool, int]:
    today = _today()
    monday = normalize_week_start(target)
    sunday = monday + timedelta(days=6)
    current_monday = today - timedelta(days=today.weekday())
    is_current = monday == current_monday
    if is_current:
        days_remaining = (sunday - today).days + 1
    elif monday > current_monday:
        days_remaining = 7
    else:
        days_remaining = 0
    return monday, sunday, is_current, days_remaining


def _query_week_transactions(
    db: Session, start: date, end: date
) -> Tuple[Dict[str, float], float, Dict[date, float], Dict[date, float]]:
    """
    Agrège les dépenses variables nettes sur [start, end] (hors récurrentes,
    hors budget, comptes non budgétaires et crédits de salaire/revenus).
    Les remboursements réduisent le total de la catégorie et du jour (plancher à 0).
    """
    rows = (
        db.query(models.Transaction)
        .filter(
            budget_date_expr() >= start,
            budget_date_expr() <= end,
            models.Transaction.is_recurring.is_(False),
            models.Transaction.amount.isnot(None),
            budget_scope_filter(),
        )
        .all()
    )
    by_cat_raw: Dict[str, float] = {}
    by_day_total: Dict[date, float] = {}
    by_day_food: Dict[date, float] = {}
    total_raw = 0.0

    for tx in rows:
        val = float(tx.amount)
        if is_income_credit_tx(tx.raw_text, tx.clean_merchant, val):
            continue
        by_cat_raw[tx.category] = by_cat_raw.get(tx.category, 0.0) + val
        total_raw += val
        eff_day = effective_budget_date(tx)
        by_day_total[eff_day] = by_day_total.get(eff_day, 0.0) + val
        if tx.category in ("Groceries", "Dining"):
            by_day_food[eff_day] = by_day_food.get(eff_day, 0.0) + val

    by_cat = {cat: round_money(max(0.0, amt)) for cat, amt in by_cat_raw.items()}
    total_var = round_money(max(0.0, total_raw))
    day_total_clean = {d: round_money(max(0.0, amt)) for d, amt in by_day_total.items()}
    day_food_clean = {d: round_money(max(0.0, amt)) for d, amt in by_day_food.items()}
    return by_cat, total_var, day_total_clean, day_food_clean


def _spent_for_scope(scope: str, by_cat: Dict[str, float], total_var: float) -> float:
    if scope == "ALL":
        return total_var
    if scope == "FOOD":
        return round_money(max(0.0, by_cat.get("Groceries", 0.0) + by_cat.get("Dining", 0.0)))
    return round_money(max(0.0, by_cat.get(scope, 0.0)))


def _compute_weekly_budget_read(
    row: models.WeeklyBudget,
    by_cat: Dict[str, float],
    total_var: float,
    prev_by_cat: Dict[str, float],
    prev_total_var: float,
    days_remaining_in_week: int,
) -> WeeklyBudgetRead:
    limit_val = round_money(float(row.weekly_limit))
    spent = _spent_for_scope(row.category, by_cat, total_var)
    prev_spent = _spent_for_scope(row.category, prev_by_cat, prev_total_var)
    vs_prev = (
        round(((spent - prev_spent) / prev_spent) * 100.0, 1)
        if prev_spent > 0
        else None
    )
    remaining = round_money(max(0.0, limit_val - spent))
    daily_target = round_money(limit_val / 7.0)
    daily_allowance = (
        round_money(remaining / days_remaining_in_week)
        if days_remaining_in_week > 0
        else 0.0
    )
    pct = round((spent / limit_val) * 100.0, 1) if limit_val > 0 else 0.0
    status = "overrun" if spent > limit_val else ("warning" if pct >= 80.0 else "ok")

    return WeeklyBudgetRead(
        id=row.id,
        name=row.name,
        category=row.category,
        category_label=WEEKLY_SCOPE_LABELS.get(row.category, row.category),
        weekly_limit=limit_val,
        is_active=bool(row.is_active),
        spent_this_week=spent,
        previous_week_spent=prev_spent,
        vs_previous_percent=vs_prev,
        remaining=remaining,
        daily_target=daily_target,
        daily_allowance_remaining=daily_allowance,
        equivalent_monthly_4w=round_money(limit_val * 4.0),
        equivalent_monthly_real=round_money(limit_val * (52.0 / 12.0)),
        progress_percent=pct,
        status=status,
    )


def _resolve_food_weekly_limit(budgets: List[models.WeeklyBudget]) -> Optional[float]:
    active = [b for b in budgets if b.is_active]
    food_budgets = [b for b in active if b.category == "FOOD"]
    if food_budgets:
        return round_money(sum(float(b.weekly_limit) for b in food_budgets))
    cat_food = [b for b in active if b.category in ("Groceries", "Dining")]
    if cat_food:
        return round_money(sum(float(b.weekly_limit) for b in cat_food))
    return None


def _build_budget_reads(
    db: Session, target: Optional[date] = None
) -> List[WeeklyBudgetRead]:
    monday, sunday, _, days_remaining = _week_bounds(target)
    prev_monday = monday - timedelta(days=7)
    prev_sunday = monday - timedelta(days=1)

    by_cat, total_var, _, _ = _query_week_transactions(db, monday, sunday)
    prev_by_cat, prev_total_var, _, _ = _query_week_transactions(db, prev_monday, prev_sunday)

    rows = (
        db.query(models.WeeklyBudget)
        .order_by(models.WeeklyBudget.is_active.desc(), models.WeeklyBudget.id.asc())
        .all()
    )
    return [
        _compute_weekly_budget_read(
            r, by_cat, total_var, prev_by_cat, prev_total_var, days_remaining
        )
        for r in rows
    ]


def _list_week_meals(db: Session, monday: date) -> List[models.MealPlanEntry]:
    meals = (
        db.query(models.MealPlanEntry)
        .filter(models.MealPlanEntry.week_start == monday)
        .all()
    )
    return sorted(meals, key=lambda m: (m.day_of_week, SLOT_ORDER.get(m.slot, 9)))


def _list_week_shopping(db: Session, monday: date) -> List[models.WeeklyShoppingItem]:
    return (
        db.query(models.WeeklyShoppingItem)
        .filter(models.WeeklyShoppingItem.week_start == monday)
        .order_by(models.WeeklyShoppingItem.is_checked.asc(), models.WeeklyShoppingItem.id.asc())
        .all()
    )


def _build_food_kpi(
    food_limit: Optional[float],
    actual_food_spent: float,
    meals: List[models.MealPlanEntry],
    shopping_items: List[models.WeeklyShoppingItem],
) -> WeeklyFoodKPI:
    total_slots = 21
    covered_slots = len(meals)
    unplanned_slots = max(0, total_slots - covered_slots)

    home_meals = [m for m in meals if m.meal_type == "home"]
    crous_meals = [m for m in meals if m.meal_type == "crous"]
    out_meals = [m for m in meals if m.meal_type == "out"]
    skip_meals = [m for m in meals if m.meal_type == "skip"]
    planned_meals_count = len(home_meals) + len(crous_meals) + len(out_meals)
    prepared_meals_count = sum(1 for m in meals if m.is_prepared)

    planned_home_cost = round_money(sum(float(m.estimated_cost or 0.0) for m in home_meals))
    planned_out_crous_cost = round_money(
        sum(float(m.estimated_cost or 0.0) for m in crous_meals + out_meals)
    )
    planned_total_cost = round_money(planned_home_cost + planned_out_crous_cost)

    shopping_total = round_money(
        sum(float(i.estimated_price or 0.0) for i in shopping_items)
    )
    shopping_checked_total = round_money(
        sum(float(i.estimated_price or 0.0) for i in shopping_items if i.is_checked)
    )
    shopping_checked_count = sum(1 for i in shopping_items if i.is_checked)

    # Évite le double comptage : les courses paient les repas maison.
    projected_food_cost = round_money(
        max(planned_home_cost, shopping_total) + planned_out_crous_cost
    )
    avg_planned = (
        round_money(planned_total_cost / planned_meals_count)
        if planned_meals_count > 0
        else 0.0
    )

    rem_actual = (
        round_money(food_limit - actual_food_spent) if food_limit is not None else None
    )
    rem_projected = (
        round_money(food_limit - projected_food_cost) if food_limit is not None else None
    )
    max_per_unplanned = (
        round_money(max(0.0, food_limit - projected_food_cost) / unplanned_slots)
        if food_limit is not None and unplanned_slots > 0
        else None
    )

    return WeeklyFoodKPI(
        food_weekly_limit=food_limit,
        actual_food_spent=actual_food_spent,
        planned_meals_count=planned_meals_count,
        covered_slots_count=covered_slots,
        total_slots=total_slots,
        unplanned_slots_count=unplanned_slots,
        prepared_meals_count=prepared_meals_count,
        crous_meals_count=len(crous_meals),
        home_meals_count=len(home_meals),
        out_meals_count=len(out_meals),
        skip_meals_count=len(skip_meals),
        planned_home_meals_cost=planned_home_cost,
        planned_out_and_crous_cost=planned_out_crous_cost,
        planned_meals_total_cost=planned_total_cost,
        shopping_list_total=shopping_total,
        shopping_checked_total=shopping_checked_total,
        shopping_items_count=len(shopping_items),
        shopping_checked_count=shopping_checked_count,
        projected_week_food_cost=projected_food_cost,
        average_planned_meal_cost=avg_planned,
        remaining_vs_actual=rem_actual,
        remaining_vs_projected=rem_projected,
        max_cost_per_unplanned_meal=max_per_unplanned,
    )


# ============================================================================
# 1. VUE D'ENSEMBLE & BUDGETS HEBDOMADAIRES
# ============================================================================

@router.get("/overview", response_model=WeeklyOverviewResponse)
def get_weekly_overview(
    week_start: Optional[date] = Query(default=None),
    db: Session = Depends(get_db),
):
    monday, sunday, is_current, days_remaining = _week_bounds(week_start)
    prev_monday = monday - timedelta(days=7)
    prev_sunday = monday - timedelta(days=1)

    by_cat, total_var, by_day_total, by_day_food = _query_week_transactions(db, monday, sunday)
    prev_by_cat, prev_total_var, _, _ = _query_week_transactions(db, prev_monday, prev_sunday)

    budget_rows = (
        db.query(models.WeeklyBudget)
        .order_by(models.WeeklyBudget.is_active.desc(), models.WeeklyBudget.id.asc())
        .all()
    )
    budget_reads = [
        _compute_weekly_budget_read(
            r, by_cat, total_var, prev_by_cat, prev_total_var, days_remaining
        )
        for r in budget_rows
    ]

    meals = _list_week_meals(db, monday)
    shopping_items = _list_week_shopping(db, monday)

    planned_by_day_cost: Dict[int, float] = {}
    planned_by_day_count: Dict[int, int] = {}
    for m in meals:
        if m.meal_type != "skip":
            planned_by_day_cost[m.day_of_week] = planned_by_day_cost.get(m.day_of_week, 0.0) + float(
                m.estimated_cost or 0.0
            )
            planned_by_day_count[m.day_of_week] = planned_by_day_count.get(m.day_of_week, 0) + 1

    daily_breakdown = [
        WeeklyDayBreakdownItem(
            date=monday + timedelta(days=i),
            day_of_week=i,
            day_label=DAY_LABELS_FR[i],
            total_spent=by_day_total.get(monday + timedelta(days=i), 0.0),
            food_spent=by_day_food.get(monday + timedelta(days=i), 0.0),
            planned_meals_cost=round_money(planned_by_day_cost.get(i, 0.0)),
            planned_meals_count=planned_by_day_count.get(i, 0),
        )
        for i in range(7)
    ]

    food_limit = _resolve_food_weekly_limit(budget_rows)
    actual_food_spent = _spent_for_scope("FOOD", by_cat, total_var)
    food_kpi = _build_food_kpi(food_limit, actual_food_spent, meals, shopping_items)

    return WeeklyOverviewResponse(
        week_start=monday,
        week_end=sunday,
        is_current_week=is_current,
        days_remaining_in_week=days_remaining,
        weekly_budgets=budget_reads,
        daily_breakdown=daily_breakdown,
        meals=[MealPlanEntryRead.model_validate(m) for m in meals],
        shopping_items=[WeeklyShoppingItemRead.model_validate(i) for i in shopping_items],
        food_kpi=food_kpi,
    )


@router.get("/budgets", response_model=List[WeeklyBudgetRead])
def list_weekly_budgets(
    week_start: Optional[date] = Query(default=None),
    db: Session = Depends(get_db),
):
    return _build_budget_reads(db, week_start)


@router.post("/budgets", response_model=WeeklyBudgetRead)
def create_weekly_budget(
    payload: WeeklyBudgetCreate,
    db: Session = Depends(get_db),
):
    row = models.WeeklyBudget(
        name=payload.name.strip(),
        category=payload.category,
        weekly_limit=round_money(payload.weekly_limit),
        is_active=bool(payload.is_active),
    )
    db.add(row)
    db.commit()
    db.refresh(row)

    monday, sunday, _, days_remaining = _week_bounds(None)
    by_cat, total_var, _, _ = _query_week_transactions(db, monday, sunday)
    prev_by_cat, prev_total_var, _, _ = _query_week_transactions(
        db, monday - timedelta(days=7), monday - timedelta(days=1)
    )
    return _compute_weekly_budget_read(
        row, by_cat, total_var, prev_by_cat, prev_total_var, days_remaining
    )


@router.patch("/budgets/{budget_id}", response_model=WeeklyBudgetRead)
def update_weekly_budget(
    budget_id: int,
    payload: WeeklyBudgetUpdate,
    db: Session = Depends(get_db),
):
    row = db.query(models.WeeklyBudget).filter(models.WeeklyBudget.id == budget_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Budget hebdomadaire introuvable.")

    if payload.name is not None:
        row.name = payload.name.strip()
    if payload.category is not None:
        row.category = payload.category
    if payload.weekly_limit is not None:
        row.weekly_limit = round_money(payload.weekly_limit)
    if payload.is_active is not None:
        row.is_active = bool(payload.is_active)

    db.commit()
    db.refresh(row)

    monday, sunday, _, days_remaining = _week_bounds(None)
    by_cat, total_var, _, _ = _query_week_transactions(db, monday, sunday)
    prev_by_cat, prev_total_var, _, _ = _query_week_transactions(
        db, monday - timedelta(days=7), monday - timedelta(days=1)
    )
    return _compute_weekly_budget_read(
        row, by_cat, total_var, prev_by_cat, prev_total_var, days_remaining
    )


@router.delete("/budgets/{budget_id}")
def delete_weekly_budget(budget_id: int, db: Session = Depends(get_db)):
    row = db.query(models.WeeklyBudget).filter(models.WeeklyBudget.id == budget_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Budget hebdomadaire introuvable.")
    db.delete(row)
    db.commit()
    return {"status": "deleted", "id": budget_id}


# ============================================================================
# 2. GRILLE DES MENUS DE LA SEMAINE
# ============================================================================

@router.put("/meals", response_model=MealPlanEntryRead)
def upsert_weekly_meal(payload: MealPlanUpsert, db: Session = Depends(get_db)):
    monday = normalize_week_start(payload.week_start)
    clean_ingredients = (payload.ingredients or "").strip() or None

    row = (
        db.query(models.MealPlanEntry)
        .filter(
            models.MealPlanEntry.week_start == monday,
            models.MealPlanEntry.day_of_week == payload.day_of_week,
            models.MealPlanEntry.slot == payload.slot,
        )
        .first()
    )
    if row is None:
        row = models.MealPlanEntry(
            week_start=monday,
            day_of_week=payload.day_of_week,
            slot=payload.slot,
            meal_name=payload.meal_name.strip(),
            meal_type=payload.meal_type,
            estimated_cost=round_money(payload.estimated_cost),
            ingredients=clean_ingredients,
            is_prepared=bool(payload.is_prepared),
        )
        db.add(row)
    else:
        row.meal_name = payload.meal_name.strip()
        row.meal_type = payload.meal_type
        row.estimated_cost = round_money(payload.estimated_cost)
        row.ingredients = clean_ingredients
        row.is_prepared = bool(payload.is_prepared)

    db.commit()
    db.refresh(row)
    return MealPlanEntryRead.model_validate(row)


@router.delete("/meals/{meal_id}")
def delete_weekly_meal(meal_id: int, db: Session = Depends(get_db)):
    row = db.query(models.MealPlanEntry).filter(models.MealPlanEntry.id == meal_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Repas introuvable.")
    db.delete(row)
    db.commit()
    return {"status": "deleted", "id": meal_id}


@router.post("/meals/copy-previous")
def copy_previous_week_meals(
    payload: MealCopyPreviousRequest,
    db: Session = Depends(get_db),
):
    monday = normalize_week_start(payload.week_start)
    prev_monday = monday - timedelta(days=7)

    prev_meals = (
        db.query(models.MealPlanEntry)
        .filter(models.MealPlanEntry.week_start == prev_monday)
        .all()
    )
    existing_map = {
        (m.day_of_week, m.slot): m
        for m in db.query(models.MealPlanEntry)
        .filter(models.MealPlanEntry.week_start == monday)
        .all()
    }

    copied_count = 0
    for src in prev_meals:
        key = (src.day_of_week, src.slot)
        target = existing_map.get(key)
        if target is None:
            db.add(
                models.MealPlanEntry(
                    week_start=monday,
                    day_of_week=src.day_of_week,
                    slot=src.slot,
                    meal_name=src.meal_name,
                    meal_type=src.meal_type,
                    estimated_cost=round_money(float(src.estimated_cost or 0.0)),
                    ingredients=src.ingredients,
                    is_prepared=False,
                )
            )
            copied_count += 1
        elif payload.overwrite:
            target.meal_name = src.meal_name
            target.meal_type = src.meal_type
            target.estimated_cost = round_money(float(src.estimated_cost or 0.0))
            target.ingredients = src.ingredients
            target.is_prepared = False
            copied_count += 1

    db.commit()
    return {"copied_count": copied_count, "week_start": monday.isoformat()}


@router.post("/meals/seed-excel-template")
def seed_excel_template(
    payload: MealWeekActionRequest,
    db: Session = Depends(get_db),
):
    monday = normalize_week_start(payload.week_start)
    existing_keys = {
        (m.day_of_week, m.slot)
        for m in db.query(models.MealPlanEntry)
        .filter(models.MealPlanEntry.week_start == monday)
        .all()
    }

    seeded_meals = 0
    for day_idx, slot, meal_name, meal_type, est_cost, ingredients in EXCEL_STARTER_MEALS:
        if (day_idx, slot) in existing_keys:
            continue
        db.add(
            models.MealPlanEntry(
                week_start=monday,
                day_of_week=day_idx,
                slot=slot,
                meal_name=meal_name,
                meal_type=meal_type,
                estimated_cost=est_cost,
                ingredients=ingredients,
                is_prepared=False,
            )
        )
        seeded_meals += 1

    seeded_budget = False
    existing_food_budget = (
        db.query(models.WeeklyBudget)
        .filter(models.WeeklyBudget.category.in_(("FOOD", "Groceries")))
        .first()
    )
    if existing_food_budget is None:
        db.add(
            models.WeeklyBudget(
                name="Courses & Nourriture (200€ - charges)",
                category="FOOD",
                weekly_limit=35.90,
                is_active=True,
            )
        )
        seeded_budget = True

    db.commit()
    return {
        "seeded_meals": seeded_meals,
        "seeded_budget": seeded_budget,
        "week_start": monday.isoformat(),
    }


# ============================================================================
# 3. LISTE DE COURSES HEBDOMADAIRE & PASSAGE EN CAISSE
# ============================================================================

@router.post("/shopping", response_model=WeeklyShoppingItemRead)
def create_shopping_item(
    payload: WeeklyShoppingItemCreate,
    db: Session = Depends(get_db),
):
    monday = normalize_week_start(payload.week_start)
    item = models.WeeklyShoppingItem(
        week_start=monday,
        name=payload.name.strip(),
        quantity=(payload.quantity or "").strip() or None,
        estimated_price=round_money(payload.estimated_price),
        is_checked=bool(payload.is_checked),
        source_meal=(payload.source_meal or "").strip() or None,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return WeeklyShoppingItemRead.model_validate(item)


@router.patch("/shopping/{item_id}", response_model=WeeklyShoppingItemRead)
def update_shopping_item(
    item_id: int,
    payload: WeeklyShoppingItemUpdate,
    db: Session = Depends(get_db),
):
    item = (
        db.query(models.WeeklyShoppingItem)
        .filter(models.WeeklyShoppingItem.id == item_id)
        .first()
    )
    if not item:
        raise HTTPException(status_code=404, detail="Article introuvable.")

    if payload.name is not None:
        item.name = payload.name.strip()
    if payload.quantity is not None:
        item.quantity = payload.quantity.strip() or None
    if payload.estimated_price is not None:
        item.estimated_price = round_money(payload.estimated_price)
    if payload.is_checked is not None:
        item.is_checked = bool(payload.is_checked)

    db.commit()
    db.refresh(item)
    return WeeklyShoppingItemRead.model_validate(item)


@router.delete("/shopping/{item_id}")
def delete_shopping_item(item_id: int, db: Session = Depends(get_db)):
    item = (
        db.query(models.WeeklyShoppingItem)
        .filter(models.WeeklyShoppingItem.id == item_id)
        .first()
    )
    if not item:
        raise HTTPException(status_code=404, detail="Article introuvable.")
    db.delete(item)
    db.commit()
    return {"status": "deleted", "id": item_id}


@router.post("/shopping/from-meals", response_model=WeeklyShoppingFromMealsResponse)
def generate_shopping_from_meals(
    payload: MealWeekActionRequest,
    db: Session = Depends(get_db),
):
    monday = normalize_week_start(payload.week_start)
    meals = _list_week_meals(db, monday)
    existing_items = _list_week_shopping(db, monday)
    seen_names = {i.name.strip().lower() for i in existing_items}

    added_count = 0
    for meal in meals:
        raw_ing = (meal.ingredients or "").strip()
        if not raw_ing:
            continue
        parts = [p.strip() for p in re.split(r"[,;]+", raw_ing) if p.strip()]
        for part in parts:
            key = part.lower()
            if key in seen_names:
                continue
            seen_names.add(key)
            db.add(
                models.WeeklyShoppingItem(
                    week_start=monday,
                    name=part,
                    quantity=None,
                    estimated_price=0.0,
                    is_checked=False,
                    source_meal=meal.meal_name,
                )
            )
            added_count += 1

    db.commit()
    updated_items = _list_week_shopping(db, monday)
    return WeeklyShoppingFromMealsResponse(
        added_count=added_count,
        items=[WeeklyShoppingItemRead.model_validate(i) for i in updated_items],
    )


@router.post("/shopping/checkout", response_model=WeeklyShoppingCheckoutResponse)
def checkout_weekly_shopping(
    payload: WeeklyShoppingCheckoutRequest,
    db: Session = Depends(get_db),
):
    import app.main as _main

    monday = normalize_week_start(payload.week_start)
    all_items = _list_week_shopping(db, monday)
    target_items = [i for i in all_items if i.is_checked] if payload.only_checked else all_items

    if payload.amount is not None:
        final_amount = round_money(payload.amount)
    else:
        final_amount = round_money(sum(float(i.estimated_price or 0.0) for i in target_items))

    if final_amount <= 0:
        raise HTTPException(
            status_code=400,
            detail="Montant du panier nul : renseignez un montant ou le prix des articles.",
        )

    merchant = payload.merchant.strip() or "Courses semaine"
    target_account = _main._resolve_account(db, payload.account_id)
    tx_date = payload.tx_date or _today()

    db_tx = models.Transaction(
        date=tx_date,
        raw_text=f"{merchant} #courses-semaine",
        clean_merchant=merchant,
        amount=final_amount,
        category="Groceries",
        is_recurring=False,
        account_id=target_account.id,
    )
    db.add(db_tx)

    for item in target_items:
        item.is_checked = True

    new_balance = _main._apply_balance_delta(db, target_account, -final_amount)
    db.commit()
    db.refresh(db_tx)

    return WeeklyShoppingCheckoutResponse(
        transaction=TransactionRead.model_validate(db_tx),
        checked_items_count=len(target_items),
        new_bank_balance=new_balance,
    )
