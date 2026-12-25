"""
Assistant « Demander à Aura » : répond à des questions en langage naturel sur le budget.

Principe : l'IA (ou des règles) se contente de COMPRENDRE la question et de la traduire en
une demande structurée (AssistantQuery) ; les chiffres sont toujours CALCULÉS par le moteur
budgétaire. Aucune opération n'est envoyée au modèle, et aucun montant n'est inventé.
"""
from __future__ import annotations

import calendar
import re
import unicodedata
from datetime import date, timedelta
from typing import Any, Callable, Dict, List, Literal, Optional, Tuple

from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app import models
from app.schemas import (
    ALLOWED_CATEGORIES,
    AssistantConversationContext,
    AssistantMatchedTransaction,
    AssistantProposedAction,
    BalancePredictionRequest,
    normalize_category,
)
from app.services.calculator import BudgetEngine, budget_date_expr

Intent = Literal[
    "spending",          # dépenses passées (total, moyenne ou plus grosse dépense)
    "balance",           # solde actuel
    "allowance_today",   # ce qu'il reste à dépenser aujourd'hui (même chiffre que le tableau de bord)
    "daily_target",      # budget par jour (ou par semaine / au total) pour atteindre un solde
    "projection",        # solde futur au rythme actuel
    "purchase",          # « est-ce que je peux m'acheter X à N € ? »
    "fixed_bills",       # charges fixes / loyer / prélèvements mensuels
    "savings_goals",     # tirelires / objectifs d'épargne
    "upcoming_events",   # événements et sorties prévues au calendrier
    "net_worth",         # patrimoine global / épargne / livrets / détail de tous les comptes
    "comparison",        # comparaison des dépenses entre ce cycle/mois et le précédent
    "breakdown",         # répartition complète des dépenses par catégorie (« où part mon argent ? »)
    "unknown",
]
INTENTS = (
    "spending",
    "balance",
    "allowance_today",
    "daily_target",
    "projection",
    "purchase",
    "fixed_bills",
    "savings_goals",
    "upcoming_events",
    "net_worth",
    "comparison",
    "breakdown",
    "unknown",
)

FOOD_CATEGORIES = ["Groceries", "Dining"]


class AssistantQuery(BaseModel):
    intent: Intent = "unknown"
    start: Optional[date] = None
    end: Optional[date] = None
    category: Optional[str] = None
    # Plusieurs catégories (ex. « bouffe » = courses + restos) ; prioritaire sur `category`
    categories: Optional[List[str]] = None
    merchant: Optional[str] = None
    mode: Literal["total", "average", "top"] = "total"
    target_date: Optional[date] = None
    target_amount: Optional[float] = None
    # daily_target : montant affiché par jour, pour la semaine en cours ou au total jusqu'à la date
    scope: Literal["day", "week", "total"] = "day"
    item: Optional[str] = None
    amount: Optional[float] = None
    account_query: Optional[str] = None

    def category_filter(self) -> Optional[List[str]]:
        return self.categories or ([self.category] if self.category else None)

    def to_context(self) -> AssistantConversationContext:
        return AssistantConversationContext(
            previous_intent=self.intent,
            previous_category=self.category,
            previous_categories=self.categories,
            previous_merchant=self.merchant,
            previous_start=self.start,
            previous_end=self.end,
            previous_item=self.item,
            previous_amount=self.amount,
        )


SUGGESTIONS = [
    "Combien il me reste ?",
    "Combien je peux dépenser aujourd'hui ?",
    "Où part mon argent ce mois-ci ?",
    "Compare mes dépenses avec le mois dernier",
    "Quelles sont mes charges fixes ?",
    "Est-ce que je peux m'acheter une veste à 90 € ?",
]

CATEGORY_LABELS = {
    "Dining": "restos et cafés",
    "Groceries": "courses",
    "Transport": "transport",
    "Utilities": "factures",
    "Entertainment": "loisirs",
    "Shopping": "shopping",
    "Health": "santé",
    "Subscriptions": "abonnements",
    "Other": "autres",
}

# ---------------------------------------------------------------------------
# Normalisation & vocabulaire
# ---------------------------------------------------------------------------

MONTHS = {
    "janvier": 1, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7,
    "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11, "decembre": 12,
}
MONTH_RE = "|".join(MONTHS)

WEEKDAYS = {"lundi": 0, "mardi": 1, "mercredi": 2, "jeudi": 3, "vendredi": 4, "samedi": 5, "dimanche": 6}
WEEKDAY_RE = "|".join(WEEKDAYS)

NUMBER_WORDS = {
    "un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6, "sept": 7,
    "huit": 8, "neuf": 9, "dix": 10, "quinze": 15, "vingt": 20, "trente": 30,
}
NUM_RE = r"(\d+|" + "|".join(NUMBER_WORDS) + r")"

CATEGORY_PATTERNS: List[Tuple[str, str]] = [
    ("Dining", r"\b(restos?|restaurants?|bars?|cafes?|fast[ -]?food|livraisons?|uber ?eats|deliveroo)\b"),
    ("Groceries", r"\b(courses|supermarches?|alimentation|epicerie)\b"),
    ("Transport", r"\b(transports?|essence|carburant|trains?|metro|bus|taxis?|peages?|parking)\b"),
    ("Entertainment", r"\b(loisirs?|sorties|cinemas?|concerts?|jeux)\b"),
    ("Shopping", r"\b(shopping|vetements|fringues|habits)\b"),
    ("Health", r"\b(sante|pharmacies?|medecins?|docteurs?|mutuelle)\b"),
    ("Subscriptions", r"\b(abonnements?)\b"),
    ("Utilities", r"\b(factures?|electricite|gaz|internet)\b"),
]


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = text.replace("’", "'").replace(" ", " ").replace(" ", " ")
    return " ".join(text.split())


def _num(token: str) -> int:
    return int(token) if token.isdigit() else NUMBER_WORDS[token]


def _month_end(year: int, month: int) -> date:
    return date(year, month, calendar.monthrange(year, month)[1])


def _add_months(d: date, months: int) -> date:
    y, m = divmod(d.month - 1 + months, 12)
    year, month = d.year + y, m + 1
    return date(year, month, min(d.day, calendar.monthrange(year, month)[1]))


# ---------------------------------------------------------------------------
# Extraction des paramètres
# ---------------------------------------------------------------------------

