# Changelog — Aura Money (MoneyManager)

Tous les changements notables apportés au projet sont documentés dans ce fichier.

---

## [1.2.0] — 2026-12-10

### 1. Fiabilisation complète de la synchronisation Open Banking (Enable Banking)
- **Flux HTTPS *Restricted production* & collage manuel (`app/main.py`, `app/schemas.py`, `BankSyncCard.tsx`)** :
  - Conservation stricte de l'URL de redirection (`_validate_bank_redirect_url` sans suppression du `/` final), adaptation dynamique au port `AURA_PORT` (`_default_bank_redirect_url`), et préréglages 1 clic (`HTTPS Restricted prod` `https://localhost/bank/callback` vs `Sandbox local HTTP`).
  - Ajout de `POST /bank/callback/complete` et d'un panneau persistant **Finaliser** permettant de coller l'URL de retour HTTPS (`?code=…&state=…`) ou le code d'autorisation directement dans Aura Money, sans serveur HTTPS local.
- **Navigateur système sous Linux / PyInstaller (`_open_external_url`, `POST /bank/connections/{id}/open-browser`)** :
  - Restauration/nettoyage de `LD_LIBRARY_PATH` avant l'appel à `xdg-open` / `open` pour éviter les échecs depuis le sidecar compilé PyInstaller `--onefile`, avec bouton *Copier le lien* de secours.
- **Diagnostic, erreurs détaillées & paiements carte en attente (`bank_sync.py`, `models.py`, migration `0009`)** :
  - Conservation du message d'erreur JSON réel d'Enable Banking (`_extract_error_detail`), ajout du bouton **Tester la configuration** (`POST /bank/config/test`) avec alertes HTTP/HTTPS, et journalisation complète côté `_background_bank_sync`.
  - Option *Inclure les paiements carte en attente (`PDNG`)* (`bank_include_pending`, migration Alembic `0009`), avec fusion automatique sans doublon lorsqu'un paiement `PDNG` (`pdng:...`) passe comptabilisé (`BOOK`).

