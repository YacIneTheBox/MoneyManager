import calendar
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
import math
import re
import statistics
import unicodedata
from typing import Dict, List, Optional, Tuple, Union
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session
from app.models import Account, SavingsGoal, Transaction


def round_money(value: Union[float, int, str, Decimal]) -> float:
    """
    Arrondi monétaire déterministe au centime (ROUND_HALF_UP via Decimal) pour éviter
    les erreurs d'arrondi virgule flottante IEEE 754 (ex: 0.1 + 0.2 -> 0.30).
    """
    d = Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return float(d)
from app.schemas import (
    BalancePredictionRequest,
    BalancePredictionResponse,
    BudgetCalculationRequest,
    BudgetCalculationResponse,
    GoalDelayImpact,
    PurchaseCheckResponse,
    SavingsTierComparison,
    StressTestRequest,
    StressTestResponse,
    StressTimelinePoint,
)


def _clamped_date(year: int, month: int, day: int) -> date:
    max_d = calendar.monthrange(year, month)[1]
    return date(year, month, max(1, min(day, max_d)))


def _add_months(year: int, month: int, delta: int) -> Tuple[int, int]:
    total = (year * 12 + (month - 1)) + delta
    return total // 12, (total % 12) + 1


def budget_account_filter():
    """
    Restreint les dépenses aux comptes inclus dans le budget (comptes courants, espèces).
    Les opérations sans compte (anciennes données) sont rattachées au compte principal.
    """
    budget_ids = select(Account.id).where(Account.include_in_budget.is_(True))
    return or_(Transaction.account_id.is_(None), Transaction.account_id.in_(budget_ids))


def budget_scope_filter():
    """
    Opérations comptées dans le suivi budgétaire du cycle (comptes budget et non marquées hors budget).
    """
    return and_(
        budget_account_filter(),
        # Opérations marquées « hors budget » : conservées mais exclues des enveloppes et stats de dépenses
        Transaction.exclude_from_budget.is_(False),
    )


def budget_date_expr():
    """Date qui détermine le cycle d'une opération : sa date budgétaire si elle a été
    rattachée à un autre cycle, sinon sa date réelle."""
    return func.coalesce(Transaction.budget_date, Transaction.date)


def effective_budget_date(tx: Transaction) -> date:
    return tx.budget_date or tx.date


_INCOME_CREDIT_RE = re.compile(
    r"\b(salaire|paie|paye|revenu|bourse|caf|apl|france\s*travail|pole\s*emploi|allocation|indemnite)\b"
)
_REFUND_HINT_RE = re.compile(r"\b(remboursement|avoir|retour|retrocession)\b")


def is_income_credit_tx(raw_text: Optional[str], clean_merchant: Optional[str], amount: float) -> bool:
    """Identifie un crédit entrant de type revenu/salaire (distinct d'un remboursement d'achat)."""
    if amount >= 0:
        return False
    combined = f"{clean_merchant or ''} {raw_text or ''}".strip().lower()
    if not combined:
        return False
    ascii_text = "".join(
        c for c in unicodedata.normalize("NFKD", combined) if not unicodedata.combining(c)
    )
    if _REFUND_HINT_RE.search(ascii_text):
        return False
    return bool(_INCOME_CREDIT_RE.search(ascii_text))