def _past_period(t: str, today: date, cycle_start: date) -> Optional[Tuple[date, date]]:
    """Période passée évoquée dans la question (pour les dépenses)."""
    if "avant-hier" in t or "avant hier" in t:
        d = today - timedelta(days=2)
        return d, d
    if "aujourd'hui" in t or "aujourdhui" in t:
        return today, today
    if re.search(r"\bhier\b", t):
        d = today - timedelta(days=1)
        return d, d
    m = re.search(rf"\b(?:ces|les|des|sur les|depuis) {NUM_RE} (?:derniers? )?jours?\b", t)
    if m:
        return today - timedelta(days=_num(m.group(1)) - 1), today
    m = re.search(rf"\b(?:ces|les|des|sur les|depuis) {NUM_RE} (?:dernieres? )?semaines?\b", t)
    if m:
        return today - timedelta(days=7 * _num(m.group(1)) - 1), today
    m = re.search(rf"\bdepuis ({WEEKDAY_RE})\b", t)
    if m:
        back = (today.weekday() - WEEKDAYS[m.group(1)]) % 7
        return today - timedelta(days=back), today
    if re.search(r"week[- ]?end", t):
        last_saturday = today - timedelta(days=(today.weekday() - 5) % 7)
        if today.weekday() >= 5 and not re.search(r"(dernier|passe|precedent)", t):
            return last_saturday, today  # ce week-end, en cours
        if today.weekday() >= 5:
            last_saturday -= timedelta(days=7)
        return last_saturday, last_saturday + timedelta(days=1)
    if re.search(r"semaine (derniere|passee|precedente)", t):
        monday = today - timedelta(days=today.weekday())
        return monday - timedelta(days=7), monday - timedelta(days=1)
    if "cette semaine" in t:
        return today - timedelta(days=today.weekday()), today
    if re.search(r"mois (dernier|passe|precedent)", t):
        prev = _add_months(today.replace(day=1), -1)
        return prev, _month_end(prev.year, prev.month)
    if re.search(r"\bce mois\b|debut du mois", t):
        return today.replace(day=1), today
    if re.search(r"annee (derniere|passee|precedente)", t):
        return date(today.year - 1, 1, 1), date(today.year - 1, 12, 31)
    if "cette annee" in t:
        return date(today.year, 1, 1), today
    if re.search(r"depuis (la|ma) paie|ce cycle|depuis le debut du cycle", t):
        return cycle_start, today
    m = re.search(rf"depuis le (\d{{1,2}})(?: ({MONTH_RE}))?\b", t)
    if m:
        day = int(m.group(1))
        if m.group(2):
            month = MONTHS[m.group(2)]
            year = today.year if month <= today.month else today.year - 1
        else:
            ref = today if day <= today.day else _add_months(today.replace(day=1), -1)
            year, month = ref.year, ref.month
        try:
            return date(year, month, day), today
        except ValueError:
            return None
    m = re.search(rf"\ben ({MONTH_RE})\b", t)
    if m:
        month = MONTHS[m.group(1)]
        year = today.year if month <= today.month else today.year - 1
        end = min(today, _month_end(year, month))
        return date(year, month, 1), end
    return None


def _future_date(t: str, today: date, cycle_end: date) -> Optional[date]:
    """Date future évoquée dans la question (projection, objectif)."""
    m = re.search(rf"\b(?:d'ici|dans|sous) {NUM_RE} (jours?|semaines?|mois|ans?)\b", t)
    if m:
        n, unit = _num(m.group(1)), m.group(2)
        if unit.startswith("jour"):
            return today + timedelta(days=n)
        if unit.startswith("semaine"):
            return today + timedelta(days=7 * n)
        if unit == "mois":
            return _add_months(today, n)
        return _add_months(today, 12 * n)
    if re.search(r"fin (de l'|d')annee", t):
        return date(today.year, 12, 31)
    if re.search(r"fin (du|de) mois", t):
        return _month_end(today.year, today.month)
    if re.search(r"(a la|ma|la prochaine|prochaine) paie|fin (du|de) cycle", t):
        return cycle_end
    m = re.search(rf"\b(?:fin|en) ({MONTH_RE})\b", t)
    if m:
        month = MONTHS[m.group(1)]
        year = today.year if month >= today.month else today.year + 1
        return _month_end(year, month)
    m = re.search(rf"\ble (\d{{1,2}})(?:er)? ({MONTH_RE})\b", t)
    if m:
        month = MONTHS[m.group(2)]
        year = today.year if month >= today.month else today.year + 1
        try:
            return date(year, month, int(m.group(1)))
        except ValueError:
            return None
    m = re.search(r"\ble (\d{1,2})/(\d{1,2})\b", t)
    if m:
        day, month = int(m.group(1)), int(m.group(2))
        year = today.year if month >= today.month else today.year + 1
        try:
            return date(year, month, day)
        except ValueError:
            return None
    m = re.search(r"\ble (\d{1,2})(?:er)?\b(?! ?(?:€|euros?|eur\b))", t)
    if m:
        day = int(m.group(1))
        ref = today.replace(day=1) if day > today.day else _add_months(today.replace(day=1), 1)
        try:
            return date(ref.year, ref.month, day)
        except ValueError:
            return None
    return None


def _amount(t: str) -> Optional[float]:
    m = re.search(r"(\d{1,3}(?: \d{3})+|\d+)(?:[.,](\d{1,2}))?\s*(k\b|€|euros?\b|eur\b|balles\b|boules\b)", t)
    if not m:
        m = re.search(
            r"(?:garder|avoir|reste|rester|economiser|epargner|mettre de cote|mettre) (\d+)(?:[.,](\d{1,2}))?()", t
        )
    if not m:
        return None
    value = float(m.group(1).replace(" ", "") + ("." + m.group(2) if m.group(2) else ""))
    return value * 1000 if m.group(3) == "k" else value


FOOD_RE = r"\b(bouffe|nourriture|manger|alimentaire)\b"


def _category(t: str) -> Optional[str]:
    for cat, pattern in CATEGORY_PATTERNS:
        if re.search(pattern, t):
            return cat
    return None


def _categories(t: str) -> Tuple[Optional[str], Optional[List[str]]]:
    """(catégorie unique, ou groupe de catégories) évoqué dans la question."""
    if re.search(FOOD_RE, t):
        if re.search(r"\b(dehors|exterieur|au resto|restos?)\b", t):
            return "Dining", None  # « bouffe dehors » = restos uniquement
        return None, list(FOOD_CATEGORIES)
    return _category(t), None


def _merchant(t: str) -> Optional[str]:
    m = re.search(
        r"\bchez ([a-z0-9][a-z0-9'&-]*(?: [a-z0-9][a-z0-9'&-]*){0,2}?)"
        r"(?= (?:ce|cette|ces|les|le|la|depuis|en|aujourd|hier|du|pour|sur)\b|[?.!,]|$)",
        t,
    )
    return m.group(1).strip() if m else None


# ---------------------------------------------------------------------------
# Compréhension par règles (rapide, sans IA)
# ---------------------------------------------------------------------------

