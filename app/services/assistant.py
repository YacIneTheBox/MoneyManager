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
from sqlalchemy.orm import Session

from app import models
from app.schemas import ALLOWED_CATEGORIES, BalancePredictionRequest
from app.services.calculator import BudgetEngine

Intent = Literal[
    "spending",          # dépenses passées (total, moyenne ou plus grosse dépense)
    "balance",           # solde actuel
    "allowance_today",   # ce qu'il reste à dépenser aujourd'hui (même chiffre que le tableau de bord)
    "daily_target",      # budget par jour (ou par semaine / au total) pour atteindre un solde
    "projection",        # solde futur au rythme actuel
    "purchase",          # « est-ce que je peux m'acheter X à N € ? »
    "unknown",
]
INTENTS = ("spending", "balance", "allowance_today", "daily_target", "projection", "purchase", "unknown")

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

    def category_filter(self) -> Optional[List[str]]:
        return self.categories or ([self.category] if self.category else None)


SUGGESTIONS = [
    "Combien il me reste ?",
    "Combien je peux dépenser aujourd'hui ?",
    "Combien j'ai dépensé ce mois-ci ?",
    "Combien j'aurai à la fin du mois à ce rythme ?",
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


def parse_question_rules(text: str, today: date, cycle_start: date, cycle_end: date) -> AssistantQuery:
    """
    Règles testées sur des formulations réelles. Ordre : de l'intention la plus spécifique à la plus
    générale, pour ne jamais répondre « à côté » (ex. « m'acheter » n'est pas une dépense passée).
    En cas de doute, renvoie « unknown » : l'IA prend alors le relais.
    """
    t = normalize(text)
    asks_amount = bool(re.search(r"\b(combien|cb|quel|quelle|quoi|montant|total)\b", t))
    per_day = bool(re.search(r"par jour|/ ?jour|quotidien", t))
    average = bool(re.search(r"\bmoyenne\b", t))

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


# ---------------------------------------------------------------------------
# Compréhension par l'IA (formulations inhabituelles) — sortie strictement validée
# ---------------------------------------------------------------------------

def build_ai_prompt(question: str, today: date, cycle_start: date, cycle_end: date) -> str:
    days = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
    yesterday = (today - timedelta(days=1)).isoformat()
    week_ago = (today - timedelta(days=6)).isoformat()
    in_two_weeks = (today + timedelta(days=14)).isoformat()
    return f"""Tu traduis une question sur des finances personnelles en une requête JSON. Tu ne calcules rien.
Aujourd'hui : {today.isoformat()} ({days[today.weekday()]}). Cycle de paie en cours : du {cycle_start.isoformat()} au {cycle_end.isoformat()}.

Valeurs possibles de "intent" :
- "spending" : argent DÉJÀ dépensé sur une période passée. Champs : start, end, category (optionnel), merchant (optionnel), mode ("total", "average" pour une moyenne par jour, "top" pour la plus grosse dépense).
- "balance" : solde actuel du compte (« combien il me reste », « mon solde »).
- "allowance_today" : combien il est encore possible de dépenser aujourd'hui.
- "daily_target" : combien dépenser par jour pour atteindre un solde à une date. Champs : target_amount (0 si non précisé), target_date (fin du cycle si non précisée).
- "projection" : solde du compte à une date FUTURE. Champ : target_date.
- "purchase" : la personne se demande si elle peut se permettre un achat. Champs : item, amount (en euros).
- "unknown" : toute autre question.

Catégories autorisées : {", ".join(ALLOWED_CATEGORIES)}. Dates au format AAAA-MM-JJ.

Exemples :
« ça m'a coûté combien les restos hier » -> {{"intent": "spending", "start": "{yesterday}", "end": "{yesterday}", "category": "Dining", "mode": "total"}}
« je claque combien par jour en ce moment » -> {{"intent": "spending", "start": "{week_ago}", "end": "{today.isoformat()}", "mode": "average"}}
« il me reste quoi sur le compte » -> {{"intent": "balance"}}
« je peux encore claquer combien aujourd'hui » -> {{"intent": "allowance_today"}}
« je vais être dans le rouge ? » -> {{"intent": "projection", "target_date": "{cycle_end.isoformat()}"}}
« j'aurai quoi dans deux semaines » -> {{"intent": "projection", "target_date": "{in_two_weeks}"}}
« ça passe si je prends des airpods à 250 » -> {{"intent": "purchase", "item": "airpods", "amount": 250}}
« quelle heure est-il » -> {{"intent": "unknown"}}

Réponds UNIQUEMENT avec l'objet JSON.
Question : {question.strip()}"""


def validate_ai_query(data: Dict[str, Any], today: date, cycle_end: date) -> Optional[AssistantQuery]:
    """Accepte la sortie du modèle seulement si elle est complète et cohérente."""
    def as_date(value: Any) -> Optional[date]:
        if value in (None, ""):
            return None
        return date.fromisoformat(str(value))

    try:
        intent = data.get("intent")
        if intent not in INTENTS:
            return None
        if intent in ("unknown", "balance", "allowance_today"):
            return AssistantQuery(intent=intent)
        if intent == "purchase":
            amount = float(data.get("amount") or 0)
            if amount <= 0:
                return None
            return AssistantQuery(intent="purchase", amount=amount, item=str(data.get("item") or "").strip() or None)
        category = data.get("category") or None
        if category is not None and category not in ALLOWED_CATEGORIES:
            return None
        if intent == "spending":
            start, end = as_date(data.get("start")), as_date(data.get("end")) or today
            if start is None or start > end or start > today:
                return None
            mode = data.get("mode") if data.get("mode") in ("total", "average", "top") else "total"
            merchant = str(data.get("merchant") or "").strip().lower() or None
            return AssistantQuery(
                intent="spending", start=start, end=min(end, today), category=category, merchant=merchant, mode=mode
            )
        target = as_date(data.get("target_date")) or cycle_end
        if target <= today:
            return None
        if intent == "projection":
            return AssistantQuery(intent="projection", target_date=target)
        amount = float(data.get("target_amount") or 0.0)
        if amount < 0:
            return None
        return AssistantQuery(intent="daily_target", target_amount=amount, target_date=target)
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


def compute_spending(db: Session, q: AssistantQuery) -> SpendingResult:
    query = db.query(models.Transaction).filter(
        models.Transaction.date >= q.start, models.Transaction.date <= q.end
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
    return SpendingResult(
        total=round(sum(float(r.amount) for r in rows), 2),
        count=len(rows),
        ids=[r.id for r in rows],
        top=[(r.clean_merchant, round(float(r.amount), 2)) for r in rows[:3]],
        by_category=sorted(((c, round(v, 2)) for c, v in by_cat.items()), key=lambda x: -x[1])[:3],
        excluded_total=round(sum(float(r.amount) for r in rows if r.exclude_from_budget), 2),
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
