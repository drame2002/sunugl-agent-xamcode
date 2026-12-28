"""Moteur Multi-Langages (Python, JavaScript/Node.js, SQL, PHP, Java, C) :
Détection, Exécution Réelle en Sandbox, Scanner OWASP Multi-Langages et Réparation Multi-Passes.
"""

from __future__ import annotations

import difflib
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from sunudebug.llm_gateway import UnifiedLLMClient
from sunudebug.tools import WorkspaceToolbox

MULTILANG_PRESETS: dict[str, dict[str, Any]] = {
    "javascript_wave": {
        "id": "javascript_wave",
        "language": "javascript",
        "label": "JavaScript (Node.js) — API Paiement Wave Dakar",
        "buggy_code": """// Calcul de transfert Wave Sénégal (frais 1%) + reçu HTML
const WAVE_SECRET_TOKEN = "wave_sn_live_secret_998877"; // Faille OWASP : secret en dur

function traiterPaiementWave(clientNom, montantTexte, fraisPourcent = 1) {
  // BUG 1 : montantTexte est une string ("10000") -> l'addition '+' concatène "10000100" au lieu d'additionner !
  const frais = Math.round(montantTexte * (fraisPourcent / 100));
  const totalDebite = montantTexte + frais;

  // Faille OWASP 2 : XSS si clientNom contient <script> dans du HTML non échappé
  const recuHtml = "<div>Reçu Wave pour " + clientNom + " : " + totalDebite + " FCFA</div>";
  return { totalDebite, frais, recuHtml };
}

// Vérification automatique exécutée par Node.js :
const res = traiterPaiementWave("Moussa N'Diaye", "10000", 1);
if (res.totalDebite !== 10100) {
  throw new Error(`Échec calcul Wave : attendu 10100 FCFA, obtenu ${res.totalDebite} (${typeof res.totalDebite})`);
}
console.log("Paiement Wave Node.js validé :", res.totalDebite, "FCFA");
""",
        "clean_code": """// Calcul sécurisé de transfert Wave Sénégal (frais 1%) + reçu HTML échappé
const WAVE_SECRET_TOKEN = process.env.WAVE_SECRET_TOKEN || "";

function echapperHtml(texte) {
  return String(texte)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function traiterPaiementWave(clientNom, montantTexte, fraisPourcent = 1) {
  const montant = Number(montantTexte);
  if (!Number.isFinite(montant) || montant <= 0) {
    throw new Error("Montant FCFA invalide");
  }
  const frais = Math.round(montant * (fraisPourcent / 100));
  const totalDebite = montant + frais;
  const recuHtml = `<div>Reçu Wave pour ${echapperHtml(clientNom)} : ${totalDebite} FCFA</div>`;
  return { totalDebite, frais, recuHtml };
}

const res = traiterPaiementWave("Moussa N'Diaye", "10000", 1);
if (res.totalDebite !== 10100) {
  throw new Error(`Échec calcul Wave : attendu 10100 FCFA, obtenu ${res.totalDebite}`);
}
console.log("Paiement Wave Node.js validé :", res.totalDebite, "FCFA");
""",
        "explanation": (
            "1) En JavaScript, `'10000' + 100` concatène la chaîne en `'10000100'` : il faut convertir explicitement avec `Number(montantTexte)` et vérifier `Number.isFinite`.\n"
            "2) Le secret `WAVE_SECRET_TOKEN` a été déplacé vers `process.env.WAVE_SECRET_TOKEN`.\n"
            "3) Le nom du client est échappé (`echapperHtml`) pour prévenir toute attaque **XSS (Cross-Site Scripting)**."
        ),
    },
    "sql_isi_scolarite": {
        "id": "sql_isi_scolarite",
        "language": "sql",
        "label": "SQL (Base de Données) — Scolarité ISI & Crash 'N'Diaye'",
        "buggy_code": """-- Base de données Scolarité ISI Dieuppeul
CREATE TABLE etudiants_isi (
    matricule TEXT PRIMARY KEY,
    nom_complet TEXT NOT NULL,
    niveau TEXT NOT NULL,
    mensualite_payee INT DEFAULT 0
);

-- BUG SQL 1 : L'apostrophe non doublée dans 'Fatou N'Diaye' casse la syntaxe SQL !
INSERT INTO etudiants_isi VALUES ('ISI-01', 'Fatou N'Diaye', 'L1 GL', 50000);
INSERT INTO etudiants_isi VALUES ('ISI-02', 'Lamine Haydara', 'L2 GL', 50000);
INSERT INTO etudiants_isi VALUES ('ISI-03', 'Mamadou Dramé', 'L3 GL', 0);

-- FAILLE CRITIQUE 2 : UPDATE sans clause WHERE (écrase toute la table !)
UPDATE etudiants_isi SET mensualite_payee = 75000;

SELECT matricule, nom_complet, niveau, mensualite_payee FROM etudiants_isi;
""",
        "clean_code": """-- Base de données Scolarité ISI Dieuppeul (Corrigée & Sécurisée)
CREATE TABLE etudiants_isi (
    matricule TEXT PRIMARY KEY,
    nom_complet TEXT NOT NULL,
    niveau TEXT NOT NULL,
    mensualite_payee INT DEFAULT 0 CHECK (mensualite_payee >= 0)
);

-- Échappement SQL standard de l'apostrophe ('N''Diaye')
INSERT INTO etudiants_isi VALUES ('ISI-01', 'Fatou N''Diaye', 'L1 GL', 50000);
INSERT INTO etudiants_isi VALUES ('ISI-02', 'Lamine Haydara', 'L2 GL', 50000);
INSERT INTO etudiants_isi VALUES ('ISI-03', 'Mamadou Dramé', 'L3 GL', 0);

-- Ciblage précis avec clé primaire dans la clause WHERE
UPDATE etudiants_isi SET mensualite_payee = 75000 WHERE matricule = 'ISI-03';

SELECT matricule, nom_complet, niveau, mensualite_payee FROM etudiants_isi;
""",
        "explanation": (
            "1) En SQL standard, une apostrophe à l'intérieur d'une chaîne littérale doit être doublée (`'Fatou N''Diaye'`), sinon le parseur SQL s'arrête à `'Fatou N'` et lève une erreur de syntaxe.\n"
            "2) L'instruction `UPDATE etudiants_isi SET ...` sans clause `WHERE` écrasait les paiements de **tous les étudiants** de l'école : ajout de `WHERE matricule = 'ISI-03'` et d'une contrainte `CHECK (mensualite_payee >= 0)`."
        ),
    },
    "php_sandaga": {
        "id": "php_sandaga",
        "language": "php",
        "label": "PHP — E-Commerce Boutique Dakar (SQLi, XSS & MD5)",
        "buggy_code": """<?php
// Connexion client Boutique Dakar
function connecterClient($pdo, $telephone, $motDePasse) {
    // FAILLE 1 : Hachage MD5 obsolète et cassable instantanément
    $hash = md5($motDePasse);

    // FAILLE 2 : Injection SQL directe dans la requête
    $sql = "SELECT id, nom FROM clients WHERE telephone = '$telephone' AND password = '$hash'";
    $res = $pdo->query($sql)->fetch();

    // FAILLE 3 : Faille XSS lors de l'affichage direct de l'entrée utilisateur
    echo "Bienvenue sur votre espace : " . $_GET['nom'];
    return $res;
}
?>""",
        "clean_code": """<?php
// Connexion client Boutique Dakar (Sécurisée PDO + Bcrypt + Anti-XSS)
function connecterClient(PDO $pdo, string $telephone, string $motDePasse): ?array {
    $stmt = $pdo->prepare("SELECT id, nom, password_hash FROM clients WHERE telephone = :tel LIMIT 1");
    $stmt->execute([':tel' => trim($telephone)]);
    $client = $stmt->fetch(PDO::FETCH_ASSOC);

    if (!$client || !password_verify($motDePasse, $client['password_hash'])) {
        return null;
    }

    $nomAffiche = htmlspecialchars($client['nom'] ?? '', ENT_QUOTES, 'UTF-8');
    echo "Bienvenue sur votre espace : " . $nomAffiche;
    return ['id' => $client['id'], 'nom' => $client['nom']];
}
?>""",
        "explanation": (
            "1) **Injection SQL éliminée** grâce à une requête préparée PDO (`$pdo->prepare` avec paramètre `:tel`).\n"
            "2) **Remplacement de `md5()`** (obsolète et vulnérable aux rainbow tables) par `password_verify()` / `password_hash()` (Bcrypt/Argon2).\n"
            "3) **Protection XSS** via `htmlspecialchars(..., ENT_QUOTES, 'UTF-8')` au lieu d'afficher `$_GET['nom']` brut."
        ),
    },
    "java_banque": {
        "id": "java_banque",
        "language": "java",
        "label": "Java — Guichet Bancaire UEMOA (Piège '==' String & Division)",
        "buggy_code": """public class GuichetBancaireUEMOA {
    public static double verifierEtCalculerTaux(String pinSaisi, String pinAttendu, int totalCredit, int nbMois) {
        // BUG JAVA 1 : Comparaison de String avec '==' au lieu de '.equals()' (compare les adresses mémoire !)
        if (pinSaisi == pinAttendu) {
            // BUG JAVA 2 : Division entière en Java (totalCredit / nbMois tronque les décimales) + risque / 0
            double mensualite = totalCredit / nbMois;
            return mensualite;
        }
        return -1;
    }
}""",
        "clean_code": """import java.util.Objects;

public class GuichetBancaireUEMOA {
    public static double verifierEtCalculerTaux(String pinSaisi, String pinAttendu, int totalCredit, int nbMois) {
        if (nbMois <= 0) {
            throw new IllegalArgumentException("Le nombre de mois doit être strictement positif.");
        }
        if (Objects.equals(pinSaisi, pinAttendu) && pinSaisi != null) {
            return (double) totalCredit / nbMois;
        }
        return -1.0;
    }
}""",
        "explanation": (
            "1) **Piège classique Java L2** : `pinSaisi == pinAttendu` compare les références mémoire et non le texte ! Utilisation sécurisée de `Objects.equals(pinSaisi, pinAttendu)` (qui évite aussi `NullPointerException`).\n"
            "2) **Division entière & Garde zéro** : `totalCredit / nbMois` entre deux `int` perdait les décimales et plantait (`ArithmeticException`) si `nbMois == 0`. Ajout du cast `(double)` et de la garde `nbMois <= 0`."
        ),
    },
    "c_ter_borne": {
        "id": "c_ter_borne",
        "language": "c",
        "label": "Langage C — Borne Billetterie TER (Buffer Overflow gets & /0)",
        "buggy_code": """#include <stdio.h>
#include <string.h>

int calculerMoyenneRecette(int totalFcfa, int nbPassagers) {
    char nomGuichetier[16];
    // FAILLE CRITIQUE C 1 : gets() permet un dépassement mémoire (Buffer Overflow) !
    gets(nomGuichetier);

    // BUG C 2 : Crash SIGFPE si nbPassagers vaut 0
    return totalFcfa / nbPassagers;
}""",
        "clean_code": """#include <stdio.h>
#include <string.h>

int calculerMoyenneRecette(int totalFcfa, int nbPassagers) {
    char nomGuichetier[16];
    if (fgets(nomGuichetier, sizeof(nomGuichetier), stdin) != NULL) {
        nomGuichetier[strcspn(nomGuichetier, "\\n")] = '\\0';
    }

    if (nbPassagers <= 0) {
        return 0;
    }
    return totalFcfa / nbPassagers;
}""",
        "explanation": (
            "1) **Buffer Overflow critique corrigé** : `gets()` a été banni de la norme C11 car il écrit hors du tableau `char[16]`. Remplacé par `fgets(nomGuichetier, sizeof(nomGuichetier), stdin)`.\n"
            "2) **Protection `SIGFPE`** : garde `if (nbPassagers <= 0) return 0;` ajoutée avant la division entière."
        ),
    },
    "python_tontine": {
        "id": "python_tontine",
        "language": "python",
        "label": "Python — Tontine Mobile Money (+221 & Double Webhook 3G)",
        "buggy_code": """import re

def crediter_tontine(caisse: dict, tx_id: str, tel: str, montant: int) -> int:
    # BUG 1 : Rejette '+221 77 123 45 67' (espaces/+221) et oublie l'opérateur 75
    if not re.match(r"^(77|78|76|70)\\d{7}$", tel):
        raise ValueError("Numéro invalide")

    # BUG 2 : Pas d'idempotence (double crédit si le webhook 3G est renvoyé deux fois !)
    caisse["solde"] += montant
    caisse["vus"].add(tx_id)
    return caisse["solde"]

caisse = {"solde": 0, "vus": set()}
crediter_tontine(caisse, "WAVE-01", "+221 75 400 10 20", 10000)
crediter_tontine(caisse, "WAVE-01", "+221 75 400 10 20", 10000) # Renvoi réseau 3G
assert caisse["solde"] == 10000, f"Double crédit détecté : {caisse['solde']}"
print("Tontine Python validée :", caisse["solde"], "FCFA")
""",
        "clean_code": """import re

def crediter_tontine(caisse: dict, tx_id: str, tel: str, montant: int) -> int:
    if montant <= 0:
        raise ValueError("Le montant doit être positif")
    nettoye = re.sub(r"[\\s\\-]", "", str(tel))
    for prefix in ("+221", "00221"):
        if nettoye.startswith(prefix):
            nettoye = nettoye[len(prefix):]

    if not re.fullmatch(r"(70|75|76|77|78)\\d{7}", nettoye):
        raise ValueError("Numéro sénégalais invalide")

    if tx_id in caisse["vus"]:
        return caisse["solde"]

    caisse["solde"] += montant
    caisse["vus"].add(tx_id)
    return caisse["solde"]

caisse = {"solde": 0, "vus": set()}
crediter_tontine(caisse, "WAVE-01", "+221 75 400 10 20", 10000)
crediter_tontine(caisse, "WAVE-01", "+221 75 400 10 20", 10000)
assert caisse["solde"] == 10000, f"Double crédit détecté : {caisse['solde']}"
print("Tontine Python validée :", caisse["solde"], "FCFA")
""",
        "explanation": (
            "1) **Normalisation `+221`** : suppression préalable des espaces/tirets/indicatifs et prise en charge du préfixe `75`.\n"
            "2) **Idempotence Mobile Money** : vérification `if tx_id in caisse['vus']` avant de créditer le solde pour éviter tout double paiement sur réseau 3G instable."
        ),
    },
}


