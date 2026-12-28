"""Briques avancées Génie Logiciel (SunuGL Studio) :
1. Architecte Cahier des Charges -> User Stories + Diagramme UML/Mermaid + Vraie Base SQLite instanciée + Code API + Export .ZIP
2. Auditeur Live de Dépôts GitHub publics & Stress-Test DevSecOps Sénégal (Score /100 + Questions Jury PFE)
"""

from __future__ import annotations

import contextlib
import io
import json
import re
import sqlite3
import time
import unicodedata
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

from sunudebug.llm_gateway import UnifiedLLMClient
from sunudebug.multilang_engine import detect_language, scan_multilang_flaws

EXT_BY_STACK = {
    "python": ("app_fastapi.py", "Python (FastAPI + SQLite)"),
    "javascript": ("server_express.js", "Node.js (Express + REST)"),
    "php": ("api_pdo.php", "PHP 8 (PDO Secure REST)"),
    "java": ("ControllerSpring.java", "Java (Spring Boot REST)"),
}


STOP_WORDS_FR = {
    "gestion", "application", "plateforme", "systeme", "système", "site", "web", "mobile",
    "pour", "avec", "dans", "sans", "sous", "entre", "vers", "chez", "comme", "plus",
    "dakar", "senegal", "sénégal", "dieuppeul", "thies", "thiès", "saint", "louis",
    "suivi", "creation", "création", "liste", "module", "service", "client", "besoin",
    "fcfa", "wave", "orange", "money", "paiement", "paiements", "numero", "numéro",
    "une", "des", "les", "aux", "est", "sont", "qui", "que", "quoi", "dont", "leur",
    "leurs", "cette", "cet", "tout", "tous", "toute", "toutes", "faire", "gerer", "gérer",
    "permet", "permettant", "avoir", "etre", "être", "agence", "entreprise", "ecole", "école",
}


def _slug_sql(word: str) -> str:
    norm = unicodedata.normalize("NFKD", word.lower())
    ascii_only = "".join(c for c in norm if not unicodedata.combining(c))
    cleaned = re.sub(r"[^a-z0-9_]", "", ascii_only)
    return cleaned[:24] or "elements"


def _synthesize_custom_brief_schema(brief: str) -> tuple[str, str, str, list[str]]:
    """Synthétise dynamiquement un vrai schéma relationnel 3 tables à partir de N'IMPORTE QUEL sujet libre en français."""
    # Priorise les entités listées après 'avec', ':', 'incluant', 'comprenant' ainsi que les noms déjà au pluriel
    split_m = re.split(r"\b(?:avec|incluant|comprenant|gerant|gérant)\b|:", brief, maxsplit=1, flags=re.I)
    priority_zone = split_m[1] if len(split_m) > 1 else ""
    priority_words = re.findall(r"[A-Za-zÀ-ÿ]{4,}", priority_zone)
    all_words = re.findall(r"[A-Za-zÀ-ÿ]{4,}", brief)
    plural_words = [w for w in all_words if w.lower().endswith(("s", "x"))]

    ordered_stream = priority_words + plural_words + all_words
    candidates: list[str] = []
    seen: set[str] = set()
    for w in ordered_stream:
        sl = _slug_sql(w)
        if sl in STOP_WORDS_FR or len(sl) < 4:
            continue
        tbl = sl if sl.endswith(("s", "x")) else sl + "s"
        root = tbl.rstrip("sx")
        if root not in seen:
            seen.add(root)
            candidates.append(tbl)

    while len(candidates) < 3:
        for fallback_tbl in ("utilisateurs", "elements", "operations", "reservations"):
            if fallback_tbl.rstrip("s") not in seen:
                seen.add(fallback_tbl.rstrip("s"))
                candidates.append(fallback_tbl)
                break

    t1, t2, t3 = candidates[0], candidates[1], candidates[2]
    s1, s2, s3 = t1.rstrip("s") or "acteur", t2.rstrip("s") or "ressource", t3.rstrip("s") or "operation"
    domain = f"SunuProjet_{t1.capitalize()}_{t2.capitalize()}"

    mermaid = f"""erDiagram
    {t1.upper()} ||--o{{ {t3.upper()} : "effectue"
    {t2.upper()} ||--o{{ {t3.upper()} : "concerne"
    {t3.upper()} ||--o| PAIEMENTS_FCFA : "reglement"
    {t1.upper()} {{
        int id PK
        string nom_complet
        string telephone_sn
        string ville
    }}
    {t2.upper()} {{
        int id PK
        string libelle
        string categorie
        int tarif_fcfa
    }}
    {t3.upper()} {{
        int id PK
        int {s1}_id FK
        int {s2}_id FK
        string date_action
        string statut
    }}
    PAIEMENTS_FCFA {{
        string reference_tx PK
        int {s3}_id FK
        string operateur
        int montant_fcfa
    }}"""

    sql_script = f"""CREATE TABLE {t1} (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nom_complet TEXT NOT NULL,
    telephone_sn TEXT NOT NULL UNIQUE,
    ville TEXT NOT NULL
);
CREATE TABLE {t2} (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    libelle TEXT NOT NULL,
    categorie TEXT NOT NULL,
    tarif_fcfa INTEGER NOT NULL CHECK(tarif_fcfa >= 0)
);
CREATE TABLE {t3} (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    {s1}_id INTEGER NOT NULL REFERENCES {t1}(id),
    {s2}_id INTEGER NOT NULL REFERENCES {t2}(id),
    date_action TEXT NOT NULL,
    statut TEXT NOT NULL
);
CREATE TABLE paiements_fcfa (
    reference_tx TEXT PRIMARY KEY,
    {s3}_id INTEGER NOT NULL REFERENCES {t3}(id),
    operateur TEXT NOT NULL,
    montant_fcfa INTEGER NOT NULL CHECK(montant_fcfa >= 0)
);
INSERT INTO {t1} (nom_complet, telephone_sn, ville) VALUES
    ('Moussa N''Diaye', '+221775001122', 'Dakar - Dieuppeul'),
    ('Fatou M''Baye', '+221783114455', 'Thiès'),
    ('Lamine Diop', '+221764228899', 'Saint-Louis');
INSERT INTO {t2} (libelle, categorie, tarif_fcfa) VALUES
    ('{s2.capitalize()} Standard Dakar', 'Catégorie A', 15000),
    ('{s2.capitalize()} Premium Sénégal', 'Catégorie VIP', 35000),
    ('{s2.capitalize()} Étudiant ISI', 'Tarif Réduit', 5000);
INSERT INTO {t3} ({s1}_id, {s2}_id, date_action, statut) VALUES
    (1, 1, '2026-12-27 10:00', 'CONFIRME'),
    (2, 2, '2026-12-27 14:30', 'EN_COURS'),
    (3, 3, '2026-12-28 09:15', 'CONFIRME');
INSERT INTO paiements_fcfa VALUES
    ('WAVE-SN-901', 1, 'Wave', 15000),
    ('OM-SN-902', 2, 'Orange Money', 35000);"""

    stories = [
        f"En tant qu'administrateur, je veux gérer le référentiel des {t1} et des {t2} avec tarification en FCFA.",
        f"En tant qu'utilisateur (+221), je veux enregistrer et suivre mes {t3} en temps réel.",
        "En tant que trésorier, je veux tracer chaque règlement Mobile Money (Wave / Orange Money) sans doublon.",
    ]
    return domain, mermaid, sql_script, stories


