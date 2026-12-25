"""Routeur de l'assistant conversationnel « Demander à Aura »."""
from datetime import timedelta
from typing import Optional

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app import models
from app.database import get_db
from app.schemas import (
    AssistantAnswer,
    AssistantAskRequest,
    AssistantProposedAction,
    PurchaseCheckRequest,
)
from app.services import assistant
from app.services.calculator import BudgetEngine, is_income_credit_tx

router = APIRouter(prefix="/assistant", tags=["assistant"])


@router.post("/ask", response_model=AssistantAnswer)
async def assistant_ask(payload: AssistantAskRequest, db: Session = Depends(get_db)):
    """
    « Demander à Aura » : la question est comprise par des règles (avec mémoire conversationnelle)
    ou, à défaut, par l'IA (qui ne reçoit QUE la question et le contexte abstrait), puis la réponse
    est calculée de façon 100 % déterministe par le moteur budgétaire.
    """
    import app.main as _main

    today = _main.date.today()
    settings_row = _main._get_or_create_settings(db)
    cycle_start, cycle_end = BudgetEngine.get_payday_cycle_bounds(today, settings_row.payday_day)

    # 0. Proposition d'action explicite (avec confirmation côté interface, jamais d'écriture directe)
    action_match = assistant.parse_action_request(payload.question, today, cycle_end)
    if action_match is not None:
        act_val, action = action_match
        return AssistantAnswer(
            intent="action_proposal",
            source="rules",
            understood=action.summary,
            value=act_val,
            answer=f"Prêt à enregistrer : {action.summary}. Clique sur le bouton ci-dessous pour confirmer.",
            proposed_action=action,
        )

    query = assistant.parse_question_with_context(
        payload.question, today, cycle_start, cycle_end, payload.context
    )
    source = "rules"
    ai_warning: Optional[str] = None

    if query.intent == "unknown":
        source = "none"
        try:
            model = await _main.llm_service._resolve_text_model(settings_row.preferred_llm_model)
            raw = await _main.llm_service._generate_json(
                assistant.build_ai_prompt(
                    payload.question, today, cycle_start, cycle_end, payload.context
                ),
                model=model,
                timeout=30.0,
            )
            ai_query = assistant.validate_ai_query(raw, today, cycle_end, cycle_start)
            if ai_query and ai_query.intent != "unknown":
                query, source = ai_query, "ai"
        except Exception as exc:
            ai_warning = f"Moteur IA indisponible ({type(exc).__name__}) : seules les règles locales sont actives."

    if query.intent == "unknown":
        return AssistantAnswer(
            intent="unknown",
            source="none",
            understood=assistant.understood_label(query, today),
            answer="Je n'ai pas compris cette question. Je peux te donner ton solde, ce que tu peux "
            "dépenser, tes dépenses sur une période, où part ton argent, tes charges fixes, tes tirelires, "
            "ton patrimoine ou te dire si un achat passe. Par exemple :",
            suggestions=assistant.SUGGESTIONS,
            ai_warning=ai_warning,
        )

    understood = assistant.understood_label(query, today)
    common = dict(
        intent=query.intent,
        source=source,
        understood=understood,
        query_context=query.to_context(),
    )

    if query.intent == "spending":
        result = assistant.compute_spending(db, query)
        text, details = assistant.spending_answer(result, query, today)
        return AssistantAnswer(
            **common,
            value=assistant.spending_value(result, query) if result.count else 0.0,
            value_suffix=" / jour" if query.mode == "average" else "",
            answer=text,
            details=details,
            transaction_count=result.count,
            transaction_ids=result.ids,
            matched_transactions=result.matched_transactions,
            period_start=query.start,
            period_end=query.end,
        )

    if query.intent == "breakdown":
        value, text, details, result = assistant.breakdown_answer(db, query, today, cycle_start)
        return AssistantAnswer(
            **common,
            value=value,
            answer=text,
            details=details,
            transaction_count=result.count,
            transaction_ids=result.ids,
            matched_transactions=result.matched_transactions,
            period_start=query.start or cycle_start,
            period_end=query.end or today,
        )

    if query.intent == "comparison":
        value, text, details = assistant.comparison_answer(
            db, query, today, cycle_start, settings_row.payday_day
        )
        return AssistantAnswer(**common, value=value, answer=text, details=details)

    if query.intent == "fixed_bills":
        value, text, details = assistant.fixed_bills_answer(db, settings_row.fixed_bills)
        return AssistantAnswer(
            **common, value=value, value_suffix=" / mois", answer=text, details=details
        )

    if query.intent == "savings_goals":
        value, text, details = assistant.savings_goals_answer(db)
        return AssistantAnswer(**common, value=value, answer=text, details=details)

    if query.intent == "upcoming_events":
        value, text, details = assistant.upcoming_events_answer(db, today, cycle_end)
        return AssistantAnswer(**common, value=value, answer=text, details=details)

    if query.intent == "net_worth":
        _main._sync_budget_balance(db)
        value, text, details = assistant.net_worth_answer(db, query.account_query)
        return AssistantAnswer(**common, value=value, answer=text, details=details)

    balance = _main._sync_budget_balance(db)

    if query.intent == "balance":
        accounts = (
            db.query(models.Account)
            .filter(models.Account.include_in_budget.is_(True), models.Account.is_archived.is_(False))
            .order_by(models.Account.id.asc())
            .all()
        )
        details = [f"{a.name} : {assistant.eur(a.balance)}" for a in accounts] if len(accounts) > 1 else []
        details.append(
            assistant._sentence(f"Prochaine paie : {assistant.day_label(cycle_end + timedelta(days=1), today)}")
        )
        return AssistantAnswer(
            **common,
            value=round(balance, 2),
            answer=f"Tu as {assistant.eur(balance)} sur tes comptes du budget.",
            details=details,
        )

    def dashboard_daily_limit() -> float:
        budget_req, round_up_sav, _ = _main._build_current_budget_request(settings_row, today, db)
        return BudgetEngine.calculate_daily_limit(
            budget_req,
            ref_date=today,
            round_up_savings=round_up_sav,
            burn_stats=BudgetEngine.get_daily_burn_rate_stats(db, today, settings_row.payday_day),
        ).daily_liquid_limit

    if query.intent == "allowance_today":
        limit = dashboard_daily_limit()
        spent_today = sum(
            float(t.amount)
            for t in db.query(models.Transaction).filter(models.Transaction.exclude_from_budget.is_(False)).all()
            if (t.budget_date or t.date) == today
            and not is_income_credit_tx(t.raw_text, t.clean_merchant, float(t.amount))
        )
        left = round(max(0.0, limit - spent_today), 2)
        text = (
            f"Il te reste {assistant.eur(left)} à dépenser aujourd'hui."
            if limit - spent_today >= 0
            else f"Tu as dépassé ton budget du jour de {assistant.eur(spent_today - limit)}."
        )
        return AssistantAnswer(
            **common,
            value=left,
            answer=text,
            details=[
                f"Budget du jour : {assistant.eur(limit)} (protège ton épargne et tes factures).",
                f"Déjà dépensé aujourd'hui : {assistant.eur(spent_today)}.",
            ],
        )

    if query.intent == "purchase":
        if not query.amount:
            return AssistantAnswer(
                **common,
                answer="Indique le prix pour que je vérifie, par exemple : « est-ce que je peux m'acheter une veste à 90 € ? »",
            )
        check = _main.check_purchase_affordability(
            PurchaseCheckRequest(item_name=query.item or "Achat", amount=query.amount), db
        )
        text, details = assistant.purchase_answer(check, query.item)
        item_label = query.item or "Achat"
        return AssistantAnswer(
            **common,
            value=round(check.new_daily_limit, 2),
            value_suffix=" / jour après l'achat",
            verdict=check.verdict,
            answer=text,
            details=details,
            proposed_action=AssistantProposedAction(
                kind="add_expense",
                button_label=f"Enregistrer cet achat ({assistant.eur(query.amount)})",
                summary=f"{item_label} — {assistant.eur(query.amount)}",
                payload={"raw_text": f"{item_label} {query.amount:.2f} EUR"},
            ),
        )

    ctx = assistant.BudgetContext(
        balance=balance,
        monthly_income=settings_row.monthly_income,
        savings_target_percent=settings_row.savings_target_percent,
        fixed_bills=settings_row.fixed_bills,
        payday_day=settings_row.payday_day,
    )
    events = _main.calendar_service.extract_cycle_events(today, query.target_date, db)
    reserves = round(sum(float(ev.estimated_cost) for ev in events if ev.date >= today), 2)
    pred = assistant.compute_projection(db, ctx, query.target_date, today, reserves)

    if query.intent == "projection":
        value, text, details = assistant.projection_answer(pred, query.target_date, today, reserves, ctx)
        suffix = ""
    else:
        default_goal = not query.target_amount and query.target_date == cycle_end
        value, text, details = assistant.daily_target_answer(
            ctx,
            query,
            today,
            reserves,
            pred.paydays_crossed,
            pred.real_daily_burn_rate,
            dotation=dashboard_daily_limit() if default_goal else None,
        )
        suffix = " / jour" if query.scope == "day" else ""
    return AssistantAnswer(
        **common,
        value=value,
        value_suffix=suffix,
        answer=text,
        details=details,
        target_date=query.target_date,
        daily_pace=pred.real_daily_burn_rate,
        event_reserves=reserves,
    )
