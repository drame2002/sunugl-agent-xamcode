"""Interface en ligne de commande (CLI) interactive pour SunuDebug AI."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from sunudebug.agent import DEFAULT_MODEL, SUPPORTED_MODELS, SunuDebugAgent
from sunudebug.env_loader import load_dotenv_file
from sunudebug.scenarios import SCENARIOS, prepare_scenario_workspace

BASE_DIR = Path(__file__).resolve().parent


def print_cli_event(ev: dict) -> None:
    etype = ev.get("type")
    if etype == "agent_start":
        print(f"\n[SunuDebug] Modèle : {ev['model']} | Dossier : {ev['workspace']}")
    elif etype == "thinking":
        print(f"  [Raisonnement] {ev['summary']}")
    elif etype == "tool_call":
        pnum = ev.get("pass_number", 1)
        print(f"  [Passe #{pnum} | Outil #{ev['step_index']}] -> {ev['name']}({ev['arguments']})")
    elif etype == "audit_pass_start":
        print(f"\n  >>> [CONTRE-AUDIT PASSE #{ev['pass_number']}] {ev['reason']}")
    elif etype == "security_scan":
        if ev.get("clean"):
            print("  [Audit AST/OWASP] SAIN (0 faille statique détectée)")
        else:
            print(f"  [Audit AST/OWASP] {ev.get('findings_count')} faille(s) détectée(s) :")
            for f in ev.get("findings", []):
                print(f"    - [{f['severity']}] {f['filepath']}:{f['line']} -> {f['message']}")
    elif etype == "test_run":
        status = "SUCCÈS (VERT)" if ev.get("passed") else "ÉCHEC (ROUGE)"
        print(f"  [Tests Unitaires] Statut : {status}")
    elif etype == "code_diff":
        print(f"  [Patch Appliqué] {ev['filepath']} — {ev['explanation']}")
        for line in (ev.get("diff") or "").splitlines():
            print(f"    {line}")


def main() -> None:
    load_dotenv_file(BASE_DIR / ".env")

    parser = argparse.ArgumentParser(
        description="SunuDebug AI CLI — Agent Auto-Debugger & Tuteur Génie Logiciel"
    )
    parser.add_argument(
        "--scenario",
        choices=list(SCENARIOS.keys()),
        default="tontine_mobile_money",
        help="Scénario de démo intégré à charger (si --workspace n'est pas fourni).",
    )
    parser.add_argument(
        "--workspace",
        type=str,
        default=None,
        help="Chemin d'un dossier projet Python personnalisé à débugger.",
    )
    parser.add_argument(
        "--model",
        choices=SUPPORTED_MODELS,
        default=DEFAULT_MODEL,
        help=f"Modèle Gemini à utiliser (défaut: {DEFAULT_MODEL}).",
    )
    parser.add_argument(
        "--once",
        type=str,
        default=None,
        help="Exécute une seule instruction puis quitte (mode non-interactif).",
    )
    args = parser.parse_args()

    if args.workspace:
        ws_path = Path(args.workspace).expanduser().resolve()
        if not ws_path.is_dir():
            print(f"Erreur : Le dossier '{ws_path}' n'existe pas.", file=sys.stderr)
            sys.exit(1)
        default_prompt = (
            "Inspecte ce projet, lance les tests unitaires, corrige les bugs et explique tes correctifs."
        )
    else:
        ws_path = prepare_scenario_workspace(BASE_DIR, args.scenario)
        default_prompt = SCENARIOS[args.scenario]["default_prompt"]

    agent = SunuDebugAgent(workspace_dir=ws_path, model=args.model)

    if args.once:
        res = agent.run(args.once, on_event=print_cli_event)
        print("\n" + "=" * 68)
        print(res["output_text"])
        print("=" * 68)
        return

    print("=" * 68)
    print("  SUNUDEBUG AI (Mode Terminal CLI)")
    print(f"  Projet actif : {ws_path}")
    print("  Commandes : 'auto' (lancer le debug complet), 'test' (lancer unittest), 'quit'")
    print("=" * 68)

    while True:
        try:
            user_in = input("\nToi (tape 'auto' pour débugger automatiquement) > ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nÀ bientôt !")
            break

        if not user_in:
            continue
        if user_in.lower() in ("quit", "exit", "q"):
            break
        if user_in.lower() == "test":
            res = agent.toolbox.run_tests_or_script("unittest")
            print(res["output"])
            continue

        prompt = default_prompt if user_in.lower() == "auto" else user_in
        try:
            result = agent.run(prompt, on_event=print_cli_event)
            print("\n" + "-" * 68)
            print(result["output_text"])
            print("-" * 68)
        except Exception as exc:
            print(f"\n[Erreur] {exc}")


if __name__ == "__main__":
    main()
