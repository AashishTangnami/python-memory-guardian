import * as fs from 'fs';
import * as path from 'path';
import * as vscode from 'vscode';
import { randomBytes } from 'crypto';
import type { Comparison } from '../compare/compare';
import { ProfileIndex } from '../profile/index';
import { BaselineReader, ReportComparisons } from './comparison';
import { buildNeighborsPayload, buildReportPayload, ComparisonTarget } from './model/payload';
import { isKeyString, recordedLocation, stateForProfile, updateReportState } from './model/state';
import { reportHtml } from './webview';

export interface BaselineSource extends BaselineReader {
  save(): Promise<void>;
  /** The selected baseline changed, so anything derived from the comparison (the run summary) is out of date. */
  changed(): void;
}

export class GuardianReport implements vscode.Disposable {
  private panel?: vscode.WebviewPanel;
  private index?: ProfileIndex;
  private state = stateForProfile();
  private compareWith?: ComparisonTarget;
  private readonly comparisons: ReportComparisons;

  /** docState lets open documents reuse the controller's per-version hash instead of rehashing their text. */
  constructor(private readonly docState?: (doc: vscode.TextDocument) => string,
              private readonly baselines?: BaselineSource) {
    this.comparisons = new ReportComparisons(baselines);
  }

  /** A baseline was saved: select it, so the next run's report compares against it. */
  baselinesChanged(name: string): void {
    const dir = this.baselines?.dir();
    if (dir) this.compareWith = { file: path.join(dir, `${name}.json`), label: name };
    this.refresh();
    this.baselines?.changed();
  }

  /** The comparison for this profile against the selected baseline, if the report shows that profile. */
  comparisonFor(index: ProfileIndex): { label: string; result: Comparison } | null {
    if (index !== this.index || !this.compareWith) return null;
    const { comparison } = this.comparisons.compare(index, this.compareWith);
    return comparison ? { label: this.compareWith.label, result: comparison } : null;
  }

  update(index: ProfileIndex | undefined): void {
    this.index = index;
    this.state = stateForProfile(index?.profile, this.state);
    this.refresh();
  }

  show(): void {
    if (!this.index) {
      void vscode.window.showInformationMessage('Run Profile Current File to create a Memory Guardian report.');
      return;
    }
    if (this.panel) { this.panel.reveal(vscode.ViewColumn.Beside, true); return; }
    const panel = this.panel = vscode.window.createWebviewPanel('memoryGuardian.report',
      'Memory Guardian Report', vscode.ViewColumn.Beside, { enableScripts: true, localResourceRoots: [] });
    panel.webview.html = reportHtml(randomBytes(18).toString('hex'));
    panel.onDidDispose(() => { if (this.panel === panel) this.panel = undefined; });
    panel.webview.onDidReceiveMessage(async m => {
      if (!m || typeof m !== 'object') return;
      if (m.type === 'ready') this.refresh();
      // Compare tab: a listed baseline by name, '' to stop comparing, any profile file, or save this run.
      if (m.type === 'compare' && typeof m.name === 'string') {
        const hit = this.comparisons.list()?.find(b => b.name === m.name);
        this.compareWith = hit ? { file: hit.file, label: hit.name } : undefined;
        this.refresh();
        this.baselines?.changed();
      }
      if (m.type === 'compareFile') {
        const picked = await vscode.window.showOpenDialog({ canSelectMany: false, filters: { 'Memory Guardian profile': ['json'] },
          openLabel: 'Compare with this profile' });
        if (picked?.[0]) {
          this.compareWith = { file: picked[0].fsPath, label: path.basename(picked[0].fsPath) };
          this.refresh();
          this.baselines?.changed();
        }
      }
      if (m.type === 'saveBaseline') void this.baselines?.save();
      const next = updateReportState(this.state, this.index?.profile, m);
      if (next) {
        this.state = next;
        this.refresh();
        return;
      }
      if (m.type === 'neighbors' && isKeyString(m.key) && this.index) {
        void this.panel?.webview.postMessage(buildNeighborsPayload(this.index.profile, this.state, m.key));
      }
      if (m.type === 'open' && typeof m.file === 'string' && Number.isInteger(m.line) && m.line >= 1) {
        const p = this.index?.profile;
        // Never treat an arbitrary webview message as a path to open.
        if (!p || !recordedLocation(p, m.file, m.line) || !this.fresh(m.file)) {
          void vscode.window.showWarningMessage('Source changed or was not verified. Re-run profiling before navigating from this report.');
          return;
        }
        try {
          const doc = await vscode.workspace.openTextDocument(vscode.Uri.file(m.file));
          if (this.index?.state(m.file, doc.getText()) !== 'fresh') return;
          const line = Math.min(m.line - 1, doc.lineCount - 1);
          await vscode.window.showTextDocument(doc, { viewColumn: vscode.ViewColumn.One,
            selection: new vscode.Range(line, 0, line, 0) });
        } catch (err) { void vscode.window.showWarningMessage(`Could not open source: ${err}`); }
      }
    });
  }

  private fresh(file: string): boolean {
    if (!this.index) return false;
    const uri = vscode.Uri.file(file);
    const doc = vscode.workspace.textDocuments.find(d => d.uri.toString() === uri.toString());
    if (doc && this.docState) return this.docState(doc) === 'fresh';
    try {
      // Open documents handle their configured encoding. Closed non-UTF8 files
      // remain conservatively stale until opened in the editor.
      return this.index.state(file, doc?.getText() ?? fs.readFileSync(file, 'utf8').replace(/^\uFEFF/, '')) === 'fresh';
    } catch { return false; }
  }

  refresh(): void {
    if (!this.panel) return;
    const index = this.index;
    if (!index) { void this.panel.webview.postMessage({ type: 'clear' }); return; }
    const freshness = Object.fromEntries(Object.keys(index.profile.files).map(file => [file, this.fresh(file)]));
    void this.panel.webview.postMessage(buildReportPayload(index.profile, this.state, {
      freshness, baselines: this.comparisons.list(), compareWith: this.compareWith ?? null,
      ...this.comparisons.compare(index, this.compareWith),
    }));
  }

  dispose(): void { this.panel?.dispose(); }
}
