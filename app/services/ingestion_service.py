import csv
from datetime import date
import glob
import io
import os
import re
import subprocess
import sys
import tempfile
import unicodedata
from typing import Any, Dict, List, Optional, Set, Tuple
from pypdf import PdfReader
from sqlalchemy.orm import Session

from app import models
from app.schemas import PreviewTransactionItem, normalize_category
from app.services.llm_client import (
    LLMService,
    classify_with_heuristics,
    clean_merchant_heuristically,
    extract_amount_from_text,
    extract_date_from_text,
)

# Sous Windows, le moteur n'a pas de console : sans ce drapeau, chaque outil externe
# (pdftotext, pdftoppm, tesseract) ferait apparaître une fenêtre noire.
_NO_CONSOLE = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}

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

# Liste exhaustive des motifs de synthèse bancaire, totaux mensuels, soldes et plafonds
BANK_SUMMARY_BLACKLIST = (
    # Totaux et récapitulatifs de période ("Débit sur le mois", "Total des débits", etc.)
    "total des debits",
    "total debits",
    "total debit",
    "debit sur le mois",
    "debits sur le mois",
    "debits du mois",
    "debit du mois",
    "debit mensuel",
    "debits mensuels",
    "total des credits",
    "total credits",
    "total credit",
    "credit sur le mois",
    "credits sur le mois",
    "credits du mois",
    "total des operations",
    "total operations",
    "total des mouvements",
    "total mouvements",
    "cumul des debits",
    "cumul debits",
    "cumul debit",
    "cumul des credits",
    "total des retraits",
    "total carte",
    "total paiements carte",
    "encours carte",
    "total differe",
    "debit differe",
    "total des depenses",
    "total depenses",
    "total general",
    "sous-total",
    "sous total",
    "recapitulatif",
    "synthese du mois",
    "synthese des operations",
    # Soldes bancaires
    "solde precedent",
    "nouveau solde",
    "ancien solde",
    "solde au ",
    "solde en debut",
    "solde en fin",
    "solde intermediaire",
    "solde crediteur",
    "solde debiteur",
    "solde a nouveau",
    "solde fin",
    "solde initial",
    "solde final",
    "report solde",
    "solde comptable",
    # Plafonds et autorisations
    "plafond carte",
    "plafond de paiement",
    "plafond de retrait",
    "plafond mensuel",
    "autorisation de decouvert",
    "decouvert autorise",
    "montant autorise",
    "agios",
    "taux nominal",
    "taeg",
    # Frais bancaires cumulés
    "total des frais",
    "frais bancaires du mois",
    "frais bancaires cumules",
    "commission d'intervention",
    # Méta-informations compte & pied de page
    "iban",
    "bic",
    "titulaire du compte",
    "numero de compte",
    "releve de compte",
    "releve n",
    "extrait de compte",
    "page ",
    "votre agence",
    "votre conseiller",
    "service client",
    "siren",
    "siret",
    "rcs ",
    "code banque",
    "code guichet",
    "cle rib",
    "devise : eur",
    "montant en eur",
)

FORBIDDEN_MERCHANT_EXACT = {
    "",
    "inconnu",
    "transaction",
    "operation",
    "operations",
    "debit",
    "debits",
    "credit",
    "credits",
    "total",
    "totaux",
    "sous total",
    "solde",
    "cumul",
    "report",
    "plafond",
    "mois",
    "debit sur le mois",
    "debits sur le mois",
    "debit du mois",
    "total debits",
    "total des debits",
    "nouveau solde",
    "ancien solde",
    "solde au",
    "aujourd hui",
    "aujourdhui",
    "hier",
    "avant hier",
}

CREDIT_INFLOW_KEYWORDS = (
    "salaire",
    "paie ",
    "virement recu",
    "vir recu",
    "vir sepa recu",
    "remboursement",
    "avoir ",
    "versement recu",
    "allocation ",
    "caf ",
    "cpam ",
)


def _strip_accents(text: str) -> str:
    if not text:
        return ""
    norm = unicodedata.normalize("NFKD", text)
    return "".join(c for c in norm if not unicodedata.combining(c)).lower()


