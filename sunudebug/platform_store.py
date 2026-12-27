"""Base de données SQLite persistante, authentification Admin (PBKDF2 + Sessions signées) et télémétrie."""

from __future__ import annotations

import contextlib
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any


class PlatformStore:
    """Stockage SQLite persistant pour le Back-Office /admin, la config serveur et l'historique."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path).resolve()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._sessions: dict[str, float] = {}  # token -> expiration timestamp
        self._init_db()

    @contextlib.contextmanager
    def _connect(self):
        conn = sqlite3.connect(str(self.db_path), timeout=15)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS activity_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at REAL NOT NULL,
                    module TEXT NOT NULL,
                    language TEXT NOT NULL,
                    title TEXT NOT NULL,
                    status TEXT NOT NULL,
                    score INTEGER,
                    duration_sec REAL NOT NULL,
                    details_json TEXT
                );
                """
            )
            # Identifiants Admin par défaut (surchargeables via variables d'environnement en prod Cloud)
            default_user = os.environ.get("SUNUGL_ADMIN_USER", "xamcode").strip()
            default_pass = os.environ.get("SUNUGL_ADMIN_PASSWORD", "isi2026").strip()

            cur = conn.execute("SELECT value FROM settings WHERE key = 'admin_user'")
            if cur.fetchone() is None:
                self._set_setting_unlocked(conn, "admin_user", default_user)
                salt = secrets.token_hex(16)
                pwd_hash = self._hash_password(default_pass, salt)
                self._set_setting_unlocked(conn, "admin_salt", salt)
                self._set_setting_unlocked(conn, "admin_hash", pwd_hash)

            if conn.execute("SELECT value FROM settings WHERE key = 'provider'").fetchone() is None:
                self._set_setting_unlocked(conn, "provider", "gemini")
            if conn.execute("SELECT value FROM settings WHERE key = 'default_model'").fetchone() is None:
                self._set_setting_unlocked(conn, "default_model", "gemini-4-hydrogen")

    @staticmethod
    def _hash_password(password: str, salt: str) -> str:
        dk = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            salt.encode("utf-8"),
            120_000,
        )
        return dk.hex()

    @staticmethod
    def _set_setting_unlocked(conn: sqlite3.Connection, key: str, value: str) -> None:
        conn.execute(
            """
            INSERT INTO settings (key, value, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
            """,
            (key, value, time.time()),
        )

    def set_setting(self, key: str, value: str) -> None:
        with self._lock, self._connect() as conn:
            self._set_setting_unlocked(conn, key, value)

    def get_setting(self, key: str, default: str = "") -> str:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
            return str(row["value"]) if row is not None else default

    # ------------------------------------------------------------------
    # Authentification Admin sécurisée (Session Cookie HttpOnly)
    # ------------------------------------------------------------------
    def verify_admin_login(self, username: str, password: str) -> str | None:
        expected_user = os.environ.get("SUNUGL_ADMIN_USER") or self.get_setting("admin_user", "xamcode")
        env_pass = os.environ.get("SUNUGL_ADMIN_PASSWORD")

        if username.strip().lower() != expected_user.strip().lower():
            return None

        if env_pass:
            ok = hmac.compare_digest(password, env_pass)
        else:
            salt = self.get_setting("admin_salt")
            stored_hash = self.get_setting("admin_hash")
            candidate = self._hash_password(password, salt)
            ok = hmac.compare_digest(candidate, stored_hash)

        if not ok:
            return None

        token = secrets.token_urlsafe(32)
        with self._lock:
            self._sessions[token] = time.time() + 86400  # Valide 24h
        return token

    def update_admin_password(self, new_username: str, new_password: str) -> None:
        if len(new_password) < 4:
            raise ValueError("Le mot de passe admin doit faire au moins 4 caractères.")
        salt = secrets.token_hex(16)
        pwd_hash = self._hash_password(new_password, salt)
        with self._lock, self._connect() as conn:
            if new_username.strip():
                self._set_setting_unlocked(conn, "admin_user", new_username.strip())
            self._set_setting_unlocked(conn, "admin_salt", salt)
            self._set_setting_unlocked(conn, "admin_hash", pwd_hash)

    def is_valid_session(self, token: str | None) -> bool:
        if not token:
            return False
        now = time.time()
        with self._lock:
            exp = self._sessions.get(token)
            if exp is None:
                return False
            if now > exp:
                self._sessions.pop(token, None)
                return False
            return True

    def logout_session(self, token: str | None) -> None:
        if token:
            with self._lock:
                self._sessions.pop(token, None)

    # ------------------------------------------------------------------
    # Journal d'activité & Statistiques pour le Dashboard /admin
    # ------------------------------------------------------------------
    def log_activity(
        self,
        module: str,
        language: str,
        title: str,
        status: str,
        duration_sec: float,
        score: int | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO activity_logs (created_at, module, language, title, status, score, duration_sec, details_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    time.time(),
                    module,
                    language,
                    title[:140],
                    status,
                    score,
                    round(duration_sec, 2),
                    json.dumps(details or {}, ensure_ascii=False),
                ),
            )

    def get_dashboard_stats(self) -> dict[str, Any]:
        with self._lock, self._connect() as conn:
            total = conn.execute("SELECT COUNT(*) AS c FROM activity_logs").fetchone()["c"]
            by_module = [
                {"module": r["module"], "count": r["c"]}
                for r in conn.execute(
                    "SELECT module, COUNT(*) AS c FROM activity_logs GROUP BY module ORDER BY c DESC"
                ).fetchall()
            ]
            by_lang = [
                {"language": r["language"], "count": r["c"]}
                for r in conn.execute(
                    "SELECT language, COUNT(*) AS c FROM activity_logs GROUP BY language ORDER BY c DESC"
                ).fetchall()
            ]
            recent = [
                {
                    "id": r["id"],
                    "created_at": r["created_at"],
                    "module": r["module"],
                    "language": r["language"],
                    "title": r["title"],
                    "status": r["status"],
                    "score": r["score"],
                    "duration_sec": r["duration_sec"],
                }
                for r in conn.execute(
                    "SELECT id, created_at, module, language, title, status, score, duration_sec "
                    "FROM activity_logs ORDER BY id DESC LIMIT 25"
                ).fetchall()
            ]
        return {
            "total_missions": total,
            "by_module": by_module,
            "by_language": by_lang,
            "recent_logs": recent,
        }

    def clear_logs(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM activity_logs")
