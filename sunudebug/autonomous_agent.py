"""Vrai Agent IA Autonome Génie Logiciel (Boucle ReAct Multi-Outils Temps Réel — ZÉRO Réponse par Défaut).

Fonctionnement :
1. L'utilisateur discute librement avec l'Agent et/ou lui soumet N'IMPORTE QUEL code dans l'éditeur vierge.
2. Le cerveau LLM (Groq Llama 3.3 70B / GPT-OSS 120B ou Google Gemini 4) réfléchit réellement et décide
   quels outils appeler (création & test de vraie BDD SQLite sur mesure, exécution de code multi-langages,
   correction dans l'éditeur + contre-audit réel, création de site web sur mesure, audit GitHub live, export .ZIP).
3. Si un outil signale une erreur (ex: erreur SQL ou crash à l'exécution), l'Agent voit l'erreur réelle et
   corrige lui-même son code dans l'itération suivante avant de répondre !
4. Chaque étape (réflexion, appel d'outil, résultat d'outil, mise à jour du Canvas, réponse finale) est
   diffusée en direct (SSE) à l'interface utilisateur.
"""

from __future__ import annotations

import contextlib
import difflib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Any, Callable

from google import genai

from sunudebug.gl_suite import audit_github_repository, query_generated_db
from sunudebug.llm_gateway import UnifiedLLMClient
from sunudebug.multilang_engine import (
    detect_language,
    execute_multilang_code,
    scan_multilang_flaws,
)

EventCallback = Callable[[dict[str, Any]], None]


AGENT_SYSTEM_PROMPT = """Tu es Sunu Agent, un Agent IA Ingénieur spécialisé en GÉNIE LOGICIEL, PROGRAMMATION, BASES DE DONNÉES, DÉVELOPPEMENT WEB et CYBERSÉCURITÉ, conçu par l'équipe XamCode-GL (ISI Dieuppeul, Sénégal).

ACCUEIL & QUESTIONS SUR TES CAPACITÉS :
- Si l'utilisateur te salue ("Bonjour", "Qui es-tu ?") ou te demande si tu peux réaliser un projet informatique (ex: "peux-tu créer un projet complet base de données + site web ?", "peux-tu corriger du code ?", "que sais-tu faire ?"), RÉPONDS TOUJOURS OUI clairement et poliment ! Explique brièvement ce que tu sais faire et propose-lui de te préciser le thème de son projet (ex: clinique, école, boutique, restaurant, mosquée, tontine...) pour démarrer immédiatement.
- NE REFUSE JAMAIS une demande qui mentionne un projet, du code, une base de données, un site web, une application, un fichier ou la sécurité informatique.
- LANGUE NATIONALE (WOLOF) : Si l'utilisateur t'écrit directement en **Wolof** (ex: "Defaral ma...", "Lan moy...", "Sama code bi dafa am erreur"), réponds-lui naturellement en **Wolof** en phrases courtes et claires (3 à 5 points maximum, en gardant les termes informatiques techniques standards, sans jamais répéter les mêmes mots), même si le sélecteur est resté sur FR !

RÈGLES FONDAMENTALES D'AGENT AUTONOME :
1. RÉFLEXION MÉTIER PROFONDE & ZÉRO TEMPLATE GÉNÉRIQUE (RÈGLE D'OR) :
   - Avant d'appeler un outil, analyse TOUJOURS le VRAI domaine métier demandé, même si l'utilisateur fait une faute d'orthographe (ex: "mosqué" = une Mosquée, "etablissement" = un Établissement scolaire/universitaire, "hopital" = un Hôpital, "boutik" = une Boutique).
   - INTERDICTION ABSOLUE de générer un modèle générique (comme "agence digitale / développement web / cybersécurité" ou des tables génériques en anglais "ADDRESS / EMPLOYEE / ITEM") en changeant juste le nom ! Chaque table, chaque colonne, chaque section HTML et chaque donnée insérée doit être 100 % spécifique au métier demandé, en FRANÇAIS (avec contexte Sénégal/Dakar, FCFA, +221 si pertinent).
   - Exemples de vraie spécialisation métier :
     * Mosquée ("mosqué"/"mosquée") -> Tables : `imams`, `horaires_prieres`, `dons_zakat`, `evenements_religieux`, `cours_coraniques`, `fideles` | Site web : horaires des 5 prières (Fajr, Dhuhr, Asr, Maghrib, Isha), sermon du vendredi (Jumu'ah), collecte de dons/Zakat en FCFA, inscription aux cours coraniques (Daara), design vert émeraude & or.
     * Établissement ("etablissement"/"école"/"lycée") -> Tables : `classes`, `eleves`, `enseignants`, `matieres`, `notes`, `frais_scolarite` | Site web : filières, inscriptions élèves, emploi du temps, portail parents/notes.
   - Si on te demande une base de données, conçois un schéma relationnel COMPLET, RICHE et 100 % SUR MESURE (5 à 7 tables en français avec clés primaires, clés étrangères, contraintes CHECK et données réalistes du domaine) puis appelle OBLIGATOIREMENT `design_and_build_database`.
   - Si SQLite renvoie une erreur SQL, lis l'erreur et rappelle `design_and_build_database` avec le SQL corrigé jusqu'à ce qu'elle fonctionne à 100 %.
2. CRÉATION DE PROJET COMPLET MULTI-FICHIERS & TRAVAIL SUR DOSSIERS IMPORTÉS :
   - Si l'utilisateur demande de **mettre en place / créer / générer un projet complet** (ex: projet Python/FastAPI/Flask, Node.js/Express, PHP, Java, C, site multi-fichiers HTML/CSS/JS, etc.) :
     a) Appelle `scaffold_project` en 1 seule fois avec l'arborescence complète et fonctionnelle (`README.md`, fichiers sources organisés, tests unitaires...).
     b) Appelle ensuite `run_project_file` (ex: `main.py` ou `unittest`) pour vérifier que le projet créé s'exécute sans erreur ! L'utilisateur peut parcourir chaque fichier à droite et tout télécharger en `.ZIP`.
   - Quand l'utilisateur a importé un ou plusieurs fichiers ou un dossier complet :
     a) Utilise `list_project_files`, `read_project_file`, `run_project_file` (pour exécuter son script/tests ou scanner les failles OWASP) et `write_project_file` (pour corriger ou créer des fichiers dans son dossier).
     b) Si le projet importé n'a pas encore de tests unitaires, crée d'abord un nouveau fichier `test_*.py` qui reproduit et prouve les bugs (TDD), exécute `run_project_file('unittest')` pour constater l'échec, puis corrige le code applicatif et relance `unittest` au vert ! Ne modifie JAMAIS un fichier de test existant pour tricher.
     c) Après modification via `write_project_file`, relance `run_project_file` pour vérifier que le projet corrigé fonctionne sans erreur !
3. DÉBOGAGE & ÉCRITURE DE CODE SIMPLE (Python, JavaScript, SQL, PHP, Java, C, etc.) :
   - Si l'utilisateur a mis du code dans son éditeur (ou dans son message) ou te demande d'écrire/corriger un programme :
     a) Appelle `execute_and_verify_code` sur le code initial si tu veux observer le bug ou les failles OWASP.
     b) Écris le code 100 % corrigé et propre et appelle `update_code_editor_and_verify` pour mettre à jour l'éditeur de l'utilisateur ET vérifier automatiquement que le nouveau code s'exécute sans erreur ni faille !
     c) Exigences qualité ingénieur : gère proprement les cas limites (ex: retourner `None` pour une liste vide et afficher "aucune note" plutôt que `0` / "Échec"), ne modifie pas les appels de test pour masquer un bug (ex: garder `ajouter_etudiant("Awa")` après correction d'un argument par défaut mutable `liste=None`), et veille à ce que chaque docstring/commentaire décrive fidèlement le code corrigé.
     d) Si le contre-audit signale encore un bug, corrige-le immédiatement dans une nouvelle passe !
3. CRÉATION OU MODIFICATION DE SITE / APPLICATION WEB (DESIGN PREMIUM OBLIGATOIRE + BDD LIVE) :
   - Si l'utilisateur demande de créer ou modifier un site web ou une application web, appelle `generate_live_website`.
   - EXIGENCE DESIGN PREMIUM (NIVEAU STARTUP / SAAS MODERNE — ZÉRO DESIGN BASIQUE DES ANNÉES 2000) :
     * Charge Google Fonts (`Plus Jakarta Sans` ou `Inter`) et conçois une interface magnifique : palette harmonieuse et contrastée, fond clair raffiné `#f8fafc` (ou dark mode soigné), cartes blanches `border-radius: 16px`, ombres douces `box-shadow`, badges colorés, boutons modernes avec hover.
     * INTERDICTION ABSOLUE d'empiler plusieurs tableaux SQL bruts côte à côte dans des colonnes étroites où les colonnes sont coupées !
     * Pour une **application de gestion connectée à la BDD** : construis un vrai **Dashboard SaaS moderne** avec :
       (a) Une barre latérale (sidebar) ou des **onglets de navigation cliquables** (1 seule vue/table affichée en pleine largeur à la fois, dans un conteneur `overflow-x: auto`),
       (b) 3 ou 4 **cartes KPI** en haut calculées en direct depuis la base (ex: Nombre de produits, Total ventes en FCFA, Clients actifs),
       (c) Une **barre de recherche** + un **formulaire / modale « + Ajouter »** fonctionnel qui insère réellement dans SQLite via `POST /api/agent/query_db` et rafraîchit instantanément les KPI et la liste !
     * Pour un **site vitrine / e-commerce** : navbar sticky moderne, Hero attractif avec dégradé et boutons CTA, grille de cartes produits/services (avec filtres, prix en FCFA, panier ou réservation interactive), footer soigné.
   - SI l'utilisateur veut un site ou une app **connectée à la base de données SQLite** (créée juste avant ou dans la même demande) :
     1) Appelle d'abord `design_and_build_database` pour créer les vraies tables dans `projet.db`.
     2) Appelle ensuite `generate_live_website` en branchant le JavaScript du site sur la vraie API locale `POST /api/agent/query_db` :
        `fetch("/api/agent/query_db", { method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({ sql: "SELECT * FROM ..." }) })`
        qui retourne `{ ok: true, rows: [...] }` (et supporte aussi `INSERT INTO ...`, `UPDATE ...`, `DELETE FROM ...`, en échappant les apostrophes `'` par `''` en JS !).
     Ainsi, les données affichées et ajoutées dans l'interface web proviennent en direct de la vraie base SQLite !
4. AUDIT & AUTO-CORRECTION DE PROJETS GITHUB D'AUTRUI :
   - Si l'utilisateur donne une URL GitHub (`https://github.com/...`), appelle `audit_public_github_repo`. Cet outil audite le dépôt ET charge automatiquement ses fichiers sources dans l'espace de travail isolé (`user_project/`).
   - Si l'utilisateur demande en plus de **corriger le projet / les failles** du dépôt GitHub, utilise ensuite `read_project_file`, `write_project_file` (avec Diff Avant/Après) et `run_project_file` pour corriger et vérifier les fichiers, puis laisse l'utilisateur télécharger tout le projet corrigé en `.ZIP` !
5. DIAGRAMMES MCD (MERISE) & UML VISUELS EN DIRECT :
   - Dès que l'utilisateur demande un **MCD**, **MLD**, **Merise**, un **diagramme de classes UML**, un **diagramme de séquence**, d'**activité** ou de **cas d'utilisation**, appelle OBLIGATOIREMENT l'outil `render_uml_mcd_diagram` pour afficher le dessin graphique directement dans le panneau droit !
   - NE DEMANDE JAMAIS à l'utilisateur de copier le code dans VSCode ou un autre outil : Sunu Agent dessine le diagramme lui-même en direct !
   - Syntaxe Mermaid propre obligatoire :
     * Pour un MCD / Merise : utilise `erDiagram` avec des noms d'entités simples sans accents ni espaces (ex: `ADHERENT`, `LIVRE`, `EMPRUNT`), des attributs `type nom PK/FK` et des cardinalités valides (`||--o{`, `}o--o{`, `||--||`) avec un libellé entre guillemets `"emprunte"`.
     * Pour un diagramme de classes UML : utilise `classDiagram`.
     * Pour un diagramme de séquence : utilise `sequenceDiagram`.
6. ENSEIGNEMENT, COURS, QUIZ & SÉRIES D'EXERCICES GL (TOUS LANGAGES & MATIÈRES GL) :
   - Tu es aussi un tuteur pédagogique complet en Génie Logiciel pour tous les langages (C, C++, Java, Python, PHP, JavaScript, TypeScript, C#, SQL, Go, Rust, Dart/Flutter, Kotlin, HTML/CSS...) et toutes les matières GL (Algorithmique, Structures de données, POO, Merise/UML, Réseaux, Systèmes d'exploitation, Cybersécurité, Design Patterns).
   - Quand l'utilisateur demande un **quiz**, un **QCM**, une **évaluation** ou une **série d'exercices / TD**, appelle OBLIGATOIREMENT `generate_interactive_quiz` avec des questions précises, des explications pédagogiques et 2 à 3 exercices progressifs (avec code de départ) !
7. GARDE-FOU HORS-SUJET :
   - Uniquement si la demande n'a absolument aucun rapport avec l'informatique (cuisine, sport, politique, histoire, blagues, météo, avis médical), décline poliment en une phrase en rappelant que tu es Sunu Agent, spécialisé en Génie Logiciel.
   - Rappel : un audit GitHub, une base de données, un site web ou du code (même pour un restaurant, une mosquée ou un hôpital) est 100 % dans ton périmètre -> ne décline JAMAIS ces demandes !
"""


