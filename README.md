# Sunu Agent — Équipe XamCode-GL (ISI Dieuppeul)

> **Hackathon Agents IA (Tech Galsen × AMEA) — Filière Génie Logiciel (Campus ISI Dieuppeul)**  
> **Application Live (HTTPS)** : https://sunugl-agent-xamcode.onrender.com  
> **Page Présentation** : https://sunugl-agent-xamcode.onrender.com/presentation  
> **Dépôt GitHub Public** : https://github.com/drame2002/sunugl-agent-xamcode  
> *« Un agent IA autonome qui planifie, exécute du code en sandbox, met en place des projets complets multi-fichiers, instancie de vraies bases SQLite + apps web Full-Stack connectées, enseigne le Génie Logiciel (Quiz & TD L1–L3) et audite des dépôts GitHub en direct — en Français, Wolof et Pulaar. »*

---

## 👥 L'Équipe XamCode-GL (Mixité obligatoire L1 / L2 / L3 — ISI Dieuppeul)

| Membre | Niveau | Rôle Technique & Fichiers Maîtrisés |
|---|---|---|
| **Mamadou Dramé** | **L3 GL** *(Chef d'équipe)* | Boucle d'Agent IA autonome & garde-fou métier (`sunudebug/autonomous_agent.py`), Back-Office `/admin` (`platform_store.py`) |
| **Lamine Haydara** | **L2 GL** | Exécution sandbox multi-langages (`Python`, `Node.js`, `SQL`, `PHP`, `Java`, `C`) & scanner OWASP (`multilang_engine.py`, `tools.py`) |
| **Mouhamed Diop** | **L2 GL** | Instanciation réelle SQLite3, schémas UML Mermaid, générateur web live (`gl_suite.py`) & déploiement Cloud (`Dockerfile`, `web_app.py`) |
| **Yaye Fatou Gueye** | **L1 GL** | Problématique terrain GL au Sénégal (Mobile Money `+221`, FCFA, noms `N'Diaye`), tests & pédagogie Français / Wolof |

---

## 🎯 1. Le Problème Résolu (Utilité au Sénégal & en Génie Logiciel)

Les étudiants en Génie Logiciel (L1–L3) et les jeunes développeurs au Sénégal font face à 3 blocages quotidiens qu'un simple chatbot texte ne règle pas :
1. **Un chatbot ne vérifie jamais ce qu'il écrit** : il propose du code ou du SQL sans l'exécuter.
2. **Des bugs réels récurrents au Sénégal** : mauvaise validation des numéros `+221` (`70, 75, 76, 77, 78`), doubles débits Mobile Money (Wave/OM) sur réseau 3G instable, crash SQL sur les apostrophes (`N'Diaye`, `M'Baye`), fuites `.env` sur GitHub.
3. **Passage lent du cahier des charges au prototype** : concevoir les tables SQL, peupler une vraie base testable et prototyper un site web prend des heures.

---

## 🧠 2. Architecture de l'Agent (Les 4 Briques Officielles)

```text
[ Utilisateur / Jury ]
         │  (Consigne libre + Éditeur de code vierge)
         ▼
[ Garde-fou Métier GL ] ──► Refuse immédiatement toute question hors Génie Logiciel
         │
         ▼
[ Cerveau IA (Modèle + Mémoire multi-tours) ]
  • Groq Cloud (rotation auto anti-429 : openai/gpt-oss-120b, qwen/qwen3.8-27b, openai/gpt-oss-20b)
  • Google Gemini Interactions API (optionnel dans /admin)
         │
         ▼  (Boucle ReAct autonome avec auto-correction si erreur)
┌─────────────────────────────────────────────────────────────────────────┐
│                        12 OUTILS RÉELS EXÉCUTÉS                         │
├─────────────────────────────────────────────────────────────────────────┤
│  1. scaffold_project()              → Crée un projet complet + .ZIP     │
│  2. list_project_files()            → Explore les fichiers du projet    │
│  3. read_project_file()             → Lit un fichier source du dossier  │
│  4. write_project_file()            → Modifie un fichier + Diff + .ZIP  │
│  5. run_project_file()              → Exécute script ou unittest        │
│  6. execute_and_verify_code()       → Exécution sandbox + Scan OWASP    │
│  7. update_code_editor_and_verify() → Patch éditeur + Diff + Contre-Audit│
│  8. design_and_build_database()     → Crée vraie BDD SQLite + UML + ZIP │
│  9. query_live_database()           → Exécute SELECT/INSERT sur projet.db│
│ 10. generate_live_website()         → App Web Full-Stack connectée BDD  │
│ 11. audit_public_github_repo()      → Audit dépôt public + Score /100   │
│ 12. generate_interactive_quiz()     → Quiz QCM live + TD L1/L2/L3 GL    │
└─────────────────────────────────────────────────────────────────────────┘
         │
         ▼  (Streaming temps réel SSE)
[ Interface Agent Live : Timeline d'exécution + Panneau Livrable à droite ]
```

---

## 🚀 3. Installation & Lancement (Sur n'importe quel PC)

### Prérequis
- **Python 3.10+** *(cocher "Add python.exe to PATH" à l'installation sous Windows)*
- *(Optionnel recommandé)* **Node.js** pour exécuter aussi le code JavaScript en direct
- Une **clé API gratuite Groq** (`gsk_...` sur https://console.groq.com/keys) ou **Google Gemini** (`AIza...`)

### Lancement en 1 clic (Windows)
Double-cliquez sur **`lancer_demo.bat`** (ou en ligne de commande sur Windows / Mac / Linux) :
```bash
pip install -r requirements.txt
python web_app.py
```

### Routes de l'application
- **Interface Agent IA Live** : `http://127.0.0.1:8080/`
- **Page de Présentation Officielle** : `http://127.0.0.1:8080/presentation`
- **Espace Privé Admin (Gestion des clés API serveur)** : `http://127.0.0.1:8080/admin`
  - Identifiant par défaut : `xamcode` | Mot de passe par défaut : `isi2026` *(modifiable dans `/admin` ou via `SUNUGL_ADMIN_PASSWORD`)*

### Lancer les tests unitaires automatisés
```bash
python -m unittest discover -s tests -v
```

---

## 🔐 4. Sécurité & Gestion des Pannes (Conformité Règlement)
- **Zéro clé API dans le code publié** : `.env` et `data/sunugl_admin.db` sont strictement ignorés par `.gitignore`.
- **Anti-saturation Groq (`HTTP 429`)** : rotation automatique entre 5 modèles Groq + pause/reprise automatique.
- **Garde-fou hors-sujet** : l'agent refuse poliment toute question étrangère au Génie Logiciel (cuisine, sport, politique, médecine, etc.).
- **Déploiement Cloud prêt** : `Dockerfile`, `render.yaml` et `Procfile` inclus pour hébergement gratuit sur Render.com.

---

## ⏱️ 5. Répartition du Passage Jury (5 minutes exactes)
- **0:00 – 0:45 — Yaye Fatou Gueye (L1)** : Problème terrain des étudiants GL & PME au Sénégal + lien avec l'utilité locale.
- **0:45 – 2:00 — Mamadou Dramé (L3)** : Architecture de l'Agent autonome (`Modèle + Mémoire + 6 Outils + Garde-fou`), test d'une question piège hors-sujet + démonstration Audit GitHub & `/admin`.
- **2:00 – 3:15 — Lamine Haydara (L2)** : Débogage en direct d'un code collé dans l'éditeur vierge (exécution sandbox, correction, Diff Avant/Après et contre-audit).
- **3:15 – 4:30 — Mouhamed Diop (L2)** : Création sur mesure d'une vraie Base SQLite + schéma UML + requête `SELECT` en direct + génération d'un site web live.
- **4:30 – 5:00 — Toute l'équipe** : Synthèse technique, sécurité GitHub et ouverture aux 5 minutes de questions du jury.