class BudgetEngine:
    @staticmethod
    def get_payday_cycle_bounds(ref_date: date, payday_day: int = 1) -> Tuple[date, date]:
        """
        Calcule les dates exactes (cycle_start, cycle_end) du cycle budgétaire en cours
        en fonction du jour de réception du salaire (payday_day, de 1 à 31).
        """
        payday_this_month = _clamped_date(ref_date.year, ref_date.month, payday_day)
        if ref_date >= payday_this_month:
            cycle_start = payday_this_month
            ny, nm = _add_months(ref_date.year, ref_date.month, 1)
            next_payday = _clamped_date(ny, nm, payday_day)
            cycle_end = next_payday - timedelta(days=1)
        else:
            py, pm = _add_months(ref_date.year, ref_date.month, -1)
            cycle_start = _clamped_date(py, pm, payday_day)
            cycle_end = payday_this_month - timedelta(days=1)
        return cycle_start, cycle_end

    @staticmethod
    def count_paydays_between(start_date: date, end_date: date, payday_day: int = 1) -> int:
        if end_date <= start_date:
            return 0
        count = 0
        y, m = start_date.year, start_date.month
        while (y, m) <= (end_date.year, end_date.month):
            p_date = _clamped_date(y, m, payday_day)
            if start_date < p_date <= end_date:
                count += 1
            y, m = _add_months(y, m, 1)
        return count

    @staticmethod
    def get_cycle_spent_liquid(db: Session, cycle_start: date, cycle_end: date) -> float:
        rows = (
            db.query(Transaction.amount, Transaction.raw_text, Transaction.clean_merchant)
            .filter(
                budget_date_expr() >= cycle_start,
                budget_date_expr() <= cycle_end,
                Transaction.is_recurring.is_(False),
                Transaction.amount.isnot(None),
                budget_scope_filter(),
            )
            .all()
        )
        total = 0.0
        for amt, raw_t, merch in rows:
            val = float(amt)
            if is_income_credit_tx(raw_t, merch, val):
                continue
            total += val
        return round_money(max(0.0, total))

    @staticmethod
    def get_cycle_excluded_liquid(db: Session, cycle_start: date, cycle_end: date) -> float:
        """
        Sorties nettes « hors budget » sur les comptes du budget pour le cycle donné
        (informatif : retirées uniquement du solde total en banque, pas du reste à vivre du mois).
        """
        rows = (
            db.query(Transaction.amount, Transaction.raw_text, Transaction.clean_merchant)
            .filter(
                budget_date_expr() >= cycle_start,
                budget_date_expr() <= cycle_end,
                Transaction.is_recurring.is_(False),
                Transaction.amount.isnot(None),
                budget_account_filter(),
                Transaction.exclude_from_budget.is_(True),
            )
            .all()
        )
        total = 0.0
        for amt, raw_t, merch in rows:
            val = float(amt)
            if is_income_credit_tx(raw_t, merch, val):
                continue
            total += val
        return round_money(max(0.0, total))

    @staticmethod
    def get_cycle_round_up_savings(db: Session, cycle_start: date, cycle_end: date) -> float:
        """
        Idée #3 (Micro-épargne par arrondi à l'euro supérieur) :
        Pour chaque dépense variable du cycle (ex: 9.80€ -> 0.20€, 6.44€ -> 0.56€),
        calcule la somme des centimes arrondis à l'euro supérieur (ignore les remboursements < 0).
        """
        rows = (
            db.query(Transaction.amount)
            .filter(
                budget_date_expr() >= cycle_start,
                budget_date_expr() <= cycle_end,
                Transaction.is_recurring.is_(False),
                Transaction.amount.isnot(None),
                budget_scope_filter(),
            )
            .all()
        )
        total_round_up = 0.0
        for (amt,) in rows:
            if float(amt) <= 0:
                continue
            val = round_money(float(amt))
            diff = round_money(math.ceil(val) - val)
            total_round_up += diff
        return round_money(total_round_up)

    @staticmethod
    def get_daily_burn_rate_stats(
        db: Session, ref_date: date, payday_day: int = 1
    ) -> Dict[str, float]:
        """
        Calcule le rythme réel des dépenses quotidiennes de manière robuste via la MÉDIANE :
        1. Sépare les dépenses courantes du quotidien (boulangerie, repas, transport...)
           des gros pleins de courses / achats exceptionnels (Groceries >= 30€ ou pic >= 45€).
        2. Calcule la MÉDIANE quotidienne sur les journées de dépenses courantes (insensible aux pics).
        3. Amortit les grosses courses et achats exceptionnels sur toute la durée du cycle (~30 jours)
           au lieu de les diviser par les seuls jours écoulés.
        """
        cycle_start, cycle_end = BudgetEngine.get_payday_cycle_bounds(ref_date, payday_day)
        days_in_cycle = max(28, (cycle_end - cycle_start).days + 1)
        days_elapsed = max(1, (ref_date - cycle_start).days + 1)
        remaining_days = max(1, (cycle_end - ref_date).days + 1)

        cycle_txs = (
            db.query(Transaction)
            .filter(
                budget_date_expr() >= cycle_start,
                budget_date_expr() <= cycle_end,
                Transaction.is_recurring.is_(False),
                Transaction.amount.isnot(None),
                budget_scope_filter(),
            )
            .all()
        )

        window_txs = [
            t
            for t in (
                cycle_txs
                if cycle_txs
                else db.query(Transaction)
                .filter(
                    budget_date_expr() >= ref_date - timedelta(days=30),
                    budget_date_expr() <= ref_date,
                    Transaction.is_recurring.is_(False),
                    Transaction.amount.isnot(None),
                    budget_scope_filter(),
                )
                .all()
            )
            if not is_income_credit_tx(t.raw_text, t.clean_merchant, float(t.amount))
        ]
        if not cycle_txs:
            days_elapsed = 30

        if not window_txs:
            return {
                "median_daily_spend": 0.0,
                "amortized_bulk_daily": 0.0,
                "smart_burn_rate": 0.0,
                "raw_mean_daily_spend": 0.0,
                "unamortized_bulk_excess": 0.0,
            }

        amounts = [round_money(float(t.amount)) for t in window_txs if float(t.amount) > 0]
        net_spent = max(0.0, sum(round_money(float(t.amount)) for t in window_txs))
        total_spent = round_money(net_spent)
        raw_mean = round_money(total_spent / float(days_elapsed))

        small_amounts = [a for a in amounts if a < 35.0]
        baseline_tx_median = (
            float(statistics.median(small_amounts))
            if small_amounts
            else (float(statistics.median(amounts)) if amounts else 0.0)
        )

        routine_by_day: Dict[date, float] = {}
        bulk_total = 0.0

        for t in window_txs:
            amt = round_money(float(t.amount))
            if amt <= 0:
                continue
            is_grocery_haul = (t.category == "Groceries" and amt >= 30.0)
            is_large_spike = (amt >= 45.0 and amt >= baseline_tx_median * 2.5)
            if is_grocery_haul or is_large_spike:
                bulk_total += amt
            else:
                routine_by_day[effective_budget_date(t)] = round_money(routine_by_day.get(effective_budget_date(t), 0.0) + amt)

        # Si le cycle vient de commencer avec uniquement un gros plein de courses,
        # chercher la médiane courante sur les 30 derniers jours
        if not routine_by_day and cycle_txs:
            window_start = ref_date - timedelta(days=30)
            recent_txs = (
                db.query(Transaction)
                .filter(
                    budget_date_expr() >= window_start,
                    budget_date_expr() <= ref_date,
                    Transaction.is_recurring.is_(False),
                    Transaction.amount.isnot(None),
                    budget_scope_filter(),
                )
                .all()
            )
            for t in recent_txs:
                amt = round_money(float(t.amount))
                if amt <= 0:
                    continue
                if not ((t.category == "Groceries" and amt >= 30.0) or amt >= 45.0):
                    routine_by_day[effective_budget_date(t)] = round_money(routine_by_day.get(effective_budget_date(t), 0.0) + amt)

        median_daily = (
            round(float(statistics.median(routine_by_day.values())), 2)
            if routine_by_day
            else 0.0
        )
        amortized_bulk_daily = round(bulk_total / float(days_in_cycle), 2)
        smart_burn = round(median_daily + amortized_bulk_daily, 2)

        # Part des grosses courses du cycle qui couvre les jours restants (non encore consommée)
        unamortized_bulk_excess = (
            round(bulk_total * (float(remaining_days) / float(days_in_cycle)), 2)
            if cycle_txs and bulk_total > 0
            else 0.0
        )

        return {
            "median_daily_spend": median_daily,
            "amortized_bulk_daily": amortized_bulk_daily,
            "smart_burn_rate": smart_burn,
            "raw_mean_daily_spend": raw_mean,
            "unamortized_bulk_excess": unamortized_bulk_excess,
        }

    @staticmethod
    def calculate_daily_limit(
        data: BudgetCalculationRequest,
        ref_date: Optional[date] = None,
        round_up_savings: float = 0.0,
        burn_stats: Optional[Dict[str, float]] = None,
    ) -> BudgetCalculationResponse:
        base_savings = data.monthly_income * (data.savings_target_percent / 100.0)
        base_liquid_pool = data.monthly_income - base_savings - data.fixed_bills

        effective_round_up = round_up_savings if data.round_up_savings_enabled else 0.0
        # Les opérations « hors budget » sortent uniquement de la somme totale du compte,
        # sans diminuer le reste à vivre mensuel ni les dotations du cycle.
        net_cycle_pool = base_liquid_pool - data.upcoming_event_reserves - effective_round_up

        cycle_start = None
        cycle_end = None
        if ref_date is not None and data.payday_day != 1:
            cycle_start, cycle_end = BudgetEngine.get_payday_cycle_bounds(ref_date, data.payday_day)
            total_days_in_cycle = max(1, (cycle_end - cycle_start).days + 1)
            remaining_days = max(1, (cycle_end - ref_date).days + 1)
            days_elapsed_before_today = max(0, (ref_date - cycle_start).days)
        else:
            if ref_date is not None:
                cycle_start, cycle_end = BudgetEngine.get_payday_cycle_bounds(ref_date, 1)
            total_days_in_cycle = max(1, data.days_in_month)
            remaining_days = max(1, data.days_in_month - data.current_day + 1)
            days_elapsed_before_today = max(0, data.current_day - 1)

        base_daily_allowance = net_cycle_pool / float(total_days_in_cycle)
        expected_spent_before_today = base_daily_allowance * days_elapsed_before_today

        # Si l'utilisateur a fait un gros plein de courses (amorti sur le cycle),
        # on ne pénalise pas les jours passés avec la part des courses destinée au reste du mois
        unamortized_bulk = burn_stats.get("unamortized_bulk_excess", 0.0) if burn_stats else 0.0
        effective_past_spent = max(0.0, data.already_spent_liquid - unamortized_bulk)
        accumulated_surplus = round(expected_spent_before_today - effective_past_spent, 2)

        remaining_pool = net_cycle_pool - data.already_spent_liquid
        swept_savings = 0.0

        if data.rollover_mode == "carry_over":
            # Mode Report : l'excédent (ou dépassement corrigé des grosses courses) s'ajoute à la dotation d'aujourd'hui
            daily_limit = min(remaining_pool, base_daily_allowance + accumulated_surplus)
        elif data.rollover_mode == "sweep_to_savings":
            # Mode Épargne Forcée : tout excédent des jours passés est verrouillé en épargne
            if accumulated_surplus > 0:
                swept_savings = round(accumulated_surplus, 2)
                remaining_pool = remaining_pool - swept_savings
            daily_limit = remaining_pool / float(remaining_days)
        else:
            # Mode Smooth (par défaut) : le reste à vivre est lissé équitablement sur les jours restants
            daily_limit = remaining_pool / float(remaining_days)

        total_savings_with_extras = base_savings + swept_savings + effective_round_up

        raw_limit = round(daily_limit, 2)
        effective_limit = max(0.0, raw_limit)
        daily_deficit = round(abs(raw_limit), 2) if raw_limit < 0 else 0.0
        avg_remaining_daily = round(max(0.0, remaining_pool) / float(remaining_days), 2)

        return BudgetCalculationResponse(
            daily_liquid_limit=effective_limit,
            total_savings_amount=round(total_savings_with_extras, 2),
            remaining_liquid_pool=round(remaining_pool, 2),
            database_spent_total=round(data.already_spent_liquid, 2),
            excluded_cycle_spent=round(data.excluded_cycle_spent, 2),
            monthly_income=round(data.monthly_income, 2),
            fixed_bills_total=round(data.fixed_bills, 2),
            base_savings_amount=round(base_savings, 2),
            initial_monthly_pool=round(net_cycle_pool, 2),
            average_remaining_daily=avg_remaining_daily,
            cycle_start=cycle_start,
            cycle_end=cycle_end,
            remaining_days_in_cycle=remaining_days,
            rollover_mode=data.rollover_mode,
            base_daily_allowance=round(base_daily_allowance, 2),
            accumulated_rollover_surplus=accumulated_surplus,
            swept_rollover_savings=round(swept_savings, 2),
            round_up_savings_total=round(effective_round_up, 2),
            median_daily_spend=burn_stats.get("median_daily_spend", 0.0) if burn_stats else 0.0,
            amortized_bulk_daily=burn_stats.get("amortized_bulk_daily", 0.0) if burn_stats else 0.0,
            raw_mean_daily_spend=burn_stats.get("raw_mean_daily_spend", 0.0) if burn_stats else 0.0,
            raw_daily_limit=raw_limit,
            daily_deficit=daily_deficit,
        )

    @staticmethod
    def evaluate_purchase_impact(
        item_name: str,
        purchase_amount: float,
        base_budget_req: BudgetCalculationRequest,
        current_bank_balance: float,
        goals: List[SavingsGoal],
        ref_date: date,
        round_up_savings: float = 0.0,
    ) -> PurchaseCheckResponse:
        """
        Idée #1 : Simulateur d'achat instantané ("Puis-je me le permettre ?")
        Calcule l'effet domino d'un achat sur la limite quotidienne, le solde bancaire et les objectifs d'épargne.
        """
        before = BudgetEngine.calculate_daily_limit(
            base_budget_req, ref_date=ref_date, round_up_savings=round_up_savings
        )

        after_req = base_budget_req.model_copy(
            update={"already_spent_liquid": base_budget_req.already_spent_liquid + purchase_amount}
        )
        after = BudgetEngine.calculate_daily_limit(
            after_req, ref_date=ref_date, round_up_savings=round_up_savings
        )

        rem_days = before.remaining_days_in_cycle or max(
            1, base_budget_req.days_in_month - base_budget_req.current_day + 1
        )
        drop = round(before.daily_liquid_limit - after.daily_liquid_limit, 2)
        bank_after = round(current_bank_balance - purchase_amount, 2)

        monthly_savings = base_budget_req.monthly_income * (
            base_budget_req.savings_target_percent / 100.0
        )
        daily_savings_rate = monthly_savings / 30.0

        goals_impact: List[GoalDelayImpact] = []
        for g in goals:
            rem_needed = max(0.0, g.target_amount - g.current_saved)
            if daily_savings_rate > 0 and rem_needed > 0:
                delay_days = int(math.ceil(purchase_amount / daily_savings_rate))
                base_days = int(math.ceil(rem_needed / daily_savings_rate))
                new_date = ref_date + timedelta(days=base_days + delay_days)
            else:
                delay_days = 0
                new_date = None
            goals_impact.append(
                GoalDelayImpact(
                    goal_id=g.id,
                    goal_name=g.name,
                    delay_days=delay_days,
                    new_completion_date=new_date,
                )
            )

        if after.remaining_liquid_pool < 0 or bank_after < 0:
            verdict = "danger"
            verdict_title = "Déconseillé : Dépassement du budget du cycle"
            verdict_explanation = (
                f"Cet achat de €{purchase_amount:.2f} fait passer votre reste à vivre en négatif "
                f"(€{after.remaining_liquid_pool:.2f}). Vous devrez puiser dans votre épargne ou reporter cet achat au prochain cycle."
            )
        elif after.daily_liquid_limit < (before.base_daily_allowance * 0.55) or (
            before.remaining_liquid_pool > 0 and purchase_amount > before.remaining_liquid_pool * 0.35
        ):
            verdict = "tight"
            verdict_title = "Possible, mais fin de cycle serrée"
            verdict_explanation = (
                f"Vous pouvez l'acheter, mais par effet domino votre limite quotidienne passera de "
                f"€{before.daily_liquid_limit:.2f}/j à €{after.daily_liquid_limit:.2f}/j (-€{drop:.2f}/j) "
                f"pendant les {rem_days} jours restants."
            )
        else:
            verdict = "comfortable"
            verdict_title = "Feu vert : Achat absorbable sereinement"
            verdict_explanation = (
                f"Votre budget absorbe bien cette dépense : votre limite quotidienne passera de "
                f"€{before.daily_liquid_limit:.2f}/j à €{after.daily_liquid_limit:.2f}/j (-€{drop:.2f}/j) "
                f"sur {rem_days} jours, avec un solde bancaire à €{bank_after:.2f}."
            )

        return PurchaseCheckResponse(
            item_name=item_name,
            purchase_amount=round(purchase_amount, 2),
            verdict=verdict,
            verdict_title=verdict_title,
            verdict_explanation=verdict_explanation,
            current_daily_limit=before.daily_liquid_limit,
            new_daily_limit=after.daily_liquid_limit,
            daily_limit_drop=drop,
            remaining_days_in_cycle=rem_days,
            current_bank_balance=round(current_bank_balance, 2),
            bank_balance_after_purchase=bank_after,
            remaining_pool_after_purchase=after.remaining_liquid_pool,
            goals_impact=goals_impact,
        )

    @staticmethod
    def run_stress_test(
        req: StressTestRequest,
        base_budget_req: BudgetCalculationRequest,
        current_bank_balance: float,
        ref_date: date,
        event_costs_by_date: dict[date, float],
        round_up_savings: float = 0.0,
    ) -> StressTestResponse:
        """
        Idée #4 : Stress-Testing Financier & Scénarios "What-If"
        Simule jour par jour l'impact d'une dépense imprévue, d'une hausse de charges fixes
        ou d'une baisse de revenus sur la trajectoire du compte bancaire.
        """
        baseline_calc = BudgetEngine.calculate_daily_limit(
            base_budget_req, ref_date=ref_date, round_up_savings=round_up_savings
        )

        stressed_income = max(1.0, base_budget_req.monthly_income + req.income_delta)
        stressed_fixed = max(0.0, base_budget_req.fixed_bills + req.fixed_bills_delta)

        stressed_req = base_budget_req.model_copy(
            update={
                "monthly_income": stressed_income,
                "fixed_bills": stressed_fixed,
                "already_spent_liquid": base_budget_req.already_spent_liquid + req.unexpected_expense,
            }
        )
        stressed_calc = BudgetEngine.calculate_daily_limit(
            stressed_req, ref_date=ref_date, round_up_savings=round_up_savings
        )

        cycle_start, cycle_end = BudgetEngine.get_payday_cycle_bounds(
            ref_date, base_budget_req.payday_day
        )
        days_in_cycle = max(28, (cycle_end - cycle_start).days + 1)

        base_daily_spend = max(0.0, baseline_calc.base_daily_allowance)
        # En situation de choc, si l'utilisateur garde son train de vie habituel (base_daily_spend) :
        sim_baseline_bal = float(current_bank_balance)
        sim_stressed_bal = float(current_bank_balance - req.unexpected_expense)

        lowest_bal = sim_stressed_bal
        lowest_date = ref_date
        overdraft_date: Optional[date] = None
        if sim_stressed_bal < 0:
            overdraft_date = ref_date

        timeline: List[StressTimelinePoint] = [
            StressTimelinePoint(
                date=ref_date,
                day_offset=0,
                baseline_balance=round(sim_baseline_bal, 2),
                stressed_balance=round(sim_stressed_bal, 2),
            )
        ]

        step_stride = max(1, req.horizon_days // 15)
        for offset in range(1, req.horizon_days + 1):
            cur_d = ref_date + timedelta(days=offset)
            payday_for_month = _clamped_date(cur_d.year, cur_d.month, base_budget_req.payday_day)

            if cur_d == payday_for_month:
                sim_baseline_bal += base_budget_req.monthly_income - base_budget_req.fixed_bills
                sim_stressed_bal += stressed_income - stressed_fixed

            ev_cost = event_costs_by_date.get(cur_d, 0.0)
            sim_baseline_bal -= base_daily_spend + ev_cost
            sim_stressed_bal -= base_daily_spend + ev_cost

            if sim_stressed_bal < lowest_bal:
                lowest_bal = sim_stressed_bal
                lowest_date = cur_d
            if sim_stressed_bal < 0 and overdraft_date is None:
                overdraft_date = cur_d

            if offset % step_stride == 0 or offset == req.horizon_days or cur_d == payday_for_month:
                timeline.append(
                    StressTimelinePoint(
                        date=cur_d,
                        day_offset=offset,
                        baseline_balance=round(sim_baseline_bal, 2),
                        stressed_balance=round(sim_stressed_bal, 2),
                    )
                )

        rem_days = baseline_calc.remaining_days_in_cycle or max(1, days_in_cycle - ref_date.day)
        rec_max_daily = max(0.0, stressed_calc.daily_liquid_limit)

        # Quel % d'épargne permettrait d'absorber le choc mensuel sans baisser le reste à vivre ?
        total_shock = req.unexpected_expense + max(0.0, req.fixed_bills_delta) - req.income_delta
        current_sav_eur = base_budget_req.monthly_income * (
            base_budget_req.savings_target_percent / 100.0
        )
        adjusted_sav_eur = max(0.0, current_sav_eur - max(0.0, total_shock))
        rec_sav_pct = round((adjusted_sav_eur / stressed_income) * 100.0, 1)

        recommendations: List[str] = []
        if overdraft_date is not None:
            resilience_status = "overdraft"
            recommendations.append(
                f"🚨 Alerte découvert : votre solde passerait sous 0 € le {overdraft_date} (point bas à €{lowest_bal:.2f} le {lowest_date})."
            )
            recommendations.append(
                f"Action immédiate : abaissez temporairement votre épargne à {rec_sav_pct}% et plafonnez vos dépenses à €{rec_max_daily:.2f}/jour."
            )
        elif stressed_calc.daily_liquid_limit < baseline_calc.daily_liquid_limit * 0.6 or lowest_bal < 200.0:
            resilience_status = "warning"
            recommendations.append(
                f"⚠️ Vigilance : votre compte reste positif (point bas à €{lowest_bal:.2f} le {lowest_date}), mais votre marge de sécurité devient faible."
            )
            recommendations.append(
                f"Conseil : réduisez votre budget quotidien de €{baseline_calc.daily_liquid_limit:.2f} à €{rec_max_daily:.2f}/j pendant {rem_days} jours (ou ajustez l'épargne à {rec_sav_pct}%)."
            )
        else:
            resilience_status = "safe"
            recommendations.append(
                f"✅ Résilience confirmée : votre trésorerie encaisse ce scénario sans découvert (point bas à €{lowest_bal:.2f} le {lowest_date})."
            )
            recommendations.append(
                f"Nouveau budget quotidien conseillé : €{rec_max_daily:.2f}/jour sur le reste du cycle."
            )

        return StressTestResponse(
            scenario_name=req.scenario_name,
            resilience_status=resilience_status,
            goes_into_overdraft=overdraft_date is not None,
            overdraft_date=overdraft_date,
            lowest_stressed_balance=round(lowest_bal, 2),
            lowest_balance_date=lowest_date,
            baseline_daily_limit=baseline_calc.daily_liquid_limit,
            stressed_daily_limit=stressed_calc.daily_liquid_limit,
            daily_limit_delta=round(
                stressed_calc.daily_liquid_limit - baseline_calc.daily_liquid_limit, 2
            ),
            recommended_max_daily_spend=round(rec_max_daily, 2),
            recommended_savings_percent_to_absorb=rec_sav_pct,
            recommendations=recommendations,
            timeline=timeline,
        )

    @staticmethod
    def predict_future_balance(
        payload: BalancePredictionRequest,
        db: Session,
        ref_date: date,
        upcoming_event_reserves: float = 0.0,
    ) -> BalancePredictionResponse:
        target = payload.target_date
        days_until = max(0, (target - ref_date).days)
        cycle_start, cycle_end = BudgetEngine.get_payday_cycle_bounds(ref_date, payload.payday_day)
        days_in_cycle = max(28, (cycle_end - cycle_start).days + 1)

        paydays_crossed = BudgetEngine.count_paydays_between(
            ref_date, target, payload.payday_day
        )
        net_fixed_inflow = paydays_crossed * (payload.monthly_income - payload.fixed_bills)

        def _simulate_for_percent(pct: float) -> SavingsTierComparison:
            monthly_sav = payload.monthly_income * (pct / 100.0)
            monthly_liquid_pool = max(
                0.0, payload.monthly_income - monthly_sav - payload.fixed_bills
            )
            daily_allow = monthly_liquid_pool / float(days_in_cycle)
            planned_variable_spend = (daily_allow * days_until) + upcoming_event_reserves
            proj_balance = (
                payload.current_bank_balance + net_fixed_inflow - planned_variable_spend
            )
            saved_portion = (monthly_sav / float(days_in_cycle)) * days_until
            return SavingsTierComparison(
                savings_percent=round(pct, 1),
                monthly_savings_amount=round(monthly_sav, 2),
                daily_allowance=round(daily_allow, 2),
                projected_bank_balance=round(proj_balance, 2),
                projected_saved_portion=round(saved_portion, 2),
            )

        chosen_sim = _simulate_for_percent(payload.savings_target_percent)
        burn_stats = BudgetEngine.get_daily_burn_rate_stats(db, ref_date, payload.payday_day)
        real_burn = burn_stats["smart_burn_rate"]
        real_proj_balance = (
            payload.current_bank_balance
            + net_fixed_inflow
            - (real_burn * days_until)
            - upcoming_event_reserves
        )

        tier_percents = sorted(
            {0.0, 10.0, 20.0, 30.0, 40.0, round(payload.savings_target_percent, 1)}
        )
        tiers = [_simulate_for_percent(p) for p in tier_percents]

        return BalancePredictionResponse(
            reference_date=ref_date,
            target_date=target,
            days_until_target=days_until,
            paydays_crossed=paydays_crossed,
            payday_day=payload.payday_day,
            current_bank_balance=round(payload.current_bank_balance, 2),
            savings_target_percent=round(payload.savings_target_percent, 1),
            projected_balance_target_plan=chosen_sim.projected_bank_balance,
            cumulative_savings_set_aside=chosen_sim.projected_saved_portion,
            projected_liquid_checking=round(
                chosen_sim.projected_bank_balance - chosen_sim.projected_saved_portion, 2
            ),
            target_daily_allowance=chosen_sim.daily_allowance,
            real_daily_burn_rate=real_burn,
            median_daily_spend=burn_stats["median_daily_spend"],
            amortized_bulk_daily=burn_stats["amortized_bulk_daily"],
            raw_mean_daily_spend=burn_stats["raw_mean_daily_spend"],
            projected_balance_real_pace=round(real_proj_balance, 2),
            comparison_tiers=tiers,
        )
