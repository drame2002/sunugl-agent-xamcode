# Intégrer Sunu Agent dans VS Code, IntelliJ IDEA & PyCharm

## 1. Installation dans VS Code (1 minute)
1. Copiez le dossier `vscode-sunu-agent` dans votre dossier d'extensions VS Code :
   - **Windows** : `%USERPROFILE%\.vscode\extensions\sunu-agent-vscode`
   - **Mac / Linux** : `~/.vscode/extensions/sunu-agent-vscode`
2. Redémarrez VS Code.
3. Ouvrez n'importe quel fichier de code (`.py`, `.js`, `.sql`, `.php`, `.c`, `.cpp`, `.java`), faites un **clic droit dans l'éditeur** et choisissez :
   - **Sunu Agent: Corriger le fichier actif** *(corrige directement dans VS Code avec Ctrl+Z possible)*
   - **Sunu Agent: Scanner les bugs & failles OWASP** *(souligne les failles en rouge dans l'onglet Problèmes)*
   - **Sunu Agent: Corriger la sélection**

## 2. Installation dans IntelliJ IDEA / PyCharm / WebStorm / Android Studio (30 secondes)
1. Ouvrez **Settings → Tools → External Tools → `+`**.
2. Remplissez :
   - **Name** : `Sunu Agent Fix`
   - **Program** : `python`
   - **Arguments** : `C:\chemin\vers\intellij-cli\sunu_ide.py fix "$FilePath$"`
   - **Working directory** : `$ProjectFileDir$`
3. Faites un **clic droit sur n'importe quel fichier → External Tools → Sunu Agent Fix** !
   Une sauvegarde `.bak` est créée automatiquement et le fichier est corrigé en place.

## 3. En ligne de commande (Terminal universel)
```bash
python intellij-cli/sunu_ide.py scan mon_script.py
python intellij-cli/sunu_ide.py fix mon_script.py
```
Par défaut, les plugins se connectent à votre serveur Cloud : `https://sunugl-agent-xamcode.onrender.com`.
