"""Chargeur léger de fichier .env sans dépendance externe."""

from __future__ import annotations

import os
from pathlib import Path


def load_dotenv_file(env_path: str | Path = ".env") -> None:
    """Charge les variables de .env dans os.environ si elles n'y sont pas déjà."""
    path = Path(env_path)
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value
