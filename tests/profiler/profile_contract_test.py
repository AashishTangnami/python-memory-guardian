"""Compare deterministic Python reports with the profiles consumed by test_contracts.js."""
from contextlib import redirect_stderr
from io import StringIO
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'src' / 'python'))
from pmg_profiler.allocations import _bound_site_bytes
from pmg_profiler.cli import parse_args
from pmg_profiler.guard import partial_profile
from pmg_profiler.report import build_report
from pmg_profiler.sampler import LineStats
from pmg_profiler.service import CallProfiler, ServiceConfig, config_from_env
from pmg_profiler.session import Profiler

FIXTURES = ROOT / 'tests' / 'fixtures' / 'contracts'
DATA = json.loads((FIXTURES / 'profiles.json').read_text(encoding='utf-8'))
PROFILES = DATA['profiles']
RETENTION = json.loads((FIXTURES / 'retention-cases.json').read_text(encoding='utf-8'))
SCRIPT = '/project/job.py'


def session(mode='precise', trace_function=None, root='/project'):
    """Supply observations directly so the contract never depends on sampling or host RSS."""
    p = Profiler(root, 0.01, mode, trace_function=trace_function)
    p.wall, p.cpu = 5, 0
    p.rss0 = p.rss1 = None
    p.holders = {}
    p.sampler.rss_kind = None
    p.sampler.split = True
    p.sampler.stacks_reason = None
    p.cwd = '/project'
    p.started_at = '2026-01-01T00:00:00Z'
    p.command = ['python', 'job.py']
    p.memory_snapshot_at_exit = mode == 'precise' and not trace_function
    return p


def snapshots(sizes, script=SCRIPT):
    return [(t, {(script, 1): size}, 0) for t, size in enumerate(sizes)]


