"""
Routeur de sauvegarde, d'export (CSV / JSON / sauvegarde chiffrée portable AES-256-GCM)
et de diagnostic de la clé SQLCipher.
"""
import base64
import csv
from datetime import date, datetime, timezone
import hashlib
import io
import json
import os
import secrets
from pathlib import Path
from typing import Any, Dict

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app import db_crypto, models
from app.database import DB_ENCRYPTION_ENABLED, get_db
from app.schemas import (
    BackupRestoreResponse,
    EncryptedBackupRequest,
    EncryptedBackupRestoreRequest,
    EncryptionKeyInfoResponse,
    extract_tags_from_text,
    normalize_category,
    normalize_weekly_budget_category,
)
from app.services.auth_service import PBKDF2_ITERATIONS

router = APIRouter(prefix="/backup", tags=["backup"])


def _derive_aes_key(password: str, salt: bytes, iterations: int = PBKDF2_ITERATIONS) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations, dklen=32)


def _build_export_payload(db: Session) -> Dict[str, Any]:
    import app.main as _main

    settings_row = _main._get_or_create_settings(db)
    accounts = db.query(models.Account).order_by(models.Account.id.asc()).all()
    transactions = db.query(models.Transaction).order_by(models.Transaction.date.asc(), models.Transaction.id.asc()).all()
    transfers = db.query(models.AccountTransfer).order_by(models.AccountTransfer.date.asc(), models.AccountTransfer.id.asc()).all()
    fixed_bills = db.query(models.FixedBill).order_by(models.FixedBill.id.asc()).all()
    savings_goals = db.query(models.SavingsGoal).order_by(models.SavingsGoal.id.asc()).all()
    calendar_events = db.query(models.CalendarEvent).order_by(models.CalendarEvent.date.asc(), models.CalendarEvent.id.asc()).all()
    merchant_rules = db.query(models.MerchantRule).order_by(models.MerchantRule.id.asc()).all()
    category_budgets = db.query(models.CategoryBudget).order_by(models.CategoryBudget.category.asc()).all()
    weekly_budgets = db.query(models.WeeklyBudget).order_by(models.WeeklyBudget.id.asc()).all()
    meal_plan_entries = (
        db.query(models.MealPlanEntry)
        .order_by(models.MealPlanEntry.week_start.asc(), models.MealPlanEntry.day_of_week.asc(), models.MealPlanEntry.slot.asc())
        .all()
    )
    weekly_shopping_items = (
        db.query(models.WeeklyShoppingItem)
        .order_by(models.WeeklyShoppingItem.week_start.asc(), models.WeeklyShoppingItem.id.asc())
        .all()
    )

    return {
        "schema_version": "1.1.0",
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "settings": {
            "current_bank_balance": settings_row.current_bank_balance,
            "monthly_income": settings_row.monthly_income,
            "savings_target_percent": settings_row.savings_target_percent,
            "fixed_bills": settings_row.fixed_bills,
            "payday_day": settings_row.payday_day,
            "rollover_mode": settings_row.rollover_mode,
            "round_up_savings_enabled": bool(settings_row.round_up_savings_enabled),
            "onboarding_completed": bool(getattr(settings_row, "onboarding_completed", False)),
            "auto_lock_minutes": int(getattr(settings_row, "auto_lock_minutes", 15) or 0),
            "preferred_llm_model": settings_row.preferred_llm_model,
            "preferred_vision_model": settings_row.preferred_vision_model,
        },
        "accounts": [
            {
                "id": a.id,
                "name": a.name,
                "type": a.type,
                "institution": a.institution,
                "balance": a.balance,
                "currency": a.currency,
                "include_in_budget": a.include_in_budget,
                "is_primary": a.is_primary,
                "is_archived": a.is_archived,
            }
            for a in accounts
        ],
        "transactions": [
            {
                "date": t.date.isoformat(),
                "raw_text": t.raw_text,
                "clean_merchant": t.clean_merchant,
                "amount": t.amount,
                "category": t.category,
                "is_recurring": t.is_recurring,
                "account_id": t.account_id,
                "exclude_from_budget": bool(t.exclude_from_budget),
                "budget_date": t.budget_date.isoformat() if t.budget_date else None,
            }
            for t in transactions
        ],
        "transfers": [
            {
                "date": tr.date.isoformat(),
                "from_account_id": tr.from_account_id,
                "to_account_id": tr.to_account_id,
                "amount": tr.amount,
                "label": tr.label,
            }
            for tr in transfers
        ],
        "fixed_bills": [
            {
                "name": b.name,
                "amount": b.amount,
                "category": b.category,
                "is_active": b.is_active,
            }
            for b in fixed_bills
        ],
        "savings_goals": [
            {
                "name": g.name,
                "target_amount": g.target_amount,
                "current_saved": g.current_saved,
            }
            for g in savings_goals
        ],
        "calendar_events": [
            {
                "uid": e.uid,
                "title": e.title,
                "date": e.date.isoformat(),
                "estimated_cost": e.estimated_cost,
            }
            for e in calendar_events
        ],
        "merchant_rules": [
            {
                "merchant_key": r.merchant_key,
                "clean_merchant": r.clean_merchant,
                "category": r.category,
                "is_recurring": r.is_recurring,
            }
            for r in merchant_rules
        ],
        "category_budgets": [
            {
                "category": cb.category,
                "monthly_limit": cb.monthly_limit,
            }
            for cb in category_budgets
        ],
        "weekly_budgets": [
            {
                "name": wb.name,
                "category": wb.category,
                "weekly_limit": wb.weekly_limit,
                "is_active": bool(wb.is_active),
            }
            for wb in weekly_budgets
        ],
        "meal_plan_entries": [
            {
                "week_start": mp.week_start.isoformat(),
                "day_of_week": mp.day_of_week,
                "slot": mp.slot,
                "meal_name": mp.meal_name,
                "meal_type": mp.meal_type,
                "estimated_cost": mp.estimated_cost,
                "ingredients": mp.ingredients,
                "is_prepared": bool(mp.is_prepared),
            }
            for mp in meal_plan_entries
        ],
        "weekly_shopping_items": [
            {
                "week_start": si.week_start.isoformat(),
                "name": si.name,
                "quantity": si.quantity,
                "estimated_price": si.estimated_price,
                "is_checked": bool(si.is_checked),
                "source_meal": si.source_meal,
            }
            for si in weekly_shopping_items
        ],
    }


