/** File-backed comparisons shared by the Compare tab and the run summary. */
import * as fs from 'fs';
import * as path from 'path';
import { baselineMeta, BaselineMeta, compareProfiles } from '../compare/compare';
import { PROFILE_VERSIONS } from '../contracts';
import type { ProfileIndex } from '../profile/index';
import type { Profile } from '../profile/types';
import { boundedComparison, ComparisonStatus, ComparisonTarget } from './model/payload';

export interface BaselineReader {
  dir(): string | undefined;
  /** Use the same validation and container path mapping as the current profile. */
  parse(text: string): Profile | undefined;
}

interface LoadedBaseline { file: string; mtime: number; profile: Profile; meta: BaselineMeta | null; }

export class ReportComparisons {
  private baseline?: LoadedBaseline;
  private cached?: { index: ProfileIndex; result: ReturnType<typeof boundedComparison> };

  constructor(private readonly reader?: BaselineReader) {}

  /** A missing reader disables the picker. An empty directory keeps it available. */
  list() {
    if (!this.reader) return null;
    const dir = this.reader.dir();
    if (!dir) return [];
    try {
      return fs.readdirSync(dir).filter(f => f.endsWith('.json')).map(f => {
        const file = path.join(dir, f);
        return { name: f.slice(0, -5), file, mtime: fs.statSync(file).mtimeMs };
      }).sort((a, b) => b.mtime - a.mtime);
    } catch { return []; }
  }

  /** Reparse on a file change and recompute on either a baseline change or a new profile index. */
  compare(index: ProfileIndex, target?: ComparisonTarget): ComparisonStatus {
    if (!target || !this.reader) return { comparison: null, compareError: '' };
    try {
      const mtime = fs.statSync(target.file).mtimeMs;
      if (!this.baseline || this.baseline.file !== target.file || this.baseline.mtime !== mtime) {
        const text = fs.readFileSync(target.file, 'utf8'), profile = this.reader.parse(text);
        if (!profile) {
          const versions = PROFILE_VERSIONS.join(' or ');
          return { comparison: null, compareError: `${target.label} is not a readable profile (schema ${versions} required).` };
        }
        this.baseline = { file: target.file, mtime, profile, meta: baselineMeta(JSON.parse(text)) };
        this.cached = undefined;
      }
    } catch {
      return { comparison: null, compareError: `Could not read ${target.label}.` };
    }
    if (this.cached?.index !== index) {
      const result = compareProfiles(this.baseline.profile, index.profile, this.baseline.meta);
      this.cached = { index, result: boundedComparison(result) };
    }
    return { comparison: this.cached.result, compareError: '' };
  }
}
