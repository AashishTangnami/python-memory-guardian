/**
 * Severity adjustment of the static diagnostics: hot lines up, cold lines down, with measured evidence.
 * Findings whose level the project policy set keep that level.
 */
import * as vscode from "vscode";
import { Freshness, ProfileIndex } from "../profile/index";
import { evidence } from "../profile/labels";
import { adjustSeverity, heat } from "../profile/metrics";
import { Thresholds } from "../profile/types";

export interface DiagnosticsContext {
  index: () => ProfileIndex | undefined;
  collection: () => vscode.DiagnosticCollection | undefined;
  thresholds: () => Thresholds;
  docState: (doc: vscode.TextDocument) => Freshness;
  /** New findings arrived for a document. */
  published: (uri: vscode.Uri) => void;
}

interface Site { line: number; character: number; end_line: number; end_character: number }

const HEAT_RANK = { cold: 0, unknown: 1, hot: 2 };

/** True when the project policy set this finding's level (`data.level_source` from the server). */
function levelSetByPolicy(d: vscode.Diagnostic): boolean {
  return (d as { data?: { level_source?: unknown } | null }).data?.level_source === "policy";
}

/**
 * The places a finding can be shown at: its own, then `data.other_sites`, where the server found the
 * same thing and reports it only once (a class without `__slots__` that is created in several loops).
 */
function sites(d: vscode.Diagnostic): vscode.Range[] {
  const others = (d as { data?: { other_sites?: Site[] } | null }).data?.other_sites ?? [];
  return [d.range, ...others.map((s) => new vscode.Range(s.line, s.character, s.end_line, s.end_character))];
}

export class StaticDiagnostics {
  private readonly raw = new Map<string, vscode.Diagnostic[]>();

  constructor(private readonly context: DiagnosticsContext) {}

  /** Called from the language client middleware for every publishDiagnostics. */
  adjust(uri: vscode.Uri, diags: vscode.Diagnostic[]): vscode.Diagnostic[] {
    // Servers publish [] on close; dropping it keeps full refreshes proportional to files with findings.
    if (diags.length) this.raw.set(uri.toString(), diags);
    else this.raw.delete(uri.toString());
    this.context.published(uri);
    const idx = this.context.index();
    if (!idx || !diags.length) return diags;
    const doc = vscode.workspace.textDocuments.find((d) => d.uri.toString() === uri.toString());
    if (!doc || this.context.docState(doc) !== "fresh") return diags;
    const th = this.context.thresholds();
    const measured = (range: vscode.Range) => {
      const ln = range.start.line + 1;
      const e = idx.line(uri.fsPath, ln);
      const h = heat(e, idx.profile.memory_mode, th, idx.insideSampledFunction(uri.fsPath, ln), idx.profile);
      return { range, e, h };
    };
    return diags.map((d) => {
      // The hottest place, then the largest share of the time; the first one on a tie.
      const { range, e, h } = sites(d).map(measured).reduce((best, next) =>
        (HEAT_RANK[next.h] - HEAT_RANK[best.h] || (next.e?.share ?? 0) - (best.e?.share ?? 0)) > 0 ? next : best);
      // A level that the project policy set is the project's decision: the profile adds its
      // evidence to the message but does not raise or lower that severity.
      const severity = levelSetByPolicy(d) ? d.severity : adjustSeverity(d.severity, h) as vscode.DiagnosticSeverity;
      const out = new vscode.Diagnostic(range, evidence(e, h, idx.profile) + d.message, severity);
      out.code = d.code;
      out.source = d.source;
      out.relatedInformation = d.relatedInformation;
      out.tags = d.tags;
      return out;
    });
  }

  /** Re-adjust stored static findings: every file after a profile/setting change, or one edited file. */
  refresh(only?: vscode.Uri): void {
    const coll = this.context.collection();
    if (!coll) return;
    if (only) {
      const diags = this.raw.get(only.toString());
      if (diags) coll.set(only, this.adjust(only, diags));
      return;
    }
    for (const [key, diags] of this.raw) {
      const uri = vscode.Uri.parse(key);
      coll.set(uri, this.adjust(uri, diags));
    }
  }

  forget(key: string): void {
    this.raw.delete(key);
  }
}