SPEND_CUES = r"\b(depens\w*|claque\w*|paye|payee|achete|sorti|mis en|coute|coutent)\b"
FUTURE_CUES = (
    r"\b(aurai|aura|aurais|restera|resterait|sera|serai|serait|vais finir|vais etre|finirai)\b"
    r"|d'ici|\bdans \S+ (jours?|semaines?|mois|ans?)\b|a ce rythme|projection|prochaine paie|decouvert"
)
SPEND_VERB = r"(depenser|claquer|cramer)"
CAN_SPEND = (
    rf"\b(peux|puis|pourrais|pourrai|peut|reste|restant|reste-t-il|permettre)\b.{{0,30}}\b{SPEND_VERB}\b"
    rf"|\b{SPEND_VERB}\b.{{0,15}}\b(peux|puis)\b"
)
PURCHASE = (
    r"\b(peux|puis|pourrais|est-ce que je peux)\b.{0,30}\b(acheter|m'acheter|me payer|m'offrir|me permettre|craquer)\b"
    r"|\bai-je les moyens\b|\bj'ai les moyens\b"
)
BALANCE = (
    r"\b(solde|sur (mon|le|mes) comptes?|combien j'ai\b(?! (depense|paye|mis|claque))|j'ai combien\b"
    r"|il me reste\b|me reste-t-il|reste-t-il)"
)
FIXED_BILLS_CUES = r"\b(charges? fixes?|mes charges|loyer|prelevements? fixes?|factures? fixes?|charges? mensuelles?)\b"
SAVINGS_GOALS_CUES = r"\b(tirelires?|objectifs? d'epargne|mes objectifs|cagnottes?|projets? d'epargne)\b"
UPCOMING_EVENTS_CUES = (
    r"\b(calendrier|sorties? prevues?|evenements? (a venir|prevus?)|mon agenda|prochaines? sorties?|sorties? du mois)\b"
)
NET_WORTH_CUES = (
    r"\b(patrimoine|livret ?a|ldds|pel|tous mes comptes|epargne totale|comptes? d'epargne|placements?)\b"
)
COMPARISON_CUES = (
    r"\b(compar\w*|par rapport (au|a)|vs\b|versus\b|plus que le mois dernier|moins que le mois dernier"
    r"|difference avec le mois dernier|evolution de mes depenses)\b"
)
BREAKDOWN_CUES = (
    r"\b(ou part mon argent|ou va mon argent|repartition|par categorie|postes? de depenses?|detail par categorie)\b"
)


def parse_question_rules(text: str, today: date, cycle_start: date, cycle_end: date) -> AssistantQuery:
    """
    Règles testées sur des formulations réelles. Ordre : de l'intention la plus spécifique à la plus
    générale, pour ne jamais répondre « à côté » (ex. « m'acheter » n'est pas une dépense passée).
    En cas de doute, renvoie « unknown » : l'IA prend alors le relais.
    """
    t = normalize(text)
    asks_amount = bool(re.search(r"\b(combien|cb|quel|quelle|quelles|quels|quoi|montant|total|liste|detail)\b", t))
    per_day = bool(re.search(r"par jour|/ ?jour|quotidien", t))
    average = bool(re.search(r"\bmoyenne\b", t))

    # 0. Nouvelles intentions patrimoniales & analytiques spécifiques
    if re.search(FIXED_BILLS_CUES, t):
        return AssistantQuery(intent="fixed_bills")
    if re.search(SAVINGS_GOALS_CUES, t):
        return AssistantQuery(intent="savings_goals")
    if re.search(UPCOMING_EVENTS_CUES, t):
        return AssistantQuery(intent="upcoming_events")
    if re.search(COMPARISON_CUES, t):
        cat, cats = _categories(t)
        return AssistantQuery(intent="comparison", category=cat, categories=cats)
    if re.search(BREAKDOWN_CUES, t):
        period = _past_period(t, today, cycle_start)
        start, end = period or (cycle_start, today)
        return AssistantQuery(intent="breakdown", start=start, end=end)
    if re.search(NET_WORTH_CUES, t):
        acc_m = re.search(r"\b(livret ?a|ldds|pel|epargne|especes|placement)\b", t)
        return AssistantQuery(intent="net_worth", account_query=acc_m.group(1) if acc_m else None)

    # 1. Combien je PEUX dépenser (aujourd'hui / cette semaine / par jour / d'ici la paie)
    if re.search(CAN_SPEND, t) or (per_day and not average and re.search(r"combien|cb|dois|faut|budget|reste", t)):
        target_amount = _amount(t) or 0.0
        target = _future_date(t, today, cycle_end) or cycle_end
        if per_day or target_amount:
            return AssistantQuery(intent="daily_target", target_amount=target_amount, target_date=target, scope="day")
        if re.search(r"cette semaine", t):
            return AssistantQuery(intent="daily_target", target_amount=0.0, target_date=cycle_end, scope="week")
        if re.search(r"d'ici|jusqu'|avant la paie|ce mois|fin du mois", t):
            return AssistantQuery(intent="daily_target", target_amount=0.0, target_date=target, scope="total")
        return AssistantQuery(intent="allowance_today")

    # 2. Achat envisagé
    if re.search(PURCHASE, t):
        amount = _amount(t)
        item = re.sub(r"^.*?\b(acheter|m'acheter|me payer|m'offrir|me permettre|craquer pour)\b\s*", "", t)
        item = re.sub(r"\s*(a|de|pour)?\s*\d[\d\s.,]*\s*(k|€|euros?|eur|balles)?\s*\??$", "", item).strip(" ?.!")
        return AssistantQuery(intent="purchase", amount=amount, item=item or None)

    # 3. Solde futur
    if re.search(FUTURE_CUES, t) and (asks_amount or re.search(r"\b(solde|argent|reste|decouvert|finir)\b", t)):
        target = _future_date(t, today, cycle_end) or cycle_end
        if target > today:
            return AssistantQuery(intent="projection", target_date=target)

    category, categories = _categories(t)
    merchant = _merchant(t)
    period = _past_period(t, today, cycle_start)

    # 4. Dépenses passées (total, moyenne, plus grosse)
    if re.search(SPEND_CUES, t) or (asks_amount and (category or categories or merchant or period)) or average:
        if re.search(SPEND_CUES, t) or category or categories or merchant or period or average:
            start, end = period or (cycle_start, today)
            mode = "average" if average else "top" if re.search(r"plus (grosse|gros|chere?|importante)", t) else "total"
            return AssistantQuery(
                intent="spending", start=start, end=end, category=category, categories=categories,
                merchant=merchant, mode=mode,
            )

    # 5. Solde actuel
    if re.search(BALANCE, t):
        return AssistantQuery(intent="balance")

    return AssistantQuery(intent="unknown")


def parse_question_with_context(
    text: str,
    today: date,
    cycle_start: date,
    cycle_end: date,
    context: Optional[AssistantConversationContext] = None,
) -> AssistantQuery:
    """
    Analyse la question en tenant compte du tour précédent pour les relances courtes
    (ex. « Et le mois dernier ? », « Et en restos ? », « Et chez Lidl ? », « Et à 50 € ? »).
    """
    q = parse_question_rules(text, today, cycle_start, cycle_end)
    if not context or not context.previous_intent or context.previous_intent == "unknown":
        return q

    t = normalize(text)
    is_followup = bool(re.match(r"^(et|ou|mais|plutot|juste|seulement)\b", t)) or len(t.split()) <= 5

    if q.intent == "spending" and is_followup and context.previous_intent == "spending":
        has_explicit_period = _past_period(t, today, cycle_start) is not None
        has_explicit_cat = q.category is not None or q.categories is not None
        has_explicit_merchant = q.merchant is not None
        if has_explicit_period and not has_explicit_cat and not has_explicit_merchant:
            q.category = context.previous_category
            q.categories = context.previous_categories
            q.merchant = context.previous_merchant
        elif (has_explicit_cat or has_explicit_merchant) and not has_explicit_period:
            if context.previous_start and context.previous_end:
                q.start = context.previous_start
                q.end = context.previous_end
        return q

    if q.intent != "unknown":
        return q

    if not is_followup:
        return q

    period = _past_period(t, today, cycle_start)
    category, categories = _categories(t)
    merchant = _merchant(t)
    amount = _amount(t)

    if context.previous_intent in ("spending", "breakdown"):
        if period or category or categories or merchant:
            start, end = period or (context.previous_start or cycle_start, context.previous_end or today)
            return AssistantQuery(
                intent="spending",
                start=start,
                end=end,
                category=category if (category or categories or merchant) else context.previous_category,
                categories=categories if (category or categories or merchant) else context.previous_categories,
                merchant=merchant if (merchant or category or categories) else context.previous_merchant,
                mode="total",
            )

    if context.previous_intent == "purchase" and amount:
        return AssistantQuery(
            intent="purchase",
            amount=amount,
            item=context.previous_item,
        )

    return q


