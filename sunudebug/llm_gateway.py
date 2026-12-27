"""Passerelle LLM unifiée : Google Gemini (Interactions API v1), Groq Cloud (gratuit ultra-rapide) et Repli Hors-Ligne.

Permet à l'Administrateur dans /admin de brancher une clé Gemini (AIza...) OU une clé Groq (gsk_...)
sans aucune dépendance pip supplémentaire (Groq passe par urllib.request standard).
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any

from google import genai


class UnifiedLLMClient:
    """Client IA multi-fournisseurs piloté depuis le Back-Office /admin."""

    GROQ_MODELS = [
        "openai/gpt-oss-120b",
        "qwen/qwen3.8-27b",
        "openai/gpt-oss-20b",
    ]
    GEMINI_MODELS = [
        "gemini-4-hydrogen",
        "gemini-4-argon",
        "gemini-4-carbon",
        "gemini-3.5-flash-lite",
    ]

    def __init__(self, store: Any) -> None:
        self.store = store

    @staticmethod
    def sanitize_key(raw: str) -> str:
        cleaned = (raw or "").strip()
        for prefix in ("GEMINI_API_KEY=", "GROQ_API_KEY="):
            if cleaned.upper().startswith(prefix):
                cleaned = cleaned.split("=", 1)[1].strip()
        return cleaned.strip('"').strip("'").strip()

    def get_gemini_key(self) -> str:
        k = self.store.get_setting("gemini_api_key", "") or os.environ.get("GEMINI_API_KEY", "")
        k = self.sanitize_key(k)
        return k if (k and k != "votre_cle_api_ici") else ""

    def get_groq_key(self) -> str:
        k = self.store.get_setting("groq_api_key", "") or os.environ.get("GROQ_API_KEY", "")
        return self.sanitize_key(k)

    def get_active_config(self) -> dict[str, Any]:
        provider = self.store.get_setting("provider", "gemini")
        model = self.store.get_setting("default_model", "gemini-4-hydrogen")
        gem_key = self.get_gemini_key()
        groq_key = self.get_groq_key()

        # Bascule intelligente si une seule des deux clés est renseignée
        if provider == "gemini" and not gem_key and groq_key:
            provider = "groq"
            if model not in self.GROQ_MODELS:
                model = self.GROQ_MODELS[0]
        elif provider == "groq" and not groq_key and gem_key:
            provider = "gemini"
            if model not in self.GEMINI_MODELS:
                model = self.GEMINI_MODELS[0]

        has_cloud = (provider == "gemini" and bool(gem_key)) or (provider == "groq" and bool(groq_key))
        return {
            "provider": provider if has_cloud else "offline",
            "configured_provider": self.store.get_setting("provider", "gemini"),
            "model": model,
            "has_gemini_key": bool(gem_key),
            "has_groq_key": bool(groq_key),
            "gemini_preview": f"{gem_key[:6]}•••{gem_key[-4:]}" if len(gem_key) > 12 else "",
            "groq_preview": f"{groq_key[:6]}•••{groq_key[-4:]}" if len(groq_key) > 12 else "",
        }

    def generate_json_or_text(
        self,
        prompt: str,
        system_instruction: str,
        expect_json: bool = False,
    ) -> str:
        """Génère une réponse structurée avec le fournisseur actif (Gemini ou Groq)."""
        cfg = self.get_active_config()
        provider = cfg["provider"]
        model = cfg["model"]

        if provider == "gemini":
            client = genai.Client(api_key=self.get_gemini_key())
            full_sys = system_instruction
            if expect_json:
                full_sys += "\nIMPORTANT : Réponds UNIQUEMENT avec un objet JSON valide, sans texte avant ni après."
            interaction = client.interactions.create(
                model=model if model in self.GEMINI_MODELS or model.startswith("gemini") else "gemini-4-hydrogen",
                input=prompt,
                system_instruction=full_sys,
                store=False,
            )
            return (getattr(interaction, "output_text", "") or "").strip()

        if provider == "groq":
            groq_model = model if model in self.GROQ_MODELS else self.GROQ_MODELS[0]
            return self._call_groq_chat(
                api_key=self.get_groq_key(),
                model=groq_model,
                system_instruction=system_instruction,
                user_prompt=prompt,
                expect_json=expect_json,
            )

        raise RuntimeError("Aucune clé API Cloud active (mode hors-ligne).")

    @staticmethod
    def _call_groq_chat(
        api_key: str,
        model: str,
        system_instruction: str,
        user_prompt: str,
        expect_json: bool = False,
    ) -> str:
        payload: dict[str, Any] = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_instruction},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.2,
        }
        if expect_json:
            payload["response_format"] = {"type": "json_object"}

        req = urllib.request.Request(
            "https://api.groq.com/openai/v1/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "User-Agent": "SunuGL-XamCode/2.0",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=40) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                return data["choices"][0]["message"]["content"].strip()
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Erreur API Groq ({exc.code}) : {err_body[:300]}") from exc

    @staticmethod
    def extract_json_object(raw_text: str) -> dict[str, Any]:
        """Extrait de manière robuste un objet JSON même entouré de balises ```json."""
        cleaned = raw_text.strip()
        if cleaned.startswith("```"):
            lines = cleaned.splitlines()
            if lines and lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].strip().startswith("```"):
                lines = lines[:-1]
            cleaned = "\n".join(lines).strip()
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end != -1 and end > start:
            cleaned = cleaned[start : end + 1]
        return json.loads(cleaned)
