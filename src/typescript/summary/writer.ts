/** Own the summary for the last run, independently of the profile currently displayed. */
import * as fs from "fs";
import * as path from "path";
import { checkRealFolder, writeFileAtomic } from "../container/pmgFolder";
import type { ProfileIndex } from "../profile/index";
import { buildSummary, SummaryInputs } from "./summary";

export type SummaryContext = Omit<SummaryInputs, "profile" | "profilePath" | "generatedAt">;

interface Run {
  index: ProfileIndex;
  profilePath: string;
  summaryPath: string;
}

function summaryPathFor(profilePath: string): string | undefined {
  const dir = path.dirname(profilePath);
  if (path.basename(profilePath) !== "profile.json" || path.basename(dir) !== ".pmg") return;
  return path.join(dir, "summary.json");
}

export class SummaryWriter {
  private run?: Run;
  private timer?: ReturnType<typeof setTimeout>;
  private failed = false;

  constructor(
    private readonly context: (index: ProfileIndex, profilePath: string) => SummaryContext,
    private readonly warn: (message: string) => void,
  ) {}

  /** A saved report elsewhere does not replace the tracked run. */
  loaded(index: ProfileIndex, profilePath: string): void {
    const summaryPath = summaryPathFor(profilePath);
    if (!summaryPath) return;
    this.run = { index, profilePath, summaryPath };
    this.schedule();
  }

  /** A diagnostic publication matters only for a file in this run. Other inputs affect the whole run. */
  schedule(file?: string): void {
    if (!this.run || (file !== undefined && !this.run.index.has(file))) return;
    this.cancel();
    this.timer = setTimeout(() => this.write(), 500);
  }

  private write(): void {
    this.timer = undefined;
    const run = this.run;
    if (!run) return;
    try {
      const inputs = this.context(run.index, run.profilePath);
      const summary = buildSummary({ ...inputs, profile: run.index.profile, profilePath: run.profilePath,
        generatedAt: new Date().toISOString() });
      checkRealFolder(path.dirname(run.summaryPath));
      writeFileAtomic(run.summaryPath, JSON.stringify(summary, null, 1));
      this.failed = false;
    } catch (e) {
      if (!this.failed) this.warn(`Python Memory Guardian: could not write ${run.summaryPath}: ${e}`);
      this.failed = true;
    }
  }

  profileDeleted(profilePath: string): void {
    if (this.run?.profilePath !== profilePath) return;
    const { summaryPath } = this.run;
    this.cancel();
    this.run = undefined;
    try {
      checkRealFolder(path.dirname(summaryPath));
      fs.rmSync(summaryPath, { force: true });
    } catch { /* Best effort. Leave a missing, linked or inaccessible folder alone. */ }
  }

  private cancel(): void {
    if (this.timer !== undefined) clearTimeout(this.timer);
    this.timer = undefined;
  }

  dispose(): void {
    this.cancel();
    this.run = undefined;
  }
}