# ---------------------------------------------------------------------------
# Compréhension par l'IA (formulations inhabituelles) — sortie strictement validée
# ---------------------------------------------------------------------------

def build_ai_prompt(
    question: str,
    today: date,
    cycle_start: date,
    cycle_end: date,
    context: Optional[AssistantConversationContext] = None,
) -> str:
    days = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
    yesterday = (today - timedelta(days=1)).isoformat()
    week_ago = (today - timedelta(days=6)).isoformat()
    in_two_weeks = (today + timedelta(days=14)).isoformat()
    ctx_line = ""
    if context and context.previous_intent and context.previous_intent != "unknown":
        ctx_line = (
            f"\nContexte de la question précédente : intent={context.previous_intent}, "
            f"category={context.previous_category}, start={context.previous_start}, end={context.previous_end}, "
            f"merchant={context.previous_merchant}, item={context.previous_item}.\n"
        )
    return f"""Tu traduis une question sur des finances personnelles en une requête JSON. Tu ne calcules rien.
Aujourd'hui : {today.isoformat()} ({days[today.weekday()]}). Cycle de paie en cours : du {cycle_start.isoformat()} au {cycle_end.isoformat()}.{ctx_line}
Valeurs possibles de "intent" :
- "spending" : argent DÉJÀ dépensé sur une période passée. Champs : start, end, category (optionnel), merchant (optionnel), mode ("total", "average" pour une moyenne par jour, "top" pour la plus grosse dépense).
- "balance" : solde actuel du compte (« combien il me reste », « mon solde »).
- "allowance_today" : combien il est encore possible de dépenser aujourd'hui.
- "daily_target" : combien dépenser par jour pour atteindre un solde à une date. Champs : target_amount (0 si non précisé), target_date (fin du cycle si non précisée), scope ("day", "week", "total").
- "projection" : solde du compte à une date FUTURE. Champ : target_date.
- "purchase" : la personne se demande si elle peut se permettre un achat. Champs : item, amount (en euros).
- "fixed_bills" : questions sur les charges fixes, loyer, factures récurrentes mensuelles.
- "savings_goals" : questions sur les tirelires ou objectifs d'épargne.
- "upcoming_events" : questions sur les sorties ou événements prévus au calendrier.
- "net_worth" : questions sur le patrimoine global, les livrets (Livret A, LDDS, PEL) ou tous les comptes.
- "comparison" : comparaison des dépenses entre ce mois/cycle et le mois dernier. Champ optionnel : category.
- "breakdown" : répartition des dépenses par catégorie (« où part mon argent ? »). Champs optionnels : start, end.
- "unknown" : toute autre question hors sujet.

Catégories autorisées : {", ".join(ALLOWED_CATEGORIES)}. Dates au format AAAA-MM-JJ.

Exemples :
« ça m'a coûté combien les restos hier » -> {{"intent": "spending", "start": "{yesterday}", "end": "{yesterday}", "category": "Dining", "mode": "total"}}
« je claque combien par jour en ce moment » -> {{"intent": "spending", "start": "{week_ago}", "end": "{today.isoformat()}", "mode": "average"}}
« il me reste quoi sur le compte » -> {{"intent": "balance"}}
« je peux encore claquer combien aujourd'hui » -> {{"intent": "allowance_today"}}
« je vais être dans le rouge ? » -> {{"intent": "projection", "target_date": "{cycle_end.isoformat()}"}}
« j'aurai quoi dans deux semaines » -> {{"intent": "projection", "target_date": "{in_two_weeks}"}}
« ça passe si je prends des airpods à 250 » -> {{"intent": "purchase", "item": "airpods", "amount": 250}}
« où part mon fric ce mois-ci » -> {{"intent": "breakdown", "start": "{cycle_start.isoformat()}", "end": "{today.isoformat()}"}}
« quelle heure est-il » -> {{"intent": "unknown"}}

Réponds UNIQUEMENT avec l'objet JSON.
Question : {question.strip()}"""


def _coerce_ai_category(raw_cat: Any) -> Optional[str]:
    if raw_cat in (None, ""):
        return None
    val = str(raw_cat).strip()
    if val in ALLOWED_CATEGORIES:
        return val
    norm = normalize_category(val)
    if norm != "Other" or val.lower() in ("other", "autre", "autres"):
        return norm
    return "__INVALID__"


def validate_ai_query(
    data: Dict[str, Any], today: date, cycle_end: date, cycle_start: Optional[date] = None
) -> Optional[AssistantQuery]:
    """Accepte la sortie du modèle seulement si elle est complète et cohérente."""
    def as_date(value: Any) -> Optional[date]:
        if value in (None, ""):
            return None
        return date.fromisoformat(str(value)[:10])

    try:
        if not isinstance(data, dict):
            return None
        intent = data.get("intent")
        if intent not in INTENTS:
            return None
        if intent in ("unknown", "balance", "allowance_today", "fixed_bills", "savings_goals", "upcoming_events"):
            return AssistantQuery(intent=intent)
        if intent == "net_worth":
            acc_q = str(data.get("account_query") or "").strip() or None
            return AssistantQuery(intent="net_worth", account_query=acc_q)
        if intent == "purchase":
            amount = float(data.get("amount") or 0)
            if amount <= 0:
                return None
            return AssistantQuery(intent="purchase", amount=amount, item=str(data.get("item") or "").strip() or None)

        category = _coerce_ai_category(data.get("category"))
        if category == "__INVALID__":
            return None

        categories: Optional[List[str]] = None
        if isinstance(data.get("categories"), list):
            coerced = [_coerce_ai_category(c) for c in data["categories"]]
            if any(c in (None, "__INVALID__") for c in coerced):
                return None
            categories = [c for c in coerced if c] or None

        if intent == "comparison":
            return AssistantQuery(intent="comparison", category=category, categories=categories)

        if intent == "breakdown":
            default_start = cycle_start or today.replace(day=1)
            start = as_date(data.get("start")) if data.get("start") not in (None, "") else default_start
            end = as_date(data.get("end")) if data.get("end") not in (None, "") else today
            if start is None or end is None or start > end or start > today:
                return None
            return AssistantQuery(intent="breakdown", start=start, end=min(end, today))

        if intent == "spending":
            start, end = as_date(data.get("start")), as_date(data.get("end")) or today
            if start is None or start > end or start > today:
                return None
            mode = data.get("mode") if data.get("mode") in ("total", "average", "top") else "total"
            merchant = str(data.get("merchant") or "").strip().lower() or None
            return AssistantQuery(
                intent="spending",
                start=start,
                end=min(end, today),
                category=category,
                categories=categories,
                merchant=merchant,
                mode=mode,
            )
        target = as_date(data.get("target_date")) or cycle_end
        if target <= today:
            return None
        if intent == "projection":
            return AssistantQuery(intent="projection", target_date=target)
        amount = float(data.get("target_amount") or 0.0)
        if amount < 0:
            return None
        scope = data.get("scope") if data.get("scope") in ("day", "week", "total") else "day"
        return AssistantQuery(intent="daily_target", target_amount=amount, target_date=target, scope=scope)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------