class ProfileContract(unittest.TestCase):
    def test_completed_measurements_survive_source_and_collector_changes(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            job, caller = str(root / 'job.py'), str(root / 'caller.py')
            Path(job).write_text('def work():\n    return 1\n')
            Path(caller).write_text('work()\n')
            p = session(root=str(root))
            p.sources.remember()
            loc = (job, 1)
            line = LineStats()
            line.func, line.samples, line.python_s = ('work', 1), 2, .05
            p.sampler.lines[loc] = line
            p.sampler._codes = [(caller, '<module>', 1, True, 0, object()), (job, 'work', 1, True, 1, object())]
            key = ('42', 'main', (0, 1, 1, 1))
            p.sampler.stack_totals[key] = [.05, 0., 0., 0., 2]
            p.sampler._clocks[42] = lambda: 0
            p.timeline.record((1., 2., 3.), key)
            p.monitor.events[loc] = 2
            p.memory.snapshots = snapshots([5_000_000, 0], job)
            p.memory._last_stacks = (1, {((job, 1),): 123}, set())
            p.service = {'call': 2}
            p.diagnostics = {'observations': [1]}
            p.gc_recorder.events.append({'t': 1})
            p.timeline.observe({'rss_bytes': 123})
            completed = p.measurements(job)
            expected = json.loads(json.dumps(p.report(job)))
            self.assertEqual(set(expected['file_hashes']), {caller, job})
            self.assertEqual(expected['files'][caller], {})
            self.assertEqual(expected['timeline_stacks'], [0])
            self.assertTrue(expected['per_thread_cpu'])
            self.assertEqual(completed.samples.codes[0], (caller, '<module>', 1, True))
            line.python_s = 999
            p.sampler._codes.clear()
            p.sampler.stack_totals[key][4] = 100
            p.monitor.events.clear()
            p.memory.snapshots[0][1].clear()
            p.timeline.keys.clear()
            p.timeline.points.clear()
            p.timeline.memory_observations[0].clear()
            p.diagnostics['observations'].clear()
            p.service.clear()
            p.command.clear()
            p.gc_recorder.events[0].clear()
        # No files or session are required to format or replay the captured measurements.
        del p
        self.assertEqual(build_report(completed), expected)
        self.assertEqual(build_report(completed), expected)

    def test_schema_and_launch_modes(self):
        schema = json.loads((ROOT / 'docs' / 'pmg-profile.schema.json').read_text(encoding='utf-8'))
        properties = schema['properties']
        # Every documented top-level field has a fixture, including supervisor-only fields.
        self.assertEqual(set(properties), {key for profile in PROFILES.values() for key in profile})
        for key in ('schema', 'memory_mode'):
            self.assertEqual(set(properties[key]['enum']), {profile[key] for profile in PROFILES.values()})
        self.assertEqual(session().report(SCRIPT)['schema'], properties['schema']['default'])
        for mode in properties['memory_mode']['enum']:
            with self.subTest(mode=mode):
                args = parse_args(['--memory', mode, SCRIPT]).namespace
                self.assertEqual(args.memory, mode)
                service = config_from_env({'PMG_PROFILE': '1', 'PMG_PROFILE_OUT': '/project',
                                           'PMG_PROFILE_ENTRY': 'job:work', 'PMG_PROFILE_MEMORY': mode})
                self.assertEqual(service.memory, mode)

    def test_complete_report_and_source_identity(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder).resolve() / 'job.py'
            path.write_bytes(DATA['source'].encode('utf-8'))
            p = session(root=str(path.parent))
            p.sources.remember()
            p.memory.snapshots = snapshots([5_000_000, 0], str(path))
            p.memory._last_stacks = (1, {}, set())
            p.memory.peak_traced = 100_000_000
            p.memory.book_max = 4_000_000
            report = p.report(str(path))
        # Verify host fields before replacing them with the fixture's portable values.
        expected = PROFILES['precise']
        self.assertEqual(report['script'], str(path))
        self.assertEqual(report['process_id'], os.getpid())
        self.assertEqual(report['python'], '.'.join(map(str, sys.version_info[:3])))
        self.assertEqual(report['run']['platform'], sys.platform)
        self.assertEqual(report['run']['roots'], [os.path.normcase(str(path.parent))])
        report.update(script=SCRIPT, process_id=expected['process_id'], python=expected['python'])
        report['run'].update(platform=expected['run']['platform'], roots=['/project'])
        for table in ('files', 'file_hashes'):
            report[table][SCRIPT] = report[table].pop(str(path))
        self.assertEqual(report, expected)

    def test_fast_and_time_only(self):
        for name, mode in [('fastCompleted', 'fast'), ('timeOnlyService', 'off')]:
            with self.subTest(name=name):
                p = session(mode)
                if mode == 'fast':
                    p.sampler.rss_kind = 'current'
                    p.sampler.rss_max = 40_000_000
                report = p.report(SCRIPT)
                for key in ('memory_mode', 'memory_snapshot_at_exit', 'peak_traced_mb',
                            'tracemalloc_peak_mb', 'native_untraced_mb', 'rss_kind', 'rss_peak_mb'):
                    self.assertEqual(report[key], PROFILES[name][key], key)

    def test_service_call_metadata(self):
        with tempfile.TemporaryDirectory() as folder:
            config = ServiceConfig(folder, 'job', 'work', 'worker', 'off', [folder], 0.01)
            with redirect_stderr(StringIO()):
                CallProfiler(config)._write(session('off'), session, 1767225600, 'returned', 2)
            path = Path(folder) / 'worker' / f'{os.getpid()}-1.json'
            report = json.loads(path.read_text(encoding='utf-8'))
        expected = PROFILES['timeOnlyService']['run']['service']
        self.assertEqual(report['run']['service'], dict(expected, pid=os.getpid()))

    def test_partial_allocation_summary(self):
        # Use the same measured site with room for all or none of its JSON.
        complete = PROFILES['memray']['allocation_backend']['files'][0]
        partial = PROFILES['memrayPartial']['allocation_backend']['files'][0]
        for budget, expected in [(4096, complete), (0, partial)]:
            with self.subTest(budget=budget):
                capture = dict(complete)
                _bound_site_bytes([capture], budget)
                for key in ('sites', 'summary_complete', 'omitted_site_allocation_count',
                            'omitted_site_requested_bytes'):
                    self.assertEqual(capture[key], expected[key], key)

    def test_interrupted_before_child_report(self):
        ns = SimpleNamespace(memory='precise', script_args=[SCRIPT], allocation_backend='memray')
        report = partial_profile(ns, SCRIPT, ['python', 'job.py'], 2, [], None, 'interrupted')
        # The supervisor adds its guard and the child's PID after partial_profile returns.
        expected = {k: v for k, v in PROFILES['interrupted'].items() if k not in ('memory_guard', 'process_id')}
        expected['run'] = dict(expected['run'], cwd=os.getcwd(), platform=sys.platform)
        expected['python'] = '.'.join(map(str, sys.version_info[:3]))
        self.assertEqual(report, expected)

    def test_incomplete_tracing_suppresses_growth(self):
        for name in ('scoped', 'lost'):
            with self.subTest(name=name):
                p = session(trace_function='work' if name == 'scoped' else None)
                if name == 'lost':
                    p.memory.memory_tracing_lost_s = 4
                else:
                    p.trace.calls = 1
                    p.memory.traced_s = 3
                p.memory_snapshot_at_exit = False
                p.memory.snapshots = snapshots([0, 1_000_000, 2_000_000, 3_000_000])
                report = p.report(SCRIPT)
                for key in ('trace_function', 'memory_tracing_lost_s', 'memory_snapshot_at_exit', 'files'):
                    self.assertEqual(report[key], PROFILES[name][key], key)

    def test_function_memory_fields(self):
        p = session()
        line = LineStats()
        line.func = ('work', 1)
        line.samples = 1
        line.python_s = 0.01
        p.sampler.lines[(SCRIPT, 1)] = line
        p.memory.snapshots = snapshots([5_000_000, 0])
        report = p.report(SCRIPT)
        self.assertNotIn('transient_peak_mb', report['files'][SCRIPT]['1'])
        function = report['functions'][SCRIPT]['1']
        self.assertEqual(function['peak_mb'], 5)
        self.assertEqual(function['transient_peak_mb'], 0)

    def test_retention_boundaries(self):
        for name, case in RETENTION.items():
            with self.subTest(name=name):
                p = session()
                p.memory.snapshots = snapshots(case['bytes'])
                row = p.report(SCRIPT)['files'][SCRIPT]['1']
                fields = ('peak_mb', 'end_mb', 'leak_runs', 'retention')
                self.assertEqual({k: row[k] for k in fields if k in row}, case['python'])


if __name__ == '__main__':
    unittest.main()