### 2. Import rapide sans capture d'écran pour Nickel & espaces bancaires web
- **Nouvel endpoint `POST /transactions/ingest/preview-text` (`app/main.py`, `ingestion_service.py`, `llm_client.py`)** :
  - Prise en charge des dates relatives françaises (*Aujourd'hui*, *Hier*, *Avant-hier*) dans `extract_date_from_text` et filtrage strict des lignes créditrices (`+… €`) dans `parse_text_lines`.
  - Ajout du panneau **« Coller depuis ma banque (Nickel, espace web…) »** dans `TransactionsTab.tsx` relié au modal `IngestionPreviewModal.tsx` (détection des doublons et catégorisation IA avant import), accompagné d'une explication claire dans `BankSyncCard.tsx` sur la contrainte QWAC/ACPR de l'API directe Nickel (`psdapistore.nickel.eu`).

---

## [1.1.0] — 2026-12-09

### 1. Clarification des règles « Hors budget / Reste à vivre » & Revenus entrants
- **Règle « Hors budget » corrigée (`app/services/calculator.py`, `app/main.py`)** :
  - Une dépense marquée **« Hors budget »** (`exclude_from_budget = True`) est **retirée uniquement de la somme totale du compte** (`current_bank_balance`), et **ne diminue plus le Reste à vivre du mois** (`remaining_liquid_pool` / `net_cycle_pool`).
  - `excluded_cycle_spent` reste calculé et renvoyé à titre purement informatif pour l'afficher sous la somme totale en banque.
- **Séparation des salaires/revenus entrants (`is_income_credit_tx` dans `calculator.py`, `experience.py`, `assistant.py`, `utils/format.ts`)** :
  - Un crédit entrant de type `Salaire` / `Paie` / `CAF` n'est plus traité comme un remboursement d'achat dans `get_cycle_spent_liquid` : il n'efface plus les dépenses réelles du mois et ne fausse plus le cumul du mode *Report direct*.
- **Équation transparente (`app/schemas.py` & `calculator.py`)** :
  - Exposition explicite de `monthly_income`, `fixed_bills_total`, `base_savings_amount`, `initial_monthly_pool` et `average_remaining_daily` dans `BudgetCalculationResponse`.

### 2. Refonte UI/UX « Registre Clair » (`impeccable`, `emil-design-eng`, `craft-floor`)
- **Accueil en Registre à 3 colonnes unifié (`DashboardTab.tsx`)** :
  - Suppression de l'empilement de cartes et du doublon du bouton flottant `+ Ajouter` (`QuickAddDialog.tsx`).
  - Affichage séparé et lisible : *Budget pour aujourd'hui* (avec bascule *Lissé* ↔ *Report direct* et explication du report sans abréviation `/ X €/j`), *Reste à vivre ce mois* (équation complète visible + lien direct *Modifier revenu & charges*), et *Somme totale sur le compte* (mention explicite du total *Hors budget*).
  - Contrôle direct `<BudgetScopeMenu>` sur chaque ligne des opérations récentes et badges distinctifs `Revenu entrant` / `Hors budget · solde seul`.
- **Finition, Accessibilité & Contraste (`index.css`, `NavigationTabs.tsx`, `Header.tsx`, `AnalysesTab.tsx`, `AccountsTab.tsx`, `TransfersTab.tsx`)** :
  - Palette *Registre Clair* (`#F3F5F7` / `#FFFFFF`) ↔ *Ardoise Profonde* (`#0B0E14` / `#131822`), contraste texte/placeholder ≥ 4.5:1, zéro couleur violette, transitions ciblées (`cubic-bezier(0.23, 1, 0.32, 1)`), feedback `:active { scale(0.97) }`, ouverture instantanée au clavier (`Ctrl+N`), et `prefers-reduced-motion` respecté.
- **Tests & Compilation `1.1.0`** :
  - **171 tests backend verts** (dont `test_excluded_transaction_only_reduces_total_balance_not_remaining_pool` et `test_salary_credit_does_not_erase_cycle_spending`) + **6 tests frontend verts** + recompilation complète PyInstaller + Tauri v2 en `1.1.0`.

---

## [1.0.1] — 2026-12-08

### Ajustement budgétaire « Hors budget »
- **Déduction du reste à vivre mensuel (`app/services/calculator.py`, `app/schemas.py`, `app/main.py`)** :
  - Lorsqu'une opération d'un compte inclus au budget est marquée **« Hors budget »** (`exclude_from_budget = True`), sa somme nette (`excluded_cycle_spent` via `BudgetEngine.get_cycle_excluded_liquid`) est désormais déduite du pool du cycle (`net_cycle_pool` / `remaining_liquid_pool` — *Reste à vivre*), comme de l'argent réellement sorti.
  - Elle reste exclue des statistiques et suivis de dépenses quotidiennes/catégorielles (`database_spent_total`, `median_daily_spend`, enveloppes `CategoryBudget`, jauges quotidiennes et répartitions *Analyses* / *Aura Replay*).
- **Interface, tests & packaging `1.0.1`** :
  - Mise à jour du libellé descriptif dans `frontend/src/components/transactions/budgetScope.ts` et du schéma `BudgetCalculationResponse` dans `frontend/src/types/index.ts`.
  - Ajout du test de non-régression `test_excluded_transaction_is_gone_from_remaining_liquid_pool` dans `tests/test_budget_scope.py` (**170 tests backend + 5 tests frontend verts**) et recompilation complète en `1.0.1`.

---

## [1.0.0] — 2026-12-04

### Refonte UI/UX Néobanque Responsive Complète & Recompilation
- **Design System Clair / Sombre Vert Émeraude & Accessibilité (`index.css`, `BalanceChart.tsx`, `utils/format.ts`)** :
  - Mode Clair néobanque (`#F8FAFC` / `#FFFFFF` / `#E2E8F0`) ↔ Mode Sombre natif (`#09090B` / `#18181B` / `#27272A`) avec accent **Vert Émeraude** (`#10B981` / `#059669`), chiffres tabulaires (`tabular-nums`) et zones interactives ≥ 44×44 px.
  - **Mode Confidentialité (`privacyMode` dans `BudgetContext.tsx`)** : bouton Œil dans l'en-tête et le tableau de bord masquant tous les montants en `•••• €` (y compris sur la courbe de solde).
- **Navigation Responsive Hybride (`NavigationTabs.tsx`, `Header.tsx`, `App.tsx`, `QuickAddDialog.tsx`)** :
  - *Desktop* : barre latérale fixe regroupant les 4 vues principales (*Accueil*, *Comptes*, *Virements*, *Analyses*) et les outils (*Opérations & Import*, *Tirelires & Charges*, *Simulateur & Stress*, *Calendrier*, *Paramètres*).
  - *Mobile (< lg)* : **Bottom Tab Bar** à 4 onglets + menu *Outils & Réglages* dans l'en-tête et bouton `+` repositionné au-dessus de la barre basse.
- **Refonte des 4 écrans principaux connectés au moteur FastAPI** :
  - **Accueil (`DashboardTab.tsx`)** : carte héro dotation quotidienne + 4 actions rapides (*Ajouter*, *Virer*, *Simuler*, *Aura IA*), saisie rapide, aperçu patrimoine/calendrier et opérations groupées par date (*Aujourd'hui*, *Hier*) avec partage de dépense (`SplitTransactionModal`).
  - **Comptes (`AccountsTab.tsx`)** : bandeau patrimoine net, carrousel/grille de sélection de compte, bascule d'inclusion au budget quotidien, slider d'objectif d'épargne mensuel, micro-épargne par arrondi, synchro Open Banking et accès direct aux *Tirelires & Charges fixes*.
  - **Virements (`TransfersTab.tsx`)** : nouveau flux sans friction de virement interne entre comptes (`Depuis` / `Vers`, inversion en 1 clic, puces `+50 / +100 / +250 €`, contrôle de solde, confirmation et historique annulable).
  - **Analyses (`AnalysesTab.tsx`)** : sélecteur *Cycle actuel / Cycle précédent*, score *Aura Replay*, double vue graphique *Anneau SVG par catégorie* ↔ *Courbe de trajectoire*, éditeur d'enveloppes mensuelles et *Radar budgétaire* (`InsightsPanel`).
- **Tests, Versionnage & Packaging `1.0.0`** : ajout de tests unitaires (`frontend/src/__tests__/core.test.ts`), harmonisation en `1.0.0` et recompilation complète (**PyInstaller** + **Tauri v2**).

---

## [0.9.1-proto] — 2026-12-04

### Prototype UI/UX Néobanque Responsif (Design à valider avant déploiement)
- **Artefact interactif HTML autonome** (`aura_money_fintech_prototype.html`) & **composant React mono-fichier** (`frontend/src/prototypes/AuraMoneyFintechPrototype.tsx`) :
  - **Double format interactif** : bascule instantanée entre *Vue Mobile (390px + Bottom Tab Bar à 4 onglets, cibles ≥ 44×44 px)* et *Vue Desktop Tauri (rail latéral + grille multi-colonnes)*.
  - **Palette Clair / Sombre native** : Mode Clair (`#F8FAFC` / `#FFFFFF`) ↔ Mode Sombre (`#09090B` / `#18181B`) avec accent Vert Émeraude (`#10B981`), chiffres tabulaires (`tabular-nums`) et boutons ≥ 44 px.
  - **Strict respect du périmètre métier d'Aura Money** (exclusion volontaire des cartes bancaires, codes PIN/CVV, IBAN et virements tiers externes) :
    - *Accueil* : dotation quotidienne disponible, reste à vivre, confidentialité (`•••• €`), Aura Vault lock, actions rapides réelles (*Ajouter*, *Virer*, *Simuler*, *Aura IA*), opérations groupées par date sans heures fictives.
    - *Comptes* : patrimoine net, carrousel/grille des comptes réels, inclusion au budget, objectif d'épargne mensuel, micro-épargne par arrondi, tirelires et charges fixes.
    - *Virements* : virement interne sans friction entre comptes avec historique et annulation.
    - *Analyses* : bascule cycle actuel/précédent, score Aura Replay, graphiques Anneau / Courbe SVG, enveloppes par catégorie éditables et radar budgétaire (*Avances `#avance`*, hausses et calendrier).

---

## [0.9.0] — 2026-11-24

### 1. Accueil & Expérience Utilisateur
- **Onboarding guidé au 1er lancement + Mode Démo en 1 clic** (`app/routers/experience.py` + `frontend/src/components/onboarding/OnboardingModal.tsx`) :
  - Détection automatique d'une base vierge (`GET /onboarding/status`) et assistant en 3 étapes (*Revenu & jour de paie → Solde courant, épargne cible & Livret A → Charges fixes principales* via `POST /onboarding/complete`).
  - Bouton **« Explorer en démo »** (`POST /onboarding/demo`, également disponible dans *Paramètres*) qui génère un jeu de données complet (comptes, charges, tirelires, plafonds d'enveloppes, événements calendrier, abonnement Spotify en hausse et avance partagée).
- **Double thème dynamique : Nordique Clair ↔ Obsidian Sombre (+ Automatique OS)** (`frontend/src/utils/theme.ts`, `tailwind.config.js`, `index.css`, `Header.tsx`, `BalanceChart.tsx`) :
  - Variables CSS dynamiques permettant de basculer instantanément depuis l'en-tête entre *Nordique Clair* (Vert Forêt), *Obsidian Sombre* (Or chaud) et *Automatique (selon l'OS)*, y compris sur les courbes SVG.
- **Verrouillage automatique par inactivité (Auto-Lock)** (`BudgetContext.tsx`, `SettingsTab.tsx`, migration Alembic `0008`) :
  - Délai configurable (*Désactivé*, *2*, *5*, *15* ou *30 minutes*) dans les paramètres d'Aura Vault verrouillant automatiquement la session en l'absence d'activité clavier/souris.

### 2. Intelligence Financière Avancée
- **Dépenses partagées & Avances de frais (*Split Transaction*)** (`POST /transactions/{id}/split`, `POST /transactions/{id}/settle-advance`, `SplitTransactionModal.tsx`, `InsightsPanel.tsx`) :
  - Découpe une addition avancée pour des proches en *Ma part personnelle* (seule comptée dans la dotation et la médiane) + *Avance hors-budget* (`#avance`), sans fausser le solde réel du compte.
  - Suivi des avances à récupérer dans le *Radar budgétaire* avec bouton **« Remboursé »** en 1 clic qui recrédite automatiquement le compte bancaire.
- **Plafonds d'enveloppes mensuels par catégorie** (`CategoryBudget` via migration `0008`, `GET/PUT/DELETE /category-budgets`, `DashboardTab.tsx`, `insights.py`) :
  - Définition de vrais budgets cibles par poste (*Courses*, *Restos*, *Loisirs*, *Shopping*…) directement depuis la carte *Enveloppes du cycle* avec barres de progression et statuts *OK / Vigilance (≥80 %) / Dépassé*.
- **Bilan de fin de cycle (« Aura Replay / Wrapped »)** (`GET /budget/cycle-recap`, `CycleRecapModal.tsx`) :
  - Fiche récapitulative du cycle en cours ou du cycle précédent : score de régularité `/100`, épargne nette réellement dégagée (% du revenu), médiane/jour, arrondis cumulés, évolution vs cycle précédent, top 3 enseignes et top 3 catégories.
- **Assistant Aura « Actionnable »** (`parse_action_request` dans `app/services/assistant.py`, `app/routers/assistant.py`, `AssistantPanel.tsx`) :
  - Prépare des propositions d'actions validables en 1 clic (sans écriture automatique non confirmée) : créer une tirelire, ajouter une charge fixe, planifier une sortie au calendrier, enregistrer une dépense ou convertir un achat simulé en dépense réelle.
- **Correctif SQLAlchemy (`StaleDataError`)** dans `app/models.py` (`_invalidate_stale_balance_snapshots` passe en `synchronize_session="fetch"`).
- **Sauvegardes, Versions & Compilation `0.9.0`** :
  - Inclusion des plafonds `category_budgets`, `onboarding_completed` et `auto_lock_minutes` dans l'export/restauration JSON & AES-256-GCM (`app/routers/backup.py`).
  - Suite de tests dédiée (`tests/test_v09_features.py` — **169 tests backend + 4 tests frontend verts**) et harmonisation/recompilation complète en `0.9.0` (`app/main.py`, `frontend/package.json`, `tauri.conf.json`, `Cargo.toml`, sidecar PyInstaller + binaire desktop Tauri).

---

## [0.8.0] — 2026-11-19

### 1. Refonte & Fiabilisation de l'Assistant « Demander à Aura »
- **6 nouvelles intentions déterministes** ajoutées dans `app/services/assistant.py` et `app/routers/assistant.py` (en plus de `spending`, `balance`, `allowance_today`, `daily_target`, `projection`, `purchase`) :
  - `fixed_bills` : consultation des charges fixes mensuelles actives et de leur détail.
  - `savings_goals` : état d'avancement des tirelires / objectifs d'épargne.
  - `upcoming_events` : sorties et événements budgétés à venir au calendrier.
  - `net_worth` : patrimoine global (comptes budget + épargne/livrets) et consultation d'un compte précis (Livret A, LDDS, PEL…).
  - `comparison` : comparaison des dépenses du cycle en cours face au cycle précédent (globalement ou par catégorie).
  - `breakdown` : répartition complète des dépenses par catégorie (*« Où part mon argent ? »*).
- **Mémoire conversationnelle multi-tour** : `AssistantAskRequest` accepte un champ `context` (`AssistantConversationContext`) et `parse_question_with_context()` résout les relances courtes (*« Et le mois dernier ? »*, *« Et en restos ? »*, *« Et chez Lidl ? »*, *« Et à 50 € ? »*).
- **Correction de cohérence budgétaire dans `compute_spending`** : utilisation de `budget_date_expr()` (`COALESCE(budget_date, date)`) et filtrage sur les comptes inclus dans le budget afin d'être aligné avec le tableau de bord.
- **Fallback IA plus robuste et transparent** :
  - Normalisation souple des catégories renvoyées en français par le LLM dans `validate_ai_query()` via `normalize_category()` (ex. `"Courses"` → `"Groceries"`).
  - Support de `categories` (liste) et `scope` (`day`/`week`/`total`) dans les réponses IA.
  - Fin du `except Exception: pass` muet : l'API renvoie désormais `ai_warning` lorsque le fournisseur IA (Ollama ou cloud) est indisponible.
- **Interface `AssistantPanel.tsx` enrichie** :
  - Envoi automatique du contexte du dernier échange pour les questions de suivi.
  - Affichage interactif et repliable des opérations correspondantes (`matched_transactions`).
  - Bandeau d'avertissement si le moteur IA est hors ligne et bouton *« Nouvelle discussion »*.

### 2. Architecture Modulaire, Précision Monétaire & Pagination
- **Découpage de `app/main.py` en routeurs FastAPI par domaine** (`app/routers/`) :
  - `app/routers/auth.py` : authentification Aura Vault + protection anti-bruteforce.
  - `app/routers/assistant.py` : endpoint `/assistant/ask`.
  - `app/routers/backup.py` : exports CSV/JSON, sauvegardes chiffrées AES-256-GCM, restauration et infos clé SQLCipher.
  - `app/routers/insights.py` : radar budgétaire (`/budget/insights`) et actions par lot (`/transactions/bulk`).
  - `app/routers/catalog.py` : charges fixes, tirelires, règles commerçants et calendrier.
- **Précision monétaire (`round_money`)** : introduction d'un arrondi déterministe `Decimal` (`ROUND_HALF_UP`) dans `app/services/calculator.py`, utilisé pour les soldes et calculs budgétaires afin d'éviter les dérives flottantes IEEE 754.
- **Pagination & filtrage enrichi des transactions** :
  - Backend `GET /transactions` enrichi avec les paramètres optionnels `limit`, `offset`, `search`, `category` et `tag`.
  - Frontend `TransactionsTab.tsx` doté d'une pagination configurable (25 / 50 / 100 opérations par page) pour rester fluide sur plusieurs années d'historique.

### 3. Sécurité, Sauvegardes Chiffrées & Packaging Desktop (Tauri)
- **Protection anti-bruteforce sur Aura Vault** (`VaultBruteForceGuard` dans `app/services/auth_service.py`) : verrouillage progressif (HTTP `429 Too Many Requests` + en-tête `Retry-After`) après 5 tentatives erronées sur `/auth/unlock`, `/auth/change-password` et `/auth/disable`.
- **Sauvegarde, Export & Gestion de la clé SQLCipher** (`app/routers/backup.py` + `frontend/src/components/settings/BackupCard.tsx`) :
  - `GET /backup/key-info` : affiche le statut du chiffrement AES-256, l'emplacement de `db.key` et son empreinte SHA-256 sans jamais exposer la clé brute.
  - `GET /backup/export/csv` : export CSV UTF-8 (avec BOM Excel) des transactions (avec type débit/remboursement, compte et tags).
  - `GET /backup/export/json` : export JSON complet (hors secrets et clés privées).
  - `POST /backup/export/encrypted` & `POST /backup/restore/encrypted` : création et restauration idempotente de sauvegardes portables chiffrées **AES-256-GCM + PBKDF2-HMAC-SHA256 (600 000 itérations)**.
- **Port local dynamique pour le sidecar Tauri** :
  - `frontend/src-tauri/src/main.rs` vérifie si le port `8000` est libre et alloue sinon automatiquement un port local disponible transmis au sidecar (`AURA_PORT`) et injecté dans la WebView (`window.__AURA_API_PORT__`), lu dynamiquement par `resolveApiBase()` dans `frontend/src/services/api.ts`.
  - Mise à jour de la CSP (`tauri.conf.json` & `app/main.py`) et du CORS loopback pour accepter tout port local `127.0.0.1:*` tout en continuant de rejeter les origines externes.
- **Harmonisation des versions en `0.8.0`** : alignement entre `app/main.py`, `frontend/package.json`, `frontend/src-tauri/tauri.conf.json` et `frontend/src-tauri/Cargo.toml`.
- **Packaging PyInstaller** : ajout des routeurs `app.routers.*` et `cryptography.hazmat.primitives.ciphers.aead` dans `packaging/aura-engine.spec`.

### 4. Qualité Logicielle, Tests Frontend & CI/CD
- **Workflow CI automatisé** (`.github/workflows/ci.yml`) : exécution sur chaque `push` et `pull_request` des tests backend (`pytest -v`), de la vérification TypeScript (`tsc --noEmit`), des tests unitaires frontend (`npm test`) et du build Vite (`npm run build`).
- **Suite de tests Frontend** : ajout du runner `frontend/scripts/run-tests.mjs` (esbuild + `node --test`) et des tests `frontend/src/__tests__/core.test.ts`.
- **Nouveaux tests Backend** (`tests/test_improvements.py`) : couverture complète des nouvelles fonctionnalités (163 tests backend au total).

### 5. Nouvelles Fonctionnalités Produit
- **Gestion native des remboursements / crédits** :
  - Support dans `POST /transactions/classify` (`is_refund=True` ou préfixe `+` / mots-clés *remboursement*, *avoir*, *cashback*) et dans `QuickAddDialog.tsx` (bascule *Dépense / Remboursement*).
  - Recrédite automatiquement le compte, réduit la dépense nette du cycle sans fausser l'arrondi à l'euro supérieur ni la médiane, et s'affiche en vert (`+XX,XX €`) dans l'historique.
- **Radar budgétaire : détection d'abonnements & alertes d'enveloppes** (`GET /budget/insights` + `frontend/src/components/dashboard/InsightsPanel.tsx`) :
  - Détecte automatiquement les prélèvements récurrents non suivis dans les charges fixes, signale les hausses de tarif (`+X %`), et permet de les ajouter aux `FixedBill` en un clic.
  - Alerte sur les catégories en dérive ou en dépassement par rapport au cycle précédent.
- **Étiquettes `#tags` & Actions par lot (Bulk Actions)** :
  - Extraction automatique des `#tags` (ex. `#vacances`, `#pro`) sur les transactions, filtrage dédié et synthèse sur le tableau de bord.
  - Sélection multiple dans `TransactionsTab.tsx` avec barre d'actions groupées (`POST /transactions/bulk`) : catégoriser, changer la portée budgétaire, ajouter un tag ou supprimer plusieurs opérations d'un coup.

### 6. Refonte de l'Interface Utilisateur — Option 2 « Nordique Clair — Banque Privée »
- **Système de design clair et apaisant** (`frontend/tailwind.config.js`, `frontend/index.html`, `frontend/src/index.css`) :
  - Palette lin chaud (`#F7F6F2`), cartes blanches pures (`#FFFFFF`) aux bordures pierre douce (`#E7E5DF`), typographie encre profonde (`#14181F`) et accent principal Vert Forêt (`#146C43`).
  - Règles de contraste homogènes (`.theme-nordic`) appliquées à tous les onglets, tableaux, alertes, modales et boutons.
- **Barre supérieure éditoriale unifiée** (`frontend/src/components/layout/Header.tsx`, `frontend/src/App.tsx`) : monogramme circulaire Vert Forêt, navigation en pilules intégrée dans l'en-tête, accès direct à *Demander à Aura* (`⌘K`) et *+ Ajouter* (`Ctrl+N`), et sous-onglets discrets.
- **Tableau de bord éditorial** (`frontend/src/components/dashboard/DashboardTab.tsx`, `BalanceChart.tsx`) :
  - Carte héro 2/3 affichant le reste à vivre du jour en grand format, le solde courant dans un encadré lin chaud et la courbe de trajectoire Vert Forêt intégrée.
  - Carte latérale 1/3 combinant un **mini-simulateur express *« Puis-je acheter ? »*** directement sur l'accueil et les **Enveloppes du cycle** en barres de progression douces.
  - Double carte basse : dernières opérations (avec remboursements en vert et `#tags`), synthèse Patrimoine & Tirelires, encadré micro-épargne par arrondi et sorties calendrier.

