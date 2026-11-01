import csv
from datetime import date
import io
import re
import subprocess
from typing import Any, Dict, List, Optional, Tuple
from pypdf import PdfReader
from sqlalchemy.orm import Session

from app import models
from app.schemas import normalize_category
from app.services.llm_client import (
    LLMService,
    classify_with_heuristics,
    clean_merchant_heuristically,
    extract_amount_from_text,
    extract_date_from_text,
)

DATE_Headers = {"date", "date operation", "date opération", "date op", "transaction date", "jour"}
LABEL_Headers = {
    "libelle",
    "libellé",
    "label",
    "description",
    "merchant",
    "commercant",
    "commerçant",
    "nom",
    "operation",
    "opération",
    "detail",
    "détail",
    "raw_text",
}
AMOUNT_Headers = {"montant", "amount", "valeur", "montant eur", "montant (eur)", "prix", "total"}
DEBIT_Headers = {"debit", "débit", "debit eur", "débit (eur)", "sortie"}
CATEGORY_Headers = {"categorie", "catégorie", "category", "type"}


def _decode_bytes(raw_bytes: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return raw_bytes.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw_bytes.decode("utf-8", errors="replace")


def _parse_float_cell(val: str) -> Optional[float]:
    if not val:
        return None
    cleaned = (
        val.strip()
        .replace("\u00a0", "")
        .replace("\u202f", "")
        .replace(" ", "")
        .replace("€", "")
        .replace("EUR", "")
        .replace("$", "")
        .replace(",", ".")
    )
    match = re.search(r"[-+]?\d+(?:\.\d+)?", cleaned)
    if not match:
        return None
    try:
        return float(match.group(0))
    except ValueError:
        return None


def match_saved_merchant_rule(
    raw_text: str, candidate_merchant: str, rules: List[models.MerchantRule]
) -> Optional[models.MerchantRule]:
    raw_lower = raw_text.lower()
    merch_lower = candidate_merchant.lower()
    for rule in rules:
        key = rule.merchant_key.strip().lower()
        if key and (key == merch_lower or key in raw_lower or key in merch_lower):
            return rule
    return None


class IngestionService:
    def __init__(self, llm_service: LLMService):
        self.llm_service = llm_service

    async def resolve_and_save_items(
        self,
        raw_items: List[Dict[str, Any]],
        db: Session,
        ref_date: Optional[date] = None,
        llm_model: Optional[str] = None,
    ) -> Tuple[List[models.Transaction], int]:
        """
        Prend une liste d'éléments bruts extraits (CSV, PDF ou Image),
        convertit systématiquement les montants négatifs (ex: -0.50, -9.80) en valeurs absolues positives,
        applique les préférences commerçants sauvegardées par l'utilisateur, et enregistre en base SQLite.
        """
        today = ref_date or date.today()
        rules = db.query(models.MerchantRule).all()
        saved_transactions: List[models.Transaction] = []
        skipped = 0

        for item in raw_items:
            raw_text = str(item.get("raw_text") or "").strip()
            raw_amt = item.get("amount")

            parsed_amt: Optional[float] = None
            if isinstance(raw_amt, (int, float)):
                parsed_amt = abs(float(raw_amt))
            elif isinstance(raw_amt, str):
                cell_val = _parse_float_cell(raw_amt)
                if cell_val is not None:
                    parsed_amt = abs(cell_val)

            if (parsed_amt is None or parsed_amt == 0.0) and raw_text:
                parsed_amt = extract_amount_from_text(raw_text)

            if parsed_amt is None or parsed_amt <= 0.0:
                skipped += 1
                continue

            amount_val = round(parsed_amt, 2)

            tx_date = item.get("date")
            if isinstance(tx_date, str):
                tx_date = extract_date_from_text(tx_date, ref_date=today)
            if not isinstance(tx_date, date):
                tx_date = extract_date_from_text(raw_text, ref_date=today) or today

            clean_merchant = str(item.get("clean_merchant") or "").strip()
            if not clean_merchant:
                clean_merchant = clean_merchant_heuristically(raw_text)

            category = item.get("category")
            is_recurring = bool(item.get("is_recurring", False))

            # 1. Vérifier les préférences commerçants sauvegardées par l'utilisateur
            matched_rule = match_saved_merchant_rule(raw_text, clean_merchant, rules)
            if matched_rule:
                clean_merchant = matched_rule.clean_merchant
                category = matched_rule.category
                is_recurring = matched_rule.is_recurring
            else:
                # 2. Vérifier le dictionnaire heuristique
                heur = classify_with_heuristics(f"{raw_text} {clean_merchant}")
                if heur:
                    if not item.get("clean_merchant"):
                        clean_merchant = heur[0]
                    if not category or normalize_category(category) == "Other":
                        category = heur[1]
                    is_recurring = heur[2]
                elif not category or normalize_category(category) == "Other":
                    # 3. Appel LLM si le commerçant est inconnu
                    try:
                        ai_res = await self.llm_service.classify_transaction(
                            raw_text or f"{clean_merchant} {amount_val} EUR",
                            ref_date=today,
                            model_override=llm_model,
                        )
                        clean_merchant = ai_res.clean_merchant or clean_merchant
                        category = ai_res.category
                        is_recurring = ai_res.is_recurring
                    except Exception:
                        category = normalize_category(category or "Other")

            final_category = normalize_category(category or "Other")
            if not raw_text:
                raw_text = f"{tx_date.strftime('%d/%m/%Y')} {clean_merchant} -{amount_val:.2f} EUR"

            db_tx = models.Transaction(
                date=tx_date,
                raw_text=raw_text,
                clean_merchant=clean_merchant or "Inconnu",
                amount=amount_val,
                category=final_category,
                is_recurring=is_recurring,
            )
            db.add(db_tx)
            saved_transactions.append(db_tx)

        if saved_transactions:
            db.commit()
            for tx in saved_transactions:
                db.refresh(tx)

        return saved_transactions, skipped

    def parse_csv_bytes(self, content: bytes, ref_date: Optional[date] = None) -> List[Dict[str, Any]]:
        text = _decode_bytes(content)
        lines = [line for line in text.splitlines() if line.strip()]
        if not lines:
            return []

        sample = "\n".join(lines[:10])
        delimiter = ";"
        for cand in (";", ",", "\t"):
            if sample.count(cand) > sample.count(delimiter):
                delimiter = cand

        reader = list(csv.reader(io.StringIO("\n".join(lines)), delimiter=delimiter))
        if not reader:
            return []

        header_row = [col.strip().lower() for col in reader[0]]
        date_idx = next((i for i, h in enumerate(header_row) if h in DATE_Headers), None)
        label_idx = next((i for i, h in enumerate(header_row) if h in LABEL_Headers), None)
        amount_idx = next((i for i, h in enumerate(header_row) if h in AMOUNT_Headers), None)
        debit_idx = next((i for i, h in enumerate(header_row) if h in DEBIT_Headers), None)
        cat_idx = next((i for i, h in enumerate(header_row) if h in CATEGORY_Headers), None)

        has_structured_header = label_idx is not None or amount_idx is not None or debit_idx is not None
        start_row = 1 if has_structured_header else 0
        items: List[Dict[str, Any]] = []

        for row in reader[start_row:]:
            if not row or not any(cell.strip() for cell in row):
                continue

            if has_structured_header:
                label_val = row[label_idx].strip() if (label_idx is not None and label_idx < len(row)) else " ".join(row)
                date_str = row[date_idx].strip() if (date_idx is not None and date_idx < len(row)) else ""
                cat_str = row[cat_idx].strip() if (cat_idx is not None and cat_idx < len(row)) else None

                raw_amount: Optional[float] = None
                if debit_idx is not None and debit_idx < len(row) and row[debit_idx].strip():
                    raw_amount = _parse_float_cell(row[debit_idx])
                elif amount_idx is not None and amount_idx < len(row) and row[amount_idx].strip():
                    raw_amount = _parse_float_cell(row[amount_idx])
                    if (
                        raw_amount is not None
                        and raw_amount > 0
                        and any(w in label_val.lower() for w in ("salaire", "virement recu", "avoir", "remboursement"))
                    ):
                        continue

                if raw_amount is None:
                    raw_amount = extract_amount_from_text(" ".join(row))

                if raw_amount is not None and abs(raw_amount) > 0:
                    combined_raw = f"{date_str} {label_val} {abs(raw_amount):.2f} EUR".strip()
                    items.append(
                        {
                            "raw_text": combined_raw,
                            "clean_merchant": clean_merchant_heuristically(label_val),
                            "amount": abs(raw_amount),
                            "date": date_str or None,
                            "category": cat_str,
                        }
                    )
            else:
                joined = " ".join(cell.strip() for cell in row if cell.strip())
                amt = extract_amount_from_text(joined)
                if amt is not None and amt > 0:
                    items.append(
                        {
                            "raw_text": joined,
                            "clean_merchant": clean_merchant_heuristically(joined),
                            "amount": amt,
                            "date": extract_date_from_text(joined, ref_date=ref_date),
                        }
                    )

        return items

    def parse_pdf_bytes(self, content: bytes, ref_date: Optional[date] = None) -> List[Dict[str, Any]]:
        extracted_text = ""
        try:
            reader = PdfReader(io.BytesIO(content))
            pages_text = [page.extract_text() or "" for page in reader.pages]
            extracted_text = "\n".join(pages_text)
        except Exception:
            extracted_text = ""

        if not extracted_text.strip():
            try:
                proc = subprocess.run(
                    ["pdftotext", "-layout", "-", "-"],
                    input=content,
                    capture_output=True,
                    timeout=15,
                    check=False,
                )
                extracted_text = _decode_bytes(proc.stdout)
            except Exception:
                extracted_text = ""

        return self.parse_text_lines(extracted_text, ref_date=ref_date)

    def parse_text_lines(self, text: str, ref_date: Optional[date] = None) -> List[Dict[str, Any]]:
        """
        Extrait les lignes de transactions depuis un relevé PDF ou un texte OCR,
        en gérant à la fois les lignes complètes (Date + Libellé + Montant) et les
        captures d'applications bancaires où la date est un en-tête de section
        (ex: "Lundi 5 octobre") suivi des commerçants et montants.
        """
        items: List[Dict[str, Any]] = []
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        current_section_date: Optional[date] = None
        pending_merchant: Optional[str] = None

        for line in lines:
            if len(line) < 3:
                continue
            lower = line.lower()
            if any(
                skip in lower
                for skip in (
                    "solde précédent",
                    "nouveau solde",
                    "total des opérations",
                    "iban",
                    "bic",
                    "relevé de compte",
                    "page ",
                )
            ):
                continue

            line_date = extract_date_from_text(line, ref_date=ref_date)
            line_amt = extract_amount_from_text(line)

            # Cas 1 : En-tête de date seul (ex: "Lundi 5 octobre")
            if line_date is not None and line_amt is None:
                current_section_date = line_date
                pending_merchant = None
                continue

            # Cas 2 : Ligne contenant à la fois une date et un montant
            if line_date is not None and line_amt is not None and line_amt > 0:
                current_section_date = line_date
                items.append(
                    {
                        "raw_text": line,
                        "clean_merchant": clean_merchant_heuristically(line),
                        "amount": line_amt,
                        "date": line_date,
                    }
                )
                pending_merchant = None
                continue

            # Cas 3 : Ligne avec montant (sous un en-tête de date ou avec le commerçant à la ligne précédente)
            if line_amt is not None and line_amt > 0:
                line_cleaned_merch = clean_merchant_heuristically(line)
                merchant = pending_merchant or line_cleaned_merch or "Transaction"
                combined_raw = f"{pending_merchant or ''} {line}".strip()
                items.append(
                    {
                        "raw_text": combined_raw,
                        "clean_merchant": merchant,
                        "amount": line_amt,
                        "date": current_section_date or (ref_date or date.today()),
                    }
                )
                pending_merchant = None
            else:
                # Ligne de texte sans montant -> probablement le nom du commerçant (ex: "VILLEJUIF SUPERM")
                cleaned_candidate = clean_merchant_heuristically(line)
                if cleaned_candidate and len(cleaned_candidate) >= 2:
                    pending_merchant = cleaned_candidate

        if not items and lines:
            full_text = " ".join(lines)
            total_match = re.search(
                r"(?:total\s*(?:ttc|a payer|à payer|eur|€)?|montant|carte bancaire)\s*[:=]?\s*([-+]?\d+[.,]\d{2})",
                full_text,
                re.IGNORECASE,
            )
            amt = (
                float(total_match.group(1).replace(",", "."))
                if total_match
                else extract_amount_from_text(full_text)
            )
            if amt and abs(amt) > 0:
                merchant_line = lines[0][:60]
                items.append(
                    {
                        "raw_text": full_text[:200],
                        "clean_merchant": clean_merchant_heuristically(merchant_line),
                        "amount": abs(amt),
                        "date": extract_date_from_text(full_text, ref_date=ref_date),
                    }
                )

        return items

    async def parse_image_bytes(
        self,
        content: bytes,
        ref_date: Optional[date] = None,
        vision_model: Optional[str] = None,
    ) -> Tuple[List[Dict[str, Any]], List[str]]:
        notes: List[str] = []
        # 1. Utiliser le modèle Vision Ollama (qwen3.5:9b)
        try:
            vision_txs = await self.llm_service.extract_transactions_from_image(
                content, vision_model=vision_model
            )
            if vision_txs:
                notes.append(f"Extrait via Ollama Vision ({vision_model or self.llm_service.vision_model})")
                return vision_txs, notes
        except Exception as e:
            notes.append(f"Vision LLM indisponible ({str(e)[:80]}), bascule sur OCR Tesseract.")

        # 2. Fallback sur Tesseract OCR local avec --psm 6 et langue disponible
        for lang_args in (["-l", "afr", "--psm", "6"], ["--psm", "6"]):
            try:
                proc = subprocess.run(
                    ["tesseract", "stdin", "stdout", *lang_args],
                    input=content,
                    capture_output=True,
                    timeout=20,
                    check=False,
                )
                ocr_text = _decode_bytes(proc.stdout)
                if ocr_text.strip():
                    parsed = self.parse_text_lines(ocr_text, ref_date=ref_date)
                    if parsed:
                        notes.append("Extrait via OCR Tesseract local")
                        return parsed, notes
            except Exception as e:
                notes.append(f"Erreur OCR: {str(e)}")
                break

        return [], notes
