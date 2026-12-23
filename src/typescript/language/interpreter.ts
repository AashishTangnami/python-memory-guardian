/** Which Python the extension targets: the configured interpreter or the configured container. */
import * as vscode from "vscode";
import * as path from "path";
import { ContainerConfig, PathMapping, resolveMappings } from "../container/paths";
import { findVirtualEnvPython } from "./venv";

/**
 * The Python to run. Without `file`: the setting at workspace level, else python3/python on PATH; the
 * probe and the Python language server use this (one per window). With `file` (profiling a file): the
 * setting of that file's workspace folder, else the nearest `.venv` or `venv` from the file's folder up
 * to its workspace folder, else python3/python.
 */
export function interpreter(file?: vscode.Uri): string {
  const configured = vscode.workspace
    .getConfiguration("pythonMemoryGuardian", file)
    .get<string>("interpreter", "")
    .trim();
  if (configured) return configured;
  if (file?.scheme === "file") {
    const folder = vscode.workspace.getWorkspaceFolder(file)?.uri.fsPath;
    const venv = findVirtualEnvPython(path.dirname(file.fsPath), folder);
    if (venv) return venv;
  }
  return process.platform === "win32" ? "python" : "python3";
}

/**
 * Container mode (plain Docker/Compose, editor on the host): set when
 * pythonMemoryGuardian.container.execPrefix is non-empty. Not needed for Dev
 * Containers, Codespaces, WSL or Remote-SSH, where the extension itself runs remotely.
 */
export function containerConfig(): ContainerConfig | undefined {
  const c = vscode.workspace.getConfiguration("pythonMemoryGuardian.container");
  const execPrefix = c.get<string[]>("execPrefix", []).filter((x) => typeof x === "string" && x);
  if (!execPrefix.length) return undefined;
  const ws = vscode.workspace.workspaceFolders?.[0]?.uri.fsPath ?? "";
  return {
    execPrefix,
    interpreter: c.get<string>("interpreter", "python3") || "python3",
    mappings: resolveMappings(c.get<PathMapping[]>("pathMappings", []), ws),
  };
}