# Réponses (calculées par le moteur, rédigées par des modèles de phrases)
# ---------------------------------------------------------------------------

def eur(value: float) -> str:
    s = f"{abs(value):,.2f}".replace(",", " ").replace(".", ",")
    return f"{'-' if value < 0 else ''}{s} €"


def day_label(d: date, today: date) -> str:
    if d == today:
        return "aujourd'hui"
    if d == today - timedelta(days=1):
        return "hier"
    months = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]
    return f"{'1er' if d.day == 1 else d.day} {months[d.month - 1]}" + (f" {d.year}" if d.year != today.year else "")


def period_label(start: date, end: date, today: date) -> str:
    if start == end:
        return day_label(start, today)
    if end == today:
        return f"depuis le {day_label(start, today)}"
    end_label = day_label(end, today)
    return f"du {day_label(start, today)} {'à' if end_label == 'hier' else 'au'} {end_label}"


def _sentence(text: str) -> str:
    """Termine une phrase par un seul point (les dates abrégées finissent déjà par « . »)."""
    return text if text.endswith((".", "!", "?")) else text + "."


class SpendingResult(BaseModel):
    total: float
    count: int
    ids: List[int]
    top: List[Tuple[str, float]]
    by_category: List[Tuple[str, float]]
    excluded_total: float
    matched_transactions: List[AssistantMatchedTransaction] = []


def compute_spending(db: Session, q: AssistantQuery) -> SpendingResult:
    budget_account_ids = select(models.Account.id).where(models.Account.include_in_budget.is_(True))
    eff_date = budget_date_expr()
    query = db.query(models.Transaction).filter(
        eff_date >= q.start,
        eff_date <= q.end,
        or_(
            models.Transaction.account_id.is_(None),
            models.Transaction.account_id.in_(budget_account_ids),
        ),
    )
    cats = q.category_filter()
    if cats:
        query = query.filter(models.Transaction.category.in_(cats))
    rows = query.order_by(models.Transaction.amount.desc()).all()
    if q.merchant:
        needle = normalize(q.merchant)
        rows = [r for r in rows if needle in normalize(f"{r.clean_merchant} {r.raw_text}")]
    by_cat: Dict[str, float] = {}
    for r in rows:
        by_cat[r.category] = by_cat.get(r.category, 0.0) + float(r.amount)
    matched = [
        AssistantMatchedTransaction(
            id=r.id,
            date=r.date,
            clean_merchant=r.clean_merchant,
            amount=round(float(r.amount), 2),
            category=r.category,
        )
        for r in rows[:8]
    ]
    return SpendingResult(
        total=round(sum(float(r.amount) for r in rows), 2),
        count=len(rows),
        ids=[r.id for r in rows],
        top=[(r.clean_merchant, round(float(r.amount), 2)) for r in rows[:3]],
        by_category=sorted(((c, round(v, 2)) for c, v in by_cat.items()), key=lambda x: -x[1])[:3],
        excluded_total=round(sum(float(r.amount) for r in rows if r.exclude_from_budget), 2),
        matched_transactions=matched,
    )


def spending_value(r: "SpendingResult", q: AssistantQuery) -> float:
    if q.mode == "average":
        return round(r.total / ((q.end - q.start).days + 1), 2)
    if q.mode == "top":
        return r.top[0][1] if r.top else 0.0
    return r.total


def understood_label(q: AssistantQuery, today: date) -> str:
    if q.intent == "spending":
        kind = {"total": "Dépenses", "average": "Dépense moyenne par jour", "top": "Plus grosse dépense"}[q.mode]
        parts = [f"{kind} {period_label(q.start, q.end, today)}"]
        if q.categories:
            parts.append("alimentation (" + " + ".join(CATEGORY_LABELS[c] for c in q.categories) + ")")
        elif q.category:
            parts.append(f"catégorie {CATEGORY_LABELS.get(q.category, q.category)}")
        if q.merchant:
            parts.append(f"chez « {q.merchant} »")
        return " · ".join(parts)
    if q.intent == "projection":
        return f"Solde prévu le {day_label(q.target_date, today)}, à ton rythme actuel"
    if q.intent == "balance":
        return "Solde actuel des comptes du budget"
    if q.intent == "allowance_today":
        return "Ce qu'il te reste à dépenser aujourd'hui"
    if q.intent == "purchase":
        return f"Achat envisagé : {q.item or 'achat'}" + (f" à {eur(q.amount)}" if q.amount else "")
    if q.intent == "fixed_bills":
        return "Charges fixes mensuelles enregistrées"
    if q.intent == "savings_goals":
        return "Avancement de tes tirelires et objectifs d'épargne"
    if q.intent == "upcoming_events":
        return "Sorties et événements prévus au calendrier"
    if q.intent == "net_worth":
        return "Patrimoine total et répartition par compte"
    if q.intent == "comparison":
        cat_lbl = f" ({CATEGORY_LABELS.get(q.category, q.category)})" if q.category else ""
        return f"Comparaison des dépenses avec le cycle précédent{cat_lbl}"
    if q.intent == "breakdown":
        start = q.start or today.replace(day=1)
        end = q.end or today
        return f"Répartition des dépenses par catégorie {period_label(start, end, today)}"
    if q.intent == "daily_target" and q.scope == "week":
        return "Budget pour le reste de la semaine"
    if q.intent == "daily_target" and q.scope == "total":
        return f"Budget total jusqu'au {day_label(q.target_date, today)}"
    if q.intent == "daily_target":
        when = day_label(q.target_date, today)
        if q.target_amount:
            return f"Budget par jour pour avoir {eur(q.target_amount)} le {when}"
        return f"Budget par jour pour tenir jusqu'au {when}"
    return "Question non reconnue"


