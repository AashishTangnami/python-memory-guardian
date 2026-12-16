/** The "Profile Current File" command: ask for its options, then start the profiler as a task. */
import * as path from "path";
import * as vscode from "vscode";
import type { ContainerConfig } from "../container/paths";
import { checkRealFolder } from "../container/pmgFolder";
import { PYTHON_DIR, stageProfiler } from "../container/staging";
import { buildProfileLaunch, profileOutput, ProfileLaunch, ProfileRun } from "./launch";
import { enclosingFunction, splitArgs } from "./runOptions";

interface ModeChoice extends vscode.QuickPickItem {
  mode: ProfileRun["mode"];
  traceFunction?: string;
}

export interface RunnerContext {
  ctx: vscode.ExtensionContext;
  /** The Python for a file: see language/interpreter.ts. */
  interpreter: (file?: vscode.Uri) => string;
  container: () => ContainerConfig | undefined;
  /** Called just before the task starts. */
  started: () => void;
}

/**
 * `askArgs` false ("Profile Current File"): run the script with no arguments, no prompt.
 * `askArgs` true ("Profile Current File with Arguments..."): ask for them first.
 */
export async function runProfiler({ ctx, interpreter, container, started }: RunnerContext,
  { askArgs = false }: { askArgs?: boolean } = {}): Promise<void> {
  const editor = vscode.window.activeTextEditor;
  if (!editor || editor.document.languageId !== "python" || editor.document.isUntitled) {
    vscode.window.showWarningMessage("Open a saved Python file to profile it.");
    return;
  }
  if (editor.document.isDirty && !await editor.document.save()) return;
  const cfg = vscode.workspace.getConfiguration("pythonMemoryGuardian.profile");
  // With the cursor in a function, precise mode can trace only that function: the rest of the program runs
  // at full speed (tracemalloc slowed one allocation-heavy function 7.7x; scoping cannot avoid that part).
  const fn = enclosingFunction(editor.document.getText().split(/\r?\n/), editor.selection.active.line);
  const picked = await vscode.window.showQuickPick<ModeChoice>([
    { label: "fast", description: "sampled timing and process RSS; overhead depends on workload", mode: "fast" },
    { label: "precise", description: "tracemalloc: per-line memory, leaks; 3-10x+ slower on allocation-heavy code", mode: "precise" },
    ...(fn ? [{ label: `precise, only while ${fn}() runs`, mode: "precise" as const, traceFunction: fn,
      description: "Python 3.12+; everything else at full speed" }] : []),
    { label: "time only", description: "no traced memory; the memory guard still monitors RSS", mode: "off" },
  ], { placeHolder: `Memory mode (default: ${cfg.get("memoryMode", "fast")})` });
  if (!picked) return;

  // Script arguments only when asked for: remembered per file; Escape cancels the run.
  const file = editor.document.uri.fsPath;
  let scriptArgs: string[] = [];
  if (askArgs) {
    const argsKey = `pmg.args:${file}`;
    const typed = await vscode.window.showInputBox({
      prompt: `Arguments for ${path.basename(file)}`,
      value: ctx.workspaceState.get<string>(argsKey, ""),
      validateInput: (v) => { const r = splitArgs(v); return Array.isArray(r) ? undefined : r.error; },
    });
    if (typed === undefined) return;
    const parsed = splitArgs(typed);
    if (!Array.isArray(parsed)) return;
    await ctx.workspaceState.update(argsKey, typed);
    scriptArgs = parsed;
  }

  const folder = vscode.workspace.getWorkspaceFolder(editor.document.uri);
  const root = folder?.uri.fsPath ?? path.dirname(file);
  const run: ProfileRun = {
    file, root, scriptArgs, mode: picked.mode, traceFunction: picked.traceFunction,
    workspaceFolders: (vscode.workspace.workspaceFolders ?? []).map(f => f.uri.fsPath),
    frames: cfg.get("frames", 4),
    monitoring: cfg.get("monitoring", "off"),
    allocationBackend: cfg.get<ProfileRun["allocationBackend"]>("allocationBackend", "sampled"),
    allocationDetail: cfg.get("allocationDetail", "full"),
    memoryGuard: cfg.get("memoryGuard", "auto"),
    memoryLimitMiB: cfg.get("memoryLimitMiB", 0),
    memoryReserveMiB: cfg.get("memoryReserveMiB", 512),
    diagnostics: cfg.get("diagnostics", false),
  };

  let exec: vscode.ProcessExecution;
  const cc = container();
  if (cc) {
    try {
      const profiler = stageProfiler(ctx, root);
      exec = processExecution(buildProfileLaunch(run, { profiler, container: cc }));
    } catch (e) {
      vscode.window.showErrorMessage(`Python Memory Guardian (container mode): ${e}`);
      return;
    }
  } else {
    try {
      checkRealFolder(path.dirname(profileOutput(root)));
    } catch (e) {
      vscode.window.showErrorMessage(`Python Memory Guardian: ${e}`);
      return;
    }
    const profiler = ctx.asAbsolutePath(path.join(PYTHON_DIR, "pmg_profile.py"));
    exec = processExecution(buildProfileLaunch(run, { profiler, interpreter: interpreter(editor.document.uri) }));
  }
  const task = new vscode.Task({ type: "pmg-profile" }, folder ?? vscode.TaskScope.Workspace,
    `Profile ${path.basename(file)}`, "Python Memory Guardian", exec);
  task.presentationOptions = { reveal: vscode.TaskRevealKind.Always, clear: true };
  started();
  await vscode.tasks.executeTask(task);
}

// Keep argv separate from the executable so no shell interprets paths or script arguments.
function processExecution({ command, args, cwd }: ProfileLaunch): vscode.ProcessExecution {
  return new vscode.ProcessExecution(command, args, { cwd });
}

// Preserve the existing import path for callers of the workspace root helper.
export { rootArgs } from "./launch";