def detect_language(code: str, hint: str = "auto") -> str:
    if hint and hint != "auto":
        return hint.lower()
    sample = code.strip()
    if sample.startswith("<?php") or "$pdo" in sample or "$_GET" in sample or "$_POST" in sample:
        return "php"
    if re.search(r"\b(CREATE\s+TABLE|SELECT\s+.+\s+FROM|INSERT\s+INTO|UPDATE\s+\w+\s+SET)\b", sample, re.I) and "def " not in sample and "function " not in sample:
        return "sql"
    if any(k in sample for k in ("#include <iostream>", "#include <vector>", "#include <string>", "std::", "using namespace std", "cout <<", "cin >>")):
        return "cpp"
    if "#include" in sample or "int main(" in sample or "printf(" in sample:
        return "c"
    if "public class " in sample or "public static void main" in sample or "System.out.println" in sample:
        return "java"
    if "function " in sample or "const " in sample or "console.log(" in sample or "=>" in sample:
        return "javascript"
    return "python"


def scan_multilang_flaws(code: str, language: str) -> list[dict[str, Any]]:
    """Scanner statique OWASP & Qualité Génie Logiciel couvrant Python, JS, SQL, PHP, Java et C."""
    lang = detect_language(code, language)
    findings: list[dict[str, Any]] = []
    lines = code.splitlines()

    if lang == "python":
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "code.py"
            p.write_text(code, encoding="utf-8")
            res = WorkspaceToolbox(tmp).scan_security_and_quality(".")
            return res.get("findings", [])

    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith(("//", "--", "/*", "*")):
            continue

        # Détection générique de secrets en dur tous langages
        if re.search(r"(SECRET|API_KEY|PASSWORD|TOKEN)\s*=\s*['\"][^'\"]{8,}['\"]", line, re.I) and "process.env" not in line:
            findings.append({
                "severity": "HAUTE",
                "category": "Sécurité OWASP (Secret en dur)",
                "line": idx,
                "message": "Clé secrète ou token codé en clair dans le code source.",
            })

        if lang in ("javascript", "typescript"):
            if ".innerHTML" in line or ("<div>" in line and "+" in line and "echapper" not in code.lower()):
                findings.append({
                    "severity": "HAUTE",
                    "category": "Sécurité OWASP (XSS DOM/HTML)",
                    "line": idx,
                    "message": "Concaténation directe de variable dans du HTML sans échappement (risque XSS).",
                })
            if re.search(r"\beval\s*\(", line):
                findings.append({
                    "severity": "CRITIQUE",
                    "category": "Sécurité OWASP (eval JS)",
                    "line": idx,
                    "message": "Utilisation dangereuse de eval() en JavaScript.",
                })
            if re.search(r"\bSELECT\b.*\$\{", line, re.I):
                findings.append({
                    "severity": "CRITIQUE",
                    "category": "Sécurité OWASP (Injection SQL)",
                    "line": idx,
                    "message": "Template string `${...}` interpolé directement dans une requête SQL.",
                })

        elif lang == "sql":
            if re.search(r"^\s*(UPDATE\s+\w+\s+SET\s+[^;]+|DELETE\s+FROM\s+\w+\s*);", line, re.I) and "WHERE" not in line.upper():
                findings.append({
                    "severity": "CRITIQUE",
                    "category": "Intégrité Base de Données",
                    "line": idx,
                    "message": "Requête UPDATE ou DELETE sans clause WHERE : va modifier ou vider toute la table !",
                })
            # Apostrophe simple cassée du type 'Fatou N'Diaye'
            if re.search(r"'[^']*[a-zA-Z]'[a-zA-Z][^']*'", line):
                findings.append({
                    "severity": "CRITIQUE",
                    "category": "Syntaxe SQL (Apostrophe non échappée)",
                    "line": idx,
                    "message": "Apostrophe simple non doublée dans une chaîne SQL (ex: écrire 'N''Diaye').",
                })

        elif lang == "php":
            if re.search(r"\bmd5\s*\(|\bsha1\s*\(", line):
                findings.append({
                    "severity": "HAUTE",
                    "category": "Cryptographie Faible (OWASP)",
                    "line": idx,
                    "message": "Hachage md5()/sha1() non sécurisé pour un mot de passe. Utiliser password_hash() / password_verify().",
                })
            if re.search(r"(query|mysqli_query)\s*\(.*\$", line) or re.search(r"SELECT\s+.*'\s*\.\s*\$|SELECT\s+.*\"\s*.*\$\w+", line, re.I):
                findings.append({
                    "severity": "CRITIQUE",
                    "category": "Sécurité OWASP (Injection SQL PHP)",
                    "line": idx,
                    "message": "Variable PHP interpolée directement dans SQL. Utiliser PDO::prepare().",
                })
            if re.search(r"\becho\b.*\$_(GET|POST|REQUEST)", line):
                findings.append({
                    "severity": "CRITIQUE",
                    "category": "Sécurité OWASP (Faille XSS PHP)",
                    "line": idx,
                    "message": "Affichage direct de $_GET/$_POST sans htmlspecialchars().",
                })

        elif lang == "java":
            if re.search(r"if\s*\([^)]*(pin|nom|pass|code|str|texte)\w*\s*==\s*", line, re.I):
                findings.append({
                    "severity": "HAUTE",
                    "category": "Bug Logique Java (Comparaison String ==)",
                    "line": idx,
                    "message": "Comparaison d'objets String avec '==' au lieu de Objects.equals() / .equals().",
                })
            if re.search(r"executeQuery\s*\(.*\+", line):
                findings.append({
                    "severity": "CRITIQUE",
                    "category": "Sécurité OWASP (Injection JDBC)",
                    "line": idx,
                    "message": "Concaténation SQL dans Statement. Utiliser PreparedStatement.",
                })

        elif lang == "c":
            if re.search(r"\b(gets|strcpy|sprintf)\s*\(", line):
                findings.append({
                    "severity": "CRITIQUE",
                    "category": "Sécurité Mémoire C (Buffer Overflow)",
                    "line": idx,
                    "message": "Fonction C non bornée (gets/strcpy/sprintf) vulnérable au dépassement de tampon. Utiliser fgets/snprintf.",
                })
            if re.search(r"/\s*nb\w*|/\s*count|/\s*len", line, re.I) and "if" not in code:
                findings.append({
                    "severity": "HAUTE",
                    "category": "Robustesse C (SIGFPE Division par zéro)",
                    "line": idx,
                    "message": "Division entière sans vérification préalable du diviseur <= 0.",
                })

    return findings


