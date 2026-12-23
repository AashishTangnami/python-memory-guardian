/**
 * Project policy files (`.memory-guardian.json`): read them for the language server and watch them.
 *
 * The client does not parse a policy. It sends each file's text with the URI of its folder, and the
 * server validates it and applies the nearest one to each document. Nothing here throws: a file that
 * cannot be read is skipped with one line in the output channel.
 *
 * Three places are read. The root of every workspace folder and each of its parent folders are checked
 * directly, so a repository opened at a subfolder gets the policy of its root, as `pmg_check.py` does,
 * and the common case does not depend on the search. Folders below a workspace folder are searched.
 */
import { posix } from "path";
import * as vscode from "vscode";

export const POLICY_FILE = ".memory-guardian.json";
const GLOB = `**/${POLICY_FILE}`;
const MAX_BYTES = 1024 * 1024;
const MAX_FILES = 200;
const MAX_PARENTS = 64;
const SEARCH_TIMEOUT_MS = 5000;
const RESTART_DELAY_MS = 300;
const RECHECK_MS = 5000;

/** One entry of `initializationOptions.policies`. */
export interface PolicyEntry {
  /** URI of the folder that holds the file, as VS Code prints it and without a trailing slash. */
  uri: string;
  /** Path to show the user: relative to the workspace when the file is inside it. */
  path: string;
  text: string;
}

type Log = { appendLine(line: string): void } | undefined;

/** File URIs of the policies in the list that was last built: what a folder rename or delete can affect. */
let sentFiles: string[] = [];
/** The list that `readPolicies` last returned, as text; undefined until the first read. */
let sentList: string | undefined;

/** `file:///repo/pkg/.memory-guardian.json` -> `file:///repo/pkg`. Document URIs use the same encoding. */
export function folderUri(file: string): string {
  return file.slice(0, file.lastIndexOf("/"));
}

/** The parent folders of `folder`, nearest first, up to the root of its file system. */
function parentFolders(folder: vscode.Uri): vscode.Uri[] {
  const parents: vscode.Uri[] = [];
  let current = folder.path;
  for (let depth = 0; depth < MAX_PARENTS; depth++) {
    const parent = posix.dirname(current);
    if (parent === current) break;
    parents.push(folder.with({ path: parent }));
    current = parent;
  }
  return parents;
}

function uniqueByUri(uris: vscode.Uri[]): vscode.Uri[] {
  const seen = new Set<string>();
  return uris.filter((uri) => !seen.has(uri.toString()) && !!seen.add(uri.toString()));
}

/** The path to show: relative to the workspace for a file inside it, the file-system path for one above it. */
function displayPath(file: vscode.Uri): string {
  try {
    return vscode.workspace.getWorkspaceFolder(file) ? vscode.workspace.asRelativePath(file) : file.fsPath;
  } catch {
    return file.fsPath;
  }
}

/**
 * One policy file. `optional` files are the ones checked directly: most of them do not exist, so a
 * failed size check is not reported for them.
 */
async function readPolicy(file: vscode.Uri, shown: string, optional: boolean, output: Log): Promise<PolicyEntry | undefined> {
  const tooLarge = (bytes: number) => {
    if (bytes <= MAX_BYTES) return false;
    output?.appendLine(`Policy file ${shown} is larger than 1 MB; it is not applied.`);
    return true;
  };
  try {
    let size: number;
    try {
      size = (await vscode.workspace.fs.stat(file)).size;
    } catch (e) {
      if (optional) return undefined;
      throw e;
    }
    if (tooLarge(size)) return undefined;
    const bytes = await vscode.workspace.fs.readFile(file);
    if (tooLarge(bytes.byteLength)) return undefined;  // the file grew after its size was read
    // TextDecoder drops a byte order mark, which the servers' JSON parsers reject.
    return { uri: folderUri(file.toString()), path: shown, text: new TextDecoder("utf-8").decode(bytes) };
  } catch (e) {
    output?.appendLine(`Policy file ${shown} could not be read (${e}); it is not applied.`);
    return undefined;
  }
}

/** Policy files below the workspace folders. `files.exclude` does not hide them; `node_modules` does. */
async function searchPolicies(output: Log, timeoutMs: number): Promise<vscode.Uri[]> {
  try {
    const cancel = new vscode.CancellationTokenSource();
    let timedOut = false;
    const timer = setTimeout(() => { timedOut = true; cancel.cancel(); }, timeoutMs);
    let found: vscode.Uri[];
    try {
      // `null`: no exclude at all. A glob here would add the `files.exclude` setting, and a project that
      // hides dot files from the Explorer would lose its policy.
      found = await vscode.workspace.findFiles(GLOB, null, MAX_FILES, cancel.token);
    } finally {
      clearTimeout(timer);
      cancel.dispose();
    }
    if (timedOut) {
      output?.appendLine(`The search for policy files did not finish in ${timeoutMs / 1000} s. Only policy files in the `
        + "root of a workspace folder or in one of its parent folders are applied; folders below were not searched.");
    } else if (found.length >= MAX_FILES) {
      output?.appendLine(`The search for policy files stopped at ${MAX_FILES} files; policy files beyond that are not applied.`);
    }
    return found.filter((file) => !file.path.split("/").includes("node_modules"));
  } catch (e) {
    output?.appendLine(`The search for policy files failed (${e}). Only policy files in the root of a workspace `
      + "folder or in one of its parent folders are applied.");
    return [];
  }
}

