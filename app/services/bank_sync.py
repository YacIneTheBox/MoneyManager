"""
Synchronisation bancaire Open Banking (DSP2) — fournisseur Enable Banking.

Flux :
1. GET  /aspsps                -> liste des banques d'un pays
2. POST /auth                  -> URL d'autorisation : l'utilisateur s'authentifie CHEZ SA BANQUE
                                  (aucun identifiant bancaire ne transite par Aura Money)
3. Redirection vers redirect_url?code=...&state=...
4. POST /sessions {code}       -> session_id + comptes autorisés
5. GET  /accounts/{uid}/balances et /transactions (pagination par continuation_key)

Authentification API : JWT RS256 signé avec la clé privée de l'application (kid = application id).
"""
import hashlib
import time
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

import httpx
import jwt

ENABLE_BANKING_API = "https://api.enablebanking.com"
DEFAULT_CONSENT_DAYS = 90
INITIAL_HISTORY_DAYS = 90
# Ordre de préférence des soldes renvoyés par la banque
BALANCE_TYPE_PRIORITY = ("CLBD", "ITBD", "ITAV", "CLAV", "XPCD", "OPBD", "PRCD")
SAVINGS_CASH_TYPES = {"SVGS", "LLSV", "ONDP", "MOMA"}


class BankProviderError(RuntimeError):
    """Erreur affichable à l'utilisateur (configuration, consentement expiré, refus de la banque)."""


def _extract_error_detail(resp: httpx.Response) -> str:
    """Extrait un détail d'erreur lisible depuis la réponse Enable Banking sans fuite de secret."""
    try:
        body = resp.json()
        if isinstance(body, dict):
            err = body.get("error")
            nested = err.get("message") if isinstance(err, dict) else err
            detail = body.get("message") or body.get("detail") or body.get("error_description") or nested or ""
            return str(detail).strip()[:220]
    except Exception:
        pass
    text = (resp.text or "").strip()
    if text and "<html" not in text.lower():
        return text[:180]
    return ""


class EnableBankingClient:
    def __init__(self, app_id: str, private_key_pem: str, base_url: str = ENABLE_BANKING_API, timeout: float = 30.0):
        if not app_id or not private_key_pem:
            raise BankProviderError("Synchronisation bancaire non configurée (identifiant d'application et clé privée).")
        self.app_id = app_id.strip()
        self.private_key_pem = private_key_pem.strip()
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def _token(self) -> str:
        now = int(time.time())
        try:
            return jwt.encode(
                {"iss": "enablebanking.com", "aud": "api.enablebanking.com", "iat": now, "exp": now + 3600},
                self.private_key_pem,
                algorithm="RS256",
                headers={"kid": self.app_id},
            )
        except Exception as e:  # clé PEM invalide
            raise BankProviderError(f"Clé privée Enable Banking invalide : {type(e).__name__}") from e

    async def _request(self, method: str, path: str, **kwargs) -> Dict[str, Any]:
        headers = {"Authorization": f"Bearer {self._token()}"}
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.request(method, f"{self.base_url}{path}", headers=headers, **kwargs)
        detail = _extract_error_detail(resp) if resp.status_code >= 400 else ""
        suffix = f" ({detail})" if detail else ""
        if resp.status_code in (401, 403):
            raise BankProviderError(
                "Accès refusé par Enable Banking : vérifiez l'identifiant d'application, la clé privée "
                f"ou renouvelez le consentement bancaire{suffix}."
            )
        if resp.status_code == 404:
            raise BankProviderError(f"Ressource bancaire introuvable (session expirée ou compte retiré){suffix}.")
        if resp.status_code == 429:
            raise BankProviderError(
                f"Limite de requêtes de la banque atteinte (DSP2 : 4 accès/jour). Réessayez plus tard{suffix}."
            )
        if resp.status_code >= 400:
            raise BankProviderError(f"Erreur Enable Banking {resp.status_code}{suffix}".strip())
        if not resp.content:
            return {}
        return resp.json()

    async def test_connection(self, country: str = "FR") -> Dict[str, Any]:
        institutions = await self.list_institutions(country)
        return {"ok": True, "institutions_count": len(institutions)}

    async def list_institutions(self, country: str) -> List[Dict[str, Any]]:
        data = await self._request("GET", "/aspsps", params={"country": country.upper(), "psu_type": "personal"})
        return [
            {
                "name": a.get("name"),
                "country": a.get("country"),
                "logo": a.get("logo"),
                "max_consent_days": int(a["maximum_consent_validity"]) // 86400
                if a.get("maximum_consent_validity")
                else None,
            }
            for a in data.get("aspsps", [])
            if a.get("name")
        ]

    async def start_authorization(
        self, aspsp_name: str, country: str, redirect_url: str, state: str, valid_until: datetime
    ) -> Dict[str, Any]:
        return await self._request(
            "POST",
            "/auth",
            json={
                "access": {"valid_until": valid_until.astimezone(timezone.utc).isoformat()},
                "aspsp": {"name": aspsp_name, "country": country.upper()},
                "state": state,
                "redirect_url": redirect_url,
                "psu_type": "personal",
            },
        )

    async def create_session(self, code: str) -> Dict[str, Any]:
        return await self._request("POST", "/sessions", json={"code": code})

    async def delete_session(self, session_id: str) -> None:
        await self._request("DELETE", f"/sessions/{session_id}")

    async def get_balances(self, account_uid: str) -> List[Dict[str, Any]]:
        return (await self._request("GET", f"/accounts/{account_uid}/balances")).get("balances", [])

    async def get_transactions(self, account_uid: str, date_from: date, max_pages: int = 20) -> List[Dict[str, Any]]:
        params: Dict[str, Any] = {"date_from": date_from.isoformat()}
        results: List[Dict[str, Any]] = []
        for _ in range(max_pages):
            data = await self._request("GET", f"/accounts/{account_uid}/transactions", params=params)
            results.extend(data.get("transactions", []))
            key = data.get("continuation_key")
            if not key:
                break
            params = {"date_from": date_from.isoformat(), "continuation_key": key}
        return results