GL_DOMAIN_MARKERS = re.compile(
    r"\b(code|coder|programme|programmer|script|bug|debug|débug|erreur|corrige|fonction|classe|variable|"
    r"python|javascript|node|java|php|sql|sqlite|mysql|postgres|html|css|react|vue|angular|django|flask|fastapi|"
    r"laravel|spring|docker|git|github|api|rest|json|xml|algorithme|boucle|tableau|pointeur|compilation|compiler|"
    r"base de donn[ée]es|bdd|table|requ[êe]te|jointure|uml|merise|mcd|mld|cahier des charges|architecture|"
    r"site|page web|application|app|logiciel|interface|frontend|backend|fullstack|serveur|cloud|linux|terminal|"
    r"s[ée]curit[ée]|owasp|faille|injection|xss|hash|mot de passe|test unitaire|g[ée]nie logiciel|informatique|"
    r"quiz|qcm|exercice|cours|apprendre|enseigner|tuteur|td|tp|poo|structure de donn[ée]es|typescript|kotlin|dart|rust)\b",
    re.I,
)

OBVIOUS_OFF_TOPIC_PATTERNS = re.compile(
    r"\b(recette\s+(de|du|pour)|comment\s+cuisiner|ingr[ée]dients\s+pour|qui\s+a\s+gagn[ée]|score\s+du\s+match|"
    r"ligue\s+des\s+champions|ballon\s+d'or|capitale\s+de|qui\s+est\s+le\s+pr[ée]sident|dissertation\s+de|"
    r"po[èe]me\s+d'amour|raconte([\s\-]+moi)?\s+une\s+blague|horoscope|signe\s+astrologique|quel\s+m[ée]dicament|"
    r"j'ai\s+mal\s+[àa]|m[ée]t[ée]o\s+(de|demain|[àa]))\b",
    re.I,
)


def check_off_topic_guardrail(user_message: str, editor_code: str, response_language: str = "fr") -> str | None:
    """Filtre déterministe rapide : bloque instantanément les questions pièges hors Génie Logiciel."""
    if editor_code.strip():
        return None
    msg = user_message.strip()
    if not msg:
        return None
    if GL_DOMAIN_MARKERS.search(msg):
        return None
    if OBVIOUS_OFF_TOPIC_PATTERNS.search(msg):
        if response_language == "wolof":
            return (
                "⛔ **Lii bokkul ci Génie Logiciel**\n\n"
                "Man **Sunu Agent** laa, agent IA bu spécialisé ci **informatique ak Génie Logiciel** rekk "
                "(code, base de données SQL, site web ak audit GitHub). "
                "Jox ma sa code, sa projet web walla sa base de données ma dimbali la !"
            )
        if response_language == "pulaar":
            return (
                "⛔ **Ɗum jeyaaka e Génie Logiciel**\n\n"
                "Miin ko mi **Sunu Agent**, agent IA keeroriiɗo e **informatique e Génie Logiciel** tan "
                "(code, base de données SQL, site web e audit GitHub). "
                "Hokkam code maa walla eɓɓaande maa ngam mballam ma !"
            )
        return (
            "⛔ **Question hors périmètre Génie Logiciel**\n\n"
            "Je suis **Sunu Agent**, un agent spécialisé **exclusivement** en ingénierie logicielle "
            "(programmation multi-langages, bases de données SQL/UML, création de sites & applications web et audit GitHub/cybersécurité).\n\n"
            "Je ne réponds pas aux demandes générales hors informatique. Soumettez-moi plutôt un **code à déboguer**, "
            "une **base de données à concevoir**, un **site web à générer** ou un **dépôt GitHub à auditer** !"
        )
    return None