def is_bank_summary_or_metadata_line(text: str) -> bool:
    """
    Détecte de manière stricte (insensible à la casse et aux accents) si une ligne ou un libellé
    correspond à une ligne récapitulative de relevé bancaire ("Débit sur le mois", "Solde au...",
    "Total des débits", "Plafond", etc.) ou à un en-tête/pied de page.
    """
    if not text:
        return True
    norm = _strip_accents(text)
    norm_compact = re.sub(r"\s+", " ", norm).strip()

    if any(pattern in norm_compact for pattern in BANK_SUMMARY_BLACKLIST):
        return True

    # Détection par expression régulière des variantes de "débit(s) ... mois", "total ...", "solde ..."
    if re.search(
        r"\b(debits?\s+(?:sur\s+le\s+|du\s+|pour\s+le\s+)?mois|credits?\s+(?:sur\s+le\s+|du\s+)?mois|"
        r"total\s+(?:des\s+|du\s+|de\s+|general|mensuel|periode)|"
        r"solde\s+(?:au|du|en|a\s+nouveau|crediteur|debiteur|precedent|actuel|fin|debut)|"
        r"cumul\s+(?:des\s+|du\s+|debits?|credits?|frais)|"
        r"plafonds?\s+(?:de\s+|carte|paiement|retrait))\b",
        norm_compact,
    ):
        return True

    # Détection des entrées d'argent (crédits / salaires / virements reçus)
    if any(kw in norm_compact for kw in CREDIT_INFLOW_KEYWORDS):
        return True

    return False


def is_forbidden_summary_merchant(merchant_name: str) -> bool:
    if not merchant_name:
        return True
    norm = re.sub(r"[^a-z0-9\s]", " ", _strip_accents(merchant_name))
    norm = re.sub(r"\s+", " ", norm).strip()
    if norm in FORBIDDEN_MERCHANT_EXACT:
        return True
    if is_bank_summary_or_metadata_line(merchant_name):
        return True
    # Si le nom du commerçant ne contient aucune lettre ou fait moins de 2 lettres
    letters_only = re.sub(r"[^a-z]", "", norm)
    if len(letters_only) < 2:
        return True
    return False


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


def _make_tx_signature(tx_date: date, amount: float, clean_merchant: str) -> Tuple[date, float, str]:
    norm_merch = re.sub(r"[^a-z0-9]", "", clean_merchant.lower())[:12]
    return (tx_date, round(abs(float(amount)), 2), norm_merch)