@router.get("/key-info", response_model=EncryptionKeyInfoResponse)
def get_encryption_key_info():
    """
    Retourne l'état du chiffrement SQLCipher et l'empreinte SHA-256 (16 premiers caractères)
    de la clé de chiffrement, sans jamais exposer la clé secrète brute.
    """
    sqlcipher_avail = db_crypto.is_available()
    if not DB_ENCRYPTION_ENABLED:
        return EncryptionKeyInfoResponse(
            encryption_enabled=False,
            sqlcipher_available=sqlcipher_avail,
            key_source="disabled",
        )

    env_key = os.environ.get(db_crypto.KEY_ENV_VAR)
    if env_key:
        fp = hashlib.sha256(env_key.strip().lower().encode("utf-8")).hexdigest()[:16]
        return EncryptionKeyInfoResponse(
            encryption_enabled=True,
            sqlcipher_available=sqlcipher_avail,
            key_source="env",
            key_file_path=None,
            key_fingerprint=fp,
        )

    key_path = Path(os.environ.get("AURA_DB_KEY_FILE") or db_crypto.user_config_dir() / "db.key")
    fp = None
    if key_path.exists():
        try:
            raw = key_path.read_text(encoding="utf-8").strip().lower()
            fp = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
        except OSError:
            fp = None
    return EncryptionKeyInfoResponse(
        encryption_enabled=True,
        sqlcipher_available=sqlcipher_avail,
        key_source="file",
        key_file_path=str(key_path),
        key_fingerprint=fp,
    )