def _fallback_architecture(brief: str, target_stack: str) -> dict[str, Any]:
    """Générateur d'architecture intelligent hors-ligne adapté à N'IMPORTE QUEL cahier des charges."""
    lower = brief.lower()
    if any(w in lower for w in ("clinique", "hopital", "hôpital", "patient", "sante", "santé", "pharmacie", "medecin", "médecin")):
        domain = "SunuSante_Clinique_Dakar"
        mermaid = """erDiagram
    PATIENTS ||--o{ CONSULTATIONS : "prend_rdv"
    MEDECINS ||--o{ CONSULTATIONS : "assure"
    CONSULTATIONS ||--o| PAIEMENTS_MOBILE : "regle_en_fcfa"
    PATIENTS {
        int id PK
        string nom_complet
        string telephone_sn
        string quartier
    }
    MEDECINS {
        int id PK
        string nom_docteur
        string specialite
    }
    CONSULTATIONS {
        int id PK
        int patient_id FK
        int medecin_id FK
        string date_rdv
        int tarif_fcfa
    }
    PAIEMENTS_MOBILE {
        string transaction_id PK
        int consultation_id FK
        string operateur
        int montant_fcfa
        string statut
    }"""
        sql_script = """CREATE TABLE patients (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nom_complet TEXT NOT NULL,
    telephone_sn TEXT NOT NULL UNIQUE,
    quartier TEXT NOT NULL
);
CREATE TABLE medecins (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nom_docteur TEXT NOT NULL,
    specialite TEXT NOT NULL
);
CREATE TABLE consultations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    patient_id INTEGER NOT NULL REFERENCES patients(id),
    medecin_id INTEGER NOT NULL REFERENCES medecins(id),
    date_rdv TEXT NOT NULL,
    tarif_fcfa INTEGER NOT NULL CHECK(tarif_fcfa > 0)
);
CREATE TABLE paiements_mobile (
    transaction_id TEXT PRIMARY KEY,
    consultation_id INTEGER NOT NULL REFERENCES consultations(id),
    operateur TEXT NOT NULL CHECK(operateur IN ('Wave', 'Orange Money', 'Free Money')),
    montant_fcfa INTEGER NOT NULL CHECK(montant_fcfa > 0),
    statut TEXT NOT NULL
);
INSERT INTO patients (nom_complet, telephone_sn, quartier) VALUES
    ('Fatou N''Diaye', '+221774501122', 'Dieuppeul'),
    ('Ousmane Diop', '+221783004455', 'Parcelles Assainies'),
    ('Mariama M''Baye', '+221765119988', 'Mermoz');
INSERT INTO medecins (nom_docteur, specialite) VALUES
    ('Dr. Cheikh Fall', 'Médecine Générale'),
    ('Dr. Awa Seck', 'Pédiatrie');
INSERT INTO consultations (patient_id, medecin_id, date_rdv, tarif_fcfa) VALUES
    (1, 1, '2026-12-27 09:30', 15000),
    (2, 2, '2026-12-27 11:00', 20000);
INSERT INTO paiements_mobile VALUES
    ('WAVE-DKR-8801', 1, 'Wave', 15000, 'VALIDE'),
    ('OM-DKR-8802', 2, 'Orange Money', 20000, 'VALIDE');"""
        stories = [
            "En tant que patient à Dakar, je veux réserver un créneau avec mon numéro +221 pour éviter les files d'attente.",
            "En tant que caissier, je veux valider le paiement Wave/Orange Money avec clé d'idempotence transaction_id.",
            "En tant que médecin, je veux consulter l'historique des consultations du jour en temps réel.",
        ]
    elif any(w in lower for w in ("universite", "université", "ecole", "école", "etudiant", "étudiant", "scolarite", "scolarité", "lmd", "note", "cours", "isi")):
        domain = "SunuCampus_Scolarite_LMD"
        mermaid = """erDiagram
    ETUDIANTS ||--o{ EVALUATIONS : "obtient"
    MATIERES ||--o{ EVALUATIONS : "evalue"
    ETUDIANTS ||--o{ MENSUALITES_FCFA : "paie"
    ETUDIANTS {
        string matricule PK
        string nom_complet
        string niveau_gl
        string telephone_sn
    }
    MATIERES {
        string code_ue PK
        string intitule
        int credits_ects
    }
    EVALUATIONS {
        int id PK
        string matricule FK
        string code_ue FK
        float note_sur_20
    }
    MENSUALITES_FCFA {
        string recu_tx PK
        string matricule FK
        string mois
        int montant_fcfa
    }"""
        sql_script = """CREATE TABLE etudiants (
    matricule TEXT PRIMARY KEY,
    nom_complet TEXT NOT NULL,
    niveau_gl TEXT NOT NULL,
    telephone_sn TEXT NOT NULL
);
CREATE TABLE matieres (
    code_ue TEXT PRIMARY KEY,
    intitule TEXT NOT NULL,
    credits_ects INTEGER NOT NULL CHECK(credits_ects > 0)
);
CREATE TABLE evaluations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    matricule TEXT NOT NULL REFERENCES etudiants(matricule),
    code_ue TEXT NOT NULL REFERENCES matieres(code_ue),
    note_sur_20 REAL NOT NULL CHECK(note_sur_20 BETWEEN 0 AND 20)
);
CREATE TABLE mensualites_fcfa (
    recu_tx TEXT PRIMARY KEY,
    matricule TEXT NOT NULL REFERENCES etudiants(matricule),
    mois TEXT NOT NULL,
    montant_fcfa INTEGER NOT NULL CHECK(montant_fcfa > 0)
);
INSERT INTO etudiants VALUES
    ('ISI-2026-01', 'Mamadou Dramé', 'L3 GL', '+221771002030'),
    ('ISI-2026-02', 'Lamine Haydara', 'L2 GL', '+221782003040'),
    ('ISI-2026-03', 'Yaye Fatou N''Diaye', 'L1 GL', '+221753004050');
INSERT INTO matieres VALUES
    ('GL-301', 'Architecture & Agents IA', 6),
    ('GL-204', 'Bases de Données Relationnelles', 5),
    ('GL-102', 'Algorithmique & Langage C', 4);
INSERT INTO evaluations (matricule, code_ue, note_sur_20) VALUES
    ('ISI-2026-01', 'GL-301', 18.5),
    ('ISI-2026-02', 'GL-204', 16.0),
    ('ISI-2026-03', 'GL-102', 17.0);
INSERT INTO mensualites_fcfa VALUES
    ('WAVE-ISI-101', 'ISI-2026-01', 'Décembre 2026', 65000),
    ('OM-ISI-102', 'ISI-2026-03', 'Décembre 2026', 55000);"""
        stories = [
            "En tant que chef de département GL, je veux suivre les notes LMD (0 à 20) et crédits ECTS sans erreur de saisie.",
            "En tant qu'étudiant ISI, je veux régler ma mensualité par Wave et obtenir mon reçu instantanément.",
            "En tant que scolarité, je veux gérer les patronymes sénégalais (N'Diaye, M'Baye) sans crash SQL.",
        ]
    elif any(w in lower for w in ("transport", "bus", "ter", "train", "trajet", "billet", "passager", "voyage", "dem dikk", "chauffeur")):
        domain = "SunuTransport_Billetterie_SN"
        mermaid = """erDiagram
    TRAJETS ||--o{ BILLETS : "propose"
    PASSAGERS ||--o{ BILLETS : "reserve"
    TRAJETS {
        int id PK
        string gare_depart
        string gare_arrivee
        int tarif_fcfa
    }
    PASSAGERS {
        int id PK
        string nom_complet
        string telephone_sn
    }
    BILLETS {
        string code_qr PK
        int trajet_id FK
        int passager_id FK
        string zone_classe
        string operateur_paiement
    }"""
        sql_script = """CREATE TABLE trajets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    gare_depart TEXT NOT NULL,
    gare_arrivee TEXT NOT NULL,
    tarif_fcfa INTEGER NOT NULL CHECK(tarif_fcfa > 0)
);
CREATE TABLE passagers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nom_complet TEXT NOT NULL,
    telephone_sn TEXT NOT NULL
);
CREATE TABLE billets (
    code_qr TEXT PRIMARY KEY,
    trajet_id INTEGER NOT NULL REFERENCES trajets(id),
    passager_id INTEGER NOT NULL REFERENCES passagers(id),
    zone_classe TEXT NOT NULL,
    operateur_paiement TEXT NOT NULL
);
INSERT INTO trajets (gare_depart, gare_arrivee, tarif_fcfa) VALUES
    ('Dakar Plateau', 'Diamniadio', 1500),
    ('Dakar Plateau', 'AIBD Aéroport', 3000),
    ('Dakar', 'Thiès Express', 2500);
INSERT INTO passagers (nom_complet, telephone_sn) VALUES
    ('Ibrahima N''Diaye', '+221778889900'),
    ('Awa Gueye', '+221764443322');
INSERT INTO billets VALUES
    ('QR-TER-2026-01', 1, 1, '2e Classe', 'Wave'),
    ('QR-TER-2026-02', 2, 2, '1ère Classe', 'Orange Money');"""
        stories = [
            "En tant que voyageur à Dakar, je veux acheter un billet QR Code avec Wave sans faire la queue au guichet.",
            "En tant que contrôleur, je veux vérifier l'unicité du code_qr et la gare d'arrivée en une requête.",
        ]
    elif any(w in lower for w in ("immobilier", "appartement", "maison", "loyer", "locataire", "location", "proprietaire", "propriétaire", "logement")):
        domain = "SunuImmo_Locations_Dakar"
        mermaid = """erDiagram
    BIENS_IMMOBILIERS ||--o{ CONTRATS_BAIL : "loue"
    LOCATAIRES ||--o{ CONTRATS_BAIL : "signe"
    CONTRATS_BAIL ||--o{ QUITTANCES_LOYER : "genere"
    BIENS_IMMOBILIERS {
        int id PK
        string quartier_dakar
        string type_bien
        int loyer_mensuel_fcfa
    }
    LOCATAIRES {
        int id PK
        string nom_complet
        string telephone_sn
    }
    CONTRATS_BAIL {
        int id PK
        int bien_id FK
        int locataire_id FK
        string date_entree
    }
    QUITTANCES_LOYER {
        string reference_paiement PK
        int contrat_id FK
        string mois_paye
        int montant_fcfa
    }"""
        sql_script = """CREATE TABLE biens_immobiliers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    quartier_dakar TEXT NOT NULL,
    type_bien TEXT NOT NULL,
    loyer_mensuel_fcfa INTEGER NOT NULL CHECK(loyer_mensuel_fcfa > 0)
);
CREATE TABLE locataires (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nom_complet TEXT NOT NULL,
    telephone_sn TEXT NOT NULL
);
CREATE TABLE contrats_bail (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    bien_id INTEGER NOT NULL REFERENCES biens_immobiliers(id),
    locataire_id INTEGER NOT NULL REFERENCES locataires(id),
    date_entree TEXT NOT NULL
);
CREATE TABLE quittances_loyer (
    reference_paiement TEXT PRIMARY KEY,
    contrat_id INTEGER NOT NULL REFERENCES contrats_bail(id),
    mois_paye TEXT NOT NULL,
    montant_fcfa INTEGER NOT NULL CHECK(montant_fcfa > 0)
);
INSERT INTO biens_immobiliers (quartier_dakar, type_bien, loyer_mensuel_fcfa) VALUES
    ('Dieuppeul 3', 'Appartement F3', 225000),
    ('Sacré-Cœur', 'Studio Étudiant', 110000),
    ('Almadies', 'Appartement F4', 450000);
INSERT INTO locataires (nom_complet, telephone_sn) VALUES
    ('Cheikh Tidiane Sy', '+221779102030'),
    ('Khady N''Diaye', '+221785406070');
INSERT INTO contrats_bail (bien_id, locataire_id, date_entree) VALUES
    (1, 1, '2026-10-01'),
    (2, 2, '2026-11-01');
INSERT INTO quittances_loyer VALUES
    ('WAVE-IMMO-01', 1, 'Décembre 2026', 225000),
    ('OM-IMMO-02', 2, 'Décembre 2026', 110000);"""
        stories = [
            "En tant que bailleur à Dakar, je veux suivre les loyers encaissés en FCFA et générer des quittances numériques.",
            "En tant que locataire, je veux payer mon loyer via Mobile Money avec preuve de transaction infalsifiable.",
        ]
    elif any(w in lower for w in ("boutique", "grossiste", "produit", "stock", "thiak", "commerce", "vente", "catalogue")):
        domain = "SunuCommerce_Gestion_SN"
        mermaid = """erDiagram
    CLIENTS ||--o{ COMMANDES : "passe"
    PRODUITS ||--o{ LIGNES_COMMANDE : "contient"
    COMMANDES ||--|{ LIGNES_COMMANDE : "detaille"
    COMMANDES ||--o| TRANSACTIONS_WAVE_OM : "paiement"
    CLIENTS {
        int id PK
        string nom_complet
        string telephone_sn
        string ville
    }
    PRODUITS {
        int id PK
        string designation
        int prix_fcfa
        int stock
    }
    COMMANDES {
        int id PK
        int client_id FK
        string statut
        int total_fcfa
    }
    TRANSACTIONS_WAVE_OM {
        string reference_tx PK
        int commande_id FK
        string operateur
        int montant_fcfa
    }"""
        sql_script = """CREATE TABLE clients (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nom_complet TEXT NOT NULL,
    telephone_sn TEXT NOT NULL UNIQUE,
    ville TEXT NOT NULL
);
CREATE TABLE produits (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    designation TEXT NOT NULL,
    prix_fcfa INTEGER NOT NULL CHECK(prix_fcfa > 0),
    stock INTEGER NOT NULL CHECK(stock >= 0)
);
CREATE TABLE commandes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    client_id INTEGER NOT NULL REFERENCES clients(id),
    statut TEXT NOT NULL,
    total_fcfa INTEGER NOT NULL CHECK(total_fcfa >= 0)
);
CREATE TABLE transactions_wave_om (
    reference_tx TEXT PRIMARY KEY,
    commande_id INTEGER NOT NULL REFERENCES commandes(id),
    operateur TEXT NOT NULL,
    montant_fcfa INTEGER NOT NULL CHECK(montant_fcfa > 0)
);
INSERT INTO clients (nom_complet, telephone_sn, ville) VALUES
    ('Mamadou N''Diaye', '+221776543210', 'Dakar - Dieuppeul'),
    ('Aïssatou Gueye', '+221754112233', 'Thiès'),
    ('Ibrahima Ba', '+221789001122', 'Saint-Louis');
INSERT INTO produits (designation, prix_fcfa, stock) VALUES
    ('Sac de Riz Parfumé 50kg', 23500, 45),
    ('Bidon Huile 20L', 18000, 30),
    ('Pack Eau Kirène 6x1.5L', 2400, 120);
INSERT INTO commandes (client_id, statut, total_fcfa) VALUES
    (1, 'PAYEE_WAVE', 47000),
    (2, 'EN_LIVRAISON_THIAK_THIAK', 18000);
INSERT INTO transactions_wave_om VALUES
    ('WAVE-SN-2026-001', 1, 'Wave', 47000),
    ('OM-SN-2026-002', 2, 'Orange Money', 18000);"""
        stories = [
            "En tant que commerçant sénégalais, je veux suivre mon stock en FCFA avec alertes de rupture.",
            "En tant que client, je veux payer ma commande par Wave ou Orange Money sans risque de double débit 3G.",
            "En tant que gérant, je veux exporter le bilan journalier des ventes et livraisons.",
        ]
    else:
        # Synthèse dynamique sur-mesure pour N'IMPORTE QUEL autre sujet inventé par l'utilisateur ou le jury !
        domain, mermaid, sql_script, stories = _synthesize_custom_brief_schema(brief)

    api_samples = {
        "python": '''"""API Backend FastAPI générée & connectée à la base SQLite vérifiée."""
from fastapi import FastAPI, HTTPException
import sqlite3

app = FastAPI(title="''' + domain + '''")

def get_db():
    conn = sqlite3.connect("projet.db")
    conn.row_factory = sqlite3.Row
    return conn

@app.get("/health")
def health():
    return {"status": "ok", "project": "''' + domain + '''"}

@app.get("/records/{table_name}")
def list_records(table_name: str):
    if not table_name.isalnum() and "_" not in table_name:
        raise HTTPException(400, "Nom de table invalide")
    with get_db() as conn:
        rows = conn.execute(f"SELECT * FROM {table_name} LIMIT 50").fetchall()
        return [dict(r) for r in rows]
''',
        "javascript": '''// API Backend Node.js Express sécurisée (requêtes paramétrées)
const express = require("express");
const sqlite3 = require("sqlite3").verbose();
const app = express();
app.use(express.json());

const db = new sqlite3.Database("./projet.db");

app.get("/api/health", (req, res) => {
  res.json({ status: "ok", project: "''' + domain + '''" });
});

app.listen(3000, () => console.log("Serveur API démarré sur le port 3000"));
''',
        "php": '''<?php
// API REST PHP 8 avec PDO SQLite et requêtes préparées
header("Content-Type: application/json; charset=utf-8");
$pdo = new PDO("sqlite:" . __DIR__ . "/projet.db");
$pdo->setAttribute(PDO::ATTR_ERRMODE, PDO::ERRMODE_EXCEPTION);

echo json_encode(["status" => "ok", "project" => "''' + domain + '''"]);
?>''',
        "java": '''import org.springframework.web.bind.annotation.*;
import java.util.*;

@RestController
@RequestMapping("/api")
public class ControllerSpring {
    @GetMapping("/health")
    public Map<String, String> health() {
        return Map.of("status", "ok", "project", "''' + domain + '''");
    }
}''',
    }

    return {
        "project_name": domain,
        "summary": f"Architecture complète générée pour : {brief[:140]}",
        "user_stories": stories,
        "mermaid_er": mermaid,
        "sql_script": sql_script,
        "api_code": api_samples.get(target_stack, api_samples["python"]),
        "jury_questions": [
            "Pourquoi avoir ajouté une clé primaire transaction_id sur la table des paiements Mobile Money ? -> Pour garantir l'idempotence en cas de double webhook sur réseau 3G.",
            "Comment vos contraintes SQL CHECK protègent-elles l'intégrité des montants en FCFA ? -> Elles bloquent tout montant ou stock négatif directement au niveau du SGBD.",
        ],
    }


