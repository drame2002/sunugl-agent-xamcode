"""Outils d'inspection, d'exécution de tests et de correction de code pour SunuDebug AI."""

from __future__ import annotations

import ast
import difflib
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any

IGNORED_DIRS = {
    ".git",
    "__pycache__",
    ".pytest_cache",
    "node_modules",
    ".venv",
    "venv",
    ".mypy_cache",
}

TEXT_EXTENSIONS = {
    ".py",
    ".js",
    ".ts",
    ".tsx",
    ".jsx",
    ".html",
    ".css",
    ".json",
    ".sql",
    ".md",
    ".txt",
    ".yml",
    ".yaml",
    ".toml",
}


class WorkspaceToolbox:
    """Boîte à outils confinée au dossier cible à débugger."""

    def __init__(self, workspace_dir: str | Path, protect_tests: bool = True) -> None:
        self.workspace_root = Path(workspace_dir).resolve()
        self.workspace_root.mkdir(parents=True, exist_ok=True)
        self.protect_tests = protect_tests
        self.applied_patches: list[dict[str, Any]] = []

    @staticmethod
    def is_protected_test_file(rel_path: str) -> bool:
        """Retourne True si le chemin désigne un fichier de test unitaire protégé contre la triche."""
        p = Path(rel_path.replace("\\", "/"))
        name = p.name.lower()
        parent_parts = [part.lower() for part in p.parts[:-1]]
        return (
            name.startswith("test_")
            or name.endswith("_test.py")
            or name == "conftest.py"
            or "tests" in parent_parts
        )

    def set_workspace(self, workspace_dir: str | Path) -> None:
        self.workspace_root = Path(workspace_dir).resolve()
        self.workspace_root.mkdir(parents=True, exist_ok=True)
        self.applied_patches.clear()

    def _resolve_safe_path(self, relative_path: str) -> Path:
        candidate = (self.workspace_root / relative_path).resolve()
        if not candidate.is_relative_to(self.workspace_root):
            raise ValueError(
                f"Accès refusé : '{relative_path}' sort du dossier projet autorisé."
            )
        return candidate

    # ------------------------------------------------------------------
    # Outil 1 : Lister les fichiers du projet
    # ------------------------------------------------------------------
    def list_project_files(self, subpath: str = ".") -> dict[str, Any]:
        target = self._resolve_safe_path(subpath)
        if not target.exists():
            return {"error": f"Le dossier '{subpath}' n'existe pas."}

        files: list[dict[str, Any]] = []
        for root, dirs, filenames in os.walk(target):
            dirs[:] = [d for d in sorted(dirs) if d not in IGNORED_DIRS]
            for fname in sorted(filenames):
                fpath = Path(root) / fname
                rel = fpath.relative_to(self.workspace_root).as_posix()
                files.append(
                    {
                        "path": rel,
                        "size_bytes": fpath.stat().st_size,
                    }
                )
        return {
            "workspace": str(self.workspace_root),
            "file_count": len(files),
            "files": files,
        }

    # ------------------------------------------------------------------
    # Outil 2 : Lire un fichier de code
    # ------------------------------------------------------------------
    def read_code_file(
        self, filepath: str, start_line: int = 1, end_line: int = 300
    ) -> dict[str, Any]:
        path = self._resolve_safe_path(filepath)
        if not path.is_file():
            return {"error": f"Fichier introuvable : '{filepath}'"}

        content = path.read_text(encoding="utf-8", errors="replace")
        lines = content.splitlines()
        start = max(1, int(start_line))
        end = min(len(lines), max(start, int(end_line)))

        numbered = "\n".join(
            f"{idx:4d} | {lines[idx - 1]}" for idx in range(start, end + 1)
        )
        return {
            "filepath": filepath,
            "total_lines": len(lines),
            "showing_lines": f"{start}-{end}",
            "numbered_view": numbered,
            "raw_excerpt": "\n".join(lines[start - 1 : end]),
        }

    # ------------------------------------------------------------------
    # Outil 3 : Rechercher un motif dans le projet
    # ------------------------------------------------------------------
    def search_in_code(self, pattern: str) -> dict[str, Any]:
        matches: list[dict[str, Any]] = []
        try:
            regex = re.compile(pattern, re.IGNORECASE)
        except re.error:
            regex = re.compile(re.escape(pattern), re.IGNORECASE)

        for root, dirs, filenames in os.walk(self.workspace_root):
            dirs[:] = [d for d in sorted(dirs) if d not in IGNORED_DIRS]
            for fname in sorted(filenames):
                fpath = Path(root) / fname
                if fpath.suffix.lower() not in TEXT_EXTENSIONS:
                    continue
                rel = fpath.relative_to(self.workspace_root).as_posix()
                text = fpath.read_text(encoding="utf-8", errors="replace")
                for line_no, line in enumerate(text.splitlines(), start=1):
                    if regex.search(line):
                        matches.append(
                            {
                                "filepath": rel,
                                "line": line_no,
                                "text": line.strip(),
                            }
                        )
                        if len(matches) >= 60:
                            return {"pattern": pattern, "matches": matches, "truncated": True}
        return {"pattern": pattern, "matches": matches, "truncated": False}

    # ------------------------------------------------------------------
    # Outil 4 : Exécuter les tests unitaires ou un script (Liste blanche + purge secrets)
    # ------------------------------------------------------------------
    def run_tests_or_script(self, command: str = "unittest") -> dict[str, Any]:
        cmd_str = (command or "unittest").strip()
        py_exe = sys.executable

        # Liste blanche stricte : uniquement unittest, pytest ou un fichier .py du workspace (pas de -c ni shell externe)
        if cmd_str in ("unittest", "test", "tests"):
            args = [py_exe, "-m", "unittest", "discover", "-v"]
        elif cmd_str == "pytest" or cmd_str.startswith("pytest "):
            rest = cmd_str[6:].strip()
            extra = shlex.split(rest, posix=(os.name != "nt")) if rest else ["-v"]
            if any(tok in ("-c", "--rootdir") for tok in extra):
                return {
                    "command": cmd_str,
                    "exit_code": -1,
                    "passed": False,
                    "output": "Sécurité Sandbox : Option pytest non autorisée.",
                }
            args = [py_exe, "-m", "pytest"] + extra
        elif cmd_str.startswith(("python3 ", "python ", "py ")):
            rest = cmd_str.split(" ", 1)[1]
            tokens = [
                t[1:-1] if len(t) >= 2 and t[0] == t[-1] and t[0] in ('"', "'") else t
                for t in shlex.split(rest, posix=(os.name != "nt"))
            ]
            if not tokens:
                args = [py_exe, "-m", "unittest", "discover", "-v"]
            elif tokens[0] == "-m" and len(tokens) >= 2 and tokens[1] in ("unittest", "pytest"):
                args = [py_exe] + tokens
            elif tokens[0].startswith("-"):
                return {
                    "command": cmd_str,
                    "exit_code": -1,
                    "passed": False,
                    "output": (
                        "Sécurité Sandbox : Les options comme 'python -c' sont bloquées "
                        "pour empêcher l'exécution arbitraire hors fichiers du projet."
                    ),
                }
            else:
                # Vérifie que le script .py cible est bien confiné dans workspace_root
                script_path = self._resolve_safe_path(tokens[0])
                if script_path.suffix.lower() != ".py":
                    return {
                        "command": cmd_str,
                        "exit_code": -1,
                        "passed": False,
                        "output": "Sécurité Sandbox : Seuls les scripts Python (.py) du projet sont autorisés.",
                    }
                args = [py_exe, str(script_path)] + tokens[1:]
        else:
            return {
                "command": cmd_str,
                "exit_code": -1,
                "passed": False,
                "output": (
                    "Sécurité Sandbox : Commande externe refusée. Utilisez uniquement "
                    "'unittest', 'pytest' ou 'python <fichier.py>'."
                ),
            }

        # Purge stricte des clés API / secrets de l'environnement du sous-processus !
        secret_env_pattern = re.compile(r"(API_KEY|SECRET|TOKEN|PASSWORD)", re.IGNORECASE)
        env = {
            k: v
            for k, v in os.environ.items()
            if not secret_env_pattern.search(k)
        }
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONPATH"] = str(self.workspace_root)

        try:
            proc = subprocess.run(
                args,
                cwd=str(self.workspace_root),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=25,
                env=env,
            )
            combined = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
            if len(combined) > 6000:
                combined = combined[:6000] + "\n... [sortie tronquée]"
            return {
                "command": " ".join(args),
                "exit_code": proc.returncode,
                "passed": proc.returncode == 0,
                "output": combined,
            }
        except subprocess.TimeoutExpired:
            return {
                "command": cmd_str,
                "exit_code": -1,
                "passed": False,
                "output": "Erreur : Temps d'exécution dépassé (timeout de 25s — possible boucle infinie).",
            }
        except Exception as exc:
            return {
                "command": cmd_str,
                "exit_code": -1,
                "passed": False,
                "output": f"Erreur lors du lancement de la commande : {exc}",
            }

    # ------------------------------------------------------------------
    # Outil 5 : Appliquer un correctif ciblé avec génération de Diff
    # ------------------------------------------------------------------
    def apply_code_fix(
        self, filepath: str, old_code: str, new_code: str, explanation: str
    ) -> dict[str, Any]:
        path = self._resolve_safe_path(filepath)
        rel_norm = path.relative_to(self.workspace_root).as_posix()

        if self.protect_tests and self.is_protected_test_file(rel_norm):
            return {
                "success": False,
                "blocked_by_guard": True,
                "error": (
                    f"SÉCURITÉ ANTI-TRICHE : La modification du fichier de test '{rel_norm}' est "
                    "bloquée matériellement par la boîte à outils. Corrige uniquement le code applicatif."
                ),
            }

        if not path.is_file():
            return {"error": f"Fichier introuvable : '{filepath}'"}

        original = path.read_text(encoding="utf-8", errors="replace")
        normalized_original = original.replace("\r\n", "\n")
        normalized_old = old_code.replace("\r\n", "\n")
        normalized_new = new_code.replace("\r\n", "\n")

        if normalized_old not in normalized_original:
            return {
                "success": False,
                "error": (
                    "Le bloc 'old_code' ne correspond pas exactement au fichier actuel. "
                    "Relis le fichier avec read_code_file (utilise raw_excerpt sans les numéros de ligne)."
                ),
            }

        count = normalized_original.count(normalized_old)
        if count > 1:
            return {
                "success": False,
                "error": (
                    f"Le bloc 'old_code' apparaît {count} fois dans '{filepath}'. "
                    "Inclus 2 ou 3 lignes de contexte supplémentaires pour le rendre unique."
                ),
            }

        updated = normalized_original.replace(normalized_old, normalized_new, 1)
        path.write_text(updated, encoding="utf-8")

        diff_lines = list(
            difflib.unified_diff(
                normalized_original.splitlines(),
                updated.splitlines(),
                fromfile=f"a/{filepath}",
                tofile=f"b/{filepath}",
                lineterm="",
            )
        )
        diff_text = "\n".join(diff_lines)

        patch_record = {
            "filepath": filepath,
            "explanation": explanation,
            "diff": diff_text,
        }
        self.applied_patches.append(patch_record)

        return {
            "success": True,
            "filepath": filepath,
            "explanation": explanation,
            "diff": diff_text,
        }

    # ------------------------------------------------------------------
    # Outil 5b : Écrire un NOUVEAU fichier de test unitaire (mode TDD Défi Jury)
    # ------------------------------------------------------------------
    def write_test_file(self, filename: str, content: str) -> dict[str, Any]:
        """Permet à l'agent de créer un nouveau fichier test_*.py pour prouver un bug avant de le corriger."""
        path = self._resolve_safe_path(filename)
        if not path.name.startswith("test_") or path.suffix != ".py" or path.exists():
            return {
                "success": False,
                "error": "Seul un nouveau fichier test_*.py (qui n'existe pas encore) est autorisé.",
            }
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content.replace("\r\n", "\n"), encoding="utf-8")
        return {
            "success": True,
            "filepath": path.relative_to(self.workspace_root).as_posix(),
        }

    # ------------------------------------------------------------------
    # Outil 6 : Scanner statique AST & Sécurité OWASP
    # ------------------------------------------------------------------
    def scan_security_and_quality(self, subpath: str = ".") -> dict[str, Any]:
        """Analyse statiquement tous les fichiers Python (AST + règles OWASP) pour détecter d'autres failles."""
        target = self._resolve_safe_path(subpath)
        if not target.exists():
            return {"error": f"Dossier introuvable : '{subpath}'"}

        findings: list[dict[str, Any]] = []
        scanned_files: list[str] = []
        sql_keywords_re = re.compile(
            r"\b(SELECT|INSERT\s+INTO|UPDATE\s+\w+\s+SET|DELETE\s+FROM|DROP\s+TABLE)\b",
            re.IGNORECASE,
        )
        secret_name_re = re.compile(
            r"(password|passwd|secret|api_key|apikey|access_token|private_key)",
            re.IGNORECASE,
        )

        for root, dirs, filenames in os.walk(target):
            dirs[:] = [d for d in sorted(dirs) if d not in IGNORED_DIRS]
            for fname in sorted(filenames):
                fpath = Path(root) / fname
                if fpath.suffix.lower() != ".py":
                    continue
                rel = fpath.relative_to(self.workspace_root).as_posix()
                scanned_files.append(rel)
                source = fpath.read_text(encoding="utf-8", errors="replace")

                try:
                    tree = ast.parse(source, filename=rel)
                except SyntaxError as syn_err:
                    findings.append(
                        {
                            "severity": "CRITIQUE",
                            "category": "SyntaxError",
                            "filepath": rel,
                            "line": syn_err.lineno or 1,
                            "message": f"Erreur de syntaxe Python : {syn_err.msg}",
                        }
                    )
                    continue

                is_test_file = fname.startswith("test_") or fname.endswith("_test.py")

                for node in ast.walk(tree):
                    # 1. Arguments par défaut mutables (list, dict, set)
                    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        defaults = list(node.args.defaults) + [
                            d for d in node.args.kw_defaults if d is not None
                        ]
                        for d in defaults:
                            if isinstance(d, (ast.List, ast.Dict, ast.Set)):
                                findings.append(
                                    {
                                        "severity": "HAUTE",
                                        "category": "Piège Mémoire Python",
                                        "filepath": rel,
                                        "line": node.lineno,
                                        "message": (
                                            f"Fonction '{node.name}' utilise un argument par défaut mutable "
                                            "(list/dict/set partagé entre tous les appels). Utiliser None par défaut."
                                        ),
                                    }
                                )

                    # 2. Injection SQL via f-string ou concaténation
                    if isinstance(node, ast.JoinedStr):
                        literal_parts = " ".join(
                            c.value
                            for c in node.values
                            if isinstance(c, ast.Constant) and isinstance(c.value, str)
                        )
                        if sql_keywords_re.search(literal_parts):
                            findings.append(
                                {
                                    "severity": "CRITIQUE",
                                    "category": "Sécurité OWASP (Injection SQL)",
                                    "filepath": rel,
                                    "line": node.lineno,
                                    "message": (
                                        "Requête SQL construite avec une f-string dynamique. "
                                        "Utiliser une requête paramétrée ('?' + tuple de paramètres)."
                                    ),
                                }
                            )

                    if isinstance(node, ast.BinOp) and isinstance(
                        node.op, (ast.Add, ast.Mod)
                    ):
                        if (
                            isinstance(node.left, ast.Constant)
                            and isinstance(node.left.value, str)
                            and sql_keywords_re.search(node.left.value)
                        ):
                            findings.append(
                                {
                                    "severity": "CRITIQUE",
                                    "category": "Sécurité OWASP (Injection SQL)",
                                    "filepath": rel,
                                    "line": node.lineno,
                                    "message": "Requête SQL construite par concaténation (+ ou %). Utiliser des paramètres SQL.",
                                }
                            )

                    # 3. Exécution dynamique dangereuse (eval / exec / shell=True)
                    if isinstance(node, ast.Call):
                        if isinstance(node.func, ast.Name) and node.func.id in (
                            "eval",
                            "exec",
                        ):
                            findings.append(
                                {
                                    "severity": "CRITIQUE",
                                    "category": "Sécurité OWASP (Exécution de code)",
                                    "filepath": rel,
                                    "line": node.lineno,
                                    "message": f"Appel dangereux à '{node.func.id}()' détecté.",
                                }
                            )
                        for kw in node.keywords:
                            if (
                                kw.arg == "shell"
                                and isinstance(kw.value, ast.Constant)
                                and kw.value.value is True
                            ):
                                findings.append(
                                    {
                                        "severity": "HAUTE",
                                        "category": "Sécurité OWASP (Injection Shell)",
                                        "filepath": rel,
                                        "line": node.lineno,
                                        "message": "Appel subprocess avec shell=True détecté.",
                                    }
                                )

                    # 4. Exceptions silencieuses (except nu ou pass)
                    if isinstance(node, ast.ExceptHandler):
                        if node.type is None:
                            findings.append(
                                {
                                    "severity": "MOYENNE",
                                    "category": "Qualité Génie Logiciel",
                                    "filepath": rel,
                                    "line": node.lineno,
                                    "message": "Clause 'except:' nue sans type d'exception précis.",
                                }
                            )
                        elif len(node.body) == 1 and isinstance(node.body[0], ast.Pass):
                            findings.append(
                                {
                                    "severity": "MOYENNE",
                                    "category": "Qualité Génie Logiciel",
                                    "filepath": rel,
                                    "line": node.lineno,
                                    "message": "Exception avalée silencieusement ('except ...: pass').",
                                }
                            )

                    # 5. Secrets codés en dur (hors fichiers de test)
                    if not is_test_file and isinstance(node, ast.Assign):
                        for t in node.targets:
                            if (
                                isinstance(t, ast.Name)
                                and secret_name_re.search(t.id)
                                and isinstance(node.value, ast.Constant)
                                and isinstance(node.value.value, str)
                                and len(node.value.value) >= 6
                            ):
                                findings.append(
                                    {
                                        "severity": "HAUTE",
                                        "category": "Sécurité OWASP (Secret en dur)",
                                        "filepath": rel,
                                        "line": node.lineno,
                                        "message": f"Secret ou mot de passe potentiel codé en dur dans '{t.id}'.",
                                    }
                                )

                    # 6 & 7. Analyses intra-fonctions : Division par len(...) sans garde & Regex rigide sur paramètre brut
                    if not is_test_file and isinstance(
                        node, (ast.FunctionDef, ast.AsyncFunctionDef)
                    ):
                        self._scan_function_logic_flaws(node, rel, findings)

        return {
            "clean": len(findings) == 0,
            "files_scanned": scanned_files,
            "findings_count": len(findings),
            "findings": findings,
        }

    @staticmethod
    def _extract_len_arg_name(expr: ast.AST) -> str | None:
        """Si expr contient un appel len(var), retourne le nom 'var'."""
        for sub in ast.walk(expr):
            if (
                isinstance(sub, ast.Call)
                and isinstance(sub.func, ast.Name)
                and sub.func.id == "len"
                and len(sub.args) == 1
                and isinstance(sub.args[0], ast.Name)
            ):
                return sub.args[0].id
        return None

    def _scan_function_logic_flaws(
        self,
        func_node: ast.FunctionDef | ast.AsyncFunctionDef,
        rel_filepath: str,
        findings: list[dict[str, Any]],
    ) -> None:
        """Détecte les divisions par len(x) non protégées et les regex rigides sur paramètres bruts non nettoyés."""
        param_names = {arg.arg for arg in func_node.args.args}
        param_names.update(arg.arg for arg in func_node.args.kwonlyargs)

        # Variables testées dans une condition if (avec la première ligne où la garde apparaît)
        guarded_var_lines: dict[str, int] = {}
        has_zero_div_try = False
        ifexp_nodes: set[int] = set()

        for sub in ast.walk(func_node):
            if isinstance(sub, ast.If):
                for name_node in ast.walk(sub.test):
                    if isinstance(name_node, ast.Name):
                        prev = guarded_var_lines.get(name_node.id, 10**9)
                        guarded_var_lines[name_node.id] = min(prev, sub.lineno)
            elif isinstance(sub, ast.IfExp):
                for inner in ast.walk(sub):
                    ifexp_nodes.add(id(inner))
            elif isinstance(sub, ast.Try):
                for handler in sub.handlers:
                    if handler.type is None:
                        has_zero_div_try = True
                    elif isinstance(handler.type, ast.Name) and handler.type.id in (
                        "ZeroDivisionError",
                        "ArithmeticError",
                        "Exception",
                    ):
                        has_zero_div_try = True

        # Suivi séquentiel des réassignations de variables (ex: nettoyage telephone = re.sub(...))
        assigned_lines: dict[str, int] = {}
        for sub in ast.walk(func_node):
            if isinstance(sub, ast.Assign):
                for t in sub.targets:
                    if isinstance(t, ast.Name):
                        prev = assigned_lines.get(t.id, 10**9)
                        assigned_lines[t.id] = min(prev, sub.lineno)
            elif isinstance(sub, ast.AnnAssign) and isinstance(sub.target, ast.Name):
                prev = assigned_lines.get(sub.target.id, 10**9)
                assigned_lines[sub.target.id] = min(prev, sub.lineno)

        for sub in ast.walk(func_node):
            # Règle 6 : Division par 0 littéral ou par len(x) sans garde située AVANT la division
            if isinstance(sub, ast.BinOp) and isinstance(
                sub.op, (ast.Div, ast.FloorDiv, ast.Mod)
            ):
                if (
                    isinstance(sub.right, ast.Constant)
                    and isinstance(sub.right.value, (int, float))
                    and sub.right.value == 0
                    and not has_zero_div_try
                ):
                    findings.append(
                        {
                            "severity": "CRITIQUE",
                            "category": "Robustesse (ZeroDivisionError)",
                            "filepath": rel_filepath,
                            "line": sub.lineno,
                            "message": f"Division directe par zéro détectée dans '{func_node.name}()'.",
                        }
                    )
                    continue

                len_var = self._extract_len_arg_name(sub.right)
                is_guarded_before = guarded_var_lines.get(len_var or "", 10**9) <= sub.lineno
                if (
                    len_var
                    and not has_zero_div_try
                    and id(sub) not in ifexp_nodes
                    and not is_guarded_before
                ):
                    findings.append(
                        {
                            "severity": "HAUTE",
                            "category": "Robustesse (ZeroDivisionError)",
                            "filepath": rel_filepath,
                            "line": sub.lineno,
                            "message": (
                                f"Division par 'len({len_var})' dans '{func_node.name}()' sans vérifier "
                                f"au préalable si '{len_var}' est vide."
                            ),
                        }
                    )

            # Règle 7 : Validation re.match / re.fullmatch directe sur paramètre brut sans nettoyage espaces/tirets
            if (
                isinstance(sub, ast.Call)
                and isinstance(sub.func, ast.Attribute)
                and isinstance(sub.func.value, ast.Name)
                and sub.func.value.id == "re"
                and sub.func.attr in ("match", "fullmatch")
                and len(sub.args) >= 2
            ):
                pattern_arg, target_arg = sub.args[0], sub.args[1]
                if (
                    isinstance(target_arg, ast.Name)
                    and target_arg.id in param_names
                    and assigned_lines.get(target_arg.id, 10**9) >= sub.lineno
                    and isinstance(pattern_arg, ast.Constant)
                    and isinstance(pattern_arg.value, str)
                ):
                    pat = pattern_arg.value
                    allows_separators = (
                        "\\s" in pat or " " in pat or "-" in pat or "\\+" in pat
                    )
                    if "\\d" in pat and not allows_separators:
                        findings.append(
                            {
                                "severity": "MOYENNE",
                                "category": "Validation d'Entrée (Regex Rigide)",
                                "filepath": rel_filepath,
                                "line": sub.lineno,
                                "message": (
                                    f"Validation regex stricte sur le paramètre brut '{target_arg.id}' dans "
                                    f"'{func_node.name}()' sans normaliser les espaces, tirets ou indicatifs (+221)."
                                ),
                            }
                        )