@router.get("/export/csv")
def export_transactions_csv(db: Session = Depends(get_db)):
    """Exporte toutes les opérations au format CSV UTF-8 (avec BOM compatible Excel)."""
    accounts_by_id = {a.id: a.name for a in db.query(models.Account).all()}
    primary = db.query(models.Account).filter(models.Account.is_primary.is_(True)).first()
    primary_name = primary.name if primary else "Compte courant"

    rows = (
        db.query(models.Transaction)
        .order_by(models.Transaction.date.desc(), models.Transaction.id.desc())
        .all()
    )

    buf = io.StringIO()
    buf.write("\ufeff")
    writer = csv.writer(buf, delimiter=";")
    writer.writerow(
        [
            "id",
            "date",
            "clean_merchant",
            "amount",
            "type",
            "category",
            "is_recurring",
            "account",
            "exclude_from_budget",
            "budget_date",
            "tags",
            "raw_text",
        ]
    )
    for tx in rows:
        amt = float(tx.amount)
        tx_type = "refund" if amt < 0 else "expense"
        tags = ",".join(extract_tags_from_text(tx.raw_text, tx.clean_merchant))
        acc_name = accounts_by_id.get(tx.account_id, primary_name) if tx.account_id else primary_name
        writer.writerow(
            [
                tx.id,
                tx.date.isoformat(),
                tx.clean_merchant,
                f"{amt:.2f}",
                tx_type,
                tx.category,
                "1" if tx.is_recurring else "0",
                acc_name,
                "1" if tx.exclude_from_budget else "0",
                tx.budget_date.isoformat() if tx.budget_date else "",
                tags,
                tx.raw_text,
            ]
        )

    content = buf.getvalue().encode("utf-8")
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="aura-money-transactions.csv"',
        },
    )


@router.get("/export/json")
def export_full_json(db: Session = Depends(get_db)):
    """Exporte un instantané JSON complet des données financières (hors secrets d'API et clés)."""
    return _build_export_payload(db)


@router.post("/export/encrypted")
def export_encrypted_backup(payload: EncryptedBackupRequest, db: Session = Depends(get_db)):
    """
    Crée une sauvegarde portable chiffrée de bout en bout (AES-256-GCM + PBKDF2-HMAC-SHA256
    600 000 itérations) protégée par un mot de passe choisi par l'utilisateur.
    """
    data = _build_export_payload(db)
    plaintext = json.dumps(data, ensure_ascii=False).encode("utf-8")
    salt = secrets.token_bytes(16)
    nonce = secrets.token_bytes(12)
    key = _derive_aes_key(payload.password, salt, PBKDF2_ITERATIONS)
    ciphertext = AESGCM(key).encrypt(nonce, plaintext, b"aura-money-backup-v1")

    return {
        "format": "aura-encrypted-backup-v1",
        "kdf": "PBKDF2-HMAC-SHA256",
        "iterations": PBKDF2_ITERATIONS,
        "cipher": "AES-256-GCM",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "salt": base64.b64encode(salt).decode("ascii"),
        "nonce": base64.b64encode(nonce).decode("ascii"),
        "ciphertext": base64.b64encode(ciphertext).decode("ascii"),
    }


