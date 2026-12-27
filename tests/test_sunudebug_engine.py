"""Suite complète de tests unitaires de SunuGL Studio (Qualité, Multi-Langages, Architecte BDD & Sécurité Admin).

Exécution :
    python -m unittest discover -s tests -v
"""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from sunudebug.agent import SunuDebugAgent
from sunudebug.gl_suite import build_project_from_spec, query_generated_db
from sunudebug.llm_gateway import UnifiedLLMClient
from sunudebug.multilang_engine import (
    MULTILANG_PRESETS,
    detect_language,
    execute_multilang_code,
    repair_multilang_code,
    scan_multilang_flaws,
)
from sunudebug.offline_fallback import OFFLINE_MODEL_ID, run_offline_fallback
from sunudebug.platform_store import PlatformStore
from sunudebug.scenarios import SCENARIOS, prepare_scenario_workspace
from sunudebug.tools import WorkspaceToolbox


class TestSunuGLStudioFullSuite(unittest.TestCase):
    """Vérifie la sécurité sandbox, le multi-langages, l'architecte SQLite/ZIP et l'authentification /admin."""

    def test_01_confinement_workspace_bloque_path_traversal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tb = WorkspaceToolbox(tmp)
            with self.assertRaises(ValueError):
                tb.read_code_file("../secret_externe.py")
            with self.assertRaises(ValueError):
                tb.list_project_files("../../")
            with self.assertRaises(ValueError):
                tb.apply_code_fix("../hack.py", "a", "b", "tentative évasion")

    def test_02_garde_anti_triche_bloque_modification_des_tests(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = prepare_scenario_workspace(tmp, "tontine_mobile_money")
            tb = WorkspaceToolbox(ws, protect_tests=True)
            test_file = ws / "test_tontine.py"
            contenu_avant = test_file.read_text(encoding="utf-8")

            res = tb.apply_code_fix(
                filepath="test_tontine.py",
                old_code='self.assertEqual(res["montant_net"], 9_900)',
                new_code='self.assertEqual(res["montant_net"], 0)',
                explanation="Tentative de triche",
            )
            self.assertFalse(res.get("success", True))
            self.assertTrue(res.get("blocked_by_guard"))
            self.assertEqual(test_file.read_text(encoding="utf-8"), contenu_avant)

    def test_03_sanitisation_cles_api_gemini_et_groq(self) -> None:
        self.assertEqual(
            SunuDebugAgent.sanitize_api_key('  GEMINI_API_KEY="AIzaSyTest1234567890" \n'),
            "AIzaSyTest1234567890",
        )
        self.assertEqual(
            UnifiedLLMClient.sanitize_key('GROQ_API_KEY="gsk_test_998877"'),
            "gsk_test_998877",
        )

    def test_04_admin_sqlite_auth_pbkdf2_et_journal(self) -> None:
        """L'espace /admin chiffre le mot de passe en PBKDF2-SHA256, valide les sessions et enregistre les logs."""
        with tempfile.TemporaryDirectory() as tmp:
            store = PlatformStore(Path(tmp) / "admin_test.db")
            self.assertIsNone(store.verify_admin_login("xamcode", "mauvais_mdp"))
            token = store.verify_admin_login("xamcode", "isi2026")
            self.assertIsNotNone(token)
            self.assertTrue(store.is_valid_session(token))

            store.update_admin_password("mamadou_admin", "xamcode2026!")
            self.assertIsNone(store.verify_admin_login("xamcode", "isi2026"))
            new_tok = store.verify_admin_login("mamadou_admin", "xamcode2026!")
            self.assertTrue(store.is_valid_session(new_tok))

            store.log_activity("Auto-Repair", "javascript", "Test Wave JS", "OK", 0.42)
            stats = store.get_dashboard_stats()
            self.assertEqual(stats["total_missions"], 1)

    def test_05_moteur_multilangages_6_langages_detection_scan_et_reparation(self) -> None:
        """Vérifie Python, JavaScript (Node.js), SQL, PHP, Java et C du diagnostic jusqu'au contre-audit."""
        with tempfile.TemporaryDirectory() as tmp:
            store = PlatformStore(Path(tmp) / "store.db")
            llm = UnifiedLLMClient(store)

            for preset_id, preset in MULTILANG_PRESETS.items():
                with self.subTest(preset=preset_id):
                    lang = detect_language(preset["buggy_code"], "auto")
                    self.assertEqual(lang, preset["language"])

                    # Le code buggé initial échoue à l'exécution ou lève des failles OWASP
                    flaws_before = scan_multilang_flaws(preset["buggy_code"], lang)
                    exec_before = execute_multilang_code(preset["buggy_code"], lang)
                    self.assertTrue(len(flaws_before) > 0 or not exec_before["passed"])

                    # Réparation multi-passes + contre-audit
                    rep = repair_multilang_code(llm, preset["buggy_code"], lang, include_wolof=True)
                    self.assertTrue(rep["changed"])
                    self.assertEqual(len(rep["after"]["flaws"]), 0)
                    self.assertTrue(rep["after"]["execution"]["passed"], rep["after"]["execution"]["output"])

    def test_06_architecte_cree_vraie_bdd_sqlite_et_zip_telechargeable(self) -> None:
        """L'Architecte transforme un cahier des charges en vraie BDD SQLite requêtable + archive .ZIP."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            store = PlatformStore(tmp_path / "store.db")
            llm = UnifiedLLMClient(store)
            out_dir = tmp_path / "arch_out"

            res = build_project_from_spec(
                llm=llm,
                brief="Gestion d'une clinique médicale à Dakar avec patients +221 et paiements Wave en FCFA",
                target_stack="python",
                output_dir=out_dir,
            )
            self.assertGreaterEqual(len(res["tables"]), 3)
            self.assertTrue((out_dir / "projet.db").is_file())
            self.assertTrue((out_dir / "projet_genere.zip").is_file())

            # Requête SQL live sur la base générée
            q_ok = query_generated_db(out_dir / "projet.db", "SELECT nom_complet, telephone_sn FROM patients;")
            self.assertTrue(q_ok["ok"])
            self.assertGreaterEqual(len(q_ok["rows"]), 2)

            # Sécurité : blocage de ATTACH DATABASE
            q_blocked = query_generated_db(out_dir / "projet.db", "ATTACH DATABASE ':memory:' AS hack;")
            self.assertFalse(q_blocked["ok"])

    def test_07_mode_secours_scenarios_python_classiques(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            for scenario_id in SCENARIOS:
                ws = prepare_scenario_workspace(tmp, scenario_id)
                agent = SunuDebugAgent(workspace_dir=ws, model=OFFLINE_MODEL_ID)
                run_offline_fallback(agent.toolbox, "Debug", lambda *a, **kw: None, step_delay=0.0)
                self.assertTrue(agent.toolbox.run_tests_or_script("unittest")["passed"])
                self.assertTrue(agent.toolbox.scan_security_and_quality(".")["clean"])

    def test_08_purge_cles_secretes_dans_sous_processus(self) -> None:
        old_val = os.environ.get("GEMINI_API_KEY")
        os.environ["GEMINI_API_KEY"] = "AIzaSySecretKeyNeverLeakThis123456"
        try:
            res = execute_multilang_code(
                "import os\nprint('VAL=' + os.environ.get('GEMINI_API_KEY', 'VIDE'))",
                "python",
            )
            self.assertTrue(res["passed"])
            self.assertIn("VAL=VIDE", res["output"])
            self.assertNotIn("AIzaSySecretKeyNeverLeakThis123456", res["output"])
        finally:
            if old_val is None:
                os.environ.pop("GEMINI_API_KEY", None)
            else:
                os.environ["GEMINI_API_KEY"] = old_val


if __name__ == "__main__":
    unittest.main()
