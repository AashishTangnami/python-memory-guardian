/** Report controls and their validation. Every accepted change produces a new state. */
import type { Profile } from '../../profile/types';
import { CALL_METRICS, FRAME_VIEWS, CallMetric, FrameView, functionKey, hasMetric, isMemoryMetric } from './callTree';
import type { TimeWindow } from './diagnosis';

export interface ReportState {
  metric: CallMetric;
  thread: string;
  frames: FrameView;
  inverted: boolean;
  window?: TimeWindow;
  phaseDepth?: number;
  focus?: { key: string; name: string };
}

/** Keep display preferences across runs. Threads, windows, phase depths and focus belong to one profile. */
export function stateForProfile(profile?: Profile, previous?: ReportState): ReportState {
  let metric = previous?.metric ?? 'elapsed';
  if (!profile || !hasMetric(profile, metric)) metric = 'elapsed';
  if (profile?.stack_sampling?.active === false && !isMemoryMetric(metric) && hasMetric(profile, 'mem_peak')) {
    metric = 'mem_peak';
  }
  return { metric, thread: '', frames: previous?.frames ?? 'grouped', inverted: previous?.inverted ?? false };
}

function oneOf<T extends string>(value: unknown, choices: readonly T[]): value is T {
  return choices.some(choice => value === choice);
}

/** Focus also requires a recorded frame. A neighbors query may return an empty result. */
export function isKeyString(key: unknown): key is string {
  return typeof key === 'string' && key.length < 8192;
}

/** Invalid or unrelated messages produce no state change or refresh. */
export function updateReportState(state: ReportState, profile: Profile | undefined,
                                  message: Record<string, unknown>): ReportState | undefined {
  switch (message.type) {
    case 'filter': {
      const { metric, thread, frames, inverted } = message;
      if (!profile || !oneOf(metric, CALL_METRICS) || !hasMetric(profile, metric) || typeof thread !== 'string'
        || !oneOf(frames, FRAME_VIEWS) || typeof inverted !== 'boolean') return;
      return { ...state, metric, thread, frames, inverted };
    }
    case 'phaseDepth': {
      const { depth } = message;
      if (depth === null) return { ...state, phaseDepth: undefined };
      if (typeof depth !== 'number' || !Number.isInteger(depth) || depth < 0 || depth > 128) return;
      return { ...state, phaseDepth: depth };
    }
    case 'focus': {
      const { key } = message;
      if (!profile || !isKeyString(key)) return;
      if (!key) return { ...state, focus: undefined };
      const frame = profile.stacks?.frames.find(f => functionKey(f) === key)
        ?? profile.memory_stacks?.frames.find(f => functionKey(f) === key);
      if (frame) return { ...state, focus: { key, name: frame.name || `line ${frame.line}` } };
      return;
    }
    case 'window': {
      const { from, to } = message;
      if (message.clear === true) return { ...state, window: undefined };
      if (typeof from !== 'number' || typeof to !== 'number' || !Number.isFinite(from) || !Number.isFinite(to)
        || from < 0 || from >= to) return;
      return { ...state, window: { from, to } };
    }
  }
}

/** The host must also verify the current source text before navigating. */
export function recordedLocation(profile: Profile, file: string, line: number): boolean {
  return !!profile.files[file]?.[String(line)] || !!profile.stacks?.frames.some(f =>
    f.user && f.file === file && (f.line === line || f.first_line === line));
}
