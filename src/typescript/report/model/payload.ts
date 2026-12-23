/** Project a validated profile and the host's observations into webview messages. */
import type { Comparison } from '../../compare/compare';
import { runNotes, unattributedNote } from '../../profile/labels';
import { hasExitSnapshot } from '../../profile/metrics';
import type { Profile } from '../../profile/types';
import { callTree, hasMetric, isMemoryMetric, neighbors, topFunctions } from './callTree';
import { diagnose } from './diagnosis';
import { overview } from './overview';
import { phases } from './phases';
import type { ReportState } from './state';

/** What the webview needs to explain the memory-stack measures, without sending the tables twice. */
function memorySummary(p: Profile) {
  const ms = p.memory_stacks;
  if (!ms) return null;
  const table = (t: NonNullable<typeof ms.peak>) => ({ t: t.t, totalBytes: t.total_bytes, otherBytes: t.other_bytes,
    truncated: t.stacks.some(s => s.truncated) });
  return { depth: ms.depth, peak: ms.peak ? table(ms.peak) : null, exit: table(ms.exit),
    snapshotAtExit: hasExitSnapshot(p), peakTracedMb: p.peak_traced_mb };
}

/** Keep the webview payload bounded; rows are already ordered by how far each change exceeds run-to-run variation. */
export function boundedComparison(c: Comparison) {
  return { ...c, functions: c.functions.slice(0, 300), lines: c.lines.slice(0, 300), sites: c.sites.slice(0, 100),
    functionCount: c.functions.length, lineCount: c.lines.length, siteCount: c.sites.length };
}

export interface ComparisonTarget { file: string; label: string; }
export interface ComparisonStatus {
  comparison: ReturnType<typeof boundedComparison> | null;
  compareError: string;
}

interface ReportContext extends ComparisonStatus {
  freshness: Record<string, boolean>;
  baselines: { name: string; mtime: number }[] | null;
  compareWith: ComparisonTarget | null;
}

export function buildReportPayload(p: Profile, state: ReportState, context: ReportContext) {
  const { metric, thread, frames, inverted, focus } = state;
  const diagnoses = diagnose(p, state.window);
  const threads = [...new Map((p.stacks?.samples ?? []).map(s => [s.thread, s.thread_name])).entries()];
  const ph = phases(p, state.phaseDepth);
  return {
    type: 'report', script: p.script, wall: p.wall_s, mode: p.memory_mode, overview: overview(p),
    diagnoses: diagnoses.slice(0, 200), diagnosisCount: diagnoses.length, unattributed: unattributedNote(p),
    growingCount: diagnoses.filter(d => d.status === 'growing').length, freshness: context.freshness,
    tree: callTree(p, metric, thread, 25000, frames, inverted, focus?.key), metric, thread, inverted,
    window: state.window ?? null, largest: p.largest_objects ?? null, frames,
    functions: topFunctions(p, metric, thread, frames, 200, focus?.key),
    focus: focus ?? null, phases: { ...ph, phases: ph.phases.slice(0, 200) },
    allocAvailable: hasMetric(p, 'mem_alloc'), traceFunction: p.trace_function ?? null, tracemallocPeakMb: p.tracemalloc_peak_mb ?? null,
    unit: isMemoryMetric(metric) ? 'bytes' : 'seconds', memoryStacks: memorySummary(p),
    threads, stacksAvailable: !!p.stacks, dropped: p.stacks?.dropped_s ?? 0,
    depthLimited: p.stacks?.depth_limited ?? false, monitoring: p.monitoring,
    notes: runNotes(p), unsampled: p.stack_sampling?.active === false ? p.stack_sampling.reason ?? 'unavailable' : null,
    tracingLostS: p.memory_tracing_lost_s ?? null, snapshotAtExit: hasExitSnapshot(p),
    gc: p.gc ?? null, diagnostics: p.diagnostics ?? null, allocationBackend: p.allocation_backend ?? null,
    baselines: context.baselines?.map(({ name, mtime }) => ({ name, mtime })) ?? null,
    compareWith: context.compareWith, comparison: context.comparison, compareError: context.compareError,
  };
}

/** Compute neighbors on request so the main report does not carry every function's callers and callees. */
export function buildNeighborsPayload(p: Profile, state: ReportState, key: string) {
  return { type: 'neighbors', ...neighbors(p, state.metric, key, state.thread, state.frames, 20, state.focus?.key) };
}