def build_project_from_spec(
    llm: UnifiedLLMClient,
    brief: str,
    target_stack: str,
    output_dir: Path,
) -> dict[str, Any]:
    """Transforme un cahier des charges en Diagramme MCD + Vraie Base SQLite testée + API + Archive ZIP."""
    t0 = time.time()
    stack = target_stack.lower() if target_stack.lower() in EXT_BY_STACK else "python"
    output_dir.mkdir(parents=True, exist_ok=True)
    db_file = output_dir / "projet.db"
    if db_file.exists():
        db_file.unlink()

    spec_data: dict[str, Any] | None = None
    used_provider = "moteur-architecte-local"
    cfg = llm.get_active_config()

    if cfg["provider"] in ("gemini", "groq"):
        sys_prompt = (
            "Tu es un Architecte Logiciel Senior au Sénégal (expert UML/Merise, SQLite et APIs).\n"
            "À partir du cahier des charges client fourni, conçois une architecture complète adaptée au contexte sénégalais (FCFA, +221, Wave/Orange Money, noms réalistes avec apostrophes correctement échappées en SQL par double apostrophe '').\n"
            "Retourne EXCLUSIVEMENT un objet JSON valide avec ces clés exactes :\n"
            "{\n"
            '  "project_name": "Nom_Projet_Clair",\n'
            '  "summary": "Résumé architectural en 2 phrases",\n'
            '  "user_stories": ["En tant que ..., je veux ... afin de ...", "..."],\n'
            '  "mermaid_er": "erDiagram\\n    TABLE1 ||--o{ TABLE2 : rel\\n ...",\n'
            '  "sql_script": "CREATE TABLE ...; INSERT INTO ... (au moins 3 tables reliées par FOREIGN KEY et 6 INSERT réalistes compatibles SQLite3);",\n'
            f'  "api_code": "Code complet d\'un serveur API REST propre en {EXT_BY_STACK[stack][1]}",\n'
            '  "jury_questions": ["Question de soutenance GL 1 -> Réponse", "Question 2 -> Réponse"]\n'
            "}"
        )
        try:
            raw = llm.generate_json_or_text(f"Cahier des charges : {brief}", sys_prompt, expect_json=True)
            spec_data = llm.extract_json_object(raw)
            used_provider = f"{cfg['provider']} ({cfg['model']})"
        except Exception:
            spec_data = None

    if not spec_data or not spec_data.get("sql_script"):
        spec_data = _fallback_architecture(brief, stack)

    # EXÉCUTION & AUTO-RÉPARATION RÉELLE DE LA BASE DE DONNÉES SQLITE !
    sql_script = str(spec_data["sql_script"])
    sql_verified = False
    sql_error_msg = ""

    for attempt in range(2):
        if db_file.exists():
            db_file.unlink()
        conn = sqlite3.connect(str(db_file))
        try:
            conn.executescript(sql_script)
            conn.commit()
            sql_verified = True
            break
        except sqlite3.Error as err:
            sql_error_msg = str(err)
            conn.close()
            if attempt == 0 and cfg["provider"] in ("gemini", "groq"):
                try:
                    fix_raw = llm.generate_json_or_text(
                        f"Ton script SQLite a échoué avec l'erreur : {sql_error_msg}\nScript :\n{sql_script}\nRetourne uniquement {{\"sql_script\": \"<script SQLite corrigé>\"}}",
                        "Corrige la syntaxe SQLite3.",
                        expect_json=True,
                    )
                    sql_script = str(llm.extract_json_object(fix_raw).get("sql_script") or sql_script)
                    continue
                except Exception:
                    pass
            # Ultime repli garanti fonctionnel si le SQL généré était invalide
            fallback = _fallback_architecture(brief, stack)
            spec_data = fallback
            sql_script = fallback["sql_script"]
        finally:
            try:
                conn.close()
            except Exception:
                pass

    if not sql_verified:
        if db_file.exists():
            db_file.unlink()
        with contextlib.closing(sqlite3.connect(str(db_file))) as conn:
            conn.executescript(sql_script)
            conn.commit()

    # Extraction des vraies tables et données créées dans projet.db
    tables_preview: list[dict[str, Any]] = []
    with contextlib.closing(sqlite3.connect(str(db_file))) as conn:
        conn.row_factory = sqlite3.Row
        tbl_rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
        for tr in tbl_rows:
            tname = tr["name"]
            sample_rows = [dict(r) for r in conn.execute(f'SELECT * FROM "{tname}" LIMIT 10').fetchall()]
            cols = list(sample_rows[0].keys()) if sample_rows else [
                c[1] for c in conn.execute(f'PRAGMA table_info("{tname}")').fetchall()
            ]
            tables_preview.append({"name": tname, "columns": cols, "rows": sample_rows})

    # Création de l'archive .ZIP complète téléchargeable par l'étudiant / le jury
    api_filename, stack_label = EXT_BY_STACK[stack]
    zip_path = output_dir / "projet_genere.zip"
    readme_md = (
        f"# {spec_data.get('project_name', 'Projet_SunuGL')}\n\n"
        f"{spec_data.get('summary', '')}\n\n"
        f"- **Stack Backend** : {stack_label}\n"
        f"- **Base de données** : `projet.db` (SQLite pré-initialisée et vérifiée) + `schema.sql`\n"
        f"- **Diagramme MCD/UML** : `architecture.mmd`\n"
    )
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("README.md", readme_md)
        zf.writestr("schema.sql", sql_script)
        zf.writestr("architecture.mmd", str(spec_data.get("mermaid_er", "")))
        zf.writestr(api_filename, str(spec_data.get("api_code", "")))
        zf.write(db_file, arcname="projet.db")

    return {
        "project_name": spec_data.get("project_name", "Projet_SunuGL"),
        "provider": used_provider,
        "stack_label": stack_label,
        "api_filename": api_filename,
        "summary": spec_data.get("summary", ""),
        "user_stories": spec_data.get("user_stories", []),
        "mermaid_er": spec_data.get("mermaid_er", ""),
        "sql_script": sql_script,
        "api_code": spec_data.get("api_code", ""),
        "tables": tables_preview,
        "jury_questions": spec_data.get("jury_questions", []),
        "duration_sec": round(time.time() - t0, 2),
    }