@router.post("/restore/encrypted", response_model=BackupRestoreResponse)
def restore_encrypted_backup(
    payload: EncryptedBackupRestoreRequest, db: Session = Depends(get_db)
):
    """
    Déchiffre et restaure une sauvegarde portable (.aura-backup) de façon idempotente.
    """
    import app.main as _main

    bundle = payload.bundle
    if not isinstance(bundle, dict) or bundle.get("format") != "aura-encrypted-backup-v1":
        raise HTTPException(status_code=400, detail="Format de sauvegarde invalide ou non reconnu.")

    try:
        salt = base64.b64decode(str(bundle["salt"]))
        nonce = base64.b64decode(str(bundle["nonce"]))
        ciphertext = base64.b64decode(str(bundle["ciphertext"]))
        iterations = int(bundle.get("iterations") or PBKDF2_ITERATIONS)
        if iterations < 10_000 or iterations > 2_000_000:
            raise ValueError("Itérations KDF hors limites")
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Enveloppe de sauvegarde corrompue.") from exc

    key = _derive_aes_key(payload.password, salt, iterations)
    try:
        plaintext = AESGCM(key).decrypt(nonce, ciphertext, b"aura-money-backup-v1")
        data = json.loads(plaintext.decode("utf-8"))
    except Exception as exc:
        raise HTTPException(
            status_code=401, detail="Mot de passe de sauvegarde incorrect ou fichier altéré."
        ) from exc

    res = BackupRestoreResponse()
    settings_row = _main._get_or_create_settings(db)

    if isinstance(data.get("settings"), dict):
        s = data["settings"]
        if "monthly_income" in s and float(s["monthly_income"]) > 0:
            settings_row.monthly_income = float(s["monthly_income"])
        if "savings_target_percent" in s:
            settings_row.savings_target_percent = float(s["savings_target_percent"])
        if "payday_day" in s:
            settings_row.payday_day = max(1, min(31, int(s["payday_day"])))
        if s.get("rollover_mode") in ("smooth", "carry_over", "sweep_to_savings"):
            settings_row.rollover_mode = s["rollover_mode"]
        if "round_up_savings_enabled" in s:
            settings_row.round_up_savings_enabled = bool(s["round_up_savings_enabled"])
        if "onboarding_completed" in s:
            settings_row.onboarding_completed = bool(s["onboarding_completed"])
        if "auto_lock_minutes" in s:
            settings_row.auto_lock_minutes = max(0, min(1440, int(s["auto_lock_minutes"] or 0)))

    account_id_map: Dict[int, int] = {}
    existing_accounts = {a.name.strip().lower(): a for a in db.query(models.Account).all()}
    for acc_item in data.get("accounts") or []:
        if not isinstance(acc_item, dict) or not acc_item.get("name"):
            continue
        name_key = str(acc_item["name"]).strip().lower()
        old_id = acc_item.get("id")
        if name_key in existing_accounts:
            target_acc = existing_accounts[name_key]
            target_acc.balance = float(acc_item.get("balance", target_acc.balance))
        else:
            target_acc = models.Account(
                name=str(acc_item["name"]).strip(),
                type=str(acc_item.get("type") or "checking"),
                institution=acc_item.get("institution"),
                balance=float(acc_item.get("balance") or 0.0),
                currency=str(acc_item.get("currency") or "EUR"),
                include_in_budget=bool(acc_item.get("include_in_budget", True)),
                is_primary=False,
                is_archived=bool(acc_item.get("is_archived", False)),
            )
            db.add(target_acc)
            db.flush()
            existing_accounts[name_key] = target_acc
            res.restored_accounts += 1
        if old_id is not None:
            account_id_map[int(old_id)] = target_acc.id

    primary = _main._ensure_primary_account(db)

    existing_tx_keys = {
        (t.date.isoformat(), round(float(t.amount), 2), (t.clean_merchant or "").strip().lower())
        for t in db.query(models.Transaction).all()
    }
    for tx_item in data.get("transactions") or []:
        if not isinstance(tx_item, dict) or not tx_item.get("date"):
            continue
        tx_date = date.fromisoformat(str(tx_item["date"])[:10])
        amt = round(float(tx_item.get("amount") or 0.0), 2)
        merchant = str(tx_item.get("clean_merchant") or "Inconnu").strip()
        sig = (tx_date.isoformat(), amt, merchant.lower())
        if sig in existing_tx_keys:
            continue
        existing_tx_keys.add(sig)
        old_acc_id = tx_item.get("account_id")
        mapped_acc_id = account_id_map.get(int(old_acc_id), primary.id) if old_acc_id is not None else primary.id
        b_date = date.fromisoformat(str(tx_item["budget_date"])[:10]) if tx_item.get("budget_date") else None
        db.add(
            models.Transaction(
                date=tx_date,
                raw_text=str(tx_item.get("raw_text") or merchant),
                clean_merchant=merchant,
                amount=amt,
                category=normalize_category(tx_item.get("category") or "Other"),
                is_recurring=bool(tx_item.get("is_recurring", False)),
                account_id=mapped_acc_id,
                exclude_from_budget=bool(tx_item.get("exclude_from_budget", False)),
                budget_date=b_date,
            )
        )
        res.restored_transactions += 1

    existing_bills = {b.name.strip().lower() for b in db.query(models.FixedBill).all()}
    for bill_item in data.get("fixed_bills") or []:
        if not isinstance(bill_item, dict) or not bill_item.get("name"):
            continue
        b_name = str(bill_item["name"]).strip()
        if b_name.lower() in existing_bills:
            continue
        existing_bills.add(b_name.lower())
        db.add(
            models.FixedBill(
                name=b_name,
                amount=round(abs(float(bill_item.get("amount") or 0.0)), 2),
                category=normalize_category(bill_item.get("category") or "Utilities"),
                is_active=bool(bill_item.get("is_active", True)),
            )
        )
        res.restored_fixed_bills += 1

    existing_goals = {g.name.strip().lower() for g in db.query(models.SavingsGoal).all()}
    for goal_item in data.get("savings_goals") or []:
        if not isinstance(goal_item, dict) or not goal_item.get("name"):
            continue
        g_name = str(goal_item["name"]).strip()
        if g_name.lower() in existing_goals:
            continue
        existing_goals.add(g_name.lower())
        db.add(
            models.SavingsGoal(
                name=g_name,
                target_amount=round(abs(float(goal_item.get("target_amount") or 1.0)), 2),
                current_saved=round(abs(float(goal_item.get("current_saved") or 0.0)), 2),
            )
        )
        res.restored_savings_goals += 1

    existing_events = {
        (e.title.strip().lower(), e.date.isoformat()) for e in db.query(models.CalendarEvent).all()
    }
    for ev_item in data.get("calendar_events") or []:
        if not isinstance(ev_item, dict) or not ev_item.get("title") or not ev_item.get("date"):
            continue
        ev_title = str(ev_item["title"]).strip()
        ev_date = date.fromisoformat(str(ev_item["date"])[:10])
        if (ev_title.lower(), ev_date.isoformat()) in existing_events:
            continue
        existing_events.add((ev_title.lower(), ev_date.isoformat()))
        db.add(
            models.CalendarEvent(
                title=ev_title,
                date=ev_date,
                estimated_cost=round(abs(float(ev_item.get("estimated_cost") or 0.0)), 2),
            )
        )
        res.restored_calendar_events += 1

    existing_rules = {r.merchant_key for r in db.query(models.MerchantRule).all()}
    for rule_item in data.get("merchant_rules") or []:
        if not isinstance(rule_item, dict) or not rule_item.get("merchant_key"):
            continue
        m_key = str(rule_item["merchant_key"]).strip().lower()
        if not m_key or m_key in existing_rules:
            continue
        existing_rules.add(m_key)
        db.add(
            models.MerchantRule(
                merchant_key=m_key,
                clean_merchant=str(rule_item.get("clean_merchant") or m_key).strip(),
                category=normalize_category(rule_item.get("category") or "Other"),
                is_recurring=bool(rule_item.get("is_recurring", False)),
            )
        )
        res.restored_merchant_rules += 1

    existing_cat_budgets = {cb.category: cb for cb in db.query(models.CategoryBudget).all()}
    for cb_item in data.get("category_budgets") or []:
        if not isinstance(cb_item, dict) or not cb_item.get("category"):
            continue
        cat_norm = normalize_category(cb_item["category"])
        limit_val = round(abs(float(cb_item.get("monthly_limit") or 0.0)), 2)
        if limit_val <= 0:
            continue
        if cat_norm in existing_cat_budgets:
            existing_cat_budgets[cat_norm].monthly_limit = limit_val
        else:
            row_cb = models.CategoryBudget(category=cat_norm, monthly_limit=limit_val)
            db.add(row_cb)
            existing_cat_budgets[cat_norm] = row_cb

    existing_weekly_budgets = {
        (wb.name.strip().lower(), wb.category) for wb in db.query(models.WeeklyBudget).all()
    }
    for wb_item in data.get("weekly_budgets") or []:
        if not isinstance(wb_item, dict) or not wb_item.get("name"):
            continue
        wb_name = str(wb_item["name"]).strip()
        wb_cat = normalize_weekly_budget_category(wb_item.get("category") or "FOOD")
        wb_limit = round(abs(float(wb_item.get("weekly_limit") or 0.0)), 2)
        if not wb_name or wb_limit <= 0 or (wb_name.lower(), wb_cat) in existing_weekly_budgets:
            continue
        existing_weekly_budgets.add((wb_name.lower(), wb_cat))
        db.add(
            models.WeeklyBudget(
                name=wb_name,
                category=wb_cat,
                weekly_limit=wb_limit,
                is_active=bool(wb_item.get("is_active", True)),
            )
        )

    existing_meals = {
        (mp.week_start.isoformat(), mp.day_of_week, mp.slot)
        for mp in db.query(models.MealPlanEntry).all()
    }
    for mp_item in data.get("meal_plan_entries") or []:
        if not isinstance(mp_item, dict) or not mp_item.get("week_start") or not mp_item.get("meal_name"):
            continue
        mp_week = date.fromisoformat(str(mp_item["week_start"])[:10])
        mp_day = int(mp_item.get("day_of_week", 0))
        mp_slot = str(mp_item.get("slot") or "noon")
        if mp_day < 0 or mp_day > 6 or mp_slot not in ("morning", "noon", "evening"):
            continue
        key = (mp_week.isoformat(), mp_day, mp_slot)
        if key in existing_meals:
            continue
        existing_meals.add(key)
        mp_type = str(mp_item.get("meal_type") or "home")
        if mp_type not in ("home", "crous", "out", "skip"):
            mp_type = "home"
        db.add(
            models.MealPlanEntry(
                week_start=mp_week,
                day_of_week=mp_day,
                slot=mp_slot,
                meal_name=str(mp_item["meal_name"]).strip(),
                meal_type=mp_type,
                estimated_cost=round(abs(float(mp_item.get("estimated_cost") or 0.0)), 2),
                ingredients=(str(mp_item.get("ingredients") or "").strip() or None),
                is_prepared=bool(mp_item.get("is_prepared", False)),
            )
        )

    existing_shopping = {
        (si.week_start.isoformat(), si.name.strip().lower())
        for si in db.query(models.WeeklyShoppingItem).all()
    }
    for si_item in data.get("weekly_shopping_items") or []:
        if not isinstance(si_item, dict) or not si_item.get("week_start") or not si_item.get("name"):
            continue
        si_week = date.fromisoformat(str(si_item["week_start"])[:10])
        si_name = str(si_item["name"]).strip()
        if not si_name or (si_week.isoformat(), si_name.lower()) in existing_shopping:
            continue
        existing_shopping.add((si_week.isoformat(), si_name.lower()))
        db.add(
            models.WeeklyShoppingItem(
                week_start=si_week,
                name=si_name,
                quantity=(str(si_item.get("quantity") or "").strip() or None),
                estimated_price=round(abs(float(si_item.get("estimated_price") or 0.0)), 2),
                is_checked=bool(si_item.get("is_checked", False)),
                source_meal=(str(si_item.get("source_meal") or "").strip() or None),
            )
        )

    db.flush()
    if res.restored_fixed_bills > 0:
        _main._sync_fixed_bills_total(db)
    res.new_bank_balance = _main._sync_budget_balance(db)
    db.commit()
    return res
