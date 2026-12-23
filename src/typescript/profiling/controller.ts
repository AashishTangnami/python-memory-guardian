/**
 * Runtime profile integration: runs src/python/pmg_profile.py, watches
 * .pmg/profile.json, and shows measured data in the editor:
 *   - end-of-line labels (time split, memory) and per-function totals
 *   - a "runtime" diagnostic collection for measured leaks
 *   - severity adjustment of the static diagnostics (hot up, cold down)
 * Profiles are ignored for any file whose text changed since profiling.
 *
 * The controller owns the displayed profile and document freshness. SummaryWriter
 * tracks the last run separately, even when the user opens a different report.
 */
import * as fs from "fs";
import * as path from "path";
import * as vscode from "vscode";
import { ContainerConfig, remapProfileKeys, toLocal } from "../container/paths";
import { Freshness, ProfileIndex, textHash } from "../profile/index";
import { parseProfile } from "../profile/parse";
import { Thresholds } from "../profile/types";
import { GuardianReport } from "../report/view";
import { SummaryContext, SummaryWriter } from "../summary/writer";
import { Annotations } from "./annotations";
import { baselineDir, saveBaseline } from "./baselines";
import { StaticDiagnostics } from "./diagnostics";
import { runProfiler } from "./runner";
import { summarySources } from "./summaryInputs";

const PROFILE_GLOB = "**/.pmg/profile.json";

export class ProfileView implements vscode.Disposable {
  private index: ProfileIndex | undefined;
  private overlay = true;
  /** One source hash per document version; every freshness check on a keystroke shares it. */
  private readonly hashCache = new Map<string, { version: number; hash: string }>();
  /** Last freshness seen per profiled document, so edits that cannot change evidence do no work. */
  private readonly lastState = new Map<string, Freshness>();
  private readonly annotations = new Annotations();
  private readonly staticDiagnostics: StaticDiagnostics;
  private readonly disposables: vscode.Disposable[] = [];
  private readonly report: GuardianReport;
  private showNextReport = false;
  /** The loaded profile as written (before path remapping), so a baseline is an exact copy of it. */
  private loaded: { uri: vscode.Uri; text: string } | undefined;
  private readonly summaries: SummaryWriter;

  constructor(
    private readonly ctx: vscode.ExtensionContext,
    private readonly diagnostics: () => vscode.DiagnosticCollection | undefined,
    private readonly interpreter: (file?: vscode.Uri) => string,
    private readonly container: () => ContainerConfig | undefined = () => undefined,
  ) {
    this.summaries = new SummaryWriter(
      (index, profilePath) => this.summaryContext(index, profilePath),
      message => { void vscode.window.showWarningMessage(message); },
    );
    this.staticDiagnostics = new StaticDiagnostics({
      index: () => this.index,
      collection: this.diagnostics,
      thresholds: () => this.thresholds(),
      docState: (doc) => this.docState(doc),
      published: (uri) => this.summaries.schedule(uri.fsPath),
    });
    this.report = new GuardianReport((doc) => this.docState(doc), {
      dir: () => baselineDir(this.loaded?.uri),
      parse: (text) => this.parse(text),
      save: () => this.saveBaseline(),
      changed: () => this.summaries.schedule(),
    });
    const watcher = vscode.workspace.createFileSystemWatcher(PROFILE_GLOB);
    this.disposables.push(
      this.summaries, watcher, this.annotations, this.report,
      watcher.onDidCreate((u) => this.load(u)),
      watcher.onDidChange((u) => this.load(u)),
      watcher.onDidDelete((u) => this.profileDeleted(u)),
      vscode.window.onDidChangeVisibleTextEditors(() => this.render()),
      vscode.workspace.onDidChangeTextDocument((e) => this.onEdit(e.document)),
      vscode.workspace.onDidCloseTextDocument((d) => this.forget(d.uri)),
      vscode.commands.registerCommand("pythonMemoryGuardian.showReport", () => this.report.show()),
      vscode.commands.registerCommand("pythonMemoryGuardian.openSavedReport", () => this.openSavedReport()),
      vscode.commands.registerCommand("pythonMemoryGuardian.visualizeReport", (uri?: vscode.Uri) => this.visualizeReport(uri)),
      vscode.commands.registerCommand("pythonMemoryGuardian.profileFile", () => this.profile(false)),
      vscode.commands.registerCommand("pythonMemoryGuardian.profileFileWithArgs", () => this.profile(true)),
      vscode.commands.registerCommand("pythonMemoryGuardian.toggleProfileOverlay", () => {
        this.overlay = !this.overlay;
        this.render();
      }),
      vscode.commands.registerCommand("pythonMemoryGuardian.clearProfile", () => this.clear()),
      vscode.commands.registerCommand("pythonMemoryGuardian.saveBaseline", () => this.saveBaseline()),
    );
    void vscode.workspace.findFiles(PROFILE_GLOB, undefined, 1).then((u) => u[0] && this.load(u[0]));
  }

  private profile(askArgs: boolean): Promise<void> {
    return runProfiler({
      ctx: this.ctx, interpreter: this.interpreter, container: this.container,
      started: () => { this.showNextReport = true; },
    }, { askArgs });
  }

  /** Re-apply the thresholds after a profile setting changes. */
  settingsChanged(): void {
    this.staticDiagnostics.refresh();
    this.render();
  }

  private thresholds(): Thresholds {
    const c = vscode.workspace.getConfiguration("pythonMemoryGuardian.profile");
    return { hotShare: c.get<number>("hotShare", 0.05), hotMb: c.get<number>("hotMB", 50) };
  }

