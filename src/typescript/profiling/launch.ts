/** Plan a pmg_profile.py invocation from plain values, without staging files or starting a process. */
import * as path from "path";
import { ContainerConfig, containerCommand, toContainer } from "../container/paths";
import type { ALLOCATION_BACKENDS, MEMORY_MODES } from "../contracts";

export interface ProfileRun {
  file: string;
  root: string;
  workspaceFolders: readonly string[];
  scriptArgs: readonly string[];
  mode: typeof MEMORY_MODES[number];
  traceFunction?: string;
  frames: number;
  monitoring: string;
  allocationBackend: typeof ALLOCATION_BACKENDS[number];
  allocationDetail: string;
  memoryGuard: string;
  memoryLimitMiB: number;
  memoryReserveMiB: number;
  diagnostics: boolean;
}

/** Both profiler paths are host paths. The container runner stages its copy before planning. */
type Target = { profiler: string; interpreter: string } | { profiler: string; container: ContainerConfig };

export interface ProfileLaunch {
  command: string;
  args: string[];
  cwd: string;
}

export function profileOutput(root: string): string {
  return path.join(root, ".pmg", "profile.json");
}

export function buildProfileLaunch(run: ProfileRun, target: Target): ProfileLaunch {
  const map = "container" in target
    ? (p: string) => toContainer(p, target.container.mappings)
    : (p: string) => p;
  const profiler = map(target.profiler);
  const roots = [run.root, ...run.workspaceFolders.filter(folder => folder !== run.root)];
  // Python treats everything after the file as target arguments, including flags and empty strings.
  const args = [
    "--memory", run.mode,
    "--frames", String(Math.max(1, Math.min(64, run.frames))),
    "--monitoring", run.monitoring === "lines" ? "lines" : "off",
    "--allocation-backend", run.allocationBackend,
    "--allocation-detail", run.allocationDetail,
    "--memory-guard", run.memoryGuard,
    "--memory-limit-mb", String(run.memoryLimitMiB),
    "--memory-reserve-mb", String(run.memoryReserveMiB),
    ...(run.diagnostics ? ["--diagnostics"] : []),
    ...(run.traceFunction ? ["--trace-function", run.traceFunction] : []),
    ...rootArgs(roots, map), "--out", map(profileOutput(run.root)), map(run.file), ...run.scriptArgs,
  ];
  if ("container" in target) {
    return { ...containerCommand(target.container, profiler, args), cwd: run.root };
  }
  return { command: target.interpreter, args: [profiler, ...args], cwd: path.dirname(run.file) };
}

/**
 * `--root` for each folder, as the profiler sees it. The first is the file's own folder, which must map
 * (its .pmg folder holds the output); another folder that no container path mapping covers is left out.
 */
export function rootArgs(roots: readonly string[], map: (p: string) => string): string[] {
  return roots.flatMap((root, i) => {
    try {
      return ["--root", map(root)];
    } catch (e) {
      if (i === 0) throw e;
      return [];
    }
  });
}