def spending_answer(r: SpendingResult, q: AssistantQuery, today: date) -> Tuple[str, List[str]]:
    period = period_label(q.start, q.end, today)
    if r.count == 0:
        return _sentence(f"Aucune dépense {period}" + (" pour ce filtre" if (q.category or q.merchant) else "")), []
    days = (q.end - q.start).days + 1
    if q.mode == "average":
        text = _sentence(f"Tu dépenses en moyenne {eur(r.total / days)} par jour {period}")
        return text, [f"{eur(r.total)} au total sur {days} jour{'s' if days > 1 else ''}, en {r.count} opération{'s' if r.count > 1 else ''}."]
    if q.mode == "top":
        name, amount = r.top[0]
        others = [f"{m} ({eur(a)})" for m, a in r.top[1:]]
        return _sentence(f"Ta plus grosse dépense {period} : {name}, {eur(amount)}"), (
            [f"Ensuite : {', '.join(others)}."] if others else []
        )
    text = _sentence(f"Tu as dépensé {eur(r.total)} {period}, en {r.count} opération{'s' if r.count > 1 else ''}")
    details: List[str] = []
    if days > 1:
        details.append(f"Soit {eur(r.total / days)} par jour en moyenne sur {days} jours.")
    if not q.category_filter() and len(r.by_category) > 1:
        details.append(
            "Principaux postes : "
            + ", ".join(f"{CATEGORY_LABELS.get(c, c)} {eur(v)}" for c, v in r.by_category)
            + "."
        )
    if r.count > 1:
        details.append("Plus grosses dépenses : " + ", ".join(f"{m} ({eur(a)})" for m, a in r.top) + ".")
    if r.excluded_total > 0:
        details.append(f"Dont {eur(r.excluded_total)} marqués « hors budget ».")
    return text, details


PURCHASE_VERDICT = {
    "comfortable": "Oui, ça passe sereinement",
    "tight": "Ça passe, mais ce sera serré",
    "danger": "Je te le déconseille pour l'instant",
}


def purchase_answer(check, item: Optional[str]) -> Tuple[str, List[str]]:
    what = f"« {item} » à {eur(check.purchase_amount)}" if item else f"un achat de {eur(check.purchase_amount)}"
    text = _sentence(
        f"{PURCHASE_VERDICT.get(check.verdict, 'Voici l’impact')} : avec {what}, ton budget passerait de "
        f"{eur(check.current_daily_limit)} à {eur(check.new_daily_limit)} par jour pendant "
        f"{check.remaining_days_in_cycle} jours"
    )
    details = [f"Solde après l'achat : {eur(check.bank_balance_after_purchase)}."]
    for g in getattr(check, "goals_impact", [])[:2]:
        if getattr(g, "delay_days", 0) > 0:
            details.append(f"Ta tirelire « {g.goal_name} » serait retardée de {g.delay_days} jours.")
    return text, details


class BudgetContext(BaseModel):
    """Données du budget nécessaires aux projections (fournies par l'API)."""

    balance: float
    monthly_income: float
    savings_target_percent: float
    fixed_bills: float
    payday_day: int


def compute_projection(db: Session, ctx: BudgetContext, target: date, today: date, reserves: float):
    return BudgetEngine.predict_future_balance(
        payload=BalancePredictionRequest(
            current_bank_balance=ctx.balance,
            target_date=target,
            monthly_income=max(ctx.monthly_income, 0.01),
            savings_target_percent=ctx.savings_target_percent,
            fixed_bills=ctx.fixed_bills,
            payday_day=ctx.payday_day,
        ),
        db=db,
        ref_date=today,
        upcoming_event_reserves=reserves,
    )


def projection_answer(pred, target: date, today: date, reserves: float, ctx: BudgetContext) -> Tuple[float, str, List[str]]:
    value = round(pred.projected_balance_real_pace, 2)
    when = day_label(target, today)
    text = _sentence(f"À ton rythme actuel, tu auras environ {eur(value)} le {when}")
    if value < 0:
        text = _sentence(f"Attention : à ton rythme actuel, tu serais à découvert d'environ {eur(-value)} le {when}")
    details = [
        f"Solde aujourd'hui : {eur(ctx.balance)}.",
        f"Rythme de dépense actuel : {eur(pred.real_daily_burn_rate)} par jour sur {pred.days_until_target} jours.",
    ]
    if pred.paydays_crossed:
        net = ctx.monthly_income - ctx.fixed_bills
        details.append(
            f"{pred.paydays_crossed} paie{'s' if pred.paydays_crossed > 1 else ''} d'ici là "
            f"(+{eur(net)} chacune, revenu moins charges fixes)."
        )
    if reserves > 0:
        details.append(f"Sorties prévues au calendrier : {eur(reserves)}.")
    details.append("Estimation : remboursements et dépenses exceptionnelles non prévus ne sont pas inclus.")
    return value, text, details


def daily_target_answer(
    ctx: BudgetContext, q: AssistantQuery, today: date, reserves: float, paydays: int, pace: float,
    dotation: Optional[float] = None,
) -> Tuple[float, str, List[str]]:
    """
    `dotation` : budget du jour du tableau de bord (protège l'épargne). Fourni quand la question ne fixe
    pas d'objectif : c'est alors LA réponse, pour ne pas afficher deux « budgets par jour » différents.
    """
    days = max(1, (q.target_date - today).days + 1)  # aujourd'hui compris
    inflow = paydays * (ctx.monthly_income - ctx.fixed_bills)
    available = ctx.balance + inflow - reserves - (q.target_amount or 0.0)
    when = day_label(q.target_date, today)
    goal = f"avoir {eur(q.target_amount)} le {when}" if q.target_amount else f"tenir jusqu'au {when}"
    details = [
        f"Solde aujourd'hui : {eur(ctx.balance)}, sur {days} jour{'s' if days > 1 else ''} (aujourd'hui compris).",
    ]
    if inflow:
        details.append(f"{paydays} paie{'s' if paydays > 1 else ''} d'ici là : +{eur(inflow)} (revenu moins charges fixes).")
    if reserves > 0:
        details.append(f"Sorties prévues au calendrier : {eur(reserves)}.")
    if available <= 0:
        text = (
            f"Ce n'est pas possible : pour {goal}, il manque déjà {eur(-available)}, "
            "même sans aucune dépense."
        )
        return 0.0, text, details
    daily = round(available / days, 2)
    if dotation is not None:
        details.append(f"Pour finir le cycle à 0 €, sans rien épargner : {eur(daily)} par jour.")
        daily, goal = round(dotation, 2), "respecter ton budget en protégeant ton épargne"
    if q.scope == "week":
        week_days = min((6 - today.weekday()), (q.target_date - today).days) + 1
        total = round(daily * week_days, 2)
        text = _sentence(
            f"D'ici dimanche ({week_days} jour{'s' if week_days > 1 else ''}), tu peux dépenser {eur(total)}, "
            f"soit {eur(daily)} par jour pour {goal}"
        )
        return total, text, details
    if q.scope == "total":
        total = round(daily * days, 2)
        return total, _sentence(f"Pour {goal}, tu peux dépenser {eur(total)} au total, soit {eur(daily)} par jour"), details
    if dotation is not None:
        text = _sentence(f"Ton budget est de {eur(daily)} par jour jusqu'à la paie, épargne protégée")
        if pace > 0:
            verdict = "c'est dans tes habitudes" if pace <= daily else f"il faut ralentir de {eur(pace - daily)} par jour"
            details.insert(0, f"Ton rythme actuel est de {eur(pace)} par jour : {verdict}.")
        return daily, text, details
    text = _sentence(f"Pour {goal}, tu peux dépenser {eur(daily)} par jour")
    if pace > 0:
        verdict = "c'est dans tes habitudes" if pace <= daily else f"il faut ralentir de {eur(pace - daily)} par jour"
        details.append(f"Ton rythme actuel est de {eur(pace)} par jour : {verdict}.")
    return daily, text, details


