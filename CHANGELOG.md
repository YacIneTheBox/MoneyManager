# Changelog — Aura Money (MoneyManager)

Tous les changements notables apportés au projet sont documentés dans ce fichier (également disponible dans [`changes log.md`](./changes%20log.md)).

---

## [1.2.0] — 2026-12-10

### Synchronisation bancaire Enable Banking fiabilisée & Import texte pour Nickel
- **Support *Restricted production* HTTPS & navigateur Linux (`app/main.py`, `bank_sync.py`, `BankSyncCard.tsx`, migration `0009`)** :
  - Préservation exacte de `redirect_url` (`_validate_bank_redirect_url`), port dynamique `AURA_PORT`, diagnostic `POST /bank/config/test`, préréglage `https://localhost/bank/callback` et finalisation manuelle `POST /bank/callback/complete` (collage d'URL de retour ou code).
  - Ouverture navigateur corrigée hors `LD_LIBRARY_PATH` PyInstaller (`_open_external_url`, `open-browser`, bouton copier), remontée des erreurs Enable Banking exactes et support optionnel des opérations `PDNG` avec fusion `PDNG → BOOK` sans doublon.
- **Alternative zéro capture d'écran pour Nickel (`POST /transactions/ingest/preview-text`, `llm_client.py`, `ingestion_service.py`, `TransactionsTab.tsx`)** :
  - Parsing des dates relatives françaises (*Aujourd'hui*, *Hier*, *Avant-hier*), filtrage des crédits (`+… €`), et bouton *Coller depuis ma banque* ouvrant directement l'aperçu avant import.

---

## [1.1.0] — 2026-12-09

### Clarification « Hors budget / Reste à vivre » & Refonte UI « Registre Clair »
- **Calcul (`app/services/calculator.py`, `app/schemas.py`, `app/routers/experience.py`)** :
  - Les opérations **« Hors budget »** ne sont retirées que de la somme totale du compte bancaire, jamais du `Reste à vivre` du mois (`net_cycle_pool` / `remaining_liquid_pool`).
  - Les entrées de salaire/revenus (`is_income_credit_tx`) n'annulent plus les dépenses nettes du cycle dans `get_cycle_spent_liquid`.
  - Exposition des composantes du calcul (`monthly_income`, `fixed_bills_total`, `base_savings_amount`, `initial_monthly_pool`, `average_remaining_daily`).
- **Interface & Craft (`DashboardTab.tsx`, `QuickAddDialog.tsx`, `Header.tsx`, `NavigationTabs.tsx`, `index.css`)** :
  - Refonte en registre unifié à 3 colonnes expliquant en direct *Budget pour aujourd'hui*, *Reste à vivre ce mois* (équation complète) et *Somme totale sur le compte*, avec bouton `<BudgetScopeMenu>` direct dès l'accueil et suppression des boutons `+` redondants.
  - Palette *Registre Clair* / *Ardoise Profonde* sans violet, contraste WCAG AA, courbes `ease-out` et retour tactile.
- **Tests & Binaires `1.1.0`** : **171 tests backend + 6 tests frontend verts**, recompilation PyInstaller + Tauri v2.

---

## [1.0.1] — 2026-12-08

### Ajustement budgétaire « Hors budget »
- **Déduction du reste à vivre (`app/services/calculator.py`, `app/schemas.py`, `app/main.py`)** : les sorties marquées **« Hors budget »** (`excluded_cycle_spent` via `get_cycle_excluded_liquid`) sont désormais déduites de `net_cycle_pool` / `remaining_liquid_pool` (*Reste à vivre*), tout en restant exclues des enveloppes, de `database_spent_total` et des statistiques de dépenses.
- **UI, Tests & Packaging `1.0.1`** : précision du libellé dans `budgetScope.ts`, test `test_excluded_transaction_is_gone_from_remaining_liquid_pool` dans `tests/test_budget_scope.py` (170 tests backend + 5 tests frontend), et recompilation bureau PyInstaller + Tauri v2 en `1.0.1`.

---

## [1.0.0] — 2026-12-04

### Refonte UI/UX Néobanque Responsive & Recompilation
- **Design System & Confidentialité** (`frontend/src/index.css`, `utils/format.ts`, `BudgetContext.tsx`, `BalanceChart.tsx`) : Mode Clair `#F8FAFC`/`#FFFFFF` ↔ Mode Sombre natif `#09090B`/`#18181B`, accent Vert Émeraude `#10B981`, `tabular-nums`, et bouton Œil `privacyMode` (`•••• €`).
- **Navigation Responsive Hybride** (`NavigationTabs.tsx`, `Header.tsx`, `App.tsx`, `QuickAddDialog.tsx`) : barre latérale sur desktop + *Bottom Tab Bar* 4 onglets sur mobile (`Accueil`, `Comptes`, `Virements`, `Analyses`) + menu Outils mobile.
- **Écrans refondus et nouveaux onglets** :
  - `DashboardTab.tsx` : carte dotation du jour, 4 actions rapides réelles (*Ajouter*, *Virer*, *Simuler*, *Aura IA*), opérations groupées par date (*Aujourd'hui*, *Hier*).
  - `AccountsTab.tsx` : patrimoine net, carrousel/grille des comptes, réglages du compte actif, stratégie d'épargne (slider % + arrondis), synchro bancaire et onglet *Tirelires & Charges fixes*.
  - `TransfersTab.tsx` : flux dédié de virement interne entre comptes avec historique et annulation.
  - `AnalysesTab.tsx` : cycle actuel / précédent, score *Aura Replay*, graphique Anneau SVG / Courbe, enveloppes éditables et *Radar budgétaire*.
- **Version `1.0.0`, tests & recompilation** : tests frontend (`5 pass`), suite backend pytest et build natif PyInstaller + Tauri v2.

---

## [0.9.1-proto] — 2026-12-04

### Prototype UI/UX Néobanque Responsif
- **Aperçu interactif & composant React mono-fichier** (`frontend/src/prototypes/AuraMoneyFintechPrototype.tsx`) sans modification de `App.tsx` tant que le design n'est pas validé :
  - Bascule *Mobile (Bottom Tab Bar)* ↔ *Desktop Tauri* et *Mode Clair (`#F8FAFC`)* ↔ *Mode Sombre (`#09090B`)*, typographie `tabular-nums` et zones cliquables ≥ 44×44 px.
  - 4 onglets alignés exclusivement sur les fonctionnalités réelles d'Aura Money (*Accueil*, *Comptes & Épargne*, *Virements internes*, *Analyses & Radar*).

---

## [0.9.0] — 2026-11-24

### 1. Accueil & Expérience Utilisateur
- **Onboarding 3 étapes & Mode Démo 1 clic** (`app/routers/experience.py`, `OnboardingModal.tsx`).
- **Thème double Nordique Clair ↔ Obsidian Sombre + Auto OS** (`frontend/src/utils/theme.ts`, `Header.tsx`, `index.css`, `BalanceChart.tsx`).
- **Verrouillage automatique sur inactivité** (`auto_lock_minutes` dans `BudgetContext.tsx` & `SettingsTab.tsx`, migration Alembic `0008`).

### 2. Intelligence Financière Avancée
- **Dépenses partagées & Avances de frais** (`POST /transactions/{id}/split`, `POST /transactions/{id}/settle-advance`, `SplitTransactionModal.tsx`, suivi dans `InsightsPanel.tsx`).
- **Plafonds d'enveloppes mensuels par catégorie** (`CategoryBudget`, `GET/PUT/DELETE /category-budgets`, éditeur direct sur `DashboardTab.tsx`).
- **Bilan du cycle « Aura Replay »** (`GET /budget/cycle-recap`, `CycleRecapModal.tsx`).
- **Assistant Aura Actionnable** (`proposed_action` avec confirmation en 1 clic dans `AssistantPanel.tsx`).
- **Correctif SQLAlchemy** : `synchronize_session="fetch"` sur l'invalidation des `BalanceSnapshot` (`app/models.py`).
- **Sauvegardes, Tests & Packaging `0.9.0`** : prise en charge de `category_budgets` et `auto_lock_minutes` dans `app/routers/backup.py`, suite `tests/test_v09_features.py` (169 tests backend + 4 tests frontend) et recompilation complète Tauri v2 + PyInstaller en `0.9.0`.

---

## [0.8.0] — 2026-11-19

### 1. Refonte & Fiabilisation de l'Assistant « Demander à Aura »
- **6 nouvelles intentions déterministes** ajoutées dans `app/services/assistant.py` et `app/routers/assistant.py` (`fixed_bills`, `savings_goals`, `upcoming_events`, `net_worth`, `comparison`, `breakdown`).
- **Mémoire conversationnelle multi-tour** (`AssistantConversationContext` + `parse_question_with_context`) pour les relances courtes (*« Et le mois dernier ? »*, *« Et en restos ? »*, *« Et à 50 € ? »*).
- **Cohérence budgétaire de `compute_spending`** : alignement sur `budget_date_expr()` et sur les comptes inclus dans le budget.
- **Fallback IA plus robuste** : normalisation des catégories françaises (`"Courses"` → `"Groceries"`), support de `categories` et `scope`, et retour explicite d'un `ai_warning` en cas d'indisponibilité de l'IA.
- **UI `AssistantPanel.tsx`** : suivi multi-tour, liste repliable des opérations correspondantes (`matched_transactions`), bandeau `ai_warning`, bouton *Nouvelle discussion*.

### 2. Architecture Modulaire, Précision Monétaire & Pagination
- **Découpage de `app/main.py` en routeurs FastAPI modulaires** : `app/routers/auth.py`, `app/routers/assistant.py`, `app/routers/backup.py`, `app/routers/insights.py`, `app/routers/catalog.py`.
- **Précision monétaire** : utilitaire `round_money()` basé sur `Decimal` (`ROUND_HALF_UP`) dans `app/services/calculator.py`.
- **Pagination & filtrage** : paramètres `limit`, `offset`, `search`, `category`, `tag` sur `GET /transactions` et pagination 25/50/100 dans `TransactionsTab.tsx`.

### 3. Sécurité, Sauvegardes Chiffrées & Packaging Desktop (Tauri)
- **Anti-bruteforce Aura Vault** : `VaultBruteForceGuard` dans `app/services/auth_service.py` (verrouillage progressif HTTP `429` + `Retry-After` après 5 échecs).
- **Sauvegarde & Export** (`app/routers/backup.py` + `BackupCard.tsx`) : export CSV UTF-8, export JSON, sauvegarde/restauration chiffrée portable **AES-256-GCM + PBKDF2-HMAC-SHA256**, et vue diagnostic/empreinte de la clé SQLCipher (`GET /backup/key-info`).
- **Port local dynamique Tauri** : allocation automatique d'un port libre si `8000` est occupé (`frontend/src-tauri/src/main.rs` + `resolveApiBase` dans `frontend/src/services/api.ts`).
- **Harmonisation des versions en `0.8.0`** et mise à jour de `packaging/aura-engine.spec`.

### 4. Qualité Logicielle, Tests & CI/CD
- **CI GitHub Actions** (`.github/workflows/ci.yml`) sur `push` et `pull_request`.
- **Tests unitaires Frontend** (`frontend/scripts/run-tests.mjs` + `frontend/src/__tests__/core.test.ts`).
- **Tests Backend étendus** (`tests/test_improvements.py`, 163 tests verts au total).

### 5. Nouvelles Fonctionnalités Produit
- **Remboursements / Crédits** (`is_refund`, préfixe `+`, bascule dans `QuickAddDialog.tsx`, impact exact sur solde et dépenses nettes).
- **Radar budgétaire** (`GET /budget/insights` + `InsightsPanel.tsx`) : détection automatique des abonnements et hausses de tarif, suivi en 1 clic en charge fixe, alertes d'enveloppes par catégorie.
- **Tags `#...` & Actions par lot** (`POST /transactions/bulk` + barre d'actions groupées dans `TransactionsTab.tsx`).

### 6. Refonte UI — Option 2 « Nordique Clair — Banque Privée »
- **Palette & Design System** (`tailwind.config.js`, `index.html`, `index.css`) : fond lin chaud (`#F7F6F2`), cartes blanches (`#FFFFFF`), encre (`#14181F`), accent Vert Forêt (`#146C43`), contraste harmonisé sur l'ensemble des écrans et modales.
- **En-tête éditorial unifié** (`Header.tsx`, `App.tsx`) avec navigation pilules intégrée, boutons *Demander à Aura* et *+ Ajouter*.
- **Tableau de bord éditorial** (`DashboardTab.tsx`, `BalanceChart.tsx`) : carte héro + courbe Vert Forêt intégrée, mini-simulateur d'achat express + enveloppes du cycle, patrimoine/tirelires et micro-épargne.