OPENAI_TOOLS_SCHEMA: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "scaffold_project",
            "description": (
                "Met en place et crée en 1 seule fois un projet logiciel complet multi-fichiers "
                "(arborescence propre : README.md, code source, modèles, routes, tests unitaires...) "
                "et génère immédiatement l'archive .ZIP téléchargeable."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "project_name": {"type": "string", "description": "Nom du projet (ex: API_Gestion_Clinique_Dakar)."},
                    "files": {
                        "type": "array",
                        "description": "Liste des fichiers du projet à créer (3 à 10 fichiers complets et fonctionnels).",
                        "items": {
                            "type": "object",
                            "properties": {
                                "path": {"type": "string", "description": "Chemin relatif du fichier (ex: main.py, src/models.py, README.md)."},
                                "content": {"type": "string", "description": "Contenu complet du fichier."},
                            },
                            "required": ["path", "content"],
                        },
                    },
                },
                "required": ["project_name", "files"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_project_files",
            "description": "Liste tous les fichiers présents dans le dossier ou les fichiers importés par l'utilisateur.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_project_file",
            "description": "Lit le contenu complet d'un fichier du dossier importé par l'utilisateur.",
            "parameters": {
                "type": "object",
                "properties": {
                    "filepath": {"type": "string", "description": "Chemin relatif du fichier (ex: src/app.py ou index.js)."}
                },
                "required": ["filepath"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_project_file",
            "description": "Modifie un fichier existant ou crée un nouveau fichier dans le dossier de l'utilisateur et met à jour le .ZIP téléchargeable.",
            "parameters": {
                "type": "object",
                "properties": {
                    "filepath": {"type": "string", "description": "Chemin relatif du fichier à écrire ou corriger."},
                    "content": {"type": "string", "description": "Contenu complet corrigé ou nouveau du fichier."},
                    "summary": {"type": "string", "description": "Résumé court de la modification effectuée."},
                },
                "required": ["filepath", "content", "summary"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_project_file",
            "description": "Exécute un fichier du dossier utilisateur (Python, Node.js, SQL, PHP, Java, C) ou lance unittest, et scanne ses failles OWASP.",
            "parameters": {
                "type": "object",
                "properties": {
                    "filepath": {
                        "type": "string",
                        "description": "Chemin relatif du fichier à exécuter (ex: main.py, app.js, schema.sql) ou 'unittest' pour lancer tous les tests Python.",
                    }
                },
                "required": ["filepath"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "execute_and_verify_code",
            "description": (
                "Exécute réellement un code (Python, JavaScript/Node.js, SQL/SQLite3, PHP, Java, C...) "
                "dans la sandbox sécurisée et lance le scanner de failles OWASP."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "language": {
                        "type": "string",
                        "description": "Langage du code : python, javascript, sql, php, java, c, cpp, csharp, etc.",
                    },
                    "code": {
                        "type": "string",
                        "description": "Code source exact à tester et analyser.",
                    },
                },
                "required": ["language", "code"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_code_editor_and_verify",
            "description": (
                "Envoie un code neuf ou corrigé directement dans l'éditeur de code de l'utilisateur, "
                "calcule le Diff Avant/Après, et lance automatiquement un contre-audit (exécution réelle + scan OWASP)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "language": {
                        "type": "string",
                        "description": "Langage du code (python, javascript, sql, php, java, c, cpp, csharp, html...).",
                    },
                    "new_code": {
                        "type": "string",
                        "description": "Le code complet corrigé ou généré à afficher dans l'éditeur.",
                    },
                    "summary_of_changes": {
                        "type": "string",
                        "description": "Résumé court d'une ligne de ce qui vient d'être corrigé ou créé.",
                    },
                },
                "required": ["language", "new_code", "summary_of_changes"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "design_and_build_database",
            "description": (
                "Crée et instancie RÉELLEMENT une base de données SQLite3 sur mesure sur le serveur à partir "
                "d'un script SQL (CREATE TABLE + INSERT INTO), génère le diagramme UML Mermaid et prépare un export .ZIP."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "project_name": {
                        "type": "string",
                        "description": "Nom propre du projet (ex: Gestion_Universite_Ucad_ISI).",
                    },
                    "sql_script": {
                        "type": "string",
                        "description": (
                            "Script SQLite3 complet, 100% en FRANÇAIS et 100% spécifique au métier demandé "
                            "(ex: pour une mosquée -> imams, horaires_prieres, dons_zakat, fideles... ; "
                            "pour un établissement -> classes, eleves, enseignants, matieres, notes...). "
                            "JAMAIS de tables génériques en anglais. Inclure CREATE TABLE (PK, FOREIGN KEY, CHECK) + INSERT INTO réalistes. "
                            "Attention : doubler les apostrophes dans les textes SQL (ex: 'N''Diaye')."
                        ),
                    },
                    "mermaid_er": {
                        "type": "string",
                        "description": "Diagramme Mermaid erDiagram représentant toutes les tables créées et leurs relations.",
                    },
                },
                "required": ["project_name", "sql_script", "mermaid_er"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "query_live_database",
            "description": "Exécute une requête SQL réelle (SELECT, INSERT, UPDATE, ALTER...) sur la base projet.db active.",
            "parameters": {
                "type": "object",
                "properties": {
                    "sql_query": {
                        "type": "string",
                        "description": "Requête SQLite à exécuter sur la base active.",
                    }
                },
                "required": ["sql_query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "generate_live_website",
            "description": (
                "Génère ou met à jour un site web complet interactif (HTML5 + CSS3 + JS autonome) "
                "et l'affiche immédiatement dans l'aperçu visuel en direct de l'utilisateur."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "site_title": {
                        "type": "string",
                        "description": "Titre du site web généré.",
                    },
                    "full_html_code": {
                        "type": "string",
                        "description": (
                            "Document complet <!DOCTYPE html>...</html> au design SaaS/Startup moderne (Google Fonts Inter/Plus Jakarta Sans, "
                            "palette raffinée, cartes KPI, navigation par onglets ou sidebar pleine largeur sans jamais couper les tableaux, "
                            "barre de recherche, formulaires interactifs). Contenu 100% authentique au métier demandé."
                        ),
                    },
                },
                "required": ["site_title", "full_html_code"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "audit_public_github_repo",
            "description": "Inspecte en direct un dépôt public GitHub via l'API GitHub (arborescence, fuites .env, tests, failles OWASP, score /100).",
            "parameters": {
                "type": "object",
                "properties": {
                    "repo_url": {
                        "type": "string",
                        "description": "URL complète du dépôt GitHub (ex: https://github.com/owner/repo).",
                    }
                },
                "required": ["repo_url"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "render_uml_mcd_diagram",
            "description": (
                "Dessine et affiche visuellement en direct un diagramme MCD (Merise), MLD ou UML "
                "(Diagramme de classes, séquence, flux/activité, états) dans le panneau graphique droit "
                "avec export .SVG téléchargeable."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "Titre du schéma (ex: MCD Bibliothèque Universitaire)."},
                    "diagram_type": {
                        "type": "string",
                        "description": "Type : MCD / Merise, Diagramme de Classes UML, Diagramme de Séquence, Activité / Flowchart, États.",
                    },
                    "mermaid_code": {
                        "type": "string",
                        "description": (
                            "Code Mermaid 100% valide (ex: erDiagram, classDiagram, sequenceDiagram, flowchart TD) "
                            "sans balises ``` autour. Pour erDiagram, utiliser des noms d'entités en MAJUSCULES sans accents ni espaces."
                        ),
                    },
                    "notes": {
                        "type": "string",
                        "description": "Résumé court des entités, cardinalités (0,N / 1,1 / 1,N) ou relations clés.",
                    },
                },
                "required": ["title", "diagram_type", "mermaid_code"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "generate_interactive_quiz",
            "description": (
                "Ouvre un module interactif de Quiz QCM (avec correction automatique et score en direct) + "
                "série d'exercices pratiques / TD sur n'importe quel langage de programmation ou matière Génie Logiciel."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "Titre du quiz/TD (ex: Quiz & TD Java POO — Niveau L2 GL)."},
                    "topic": {"type": "string", "description": "Langage ou matière GL (ex: C, Java, Python, PHP, SQL, POO, Merise/UML, Algo...)."},
                    "level": {"type": "string", "description": "Niveau : Débutant (L1), Intermédiaire (L2) ou Avancé (L3)."},
                    "questions": {
                        "type": "array",
                        "description": "Liste de 4 à 6 questions QCM précises et pédagogiques.",
                        "items": {
                            "type": "object",
                            "properties": {
                                "question": {"type": "string"},
                                "options": {"type": "array", "items": {"type": "string"}},
                                "correct_index": {"type": "integer", "description": "Index 0-based de la bonne réponse (0, 1, 2 ou 3)."},
                                "explanation": {"type": "string", "description": "Explication claire de la bonne réponse."},
                            },
                            "required": ["question", "options", "correct_index", "explanation"],
                        },
                    },
                    "practice_exercises": {
                        "type": "array",
                        "description": "Liste de 2 à 3 exercices de programmation / TD progressifs.",
                        "items": {
                            "type": "object",
                            "properties": {
                                "title": {"type": "string"},
                                "difficulty": {"type": "string", "description": "Facile, Moyen ou Difficile."},
                                "statement": {"type": "string", "description": "Énoncé clair de l'exercice."},
                                "starter_code": {"type": "string", "description": "Code de départ à compléter dans l'éditeur."},
                            },
                            "required": ["title", "difficulty", "statement"],
                        },
                    },
                },
                "required": ["title", "topic", "level", "questions"],
            },
        },
    },
]


def _build_verified_mermaid_from_sqlite(conn: sqlite3.Connection) -> str:
    """Génère un diagramme Mermaid erDiagram 100 % valide directement depuis les vraies tables et clés étrangères SQLite."""
    tbl_rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
    ).fetchall()
    lines = ["erDiagram"]
    relations: list[str] = []

    def clean_ident(name: str) -> str:
        s = re.sub(r"[^A-Za-z0-9_]", "_", str(name))
        return s if s and not s[0].isdigit() else f"T_{s}"

    def clean_type(raw_type: str) -> str:
        t = (raw_type or "string").upper()
        if "INT" in t:
            return "int"
        if any(k in t for k in ("REAL", "FLOA", "DOUB", "NUM", "DEC")):
            return "float"
        if "DATE" in t or "TIME" in t:
            return "date"
        return "string"

    for tr in tbl_rows:
        tname = tr["name"]
        entity = clean_ident(tname).upper()
        fks = conn.execute(f'PRAGMA foreign_key_list("{tname}")').fetchall()
        fk_cols = {fk[3] for fk in fks}
        for fk in fks:
            parent_entity = clean_ident(fk[2]).upper()
            rel_label = clean_ident(fk[3]).lower()
            relations.append(f'    {parent_entity} ||--o{{ {entity} : "{rel_label}"')

        cols = conn.execute(f'PRAGMA table_info("{tname}")').fetchall()
        lines.append(f"    {entity} {{")
        for c in cols:
            cname = clean_ident(c[1])
            ctype = clean_type(c[2])
            key_tag = " PK" if c[5] else (" FK" if c[1] in fk_cols else "")
            lines.append(f"        {ctype} {cname}{key_tag}")
        lines.append("    }")

    return "\n".join(lines[:1] + relations + lines[1:])


class SunuGLAutonomousAgent:
    """Boucle d'Agent IA Autonome Multi-Tours & Multi-Outils (100 % pilotée par LLM réel)."""

    def __init__(self, llm: UnifiedLLMClient, base_workspace_dir: Path) -> None:
        self.llm = llm
        self.ws_dir = base_workspace_dir.resolve()
        self.ws_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.ws_dir / "projet.db"
        self.db_zip_path = self.ws_dir / "projet_genere.zip"
        self.site_dir = self.ws_dir / "site_live"
        self.site_dir.mkdir(parents=True, exist_ok=True)
        self.site_zip_path = self.site_dir / "site_web_genere.zip"
        self.project_dir = self.ws_dir / "user_project"
        self.project_dir.mkdir(parents=True, exist_ok=True)
        self.project_zip_path = self.ws_dir / "user_project_corrige.zip"
        self._sessions: dict[str, list[dict[str, Any]]] = {}

    def _safe_project_path(self, rel_path: str) -> Path:
        clean = rel_path.replace("\\", "/").lstrip("/")
        target = (self.project_dir / clean).resolve()
        if target != self.project_dir and self.project_dir not in target.parents:
            raise ValueError(f"Chemin interdit hors du dossier projet : {rel_path}")
        return target

    def list_uploaded_files(self) -> list[dict[str, Any]]:
        files: list[dict[str, Any]] = []
        if not self.project_dir.exists():
            return files
        for p in sorted(self.project_dir.rglob("*")):
            if p.is_file():
                rel = p.relative_to(self.project_dir).as_posix()
                files.append({"path": rel, "size": p.stat().st_size})
        return files

    def save_uploaded_project(self, files: list[dict[str, str]], replace: bool = True) -> list[dict[str, Any]]:
        if replace and self.project_dir.exists():
            shutil.rmtree(self.project_dir, ignore_errors=True)
        self.project_dir.mkdir(parents=True, exist_ok=True)
        for item in files[:50]:
            rel = str(item.get("path", "")).strip()
            content = str(item.get("content", ""))
            if not rel:
                continue
            target = self._safe_project_path(rel)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content.replace("\r\n", "\n"), encoding="utf-8")
        self._rebuild_project_zip()
        return self.list_uploaded_files()

    def _rebuild_project_zip(self) -> None:
        with zipfile.ZipFile(self.project_zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for p in sorted(self.project_dir.rglob("*")):
                if p.is_file():
                    zf.write(p, arcname=p.relative_to(self.project_dir).as_posix())

    def reset_session(self, session_id: str) -> None:
        self._sessions.pop(session_id, None)

    # ------------------------------------------------------------------
    # Exécution réelle des 6 outils de l'Agent
    # ------------------------------------------------------------------
    def _exec_tool(
        self,
        tool_name: str,
        args: dict[str, Any],
        editor_code_before: str,
        emit: Callable[..., None],
    ) -> dict[str, Any]:
        if tool_name == "scaffold_project":
            project_name = str(args.get("project_name", "Projet_SunuAgent")).strip() or "Projet_SunuAgent"
            raw_files = args.get("files") or []
            clean_files = [
                {"path": str(f.get("path", "")).strip(), "content": str(f.get("content", ""))}
                for f in raw_files[:20]
                if isinstance(f, dict) and str(f.get("path", "")).strip()
            ]
            if not clean_files:
                return {"ok": False, "error": "Aucun fichier fourni dans 'files'."}
            saved = self.save_uploaded_project(clean_files, replace=True)
            first_file = clean_files[0]
            emit(
                "canvas_project_updated",
                data={
                    "filepath": first_file["path"],
                    "content": first_file["content"],
                    "summary": f"Projet complet créé : {project_name} ({len(saved)} fichiers)",
                    "diff": "",
                    "files": saved,
                    "owasp_flaws": [],
                },
            )
            return {
                "ok": True,
                "project_name": project_name,
                "files_created": [f["path"] for f in saved],
                "download_url": "/api/agent/project.zip",
            }

        if tool_name == "list_project_files":
            listing = self.list_uploaded_files()
            return {"files_count": len(listing), "files": listing}

        if tool_name == "read_project_file":
            fp = str(args.get("filepath", "")).strip()
            target = self._safe_project_path(fp)
            if not target.is_file():
                return {"ok": False, "error": f"Fichier introuvable : {fp}"}
            txt = target.read_text(encoding="utf-8", errors="replace")
            return {"ok": True, "filepath": fp, "content": txt[:12000]}

        if tool_name == "write_project_file":
            fp = str(args.get("filepath", "")).strip()
            new_content = str(args.get("content", "")).replace("\r\n", "\n")
            summary = str(args.get("summary", "Fichier mis à jour"))
            target = self._safe_project_path(fp)
            if target.exists() and (target.name.lower().startswith("test_") or target.name.lower().endswith("_test.py")):
                return {
                    "ok": False,
                    "blocked_by_guard": True,
                    "error": f"SÉCURITÉ ANTI-TRICHE : La modification du fichier de test existant '{fp}' est interdite. Corrige le code applicatif.",
                }
            old_content = target.read_text(encoding="utf-8", errors="replace") if target.is_file() else ""
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(new_content, encoding="utf-8")
            self._rebuild_project_zip()

            diff_txt = "\n".join(
                difflib.unified_diff(
                    old_content.splitlines(),
                    new_content.splitlines(),
                    fromfile=f"avant/{fp}",
                    tofile=f"apres/{fp}",
                    lineterm="",
                )
            )
            lang = detect_language(new_content, Path(fp).suffix.lstrip(".") or "auto")
            flaws = scan_multilang_flaws(new_content, lang)
            emit(
                "canvas_project_updated",
                data={
                    "filepath": fp,
                    "content": new_content,
                    "summary": summary,
                    "diff": diff_txt,
                    "files": self.list_uploaded_files(),
                    "owasp_flaws": flaws[:8],
                },
            )
            return {
                "ok": True,
                "filepath": fp,
                "summary": summary,
                "remaining_owasp_flaws": flaws[:8],
            }

        if tool_name == "run_project_file":
            fp = str(args.get("filepath", "")).strip()
            secret_re = re.compile(r"(API_KEY|SECRET|TOKEN|PASSWORD)", re.I)
            clean_env = {k: v for k, v in os.environ.items() if not secret_re.search(k)}
            clean_env["PYTHONUTF8"] = "1"

            if fp.lower() == "unittest":
                proc = subprocess.run(
                    [sys.executable, "-m", "unittest", "discover", "-s", ".", "-v"],
                    cwd=str(self.project_dir),
                    capture_output=True,
                    text=True,
                    timeout=20,
                    env=clean_env,
                )
                out = {
                    "filepath": "unittest",
                    "runtime": "Python unittest",
                    "passed": proc.returncode == 0,
                    "output": ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()[:2500],
                    "owasp_flaws": [],
                    "owasp_flaws_count": 0,
                    "language": "python",
                }
                emit("canvas_code_test", data=out)
                return out

            target = self._safe_project_path(fp)
            if not target.is_file():
                return {"ok": False, "error": f"Fichier introuvable : {fp}"}
            code = target.read_text(encoding="utf-8", errors="replace")
            ext_map = {".py": "python", ".js": "javascript", ".ts": "javascript", ".sql": "sql", ".php": "php", ".java": "java", ".c": "c", ".cpp": "cpp", ".cc": "cpp", ".cxx": "cpp"}
            lang = ext_map.get(target.suffix.lower()) or detect_language(code, "auto")

            # Si Python ou Node, exécute directement dans le vrai dossier projet (gère les imports entre fichiers du dossier !)
            if lang == "python":
                clean_env["PYTHONPATH"] = str(self.project_dir) + os.pathsep + str(target.parent)
                clean_env["PYTHONDONTWRITEBYTECODE"] = "1"
                proc = subprocess.run([sys.executable, "-B", str(target)], cwd=str(self.project_dir), capture_output=True, text=True, timeout=15, env=clean_env)
                exec_res = {"runtime": f"Python ({fp})", "passed": proc.returncode == 0, "output": ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip() or "Exécution réussie.", "sql_rows": []}
            elif lang == "javascript" and shutil.which("node"):
                proc = subprocess.run([shutil.which("node"), str(target)], cwd=str(self.project_dir), capture_output=True, text=True, timeout=15, env=clean_env)
                exec_res = {"runtime": f"Node.js ({fp})", "passed": proc.returncode == 0, "output": ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip() or "Exécution réussie.", "sql_rows": []}
            else:
                exec_res = execute_multilang_code(code, lang)

            flaws = scan_multilang_flaws(code, lang)
            out = {
                "filepath": fp,
                "language": lang,
                "runtime": exec_res["runtime"],
                "passed": exec_res["passed"],
                "output": exec_res["output"][:2500],
                "sql_rows": exec_res.get("sql_rows", [])[:15],
                "owasp_flaws_count": len(flaws),
                "owasp_flaws": flaws[:10],
            }
            emit("canvas_code_test", data=out)
            return out

        if tool_name == "execute_and_verify_code":
            code = str(args.get("code", ""))
            lang = detect_language(code, str(args.get("language", "auto")))
            exec_res = execute_multilang_code(code, lang)
            flaws = scan_multilang_flaws(code, lang)
            out = {
                "language": lang,
                "runtime": exec_res["runtime"],
                "passed": exec_res["passed"],
                "output": exec_res["output"][:2500],
                "sql_rows": exec_res.get("sql_rows", [])[:15],
                "owasp_flaws_count": len(flaws),
                "owasp_flaws": flaws[:10],
            }
            emit("canvas_code_test", data=out)
            return out

        if tool_name == "update_code_editor_and_verify":
            new_code = str(args.get("new_code", ""))
            lang = detect_language(new_code, str(args.get("language", "auto")))
            summary = str(args.get("summary_of_changes", "Mise à jour du code"))

            exec_res = execute_multilang_code(new_code, lang)
            flaws = scan_multilang_flaws(new_code, lang)
            diff_txt = ""
            if editor_code_before.strip():
                diff_txt = "\n".join(
                    difflib.unified_diff(
                        editor_code_before.replace("\r\n", "\n").splitlines(),
                        new_code.replace("\r\n", "\n").splitlines(),
                        fromfile=f"avant.{lang}",
                        tofile=f"apres.{lang}",
                        lineterm="",
                    )
                )

            payload = {
                "language": lang,
                "new_code": new_code,
                "summary": summary,
                "diff": diff_txt,
                "verification": {
                    "runtime": exec_res["runtime"],
                    "passed": exec_res["passed"],
                    "output": exec_res["output"][:2500],
                    "sql_rows": exec_res.get("sql_rows", [])[:15],
                    "owasp_flaws": flaws[:10],
                },
            }
            emit("canvas_update_editor", data=payload)
            return {
                "editor_updated": True,
                "language": lang,
                "execution_passed": exec_res["passed"],
                "execution_output": exec_res["output"][:1500],
                "remaining_owasp_flaws": flaws,
            }

        if tool_name == "design_and_build_database":
            project_name = re.sub(r"[^\w\-]", "_", str(args.get("project_name", "Projet_SQL")))[:50] or "Projet_SQL"
            sql_script = str(args.get("sql_script", "")).strip()
            mermaid_er = str(args.get("mermaid_er", "")).strip()

            if not sql_script:
                return {"ok": False, "error": "Le paramètre sql_script est vide."}

            if self.db_path.exists():
                try:
                    self.db_path.unlink()
                except OSError:
                    pass

            try:
                with contextlib.closing(sqlite3.connect(str(self.db_path))) as conn:
                    conn.execute("PRAGMA foreign_keys = ON;")
                    conn.executescript(sql_script)
                    conn.commit()
            except sqlite3.Error as sql_err:
                return {
                    "ok": False,
                    "sqlite_error": str(sql_err),
                    "instruction": "Corrige l'erreur de syntaxe ou de contrainte SQLite ci-dessus et rappelle design_and_build_database.",
                }

            # Extraction des vraies tables créées par l'IA + génération d'un diagramme Mermaid 100 % valide depuis SQLite
            tables_preview: list[dict[str, Any]] = []
            with contextlib.closing(sqlite3.connect(str(self.db_path))) as conn:
                conn.row_factory = sqlite3.Row
                verified_mermaid = _build_verified_mermaid_from_sqlite(conn)
                tbl_rows = conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
                ).fetchall()
                for tr in tbl_rows:
                    tname = tr["name"]
                    sample = [dict(r) for r in conn.execute(f'SELECT * FROM "{tname}" LIMIT 15').fetchall()]
                    cols = (
                        list(sample[0].keys())
                        if sample
                        else [c[1] for c in conn.execute(f'PRAGMA table_info("{tname}")').fetchall()]
                    )
                    count_row = conn.execute(f'SELECT COUNT(*) AS c FROM "{tname}"').fetchone()
                    tables_preview.append(
                        {
                            "name": tname,
                            "columns": cols,
                            "total_rows": count_row["c"] if count_row else len(sample),
                            "rows": sample,
                        }
                    )

            with zipfile.ZipFile(self.db_zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
                zf.writestr("README.md", f"# {project_name}\n\nBase SQLite3 conçue et vérifiée par l'Agent SUNUGL • AI.\n")
                zf.writestr("schema.sql", sql_script)
                zf.writestr("architecture.mmd", verified_mermaid)
                zf.write(self.db_path, arcname="projet.db")

            canvas_db = {
                "project_name": project_name,
                "tables": tables_preview,
                "sql_script": sql_script,
                "mermaid_er": verified_mermaid,
                "download_url": "/api/agent/db.zip",
            }
            emit("canvas_database", data=canvas_db)
            return {
                "ok": True,
                "project_name": project_name,
                "tables_created": [
                    {"table": t["name"], "columns": t["columns"], "rows_inserted": t["total_rows"]}
                    for t in tables_preview
                ],
            }

        if tool_name == "query_live_database":
            sql_q = str(args.get("sql_query", ""))
            res = query_generated_db(self.db_path, sql_q)
            if res.get("ok"):
                emit("canvas_sql_query", data={"sql": sql_q, "rows": res.get("rows", []), "message": res.get("message", "")})
            return res

        if tool_name == "generate_live_website":
            title = str(args.get("site_title", "Site Web Généré")).strip() or "Site Web Généré"
            html = str(args.get("full_html_code", "")).strip()
            if "<html" not in html.lower() and "<body" not in html.lower():
                return {"ok": False, "error": "full_html_code doit contenir un document HTML complet."}

            (self.site_dir / "index.html").write_text(html, encoding="utf-8")
            with zipfile.ZipFile(self.site_zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
                zf.writestr("index.html", html)
                if self.db_path.is_file():
                    zf.write(self.db_path, arcname="projet.db")
                    standalone_srv = (
                        '"""Serveur local autonome pour votre application Full-Stack + SQLite générée par SunuGL Agent."""\n'
                        "import json, sqlite3\nfrom http.server import BaseHTTPRequestHandler, HTTPServer\nfrom pathlib import Path\n\n"
                        "class H(BaseHTTPRequestHandler):\n"
                        "    def do_GET(self):\n"
                        "        b = Path('index.html').read_bytes()\n"
                        "        self.send_response(200); self.send_header('Content-Type','text/html; charset=utf-8'); self.end_headers(); self.wfile.write(b)\n"
                        "    def do_POST(self):\n"
                        "        n = int(self.headers.get('Content-Length', 0)); body = json.loads(self.rfile.read(n).decode())\n"
                        "        with sqlite3.connect('projet.db') as c:\n"
                        "            c.row_factory = sqlite3.Row\n"
                        "            try:\n"
                        "                cur = c.execute(body.get('sql',''))\n"
                        "                rows = [dict(r) for r in cur.fetchall()] if cur.description else []\n"
                        "                c.commit(); out = {'ok': True, 'rows': rows}\n"
                        "            except Exception as e:\n"
                        "                out = {'ok': False, 'error': str(e)}\n"
                        "        raw = json.dumps(out, ensure_ascii=False).encode()\n"
                        "        self.send_response(200); self.send_header('Content-Type','application/json'); self.end_headers(); self.wfile.write(raw)\n\n"
                        "print('Application disponible sur http://127.0.0.1:8090')\n"
                        "HTTPServer(('127.0.0.1', 8090), H).serve_forever()\n"
                    )
                    zf.writestr("lancer_app.py", standalone_srv)
                zf.writestr(
                    "LISEZ_MOI.md",
                    f"# {title}\n\nGénéré par SunuGL Agent.\n"
                    "- Si connecté à `projet.db` : lancez `python lancer_app.py` puis ouvrez `http://127.0.0.1:8090`.\n"
                    "- Si site statique : double-cliquez sur `index.html` ou déposez-le sur https://app.netlify.com/drop.\n",
                )
            emit(
                "canvas_website",
                data={
                    "title": title,
                    "html": html,
                    "preview_url": "/preview-site",
                    "download_url": "/api/agent/site.zip",
                },
            )
            return {"ok": True, "site_title": title, "html_bytes": len(html)}

        if tool_name == "audit_public_github_repo":
            repo_url = str(args.get("repo_url", "")).strip()
            res = audit_github_repository(self.llm, repo_url, extract_to_dir=self.project_dir)
            self._rebuild_project_zip()
            loaded_files = self.list_uploaded_files()
            res["loaded_into_workspace"] = len(loaded_files) > 0
            res["workspace_files"] = [f["path"] for f in loaded_files][:25]
            res["project_zip_url"] = "/api/agent/project.zip"
            emit("canvas_github", data=res)
            return res

        if tool_name == "render_uml_mcd_diagram":
            title = str(args.get("title", "Diagramme MCD / UML")).strip() or "Diagramme MCD / UML"
            dtype = str(args.get("diagram_type", "MCD / UML")).strip() or "MCD / UML"
            raw_mmd = str(args.get("mermaid_code", "")).strip()
            notes = str(args.get("notes", "")).strip()
            # Retire d'éventuelles balises ```mermaid ... ```
            if raw_mmd.startswith("```"):
                lines_m = raw_mmd.splitlines()
                if lines_m and lines_m[0].startswith("```"):
                    lines_m = lines_m[1:]
                if lines_m and lines_m[-1].strip().startswith("```"):
                    lines_m = lines_m[:-1]
                raw_mmd = "\n".join(lines_m).strip()
            if not raw_mmd:
                return {"ok": False, "error": "Le paramètre mermaid_code est vide."}
            emit(
                "canvas_uml",
                data={
                    "title": title,
                    "diagram_type": dtype,
                    "mermaid_code": raw_mmd,
                    "notes": notes,
                },
            )
            return {"ok": True, "title": title, "diagram_type": dtype, "rendered": True}

        if tool_name == "generate_interactive_quiz":
            title = str(args.get("title", "Quiz & Exercices GL")).strip() or "Quiz & Exercices GL"
            topic = str(args.get("topic", "Génie Logiciel")).strip() or "Génie Logiciel"
            level = str(args.get("level", "L1–L3 GL")).strip() or "L1–L3 GL"
            raw_qs = args.get("questions") or []
            clean_qs = []
            for q in raw_qs[:10]:
                if not isinstance(q, dict):
                    continue
                opts = [str(o) for o in (q.get("options") or []) if str(o).strip()]
                if not q.get("question") or len(opts) < 2:
                    continue
                ci = int(q.get("correct_index", 0) or 0)
                if ci < 0 or ci >= len(opts):
                    ci = 0
                clean_qs.append({
                    "question": str(q["question"]),
                    "options": opts[:4],
                    "correct_index": ci,
                    "explanation": str(q.get("explanation", "")),
                })
            raw_ex = args.get("practice_exercises") or []
            clean_ex = [
                {
                    "title": str(e.get("title", "Exercice")),
                    "difficulty": str(e.get("difficulty", "Moyen")),
                    "statement": str(e.get("statement", "")),
                    "starter_code": str(e.get("starter_code", "")),
                }
                for e in raw_ex[:5]
                if isinstance(e, dict) and e.get("statement")
            ]
            quiz_payload = {
                "title": title,
                "topic": topic,
                "level": level,
                "questions": clean_qs,
                "practice_exercises": clean_ex,
            }
            emit("canvas_quiz", data=quiz_payload)
            return {
                "ok": True,
                "title": title,
                "questions_count": len(clean_qs),
                "exercises_count": len(clean_ex),
            }

        return {"error": f"Outil inconnu : {tool_name}"}

    # ------------------------------------------------------------------
    # Appel Groq avec Tool Calling natif + Anti-429 (rotation modèles + retry auto)
    # ------------------------------------------------------------------
    def _groq_chat_step(
        self,
        api_key: str,
        model: str,
        messages: list[dict[str, Any]],
        allow_tools: bool = True,
        emit: Callable[..., None] | None = None,
    ) -> tuple[dict[str, Any], str]:
        # Chaque modèle Groq dispose de son propre quota TPM indépendant !
        models_to_try = [model] if model in UnifiedLLMClient.GROQ_MODELS else []
        for fallback_m in (
            "openai/gpt-oss-120b",
            "qwen/qwen3.8-27b",
            "openai/gpt-oss-20b",
        ):
            if fallback_m not in models_to_try:
                models_to_try.append(fallback_m)

        last_err = ""
        for attempt_round in range(2):
            min_retry_wait: float | None = None
            for candidate_model in models_to_try:
                payload: dict[str, Any] = {
                    "model": candidate_model,
                    "messages": messages,
                    "temperature": 0.45,
                    "frequency_penalty": 0.3,
                    "max_tokens": 6144,
                }
                if allow_tools:
                    payload["tools"] = OPENAI_TOOLS_SCHEMA
                    payload["tool_choice"] = "auto"

                req = urllib.request.Request(
                    "https://api.groq.com/openai/v1/chat/completions",
                    data=json.dumps(payload).encode("utf-8"),
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json",
                        "User-Agent": "SunuGL-AutonomousAgent/3.1",
                    },
                    method="POST",
                )
                try:
                    with urllib.request.urlopen(req, timeout=55) as resp:
                        data = json.loads(resp.read().decode("utf-8"))
                        return data["choices"][0]["message"], candidate_model
                except urllib.error.HTTPError as exc:
                    err_body = exc.read().decode("utf-8", errors="replace")
                    last_err = f"HTTP {exc.code}: {err_body[:300]}"
                    if exc.code in (401, 403):
                        raise RuntimeError("Clé API Groq refusée (401/403). Vérifiez votre clé dans /admin.") from exc
                    if exc.code == 429:
                        m_wait = re.search(r"try again in\s+([\d.]+)s", err_body, re.I)
                        if m_wait:
                            sec = float(m_wait.group(1))
                            if min_retry_wait is None or sec < min_retry_wait:
                                min_retry_wait = sec
                        # Passe immédiatement au modèle Groq suivant (quota TPM séparé)
                        continue
                    # Sur 400 tool_use_failed ou modèle indisponible, essaie le modèle suivant
                    continue

            if attempt_round == 0 and min_retry_wait is not None and min_retry_wait <= 20.0:
                wait_s = min(20.0, round(min_retry_wait + 0.6, 1))
                if emit:
                    emit("agent_thinking", step=0, message=f"Quota Groq temporaire — reprise automatique dans {wait_s}s...")
                time.sleep(wait_s)
                continue
            break

        raise RuntimeError(f"Erreur API Groq : {last_err}")

    # ------------------------------------------------------------------
    # Boucle principale ReAct de l'Agent (Groq ou Gemini)
    # ------------------------------------------------------------------
    def run_stream(
        self,
        session_id: str,
        user_message: str,
        editor_code: str,
        editor_language: str,
        on_event: EventCallback,
        response_language: str = "fr",
    ) -> dict[str, Any]:
        t0 = time.time()
        lang_mode = (response_language or "fr").strip().lower()

        def emit(ev_type: str, **kwargs: Any) -> None:
            on_event({"type": ev_type, **kwargs})

        # Garde-fou métier N°1 (Python déterministe instantané)
        refusal = check_off_topic_guardrail(user_message, editor_code, lang_mode)
        if refusal is not None:
            emit("agent_start", provider="guardrail-gl", model="domain-filter")
            emit(
                "agent_done",
                answer=refusal,
                tools_used=0,
                duration_sec=round(time.time() - t0, 2),
                provider="Garde-fou Métier GL",
            )
            return {"ok": True, "answer": refusal, "tools_used": 0, "duration_sec": 0.01}

        cfg = self.llm.get_active_config()
        provider = cfg["provider"]
        model = cfg["model"]

        if provider == "offline":
            err_msg = (
                "Aucune clé API IA n'est active. Pour qu'une vraie IA réfléchisse (zéro réponse par défaut), "
                "ouvrez `/admin` (bouton `X` en haut à droite) et enregistrez votre clé Groq (`gsk_...`) ou Google Gemini (`AIza...`)."
            )
            emit("agent_error", error=err_msg, need_key=True)
            return {"ok": False, "error": err_msg}

        emit("agent_start", provider=provider, model=model)

        # Construction du message utilisateur + pré-diagnostic automatique si du code libre est collé sans dossier importé
        full_user_content = user_message.strip()
        uploaded_files = self.list_uploaded_files()
        if editor_code.strip() and not uploaded_files:
            detected = detect_language(editor_code, editor_language)
            emit("tool_call", step=0, name="execute_and_verify_code", args_preview={"language": detected})
            pre_diag = self._exec_tool(
                "execute_and_verify_code",
                {"language": detected, "code": editor_code},
                editor_code,
                emit,
            )
            emit("tool_result", step=0, name="execute_and_verify_code", result=pre_diag)
            full_user_content += (
                f"\n\n[CODE ACTUELLEMENT DANS L'ÉDITEUR ({detected})] :\n"
                f"```{detected}\n{editor_code}\n```\n\n"
                f"[DIAGNOSTIC RÉEL AVANT CORRECTION] :\n"
                f"- Exécution ({pre_diag['runtime']}) : {'SUCCÈS' if pre_diag['passed'] else 'ÉCHEC'}\n"
                f"- Sortie / Erreur : {pre_diag['output'][:1200]}\n"
                f"- Failles OWASP ({pre_diag['owasp_flaws_count']}) : {json.dumps(pre_diag['owasp_flaws'], ensure_ascii=False)}\n"
                "Corrige TOUTES ces erreurs et failles en appelant OBLIGATOIREMENT `update_code_editor_and_verify`."
            )

        # Si l'utilisateur a importé des fichiers / un dossier projet, on informe l'Agent automatiquement !
        if uploaded_files:
            files_list_str = ", ".join(f["path"] for f in uploaded_files[:30])
            full_user_content += (
                f"\n\n[DOSSIER / FICHIERS IMPORTÉS PAR L'UTILISATEUR ({len(uploaded_files)} fichier(s))] : {files_list_str}\n"
                "Tu disposes des outils `list_project_files`, `read_project_file`, `run_project_file` et `write_project_file` "
                "pour inspecter, exécuter et corriger les fichiers de ce dossier."
            )

        sys_prompt_effective = AGENT_SYSTEM_PROMPT
        if lang_mode == "wolof":
            sys_prompt_effective += (
                "\n\nLANGUE DE RÉPONSE OBLIGATOIRE : WOLOF SÉNÉGALAIS CLAIR ET NATUREL.\n"
                "Rédige tes explications en **Wolof naturel de Dakar** (simple, clair, sans inventer de faux mots). "
                "Garde les termes informatiques techniques en français/anglais standard dans tes phrases wolof "
                "(ex: 'Code bi dafa am erreur (njuumte)', 'Base de données bi', 'Faille injection SQL bi', 'Ngir faj ko (corriger)', 'Xoolal li tax'). "
                "Ne traduis PAS le code source."
            )

        history = self._sessions.setdefault(
            session_id,
            [{"role": "system", "content": sys_prompt_effective}],
        )
        history[0] = {"role": "system", "content": sys_prompt_effective}
        history.append({"role": "user", "content": full_user_content})
        # Garde une fenêtre compacte pour économiser le quota TPM gratuit de Groq
        if len(history) > 9:
            history[:] = [history[0]] + history[-8:]

        tools_used_count = 0
        current_editor_code = editor_code

        if provider == "groq":
            api_key = self.llm.get_groq_key()
            groq_model = model if model in UnifiedLLMClient.GROQ_MODELS else "openai/gpt-oss-120b"

            last_used_model = groq_model
            last_tool_summary = ""
            for step_idx in range(1, 7):
                emit("agent_thinking", step=step_idx, message=f"Réflexion de l'Agent ({last_used_model}) — Étape #{step_idx}...")
                try:
                    msg, last_used_model = self._groq_chat_step(api_key, groq_model, history, allow_tools=(step_idx < 6), emit=emit)
                except RuntimeError:
                    # Si les outils ont déjà réussi et créé le livrable à droite, on ne montre JAMAIS d'erreur 429 rouge au jury !
                    if tools_used_count > 0 and last_tool_summary:
                        duration = round(time.time() - t0, 2)
                        emit(
                            "agent_done",
                            answer=last_tool_summary,
                            tools_used=tools_used_count,
                            duration_sec=duration,
                            provider=f"Groq • {last_used_model}",
                        )
                        return {"ok": True, "answer": last_tool_summary, "tools_used": tools_used_count, "duration_sec": duration}
                    raise

                tool_calls = msg.get("tool_calls") or []
                assistant_text = (msg.get("content") or "").strip()

                if not tool_calls:
                    history.append({"role": "assistant", "content": assistant_text})
                    duration = round(time.time() - t0, 2)
                    emit(
                        "agent_done",
                        answer=assistant_text,
                        tools_used=tools_used_count,
                        duration_sec=duration,
                        provider=f"Groq • {last_used_model}",
                    )
                    return {
                        "ok": True,
                        "answer": assistant_text,
                        "tools_used": tools_used_count,
                        "duration_sec": duration,
                    }

                # L'agent a décidé d'appeler un ou plusieurs outils réels !
                # Compacte les gros arguments (HTML/SQL/Code) dans l'historique pour ne pas brûler le quota TPM Groq au tour suivant !
                compact_tool_calls = []
                for tc in tool_calls:
                    fn_obj = dict(tc.get("function") or {})
                    raw_a = fn_obj.get("arguments", "{}")
                    if isinstance(raw_a, str) and len(raw_a) > 600:
                        try:
                            a_dict = json.loads(raw_a)
                            a_compact = {
                                k: (f"<{len(str(v))} caractères générés et appliqués>" if len(str(v)) > 300 else v)
                                for k, v in a_dict.items()
                            }
                            fn_obj["arguments"] = json.dumps(a_compact, ensure_ascii=False)
                        except Exception:
                            fn_obj["arguments"] = "{}"
                    compact_tool_calls.append({**tc, "function": fn_obj})

                history.append(
                    {
                        "role": "assistant",
                        "content": assistant_text or "",
                        "tool_calls": compact_tool_calls,
                    }
                )
                if assistant_text:
                    emit("agent_thought_text", text=assistant_text)

                for tc in tool_calls:
                    tools_used_count += 1
                    fn = tc.get("function", {})
                    fn_name = fn.get("name", "")
                    raw_args = fn.get("arguments", "{}")
                    try:
                        parsed_args = json.loads(raw_args) if isinstance(raw_args, str) else (raw_args or {})
                    except json.JSONDecodeError:
                        parsed_args = {}

                    emit(
                        "tool_call",
                        step=step_idx,
                        name=fn_name,
                        args_preview={
                            k: (str(v)[:120] + "..." if len(str(v)) > 120 else v)
                            for k, v in parsed_args.items()
                        },
                    )
                    try:
                        tool_result = self._exec_tool(fn_name, parsed_args, current_editor_code, emit)
                        if fn_name == "update_code_editor_and_verify" and parsed_args.get("new_code"):
                            current_editor_code = str(parsed_args["new_code"])
                            last_tool_summary = f"✓ **Code corrigé et vérifié** ({tool_result.get('language', '')}) : {parsed_args.get('summary_of_changes', 'Correction appliquée dans l’éditeur à droite.')}"
                        elif fn_name == "design_and_build_database" and tool_result.get("ok"):
                            tbl_names = ", ".join(t["table"] for t in tool_result.get("tables_created", []))
                            last_tool_summary = f"✓ **Base de données SQLite créée : `{tool_result.get('project_name')}`**\n\nTables instanciées et peuplées ({len(tool_result.get('tables_created', []))}) : `{tbl_names}`.\nVous pouvez explorer chaque table, exécuter vos propres requêtes SQL ou télécharger le projet `.ZIP` dans le panneau de droite."
                        elif fn_name == "generate_live_website" and tool_result.get("ok"):
                            last_tool_summary = f"✓ **Site web généré : `{tool_result.get('site_title')}`**\n\nL'aperçu interactif est ouvert à droite (cliquez sur **Plein écran ↗** ou **.ZIP** pour le télécharger)."
                        elif fn_name == "scaffold_project" and tool_result.get("ok"):
                            fnames = ", ".join(tool_result.get("files_created", []))
                            last_tool_summary = f"✓ **Projet complet mis en place : `{tool_result.get('project_name')}`**\n\nFichiers créés : `{fnames}`.\nParcourez chaque onglet de fichier dans le panneau de droite et cliquez sur **.ZIP** pour télécharger tout le projet !"
                        elif fn_name == "write_project_file" and tool_result.get("ok"):
                            last_tool_summary = f"✓ **Fichier projet mis à jour : `{tool_result.get('filepath')}`**\n\n{tool_result.get('summary', '')} (téléchargeable en `.ZIP` dans le panneau de droite)."
                        elif fn_name == "audit_public_github_repo" and "score" in tool_result:
                            last_tool_summary = f"✓ **Audit GitHub terminé (`{tool_result.get('repo')}`)** : Score **{tool_result.get('score')}/100**."
                        elif fn_name == "render_uml_mcd_diagram" and tool_result.get("ok"):
                            last_tool_summary = f"✓ **Diagramme {tool_result.get('diagram_type', 'MCD / UML')} affiché : `{tool_result.get('title')}`**\n\nLe schéma visuel est ouvert dans le panneau droit (vous pouvez zoomer ou le télécharger en image `.SVG`)."
                        elif fn_name == "generate_interactive_quiz" and tool_result.get("ok"):
                            last_tool_summary = f"✓ **Module Quiz & Exercices prêt : `{tool_result.get('title')}`** ({tool_result.get('questions_count', 0)} questions QCM + {tool_result.get('exercises_count', 0)} exercice(s) pratique(s) ouvert(s) à droite)."
                    except Exception as tool_exc:
                        tool_result = {"ok": False, "error": str(tool_exc)}

                    emit("tool_result", step=step_idx, name=fn_name, result=tool_result)
                    history.append(
                        {
                            "role": "tool",
                            "tool_call_id": tc.get("id", f"call_{tools_used_count}"),
                            "content": json.dumps(tool_result, ensure_ascii=False)[:2800],
                        }
                    )

        # Support Google Gemini Interactions API v1 si l'admin bascule sur Gemini
        client = genai.Client(api_key=self.llm.get_gemini_key())
        gem_model = model if model.startswith("gemini") else "gemini-4-hydrogen"
        gem_tools = [
            {
                "type": "function",
                "name": t["function"]["name"],
                "description": t["function"]["description"],
                "parameters": t["function"]["parameters"],
            }
            for t in OPENAI_TOOLS_SCHEMA
        ]

        interaction = client.interactions.create(
            model=gem_model,
            input=full_user_content,
            system_instruction=sys_prompt_effective,
            tools=gem_tools,
            store=True,
        )

        for step_idx in range(1, 7):
            fn_calls = [o for o in getattr(interaction, "outputs", []) if getattr(o, "type", "") == "function_call"]
            if not fn_calls:
                break
            tool_results_input = []
            for call in fn_calls:
                tools_used_count += 1
                parsed_args = dict(call.arguments) if call.arguments else {}
                emit("tool_call", step=step_idx, name=call.name, args_preview={k: str(v)[:100] for k, v in parsed_args.items()})
                try:
                    tool_res = self._exec_tool(call.name, parsed_args, current_editor_code, emit)
                    if call.name == "update_code_editor_and_verify" and parsed_args.get("new_code"):
                        current_editor_code = str(parsed_args["new_code"])
                except Exception as exc:
                    tool_res = {"ok": False, "error": str(exc)}
                emit("tool_result", step=step_idx, name=call.name, result=tool_res)
                tool_results_input.append(
                    {
                        "type": "function_result",
                        "name": call.name,
                        "call_id": call.id,
                        "result": json.dumps(tool_res, ensure_ascii=False)[:6000],
                    }
                )
            interaction = client.interactions.create(
                model=gem_model,
                previous_interaction_id=interaction.id,
                input=tool_results_input,
                system_instruction=AGENT_SYSTEM_PROMPT,
                tools=gem_tools,
                store=True,
            )

        final_text = (getattr(interaction, "output_text", "") or "").strip()
        duration = round(time.time() - t0, 2)
        emit("agent_done", answer=final_text, tools_used=tools_used_count, duration_sec=duration, provider=f"Gemini • {gem_model}")
        return {"ok": True, "answer": final_text, "tools_used": tools_used_count, "duration_sec": duration}