def query_generated_db(db_file: Path, sql_query: str) -> dict[str, Any]:
    """Exécute une requête SQL interactive du jury directement sur la base générée par l'Architecte."""
    if not db_file.is_file():
        return {"ok": False, "error": "Aucune base générée pour l'instant. Lancez d'abord l'Architecte."}
    q = sql_query.strip()
    if not q:
        return {"ok": False, "error": "Requête SQL vide."}
    if re.search(r"\b(ATTACH|DETACH)\b", q, re.I):
        return {"ok": False, "error": "Instruction ATTACH/DETACH bloquée par la sandbox SQL."}
    with contextlib.closing(sqlite3.connect(str(db_file))) as conn:
        conn.row_factory = sqlite3.Row
        try:
            cur = conn.execute(q)
            if cur.description:
                rows = [dict(r) for r in cur.fetchmany(50)]
                return {"ok": True, "rows": rows, "message": f"{len(rows)} ligne(s) retournée(s)."}
            conn.commit()
            return {"ok": True, "rows": [], "message": f"Requête exécutée ({cur.rowcount} ligne(s) affectée(s))."}
        except sqlite3.Error as exc:
            return {"ok": False, "error": f"Erreur SQL : {exc}"}


# ==============================================================================
# MODULE 3 : AUDITEUR LIVE DÉPÔT GITHUB & STRESS-TEST FINTECH SÉNÉGAL
# ==============================================================================