# ---------------------------------------------------------------------------
# Normalisation des données bancaires (fonctions pures, testables)
# ---------------------------------------------------------------------------

def _to_float(value: Any) -> Optional[float]:
    try:
        return float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None


def pick_balance(balances: List[Dict[str, Any]]) -> Optional[float]:
    """Choisit le solde le plus pertinent (comptabilisé de clôture > disponible > prévisionnel)."""
    by_type = {}
    for b in balances:
        amount = _to_float((b.get("balance_amount") or {}).get("amount"))
        if amount is not None:
            by_type.setdefault(b.get("balance_type"), amount)
    for t in BALANCE_TYPE_PRIORITY:
        if t in by_type:
            return round(by_type[t], 2)
    return round(next(iter(by_type.values())), 2) if by_type else None


def _parse_date(value: Any) -> Optional[date]:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def normalize_transaction(tx: Dict[str, Any], include_pending: bool = False) -> Optional[Dict[str, Any]]:
    """
    Convertit une transaction Enable Banking en élément interne.
    Retourne None pour les opérations en attente (sauf include_pending=True) ou sans montant exploitable.
    amount > 0 = dépense (débit), amount < 0 = entrée d'argent (crédit).
    """
    status = str(tx.get("status") or "BOOK").upper()
    allowed_statuses = ("BOOK", "PDNG") if include_pending else ("BOOK",)
    if status not in allowed_statuses:
        return None  # en attente : elle reviendra comptabilisée avec un identifiant stable
    is_pending = status == "PDNG"
    raw_amount = _to_float((tx.get("transaction_amount") or {}).get("amount"))
    if raw_amount is None or raw_amount == 0:
        return None
    is_debit = (tx.get("credit_debit_indicator") or ("DBIT" if raw_amount < 0 else "CRDT")) == "DBIT"
    amount = abs(raw_amount) if is_debit else -abs(raw_amount)

    tx_date = (
        _parse_date(tx.get("booking_date"))
        or _parse_date(tx.get("transaction_date"))
        or _parse_date(tx.get("value_date"))
        or date.today()
    )
    remittance = " ".join(str(r) for r in (tx.get("remittance_information") or []) if r).strip()
    counterparty = ((tx.get("creditor") if is_debit else tx.get("debtor")) or {}).get("name") or ""
    raw_text = " ".join(p for p in (remittance, counterparty) if p).strip() or "Opération bancaire"

    external_id = tx.get("entry_reference") or tx.get("transaction_id")
    if not external_id:
        fingerprint = f"{tx_date.isoformat()}|{raw_amount}|{raw_text}"
        external_id = "h:" + hashlib.sha256(fingerprint.encode("utf-8")).hexdigest()[:32]
    else:
        external_id = str(external_id)

    if is_pending and not external_id.startswith("pdng:"):
        external_id = f"pdng:{external_id}"

    return {
        "external_id": external_id,
        "date": tx_date,
        "amount": round(amount, 2),
        "raw_text": raw_text[:300],
        "counterparty": counterparty.strip(),
        "is_pending": is_pending,
    }


def describe_bank_account(acc: Dict[str, Any]) -> Dict[str, Any]:
    """Nom lisible et type interne d'un compte renvoyé par la session."""
    iban = ((acc.get("account_id") or {}).get("iban") or "").replace(" ", "")
    label = acc.get("name") or acc.get("product") or acc.get("details") or "Compte bancaire"
    if iban:
        label = f"{label} ••{iban[-4:]}"
    cash_type = (acc.get("cash_account_type") or "").upper()
    return {
        "uid": acc.get("uid"),
        "name": label[:80],
        "type": "savings" if cash_type in SAVINGS_CASH_TYPES else "checking",
        "currency": (acc.get("currency") or "EUR")[:3].upper(),
    }


def consent_expiry(days: int = DEFAULT_CONSENT_DAYS) -> datetime:
    return datetime.now(timezone.utc) + timedelta(days=days)