def fixed_bills_answer(db: Session, fallback_fixed_total: float) -> Tuple[float, str, List[str]]:
    bills = (
        db.query(models.FixedBill)
        .filter(models.FixedBill.is_active.is_(True))
        .order_by(models.FixedBill.amount.desc())
        .all()
    )
    if not bills:
        total = round(float(fallback_fixed_total or 0.0), 2)
        if total > 0:
            return (
                total,
                _sentence(f"Tes charges fixes sont évaluées à {eur(total)} par mois dans tes paramètres"),
                ["Aucune charge détaillée n'est encore enregistrée dans la liste des charges fixes."],
            )
        return 0.0, "Tu n'as aucune charge fixe active enregistrée pour le moment.", []
    total = round(sum(float(b.amount) for b in bills), 2)
    text = _sentence(
        f"Tes charges fixes actives s'élèvent à {eur(total)} par mois ({len(bills)} charge{'s' if len(bills) > 1 else ''})"
    )
    details = [f"{b.name} : {eur(float(b.amount))} ({CATEGORY_LABELS.get(b.category, b.category)})." for b in bills[:6]]
    return total, text, details


def savings_goals_answer(db: Session) -> Tuple[float, str, List[str]]:
    goals = db.query(models.SavingsGoal).order_by(models.SavingsGoal.id.asc()).all()
    if not goals:
        return 0.0, "Tu n'as encore créé aucune tirelire dans l'onglet Objectifs.", []
    total_saved = round(sum(float(g.current_saved) for g in goals), 2)
    total_target = round(sum(float(g.target_amount) for g in goals), 2)
    pct = round((total_saved / total_target) * 100, 1) if total_target > 0 else 0.0
    text = _sentence(
        f"Tu as mis de côté {eur(total_saved)} sur {eur(total_target)} au total ({pct} % de tes {len(goals)} tirelire{'s' if len(goals) > 1 else ''})"
    )
    details = []
    for g in goals[:6]:
        g_pct = round((float(g.current_saved) / float(g.target_amount)) * 100, 1) if g.target_amount > 0 else 0.0
        rem = max(0.0, float(g.target_amount) - float(g.current_saved))
        details.append(f"{g.name} : {eur(float(g.current_saved))} / {eur(float(g.target_amount))} ({g_pct} %, reste {eur(rem)}).")
    return total_saved, text, details


def upcoming_events_answer(
    db: Session, today: date, cycle_end: date
) -> Tuple[float, str, List[str]]:
    horizon = max(cycle_end, today + timedelta(days=30))
    events = (
        db.query(models.CalendarEvent)
        .filter(models.CalendarEvent.date >= today, models.CalendarEvent.date <= horizon)
        .order_by(models.CalendarEvent.date.asc())
        .all()
    )
    if not events:
        return 0.0, _sentence(f"Aucune sortie payante n'est prévue au calendrier d'ici le {day_label(horizon, today)}"), []
    total = round(sum(float(e.estimated_cost) for e in events), 2)
    text = _sentence(
        f"Tu as {len(events)} événement{'s' if len(events) > 1 else ''} prévu{'s' if len(events) > 1 else ''} au calendrier pour un total estimé à {eur(total)}"
    )
    details = [f"{day_label(e.date, today).capitalize()} — {e.title} : {eur(float(e.estimated_cost))}." for e in events[:6]]
    return total, text, details


def net_worth_answer(db: Session, account_query: Optional[str] = None) -> Tuple[float, str, List[str]]:
    accounts = (
        db.query(models.Account)
        .filter(models.Account.is_archived.is_(False))
        .order_by(models.Account.id.asc())
        .all()
    )
    if not accounts:
        return 0.0, "Aucun compte actif n'est configuré.", []
    if account_query:
        needle = normalize(account_query).replace(" ", "")
        matching = [
            a for a in accounts
            if needle in normalize(a.name).replace(" ", "") or needle in normalize(a.type).replace("_", "")
        ]
        if matching:
            sub = round(sum(float(a.balance) for a in matching), 2)
            names = ", ".join(a.name for a in matching)
            details = [f"{a.name} : {eur(float(a.balance))}." for a in matching]
            return sub, _sentence(f"Tu as {eur(sub)} sur {names}"), details

    total = round(sum(float(a.balance) for a in accounts), 2)
    budget_bal = round(sum(float(a.balance) for a in accounts if a.include_in_budget), 2)
    savings_bal = round(total - budget_bal, 2)
    text = _sentence(f"Ton patrimoine total s'élève à {eur(total)} sur {len(accounts)} compte{'s' if len(accounts) > 1 else ''}")
    details = [
        f"Comptes du budget quotidien : {eur(budget_bal)}.",
        f"Épargne et placements hors budget : {eur(savings_bal)}.",
    ]
    for a in accounts[:6]:
        details.append(f"{a.name} : {eur(float(a.balance))}.")
    return total, text, details


def comparison_answer(
    db: Session, q: AssistantQuery, today: date, cycle_start: date, payday_day: int
) -> Tuple[float, str, List[str]]:
    prev_ref = cycle_start - timedelta(days=1)
    prev_start, prev_end = BudgetEngine.get_payday_cycle_bounds(prev_ref, payday_day)
    cur_q = AssistantQuery(
        intent="spending", start=cycle_start, end=today, category=q.category, categories=q.categories
    )
    prev_q = AssistantQuery(
        intent="spending", start=prev_start, end=prev_end, category=q.category, categories=q.categories
    )
    cur_res = compute_spending(db, cur_q)
    prev_res = compute_spending(db, prev_q)
    diff = round(cur_res.total - prev_res.total, 2)
    cat_label = f" en {CATEGORY_LABELS.get(q.category, q.category)}" if q.category else ""
    if prev_res.total == 0:
        text = _sentence(
            f"Tu as dépensé {eur(cur_res.total)}{cat_label} sur ce cycle (aucune dépense enregistrée sur le cycle précédent)"
        )
    elif diff > 0:
        pct = round((diff / prev_res.total) * 100, 1)
        text = _sentence(
            f"Tu as dépensé {eur(cur_res.total)}{cat_label} sur ce cycle, soit {eur(diff)} de plus (+{pct} %) que le cycle précédent ({eur(prev_res.total)})"
        )
    elif diff < 0:
        pct = round((abs(diff) / prev_res.total) * 100, 1)
        text = _sentence(
            f"Tu as dépensé {eur(cur_res.total)}{cat_label} sur ce cycle, soit {eur(abs(diff))} de moins (-{pct} %) que le cycle précédent ({eur(prev_res.total)})"
        )
    else:
        text = _sentence(f"Tes dépenses{cat_label} sont identiques au cycle précédent ({eur(cur_res.total)})")
    details = [
        f"Cycle en cours ({period_label(cycle_start, today, today)}) : {eur(cur_res.total)} en {cur_res.count} opération{'s' if cur_res.count > 1 else ''}.",
        f"Cycle précédent ({period_label(prev_start, prev_end, today)}) : {eur(prev_res.total)} en {prev_res.count} opération{'s' if prev_res.count > 1 else ''}.",
    ]
    return cur_res.total, text, details