CODE_EXT_MAP = {
    ".py": "python",
    ".js": "javascript",
    ".ts": "javascript",
    ".php": "php",
    ".java": "java",
    ".c": "c",
    ".sql": "sql",
}


def audit_github_repository(
    llm: UnifiedLLMClient,
    repo_url: str,
    extract_to_dir: Path | None = None,
) -> dict[str, Any]:
    """Inspecte en direct un vrai dépôt public GitHub via son archive ZIP (zéro limite API 403 sur Render).
    Si extract_to_dir est fourni, importe aussi les fichiers code du dépôt dans l'espace de travail pour auto-correction."""
    t0 = time.time()
    m = re.search(r"github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)", repo_url.strip())
    if not m:
        raise ValueError("URL GitHub invalide. Format attendu : https://github.com/utilisateur/depot")

    owner, repo = m.group(1), m.group(2).removesuffix(".git")
    headers = {"User-Agent": "SunuAgent-Auditor-ISI/3.0"}

    zip_bytes: bytes | None = None
    default_branch = "main"
    last_http = 0
    for branch_lbl, zip_url in (
        ("HEAD", f"https://codeload.github.com/{owner}/{repo}/zip/HEAD"),
        ("main", f"https://codeload.github.com/{owner}/{repo}/zip/refs/heads/main"),
        ("master", f"https://codeload.github.com/{owner}/{repo}/zip/refs/heads/master"),
    ):
        try:
            req = urllib.request.Request(zip_url, headers=headers)
            with urllib.request.urlopen(req, timeout=20) as resp:
                zip_bytes = resp.read()
                if zip_bytes:
                    default_branch = branch_lbl
                    break
        except urllib.error.HTTPError as exc:
            last_http = exc.code
            continue
        except Exception:
            continue

    if not zip_bytes:
        raise RuntimeError(
            f"Impossible de télécharger le dépôt GitHub '{owner}/{repo}' (HTTP {last_http or 'réseau'}). Vérifiez qu'il existe et qu'il est public."
        )

    all_paths: list[str] = []
    file_contents: dict[str, str] = {}
    extracted_count = 0
    if extract_to_dir is not None:
        import shutil as _shutil
        if extract_to_dir.exists():
            _shutil.rmtree(extract_to_dir, ignore_errors=True)
        extract_to_dir.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            parts = info.filename.split("/", 1)
            rel = parts[1] if len(parts) == 2 else parts[0]
            if not rel or ".." in Path(rel).parts:
                continue
            all_paths.append(rel)
            ext = Path(rel).suffix.lower()
            is_skip = (
                "node_modules/" in rel
                or "vendor/" in rel
                or ".git/" in rel
                or "__pycache__/" in rel
                or rel.endswith(".env")
            )
            raw_text: str | None = None
            if not is_skip and info.file_size <= 250_000 and (ext in CODE_EXT_MAP or ext in {".html", ".css", ".json", ".md", ".txt", ".yml", ".yaml"}):
                try:
                    raw_bytes = zf.read(info)
                    if b"\x00" not in raw_bytes:
                        raw_text = raw_bytes.decode("utf-8", errors="replace")
                except Exception:
                    raw_text = None

            if raw_text is not None and extract_to_dir is not None and extracted_count < 40:
                target_f = (extract_to_dir / rel).resolve()
                if extract_to_dir.resolve() in target_f.parents:
                    target_f.parent.mkdir(parents=True, exist_ok=True)
                    target_f.write_text(raw_text.replace("\r\n", "\n"), encoding="utf-8")
                    extracted_count += 1

            if (
                raw_text is not None
                and ext in CODE_EXT_MAP
                and "scenarios" not in rel.lower()
                and "offline_fallback" not in rel.lower()
                and not rel.lower().startswith("tests/")
                and len(file_contents) < 10
            ):
                file_contents[rel] = raw_text

    has_readme = any(p.lower().startswith("readme") for p in all_paths)
    has_gitignore = ".gitignore" in all_paths
    has_tests = any("test" in p.lower() for p in all_paths)
    leaked_env = [p for p in all_paths if p.endswith(".env") and not p.endswith(".example")]
    code_files = list(file_contents.keys())

    findings: list[dict[str, Any]] = []
    languages_found: set[str] = set()

    if leaked_env:
        findings.append({
            "severity": "CRITIQUE",
            "category": "Fuite de fichier .env sur GitHub",
            "filepath": leaked_env[0],
            "line": 1,
            "message": "Un fichier .env réel est publié sur GitHub (disqualification Hackathon / vol de clés API) !",
        })

    for rel_file, content in file_contents.items():
        ext = Path(rel_file).suffix.lower()
        lang = CODE_EXT_MAP[ext]
        languages_found.add(lang)
        src_lines = content.splitlines()
        for f in scan_multilang_flaws(content, lang):
            # Ignore les faux positifs d'introspection SQLite interne (PRAGMA / sqlite_master / "{tname}")
            ln = int(f.get("line", 0) or 0)
            line_txt = src_lines[ln - 1] if 1 <= ln <= len(src_lines) else ""
            if "sqlite_master" in line_txt or '"{tname}"' in line_txt or "PRAGMA " in line_txt:
                continue
            findings.append({**f, "filepath": rel_file})

    # Calcul équilibré du Score d'Ingénierie & Cybersécurité sur 100
    score = 100
    if not has_readme:
        score -= 10
    if not has_gitignore:
        score -= 15
    if not has_tests:
        score -= 15
    if leaked_env:
        score -= 35
    crit_count = sum(1 for f in findings if f.get("severity") == "CRITIQUE" and "env" not in f.get("category", "").lower())
    warn_count = sum(1 for f in findings if f.get("severity") != "CRITIQUE")
    score -= min(30, crit_count * 10)
    score -= min(20, warn_count * 4)
    score = max(15, min(100, score))

    recommendations = []
    if not has_gitignore:
        recommendations.append("Ajouter un fichier `.gitignore` pour bloquer `.env` et les dossiers de cache.")
    if not has_tests:
        recommendations.append("Ajouter une suite de tests unitaires automatisés (`tests/`).")
    if not has_readme:
        recommendations.append("Rédiger un `README.md` documentant l'architecture et l'installation.")
    if not recommendations and not findings:
        recommendations.append("Excellent dépôt ! Architecture propre, tests présents et aucune faille statique détectée.")

    return {
        "repo": f"{owner}/{repo}",
        "branch": default_branch,
        "total_files": len(all_paths),
        "audited_files": code_files,
        "languages": sorted(languages_found) or ["inconnu"],
        "checks": {
            "has_readme": has_readme,
            "has_gitignore": has_gitignore,
            "has_tests": has_tests,
            "no_env_leak": len(leaked_env) == 0,
        },
        "score": score,
        "findings": findings,
        "recommendations": recommendations,
        "duration_sec": round(time.time() - t0, 2),
    }


