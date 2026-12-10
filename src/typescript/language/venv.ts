/** Find the virtual environment a file belongs to. No `vscode` import, so tests can run it with plain Node. */
import * as fs from "fs";
import * as path from "path";

/** Folder names searched for a virtual environment, in this order. */
export const VENV_NAMES = [".venv", "venv"];

/**
 * The Python of the nearest virtual environment for a file: `.venv` or `venv` in the file's folder or
 * a parent folder, up to and including `stopDir` (the workspace folder; without one, only the file's own
 * folder). A repository that keeps one
 * environment per project, such as an integration catalogue, then runs each project on its own.
 */
export function findVirtualEnvPython(startDir: string, stopDir: string | undefined,
  platform: NodeJS.Platform = process.platform, exists: (p: string) => boolean = fs.existsSync): string | undefined {
  const p = platform === "win32" ? path.win32 : path.posix;
  const python = platform === "win32" ? ["Scripts", "python.exe"] : ["bin", "python"];
  const stop = stopDir === undefined ? undefined : p.resolve(stopDir);
  let dir = p.resolve(startDir);
  for (;;) {
    for (const name of VENV_NAMES) {
      const candidate = p.join(dir, name, ...python);
      if (exists(candidate)) return candidate;
    }
    // Stop at the workspace folder. A file outside every workspace folder looks only in its own folder,
    // so an unrelated environment higher up (in the home folder, say) is never picked.
    const parent = p.dirname(dir);
    if (stop === undefined || dir === stop || parent === dir || !(dir + p.sep).startsWith(stop + p.sep)) return undefined;
    dir = parent;
  }
}
