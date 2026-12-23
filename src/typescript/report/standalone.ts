/**
 * The report page outside VS Code. `pmg report --html` (src/python/memory_guardian/report.py) writes one
 * HTML file: the page of webview.ts, the profile as JSON, and this script in the place of the extension
 * host (view.ts). The page calls `acquireVsCodeApi().postMessage` and listens for `message` events, so
 * this file gives it both and answers from the same model functions as the extension.
 *
 * No `vscode` and no `fs`: scripts/build-report.js bundles this file for a browser. The page objects
 * are passed in (StandalonePage), so a test can run the host on a stand-in page.
 */
import { baselineMeta, compareProfiles } from '../compare/compare';
import { PROFILE_VERSIONS } from '../contracts';
import { parseProfile } from '../profile/parse';
import { boundedComparison, buildNeighborsPayload, buildReportPayload, ComparisonStatus } from './model/payload';
import { isKeyString, recordedLocation, stateForProfile, updateReportState } from './model/state';

/** A profile to compare with: the text of its file and the name to show. */
export interface StandaloneBaseline { label: string; text: string; }

/** What report.py puts into the page. */
export interface StandaloneInput {
  /** The text of profile.json. */
  profile: string;
  /** Per measured file: the source on disk was still the profiled text when the page was written. */
  freshness: Record<string, boolean>;
  baseline?: StandaloneBaseline | null;
}

/** What the host needs from the page it runs in. */
export interface StandalonePage {
  /** Deliver a message to the page, as the extension host does with webview.postMessage. */
  send(message: unknown): void;
  /** "Other profile file…": let the user choose a profile; null when none was chosen. */
  pickFile(): Promise<StandaloneBaseline | null>;
  /** A source location was clicked. A browser cannot open an editor, so the page shows where it is. */
  showLocation(file: string, line: number): void;
  /** The embedded profile cannot be read. */
  fail(text: string): void;
}

const UNREADABLE = `is not a readable profile (schema ${PROFILE_VERSIONS.join(' or ')} required).`;

/** Returns the receiver of the page's messages. It holds the report state, as GuardianReport does. */
export function standaloneHost(input: StandaloneInput, page: StandalonePage): (message: unknown) => void {
  const profile = parseProfile(input.profile);
  if (!profile) {
    page.fail(`This file ${UNREADABLE}`);
    return () => undefined;
  }
  let state = stateForProfile(profile);
  let baseline = input.baseline ?? null;
  let compared: { of: StandaloneBaseline; status: ComparisonStatus } | undefined;

  const compare = (): ComparisonStatus => {
    if (!baseline) return { comparison: null, compareError: '' };
    if (compared?.of !== baseline) {
      const base = parseProfile(baseline.text);
      compared = { of: baseline, status: base
        ? { comparison: boundedComparison(compareProfiles(base, profile, baselineMeta(JSON.parse(baseline.text)))), compareError: '' }
        : { comparison: null, compareError: `${baseline.label} ${UNREADABLE}` } };
    }
    return compared.status;
  };
  const refresh = () => page.send(buildReportPayload(profile, state, {
    freshness: input.freshness,
    baselines: null,                    // no baseline folder and no "Save this run" outside the editor
    compareWith: baseline ? { file: baseline.label, label: baseline.label } : null,
    ...compare(),
  }));

  return (message: unknown) => {
    if (!message || typeof message !== 'object') return;
    const m = message as Record<string, unknown>;
    if (m.type === 'ready') { refresh(); return; }
    if (m.type === 'compare' && m.name === '') { baseline = null; refresh(); return; }
    if (m.type === 'compareFile') {
      void page.pickFile().then(picked => { if (picked) { baseline = picked; refresh(); } });
      return;
    }
    const next = updateReportState(state, profile, m);
    if (next) { state = next; refresh(); return; }
    if (m.type === 'neighbors' && isKeyString(m.key)) page.send(buildNeighborsPayload(profile, state, m.key));
    // Only a location that the profile recorded, as in the extension: never an arbitrary string.
    if (m.type === 'open' && typeof m.file === 'string' && typeof m.line === 'number' && Number.isInteger(m.line)
      && m.line >= 1 && recordedLocation(profile, m.file, m.line)) page.showLocation(m.file, m.line);
  };
}

// The project compiles without the DOM library (the extension host has no page), so the few page
// objects that mount() uses are declared here.
declare const window: any, document: any, FileReader: any, navigator: any, MessageEvent: any;

/** Connect the host to the real page. The bundle calls this before the page's own script runs. */
export function mount(): void {
  let bar: any;
  const status = (text: string) => {
    if (!bar) {
      bar = document.createElement('p');
      bar.id = 'pmgLocation';
      bar.style.cssText = 'position:fixed;left:0;right:0;bottom:0;margin:0;padding:9px 20px;overflow-wrap:anywhere;'
        + 'background:var(--vscode-editorWidget-background);border-top:1px solid var(--vscode-panel-border)';
      document.body.append(bar);
    }
    bar.textContent = text;
  };
  const receive = standaloneHost(JSON.parse(document.getElementById('pmg-data').textContent), {
    send: message => window.dispatchEvent(new MessageEvent('message', { data: message })),
    pickFile: () => new Promise(resolve => {
      const input = document.createElement('input');
      input.type = 'file';
      input.accept = '.json,application/json';
      input.onchange = () => {
        const file = input.files && input.files[0];
        if (!file) { resolve(null); return; }
        const reader = new FileReader();
        reader.onload = () => resolve({ label: file.name, text: String(reader.result) });
        reader.onerror = () => resolve({ label: file.name, text: '' });
        reader.readAsText(file);
      };
      input.click();
    }),
    showLocation(file, line) {
      const where = `${file}:${line}`;
      status(`${where}  (open this location in your editor)`);
      // The clipboard is an extra: a browser can refuse it for a local file, and the text stays on the page.
      void navigator.clipboard?.writeText(where).then(() => status(`${where}  (copied; open this location in your editor)`), () => undefined);
    },
    fail(text) {
      // The page's own script has not run yet, so wait for the document before writing into it.
      window.addEventListener('DOMContentLoaded', () => { document.getElementById('summary').textContent = text; });
    },
  });
  window.acquireVsCodeApi = () => ({ postMessage: receive });
  // The page explains the Compare tab with the editor's baselines, which a file on its own has not.
  window.addEventListener('DOMContentLoaded', () => {
    const intro = document.querySelector('#compare > p');
    if (intro) intro.textContent = 'Did a change help? Keep the profile of the earlier run, change your code, and profile again with the '
      + 'same workload. Then choose "Other profile file…" here, or write this page with pmg report --html --compare OLD.json. '
      + 'Functions are matched by file and name, so line numbers can move.';
  });
}
