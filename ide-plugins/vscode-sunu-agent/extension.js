const vscode = require("vscode");

/** @type {vscode.DiagnosticCollection} */
let diagnosticCollection;
/** @type {vscode.OutputChannel} */
let outputChannel;

function getConfig() {
  const cfg = vscode.workspace.getConfiguration("sunuAgent");
  const rawUrl = cfg.get("serverUrl") || "https://sunugl-agent-xamcode.onrender.com";
  return {
    serverUrl: String(rawUrl).replace(/\/+$/, ""),
    includeWolof: Boolean(cfg.get("includeWolof", false)),
  };
}

function mapLanguageId(langId) {
  const map = {
    python: "python",
    javascript: "javascript",
    typescript: "javascript",
    sql: "sql",
    php: "php",
    java: "java",
    c: "c",
    cpp: "cpp",
  };
  return map[langId] || "auto";
}

function publishDiagnostics(doc, flaws) {
  const diags = (flaws || []).map((f) => {
    const lineIdx = Math.max(0, Math.min(doc.lineCount - 1, (Number(f.line) || 1) - 1));
    const lineRange = doc.lineAt(lineIdx).range;
    const sev =
      String(f.severity || "").toUpperCase() === "CRITIQUE"
        ? vscode.DiagnosticSeverity.Error
        : vscode.DiagnosticSeverity.Warning;
    const d = new vscode.Diagnostic(lineRange, `[Sunu Agent • ${f.category}] ${f.message}`, sev);
    d.source = "Sunu Agent";
    return d;
  });
  diagnosticCollection.set(doc.uri, diags);
}

async function callSunuApi(endpoint, payload) {
  const { serverUrl } = getConfig();
  const res = await fetch(`${serverUrl}${endpoint}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await res.json();
  if (!res.ok) {
    throw new Error(data.error || `Erreur serveur HTTP ${res.status}`);
  }
  return data;
}

async function runScanFile() {
  const editor = vscode.window.activeTextEditor;
  if (!editor) {
    vscode.window.showWarningMessage("Ouvrez d'abord un fichier de code dans VS Code.");
    return;
  }
  const doc = editor.document;
  const code = doc.getText();
  const language = mapLanguageId(doc.languageId);

  await vscode.window.withProgress(
    { location: vscode.ProgressLocation.Notification, title: "Sunu Agent : Scan & Exécution en cours...", cancellable: false },
    async () => {
      try {
        const data = await callSunuApi("/api/ide/scan", {
          code,
          language,
          filename: doc.fileName,
        });
        publishDiagnostics(doc, data.flaws || []);
        outputChannel.clear();
        outputChannel.appendLine(`=== SUNU AGENT • DIAGNOSTIC (${data.language.toUpperCase()}) ===`);
        outputChannel.appendLine(`Exécution (${data.execution.runtime}) : ${data.execution.passed ? "SUCCÈS" : "ÉCHEC"}`);
        outputChannel.appendLine(data.execution.output || "");
        if ((data.flaws || []).length) {
          outputChannel.appendLine(`\nFailles OWASP détectées (${data.flaws.length}) :`);
          data.flaws.forEach((f) => outputChannel.appendLine(`  - Ligne ${f.line} [${f.severity}] ${f.category} : ${f.message}`));
        }
        outputChannel.show(true);
        const count = (data.flaws || []).length;
        if (data.execution.passed && count === 0) {
          vscode.window.showInformationMessage("Sunu Agent : Aucun bug ni faille OWASP détecté !");
        } else {
          vscode.window.showWarningMessage(`Sunu Agent : ${count} alerte(s) OWASP — Exécution : ${data.execution.passed ? "OK" : "ÉCHEC"}.`);
        }
      } catch (err) {
        vscode.window.showErrorMessage(`Sunu Agent : ${err.message}`);
      }
    }
  );
}

async function runFix(selectionOnly) {
  const editor = vscode.window.activeTextEditor;
  if (!editor) {
    vscode.window.showWarningMessage("Ouvrez d'abord un fichier de code dans VS Code.");
    return;
  }
  const doc = editor.document;
  const targetRange = selectionOnly && !editor.selection.isEmpty
    ? editor.selection
    : new vscode.Range(doc.positionAt(0), doc.positionAt(doc.getText().length));
  const code = doc.getText(targetRange);
  if (!code.trim()) {
    vscode.window.showWarningMessage("Le code sélectionné est vide.");
    return;
  }
  const language = mapLanguageId(doc.languageId);
  const { includeWolof } = getConfig();

  await vscode.window.withProgress(
    { location: vscode.ProgressLocation.Notification, title: "Sunu Agent : Analyse, correction & contre-audit...", cancellable: false },
    async () => {
      try {
        const data = await callSunuApi("/api/ide/fix", {
          code,
          language,
          filename: doc.fileName,
          include_wolof: includeWolof,
        });
        if (!data.fixed_code) {
          vscode.window.showWarningMessage("Sunu Agent n'a renvoyé aucune modification.");
          return;
        }
        await editor.edit((editBuilder) => {
          editBuilder.replace(targetRange, data.fixed_code);
        });
        publishDiagnostics(doc, data.after_flaws || []);
        outputChannel.clear();
        outputChannel.appendLine(`=== SUNU AGENT • CORRECTION APPLIQUÉE (${data.language.toUpperCase()}) ===`);
        outputChannel.appendLine(`Moteur IA : ${data.provider}`);
        outputChannel.appendLine(`Avant : ${data.before_passed ? "OK" : "ÉCHEC"} (${(data.before_flaws || []).length} alerte(s))`);
        outputChannel.appendLine(`Après : ${data.after_passed ? "VALIDÉ ✓" : "À VÉRIFIER"} (${(data.after_flaws || []).length} alerte(s))`);
        outputChannel.appendLine(`\nExplication :\n${data.explanation || ""}`);
        outputChannel.show(true);
        vscode.window.showInformationMessage(
          `Sunu Agent : Code corrigé directement dans l'éditeur (Ctrl+Z pour annuler).`
        );
      } catch (err) {
        vscode.window.showErrorMessage(`Sunu Agent : ${err.message}`);
      }
    }
  );
}

function activate(context) {
  diagnosticCollection = vscode.languages.createDiagnosticCollection("sunu-agent");
  outputChannel = vscode.window.createOutputChannel("Sunu Agent");
  context.subscriptions.push(
    diagnosticCollection,
    outputChannel,
    vscode.commands.registerCommand("sunuAgent.scanFile", runScanFile),
    vscode.commands.registerCommand("sunuAgent.fixFile", () => runFix(false)),
    vscode.commands.registerCommand("sunuAgent.fixSelection", () => runFix(true))
  );
}

function deactivate() {
  if (diagnosticCollection) diagnosticCollection.dispose();
}

module.exports = { activate, deactivate };
