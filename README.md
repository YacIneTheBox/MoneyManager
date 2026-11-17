# 💰 MoneyManager — Gestionnaire de Budget Intelligent & Prédictif

> **Application de pilotage financier personnel 100% locale, alimentée par IA (Ollama), avec calcul adaptatif du reste à vivre quotidien, anticipation par calendrier et simulations d'impact financier.**

---

## ✨ Points Forts & Innovations

- **🔒 100% Local & Privé** : Vos données financières et vos relevés bancaires ne quittent jamais votre machine. Tout est exécuté en local via **SQLite** et des modèles IA open-source hébergés sur votre instance **Ollama**.
- **📊 Reste à Vivre Quotidien Intelligent (*Daily Burn Rate*)** : Calcul en temps réel du montant disponible par jour jusqu'au prochain jour de paie. Utilise la **dépense quotidienne médiane** et **l'amortissement des gros pleins de courses** sur l'ensemble du cycle pour ne pas fausser votre budget quotidien après une grosse dépense ponctuelle.
- **🪙 Micro-Épargne & Arrondi Automatique (*Round-Up Savings*)** : Arrondi virtuel à l'euro supérieur sur chaque dépense pour vous constituer une cagnotte sans effort.
- **🔄 Report Intelligent (*Smart Rollover*)** : Prise en compte de l'excédent ou du déficit du mois précédent selon 3 modes configurables (*lissage*, *report direct*, ou *virement d'épargne*).
- **🛒 Simulateur d'Achat Instantané (*"Puis-je me le permettre ?"*)** : Testez une dépense avant de l'effectuer : l'application calcule instantanément l'impact sur votre solde final, la pénalité sur votre budget journalier, l'impact sur vos objectifs d'épargne et vous délivre un verdict limpide (*Confortable*, *Tendue*, *Dangereuse*). Convertissez-la en dépense réelle en un clic.
- **⚡ Stress-Testing Financier sur 60 jours** : Testez votre résilience face à des chocs (panne de véhicule, inflation courses, retard de salaire, coup dur cumulé) et visualisez votre courbe de trésorerie avec la détection de la date critique de rupture (*cliff date*).
- **🧾 Ingestion Multi-Formats Intelligente** :
  - **Relevés bancaires PDF** : extraction ordonnée en colonnes via `pdftotext -layout` et analyse par LLM textuel local (`qwen2.5:7b-instruct`), avec bascule automatique vers OCR haute résolution (`pdftoppm` + `gemma4:e2b`) pour les PDF scannés.
  - **Captures d'écran bancaires mobiles** : extraction visuelle directe par modèle vision local.
  - **Fichiers CSV** : détection automatique des délimiteurs, encodages et montants.
  - **Filtre Anti-Lignes de Synthèse** : élimination stricte des faux positifs (*"Total des débits"*, *"Débit sur le mois"*, *"Solde au..."*).
  - **Modal de Prévisualisation Interactif** : détection des doublons déjà présents en base et marquage visuel des lignes suspectes avant confirmation.
- **📅 Anticipation des Sorties par Calendrier** : Synchronisation de vos fichiers `.ics` (Google Calendar, Apple Calendar, etc.) avec estimation automatique des coûts prévisibles par IA locale (repas, anniversaires, concerts).
- **🎨 Interface Moderne Obsidian & Or** : Interface monopage (SPA) épurée, sombre et moderne (palette Obsidian `#0b0e14` et touches dorées `#facc15`), découpée en 6 onglets clairs.

---

## 🏗️ Architecture du Projet

```mermaid
graph TD
    subgraph Frontend ["Frontend (SPA Épurée)"]
        UI["Vue d'ensemble · Transactions · Simulations · Calendrier · Objectifs · Paramètres"]
    end

    subgraph Backend ["Backend (FastAPI)"]
        API["Endpoints REST & Validation Pydantic V2"]
        CALC["BudgetEngine (Médiane, Amortissement, Rollover, Stress-Test)"]
        INGEST["IngestionService (PDF Smart Parser, CSV, Vision OCR, Blacklist)"]
        CAL["CalendarService (.ics Parser & Synchro DB)"]
        LLM["LLMService (Client Ollama Local, Vision & Prompt Caching)"]
    end

    subgraph Stockage ["Stockage Local & IA"]
        DB[("SQLite budget.db (Migrations automatiques)")]
        OLLAMA["Ollama Server (qwen2.5:7b-instruct & gemma4:e2b)"]
        POPPLER["Poppler Utils (pdftotext & pdftoppm)"]
    end

    UI --> API
    API --> CALC
    API --> INGEST
    API --> CAL
    INGEST --> POPPLER
    INGEST --> LLM
    CAL --> LLM
    LLM --> OLLAMA
    API --> DB
```

---

## 📋 Prérequis Système

