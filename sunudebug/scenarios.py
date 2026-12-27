"""Scénarios de démonstration buggés ('Made in Sénégal') pour la démo live devant le jury."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

SCENARIOS: dict[str, dict[str, Any]] = {
    "tontine_mobile_money": {
        "id": "tontine_mobile_money",
        "title": "1. Fintech Sénégal — Tontine & Mobile Money (+221 / FCFA)",
        "badge": "Fintech & Résilience 3G/4G",
        "description": (
            "Module de cotisation par Wave / Orange Money : rejet des numéros +221 avec espaces "
            "et préfixe 75, double débit lors d'un renvoi webhook (idempotence manquante), "
            "erreur sur les frais de 1% et crash ZeroDivisionError."
        ),
        "default_prompt": (
            "Analyse ce projet de Tontine Mobile Money, lance les tests unitaires pour voir "
            "les pannes, corrige tous les bugs dans tontine.py, vérifie que tous les tests "
            "passent au vert et explique-moi les erreurs de Génie Logiciel corrigées."
        ),
        "files": {
            "tontine.py": '''"""Gestionnaire de Tontine Digitale & Cotisations Mobile Money (Sénégal)."""

import re


def normaliser_numero_sn(telephone: str) -> str:
    """Valide et normalise un numéro mobile sénégalais au format '+221XXXXXXXXX'.

    Préfixes mobiles valides au Sénégal : 70, 75, 76, 77, 78 (suivis de 7 chiffres).
    Doit accepter les formats locaux ('77 123 45 67') et internationaux
    ('+221 77 123 45 67', '00221781234567', '221-75-400-10-20').
    """
    # BUG 1 : Validation appliquée avant nettoyage de +221 / espaces / tirets, et oubli du préfixe 75
    if not re.match(r"^(77|78|76|70)\\d{7}$", telephone):
        raise ValueError(f"Numéro sénégalais invalide : {telephone}")
    return "+221" + telephone


def crediter_cotisation(
    caisse: dict,
    transaction_id: str,
    telephone: str,
    montant_fcfa: int,
    frais_pourcent: float = 1.0,
) -> dict:
    """Crédite une cotisation Mobile Money dans la caisse de la tontine.

    Règles métier :
    - Idempotence : sur réseau mobile instable, un webhook peut arriver 2 fois avec le même
      `transaction_id`. Si déjà traité, ne PAS recréditer et retourner `{"status": "deja_traite", "solde": caisse["solde"]}`.
    - Frais opérateur : `frais_pourcent` est exprimé en pourcentage (ex: 1.0 pour 1%).
      Montant net crédité = montant_fcfa - round(montant_fcfa * (frais_pourcent / 100)).
    """
    if montant_fcfa <= 0:
        raise ValueError("Le montant en FCFA doit être strictement positif.")

    numero = normaliser_numero_sn(telephone)

    # BUG 2 : Oubli de vérifier si transaction_id est déjà dans caisse["transactions_traitees"] !
    # BUG 3 : Multiplication directe par frais_pourcent (1.0 = 100%) au lieu de frais_pourcent / 100
    frais = round(montant_fcfa * frais_pourcent)
    montant_net = montant_fcfa - frais

    caisse["solde"] += montant_net
    caisse["transactions_traitees"].add(transaction_id)
    caisse["historique"].append(
        {
            "transaction_id": transaction_id,
            "telephone": numero,
            "montant_net": montant_net,
        }
    )
    return {"status": "credite", "montant_net": montant_net, "solde": caisse["solde"]}


def part_par_membre(solde_total: int, membres_actifs: list[str]) -> int:
    """Calcule la part entière en FCFA par membre actif (0 FCFA si aucun membre actif)."""
    # BUG 4 : Crash ZeroDivisionError si la liste membres_actifs est vide
    return solde_total // len(membres_actifs)
''',
            "test_tontine.py": '''"""Tests unitaires officiels du module Tontine Mobile Money."""

import unittest

from tontine import crediter_cotisation, normaliser_numero_sn, part_par_membre


class TestTontineMobileMoney(unittest.TestCase):
    def setUp(self) -> None:
        self.caisse = {
            "solde": 0,
            "transactions_traitees": set(),
            "historique": [],
        }

    def test_normalisation_formats_senegal(self) -> None:
        self.assertEqual(normaliser_numero_sn("77 123 45 67"), "+221771234567")
        self.assertEqual(normaliser_numero_sn("+221 78 987 65 43"), "+221789876543")
        self.assertEqual(normaliser_numero_sn("00221-75-400-10-20"), "+221754001020")

    def test_rejet_numero_invalide(self) -> None:
        with self.assertRaises(ValueError):
            normaliser_numero_sn("33 821 00 00")  # Fixe, pas mobile 70/75/76/77/78

    def test_calcul_frais_mobile_money_1_pourcent(self) -> None:
        res = crediter_cotisation(
            self.caisse,
            transaction_id="WAVE-SN-001",
            telephone="+221 77 500 11 22",
            montant_fcfa=10_000,
            frais_pourcent=1.0,
        )
        self.assertEqual(res["status"], "credite")
        self.assertEqual(res["montant_net"], 9_900)
        self.assertEqual(self.caisse["solde"], 9_900)

    def test_idempotence_double_webhook_reseau_3g(self) -> None:
        crediter_cotisation(
            self.caisse, "OM-SN-999", "76 111 22 33", 20_000, frais_pourcent=1.0
        )
        # Même transaction renvoyée une 2e fois après micro-coupure réseau
        doublon = crediter_cotisation(
            self.caisse, "OM-SN-999", "76 111 22 33", 20_000, frais_pourcent=1.0
        )
        self.assertEqual(doublon["status"], "deja_traite")
        self.assertEqual(self.caisse["solde"], 19_800)
        self.assertEqual(len(self.caisse["historique"]), 1)

    def test_part_par_membre_liste_vide(self) -> None:
        self.assertEqual(part_par_membre(50_000, []), 0)
        self.assertEqual(part_par_membre(50_000, ["Fatou", "Moussa"]), 25_000)


if __name__ == "__main__":
    unittest.main()
''',
        },
    },
    "portail_notes_lmd": {
        "id": "portail_notes_lmd",
        "title": "2. Université LMD — Crash SQL sur 'N'Diaye' & Moyenne Pondérée",
        "badge": "Sécurité OWASP & Logique LMD",
        "description": (
            "Portail académique universitaire : une requête SQL concaténée plante sur les "
            "noms sénégalais avec apostrophe (N'Diaye, M'Baye) et ouvre une faille d'injection SQL, "
            "plus une erreur de pondération des crédits LMD."
        ),
        "default_prompt": (
            "Débugge ce portail de notes universitaires LMD : lance les tests, identifie "
            "pourquoi la recherche plante sur le nom N'Diaye ainsi que la faille de sécurité "
            "et le bug de moyenne LMD, applique les correctifs et explique les bonnes pratiques."
        ),
        "files": {
            "notes_lmd.py": '''"""Gestion des étudiants et calcul des moyennes semestrielles LMD."""

import sqlite3


def initialiser_base_demo() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE etudiants (matricule TEXT PRIMARY KEY, prenom TEXT, nom TEXT, filiere TEXT)"
    )
    etudiants = [
        ("ETU-2026-01", "Mamadou", "N'Diaye", "Génie Logiciel"),
        ("ETU-2026-02", "Awa", "Diop", "Génie Logiciel"),
        ("ETU-2026-03", "Cheikh", "M'Baye", "Réseaux & Télécoms"),
    ]
    conn.executemany("INSERT INTO etudiants VALUES (?, ?, ?, ?)", etudiants)
    conn.commit()
    return conn


def rechercher_etudiant_par_nom(conn: sqlite3.Connection, nom_famille: str) -> list[dict]:
    """Recherche les étudiants portant exactement ce nom de famille (insensible à la casse)."""
    # BUG 1 (Sécurité & Crash local) : Concaténation f-string SQL !
    # Plante avec OperationalError sur les noms sénégalais comme "N'Diaye" et vulnérable à l'Injection SQL !
    sql = f"SELECT matricule, prenom, nom, filiere FROM etudiants WHERE LOWER(nom) = LOWER('{nom_famille}')"
    cur = conn.execute(sql)
    return [
        {"matricule": r[0], "prenom": r[1], "nom": r[2], "filiere": r[3]}
        for r in cur.fetchall()
    ]


def calculer_moyenne_semestre(ues: list[dict]) -> float:
    """Calcule la moyenne semestrielle LMD pondérée par les crédits de chaque UE.

    Chaque élément de `ues` est de la forme : `{"code": "GL301", "note": 15.0, "credits": 6}`.
    Lève ValueError si la liste est vide ou si la somme des crédits est <= 0.
    Retourne la moyenne arrondie à 2 décimales.
    """
    if not ues:
        raise ValueError("Aucune UE fournie pour le calcul du semestre.")

    # BUG 2 : Moyenne arithmétique simple qui ignore totalement le poids des crédits LMD !
    moyenne = sum(ue["note"] for ue in ues) / len(ues)
    return round(moyenne, 2)
''',
            "test_notes_lmd.py": '''"""Tests unitaires et tests de sécurité OWASP pour le portail LMD."""

import unittest

from notes_lmd import (
    calculer_moyenne_semestre,
    initialiser_base_demo,
    rechercher_etudiant_par_nom,
)


class TestPortailNotesLMD(unittest.TestCase):
    def setUp(self) -> None:
        self.conn = initialiser_base_demo()

    def tearDown(self) -> None:
        self.conn.close()

    def test_recherche_patronyme_avec_apostrophe_ndiaye(self) -> None:
        res = rechercher_etudiant_par_nom(self.conn, "N'Diaye")
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0]["prenom"], "Mamadou")

    def test_protection_contre_injection_sql(self) -> None:
        payload_pirate = "' OR '1'='1"
        res = rechercher_etudiant_par_nom(self.conn, payload_pirate)
        self.assertEqual(res, [], "Une tentative d'injection SQL ne doit retourner aucun étudiant !")

    def test_moyenne_ponderee_credits_lmd(self) -> None:
        ues = [
            {"code": "GL301_Algo", "note": 16.0, "credits": 6},
            {"code": "GL302_Anglais", "note": 10.0, "credits": 2},
        ]
        # Moyenne pondérée attendue : (16*6 + 10*2) / 8 = 116 / 8 = 14.5 (et non 13.0 !)
        self.assertEqual(calculer_moyenne_semestre(ues), 14.5)

    def test_erreur_credits_invalides(self) -> None:
        with self.assertRaises(ValueError):
            calculer_moyenne_semestre([{"code": "X", "note": 12.0, "credits": 0}])


if __name__ == "__main__":
    unittest.main()
''',
        },
    },
    "ter_billetterie": {
        "id": "ter_billetterie",
        "title": "3. Transport Dakar–AIBD — Tarification TER & Fuite Mémoire Python",
        "badge": "Algorithmique & Pièges Python",
        "description": (
            "Billetterie du Train Express Régional (Dakar - Diamniadio - AIBD) : erreur de signe "
            "sur les trajets retour AIBD -> Dakar et bug classique de liste mutable par défaut "
            "qui mélange les bagages entre passagers."
        ),
        "default_prompt": (
            "Analyse le module billetterie.py du TER Dakar-AIBD, exécute les tests unitaires, "
            "corrige les bugs de tarification retour et de fuite de bagages entre réservations, "
            "puis explique ces pièges classiques en Génie Logiciel."
        ),
        "files": {
            "billetterie.py": '''"""Billetterie par zones du Train Express Régional (Dakar - Diamniadio - AIBD)."""


def calculer_tarif_ter(
    zone_depart: int, zone_arrivee: int, tarif_etudiant: bool = False
) -> int:
    """Calcule le prix d'un billet TER en FCFA selon les zones traversées (1, 2 ou 3).

    Grille tarifaire :
    - Même zone (0 frontière traversée) : 500 FCFA
    - 1 frontière traversée (ex: Zone 1 <-> Zone 2, ou Zone 2 <-> Zone 3) : 1 000 FCFA
    - 2 frontières traversées (Zone 1 Dakar <-> Zone 3 AIBD) : 1 500 FCFA
    - Réduction étudiant : -20% (arrondi à l'entier FCFA).
    """
    if zone_depart not in (1, 2, 3) or zone_arrivee not in (1, 2, 3):
        raise ValueError("Les zones TER doivent être comprises entre 1 et 3.")

    # BUG 1 : Oubli de la valeur absolue abs() pour les trajets retour (ex: Zone 3 AIBD -> Zone 1 Dakar)
    frontieres = zone_arrivee - zone_depart
    if frontieres == 0:
        prix = 500
    elif frontieres == 1:
        prix = 1000
    elif frontieres == 2:
        prix = 1500
    else:
        prix = 0

    if tarif_etudiant:
        prix = int(round(prix * 0.8))
    return prix


def enregistrer_billet(
    passager: str,
    zone_depart: int,
    zone_arrivee: int,
    bagages: list[str] = [],  # BUG 2 : Argument par défaut mutable partagé entre tous les appels !
) -> dict:
    """Crée un billet TER avec un sac cabine offert par défaut."""
    bagages.append("Sac cabine standard")
    prix = calculer_tarif_ter(zone_depart, zone_arrivee)
    return {
        "passager": passager,
        "trajet": f"Zone {zone_depart} -> Zone {zone_arrivee}",
        "prix_fcfa": prix,
        "bagages": bagages,
    }
''',
            "test_billetterie.py": '''"""Tests unitaires de la billetterie TER Dakar - Diamniadio - AIBD."""

import unittest

from billetterie import calculer_tarif_ter, enregistrer_billet


class TestBilletterieTER(unittest.TestCase):
    def test_aller_et_retour_dakar_aibd(self) -> None:
        self.assertEqual(calculer_tarif_ter(1, 3), 1500)
        self.assertEqual(calculer_tarif_ter(3, 1), 1500)
        self.assertEqual(calculer_tarif_ter(3, 2), 1000)

    def test_reduction_carte_etudiant(self) -> None:
        self.assertEqual(calculer_tarif_ter(1, 2, tarif_etudiant=True), 800)

    def test_isolation_bagages_entre_passagers(self) -> None:
        b1 = enregistrer_billet("Ousmane", 1, 2)
        b2 = enregistrer_billet("Mariama", 2, 1)
        self.assertEqual(b1["bagages"], ["Sac cabine standard"])
        self.assertEqual(
            b2["bagages"],
            ["Sac cabine standard"],
            "Les bagages du passager précédent ne doivent pas fuiter vers le suivant !",
        )


if __name__ == "__main__":
    unittest.main()
''',
        },
    },
}


def prepare_scenario_workspace(base_dir: str | Path, scenario_id: str) -> Path:
    """Réinitialise (ou crée) le dossier de travail actif avec les fichiers buggés du scénario."""
    if scenario_id not in SCENARIOS:
        raise KeyError(f"Scénario inconnu : {scenario_id}")

    workspace_path = (Path(base_dir) / "workspaces" / scenario_id).resolve()
    if workspace_path.exists():
        shutil.rmtree(workspace_path)
    workspace_path.mkdir(parents=True, exist_ok=True)

    scenario = SCENARIOS[scenario_id]
    for filename, content in scenario["files"].items():
        file_target = workspace_path / filename
        file_target.parent.mkdir(parents=True, exist_ok=True)
        file_target.write_text(content, encoding="utf-8")

    return workspace_path


def ensure_all_scenarios_initialized(base_dir: str | Path) -> dict[str, Path]:
    """Crée les dossiers des 3 scénarios s'ils n'existent pas encore."""
    paths: dict[str, Path] = {}
    for scenario_id in SCENARIOS:
        ws = (Path(base_dir) / "workspaces" / scenario_id).resolve()
        if not ws.exists() or not any(ws.iterdir()):
            paths[scenario_id] = prepare_scenario_workspace(base_dir, scenario_id)
        else:
            paths[scenario_id] = ws
    return paths