TOOLS_SCHEMA: list[dict[str, Any]] = [
    {
        "type": "function",
        "name": "list_project_files",
        "description": "Liste tous les fichiers présents dans le dossier du projet à débugger.",
        "parameters": {
            "type": "object",
            "properties": {
                "subpath": {
                    "type": "string",
                    "description": "Sous-dossier relatif à inspecter (par défaut '.').",
                }
            },
            "required": [],
        },
    },
    {
        "type": "function",
        "name": "read_code_file",
        "description": "Lit le contenu d'un fichier du projet avec numérotation des lignes.",
        "parameters": {
            "type": "object",
            "properties": {
                "filepath": {
                    "type": "string",
                    "description": "Chemin relatif du fichier à lire (ex: 'tontine.py').",
                },
                "start_line": {
                    "type": "integer",
                    "description": "Première ligne à lire (commence à 1).",
                },
                "end_line": {
                    "type": "integer",
                    "description": "Dernière ligne à lire (par défaut 300).",
                },
            },
            "required": ["filepath"],
        },
    },
    {
        "type": "function",
        "name": "search_in_code",
        "description": "Recherche un texte ou une expression régulière dans tous les fichiers du projet.",
        "parameters": {
            "type": "object",
            "properties": {
                "pattern": {
                    "type": "string",
                    "description": "Mot-clé ou expression régulière à chercher.",
                }
            },
            "required": ["pattern"],
        },
    },
    {
        "type": "function",
        "name": "run_tests_or_script",
        "description": (
            "Exécute la suite de tests unitaires (par défaut 'unittest') ou une commande Python "
            "(ex: 'python -m unittest -v' ou 'python mon_script.py') et retourne le code de sortie et les logs."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "command": {
                    "type": "string",
                    "description": "Commande à lancer, ex: 'unittest' ou 'python -m unittest discover -v'.",
                }
            },
            "required": [],
        },
    },
    {
        "type": "function",
        "name": "apply_code_fix",
        "description": (
            "Corrige un fichier en remplaçant exactement 'old_code' par 'new_code'. "
            "Attention : 'old_code' ne doit PAS contenir les préfixes de numéros de lignes ('   1 | ')."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "filepath": {
                    "type": "string",
                    "description": "Chemin relatif du fichier à modifier.",
                },
                "old_code": {
                    "type": "string",
                    "description": "Code source exact existant à remplacer (sans numéros de lignes).",
                },
                "new_code": {
                    "type": "string",
                    "description": "Nouveau code corrigé qui remplace old_code.",
                },
                "explanation": {
                    "type": "string",
                    "description": "Résumé clair en 1 phrase du bug corrigé par ce patch.",
                },
            },
            "required": ["filepath", "old_code", "new_code", "explanation"],
        },
    },
    {
        "type": "function",
        "name": "write_test_file",
        "description": (
            "Crée un NOUVEAU fichier de test unitaire (test_*.py uniquement, sans jamais écraser un test existant) "
            "pour reproduire et prouver un bug avant d'appliquer le correctif (méthodologie TDD)."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "filename": {
                    "type": "string",
                    "description": "Nom du nouveau fichier de test (doit commencer par test_ et finir par .py).",
                },
                "content": {
                    "type": "string",
                    "description": "Contenu complet du fichier de tests unitaires unittest.",
                },
            },
            "required": ["filename", "content"],
        },
    },
    {
        "type": "function",
        "name": "scan_security_and_quality",
        "description": (
            "Lance un audit statique AST & sécurité OWASP sur tout le projet Python pour "
            "vérifier s'il reste des failles (Injection SQL, arguments mutables par défaut, "
            "erreurs de syntaxe, eval/exec, secrets en dur, exceptions silencieuses)."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "subpath": {
                    "type": "string",
                    "description": "Sous-dossier relatif à scanner (par défaut '.').",
                }
            },
            "required": [],
        },
    },
]
