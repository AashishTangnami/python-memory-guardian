/** Read editor and disk evidence for a run at the time its summary is written. */
import * as fs from "fs";
import * as vscode from "vscode";
import type { Freshness, ProfileIndex } from "../profile/index";
import type { StaticFinding, SummaryInputs } from "../summary/summary";

const severity = ["error", "warning", "information", "hint"] as const;

function staticFinding(d: vscode.Diagnostic): StaticFinding {
  return {
    line: d.range.start.line + 1,
    code: String(typeof d.code === "object" ? d.code.value : d.code ?? ""),
    severity: severity[d.severity] ?? "hint",
    message: d.message,
  };
}

/** Only the displayed index can reuse the editor's per-version freshness cache. */
export function summarySources(index: ProfileIndex, collection: vscode.DiagnosticCollection | undefined,
                               cachedState?: (doc: vscode.TextDocument) => Freshness) {
  const freshness: SummaryInputs["freshness"] = {};
  const staticDiagnostics: SummaryInputs["staticDiagnostics"] = {};
  for (const file of Object.keys(index.profile.files)) {
    const uri = vscode.Uri.file(file);
    const doc = vscode.workspace.textDocuments.find(d => d.uri.toString() === uri.toString());
    if (doc) {
      const state = cachedState ? cachedState(doc) : index.state(file, doc.getText());
      freshness[file] = state === "fresh" ? "fresh" : "stale";
      // An open file with no findings still counts as analyzed.
      staticDiagnostics[file] = (collection?.get(uri) ?? []).map(staticFinding);
    } else {
      try {
        const text = fs.readFileSync(file, "utf8").replace(/^\uFEFF/, "");
        freshness[file] = index.state(file, text) === "fresh" ? "fresh" : "stale";
      } catch { freshness[file] = "unverified"; }
    }
  }
  return { freshness, staticDiagnostics };
}