def get_existing_signatures(db: Session) -> Set[Tuple[date, float, str]]:
    rows = db.query(models.Transaction.date, models.Transaction.amount, models.Transaction.clean_merchant).all()
    return {_make_tx_signature(r[0], r[1], r[2] or "") for r in rows if r[0] and r[1] is not None}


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

    async def prepare_preview_items(
        self,
        raw_items: List[Dict[str, Any]],
        db: Session,
        ref_date: Optional[date] = None,
        llm_model: Optional[str] = None,
        existing_sigs: Optional[Set[Tuple[date, float, str]]] = None,
        rules: Optional[List[models.MerchantRule]] = None,
    ) -> List[PreviewTransactionItem]:
        """
        Prépare, filtre et classifie une liste de transactions candidates (avec détection des doublons
        et signalement des lignes suspectes) pour prévisualisation avant enregistrement.
        `existing_sigs` et `rules` peuvent être fournis par un appelant qui traite les opérations
        une à une (synchronisation bancaire) pour ne pas relire toute la base à chaque appel.
        """
        today = ref_date or date.today()
        if rules is None:
            rules = db.query(models.MerchantRule).all()
        if existing_sigs is None:
            existing_sigs = get_existing_signatures(db)
        seen_in_batch: Set[Tuple[date, float, str]] = set()
        preview_list: List[PreviewTransactionItem] = []

        for item in raw_items:
            raw_text = str(item.get("raw_text") or "").strip()
            candidate_merch = str(item.get("clean_merchant") or "").strip()

            # Filtrage de sécurité : rejeter immédiatement toute ligne de récapitulatif bancaire
            if is_bank_summary_or_metadata_line(raw_text) or (
                candidate_merch and is_bank_summary_or_metadata_line(candidate_merch)
            ):
                continue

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
                continue

            amount_val = round(parsed_amt, 2)

            tx_date = item.get("date")
            if isinstance(tx_date, str):
                tx_date = extract_date_from_text(tx_date, ref_date=today)
            if not isinstance(tx_date, date):
                tx_date = extract_date_from_text(raw_text, ref_date=today) or today

            clean_merchant = candidate_merch
            if not clean_merchant:
                clean_merchant = clean_merchant_heuristically(raw_text)

            if is_forbidden_summary_merchant(clean_merchant):
                continue

            category = item.get("category")
            is_recurring = bool(item.get("is_recurring", False))

            matched_rule = match_saved_merchant_rule(raw_text, clean_merchant, rules)
            if matched_rule:
                clean_merchant = matched_rule.clean_merchant
                category = matched_rule.category
                is_recurring = matched_rule.is_recurring
            else:
                heur = classify_with_heuristics(f"{raw_text} {clean_merchant}")
                if heur:
                    if not item.get("clean_merchant"):
                        clean_merchant = heur[0]
                    if not category or normalize_category(category) == "Other":
                        category = heur[1]
                    is_recurring = heur[2]
                elif not category or normalize_category(category) == "Other":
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

            if is_forbidden_summary_merchant(clean_merchant):
                continue

            final_category = normalize_category(category or "Other")
            final_merchant = clean_merchant or "Inconnu"
            if not raw_text:
                raw_text = f"{tx_date.strftime('%d/%m/%Y')} {final_merchant} -{amount_val:.2f} EUR"

            sig = _make_tx_signature(tx_date, amount_val, final_merchant)
            is_dup = (sig in existing_sigs) or (sig in seen_in_batch)
            seen_in_batch.add(sig)

            # Détection d'anomalie / ligne suspecte pour avertir l'utilisateur dans la modale
            is_suspicious = False
            suspicion_reason: Optional[str] = None
            if amount_val >= 800.0 and not is_recurring:
                is_suspicious = True
                suspicion_reason = "Montant élevé (≥ 800€) : vérifiez qu'il ne s'agit pas d'un total"
            elif any(
                w in _strip_accents(final_merchant)
                for w in ("cumul", "mensuel", "releve", "solde", "total", "echeance")
            ):
                is_suspicious = True
                suspicion_reason = "Libellé ressemblant à une ligne récapitulative"

            preview_list.append(
                PreviewTransactionItem(
                    date=tx_date,
                    clean_merchant=final_merchant,
                    amount=amount_val,
                    category=final_category,
                    is_recurring=is_recurring,
                    raw_text=raw_text,
                    is_duplicate=is_dup,
                    is_suspicious=is_suspicious,
                    suspicion_reason=suspicion_reason,
                )
            )

        return preview_list

    async def resolve_and_save_items(
        self,
        raw_items: List[Dict[str, Any]],
        db: Session,
        ref_date: Optional[date] = None,
        llm_model: Optional[str] = None,
        skip_duplicates: bool = False,
        account_id: Optional[int] = None,
    ) -> Tuple[List[models.Transaction], int]:
        preview_items = await self.prepare_preview_items(
            raw_items=raw_items, db=db, ref_date=ref_date, llm_model=llm_model
        )
        saved_transactions: List[models.Transaction] = []
        skipped = max(0, len(raw_items) - len(preview_items))

        for p_item in preview_items:
            if skip_duplicates and (p_item.is_duplicate or p_item.is_suspicious):
                skipped += 1
                continue

            db_tx = models.Transaction(
                date=p_item.date,
                raw_text=p_item.raw_text,
                clean_merchant=p_item.clean_merchant,
                amount=p_item.amount,
                category=p_item.category,
                is_recurring=p_item.is_recurring,
                account_id=account_id,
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
                if is_bank_summary_or_metadata_line(label_val):
                    continue

                date_str = row[date_idx].strip() if (date_idx is not None and date_idx < len(row)) else ""
                cat_str = row[cat_idx].strip() if (cat_idx is not None and cat_idx < len(row)) else None

                raw_amount: Optional[float] = None
                if debit_idx is not None and debit_idx < len(row) and row[debit_idx].strip():
                    raw_amount = _parse_float_cell(row[debit_idx])
                elif amount_idx is not None and amount_idx < len(row) and row[amount_idx].strip():
                    raw_amount = _parse_float_cell(row[amount_idx])
                    if raw_amount is not None and raw_amount > 0 and is_bank_summary_or_metadata_line(label_val):
                        continue

                if raw_amount is None:
                    raw_amount = extract_amount_from_text(" ".join(row))

                if raw_amount is not None and abs(raw_amount) > 0:
                    merch = clean_merchant_heuristically(label_val)
                    if is_forbidden_summary_merchant(merch):
                        continue
                    combined_raw = f"{date_str} {label_val} {abs(raw_amount):.2f} EUR".strip()
                    items.append(
                        {
                            "raw_text": combined_raw,
                            "clean_merchant": merch,
                            "amount": abs(raw_amount),
                            "date": date_str or None,
                            "category": cat_str,
                        }
                    )
            else:
                joined = " ".join(cell.strip() for cell in row if cell.strip())
                if is_bank_summary_or_metadata_line(joined):
                    continue
                amt = extract_amount_from_text(joined)
                if amt is not None and amt > 0:
                    merch = clean_merchant_heuristically(joined)
                    if is_forbidden_summary_merchant(merch):
                        continue
                    items.append(
                        {
                            "raw_text": joined,
                            "clean_merchant": merch,
                            "amount": amt,
                            "date": extract_date_from_text(joined, ref_date=ref_date),
                        }
                    )

        return items

    def _extract_pdf_text(self, content: bytes) -> str:
        """
        Privilégie 'pdftotext -layout' pour conserver l'alignement horizontal des colonnes
        (Date | Libellé | Débit | Crédit) sur les relevés bancaires PDF, avec repli sur pypdf.
        """
        extracted_text = ""
        try:
            proc = subprocess.run(
                ["pdftotext", "-layout", "-", "-"],
                input=content,
                capture_output=True,
                timeout=15,
                check=False,
                **_NO_CONSOLE,
            )
            if proc.returncode == 0 and proc.stdout:
                extracted_text = _decode_bytes(proc.stdout)
        except Exception:
            extracted_text = ""

        if not extracted_text.strip():
            try:
                reader = PdfReader(io.BytesIO(content))
                pages_text = [page.extract_text() or "" for page in reader.pages]
                extracted_text = "\n".join(pages_text)
            except Exception:
                extracted_text = ""

        return extracted_text

    async def parse_pdf_bytes_smart(
        self,
        content: bytes,
        ref_date: Optional[date] = None,
        llm_model: Optional[str] = None,
        vision_model: Optional[str] = None,
    ) -> Tuple[List[Dict[str, Any]], List[str]]:
        """
        Pipeline PDF hybride à 3 niveaux :
        1. Extraction tabulaire 'pdftotext -layout' + Filtrage anti-récapitulatif strict.
        2. Si structure complexe/ambiguë, structuration via LLM (qwen2.5:7b-instruct) avec exclusion des totaux.
        3. Si PDF scanné (sans texte), conversion des pages en PNG via 'pdftoppm' + Vision (gemma4:e2b).
        """
        notes: List[str] = []
        extracted_text = self._extract_pdf_text(content)

        if extracted_text.strip():
            det_items = self.parse_text_lines(extracted_text, ref_date=ref_date)
            if len(det_items) >= 1:
                notes.append("Extrait via analyse tabulaire PDF + Filtre anti-récapitulatif strict")
                return det_items, notes

            # Repli sur le LLM texte pour structurer un relevé au format non standard
            try:
                llm_items, used_model = await self.llm_service.extract_transactions_from_statement_text(
                    extracted_text, model_override=llm_model
                )
                filtered_llm = [
                    it
                    for it in llm_items
                    if not is_bank_summary_or_metadata_line(str(it.get("raw_text") or ""))
                    and not is_forbidden_summary_merchant(str(it.get("clean_merchant") or ""))
                ]
                if filtered_llm:
                    notes.append(f"Extrait via structuration IA du relevé PDF ({used_model})")
                    return filtered_llm, notes
            except Exception as e:
                notes.append(f"Structuration LLM PDF ignorée ({str(e)[:60]})")

        # Niveau 3 : PDF scanné (image) -> rendu PNG via pdftoppm + Vision LLM
        try:
            with tempfile.TemporaryDirectory() as tmpdir:
                pdf_path = os.path.join(tmpdir, "statement.pdf")
                out_prefix = os.path.join(tmpdir, "page")
                with open(pdf_path, "wb") as f:
                    f.write(content)
                subprocess.run(
                    ["pdftoppm", "-png", "-r", "150", "-f", "1", "-l", "2", pdf_path, out_prefix],
                    capture_output=True,
                    timeout=20,
                    check=False,
                    **_NO_CONSOLE,
                )
                page_files = sorted(glob.glob(f"{out_prefix}*.png"))
                all_vision_items: List[Dict[str, Any]] = []
                for pfile in page_files:
                    with open(pfile, "rb") as pf:
                        img_bytes = pf.read()
                    v_items, v_notes = await self.parse_image_bytes(
                        img_bytes, ref_date=ref_date, vision_model=vision_model
                    )
                    all_vision_items.extend(v_items)
                    for n in v_notes:
                        if n not in notes:
                            notes.append(n)
                if all_vision_items:
                    return all_vision_items, notes
        except Exception as e:
            notes.append(f"Rendu visuel PDF indisponible ({str(e)[:60]})")

        return [], notes

    def parse_text_lines(self, text: str, ref_date: Optional[date] = None) -> List[Dict[str, Any]]:
        items: List[Dict[str, Any]] = []
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        current_section_date: Optional[date] = None
        pending_merchant: Optional[str] = None

        for line in lines:
            if len(line) < 3:
                continue

            # 1. Filtrer immédiatement toute ligne de synthèse ("Débit sur le mois", "Total", "Solde", etc.)
            # et réinitialiser pending_merchant pour ne jamais associer un total au commerçant précédent !
            if is_bank_summary_or_metadata_line(line):
                pending_merchant = None
                continue

            # Ignorer les lignes explicitement créditrices (+200,00 €) sans montant débité sur la même ligne
            has_explicit_credit = bool(
                re.search(r"(?:^|\s)\+\s*\d+(?:[.,]\d{1,2})?\s*(?:€|eur)?\b", line, re.IGNORECASE)
            )
            has_explicit_debit = bool(re.search(r"(?:^|\s)-\s*\d", line))
            if has_explicit_credit and not has_explicit_debit:
                pending_merchant = None
                continue

            line_date = extract_date_from_text(line, ref_date=ref_date)
            line_amt = extract_amount_from_text(line)

            # En-tête de section contenant uniquement une date (ex: "Lundi 5 octobre")
            if line_date is not None and line_amt is None:
                cleaned_rest = clean_merchant_heuristically(line)
                current_section_date = line_date
                if cleaned_rest and not is_forbidden_summary_merchant(cleaned_rest):
                    pending_merchant = cleaned_rest
                else:
                    pending_merchant = None
                continue

            # Ligne complète avec Date + Libellé + Montant
            if line_date is not None and line_amt is not None and line_amt > 0:
                current_section_date = line_date
                merch = clean_merchant_heuristically(line)
                if is_forbidden_summary_merchant(merch) and pending_merchant:
                    merch = pending_merchant
                if not is_forbidden_summary_merchant(merch):
                    items.append(
                        {
                            "raw_text": line,
                            "clean_merchant": merch,
                            "amount": line_amt,
                            "date": line_date,
                        }
                    )
                pending_merchant = None
                continue

            # Ligne avec Montant (sans date sur la même ligne)
            if line_amt is not None and line_amt > 0:
                line_cleaned_merch = clean_merchant_heuristically(line)
                if not is_forbidden_summary_merchant(line_cleaned_merch):
                    merchant = line_cleaned_merch
                elif pending_merchant and not is_forbidden_summary_merchant(pending_merchant):
                    merchant = pending_merchant
                else:
                    # Montant orphelin sans commerçant valide : on l'ignore pour éviter les faux débits
                    pending_merchant = None
                    continue

                combined_raw = f"{pending_merchant or ''} {line}".strip()
                if not is_bank_summary_or_metadata_line(combined_raw):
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
                cleaned_candidate = clean_merchant_heuristically(line)
                if cleaned_candidate and not is_forbidden_summary_merchant(cleaned_candidate):
                    pending_merchant = cleaned_candidate

        return items

    async def parse_image_bytes(
        self,
        content: bytes,
        ref_date: Optional[date] = None,
        vision_model: Optional[str] = None,
    ) -> Tuple[List[Dict[str, Any]], List[str]]:
        notes: List[str] = []
        try:
            vision_txs, used_model = await self.llm_service.extract_transactions_from_image(
                content, vision_model=vision_model
            )
            if vision_txs:
                clean_vision_txs = [
                    tx
                    for tx in vision_txs
                    if not is_bank_summary_or_metadata_line(str(tx.get("raw_text") or ""))
                    and not is_forbidden_summary_merchant(str(tx.get("clean_merchant") or ""))
                ]
                if clean_vision_txs:
                    notes.append(f"Extrait via Vision IA ({used_model})")
                    return clean_vision_txs, notes
        except Exception as e:
            notes.append(f"Vision IA indisponible ({str(e)[:80]}), bascule sur OCR local.")

        for lang_args in (
            ["-l", "fra", "--psm", "6"],
            ["-l", "eng", "--psm", "6"],
            ["-l", "afr", "--psm", "6"],
            ["--psm", "6"],
        ):
            try:
                proc = subprocess.run(
                    ["tesseract", "stdin", "stdout", *lang_args],
                    input=content,
                    capture_output=True,
                    timeout=20,
                    check=False,
                    **_NO_CONSOLE,
                )
                if proc.returncode != 0:
                    continue
                ocr_text = _decode_bytes(proc.stdout)
                if ocr_text.strip():
                    parsed = self.parse_text_lines(ocr_text, ref_date=ref_date)
                    if parsed:
                        notes.append("Extrait via OCR Tesseract local")
                        return parsed, notes
            except FileNotFoundError:
                notes.append("Tesseract OCR non installé sur le système.")
                break
            except Exception as e:
                notes.append(f"Erreur OCR: {str(e)}")
                break

        return [], notes