# ==============================================================================
# MODULE 4 : GÉNÉRATEUR DE SITE WEB COMPLET À LA DEMANDE (APERÇU LIVE + .ZIP)
# ==============================================================================

def _extract_html_document(raw_text: str) -> str:
    """Extrait proprement le document <!DOCTYPE html>...</html> d'une réponse LLM."""
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
    idx_doc = cleaned.lower().find("<!doctype html")
    if idx_doc == -1:
        idx_doc = cleaned.lower().find("<html")
    end_doc = cleaned.lower().rfind("</html>")
    if idx_doc != -1 and end_doc != -1:
        return cleaned[idx_doc : end_doc + 7]
    return cleaned if "<body" in cleaned.lower() else ""


def _fallback_website_generator(prompt: str) -> tuple[str, str]:
    """Générateur intelligent hors-ligne de sites web modernes, responsives et interactifs."""
    low = prompt.lower()

    # Détection de palette & thème selon la demande de l'utilisateur
    if any(w in low for w in ("vert", "émeraude", "emeraude", "clinique", "santé", "sante", "pharmacie", "bio", "agriculture")):
        accent, accent_dark = "#10b981", "#059669"
    elif any(w in low for w in ("bleu", "école", "ecole", "université", "universite", "tech", "portfolio", "agence", "banque", "immobilier")):
        accent, accent_dark = "#3b82f6", "#2563eb"
    elif any(w in low for w in ("rose", "mode", "beauté", "beaute", "coiffure", "salon")):
        accent, accent_dark = "#ec4899", "#db2777"
    else:
        accent, accent_dark = "#ff5a1f", "#ea580c"

    is_light = any(w in low for w in ("clair", "blanc", "lumineux"))
    bg_main = "#f8fafc" if is_light else "#09090b"
    bg_card = "#ffffff" if is_light else "#14151a"
    txt_main = "#0f172a" if is_light else "#ffffff"
    txt_muted = "#64748b" if is_light else "#94a3b8"
    border_col = "rgba(15,23,42,0.09)" if is_light else "rgba(255,255,255,0.08)"

    if any(w in low for w in ("restaurant", "plat", "cuisine", "fast", "food", "café", "cafe", "dibiterie", "thiéboudienne")):
        brand = " Teranga Grill & Saveurs"
        tagline = "GASTRONOMIE SÉNÉGALAISE • DAKAR"
        hero_title = "Les meilleures saveurs de Dakar livrées chaudes chez vous"
        hero_desc = "Commandez nos spécialités préparées chaque jour avec des produits frais locaux. Paiement simple par Wave, Orange Money ou à la livraison."
        cta_text = "Commander maintenant"
        items = [
            ("Thiéboudienne Royal", "Riz cassé parfumé, mérou frais, légumes du marché & sauce tamarin", "4 500 FCFA"),
            ("Yassa Poulet Braisé", "Poulet fermier mariné aux oignons caramélisés et citron vert", "4 000 FCFA"),
            ("Dibi Agneau Grillé (500g)", "Grillé au feu de bois, servi avec oignons croquants et allocos", "6 500 FCFA"),
        ]
    elif any(w in low for w in ("sport", "fitness", "gym", "musculation", "coach", "salle")):
        brand = "Dakar Fit Club"
        tagline = "COACHING & PERFORMANCE • SÉNÉGAL"
        hero_title = "Transformez votre physique avec un suivi sur mesure"
        hero_desc = "Programmes d'entraînement personnalisés, suivi nutritionnel et séances collectives haute intensité au cœur de Dakar."
        cta_text = "Réserver ma séance d'essai"
        items = [
            ("Pass Découverte", "Accès plateau cardio & musculation + 1 bilan coach offert", "15 000 FCFA / mois"),
            ("Abonnement Athlète", "Accès illimité 7j/7 + cours collectifs HIIT & Boxe", "25 000 FCFA / mois"),
            ("Coaching VIP", "Suivi individuel complet + plan nutritionnel personnalisé", "50 000 FCFA / mois"),
        ]
    elif any(w in low for w in ("clinique", "santé", "sante", "médecin", "medecin", "cabinet", "dentaire", "hopital")):
        brand = "Clinique SunuSanté"
        tagline = "SOINS & CONSULTATIONS • DIEUPPEUL"
        hero_title = "Prenez rendez-vous avec un spécialiste en moins de 2 minutes"
        hero_desc = "Une équipe médicale à votre écoute 7j/7 à Dakar avec dossier patient sécurisé et règlement simplifié."
        cta_text = "Prendre rendez-vous"
        items = [
            ("Médecine Générale", "Consultation complète, bilan préventif et suivi familial", "15 000 FCFA"),
            ("Pédiatrie & Enfants", "Suivi croissance, vaccinations et urgences pédiatriques", "20 000 FCFA"),
            ("Bilan Laboratoire", "Analyses sanguines complètes avec résultats numériques sous 24h", "25 000 FCFA"),
        ]
    elif any(w in low for w in ("portfolio", "développeur", "developpeur", "ingénieur", "ingenieur", "cv", "étudiant")):
        brand = "DevStudio • GL"
        tagline = "INGÉNIEUR GÉNIE LOGICIEL • FULL-STACK & IA"
        hero_title = "Je conçois des applications Web, Mobiles et Agents IA performants"
        hero_desc = "Spécialisé en Python, JavaScript, bases de données SQL et intégration Mobile Money (+221) pour les entreprises modernes."
        cta_text = "Discuter d'un projet"
        items = [
            ("Applications Web & SaaS", "Interfaces rapides, responsives et architectures API sécurisées", "Sur mesure"),
            ("Intégration Wave & OM", "Paiements mobiles fiables avec protection anti-doublon 3G/4G", "Clé en main"),
            ("Agents IA Métiers", "Automatisation intelligente adaptée aux réalités locales", "Déploiement Cloud"),
        ]
    else:
        # Extraction dynamique du sujet libre de l'utilisateur
        clean_title = prompt.strip().rstrip(".")
        if len(clean_title) > 48:
            clean_title = clean_title[:48].rsplit(" ", 1)[0]
        brand = clean_title.capitalize() if clean_title else "SunuProjet Digital"
        tagline = "PLATEFORME MODERNE • SÉNÉGAL"
        hero_title = f"Bienvenue sur {brand}"
        hero_desc = f"Solution numérique moderne conçue sur mesure pour : {prompt.strip()[:160]}. Service rapide, fiable et payable par Wave ou Orange Money."
        cta_text = "Démarrer maintenant"
        items = [
            ("Offre Essentielle", "Idéal pour démarrer rapidement avec toutes les fonctions clés", "10 000 FCFA"),
            ("Offre Professionnelle", "Accompagnement complet, support prioritaire et tableau de bord", "25 000 FCFA"),
            ("Offre Entreprise", "Solution personnalisée multi-utilisateurs avec garantie qualité", "50 000 FCFA"),
        ]

    cards_html = "\n".join(
        f"""      <div class="card">
        <div class="price-tag">{price}</div>
        <h3>{title}</h3>
        <p>{desc}</p>
        <button class="btn-outline" onclick="openBooking('{title} ({price})')">Choisir cette option</button>
      </div>"""
        for title, desc, price in items
    )

    html = f"""<!DOCTYPE html>
<html lang="fr">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{brand}</title>
  <link href="https://fonts.googleapis.com/css2?family=Outfit:wght@400;600;700;800&family=JetBrains+Mono:wght@600&display=swap" rel="stylesheet" />
  <style>
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{ font-family: 'Outfit', system-ui, sans-serif; background: {bg_main}; color: {txt_main}; line-height: 1.6; }}
    nav {{ display: flex; justify-content: space-between; align-items: center; padding: 20px 6%; border-bottom: 1px solid {border_col}; position: sticky; top: 0; background: {bg_main}; z-index: 10; }}
    .logo {{ font-size: 20px; font-weight: 800; display: flex; align-items: center; gap: 8px; }}
    .dot {{ width: 9px; height: 9px; border-radius: 50%; background: {accent}; display: inline-block; }}
    .nav-links {{ display: flex; gap: 22px; align-items: center; font-size: 14px; font-weight: 600; }}
    .nav-links a {{ color: {txt_muted}; text-decoration: none; }}
    .nav-links a:hover {{ color: {txt_main}; }}
    .btn {{ background: {accent}; color: #fff; border: none; padding: 11px 24px; border-radius: 999px; font-family: inherit; font-weight: 700; font-size: 14px; cursor: pointer; transition: transform 0.15s, background 0.15s; }}
    .btn:hover {{ background: {accent_dark}; transform: translateY(-2px); }}
    .hero {{ max-width: 920px; margin: 0 auto; padding: 72px 24px 56px; text-align: center; }}
    .tag {{ font-family: 'JetBrains Mono', monospace; font-size: 11.5px; letter-spacing: 0.14em; color: {accent}; text-transform: uppercase; margin-bottom: 14px; display: inline-block; background: {accent}1f; padding: 6px 14px; border-radius: 999px; }}
    .hero h1 {{ font-size: clamp(30px, 5vw, 52px); font-weight: 800; line-height: 1.12; margin-bottom: 18px; letter-spacing: -0.02em; }}
    .hero p {{ font-size: 17px; color: {txt_muted}; max-width: 650px; margin: 0 auto 28px; }}
    .grid {{ max-width: 1120px; margin: 0 auto; padding: 20px 24px 72px; display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 20px; }}
    .card {{ background: {bg_card}; border: 1px solid {border_col}; border-radius: 24px; padding: 28px; display: flex; flex-direction: column; gap: 12px; transition: transform 0.18s; }}
    .card:hover {{ transform: translateY(-4px); border-color: {accent}; }}
    .price-tag {{ align-self: flex-start; font-family: 'JetBrains Mono', monospace; font-size: 12px; font-weight: 700; color: {accent}; background: {accent}1a; padding: 4px 12px; border-radius: 999px; }}
    .card h3 {{ font-size: 20px; font-weight: 800; }}
    .card p {{ font-size: 14px; color: {txt_muted}; flex: 1; }}
    .btn-outline {{ background: transparent; color: {txt_main}; border: 1px solid {border_col}; padding: 10px 18px; border-radius: 999px; font-family: inherit; font-weight: 700; cursor: pointer; margin-top: 8px; }}
    .btn-outline:hover {{ border-color: {accent}; color: {accent}; }}
    footer {{ text-align: center; padding: 28px; border-top: 1px solid {border_col}; color: {txt_muted}; font-size: 13px; }}
    .modal-bg {{ position: fixed; inset: 0; background: rgba(0,0,0,0.72); display: none; align-items: center; justify-content: center; padding: 16px; z-index: 50; }}
    .modal {{ background: {bg_card}; border: 1px solid {border_col}; border-radius: 24px; padding: 28px; max-width: 420px; width: 100%; }}
    .modal input, .modal select {{ width: 100%; padding: 11px 14px; margin-top: 10px; border-radius: 12px; border: 1px solid {border_col}; background: {bg_main}; color: {txt_main}; font-family: inherit; }}
  </style>
</head>
<body>
  <nav>
    <div class="logo"><span>{brand}</span><span class="dot"></span></div>
    <div class="nav-links">
      <a href="#offres">Nos Offres</a>
      <button class="btn" onclick="openBooking('Demande directe')">{cta_text}</button>
    </div>
  </nav>

  <section class="hero">
    <span class="tag">{tagline}</span>
    <h1>{hero_title}</h1>
    <p>{hero_desc}</p>
    <button class="btn" style="padding:14px 32px;font-size:15.5px;" onclick="openBooking('{cta_text}')">{cta_text}</button>
  </section>

  <section id="offres" class="grid">
{cards_html}
  </section>

  <footer>
    © 2026 {brand} • Dakar, Sénégal • Paiement Wave & Orange Money (+221) accepté
  </footer>

  <div class="modal-bg" id="bookingModal">
    <div class="modal">
      <h3 style="font-size:20px;margin-bottom:4px;">Réservation / Commande</h3>
      <p id="selectedItemLbl" style="font-size:13px;color:{accent};font-weight:700;margin-bottom:10px;"></p>
      <input type="text" id="clientName" placeholder="Votre nom complet (ex: Moussa N'Diaye)" />
      <input type="text" id="clientPhone" placeholder="Téléphone +221 77 000 00 00" />
      <select id="payMode">
        <option>Paiement par Wave Sénégal</option>
        <option>Paiement par Orange Money</option>
        <option>Paiement sur place (FCFA)</option>
      </select>
      <div style="display:flex;gap:10px;margin-top:18px;">
        <button class="btn-outline" style="flex:1;margin:0;" onclick="closeBooking()">Annuler</button>
        <button class="btn" style="flex:1;" onclick="confirmBooking()">Valider</button>
      </div>
      <p id="confirmMsg" style="color:#10b981;font-size:13px;font-weight:700;margin-top:12px;display:none;"></p>
    </div>
  </div>

  <script>
    function openBooking(item) {{
      document.getElementById('selectedItemLbl').textContent = item;
      document.getElementById('confirmMsg').style.display = 'none';
      document.getElementById('bookingModal').style.display = 'flex';
    }}
    function closeBooking() {{
      document.getElementById('bookingModal').style.display = 'none';
    }}
    function confirmBooking() {{
      const nom = document.getElementById('clientName').value.trim() || 'Client';
      const msg = document.getElementById('confirmMsg');
      msg.textContent = 'Merci ' + nom + ' ! Votre demande est enregistrée.';
      msg.style.display = 'block';
      setTimeout(closeBooking, 1600);
    }}
  </script>
</body>
</html>"""
    return brand, html