/** The policy files on disk now, ordered by folder URI, each with the URI of the file. Records nothing. */
async function collect(output: Log, searchTimeoutMs: number): Promise<{ entry: PolicyEntry; key: string }[]> {
  try {
    const folders = (vscode.workspace.workspaceFolders ?? []).map((folder) => folder.uri);
    if (!folders.length) return [];
    const file = (folder: vscode.Uri) => vscode.Uri.joinPath(folder, POLICY_FILE);
    const roots = uniqueByUri(folders).map(file);
    const above = uniqueByUri(folders.flatMap(parentFolders)).map(file);
    const direct = new Set([...roots, ...above].map((uri) => uri.toString()));
    const searched = (await searchPolicies(output, searchTimeoutMs)).filter((uri) => !direct.has(uri.toString()));
    const read = await Promise.all(uniqueByUri([...roots, ...above, ...searched]).map(async (uri) => {
      const key = uri.toString();
      const entry = await readPolicy(uri, displayPath(uri), direct.has(key), output);
      return entry && { entry, key };
    }));
    return read.filter((item): item is { entry: PolicyEntry; key: string } => !!item)
      .sort((a, b) => (a.entry.uri < b.entry.uri ? -1 : a.entry.uri > b.entry.uri ? 1 : 0));
  } catch (e) {
    output?.appendLine(`Policy files could not be collected (${e}); no project policy is applied.`);
    return [];
  }
}

/** Every readable policy file that can apply to a file of the workspace, ordered by folder URI. */
export async function readPolicies(output: Log, searchTimeoutMs = SEARCH_TIMEOUT_MS): Promise<PolicyEntry[]> {
  const kept = await collect(output, searchTimeoutMs);
  sentFiles = kept.map((item) => item.key);
  const entries = kept.map((item) => item.entry);
  sentList = JSON.stringify(entries);
  if (entries.length) output?.appendLine(`Project policy files: ${entries.map((entry) => entry.path).join(", ")}`);
  return entries;
}

/** True when the policy files on disk are not the list that was last returned by `readPolicies`. */
async function changedSinceRead(): Promise<boolean> {
  const sent = sentList;
  if (sent === undefined) return false;  // no server was started yet: its start reads the files
  const now = JSON.stringify((await collect(undefined, SEARCH_TIMEOUT_MS)).map((item) => item.entry));
  return sentList === sent && now !== sent;  // a restart during the read has read them again already
}

/** True when `uri` is one of the policy files last sent, or a folder that holds one. */
function holdsSentPolicy(uri: vscode.Uri): boolean {
  const key = uri.toString();
  return sentFiles.some((file) => file === key || file.startsWith(key.endsWith("/") ? key : key + "/"));
}

/**
 * Call `changed` shortly after the set of policy files may have changed. Several events close together
 * (a branch switch) give one call.
 *
 * - A policy file is created, changed or deleted in a workspace folder (one recursive watcher) or in a
 *   parent folder of one (one non-recursive watcher per parent folder, which the API allows outside the
 *   workspace through a `RelativePattern` on a folder `Uri`).
 * - A folder that holds a sent policy file is renamed or deleted from the editor. The file watcher does
 *   not report the file itself in that case, so the file-operation events are used. A rename also counts
 *   when the new name is the policy file name. Other file operations do not restart the server.
 * - The workspace folders change.
 * - Once, `recheckMs` after the call: the files on disk are not the list that the server was given. The
 *   editor starts its file watchers in the background, and a policy file that is created or changed
 *   before they run gives no event (seen on the first start of a new editor profile).
 */
export function watchPolicies(changed: () => void, output: Log, recheckMs = RECHECK_MS): vscode.Disposable {
  let timer: ReturnType<typeof setTimeout> | undefined;
  let disposed = false;
  const schedule = () => {
    if (disposed) return;
    if (timer) clearTimeout(timer);
    timer = setTimeout(() => { timer = undefined; changed(); }, RESTART_DELAY_MS);
  };
  const recheck = setTimeout(() => {
    changedSinceRead().then((differs) => { if (differs) schedule(); }, () => undefined);
  }, recheckMs);
  (recheck as { unref?: () => void }).unref?.();  // never the reason a process stays open
  const parts: vscode.Disposable[] = [];
  let above: vscode.Disposable[] = [];
  const watch = (pattern: vscode.GlobPattern, into: vscode.Disposable[]) => {
    const watcher = vscode.workspace.createFileSystemWatcher(pattern);
    into.push(watcher);
    into.push(watcher.onDidCreate(schedule));
    into.push(watcher.onDidChange(schedule));
    into.push(watcher.onDidDelete(schedule));
  };
  const watchParents = () => {
    for (const part of above) part.dispose();
    above = [];
    try {
      const folders = (vscode.workspace.workspaceFolders ?? []).map((folder) => folder.uri);
      for (const parent of uniqueByUri(folders.flatMap(parentFolders))) {
        watch(new vscode.RelativePattern(parent, POLICY_FILE), above);
      }
    } catch (e) {
      output?.appendLine(`Policy files above the workspace are not watched (${e}); restart the server after you edit one.`);
    }
  };
  try {
    watch(GLOB, parts);
    parts.push(vscode.workspace.onDidChangeWorkspaceFolders(() => { watchParents(); schedule(); }));
    parts.push(vscode.workspace.onDidDeleteFiles((event) => {
      if (event.files.some(holdsSentPolicy)) schedule();
    }));
    parts.push(vscode.workspace.onDidRenameFiles((event) => {
      if (event.files.some((file) => holdsSentPolicy(file.oldUri) || posix.basename(file.newUri.path) === POLICY_FILE)) schedule();
    }));
  } catch (e) {
    output?.appendLine(`Policy files are not watched (${e}); restart the server after you edit one.`);
  }
  watchParents();
  return {
    dispose() {
      disposed = true;
      clearTimeout(recheck);
      if (timer) clearTimeout(timer);
      timer = undefined;
      for (const part of [...parts, ...above]) part.dispose();
      above = [];
    },
  };
}
