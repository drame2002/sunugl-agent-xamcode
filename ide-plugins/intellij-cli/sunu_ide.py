#!/usr/bin/env python3
"""Client CLI Universel Sunu Agent pour IntelliJ IDEA, PyCharm, WebStorm, Android Studio & Terminal.

Installation dans IntelliJ IDEA / PyCharm (30 secondes) :
  1. Settings -> Tools -> External Tools -> '+'
  2. Name        : Sunu Agent Fix
  3. Program     : python
  4. Arguments   : /chemin/vers/sunu_ide.py fix "$FilePath$"
  5. Working dir : $ProjectFileDir$
  -> Clic droit sur n'importe quel fichier -> External Tools -> Sunu Agent Fix !
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

DEFAULT_SERVER = "https://sunugl-agent-xamcode.onrender.com"

EXT_TO_LANG = {
    ".py": "python",
    ".js": "javascript",
    ".ts": "javascript",
    ".sql": "sql",
    ".php": "php",
    ".java": "java",
    ".c": "c",
    ".cpp": "cpp",
    ".cc": "cpp",
}


def post_json(url: str, payload: dict) -> dict:
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": "SunuAgent-IDE-CLI/1.0"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Erreur serveur HTTP {exc.code} : {body[:300]}") from exc


def main() -> int:
    parser = argparse.ArgumentParser(description="Sunu Agent — Intégration IDE (IntelliJ / PyCharm / Terminal)")
    parser.add_argument("action", choices=["scan", "fix"], help="'scan' pour auditer, 'fix' pour corriger le fichier.")
    parser.add_argument("filepath", help="Chemin du fichier source à analyser ou corriger.")
    parser.add_argument("--server", default=DEFAULT_SERVER, help=f"URL du serveur Sunu Agent (défaut: {DEFAULT_SERVER})")
    parser.add_argument("--wolof", action="store_true", help="Inclure une explication en Wolof.")
    parser.add_argument("--no-backup", action="store_true", help="Ne pas créer de copie .bak avant correction.")
    args = parser.parse_args()

    target = Path(args.filepath).resolve()
    if not target.is_file():
        print(f"[Sunu Agent] Fichier introuvable : {target}", file=sys.stderr)
        return 1

    code = target.read_text(encoding="utf-8", errors="replace")
    lang = EXT_TO_LANG.get(target.suffix.lower(), "auto")
    server = args.server.rstrip("/")

    if args.action == "scan":
        print(f"[Sunu Agent] Scan & exécution de {target.name} ({lang}) via {server}...")
        data = post_json(f"{server}/api/ide/scan", {"code": code, "language": lang, "filename": target.name})
        ex = data.get("execution", {})
        flaws = data.get("flaws", [])
        print(f"Exécution ({ex.get('runtime', '?')}) : {'OK' if ex.get('passed') else 'ÉCHEC'}")
        if ex.get("output"):
            print(ex["output"])
        print(f"\nAlertes OWASP ({len(flaws)}) :")
        for f in flaws:
            print(f"  - {target.name}:{f.get('line', 1)} [{f.get('severity')}] {f.get('category')} : {f.get('message')}")
        return 0 if (ex.get("passed") and not flaws) else 2

    print(f"[Sunu Agent] Correction autonome de {target.name} ({lang}) via {server}...")
    data = post_json(
        f"{server}/api/ide/fix",
        {"code": code, "language": lang, "filename": target.name, "include_wolof": args.wolof},
    )
    fixed = data.get("fixed_code", "")
    if not fixed.strip():
        print("[Sunu Agent] Aucune correction retournée.", file=sys.stderr)
        return 1

    if not args.no_backup:
        bak = target.with_suffix(target.suffix + ".bak")
        bak.write_text(code, encoding="utf-8")
        print(f"[Sunu Agent] Sauvegarde créée : {bak.name}")

    target.write_text(fixed, encoding="utf-8")
    print(f"[Sunu Agent] Fichier corrigé avec succès ! (Moteur : {data.get('provider', 'Sunu Agent')})")
    print(f"  Avant : {'OK' if data.get('before_passed') else 'ÉCHEC'} ({len(data.get('before_flaws', []))} alerte(s))")
    print(f"  Après : {'VALIDÉ' if data.get('after_passed') else 'À VÉRIFIER'} ({len(data.get('after_flaws', []))} alerte(s))")
    if data.get("explanation"):
        print("\nExplication :\n" + data["explanation"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