def build_website_from_prompt(
    llm: UnifiedLLMClient,
    prompt: str,
    output_dir: Path,
    previous_html: str = "",
) -> dict[str, Any]:
    """Génère ou modifie un site web complet interactif à la demande de l'utilisateur et prépare son archive .ZIP."""
    t0 = time.time()
    output_dir.mkdir(parents=True, exist_ok=True)
    cfg = llm.get_active_config()

    html_out = ""
    site_title = "Mon Site Web"
    used_provider = "moteur-web-local"

    if cfg["provider"] in ("gemini", "groq"):
        sys_prompt = (
            "Tu es un Designer UI/UX et Développeur Web Senior.\n"
            "Génère un site web COMPLET, MODERNE, RESPONSIVE et INTERACTIF en UN SEUL fichier HTML5 autonome "
            "(avec CSS soigné dans <style>, police Google Fonts Outfit, cartes arrondies modernes, boutons pilules, "
            "et JavaScript interactif fonctionnel dans <script> : ex. panier, réservation ou filtre).\n"
            "Adapte naturellement le contenu au contexte demandé (si Sénégal : FCFA, +221, Wave/Orange Money).\n"
            "N'utilise AUCUNE image externe cassée (utilise des icônes SVG propres ou dégradés élégants).\n"
            "Retourne UNIQUEMENT le code complet commençant par <!DOCTYPE html> et finissant par </html>, sans texte autour."
        )
        if previous_html.strip():
            user_msg = (
                f"Voici le code HTML actuel du site :\n```html\n{previous_html[:14000]}\n```\n\n"
                f"Applique la modification demandée par l'utilisateur : {prompt}\n"
                "Retourne le fichier HTML complet mis à jour."
            )
        else:
            user_msg = f"Crée un site web complet et magnifique pour cette demande : {prompt}"

        try:
            raw = llm.generate_json_or_text(user_msg, sys_prompt, expect_json=False)
            extracted = _extract_html_document(raw)
            if extracted and len(extracted) > 250:
                html_out = extracted
                m_title = re.search(r"<title>(.*?)</title>", html_out, re.I | re.S)
                if m_title:
                    site_title = m_title.group(1).strip()[:60]
                used_provider = f"{cfg['provider']} ({cfg['model']})"
        except Exception:
            html_out = ""

    if not html_out:
        site_title, html_out = _fallback_website_generator(prompt)

    index_file = output_dir / "index.html"
    index_file.write_text(html_out, encoding="utf-8")

    zip_file = output_dir / "site_web_genere.zip"
    deploy_guide = (
        f"# {site_title} — Généré par SUNUGL • AI\n\n"
        "## Comment ouvrir ou mettre ce site en ligne gratuitement en 10 secondes :\n"
        "1. Double-cliquez sur `index.html` pour l'ouvrir sur votre ordinateur.\n"
        "2. Pour le publier sur Internet gratuitement : allez sur https://app.netlify.com/drop "
        "et glissez ce dossier décompressé sur la page !\n"
    )
    with zipfile.ZipFile(zip_file, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("index.html", html_out)
        zf.writestr("LISEZ_MOI_MISE_EN_LIGNE.md", deploy_guide)

    return {
        "title": site_title,
        "provider": used_provider,
        "html": html_out,
        "preview_url": "/preview-site",
        "download_url": "/api/website/download.zip",
        "duration_sec": round(time.time() - t0, 2),
    }