def breakdown_answer(
    db: Session, q: AssistantQuery, today: date, cycle_start: date
) -> Tuple[float, str, List[str], SpendingResult]:
    start = q.start or cycle_start
    end = q.end or today
    sp_q = AssistantQuery(intent="spending", start=start, end=end)
    res = compute_spending(db, sp_q)
    period = period_label(start, end, today)
    if res.count == 0:
        return 0.0, _sentence(f"Aucune dépense enregistrée {period}"), [], res
    # Calcul complet de toutes les catégories
    budget_account_ids = select(models.Account.id).where(models.Account.include_in_budget.is_(True))
    eff_date = budget_date_expr()
    rows = (
        db.query(models.Transaction)
        .filter(
            eff_date >= start,
            eff_date <= end,
            or_(
                models.Transaction.account_id.is_(None),
                models.Transaction.account_id.in_(budget_account_ids),
            ),
        )
        .all()
    )
    by_cat: Dict[str, float] = {}
    for r in rows:
        by_cat[r.category] = by_cat.get(r.category, 0.0) + float(r.amount)
    ranked = sorted(((c, round(v, 2)) for c, v in by_cat.items()), key=lambda x: -x[1])
    top_cat, top_val = ranked[0]
    top_pct = round((top_val / res.total) * 100, 1) if res.total > 0 else 0.0
    text = _sentence(
        f"Sur un total de {eur(res.total)} {period}, ton premier poste est « {CATEGORY_LABELS.get(top_cat, top_cat)} » avec {eur(top_val)} ({top_pct} %)"
    )
    details = [
        f"{CATEGORY_LABELS.get(cat, cat).capitalize()} : {eur(val)} ({round((val / res.total) * 100, 1) if res.total > 0 else 0.0} %)."
        for cat, val in ranked[:6]
    ]
    return res.total, text, details, res


def _next_weekday_date(t: str, today: date) -> Optional[date]:
    if "demain" in t:
        return today + timedelta(days=1)
    if "apres-demain" in t or "apres demain" in t:
        return today + timedelta(days=2)
    m = re.search(rf"\b({WEEKDAY_RE})\b", t)
    if m:
        target_wd = WEEKDAYS[m.group(1)]
        ahead = (target_wd - today.weekday()) % 7
        return today + timedelta(days=ahead if ahead > 0 else 7)
    return None


def parse_action_request(
    text: str, today: date, cycle_end: date
) -> Optional[Tuple[float, AssistantProposedAction]]:
    """
    Reconnaît une demande d'action explicite en langage naturel (créer une tirelire,
    ajouter une charge fixe, planifier une sortie au calendrier, enregistrer une dépense).
    Ne modifie JAMAIS la base directement : retourne une proposition à confirmer par clic.
    """
    t = normalize(text)
    amt = _amount(t)

    # 1. Créer une tirelire / un objectif d'épargne
    if re.search(r"\b(cree|creer|ajoute|ajouter|ouvre|ouvrir)\b.*\b(tirelire|objectif|cagnotte)\b", t) and amt:
        cleaned = re.sub(r"^.*?\b(tirelire|objectif(?: d'epargne)?|cagnotte)\b\s*(?:pour|de|appelee)?\s*", "", text, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*(?:de|a|pour)?\s*\d[\d\s.,]*\s*(?:k|€|euros?|eur|balles)?.*$", "", cleaned, flags=re.IGNORECASE).strip(" «»\"?.!")
        goal_name = cleaned.capitalize() if cleaned else "Nouvel objectif"
        return amt, AssistantProposedAction(
            kind="add_savings_goal",
            button_label=f"Créer la tirelire « {goal_name} » ({eur(amt)})",
            summary=f"Création de la tirelire « {goal_name} » avec un objectif de {eur(amt)}",
            payload={"name": goal_name, "target_amount": round(amt, 2), "current_saved": 0.0},
        )

    # 2. Ajouter une charge fixe
    if re.search(r"\b(ajoute|ajouter|enregistre|enregistrer|mets|mettre)\b.*\b(charges? fixes?|abonnement fixe)\b", t) and amt:
        cat = _category(t) or "Subscriptions"
        cleaned = re.sub(r"\b(ajoute|ajouter|enregistre|enregistrer|mets|mettre|dans|mes|en|comme|charges? fixes?|abonnement fixe)\b", " ", text, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*(?:a|de|pour)?\s*\d[\d\s.,]*\s*(?:k|€|euros?|eur|balles)?(?:\s*/\s*mois|\s*par mois)?", " ", cleaned, flags=re.IGNORECASE)
        bill_name = " ".join(cleaned.split()).strip(" «»\"?.!-") or "Charge fixe"
        return amt, AssistantProposedAction(
            kind="add_fixed_bill",
            button_label=f"Ajouter la charge fixe « {bill_name} » ({eur(amt)}/mois)",
            summary=f"Ajout de « {bill_name} » ({eur(amt)}/mois) dans les charges fixes",
            payload={"name": bill_name, "amount": round(amt, 2), "category": cat, "is_active": True},
        )

    # 3. Ajouter un événement au calendrier
    if re.search(r"\b(ajoute|ajouter|prevois|prevoir|planifie|planifier)\b.*\b(calendrier|agenda|sortie|evenement)\b", t) or (
        re.search(r"^(prevois|planifie)\b", t) and amt
    ):
        ev_date = _future_date(t, today, cycle_end) or _next_weekday_date(t, today) or (today + timedelta(days=1))
        cost_val = round(amt, 2) if amt else 0.0
        cleaned = re.sub(
            r"\b(ajoute|ajouter|prevois|prevoir|planifie|planifier|au|dans|le|mon|calendrier|agenda|un|une|evenement|sortie)\b",
            " ",
            text,
            flags=re.IGNORECASE,
        )
        cleaned = re.sub(r"\s*(?:a|de|pour)?\s*\d[\d\s.,]*\s*(?:k|€|euros?|eur|balles)\b", " ", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(rf"\b(demain|apres-demain|{WEEKDAY_RE})\b", " ", cleaned, flags=re.IGNORECASE)
        ev_title = " ".join(cleaned.split()).strip(" «»\"?.!-").capitalize() or "Sortie prévue"
        return cost_val, AssistantProposedAction(
            kind="add_calendar_event",
            button_label=f"Ajouter « {ev_title} » le {day_label(ev_date, today)} ({eur(cost_val)})",
            summary=f"Événement « {ev_title} » le {day_label(ev_date, today)} (coût estimé : {eur(cost_val)})",
            payload={"title": ev_title, "date": ev_date.isoformat(), "estimated_cost": cost_val},
        )

    # 4. Enregistrer une dépense directe (« Ajoute une dépense de 18 € chez Paul »)
    if re.match(r"^(ajoute|ajouter|enregistre|enregistrer|note)\b", t) and amt:
        body = re.sub(r"^(ajoute|ajouter|enregistre|enregistrer|note)\s+(une\s+depense\s+(de\s+)?)?", "", text.strip(), flags=re.IGNORECASE).strip(" ?.!")
        return amt, AssistantProposedAction(
            kind="add_expense",
            button_label=f"Enregistrer la dépense ({eur(amt)})",
            summary=f"Nouvelle dépense : {body}",
            payload={"raw_text": body},
        )

    return None