1. **Python 3.11+**
2. **Utilitaires Poppler** (recommandé pour l'extraction optimale des PDF) :
   - **Ubuntu / Debian** : `sudo apt update && sudo apt install -y poppler-utils`
   - **macOS (Homebrew)** : `brew install poppler`
   - **Arch Linux** : `sudo pacman -S poppler`
3. **Ollama** ([https://ollama.com](https://ollama.com)) installé et en cours d'exécution locale :
   ```bash
   # Modèle texte recommandé pour la classification et les relevés
   ollama pull qwen2.5:7b-instruct

   # Modèle multimodal recommandé pour les captures d'écran et PDF scannés
   ollama pull gemma4:e2b
   ```
   *(Note : MoneyManager détecte automatiquement les modèles présents sur votre machine).*

---

## 🚀 Installation & Démarrage Rapide

### 1. Cloner le dépôt et créer l'environnement virtuel

```bash
git clone https://github.com/yacine/MoneyManager.git
cd MoneyManager

python3 -m venv .venv
source .venv/bin/activate
```

### 2. Installer les dépendances (Backend & Frontend)

```bash
# Dépendances Python (application + outils de test et de packaging)
pip install -r requirements-dev.txt

# Dépendances Frontend (React + Vite + TypeScript)
cd frontend
npm install
npm run build
cd ..
```

### 3. Lancer l'application

```bash
# Option A : Mode Production (FastAPI sert le frontend compilé)
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
# Ouvrez ensuite http://localhost:8000

# Option B : Mode Développement Frontend (avec Hot Module Reloading)
# Terminal 1 : Backend
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
# Terminal 2 : Frontend Vite HMR
cd frontend && npm run dev
# Ouvrez http://localhost:5173
```

---

## 🧪 Tests Automatisés

Le projet dispose d'une suite de tests complète avec `pytest`, validant le moteur de calcul, l'ingestion de fichiers, la détection des doublons, et l'ensemble des endpoints d'API :

```bash
# Lancer tous les tests avec pytest
pytest -v

# Résultat attendu :
# tests/test_api.py ................ [ 36%]
# tests/test_calculator.py ......... [ 72%]
# tests/test_ingestion.py .......... [100%]
# ======================== 48 passed =========================
```

---

## 📂 Structure des Fichiers

```text
MoneyManager/
├── app/
│   ├── main.py                  # Endpoints FastAPI, cycle de vie et routes API
│   ├── database.py              # Configuration SQLAlchemy 2.0 (SQLite budget.db)
│   ├── models.py                # Modèles ORM (Transactions, Événements, Objectifs, Charges)
│   ├── schemas.py               # Schémas de validation Pydantic V2
│   └── services/
│       ├── calculator.py        # Moteur budgétaire (médiane, stress-testing, prédictions)
│       ├── ingestion_service.py # Ingestion PDF/CSV/Images, modal preview, filtres anti-synthèse
│       ├── calendar_service.py  # Synchronisation des fichiers .ics
│       └── llm_client.py        # Client Ollama local, autodiscovery et prompts sécurisés
├── frontend/
│   ├── src/
│   │   ├── components/          # Composants modulaires (Dashboard, Simulators, Calendar, etc.)
│   │   ├── context/             # État applicatif centralisé (BudgetContext)
│   │   ├── services/            # Client API typé (Fetch natif)
│   │   ├── types/               # Typages TypeScript stricts synchronisés avec Pydantic
│   │   ├── App.tsx              # Coquille applicative et routage par onglets
│   │   ├── main.tsx             # Point d'entrée React 18
│   │   └── index.css            # Directives Tailwind compilées et thèmes
│   ├── dist/                    # Assets de production compilés et minifiés
│   ├── package.json             # Dépendances Vite, React, Lucide, Tailwind
│   ├── vite.config.ts           # Configuration Vite et proxy API
│   ├── tailwind.config.js       # Palette Obsidian & Or, typographies
│   ├── index.html               # Modèle HTML racine
├── tests/
│   ├── conftest.py              # Fixtures pytest et base de test en mémoire
│   ├── test_api.py              # Tests des endpoints HTTP FastAPI
│   ├── test_calculator.py       # Tests du moteur de calcul budgétaire
│   └── test_ingestion.py        # Tests d'ingestion et de filtrage
├── pytest.ini                   # Configuration pytest
├── requirements.txt             # Dépendances Python de l'application
├── requirements-dev.txt         # + pytest et PyInstaller (développement)
└── README.md                    # Documentation complète du projet
```

---

## 🔐 Sécurité & Chiffrement des Données

- **Base chiffrée (SQLCipher, AES-256)** : `budget.db` est illisible sans sa clé. Une base existante en clair est convertie automatiquement au premier démarrage, puis vérifiée table par table.
- **Clé de chiffrement** : générée au premier lancement dans `~/.config/AuraMoney/db.key` (Linux), `%APPDATA%\AuraMoney\db.key` (Windows) ou `~/Library/Application Support/AuraMoney/db.key` (macOS), avec les permissions `0600`. ⚠️ **Sauvegardez ce fichier** : sans lui, la base est irrécupérable.
- **Coffre-fort (mot de passe maître)** : PBKDF2-SHA256 (600 000 itérations), jetons de session de 12 h.
- **Réseau** : serveur lié à `127.0.0.1`, CORS limité aux origines locales, CSP stricte (aucun script inline ni `eval`).

| Variable d'environnement | Rôle |
|---|---|
| `AURA_DB_KEY` | Clé SQLCipher (64 caractères hex), prioritaire sur le fichier de clé |
| `AURA_DB_KEY_FILE` | Emplacement alternatif du fichier de clé |
| `AURA_DATA_DIR` | Dossier de la base et du calendrier (par défaut : racine du projet en dev, `~/.local/share/AuraMoney` pour l'app packagée) |
| `AURA_ALLOW_PLAINTEXT_DB=1` | Désactive le chiffrement (déconseillé) |

## 🏦 Comptes Multiples & Synchronisation Bancaire

- **Comptes & patrimoine** (onglet *Comptes & Patrimoine*) : compte courant, épargne, Livret A, LDDS, PEL, placements, espèces. Les comptes courants et espèces alimentent le budget quotidien ; l'épargne compte uniquement dans le patrimoine net (réglable par compte).
- **Virements internes** : déplacent l'argent entre comptes sans être comptés comme dépenses (la médiane reste juste).
- **Synchronisation bancaire Open Banking (DSP2)** via [Enable Banking](https://enablebanking.com/) — gratuit en *restricted production* pour vos propres comptes :
  1. Créez une application sur le Control Panel Enable Banking et déclarez l'URL de redirection `http://127.0.0.1:8000/bank/callback`.
  2. Dans Aura Money → *Comptes & Patrimoine* → *Synchronisation bancaire*, collez l'Application ID et la clé privée `.pem` (stockée dans la base chiffrée, jamais renvoyée).
  3. Choisissez votre banque : l'authentification se fait **chez la banque**, Aura Money ne voit jamais vos identifiants.
  4. Les dépenses des 90 derniers jours sont importées et classées (règles commerçants → heuristiques → IA), le solde réel de la banque fait foi. Les saisies manuelles identiques sont rapprochées au lieu d'être dupliquées.
  5. Utilisez *Fusionner avec…* pour rattacher le compte bancaire à votre compte saisi manuellement.
- Synchronisation automatique à l'ouverture (au plus toutes les 12 h, limite DSP2 de 4 accès/jour) ; consentement à renouveler tous les 90 jours (bouton *Reconnecter*).

## 📦 Application Desktop (Tauri)

```bash
# Prérequis Linux (Manjaro/Arch) : sudo pacman -S rust webkit2gtk-4.1
./packaging/build_desktop.sh
# Installeurs générés dans frontend/src-tauri/target/release/bundle/ (.deb, .AppImage, .rpm)
```

### Windows et macOS (GitHub Actions)

Les versions Windows (`.msi`, `.exe`) et macOS (`.dmg`, Apple Silicon) se compilent sur GitHub,
via le workflow `.github/workflows/release.yml` (tests, puis compilation sur les 3 systèmes) :

- **Compilation de test** : onglet *Actions* → *Compiler l'application* → *Run workflow*.
  Les installeurs sont dans les *Artifacts* en bas de la page de l'exécution.
- **Publication d'une version** : mettre à jour `"version"` dans `frontend/src-tauri/tauri.conf.json`
  (et `Cargo.toml`), commiter, puis :
  ```bash
  git tag v0.8.0 && git push origin v0.8.0
  ```
  Une Release GitHub en brouillon est créée avec tous les installeurs ; relisez-la puis publiez-la.

Les applications ne sont pas signées : Windows affiche « éditeur inconnu » (*Informations
complémentaires* → *Exécuter quand même*) et macOS demande un *clic droit → Ouvrir* au premier lancement.

---

## ⚙️ Configuration & Personnalisation

Les paramètres sont modifiables directement depuis l'onglet **Paramètres** de l'interface ou persistés dans la base SQLite :
- **Revenu mensuel & Date de paie** : adapte les cycles budgétaires (ex. paie le 27 du mois).
- **Épargne cible (%)** : déduit automatiquement l'effort d'épargne souhaité.
- **Mode de report (Rollover)** : *Lissé sur le cycle*, *Report direct*, ou *Épargne automatique*.
- **Arrondi à l'euro supérieur (Round-Up)** : active ou désactive la micro-épargne.
- **Modèles Ollama** : bascule à la volée entre vos modèles locaux installés.
- **Fournisseur IA** : Ollama (local, par défaut) ou une API cloud compatible OpenAI — **OpenAI**, **Groq**, **Mistral AI** ou une URL personnalisée (OpenRouter, LM Studio…). Idéal pour les machines sans carte graphique. La clé API est stockée dans la base chiffrée et n'est jamais renvoyée par l'API ; HTTPS est obligatoire pour un serveur distant. ⚠️ En mode cloud, les libellés d'opérations, relevés et captures sont envoyés au fournisseur choisi. Si le fournisseur est indisponible, la classification bascule sur les heuristiques locales.

---

## 📄 Licence

Ce projet est sous licence MIT. Libre d'utilisation et d'adaptation.