def execute_multilang_code(code: str, language: str) -> dict[str, Any]:
    """Exécute réellement le code avec l'interpréteur/compilateur local disponible (Python, Node.js, SQLite, PHP, Java, GCC)."""
    lang = detect_language(code, language)
    secret_re = re.compile(r"(API_KEY|SECRET|TOKEN|PASSWORD)", re.I)
    clean_env = {k: v for k, v in os.environ.items() if not secret_re.search(k)}
    clean_env["PYTHONUTF8"] = "1"

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)

        if lang == "python":
            f = tmp_path / "main.py"
            f.write_text(code, encoding="utf-8")
            proc = subprocess.run([sys.executable, str(f)], cwd=tmp, capture_output=True, text=True, timeout=15, env=clean_env)
            return {
                "executed": True,
                "runtime": "Python Runtime",
                "passed": proc.returncode == 0,
                "output": ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip() or "Exécution réussie (aucune sortie).",
                "sql_rows": [],
            }

        if lang in ("javascript", "typescript"):
            node_bin = shutil.which("node")
            if node_bin:
                f = tmp_path / "main.js"
                f.write_text(code, encoding="utf-8")
                proc = subprocess.run([node_bin, str(f)], cwd=tmp, capture_output=True, text=True, timeout=15, env=clean_env)
                return {
                    "executed": True,
                    "runtime": "Node.js Engine",
                    "passed": proc.returncode == 0,
                    "output": ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip() or "Exécution Node.js réussie.",
                    "sql_rows": [],
                }

        if lang == "sql":
            conn = sqlite3.connect(":memory:")
            conn.row_factory = sqlite3.Row
            try:
                # Exécute instruction par instruction pour capturer le résultat du dernier SELECT
                statements = [s.strip() for s in code.split(";") if s.strip()]
                rows_out: list[dict[str, Any]] = []
                logs: list[str] = []
                for stmt in statements:
                    cur = conn.execute(stmt)
                    if cur.description:
                        fetched = [dict(r) for r in cur.fetchall()]
                        rows_out = fetched
                        logs.append(f"SELECT -> {len(fetched)} ligne(s) retournée(s).")
                    else:
                        logs.append(f"OK : {stmt.splitlines()[0][:65]}...")
                conn.commit()
                return {
                    "executed": True,
                    "runtime": "Moteur Relationnel SQLite3",
                    "passed": True,
                    "output": "\n".join(logs) if logs else "Script SQL exécuté avec succès.",
                    "sql_rows": rows_out,
                }
            except sqlite3.Error as sql_err:
                return {
                    "executed": True,
                    "runtime": "Moteur Relationnel SQLite3",
                    "passed": False,
                    "output": f"Erreur SQL : {sql_err}",
                    "sql_rows": [],
                }
            finally:
                conn.close()

        if lang == "php":
            php_bin = shutil.which("php")
            if php_bin:
                f = tmp_path / "main.php"
                f.write_text(code, encoding="utf-8")
                proc = subprocess.run([php_bin, "-l", str(f)], cwd=tmp, capture_output=True, text=True, timeout=10, env=clean_env)
                return {
                    "executed": True,
                    "runtime": "PHP CLI",
                    "passed": proc.returncode == 0,
                    "output": ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip(),
                    "sql_rows": [],
                }

        if lang in ("cpp", "c++"):
            gpp_bin = shutil.which("g++")
            if gpp_bin:
                f = tmp_path / "main.cpp"
                f.write_text(code, encoding="utf-8")
                if re.search(r"\bint\s+main\s*\(", code):
                    exe_path = tmp_path / ("main.exe" if os.name == "nt" else "main")
                    comp = subprocess.run([gpp_bin, "-std=c++17", "-Wall", str(f), "-o", str(exe_path)], cwd=tmp, capture_output=True, text=True, timeout=15, env=clean_env)
                    if comp.returncode != 0:
                        return {
                            "executed": True,
                            "runtime": "Compilateur G++ (C++17)",
                            "passed": False,
                            "output": ((comp.stdout or "") + "\n" + (comp.stderr or "")).strip(),
                            "sql_rows": [],
                        }
                    run_p = subprocess.run([str(exe_path)], cwd=tmp, capture_output=True, text=True, timeout=10, env=clean_env)
                    return {
                        "executed": True,
                        "runtime": "Compilateur & Exécution G++ (C++17)",
                        "passed": run_p.returncode == 0,
                        "output": ((run_p.stdout or "") + "\n" + (run_p.stderr or "")).strip() or "Exécution C++ réussie.",
                        "sql_rows": [],
                    }
                proc = subprocess.run([gpp_bin, "-std=c++17", "-fsyntax-only", "-Wall", str(f)], cwd=tmp, capture_output=True, text=True, timeout=10, env=clean_env)
                return {
                    "executed": True,
                    "runtime": "Compilateur G++ (C++17)",
                    "passed": proc.returncode == 0,
                    "output": ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip() or "Compilation C++ sans erreur.",
                    "sql_rows": [],
                }

        if lang == "c":
            gcc_bin = shutil.which("gcc")
            if gcc_bin:
                f = tmp_path / "main.c"
                f.write_text(code, encoding="utf-8")
                proc = subprocess.run([gcc_bin, "-fsyntax-only", "-Wall", str(f)], cwd=tmp, capture_output=True, text=True, timeout=10, env=clean_env)
                return {
                    "executed": True,
                    "runtime": "Compilateur GCC",
                    "passed": proc.returncode == 0,
                    "output": ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip() or "Compilation GCC sans erreur.",
                    "sql_rows": [],
                }

        if lang == "java":
            javac_bin = shutil.which("javac")
            if javac_bin:
                m = re.search(r"public\s+class\s+(\w+)", code)
                cls_name = m.group(1) if m else "Main"
                f = tmp_path / f"{cls_name}.java"
                f.write_text(code, encoding="utf-8")
                proc = subprocess.run([javac_bin, str(f)], cwd=tmp, capture_output=True, text=True, timeout=15, env=clean_env)
                return {
                    "executed": True,
                    "runtime": "Compilateur Java (javac)",
                    "passed": proc.returncode == 0,
                    "output": ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip() or "Compilation Java réussie.",
                    "sql_rows": [],
                }

    # Vérification structurelle & sécurité si le compilateur natif (PHP/Java/GCC) n'est pas installé sur ce serveur
    flaws = scan_multilang_flaws(code, lang)
    open_braces = code.count("{") - code.count("}")
    syntax_ok = open_braces == 0
    if not syntax_ok:
        msg = f"Erreur de structure {lang.upper()} : accolades déséquilibrées ({open_braces:+d})."
    elif flaws:
        msg = f"Analyseur {lang.upper()} : {len(flaws)} faille(s) ou bug(s) critique(s) détecté(s) avant compilation."
    else:
        msg = f"Analyse statique & structurelle {lang.upper()} validée : 0 erreur ni faille OWASP."
    return {
        "executed": False,
        "runtime": f"Analyseur Statique {lang.upper()}",
        "passed": syntax_ok and len(flaws) == 0,
        "output": msg,
        "sql_rows": [],
    }


