"""Moteur de l'agent autonome SunuDebug AI basé sur l'API Gemini Interactions (v1) avec boucle multi-passes de contre-audit."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any, Callable

from google import genai

from sunudebug.offline_fallback import OFFLINE_MODEL_ID, run_offline_fallback
from sunudebug.tools import TOOLS_SCHEMA, WorkspaceToolbox

DEFAULT_MODEL = "gemini-4-hydrogen"
SUPPORTED_MODELS = [
    "gemini-4-hydrogen",
    "gemini-4-argon",
    "gemini-4-neon",
    "gemini-4-carbon",
    "gemini-3.5-flash-lite",
    OFFLINE_MODEL_ID,
]

SYSTEM_INSTRUCTION = """Tu es **SunuDebug AI**, un Agent Auto-Debugger, Auditeur de Sécurité et Tuteur en Génie Logiciel conçu pour accompagner les étudiants en informatique et les développeurs au Sénégal (universités, écoles d'ingénieurs, startups locales).

Ta méthodologie d'ingénieur logiciel est stricte, itérative et autonome :
1. **Inspection & Reproduction** :
   - Liste les fichiers (`list_project_files`), lance le scanner de sécurité (`scan_security_and_quality`) et exécute les tests unitaires (`run_tests_or_script` avec `'unittest'`) pour observer les vraies pannes et vulnérabilités.
   - S'il n'existe pas encore de tests unitaires (ex: Défi Jury), écris d'abord des tests qui échouent et prouvent le bug via `write_test_file`, lance `run_tests_or_script` pour constater l'échec, puis corrige le code.
2. **Analyse de la Cause Racine (Root Cause Analysis)** :
   - Lis attentivement le code source et les tests (`read_code_file`) pour comprendre la logique métier attendue (formats téléphoniques sénégalais `+221`, montants en FCFA, apostrophes dans les noms comme `N'Diaye` ou `M'Baye`, idempotence Mobile Money, etc.).
   - Ne modifie JAMAIS les tests unitaires existants pour tricher : corrige le code applicatif buggé.
3. **Correction Ciblée & Propre** :
   - Applique des correctifs propres, lisibles et sécurisés via `apply_code_fix`.
4. **Contre-Vérification Systématique** :
   - Après chaque correctif, relance `run_tests_or_script` et `scan_security_and_quality` pour vérifier qu'il n'y a ni régression ni autre faille cachée (cas limites, entrées vides/négatives, failles OWASP, pièges mémoire Python).
5. **Rapport Pédagogique Génie Logiciel (en français clair)** :
   Structure toujours ta synthèse finale avec ces 5 sections Markdown :
   - ### 1. Diagnostic & Symptômes observés
   - ### 2. Analyse des causes racines (Pourquoi ça plantait ?)
   - ### 3. Correctifs appliqués & Vérification des tests
   - ### 4. Bilan du Contre-Audit & Recherche d'autres failles
   - ### 5. Leçon de Génie Logiciel à retenir (bonnes pratiques, sécurité, architecture)
"""

EventCallback = Callable[[dict[str, Any]], None]


class SunuDebugAgent:
    """Agent autonome de débogage, d'audit multi-passes et de tutorat en Génie Logiciel."""

    def __init__(
        self,
        workspace_dir: str | Path,
        model: str | None = None,
        api_key: str | None = None,
    ) -> None:
        self.toolbox = WorkspaceToolbox(workspace_dir)
        self.model = model or os.environ.get("SUNUDEBUG_MODEL") or DEFAULT_MODEL
        self._explicit_api_key = api_key
        self.last_interaction_id: str | None = None

    @staticmethod
    def sanitize_api_key(raw_key: str) -> str:
        """Nettoie les erreurs fréquentes de copier-coller (GEMINI_API_KEY=..., guillemets, espaces)."""
        cleaned = (raw_key or "").strip()
        if cleaned.upper().startswith("GEMINI_API_KEY="):
            cleaned = cleaned.split("=", 1)[1].strip()
        cleaned = cleaned.strip('"').strip("'").strip()
        return cleaned

    def set_api_key(self, api_key: str) -> None:
        self._explicit_api_key = self.sanitize_api_key(api_key)
        os.environ["GEMINI_API_KEY"] = self._explicit_api_key

    def reset_conversation(self, workspace_dir: str | Path | None = None) -> None:
        self.last_interaction_id = None
        if workspace_dir is not None:
            self.toolbox.set_workspace(workspace_dir)

    def _get_client(self) -> genai.Client:
        raw_key = self._explicit_api_key or os.environ.get("GEMINI_API_KEY", "")
        key = self.sanitize_api_key(raw_key)
        if not key or key == "votre_cle_api_ici":
            raise RuntimeError(
                "Clé GEMINI_API_KEY manquante. Cliquez sur le badge 'Clé API' en haut à droite pour la configurer."
            )
        return genai.Client(api_key=key)

    def verify_key_and_models(self, test_model: str | None = None) -> dict[str, Any]:
        """Teste réellement la clé API et vérifie la disponibilité des modèles sur le compte Google AI Studio."""
        client = self._get_client()
        target = (test_model or self.model or DEFAULT_MODEL).strip()
        if target == OFFLINE_MODEL_ID:
            target = DEFAULT_MODEL

        available: list[str] = []
        try:
            for m in client.models.list():
                name = getattr(m, "name", "") or ""
                if name.startswith("models/"):
                    name = name[len("models/") :]
                # Exclut les anciens modèles dépréciés et les modèles purement embedding
                if name and not name.startswith(("gemini-1.", "gemini-2.", "embedding-", "text-embedding")):
                    available.append(name)
        except Exception:
            available = []

        t0 = time.time()
        try:
            ping = client.interactions.create(
                model=target,
                input="Réponds uniquement par le mot OK.",
                store=False,
            )
            latency_ms = int((time.time() - t0) * 1000)
            return {
                "ok": True,
                "tested_model": target,
                "latency_ms": latency_ms,
                "reply": (getattr(ping, "output_text", "") or "OK").strip()[:40],
                "available_models": available[:25],
            }
        except Exception as exc:
            return {
                "ok": False,
                "tested_model": target,
                "error": str(exc),
                "available_models": available[:25],
            }

    def _dispatch_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        dispatch_map: dict[str, Callable[..., dict[str, Any]]] = {
            "list_project_files": self.toolbox.list_project_files,
            "read_code_file": self.toolbox.read_code_file,
            "search_in_code": self.toolbox.search_in_code,
            "run_tests_or_script": self.toolbox.run_tests_or_script,
            "apply_code_fix": self.toolbox.apply_code_fix,
            "write_test_file": self.toolbox.write_test_file,
            "scan_security_and_quality": self.toolbox.scan_security_and_quality,
        }
        func = dispatch_map.get(name)
        if func is None:
            return {"error": f"Outil non reconnu : {name}"}
        try:
            return func(**arguments)
        except Exception as exc:
            return {"error": f"Erreur d'exécution dans '{name}' : {exc}"}

    @staticmethod
    def _extract_thought_summaries(interaction: Any) -> list[str]:
        summaries: list[str] = []
        for step in getattr(interaction, "steps", None) or []:
            if getattr(step, "type", None) == "thought":
                raw_summary = getattr(step, "summary", None)
                if isinstance(raw_summary, str) and raw_summary.strip():
                    summaries.append(raw_summary.strip())
                elif isinstance(raw_summary, list):
                    parts = [
                        getattr(part, "text", "")
                        or (part.get("text", "") if isinstance(part, dict) else "")
                        for part in raw_summary
                    ]
                    joined = " ".join(p.strip() for p in parts if p and p.strip())
                    if joined:
                        summaries.append(joined)
        return summaries

    def _drain_tool_calls(
        self,
        client: genai.Client,
        interaction: Any,
        emit: Callable[..., None],
        counters: dict[str, int],
        max_iterations: int,
    ) -> tuple[Any, int]:
        """Exécute la boucle d'outils pour une passe donnée et retourne (interaction_finale, nb_patchs_de_la_passe)."""
        iteration = 0
        patches_before = len(self.toolbox.applied_patches)

        while getattr(interaction, "status", None) == "requires_action":
            iteration += 1
            if iteration > max_iterations:
                emit(
                    "agent_warning",
                    message=f"Limite de {max_iterations} appels atteinte sur cette passe.",
                )
                break

            for thought_text in self._extract_thought_summaries(interaction):
                emit("thinking", summary=thought_text)

            steps = getattr(interaction, "steps", None) or []
            executed_ids = {
                getattr(s, "call_id", None)
                for s in steps
                if getattr(s, "type", None) == "function_result"
            }
            pending_calls = [
                s
                for s in steps
                if getattr(s, "type", None) == "function_call"
                and getattr(s, "id", None) not in executed_ids
            ]

            if not pending_calls:
                break

            tool_results: list[dict[str, Any]] = []
            for call in pending_calls:
                counters["tool_calls"] += 1
                func_name = call.name
                raw_args = call.arguments or {}
                func_args = (
                    dict(raw_args) if not isinstance(raw_args, dict) else raw_args
                )

                emit(
                    "tool_call",
                    step_index=counters["tool_calls"],
                    pass_number=counters["audit_passes"],
                    call_id=call.id,
                    name=func_name,
                    arguments=func_args,
                )

                result_data = self._dispatch_tool(func_name, func_args)

                if func_name == "apply_code_fix" and result_data.get("success"):
                    emit(
                        "code_diff",
                        filepath=result_data["filepath"],
                        explanation=result_data["explanation"],
                        diff=result_data["diff"],
                        pass_number=counters["audit_passes"],
                    )
                elif func_name == "run_tests_or_script":
                    emit(
                        "test_run",
                        command=result_data.get("command", ""),
                        passed=result_data.get("passed", False),
                        exit_code=result_data.get("exit_code", -1),
                        output=result_data.get("output", ""),
                    )
                elif func_name == "scan_security_and_quality":
                    emit(
                        "security_scan",
                        clean=result_data.get("clean", True),
                        findings_count=result_data.get("findings_count", 0),
                        findings=result_data.get("findings", []),
                    )

                emit(
                    "tool_result",
                    call_id=call.id,
                    name=func_name,
                    result=result_data,
                )

                tool_results.append(
                    {
                        "type": "function_result",
                        "name": func_name,
                        "call_id": call.id,
                        "result": result_data,
                    }
                )

            interaction = client.interactions.create(
                model=self.model,
                previous_interaction_id=interaction.id,
                system_instruction=SYSTEM_INSTRUCTION,
                tools=TOOLS_SCHEMA,
                input=tool_results,
            )

        for thought_text in self._extract_thought_summaries(interaction):
            emit("thinking", summary=thought_text)

        patches_in_pass = len(self.toolbox.applied_patches) - patches_before
        return interaction, patches_in_pass

    def run(
        self,
        user_prompt: str,
        on_event: EventCallback | None = None,
        max_iterations_per_pass: int = 12,
        max_audit_passes: int = 3,
    ) -> dict[str, Any]:
        """Exécute le débogage avec boucle automatique de contre-audit après chaque réparation."""

        def emit(event_type: str, **payload: Any) -> None:
            if on_event is not None:
                on_event({"type": event_type, "timestamp": time.time(), **payload})

        if self.model == OFFLINE_MODEL_ID:
            return run_offline_fallback(self.toolbox, user_prompt, emit)

        start_time = time.time()
        client = self._get_client()
        counters = {"tool_calls": 0, "audit_passes": 1}

        emit(
            "agent_start",
            model=self.model,
            workspace=str(self.toolbox.workspace_root),
            prompt=user_prompt,
        )

        # ---------------- PASSE #1 : DÉBOGAGE INITIAL ----------------
        interaction = client.interactions.create(
            model=self.model,
            input=user_prompt,
            system_instruction=SYSTEM_INSTRUCTION,
            tools=TOOLS_SCHEMA,
            previous_interaction_id=self.last_interaction_id,
        )
        interaction, patches_in_pass = self._drain_tool_calls(
            client, interaction, emit, counters, max_iterations_per_pass
        )

        # ---------------- BOUCLE AUTOMATIQUE DE CONTRE-VÉRIFICATION ----------------
        # À chaque fois que l'agent a débuggé/modifié du code (ou si des erreurs subsistent),
        # on relance automatiquement tests + scanner AST/OWASP + passe de contre-audit profond
        # jusqu'à ce qu'une passe complète confirme 0 nouvelle faille et 100 % des tests au vert.
        deep_counter_audit_done = False

        while counters["audit_passes"] < max_audit_passes:
            auto_test = self.toolbox.run_tests_or_script("unittest")
            emit(
                "test_run",
                command=auto_test.get("command", "unittest"),
                passed=auto_test.get("passed", False),
                exit_code=auto_test.get("exit_code", -1),
                output=auto_test.get("output", ""),
                auto_check=True,
            )

            auto_scan = self.toolbox.scan_security_and_quality(".")
            emit(
                "security_scan",
                clean=auto_scan.get("clean", True),
                findings_count=auto_scan.get("findings_count", 0),
                findings=auto_scan.get("findings", []),
                auto_check=True,
            )

            tests_ok = bool(auto_test.get("passed"))
            scan_ok = bool(auto_scan.get("clean"))

            # Cas 1 : Des tests échouent encore ou le scanner AST/OWASP détecte encore des failles -> Nouvelle passe obligatoire
            if not tests_ok or not scan_ok:
                counters["audit_passes"] += 1
                reason = (
                    "Tests unitaires encore en échec après réparation"
                    if not tests_ok
                    else f"{auto_scan.get('findings_count', 1)} alerte(s) de sécurité AST/OWASP encore présente(s)"
                )
                emit(
                    "audit_pass_start",
                    pass_number=counters["audit_passes"],
                    reason=reason,
                )

                followup_prompt = (
                    f"[CONTRE-VÉRIFICATION AUTOMATIQUE — PASSE #{counters['audit_passes']}]\n"
                    f"La vérification post-debug a détecté des problèmes restants :\n"
                    f"- Statut des tests unitaires : {'SUCCÈS' if tests_ok else 'ÉCHEC'}\n"
                    f"Sortie tests :\n{auto_test.get('output', '')}\n\n"
                    f"- Audit statique AST/OWASP : {json.dumps(auto_scan.get('findings', []), ensure_ascii=False)}\n\n"
                    "Corrige immédiatement toutes les erreurs et failles restantes dans le code source "
                    "avec `apply_code_fix`, vérifie avec `run_tests_or_script`, puis produis le rapport final complet en 5 sections."
                )

                interaction = client.interactions.create(
                    model=self.model,
                    previous_interaction_id=interaction.id,
                    system_instruction=SYSTEM_INSTRUCTION,
                    tools=TOOLS_SCHEMA,
                    input=followup_prompt,
                )
                interaction, patches_in_pass = self._drain_tool_calls(
                    client, interaction, emit, counters, max_iterations_per_pass
                )
                continue

            # Cas 2 : L'agent vient d'appliquer un ou plusieurs patchs (ou n'a pas encore fait de contre-audit profond)
            # -> Il tourne une passe supplémentaire pour vérifier s'il n'y a pas d'AUTRES failles cachées !
            if patches_in_pass > 0 or not deep_counter_audit_done:
                counters["audit_passes"] += 1
                deep_counter_audit_done = True
                reason = (
                    f"{patches_in_pass} correctif(s) appliqué(s) — relance automatique d'une passe de contre-audit pour traquer d'autres failles ou effets de bord"
                    if patches_in_pass > 0
                    else "Passe de contre-audit approfondi sur l'ensemble du code source"
                )
                emit(
                    "audit_pass_start",
                    pass_number=counters["audit_passes"],
                    reason=reason,
                )

                audit_prompt = (
                    f"[CONTRE-AUDIT DE SÉCURITÉ & QUALITÉ — PASSE #{counters['audit_passes']}]\n"
                    "Les tests unitaires actuels passent au vert et le premier scan AST/OWASP est propre. "
                    "Cependant, les tests unitaires ne couvrent pas toujours tous les cas limites !\n"
                    "Relis attentivement les fichiers du projet (`read_code_file`) en mode auditeur critique pour vérifier s'il subsiste d'AUTRES failles :\n"
                    "1. Cas limites non gérés (valeurs négatives/nulles, chaînes vides, types inattendus, divisions par zéro, dépassements, encodage/espaces).\n"
                    "2. Failles de sécurité ou de logique métier (injections, fuites d'état mutable, idempotence, validation d'entrées).\n"
                    "3. Effets de bord introduits par ton précédent patch.\n\n"
                    "- Si tu découvres la moindre faille supplémentaire : corrige-la avec `apply_code_fix` et relance `run_tests_or_script`.\n"
                    "- Si après relecture complète le code est 100 % sain et robuste : ne modifie plus les fichiers et rédige le Rapport Pédagogique complet et consolidé avec les 5 sections demandées (incluant la section 4 sur le bilan de ce contre-audit)."
                )

                interaction = client.interactions.create(
                    model=self.model,
                    previous_interaction_id=interaction.id,
                    system_instruction=SYSTEM_INSTRUCTION,
                    tools=TOOLS_SCHEMA,
                    input=audit_prompt,
                )
                interaction, patches_in_pass = self._drain_tool_calls(
                    client, interaction, emit, counters, max_iterations_per_pass
                )
                # Si ce contre-audit a appliqué un nouveau patch (patches_in_pass > 0),
                # la boucle while continue automatiquement pour re-tester ce nouveau patch !
                if patches_in_pass > 0:
                    continue

            # Tout est 100 % vert, 0 alerte AST/OWASP, et la dernière passe de contre-audit a confirmé 0 nouvelle faille !
            break

        # Vérification finale de sécurité si la dernière passe autorisée a appliqué un patch
        if patches_in_pass > 0:
            final_test = self.toolbox.run_tests_or_script("unittest")
            emit(
                "test_run",
                command=final_test.get("command", "unittest"),
                passed=final_test.get("passed", False),
                exit_code=final_test.get("exit_code", -1),
                output=final_test.get("output", ""),
                auto_check=True,
            )
            final_scan = self.toolbox.scan_security_and_quality(".")
            emit(
                "security_scan",
                clean=final_scan.get("clean", True),
                findings_count=final_scan.get("findings_count", 0),
                findings=final_scan.get("findings", []),
                auto_check=True,
            )

        self.last_interaction_id = getattr(interaction, "id", None)
        final_text = getattr(interaction, "output_text", "") or ""
        elapsed = round(time.time() - start_time, 2)

        usage = getattr(interaction, "usage", None)
        total_tokens = getattr(usage, "total_tokens", None) if usage else None

        emit(
            "agent_complete",
            output_text=final_text,
            elapsed_seconds=elapsed,
            tool_calls_count=counters["tool_calls"],
            audit_passes=counters["audit_passes"],
            patches_count=len(self.toolbox.applied_patches),
            total_tokens=total_tokens,
        )

        return {
            "interaction_id": self.last_interaction_id,
            "output_text": final_text,
            "elapsed_seconds": elapsed,
            "tool_calls_count": counters["tool_calls"],
            "audit_passes": counters["audit_passes"],
            "patches": list(self.toolbox.applied_patches),
            "total_tokens": total_tokens,
        }
