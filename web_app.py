"""Serveur Web Multi-Pages & Déployable Cloud — SunuGL Studio (Équipe XamCode-GL • ISI Dieuppeul).

Architecture :
- Pages publiques épurées :
    GET /                -> Accueil SunuGL Studio (static/home.html)
    GET /debug           -> Studio Multi-Langages Python, JS, SQL, PHP, Java, C (static/index.html)
    GET /architecte      -> Cahier des Charges -> UML + Vraie BDD SQLite + Export .ZIP (static/architecte.html)
    GET /audit           -> Auditeur Live de Dépôts GitHub publics /100 (static/audit.html)
    GET /presentation    -> Présentation Équipe XamCode-GL + PowerPoint .pptx (static/presentation.html)
- Espace privé Administrateur (protégé par mot de passe haché PBKDF2-SHA256 + Cookie HttpOnly) :
    GET /admin           -> Back-Office privé équipe (static/admin.html)
    API /api/admin/*     -> Connexion, clés API serveur (Gemini & Groq), logs SQLite temps réel
"""

from __future__ import annotations

import argparse
import io
import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
import zipfile
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from sunudebug.autonomous_agent import SunuGLAutonomousAgent
from sunudebug.env_loader import load_dotenv_file
from sunudebug.gl_suite import (
    audit_github_repository,
    build_project_from_spec,
    build_website_from_prompt,
    query_generated_db,
)
from sunudebug.llm_gateway import UnifiedLLMClient
from sunudebug.multilang_engine import (
    MULTILANG_PRESETS,
    detect_language,
    execute_multilang_code,
    repair_multilang_code,
    scan_multilang_flaws,
)
from sunudebug.platform_store import PlatformStore

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
PPTX_FILE = BASE_DIR / "Presentation_XamCode_GL_SunuDebug_AI.pptx"
ARCHITECT_DIR = BASE_DIR / "workspaces" / "architecte_live"
WEBSITE_DIR = BASE_DIR / "workspaces" / "site_live"
ADMIN_DB_PATH = BASE_DIR / "data" / "sunugl_admin.db"

load_dotenv_file(BASE_DIR / ".env")

STORE = PlatformStore(ADMIN_DB_PATH)
LLM = UnifiedLLMClient(STORE)
AGENT_WS_DIR = BASE_DIR / "workspaces" / "agent_live"
AUTONOMOUS_AGENT = SunuGLAutonomousAgent(LLM, AGENT_WS_DIR)

SESSION_COOKIE_NAME = "sunugl_session"
MAX_BODY_BYTES = 5_242_880  # Limite 5 Mo pour l'import de dossiers multi-fichiers

SPA_ROUTES = {
    "/",
    "/home",
    "/site",
    "/debug",
    "/index.html",
    "/architecte",
    "/audit",
}
APP_SHELL_HTML = STATIC_DIR / "app.html"
ADMIN_HTML = STATIC_DIR / "admin.html"
PRESENTATION_HTML = STATIC_DIR / "presentation.html"


class SunuGLHTTPHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args: object) -> None:
        status_code = args[1] if len(args) > 1 else ""
        print(f"[SunuGL Web] {self.command} {self.path} -> {status_code}")

    def _send_json(
        self,
        payload: dict,
        status: int = HTTPStatus.OK,
        extra_headers: list[tuple[str, str]] | None = None,
    ) -> None:
        self.close_connection = True
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        if extra_headers:
            for k, v in extra_headers:
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(raw)

    def _send_html_file(self, html_path: Path) -> None:
        if not html_path.is_file():
            self._send_json({"error": f"Page introuvable : {html_path.name}"}, status=HTTPStatus.NOT_FOUND)
            return
        self.close_connection = True
        html_bytes = html_path.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(html_bytes)))
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(html_bytes)

    def send_error(self, code: int, message: str | None = None, explain: str | None = None) -> None:
        """Remplace toute erreur HTML brute par un JSON propre."""
        self._send_json(
            {"error": f"Erreur HTTP {code} : {message or explain or 'Requête invalide'}"},
            status=code,
        )

    def _is_same_origin(self) -> bool:
        """Protection CSRF compatible localhost ET déploiement Cloud HTTPS (Render/Railway/Docker)."""
        origin = (self.headers.get("Origin") or "").strip()
        if not origin or origin == "null":
            return True
        parsed_origin = urlparse(origin)
        host_header = (self.headers.get("Host") or "").split(":")[0].strip().lower()
        forwarded_host = (self.headers.get("X-Forwarded-Host") or "").split(",")[0].split(":")[0].strip().lower()
        allowed_hosts = {"127.0.0.1", "localhost", "::1", "[::1]"}
        if host_header:
            allowed_hosts.add(host_header)
        if forwarded_host:
            allowed_hosts.add(forwarded_host)
        return (parsed_origin.hostname or "").lower() in allowed_hosts

    def _get_session_token(self) -> str | None:
        raw_cookie = self.headers.get("Cookie")
        if not raw_cookie:
            return None
        cookie = SimpleCookie()
        try:
            cookie.load(raw_cookie)
        except Exception:
            return None
        morsel = cookie.get(SESSION_COOKIE_NAME)
        return morsel.value if morsel else None

    def _require_admin(self) -> bool:
        token = self._get_session_token()
        if not STORE.is_valid_session(token):
            self._send_json(
                {"error": "Accès non autorisé. Veuillez vous connecter à /admin."},
                status=HTTPStatus.UNAUTHORIZED,
            )
            return False
        return True

    def _read_json_body(self) -> dict:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0:
            return {}
        if length > MAX_BODY_BYTES:
            raise ValueError("Corps de requête trop volumineux (> 1 Mo).")
        raw = self.rfile.read(length).decode("utf-8", errors="replace")
        return json.loads(raw) if raw.strip() else {}

    # ==========================================================================
    # ROUTES GET (Pages Multi-Espaces + Téléchargements + Dashboard Admin)
    # ==========================================================================
    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        route = parsed.path.rstrip("/") or "/"

        if route in SPA_ROUTES:
            target = APP_SHELL_HTML if APP_SHELL_HTML.is_file() else (STATIC_DIR / "home.html")
            self._send_html_file(target)
            return

        if route in ("/admin", "/admin.html"):
            self._send_html_file(ADMIN_HTML)
            return

        if route in ("/presentation", "/presentation.html"):
            self._send_html_file(PRESENTATION_HTML)
            return

        if route == "/api/public/info":
            cfg = LLM.get_active_config()
            runtimes = ["Python 3", "SQLite 3"]
            if shutil.which("node"):
                runtimes.append("Node.js")
            if shutil.which("php"):
                runtimes.append("PHP CLI")
            if shutil.which("javac"):
                runtimes.append("Java (javac)")
            if shutil.which("gcc"):
                runtimes.append("GCC (C)")
            if shutil.which("g++"):
                runtimes.append("G++ (C++)")
            is_online = cfg["provider"] != "offline"
            self._send_json(
                {
                    "online": is_online,
                    "provider": cfg["provider"],
                    "model": cfg["model"],
                    "engine_mode": f"{cfg['provider'].upper()} • {cfg['model']}" if is_online else "AUCUNE CLÉ IA (/admin)",
                    "runtimes": runtimes,
                }
            )
            return

        if route == "/health":
            self._send_json({"status": "ok", "app": "SunuGL Studio", "team": "XamCode-GL"})
            return

        if route == "/presentation.pptx" and PPTX_FILE.is_file():
            self.close_connection = True
            pptx_bytes = PPTX_FILE.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header(
                "Content-Type",
                "application/vnd.openxmlformats-officedocument.presentationml.presentation",
            )
            self.send_header(
                "Content-Disposition",
                'attachment; filename="Presentation_XamCode_GL_SunuDebug_AI.pptx"',
            )
            self.send_header("Content-Length", str(len(pptx_bytes)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(pptx_bytes)
            return

        if route == "/api/multilang/presets":
            self._send_json({"presets": MULTILANG_PRESETS})
            return

        if route == "/preview-site":
            agent_site = AUTONOMOUS_AGENT.site_dir / "index.html"
            site_html = agent_site if agent_site.is_file() else (WEBSITE_DIR / "index.html")
            if not site_html.is_file():
                self._send_json({"error": "Demandez d'abord à l'Agent de créer un site web."}, status=HTTPStatus.NOT_FOUND)
                return
            self._send_html_file(site_html)
            return

        if route == "/api/ide/sunu-agent.vsix":
            vsix_path = BASE_DIR / "ide-plugins" / "SunuAgent_VSCode_1.0.0.vsix"
            if not vsix_path.is_file():
                self._send_json({"error": "Fichier .vsix introuvable."}, status=HTTPStatus.NOT_FOUND)
                return
            zbytes = vsix_path.read_bytes()
            self.close_connection = True
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Disposition", 'attachment; filename="SunuAgent_VSCode_1.0.0.vsix"')
            self.send_header("Content-Length", str(len(zbytes)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(zbytes)
            return

        if route == "/api/ide/plugins.zip":
            ide_dir = BASE_DIR / "ide-plugins"
            if not ide_dir.is_dir():
                self._send_json({"error": "Plugins IDE introuvables."}, status=HTTPStatus.NOT_FOUND)
                return
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
                for p in sorted(ide_dir.rglob("*")):
                    if p.is_file():
                        zf.write(p, arcname=f"SunuAgent_IDE_Plugins/{p.relative_to(ide_dir).as_posix()}")
            zbytes = buf.getvalue()
            self.close_connection = True
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Disposition", 'attachment; filename="SunuAgent_VSCode_IntelliJ_Plugins.zip"')
            self.send_header("Content-Length", str(len(zbytes)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(zbytes)
            return

        if route == "/api/agent/project.zip":
            if not AUTONOMOUS_AGENT.project_zip_path.is_file():
                self._send_json({"error": "Aucun fichier projet importé."}, status=HTTPStatus.NOT_FOUND)
                return
            self.close_connection = True
            zbytes = AUTONOMOUS_AGENT.project_zip_path.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Disposition", 'attachment; filename="SunuGL_Projet_Corrige.zip"')
            self.send_header("Content-Length", str(len(zbytes)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(zbytes)
            return

        if route == "/api/agent/project_files":
            self._send_json({"files": AUTONOMOUS_AGENT.list_uploaded_files()})
            return

        if route == "/api/agent/project_file":
            from urllib.parse import parse_qs
            qs = parse_qs(parsed.query)
            fp = (qs.get("path") or [""])[0]
            try:
                target = AUTONOMOUS_AGENT._safe_project_path(fp)
                if not target.is_file():
                    self._send_json({"error": "Fichier introuvable."}, status=HTTPStatus.NOT_FOUND)
                    return
                self._send_json({"path": fp, "content": target.read_text(encoding="utf-8", errors="replace")})
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=HTTPStatus.FORBIDDEN)
            return

        if route == "/api/agent/db.zip":
            if not AUTONOMOUS_AGENT.db_zip_path.is_file():
                self._send_json({"error": "Aucune base générée par l'Agent pour le moment."}, status=HTTPStatus.NOT_FOUND)
                return
            self.close_connection = True
            zbytes = AUTONOMOUS_AGENT.db_zip_path.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Disposition", 'attachment; filename="SunuGL_Base_SQLite.zip"')
            self.send_header("Content-Length", str(len(zbytes)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(zbytes)
            return

        if route == "/api/agent/site.zip":
            if not AUTONOMOUS_AGENT.site_zip_path.is_file():
                self._send_json({"error": "Aucun site généré par l'Agent pour le moment."}, status=HTTPStatus.NOT_FOUND)
                return
            self.close_connection = True
            zbytes = AUTONOMOUS_AGENT.site_zip_path.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Disposition", 'attachment; filename="SunuGL_Site_Web.zip"')
            self.send_header("Content-Length", str(len(zbytes)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(zbytes)
            return

        if route == "/api/website/download.zip":
            zip_file = WEBSITE_DIR / "site_web_genere.zip"
            if not zip_file.is_file():
                self._send_json({"error": "Aucun site généré pour le moment."}, status=HTTPStatus.NOT_FOUND)
                return
            self.close_connection = True
            zip_bytes = zip_file.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Disposition", 'attachment; filename="SunuGL_Site_Web.zip"')
            self.send_header("Content-Length", str(len(zip_bytes)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(zip_bytes)
            return

        if route == "/api/architect/download.zip":
            zip_file = ARCHITECT_DIR / "projet_genere.zip"
            if not zip_file.is_file():
                self._send_json(
                    {"error": "Aucun projet généré pour le moment. Lancez d'abord l'Architecte."},
                    status=HTTPStatus.NOT_FOUND,
                )
                return
            self.close_connection = True
            zip_bytes = zip_file.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/zip")
            self.send_header(
                "Content-Disposition",
                'attachment; filename="SunuGL_Projet_Genere.zip"',
            )
            self.send_header("Content-Length", str(len(zip_bytes)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(zip_bytes)
            return

        if route == "/api/admin/dashboard":
            if not self._require_admin():
                return
            self._send_json(
                {
                    "stats": STORE.get_dashboard_stats(),
                    "ai": LLM.get_active_config(),
                }
            )
            return

        self._send_json({"error": "Route introuvable"}, status=HTTPStatus.NOT_FOUND)

    # ==========================================================================
    # ROUTES POST (Moteur Multi-Langages, Architecte BDD, Audit GitHub & Admin)
    # ==========================================================================
    def do_POST(self) -> None:
        if not self._is_same_origin():
            self._send_json(
                {"error": "Requête cross-origin refusée (protection CSRF)."},
                status=HTTPStatus.FORBIDDEN,
            )
            return

        parsed = urlparse(self.path)
        route = parsed.path.rstrip("/")

        try:
            body = self._read_json_body()
        except (ValueError, json.JSONDecodeError) as exc:
            self._send_json({"error": f"Requête JSON invalide : {exc}"}, status=HTTPStatus.BAD_REQUEST)
            return

        # ----------------------------------------------------------------------
        # 0. VRAI AGENT IA AUTONOME EN STREAMING TEMPS RÉEL (SSE)
        # ----------------------------------------------------------------------
        if route == "/api/agent/reset":
            sid = str(body.get("session_id", "default"))
            AUTONOMOUS_AGENT.reset_session(sid)
            if body.get("clear_project"):
                AUTONOMOUS_AGENT.save_uploaded_project([], replace=True)
            self._send_json({"ok": True})
            return

        if route == "/api/agent/upload_project":
            files = body.get("files") or []
            replace = bool(body.get("replace", True))
            if not isinstance(files, list):
                self._send_json({"error": "Format de fichiers invalide."}, status=HTTPStatus.BAD_REQUEST)
                return
            try:
                saved = AUTONOMOUS_AGENT.save_uploaded_project(files, replace=replace)
                STORE.log_activity(
                    module="Import Projet",
                    language="multi",
                    title=f"{len(saved)} fichier(s) importé(s)",
                    status="OK",
                    duration_sec=0.05,
                )
                self._send_json({"ok": True, "files": saved})
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return

        if route == "/api/agent/query_db":
            sql = str(body.get("sql", "")).strip()
            res = query_generated_db(AUTONOMOUS_AGENT.db_path, sql)
            self._send_json(res, status=HTTPStatus.OK if res.get("ok") else HTTPStatus.BAD_REQUEST)
            return

        if route == "/api/agent/stream":
            session_id = str(body.get("session_id", "default")).strip() or "default"
            message = str(body.get("message", "")).strip()
            editor_code = str(body.get("editor_code", ""))
            editor_lang = str(body.get("editor_language", "auto"))
            response_language = str(body.get("response_language", "fr")).strip().lower()

            if not message and not editor_code.strip():
                self._send_json({"error": "Écrivez un message ou collez un code à analyser."}, status=HTTPStatus.BAD_REQUEST)
                return
            if not message and editor_code.strip():
                message = "Analyse le code présent dans mon éditeur, exécute-le, corrige toutes les erreurs et failles, mets à jour l'éditeur et explique-moi la correction."

            ev_queue: queue.Queue[dict | None] = queue.Queue()

            def agent_worker() -> None:
                try:
                    out = AUTONOMOUS_AGENT.run_stream(
                        session_id=session_id,
                        user_message=message,
                        editor_code=editor_code,
                        editor_language=editor_lang,
                        on_event=lambda ev: ev_queue.put(ev),
                        response_language=response_language,
                    )
                    if out.get("ok"):
                        STORE.log_activity(
                            module="Agent IA Autonome",
                            language=f"{out.get('tools_used', 0)} outil(s)",
                            title=message[:100],
                            status="OK",
                            duration_sec=out.get("duration_sec", 0.0),
                        )
                except Exception as exc:
                    ev_queue.put({"type": "agent_error", "error": str(exc)})
                finally:
                    ev_queue.put(None)

            threading.Thread(target=agent_worker, daemon=True).start()

            self.close_connection = True
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.end_headers()

            while True:
                ev = ev_queue.get()
                if ev is None:
                    break
                chunk = f"data: {json.dumps(ev, ensure_ascii=False)}\n\n".encode("utf-8")
                try:
                    self.wfile.write(chunk)
                    self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, OSError):
                    break
            return

        # ----------------------------------------------------------------------
        # 0b. ENDPOINTS API DÉDIÉS PLUGINS IDE (VS CODE, INTELLIJ, PYCHARM, CLI)
        # ----------------------------------------------------------------------
        if route == "/api/ide/scan":
            t0 = time.time()
            code = str(body.get("code", ""))
            hint = str(body.get("language", "auto"))
            fname = str(body.get("filename", "fichier"))
            if not code.strip():
                self._send_json({"error": "Code vide."}, status=HTTPStatus.BAD_REQUEST)
                return
            lang = detect_language(code, hint)
            flaws = scan_multilang_flaws(code, lang)
            exec_res = execute_multilang_code(code, lang)
            STORE.log_activity(
                module="Plugin IDE (Scan)",
                language=lang,
                title=f"IDE Scan {Path(fname).name} ({len(flaws)} alerte(s))",
                status="OK" if (exec_res["passed"] and not flaws) else "ALERTES",
                duration_sec=time.time() - t0,
            )
            self._send_json({"ok": True, "language": lang, "flaws": flaws, "execution": exec_res})
            return

        if route == "/api/ide/fix":
            code = str(body.get("code", ""))
            hint = str(body.get("language", "auto"))
            fname = str(body.get("filename", "fichier"))
            include_wolof = bool(body.get("include_wolof", False))
            if not code.strip():
                self._send_json({"error": "Code vide."}, status=HTTPStatus.BAD_REQUEST)
                return
            res = repair_multilang_code(
                LLM,
                code,
                hint,
                user_goal=f"Corrige tous les bugs et failles OWASP du fichier IDE '{Path(fname).name}'.",
                include_wolof=include_wolof,
            )
            STORE.log_activity(
                module="Plugin IDE (Fix)",
                language=res["language"],
                title=f"IDE Fix {Path(fname).name} ({res['provider']})",
                status="OK" if res["after"]["execution"]["passed"] else "A_VERIFIER",
                duration_sec=res["duration_sec"],
            )
            self._send_json(
                {
                    "ok": True,
                    "language": res["language"],
                    "provider": res["provider"],
                    "before_passed": res["before"]["execution"]["passed"],
                    "before_output": res["before"]["execution"]["output"],
                    "before_flaws": res["before"]["flaws"],
                    "fixed_code": res["fixed_code"],
                    "after_passed": res["after"]["execution"]["passed"],
                    "after_output": res["after"]["execution"]["output"],
                    "after_flaws": res["after"]["flaws"],
                    "diff": res["diff"],
                    "explanation": res["explanation"],
                }
            )
            return

        # ----------------------------------------------------------------------
        # 1. MODULE DEBUG & SÉCURITÉ MULTI-LANGAGES
        # ----------------------------------------------------------------------
        if route == "/api/multilang/check":
            t0 = time.time()
            code = str(body.get("code", ""))
            hint = str(body.get("language", "auto"))
            if not code.strip():
                self._send_json({"error": "Code vide."}, status=HTTPStatus.BAD_REQUEST)
                return
            lang = detect_language(code, hint)
            flaws = scan_multilang_flaws(code, lang)
            exec_res = execute_multilang_code(code, lang)
            ok = exec_res["passed"] and len(flaws) == 0
            STORE.log_activity(
                module="Scan Multi-Langages",
                language=lang,
                title=f"Diagnostic & Exécution {lang.upper()} ({len(flaws)} faille(s))",
                status="OK" if ok else "ALERTES",
                duration_sec=time.time() - t0,
            )
            self._send_json({"language": lang, "flaws": flaws, "execution": exec_res})
            return

        if route == "/api/multilang/repair":
            code = str(body.get("code", ""))
            hint = str(body.get("language", "auto"))
            include_wolof = bool(body.get("include_wolof", True))
            if not code.strip():
                self._send_json({"error": "Code vide."}, status=HTTPStatus.BAD_REQUEST)
                return
            result = repair_multilang_code(
                llm=LLM,
                code=code,
                language=hint,
                include_wolof=include_wolof,
            )
            after_ok = result["after"]["execution"]["passed"] and len(result["after"]["flaws"]) == 0
            STORE.log_activity(
                module="Auto-Repair",
                language=result["language"],
                title=f"Réparation {result['language'].upper()} ({len(result['before']['flaws'])} -> {len(result['after']['flaws'])} faille)",
                status="OK" if after_ok else "PARTIEL",
                duration_sec=result["duration_sec"],
            )
            self._send_json(result)
            return

        # ----------------------------------------------------------------------
        # 1-BIS. MODULE GÉNÉRATEUR DE SITE WEB LIVE
        # ----------------------------------------------------------------------
        if route == "/api/website/generate":
            prompt = str(body.get("prompt", "")).strip()
            prev_html = str(body.get("previous_html", ""))
            if not prompt:
                self._send_json({"error": "Décrivez le site que vous souhaitez créer."}, status=HTTPStatus.BAD_REQUEST)
                return
            try:
                res = build_website_from_prompt(LLM, prompt, WEBSITE_DIR, previous_html=prev_html)
                STORE.log_activity(
                    module="Créateur Site Web",
                    language="html+css+js",
                    title=f"{res['title']} ({prompt[:55]})",
                    status="OK",
                    duration_sec=res["duration_sec"],
                )
                self._send_json(res)
            except Exception as exc:
                self._send_json({"error": str(exc)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)
            return

        # ----------------------------------------------------------------------
        # 2. MODULE ARCHITECTE CAHIER DES CHARGES -> UML + VRAIE BDD SQL + ZIP
        # ----------------------------------------------------------------------
        if route == "/api/architect/build":
            brief = str(body.get("brief", "")).strip()
            stack = str(body.get("stack", "python")).strip()
            if not brief:
                self._send_json({"error": "Veuillez saisir un cahier des charges."}, status=HTTPStatus.BAD_REQUEST)
                return
            try:
                res = build_project_from_spec(LLM, brief, stack, ARCHITECT_DIR)
                STORE.log_activity(
                    module="Architecte BDD",
                    language=f"sql+{stack}",
                    title=f"{res['project_name']} ({len(res['tables'])} tables SQL créées)",
                    status="OK",
                    duration_sec=res["duration_sec"],
                )
                self._send_json(res)
            except Exception as exc:
                self._send_json({"error": str(exc)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)
            return

        if route == "/api/architect/query":
            sql = str(body.get("sql", "")).strip()
            res = query_generated_db(ARCHITECT_DIR / "projet.db", sql)
            self._send_json(res, status=HTTPStatus.OK if res.get("ok") else HTTPStatus.BAD_REQUEST)
            return

        # ----------------------------------------------------------------------
        # 3. MODULE AUDITEUR LIVE DÉPÔTS GITHUB PUBLICS (/100)
        # ----------------------------------------------------------------------
        if route == "/api/audit/github":
            repo_url = str(body.get("repo_url", "")).strip()
            if not repo_url:
                self._send_json({"error": "Veuillez saisir une URL GitHub."}, status=HTTPStatus.BAD_REQUEST)
                return
            try:
                res = audit_github_repository(LLM, repo_url)
                STORE.log_activity(
                    module="Audit GitHub",
                    language=",".join(res["languages"][:2]),
                    title=f"github.com/{res['repo']} (Score {res['score']}/100)",
                    status="OK" if res["score"] >= 70 else "ALERTES",
                    duration_sec=res["duration_sec"],
                    score=res["score"],
                )
                self._send_json(res)
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            except Exception as exc:
                self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_GATEWAY)
            return

        # ----------------------------------------------------------------------
        # 4. BACK-OFFICE PRIVÉ /ADMIN (Authentification Cookie HttpOnly)
        # ----------------------------------------------------------------------
        if route == "/api/admin/login":
            username = str(body.get("username", "")).strip()
            password = str(body.get("password", ""))
            token = STORE.verify_admin_login(username, password)
            if not token:
                self._send_json(
                    {"error": "Identifiant ou mot de passe incorrect."},
                    status=HTTPStatus.UNAUTHORIZED,
                )
                return
            is_https = (self.headers.get("X-Forwarded-Proto") or "").lower() == "https"
            secure_attr = "; Secure" if is_https else ""
            cookie_val = (
                f"{SESSION_COOKIE_NAME}={token}; Path=/; HttpOnly; SameSite=Lax; Max-Age=86400{secure_attr}"
            )
            self._send_json({"ok": True}, extra_headers=[("Set-Cookie", cookie_val)])
            return

        if route == "/api/admin/logout":
            token = self._get_session_token()
            STORE.logout_session(token)
            clear_cookie = f"{SESSION_COOKIE_NAME}=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0"
            self._send_json({"ok": True}, extra_headers=[("Set-Cookie", clear_cookie)])
            return

        if route == "/api/admin/settings":
            if not self._require_admin():
                return
            provider = str(body.get("provider", "gemini")).strip().lower()
            if provider not in ("gemini", "groq"):
                provider = "gemini"
            model = str(body.get("model", "gemini-4-hydrogen")).strip()
            gem_key = UnifiedLLMClient.sanitize_key(str(body.get("gemini_key", "")))
            groq_key = UnifiedLLMClient.sanitize_key(str(body.get("groq_key", "")))

            STORE.set_setting("provider", provider)
            if model:
                STORE.set_setting("default_model", model)
            if gem_key:
                STORE.set_setting("gemini_api_key", gem_key)
            if groq_key:
                STORE.set_setting("groq_api_key", groq_key)

            self._send_json({"ok": True, "ai": LLM.get_active_config()})
            return

        if route == "/api/admin/password":
            if not self._require_admin():
                return
            new_user = str(body.get("username", "")).strip()
            new_pass = str(body.get("password", ""))
            try:
                STORE.update_admin_password(new_user, new_pass)
                self._send_json({"ok": True})
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return

        if route == "/api/admin/clear_logs":
            if not self._require_admin():
                return
            STORE.clear_logs()
            self._send_json({"ok": True})
            return

        self._send_json({"error": "Route POST introuvable"}, status=HTTPStatus.NOT_FOUND)


class ExclusiveThreadingHTTPServer(ThreadingHTTPServer):
    """Empêche Windows (SO_REUSEADDR) de laisser un ancien processus Python capturer le port 8080."""

    allow_reuse_address = os.name != "nt"


def _free_local_port_windows(port: int) -> None:
    """Ferme uniquement un ancien processus Python écoutant sur ce port (compatible Windows FR/EN)."""
    if os.name != "nt" or "PORT" in os.environ:
        return
    try:
        proc = subprocess.run(
            ["netstat", "-ano", "-p", "tcp"],
            capture_output=True,
            timeout=5,
        )
        stdout_txt = (proc.stdout or b"").decode("latin-1", errors="ignore")
        my_pid = os.getpid()
        candidate_pids: set[int] = set()
        for line in stdout_txt.splitlines():
            parts = line.split()
            if len(parts) >= 5 and parts[0].upper() == "TCP":
                local_addr, remote_addr, pid_str = parts[1], parts[2], parts[-1]
                if (
                    local_addr.endswith(f":{port}")
                    and remote_addr in ("0.0.0.0:0", "[::]:0", "*:*")
                    and pid_str.isdigit()
                ):
                    pid = int(pid_str)
                    if pid > 4 and pid != my_pid:
                        candidate_pids.add(pid)

        killed_any = False
        for pid in candidate_pids:
            tl = subprocess.run(
                ["tasklist", "/FI", f"PID eq {pid}", "/NH"],
                capture_output=True,
                timeout=4,
            )
            tl_txt = (tl.stdout or b"").decode("latin-1", errors="ignore").lower()
            if "python" in tl_txt:
                subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True, timeout=4)
                killed_any = True
        if killed_any:
            time.sleep(0.5)
    except Exception:
        pass


def main() -> None:
    is_cloud_env = "PORT" in os.environ
    default_host = "0.0.0.0" if is_cloud_env else "127.0.0.1"
    default_port = int(os.environ.get("PORT", "8080"))

    parser = argparse.ArgumentParser(
        description="Serveur Web Multi-Pages & Cloud — SunuGL Studio (Équipe XamCode-GL)."
    )
    parser.add_argument("--host", default=default_host, help=f"Hôte d'écoute (défaut: {default_host})")
    parser.add_argument("--port", type=int, default=default_port, help=f"Port HTTP (défaut: {default_port})")
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="Ne pas ouvrir automatiquement le navigateur au démarrage.",
    )
    args = parser.parse_args()

    display_host = "127.0.0.1" if args.host == "0.0.0.0" else args.host
    _free_local_port_windows(args.port)

    candidate_ports = [args.port] if is_cloud_env else [args.port, 8085, 8088, 8090]
    server = None
    bound_port = args.port
    for p in candidate_ports:
        try:
            server = ExclusiveThreadingHTTPServer((args.host, p), SunuGLHTTPHandler)
            bound_port = p
            break
        except OSError:
            continue

    if server is None:
        raise RuntimeError(f"Impossible d'ouvrir un port parmi {candidate_ports}.")

    url = f"http://{display_host}:{bound_port}"

    print("=" * 72, flush=True)
    print("  SUNUGL STUDIO — Plateforme IA Génie Logiciel (XamCode-GL • ISI)", flush=True)
    print(f"  Accueil Application : {url}/", flush=True)
    print(f"  Debug 6 Langages    : {url}/debug", flush=True)
    print(f"  Architecte BDD/UML  : {url}/architecte", flush=True)
    print(f"  Auditeur GitHub     : {url}/audit", flush=True)
    print(f"  Back-Office Privé   : {url}/admin", flush=True)
    print("=" * 72, flush=True)

    if not args.no_browser and not is_cloud_env:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nArrêt du serveur SunuGL Studio.")
        server.server_close()


if __name__ == "__main__":
    main()
