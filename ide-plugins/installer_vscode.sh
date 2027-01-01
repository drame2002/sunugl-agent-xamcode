#!/usr/bin/env bash
set -e
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
echo "=== Installation de Sunu Agent dans VS Code ==="
code --install-extension "$SCRIPT_DIR/SunuAgent_VSCode_1.0.0.vsix" --force
echo "Succes ! Redemarrez VS Code puis faites un clic droit dans votre code."