  // ---------------------------------------------------------------- load / clear
  private async openSavedReport(): Promise<void> {
    const selected = await vscode.window.showOpenDialog({ canSelectMany: false,
      filters: { "Memory Guardian profile": ["json"] }, openLabel: "Open Profile Report" });
    if (selected?.[0]) this.load(selected[0], true);
  }

  /** The JSON editor title passes its URI; the Command Palette uses the active editor. */
  private visualizeReport(uri?: vscode.Uri): void {
    const target = uri ?? vscode.window.activeTextEditor?.document.uri;
    if (!target || target.scheme !== "file" || path.extname(target.fsPath).toLowerCase() !== ".json") {
      void vscode.window.showWarningMessage("Open a saved Memory Guardian profile JSON to visualize it.");
      return;
    }
    this.load(target, true);
  }

  private load(uri: vscode.Uri, reveal = false): void {
    let text: string;
    try {
      // A user may click the action while editing the JSON. Render the text they
      // can see, including unsaved changes; watcher loads still read the disk.
      const open = reveal && vscode.workspace.textDocuments.find(d => d.uri.toString() === uri.toString());
      text = open ? open.getText() : fs.readFileSync(uri.fsPath, "utf8");
    } catch {
      if (reveal) vscode.window.showWarningMessage("Python Memory Guardian: could not read the selected profile JSON.");
      return;
    }
    const p = this.parse(text);
    if (!p) {
      vscode.window.showWarningMessage("Python Memory Guardian: unreadable profile JSON (schema 2 or 3 required).");
      return;
    }
    this.index = new ProfileIndex(p);
    this.loaded = { uri, text };
    this.summaries.loaded(this.index, uri.fsPath);
    this.lastState.clear();
    this.annotations.clearWarnings();
    this.report.update(this.index);
    if (this.showNextReport || reveal) { this.showNextReport = false; this.report.show(); }
    this.staticDiagnostics.refresh();
    this.render();
  }

  /** Validate profile JSON and map container paths to host paths. */
  private parse(text: string) {
    const p = parseProfile(text);
    const cc = this.container();
    return p && cc ? remapProfileKeys(p, (k) => toLocal(k, cc.mappings)) : p;   // /app/x.py -> host path
  }

  private saveBaseline(): Promise<void> {
    return saveBaseline(this.loaded, baselineDir(this.loaded?.uri), this.index?.profile, (name) => this.report.baselinesChanged(name));
  }

  // ---------------------------------------------------------------- run summary
  private summaryContext(index: ProfileIndex, profilePath: string): SummaryContext {
    const sources = summarySources(index, this.diagnostics(), index === this.index ? doc => this.docState(doc) : undefined);
    const folder = vscode.workspace.getWorkspaceFolder(vscode.Uri.file(profilePath));
    return {
      ...sources,
      root: folder?.uri.fsPath ?? path.dirname(path.dirname(profilePath)),
      generator: `python-memory-guardian ${this.ctx.extension?.packageJSON?.version ?? ""}`.trim(),
      thresholds: this.thresholds(),
      comparison: this.report.comparisonFor(index),
    };
  }

  /** In a multi-root workspace the displayed profile and the last run can be different files. */
  private profileDeleted(uri: vscode.Uri): void {
    this.summaries.profileDeleted(uri.fsPath);
    if (this.loaded?.uri.fsPath === uri.fsPath) this.clear();
  }

  private clear(): void {
    this.index = undefined;
    this.loaded = undefined;
    this.lastState.clear();
    this.report.update(undefined);
    this.annotations.clearWarnings();
    this.staticDiagnostics.refresh();
    this.render();
  }

  // ---------------------------------------------------------------- static diagnostics middleware
  /** Called from the language client middleware for every publishDiagnostics. */
  adjust(uri: vscode.Uri, diags: vscode.Diagnostic[]): vscode.Diagnostic[] {
    return this.staticDiagnostics.adjust(uri, diags);
  }

  // ---------------------------------------------------------------- editor events
  /**
   * An edit matters only when it changes a profiled file's freshness (fresh -> stale, or an undo back to
   * fresh). Typing in an unprofiled or already-stale file leaves diagnostics, report and decorations as they are.
   */
  private onEdit(doc: vscode.TextDocument): void {
    if (doc.languageId !== "python" || !this.index) return;
    const state = this.docState(doc);
    if (state === "absent") return;
    const key = doc.uri.toString();
    if (this.lastState.get(key) === state) return;
    this.lastState.set(key, state);
    this.summaries.schedule();
    if (state !== "fresh") this.annotations.deleteWarnings(doc.uri);
    this.staticDiagnostics.refresh(doc.uri);
    this.report.refresh();
    this.render();
  }

  private forget(uri: vscode.Uri): void {
    const key = uri.toString();
    this.hashCache.delete(key);
    this.lastState.delete(key);
    this.staticDiagnostics.forget(key);
  }

  /** Freshness of an open document, hashing its text at most once per version. */
  private docState(doc: vscode.TextDocument): Freshness {
    const idx = this.index;
    if (!idx || !idx.has(doc.uri.fsPath)) return "absent";
    const key = doc.uri.toString();
    let cached = this.hashCache.get(key);
    if (!cached || cached.version !== doc.version) {
      cached = { version: doc.version, hash: textHash(doc.getText()) };
      this.hashCache.set(key, cached);
    }
    return idx.stateOfHash(doc.uri.fsPath, cached.hash);
  }

  private render(): void {
    this.annotations.render(this.index, this.overlay, this.thresholds(), (doc) => this.docState(doc));
  }

  dispose(): void {
    for (const d of this.disposables) d.dispose();
  }
}