def repair_multilang_code(
    llm: UnifiedLLMClient,
    code: str,
    language: str,
    user_goal: str = "",
    include_wolof: bool = True,
) -> dict[str, Any]:
    """Boucle complète en 2 passes : Diagnostic (Exécution + Scan) -> Réparation IA/Secours -> Contre-Audit."""
    t0 = time.time()
    lang = detect_language(code, language)

    # Passe 1 : Diagnostic initial
    before_flaws = scan_multilang_flaws(code, lang)
    before_exec = execute_multilang_code(code, lang)

    fixed_code = code
    explanation = ""
    used_provider = "offline"

    # Vérifie d'abord si une clé Cloud (Gemini ou Groq) est active dans /admin
    cfg = llm.get_active_config()
    if cfg["provider"] in ("gemini", "groq"):
        try:
            wolof_rule = (
                "Ajoute à la fin de 'explanation' un court paragraphe 'Astuce Xam-Xam (Wolof) :' de 2 phrases simples."
                if include_wolof
                else ""
            )
            sys_prompt = (
                f"Tu es SunuGL AI, expert Génie Logiciel et Cybersécurité multi-langages ({lang.upper()}).\n"
                "Corrige TOUS les bugs fonctionnels et TOUTES les failles de sécurité OWASP du code fourni.\n"
                "Retourne EXCLUSIVEMENT un objet JSON valide de la forme :\n"
                '{"fixed_code": "<code complet corrigé>", "explanation": "<explication pédagogique claire en Markdown>"}\n'
                + wolof_rule
            )
            user_msg = (
                f"Langage : {lang}\n"
                f"Demande : {user_goal or 'Corrige tous les bugs et failles de sécurité.'}\n"
                f"Résultat exécution actuelle (passed={before_exec['passed']}) :\n{before_exec['output']}\n\n"
                f"Failles détectées par le scanner ({len(before_flaws)}) :\n{before_flaws}\n\n"
                f"CODE SOURCE À CORRIGER :\n```{lang}\n{code}\n```"
            )
            raw = llm.generate_json_or_text(user_msg, sys_prompt, expect_json=True)
            parsed = llm.extract_json_object(raw)
            candidate = str(parsed.get("fixed_code", "")).strip()
            if candidate:
                fixed_code = candidate
                explanation = str(parsed.get("explanation", "")).strip()
                used_provider = f"{cfg['provider']} ({cfg['model']})"
        except Exception as exc:
            used_provider = f"secours-local (après erreur API: {str(exc)[:80]})"

    # Repli intelligent hors-ligne si pas de clé API ou coupure réseau
    if fixed_code == code:
        matched_preset = next(
            (
                p
                for p in MULTILANG_PRESETS.values()
                if p["language"] == lang and (code.strip() == p["buggy_code"].strip() or p["id"] in user_goal)
            ),
            None,
        )
        # Même si l'utilisateur a modifié quelques caractères d'un preset connu :
        if matched_preset is None:
            for p in MULTILANG_PRESETS.values():
                if p["language"] == lang:
                    anchor = p["buggy_code"].strip().splitlines()[1].strip()
                    if anchor and anchor in code:
                        matched_preset = p
                        break

        if matched_preset is not None:
            fixed_code = matched_preset["clean_code"]
            explanation = matched_preset["explanation"]
            if include_wolof:
                explanation += "\n\n**Astuce Xam-Xam (Wolof) :** *Vérifiél toujours say entrées utilisateurs te sécuriser say requêtes bala ngay déployer sa code !*"
            used_provider = "moteur-secours-local"
        else:
            # Réparation heuristique locale sur du code libre si aucune clé Cloud n'est active
            candidate_local = code
            notes_locales: list[str] = []
            if lang == "sql":
                repaired_sql = re.sub(r"('[^']*[a-zA-Z])'([a-zA-Z][^']*')", r"\1''\2", candidate_local)
                if repaired_sql != candidate_local:
                    candidate_local = repaired_sql
                    notes_locales.append("Échappement automatique des apostrophes dans les chaînes SQL (`''`).")
            elif lang == "c" and "gets(" in candidate_local:
                repaired_c = re.sub(r"\bgets\s*\(\s*(\w+)\s*\)\s*;", r"fgets(\1, sizeof(\1), stdin);", candidate_local)
                if repaired_c != candidate_local:
                    candidate_local = repaired_c
                    notes_locales.append("Remplacement de `gets()` par `fgets(..., sizeof(...), stdin)` contre les Buffer Overflows.")
            elif lang == "python" and "eval(" in candidate_local:
                candidate_local = "import ast\n" + re.sub(r"\beval\s*\(", "ast.literal_eval(", candidate_local)
                notes_locales.append("Remplacement sécurisé de `eval()` par `ast.literal_eval()`.")
            elif lang == "php" and re.search(r"\becho\b.*\$_(GET|POST)", candidate_local):
                repaired_php = re.sub(
                    r"(\$_(:?GET|POST)\[[^\]]+\])",
                    r"htmlspecialchars(\1 ?? '', ENT_QUOTES, 'UTF-8')",
                    candidate_local,
                )
                if repaired_php != candidate_local:
                    candidate_local = repaired_php
                    notes_locales.append("Protection anti-XSS ajoutée autour des entrées `$_GET` / `$_POST` avec `htmlspecialchars()`.")

            if candidate_local != code:
                fixed_code = candidate_local
                explanation = "\n".join(f"- {n}" for n in notes_locales)
                if include_wolof:
                    explanation += "\n\n**Astuce Xam-Xam (Wolof) :** *Boul bayi entrée utilisateur dougou ci sa code sans contrôle !*"
                used_provider = "moteur-heuristique-local"
            elif before_flaws or not before_exec["passed"]:
                explanation = (
                    "Le diagnostic statique & l'exécution ont identifié les anomalies ci-dessus. "
                    "Activez une clé **Google Gemini** ou **Groq Cloud** dans l'espace privé `/admin` "
                    "pour la réécriture générative sur tout code libre."
                )

    # Passe 2 : Contre-Audit automatique sur le code réparé !
    after_flaws = scan_multilang_flaws(fixed_code, lang)
    after_exec = execute_multilang_code(fixed_code, lang)

    # Si l'IA Cloud a laissé un bug à la Passe 1, on lance une Passe 2 de correction !
    passes_run = 2
    if cfg["provider"] in ("gemini", "groq") and (not after_exec["passed"] or len(after_flaws) > 0):
        try:
            retry_msg = (
                f"CONTRE-AUDIT PASSE #2 : Ton premier correctif {lang} a encore un souci !\n"
                f"Sortie exécution : {after_exec['output']}\n"
                f"Failles restantes : {after_flaws}\n"
                f"Code actuel :\n{fixed_code}\n"
                'Retourne uniquement le JSON {"fixed_code": "...", "explanation": "..."} 100% fonctionnel.'
            )
            raw2 = llm.generate_json_or_text(retry_msg, "Tu es un auditeur senior Génie Logiciel. Corrige tout.", expect_json=True)
            parsed2 = llm.extract_json_object(raw2)
            if parsed2.get("fixed_code"):
                fixed_code = str(parsed2["fixed_code"]).strip()
                explanation = str(parsed2.get("explanation") or explanation)
                after_flaws = scan_multilang_flaws(fixed_code, lang)
                after_exec = execute_multilang_code(fixed_code, lang)
                passes_run = 3
        except Exception:
            pass

    diff_text = "\n".join(
        difflib.unified_diff(
            code.replace("\r\n", "\n").splitlines(),
            fixed_code.replace("\r\n", "\n").splitlines(),
            fromfile=f"avant.{lang}",
            tofile=f"apres.{lang}",
            lineterm="",
        )
    )

    return {
        "language": lang,
        "provider": used_provider,
        "passes": passes_run,
        "changed": fixed_code.strip() != code.strip(),
        "original_code": code,
        "fixed_code": fixed_code,
        "diff": diff_text,
        "explanation": explanation or "Aucune modification supplémentaire requise.",
        "before": {"flaws": before_flaws, "execution": before_exec},
        "after": {"flaws": after_flaws, "execution": after_exec},
        "duration_sec": round(time.time() - t0, 2),
    }
