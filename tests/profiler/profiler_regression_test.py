"""Regressions for source identity and transient peaks; no third-party packages."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import tracemalloc
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
PROFILER = ROOT / 'src' / 'python' / 'pmg_profile.py'
sys.path.insert(0, str(PROFILER.parent))
spec = importlib.util.spec_from_file_location('guardian_profiler', PROFILER)
profiler = importlib.util.module_from_spec(spec)
spec.loader.exec_module(profiler)
from pmg_profiler import system, timeline as timeline_module  # noqa: E402
from pmg_profiler.backends import Capture  # noqa: E402
from pmg_profiler.sampler import LineStats  # noqa: E402
from pmg_profiler.timeline import TIMELINE_CAP  # noqa: E402
from pmg_profiler import retention as retention_module  # noqa: E402
from pmg_profiler.retention import Retention, sized  # noqa: E402
from pmg_profiler.common import UserFiles  # noqa: E402
from pmg_profiler.sources import SourceFiles  # noqa: E402
from pmg_profiler.common import write_json_atomic  # noqa: E402

# Free-threaded builds record no sampled stacks or time per line (see
# test_free_threaded_build_never_reads_other_threads_frames), so these checks have nothing to check.
needs_stacks = unittest.skipIf(system.free_threaded_build(),
                               'free-threaded build: no sampled stacks or time per line')


class CaptureLifecycle(unittest.TestCase):
    def setUp(self):
        self.parts = Mock()
        self.profiler = self.parts.profiler
        self.profiler.argv = ['--arg']
        self.profiler.command = ['python', 'job.py', '--arg']
        self.profiler.cwd = '/project'
        self.profiler.report.return_value = {'native_memory': {'status': 'unavailable'}}
        self.parts.allocations.report.return_value = {'backend': 'memray', 'available': True}
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.prefix = os.path.join(folder.name, 'job.42')
        self.capture = Capture(self.profiler, self.parts.allocations, self.parts.diagnostics, self.prefix)

    def test_capture_order_and_evidence(self):
        namespace = {'result': []}
        self.capture.start('job.py')
        self.capture.stop(namespace)
        report = self.capture.report('job.py')
        self.assertEqual([call[0] for call in self.parts.method_calls], [
            'allocations.start', 'profiler.start', 'diagnostics.install',
            'diagnostics.uninstall', 'profiler.stop', 'allocations.stop',
            'profiler.report', 'allocations.report'])
        self.parts.diagnostics.install.assert_called_once_with(
            trace_path=self.prefix + '.events.jsonl',
            workload={'script': 'job.py', 'argv': ['--arg'], 'command': self.profiler.command, 'cwd': '/project'})
        self.assertIs(self.profiler.stop.call_args.args[0], namespace)
        self.assertIs(self.profiler.diagnostics, self.parts.diagnostics.uninstall.return_value)
        self.assertEqual(report['allocation_backend'], {'backend': 'memray', 'available': True})
        self.assertEqual(report['native_memory']['status'], 'unavailable')

    def test_install_failure_stops_only_owned_collectors(self):
        self.parts.diagnostics.install.side_effect = RuntimeError('already active')
        with self.assertRaisesRegex(RuntimeError, 'already active'):
            self.capture.start('job.py')
        self.parts.diagnostics.uninstall.assert_not_called()
        self.profiler.stop.assert_called_once_with(None)
        self.parts.allocations.stop.assert_called_once()

    def test_allocator_stops_if_sampling_fails(self):
        self.profiler.start.side_effect = RuntimeError('sampler unavailable')
        with self.assertRaisesRegex(RuntimeError, 'sampler unavailable'):
            self.capture.start('job.py')
        self.parts.allocations.stop.assert_called_once()
        self.parts.diagnostics.install.assert_not_called()

    def test_diagnostics_error_still_closes_both_collectors(self):
        self.capture.start('job.py')
        self.parts.diagnostics.uninstall.side_effect = OSError('trace file unavailable')
        with self.assertRaisesRegex(OSError, 'trace file unavailable'):
            self.capture.stop({})
        self.profiler.stop.assert_called_once_with({})
        self.parts.allocations.stop.assert_called_once()


class ProfileRegressions(unittest.TestCase):
    def run_script(self, directory, source, memory='off', interval='0.01', monitoring='off', frames='2', guard='auto'):
        script = directory / 'main.py'
        script.write_text(source)
        report = directory / 'profile.json'
        result = subprocess.run(
            [sys.executable, str(PROFILER), '--memory', memory, '--interval', interval,
             '--monitoring', monitoring, '--frames', frames, '--memory-guard', guard,
             '--root', str(directory), '--out', str(report), str(script)],
            capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        return script, json.loads(report.read_text())

    def test_free_threaded_build_never_reads_other_threads_frames(self):
        # Without a GIL the owner thread keeps running while the sampler would read its frames, which
        # crashed 3.13.3t. On such a build the sampler must not even ask for them, yet keep sampling
        # memory, and the report must say why time per line is missing.
        with tempfile.TemporaryDirectory() as tmp, \
                patch('pmg_profiler.sampler.free_threaded_build', return_value=True):
            p = profiler.Profiler(tmp, .01, 'fast')
        sleeps = []

        def sleep(_):
            sleeps.append(True)
            if len(sleeps) == 3:
                p.sampler._stop.set()
        with patch.object(time, 'sleep', side_effect=sleep), \
                patch.object(sys, '_current_frames', side_effect=AssertionError('frames were read')):
            p.sampler._run()
        self.assertIsNone(p.sampler.sampler_error)
        self.assertEqual(p.sampler.samples, 3, 'sampling continues without frames')
        self.assertEqual(len(p.timeline.memory_observations), 3, 'memory is still observed at every sample')
        self.assertEqual(p.sampler.lines, {})
        self.assertIn('free-threaded', p.sampler.stacks_reason)

    def test_free_threaded_build_check_survives_unreadable_configuration(self):
        with patch('sysconfig.get_config_var', side_effect=OSError('no _sysconfigdata')):
            with patch.object(system, 'gil_enabled', return_value=True):
                self.assertFalse(system.free_threaded_build())
            with patch.object(system, 'gil_enabled', return_value=False):
                self.assertTrue(system.free_threaded_build(), 'a GIL that is off proves a free-threaded build')

    def test_container_changed_by_another_thread_is_sized_not_fatal(self):
        # At exit a daemon thread can still change a container the size scan reads; without a GIL that is
        # likely. The scan keeps a sample instead of raising, which lost the whole profile.
        data = {}

        class Grows:
            def __sizeof__(self):
                data[len(data) + 1000] = 0       # what the other thread does meanwhile
                return 64
        data.update({i: Grows() for i in range(10)})
        size, items, estimated = sized(data)
        self.assertGreater(size, 0)
        self.assertTrue(estimated, 'a partial read is marked as an estimate')

    def test_holder_scan_survives_a_container_changed_meanwhile(self):
        # find_holders reads each item's allocation origin; here that read changes the container, as another
        # thread can at exit. The scan keeps the matches found so far instead of losing the profile.
        with tempfile.TemporaryDirectory() as tmp:
            retention = Retention(UserFiles(tmp))
            data = {i: object() for i in range(10)}

            def origin(obj):
                if obj is not data:
                    data[len(data) + 1000] = object()
                return ('main.py', 5)
            with patch.object(retention, 'origin', side_effect=origin):
                found = retention.find_holders({('main.py', 5)}, {'data': data})
            self.assertIn(('main.py', 5), found)
            self.assertEqual(found[('main.py', 5)][0]['holder'], 'global data')

    def test_root_walk_survives_a_set_changed_meanwhile(self):
        # A set or deque that another thread changes raises during iteration; nothing in this thread can
        # change one mid-loop, so the iteration itself raises here.
        real = enumerate

        def changing(value):
            if isinstance(value, set):
                def raising():
                    yield from real(list(value)[:1])
                    raise RuntimeError('Set changed size during iteration')
                return raising()
            return real(value)
        with tempfile.TemporaryDirectory() as tmp:
            retention = Retention(UserFiles(tmp))
            with patch.object(retention_module, 'enumerate', changing, create=True):
                labels = [label for label, _ in retention.root_walk({'tags': {1, 2, 3}, 'other': [4]}, 1.0)]
            self.assertIn('global tags', labels)
            self.assertIn('global other', labels, 'the walk continues past the changed set')
            self.assertTrue(retention.holder_scan['truncated'], 'the partial read is reported')

    def test_failed_output_write_leaves_no_temporary_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'profile.json'
            with self.assertRaises(TypeError):
                write_json_atomic(out, {'not json': object()})
            self.assertEqual(list(Path(tmp).iterdir()), [])

    @unittest.skipIf(os.name == 'nt', 'POSIX permissions')
    def test_output_write_is_readable_by_other_users(self):
        # A root container writes the report; the extension reads it as the host user.
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'profile.json'
            write_json_atomic(out, {'schema': 3})
            self.assertEqual(out.stat().st_mode & 0o777, 0o644)

    def test_output_write_never_follows_a_planted_link(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            victim = root / 'victim.txt'
            victim.write_text('USER DATA')
            out = root / '.pmg' / 'profile.json'
            out.parent.mkdir()
            (root / '.pmg' / 'profile.json.tmp').symlink_to(victim)    # the old fixed temporary name
            write_json_atomic(out, {'schema': 3})
            self.assertEqual(victim.read_text(), 'USER DATA', 'the temporary file is never a planted link')
            out.unlink()
            out.symlink_to(victim)
            write_json_atomic(out, {'schema': 3})
            self.assertEqual(victim.read_text(), 'USER DATA', 'a link at the output is replaced, not written through')
            self.assertFalse(out.is_symlink())
            self.assertEqual(json.loads(out.read_text()), {'schema': 3})
            self.assertEqual(sorted(p.name for p in out.parent.iterdir()), ['profile.json', 'profile.json.tmp'],
                             'no temporary file is left behind')

    def test_profiler_refuses_a_linked_pmg_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            project, elsewhere = Path(tmp) / 'project', Path(tmp) / 'elsewhere'
            project.mkdir()
            elsewhere.mkdir()
            (project / '.pmg').symlink_to(elsewhere)
            (project / 'main.py').write_text('open("ran", "w").close()\n')
            r = subprocess.run([sys.executable, str(PROFILER), '--out', str(project / '.pmg' / 'profile.json'),
                                str(project / 'main.py')], cwd=tmp, capture_output=True, text=True, timeout=30)
            self.assertEqual(r.returncode, 2, r.stderr)
            self.assertIn('symbolic link or a file', r.stderr)
            self.assertEqual(list(elsewhere.iterdir()), [], 'nothing is written through the link')
            self.assertFalse((Path(tmp) / 'ran').exists(), 'the script does not run')
            linked = Path(tmp) / 'results'                 # any other linked folder is the user's own choice
            linked.symlink_to(elsewhere)
            r = subprocess.run([sys.executable, str(PROFILER), '--memory-guard', 'off', '--out', str(linked / 'p.json'),
                                str(project / 'main.py')], cwd=tmp, capture_output=True, text=True, timeout=30)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertTrue((elsewhere / 'p.json').exists())

    def test_report_states_stack_sampling(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, report = self.run_script(Path(tmp), 'import time\ntime.sleep(0.05)\n', guard='off')
        if system.free_threaded_build():
            self.assertFalse(report['stack_sampling']['active'])
            self.assertIn('free-threaded', report['stack_sampling']['reason'])
        else:
            self.assertEqual(report['stack_sampling'], {'active': True, 'reason': None})

    def test_script_stopping_tracemalloc_keeps_profile(self):
        # probe.py-style measurement: a nested start() is a no-op, but stop() ends the profiler's tracing.
        source = ('import time, tracemalloc\n'
                  'keep = [bytearray(1 << 20) for _ in range(4)]\n'
                  'time.sleep(0.3)\n'
                  'tracemalloc.start()\n'
                  'tracemalloc.stop()\n'
                  't = time.perf_counter()\n'
                  'while time.perf_counter() - t < 0.3:\n'
                  '    pass\n')
        with tempfile.TemporaryDirectory() as tmp:
            script, report = self.run_script(Path(tmp), source, memory='precise')
            self.assertIsNone(report['sampler_error'])
            self.assertGreater(report['memory_tracing_lost_s'], 0.2)
            lines = report['files'][str(script)]
            self.assertFalse([ln for ln, e in lines.items() if e.get('leak_runs')], 'no leak claims without an exit snapshot')
            if not system.free_threaded_build():       # no sampled time per line there
                self.assertGreater(sum(lines.get(n, {}).get('samples', 0) for n in ('7', '8')), 0,
                                   'timing continues after tracing stops')

    def test_timeline_memory_is_bounded_and_evenly_spaced(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = profiler.Profiler(tmp, .01, 'fast')
            for i in range(100_000):                     # ~17 min of samples at the default interval
                p.timeline.record((i * .01, 0.0, 0.0))
            self.assertLessEqual(len(p.timeline.points), TIMELINE_CAP)
            self.assertGreaterEqual(len(p.timeline.points), TIMELINE_CAP // 2)
            self.assertEqual(p.timeline.points[0][0], 0.0, 'the run start is kept')
            gaps = {round(b[0] - a[0], 6) for a, b in zip(p.timeline.points, p.timeline.points[1:])}
            self.assertEqual(len(gaps), 1, f'points stay evenly spaced: {sorted(gaps)[:5]}')

    def test_rss_peak_survives_timeline_thinning(self):
        # A short spike in a run that thins the timeline (cap lowered to 8); rss_peak_mb must keep it.
        def wait(seconds):
            t = time.perf_counter()
            while time.perf_counter() - t < seconds:
                pass
        with tempfile.TemporaryDirectory() as tmp, patch.object(timeline_module, 'TIMELINE_CAP', 8):
            p = profiler.Profiler(tmp, .005, 'fast')
            if p.sampler.rss_kind != 'current':
                self.skipTest('platform reports only a running RSS peak')
            p.start()
            wait(.3)
            spike = b'\x01' * (200 << 20)                 # written bytes, so the pages are resident
            during = p.sampler.rss()                              # baseline-independent: RSS while the spike lives
            wait(.15)
            del spike
            wait(.3)
            p.stop()
            report = p.report(str(Path(tmp) / 'main.py'))
        self.assertLessEqual(len(p.timeline.points), 8 + 1, 'bounded, plus the exit point')
        self.assertGreaterEqual(report['rss_peak_mb'], during / 1e6 - 1, 'peak includes the thinned-out spike')

    def test_single_walk_attributes_line_and_stack(self):
        # User code (under root) and library code (this test file, outside root) interleave.
        with tempfile.TemporaryDirectory() as tmp:
            p = profiler.Profiler(tmp, .01, 'off')
            user_file = str(Path(tmp) / 'user.py')
            ns = {}
            exec(compile('def rec(n, lib):\n    return lib(n)\n', user_file, 'exec'), ns)
            captured = {}

            def lib(n, depth=0):
                if depth:                                   # pure library recursion, no user frames
                    return lib(n, depth - 1)
                if n:
                    return ns['rec'](n - 1, lib)
                captured['frame'] = sys._getframe()
                return None

            ns['rec'](3, lib)
            loc, func, stack = p.sampler._walk(captured['frame'])
            names = [p.sampler._codes[stack[k]][1] for k in range(0, len(stack), 2)]
            users = [p.sampler._codes[stack[k]][3] for k in range(0, len(stack), 2)]
            self.assertEqual((loc, func), ((os.path.abspath(user_file), 2), ('rec', 1)), 'innermost user line')
            self.assertTrue(users[0] and not users[-1], 'stack runs from the outermost user frame to the active frame')
            self.assertEqual(names.count('rec'), 4)
            self.assertTrue(all(isinstance(v, int) for v in stack), 'sampler keys are flat ints')

            # A user frame under more than 128 library frames: attribution still finds it, the stack is empty.
            deep = {}
            def bottom(n, depth=150):
                if depth:
                    return bottom(n, depth - 1)
                deep['frame'] = sys._getframe()
            ns['rec'](0, bottom)
            loc, _, stack = p.sampler._walk(deep['frame'])
            self.assertEqual(loc, (os.path.abspath(user_file), 2))
            self.assertEqual(stack, ())
            self.assertTrue(p.sampler.stack_depth_limited)

    @needs_stacks
    def test_gil_holding_call_growth_stays_at_process_level(self):
        # Deterministic replacement for profiler_test's end-to-end sorted() check. A C call that
        # holds the GIL (sorted) lets the sampler in only when it returns, while its 12 MB copy is
        # still alive: the step in traced memory goes to the call's line, once. The 6 MB timsort
        # buffer freed inside the call is a spike below the threshold (the larger of 10 MiB and 25%
        # of traced memory, here 15 MB), so it is not charged.
        with tempfile.TemporaryDirectory() as tmp:
            p = profiler.Profiler(tmp, .01, 'precise')
            p.sampler.rss, p.sampler.rss_kind = lambda: 0, None
            build, call = (str(Path(tmp) / 'work.py'), 34), (str(Path(tmp) / 'work.py'), 16)
            MB = 1_000_000
            traced = iter([(48 * MB, 48 * MB),           # list built (attributed to the build line)
                           (60 * MB, 66 * MB),           # after sorted(): copy alive, buffer was the peak
                           (60 * MB, 66 * MB)])          # after the next sorted(): same level
            lines = iter([build, call, call])
            sleeps = []

            def sleep(_):
                sleeps.append(True)
                if len(sleeps) == 3:
                    p.sampler._stop.set()

            with patch.object(time, 'sleep', side_effect=sleep), \
                    patch.object(sys, '_current_frames', return_value={threading.get_ident() + 1: None}), \
                    patch.object(p.sampler, '_walk', side_effect=lambda _f: (next(lines), ('work', 1), ())), \
                    patch.object(tracemalloc, 'get_traced_memory', side_effect=lambda: next(traced)), \
                    patch.object(tracemalloc, 'reset_peak'), \
                    patch.object(tracemalloc, 'is_tracing', return_value=True), \
                    patch.object(tracemalloc, 'get_tracemalloc_memory', return_value=0), \
                    patch.object(p.memory, 'snapshot'):
                p.sampler._run()
            self.assertIsNone(p.sampler.sampler_error)
            self.assertEqual([point['traced_growth_bytes'] for point in p.timeline.memory_observations],
                             [48 * MB, 12 * MB, 0])
            self.assertEqual([point['transient_bytes'] for point in p.timeline.memory_observations],
                             [0, 6 * MB, 6 * MB])
            self.assertEqual(p.sampler.lines[build].traced_up, 0)
            self.assertEqual(p.sampler.lines[call].traced_up, 0, 'a sampled current line is not an allocation trace')

    @needs_stacks
    def test_snapshot_pause_is_not_charged_to_user_lines(self):
        # A precise snapshot holds the GIL, so the user thread only waits for it. That pause is profiler
        # overhead: the next sample must cover one interval, not interval + snapshot.
        with tempfile.TemporaryDirectory() as tmp:
            p = profiler.Profiler(tmp, .01, 'precise')
            p.sampler.rss, p.sampler.rss_kind = lambda: 0, None
            clock = [0.0]
            ident = threading.get_ident() + 1
            p.sampler._clocks[ident] = lambda: 1.0                  # blocked: no CPU time while the snapshot runs
            loc = (str(Path(tmp) / 'work.py'), 3)
            sleeps = []

            def sleep(seconds):
                clock[0] += seconds
                sleeps.append(True)
                if len(sleeps) == 3:
                    p.sampler._stop.set()

            def snapshot(_t):
                clock[0] += .5

            MB = 1_000_000
            with patch.object(time, 'sleep', side_effect=sleep), \
                    patch.object(time, 'perf_counter', side_effect=lambda: clock[0]), \
                    patch.object(time, 'process_time', return_value=0.0), \
                    patch.object(sys, '_current_frames', return_value={ident: None}), \
                    patch.object(p.sampler, '_walk', return_value=(loc, ('work', 1), ())), \
                    patch.object(tracemalloc, 'get_traced_memory', return_value=(20 * MB, 20 * MB)), \
                    patch.object(tracemalloc, 'reset_peak'), \
                    patch.object(tracemalloc, 'is_tracing', return_value=True), \
                    patch.object(tracemalloc, 'get_tracemalloc_memory', return_value=0), \
                    patch.object(p.memory, 'snapshot', side_effect=snapshot):
                p.sampler._run()
            self.assertIsNone(p.sampler.sampler_error)
            self.assertGreater(p.memory.snap_cost, .4, 'the first sample saw a 20 MB spike and snapshotted')
            st = p.sampler.lines[loc]
            self.assertEqual(st.samples, 3)
            self.assertAlmostEqual(st.python_s + st.native_s + st.system_s + st.cpu_s, .03, places=6)

    @needs_stacks
    def test_tracemalloc_bookkeeping_is_not_counted_as_native_memory(self):
        # Scripted: each sample, traced memory +40 MB, tracemalloc bookkeeping +50 MB, RSS +100 MB, all on one
        # line. Bookkeeping is the profiler's memory, so the line's native estimate is 100 - 40 - 50 = 10 MB.
        MB = 1_000_000
        with tempfile.TemporaryDirectory() as tmp:
            p = profiler.Profiler(tmp, .01, 'precise')
            rss = iter([0, 100 * MB, 200 * MB, 300 * MB])
            p.sampler.rss, p.sampler.rss_kind = lambda: next(rss), 'current'
            traced = iter([(40 * MB, 40 * MB), (80 * MB, 80 * MB), (120 * MB, 120 * MB)])
            book = iter([50 * MB, 100 * MB, 150 * MB])
            loc, sleeps = (str(Path(tmp) / 'work.py'), 3), []

            def sleep(_):
                sleeps.append(True)
                if len(sleeps) == 3:
                    p.sampler._stop.set()
            with patch.object(time, 'sleep', side_effect=sleep), \
                    patch.object(sys, '_current_frames', return_value={threading.get_ident() + 1: None}), \
                    patch.object(p.sampler, '_walk', return_value=(loc, ('work', 1), (0, 3))), \
                    patch.object(tracemalloc, 'get_traced_memory', side_effect=lambda: next(traced)), \
                    patch.object(tracemalloc, 'get_tracemalloc_memory', side_effect=lambda: next(book)), \
                    patch.object(tracemalloc, 'reset_peak'), \
                    patch.object(tracemalloc, 'is_tracing', return_value=True), \
                    patch.object(p.memory, 'snapshot'):
                p.sampler._run()
            self.assertIsNone(p.sampler.sampler_error)
            st = p.sampler.lines[loc]
            self.assertEqual((st.rss_up, st.traced_up, st.book_up), (0, 0, 0))
            self.assertEqual(p.timeline.memory_observations[-1]['rss_bytes'], 300 * MB)
            self.assertEqual(p.timeline.memory_observations[-1]['bookkeeping_bytes'], 150 * MB)
            self.assertEqual(p.memory.book_max, 150 * MB)
            # The same sample also credits the growth to the thread's whole stack.
            key = (str(threading.get_ident() + 1), 'Thread', (0, 3))
            self.assertEqual(p.memory.alloc_stacks, {}, 'process growth cannot identify an allocating stack')

    def test_native_estimate_excludes_tracemalloc_bookkeeping_in_a_real_run(self):
        # 300k small dicts and no C extension: before, RSS growth minus traced growth was reported as
        # ~100 MB of "native" memory, which was tracemalloc's own bookkeeping.
        source = ('def build(n):\n'
                  '    return [{"id": str(i), "n": i} for i in range(n)]\n'
                  'DATA = build(300_000)\n')
        with tempfile.TemporaryDirectory() as tmp:
            # Attribution requires a completed capture of this bounded workload.
            # Guard interruption and profiler-inclusive budgets have separate witnesses.
            _, report = self.run_script(Path(tmp), source, memory='precise', guard='off')
            self.assertGreater(report['tracemalloc_peak_mb'], 20, 'bookkeeping is measured')
            self.assertIsNone(report['native_untraced_mb'],
                              'ambiguous residual is unavailable, not a measured zero '
                              f"(RSS {report['rss_start_mb']} -> {report['rss_peak_mb']} MB, traced peak "
                              f"{report['peak_traced_mb']} MB, bookkeeping {report['tracemalloc_peak_mb']} MB)")
            line = report['files'][next(iter(report['files']))]['2']
            self.assertNotIn('profiler_mb', line, 'profiler memory cannot be attributed to a user line')

    def test_native_estimate_excludes_snapshot_memory_the_allocator_kept(self):
        # reset_peak() keeps a snapshot's objects out of peak_traced, but RSS keeps the memory: the next
        # sample's RSS rose more than traced memory and bookkeeping did. Linux runs of the 300k-dict workload
        # above read a 146-150 MB residual against 72 MB of bookkeeping and exposed it as native memory.
        MB = 1_000_000
        rss0, book, traced, kept = 25 * MB, 72 * MB, 81.5 * MB, 60 * MB

        def run(native_mb, native_in_snapshot_interval_mb=0, after=(60 * MB, 50 * MB), then_native_mb=0):
            """Drive a snapshot sample, the sample after it and one more; return the native estimate."""
            with tempfile.TemporaryDirectory() as tmp:
                p = profiler.Profiler(tmp, .01, 'precise')
            m = p.memory
            # This test is about the estimate, not the snapshot budget. A free-threaded build starts with
            # a far higher cost per byte (MemoryTracker), which keeps the first snapshot of 40 MB of
            # bookkeeping out of the budget, so every build gets the starting rate of a GIL build here.
            m.snap_rate = 8e-9
            readings = iter([(40 * MB, 40 * MB), (after[0], after[0]), (after[0], after[0])])
            books = iter([40 * MB, after[1], after[1]])
            with patch.object(tracemalloc, 'get_traced_memory', side_effect=lambda: next(readings)), \
                    patch.object(tracemalloc, 'get_tracemalloc_memory', side_effect=lambda: next(books)), \
                    patch.object(tracemalloc, 'is_tracing', return_value=True), \
                    patch.object(tracemalloc, 'reset_peak'), \
                    patch.object(m, 'snapshot'):
                state = m.sample(10.0, 0.0, {}, {}, None, 150 * MB, 'current', 0, 0, 0, 0.0, 0)
                self.assertTrue(m.snapped, 'the first sample takes a snapshot')
                # 20 MB traced and 10 MB bookkeeping growth, plus snapshot memory kept and any native growth.
                change = 30 * MB + kept + native_in_snapshot_interval_mb * MB
                state = m.sample(10.01, 0.0, {}, {}, None, 150 * MB + change, 'current', change, *state)
                self.assertFalse(m.snapped, 'the second sample takes no snapshot')
                later = then_native_mb * MB      # growth in an interval that follows no snapshot
                m.sample(10.02, 0.0, {}, {}, None, 150 * MB + change + later, 'current', later, *state)
            m.peak_traced, m.book_max = traced, book
            return m.native_estimate(rss0 + traced + book + native_mb * MB, rss0)

        self.assertIsNone(run(146.3), 'a residual within the bookkeeping and the kept snapshot memory is ambiguous')
        self.assertEqual(run(300), 300 * MB, 'a residual beyond both is still reported, unchanged')
        # Native buffers growing while the snapshot ran cannot pass as snapshot memory: at most 2.5 times the
        # snapshot's 40 MB of bookkeeping (100 MB) widens the margin, so 300 MB stays above 144 + 100 MB.
        self.assertEqual(run(300, native_in_snapshot_interval_mb=240), 300 * MB)
        # Memory the program freed meanwhile stays in the maxima, not in snapshot memory: traced memory and
        # bookkeeping falling by 40 MB each, with RSS rising 90 MB, keeps the margin at 144 + 90 MB.
        self.assertEqual(run(240, after=(0, 0)), 240 * MB, 'freed memory is not snapshot memory')
        # The margin is exactly what was measured: 144 MB plus the kept 60 MB, not the whole RSS change
        # (signs), not growth after a sample without a snapshot, and capped by the snapshot's bookkeeping
        # (40 MB), not by the bookkeeping read afterwards (50 MB).
        self.assertEqual(run(210), 210 * MB, 'the margin is the kept 60 MB, not the RSS change plus growth')
        self.assertEqual(run(260, native_in_snapshot_interval_mb=240), 260 * MB, 'capped by the snapshot bookkeeping')
        self.assertEqual(run(210, then_native_mb=200), 210 * MB,
                         'growth after a sample without a snapshot is not snapshot memory')

    @needs_stacks
    def test_timeline_points_carry_the_main_thread_stack(self):
        source = ('import time\n'
                  'def phase_one():\n'
                  '    time.sleep(0.4)\n'
                  'def phase_two():\n'
                  '    time.sleep(0.4)\n'
                  'phase_one()\n'
                  'phase_two()\n')
        with tempfile.TemporaryDirectory() as tmp:
            _, report = self.run_script(Path(tmp), source, memory='fast')
            self.assertEqual(len(report['timeline_stacks']), len(report['timeline']))
            frames, samples = report['stacks']['frames'], report['stacks']['samples']
            names = [frames[samples[i]['frames'][-1]]['name'] if i >= 0 else None for i in report['timeline_stacks']]
            seen = [n for i, n in enumerate(names) if n and (i == 0 or names[i - 1] != n)]
            self.assertEqual(seen[:2], ['phase_one', 'phase_two'], 'phases appear in time order')
            self.assertIsNone(names[-1], 'the exit point has no stack')

    @unittest.skipUnless(hasattr(sys, 'monitoring'), 'needs Python 3.12+ sys.monitoring')
    def test_trace_function_traces_only_that_function(self):
        source = ('KEEP = []\n'
                  'def outside():\n'
                  '    return [bytearray(1000) for _ in range(8000)]\n'
                  'def traced(n):\n'
                  '    data = [bytearray(1000) for _ in range(n)]\n'
                  '    KEEP.append(len(data))\n'
                  '    return len(data)\n'
                  'def fails():\n'
                  '    x = [bytearray(1000) for _ in range(3000)]\n'
                  '    raise ValueError(len(x))\n'
                  'def rec(k):\n'
                  '    return 0 if k == 0 else rec(k - 1)\n'
                  'for _ in range(3):\n'
                  '    outside()\n'
                  '    traced(20000)\n'
                  'try:\n'
                  '    fails()\n'
                  'except ValueError:\n'
                  '    pass\n'
                  'outside()\n'
                  'rec(5)\n')
        def run(name):
            with tempfile.TemporaryDirectory() as tmp:
                script = Path(tmp) / 'main.py'
                script.write_text(source)
                out = Path(tmp) / 'profile.json'
                r = subprocess.run([sys.executable, str(PROFILER), '--memory', 'precise', '--trace-function', name,
                                    '--root', tmp, '--out', str(out), str(script)], capture_output=True, text=True, timeout=60)
                self.assertEqual(r.returncode, 0, r.stderr)
                return json.loads(out.read_text())
        report = run('traced')
        self.assertEqual(report['trace_function']['calls'], 3, 'one traced window per outermost call')
        lines = report['files'][next(iter(report['files']))]
        self.assertGreater(report['peak_traced_mb'], 15, 'the traced function\'s ~20 MB list was seen')
        self.assertEqual(lines.get('3', {}).get('alloc_mb', 0), 0, 'outside() was never traced')
        self.assertIsNone(report['memory_tracing_lost_s'], 'tracing off between calls is not "lost"')
        self.assertFalse(any(e.get('leak_runs') for e in lines.values()), 'no leak claims across separate calls')
        self.assertIsNotNone(report['memory_stacks'], 'snapshots at the end of each traced call')
        # An exception ends the traced call, and tracing stops: the outside() call after it is not traced.
        report = run('fails')
        self.assertEqual(report['trace_function']['calls'], 1)
        lines = report['files'][next(iter(report['files']))]
        self.assertEqual(lines.get('3', {}).get('alloc_mb', 0), 0, 'tracing stopped when fails() raised')
        # Recursion: one window for the outermost call.
        self.assertEqual(run('rec')['trace_function']['calls'], 1)
        self.assertEqual(run('missing')['trace_function']['calls'], 0, 'a name never called is reported as 0 calls')

    @unittest.skipUnless(hasattr(sys, 'monitoring'), 'needs Python 3.12+ sys.monitoring')
    def test_trace_function_reports_no_native_estimate_and_counts_open_calls(self):
        # Python memory outside the traced function is untraced, so RSS minus traced memory would call
        # it native (measured: 219 MB of plain str). And a traced call still running in a daemon thread
        # at exit is counted up to exit.
        source = ('import threading, time\n'
                  'def outside(n):\n'
                  '    return [str(i) * 3 for i in range(n)]\n'
                  'def traced(seconds):\n'
                  '    time.sleep(seconds)\n'
                  'KEEP = outside(500_000)\n'
                  'threading.Thread(target=traced, args=(5,), daemon=True).start()\n'
                  'time.sleep(0.6)\n')
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / 'main.py'
            script.write_text(source)
            out = Path(tmp) / 'profile.json'
            r = subprocess.run([sys.executable, str(PROFILER), '--memory', 'precise', '--trace-function', 'traced',
                                '--root', tmp, '--out', str(out), str(script)], capture_output=True, text=True, timeout=60)
            self.assertEqual(r.returncode, 0, r.stderr)
            report = json.loads(out.read_text())
            self.assertIsNone(report['native_untraced_mb'], 'no native estimate when only one function is traced')
            self.assertEqual(report['trace_function']['calls'], 1)
            self.assertGreater(report['trace_function']['traced_s'], 0.3, 'the call still open at exit is counted')

    def test_trace_function_needs_precise_mode(self):
        r = subprocess.run([sys.executable, str(PROFILER), '--memory', 'fast', '--trace-function', 'x', 'main.py'],
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 2)
        self.assertIn('--trace-function needs --memory precise', r.stderr)

    def test_routine_snapshots_stay_within_budget_by_measured_cost(self):
        # Each snapshot really costs 0.3 s on 10 MB of bookkeeping (30 ns/byte), above the clamped 4-20 ns
        # prediction. The cap (10% of elapsed, at least 0.5 s) must hold against what was measured.
        with tempfile.TemporaryDirectory() as tmp:
            p = profiler.Profiler(tmp, .01, 'precise')
            p.sampler.rss, p.sampler.rss_kind = lambda: 0, None
            p.memory.snap_rate, p.memory._rate_bounds = 8e-9, (4e-9, 20e-9)   # the GIL-build prior (3.13t: 150 ns)
            clock, sleeps = [0.0], []

            def sleep(seconds):
                clock[0] += seconds
                sleeps.append(True)
                if len(sleeps) == 150:
                    p.sampler._stop.set()

            def snapshot(_t):
                clock[0] += .3
            with patch.object(time, 'sleep', side_effect=sleep), \
                    patch.object(time, 'perf_counter', side_effect=lambda: clock[0]), \
                    patch.object(time, 'process_time', return_value=0.0), \
                    patch.object(sys, '_current_frames', return_value={}), \
                    patch.object(tracemalloc, 'get_traced_memory', return_value=(2_000_000, 2_000_000)), \
                    patch.object(tracemalloc, 'get_tracemalloc_memory', return_value=10_000_000), \
                    patch.object(tracemalloc, 'reset_peak'), \
                    patch.object(tracemalloc, 'is_tracing', return_value=True), \
                    patch.object(p.memory, 'snapshot', side_effect=snapshot):
                p.sampler._run()
            self.assertIsNone(p.sampler.sampler_error)
            elapsed = clock[0]
            self.assertLessEqual(p.memory.snap_cost, max(0.10 * elapsed, 0.5) + 1e-9,
                                 f'{p.memory.snap_cost:.2f} s of snapshots in {elapsed:.2f} s exceeds the routine cap')
            self.assertGreaterEqual(p.memory.snap_cost, .3, 'the first snapshot is still taken')

    @needs_stacks
    def test_stack_samples_keep_thread_names(self):
        source = ('import threading, time\n'
                  'def busy_worker():\n'
                  '    t = time.perf_counter()\n'
                  '    while time.perf_counter() - t < 0.3:\n'
                  '        pass\n'
                  'w = threading.Thread(target=busy_worker, name="ingest-worker")\n'
                  'w.start()\n'
                  'w.join()\n')
        with tempfile.TemporaryDirectory() as tmp:
            _, report = self.run_script(Path(tmp), source)
            names = {s['thread_name'] for s in report['stacks']['samples']}
            self.assertIn('ingest-worker', names)
            self.assertLessEqual(names, {'MainThread', 'ingest-worker'}, 'thread names, not function names')

    def test_memory_stacks_attribute_bytes_to_call_paths(self):
        source = ('import time\n'
                  'def leaf(n):\n'
                  '    return [bytearray(1000) for _ in range(n)]\n'
                  'class Svc:\n'
                  '    def handle(self):\n'
                  '        return leaf(20_000)\n'
                  'keep = Svc().handle()\n'
                  'time.sleep(0.6)\n')
        with tempfile.TemporaryDirectory() as tmp:
            _, report = self.run_script(Path(tmp), source, memory='precise', frames='4')
        ms = report['memory_stacks']
        self.assertEqual(ms['depth'], 4)
        for name in ('peak', 'exit'):
            table = ms[name]
            self.assertEqual(sum(s['bytes'] for s in table['stacks']) + table['other_bytes'], table['total_bytes'],
                             f'{name}: kept stacks plus other add up to the total')
        self.assertLessEqual(ms['peak']['t'], ms['exit']['t'])
        top = max(ms['exit']['stacks'], key=lambda s: s['bytes'])
        names = [ms['frames'][i]['name'] for i in top['frames']]
        expected = ['<module>', 'Svc.handle', 'leaf'] + (['leaf.<listcomp>'] if sys.version_info < (3, 12) else [])
        self.assertEqual(names, expected, 'outermost first, named like the code objects the sampler records')
        self.assertGreater(top['bytes'], 20_000_000)
        handle = next(ms['frames'][i] for i in top['frames'] if ms['frames'][i]['name'] == 'Svc.handle')
        self.assertEqual((handle['first_line'], handle['user']), (5, True), 'first line of the def, as co_firstlineno')

    def test_memory_frame_names_match_code_objects(self):
        source = ('import functools\n'                 # 1
                  'def outer():\n'                    # 2
                  '    def inner():\n'                # 3
                  '        return 1\n'                # 4
                  '    return inner\n'                # 5
                  'class Svc:\n'                      # 6
                  '    LIMIT = 3\n'                   # 7
                  '    @functools.cache\n'            # 8
                  '    def run(self):\n'              # 9
                  '        f = lambda x: x\n'         # 10
                  '        return f\n'                # 11
                  'X = 1\n')                          # 12
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'mod.py'
            path.write_text(source)
            p = profiler.Profiler(tmp, .01, 'precise')
            got = {line: p.sources.function_at(str(path), line) for line in (4, 5, 7, 9, 10, 12)}
            self.assertEqual(got, {4: ('outer.inner', 3), 5: ('outer', 2), 7: ('Svc', 6),
                                   9: ('Svc.run', 8), 10: ('Svc.run.<lambda>', 10), 12: ('<module>', 1)})
            self.assertEqual(p.sources.function_at('<frozen importlib._bootstrap>', 5), ('', 5), 'no source: no name')
            self.assertEqual(p.sources.function_at(str(path), 10, enclosing=True), ('Svc.run', 8),
                             'the caller of a lambda on the same line is the enclosing function')

    def run_scripted_memory(self, levels_mb, book_bytes):
        """Drive the sampler with scripted traced-memory levels; return traced MB at each snapshot."""
        with tempfile.TemporaryDirectory() as tmp:
            p = profiler.Profiler(tmp, .01, 'precise')
            p.sampler.rss, p.sampler.rss_kind = lambda: 0, None
            levels = iter([(mb * 1_000_000, mb * 1_000_000) for mb in levels_mb])
            current, taken, sleeps = [0], [], []

            def traced():
                current[0] = next(levels)
                return current[0]

            def sleep(_):
                sleeps.append(True)
                if len(sleeps) == len(levels_mb):
                    p.sampler._stop.set()

            with patch.object(time, 'sleep', side_effect=sleep), \
                    patch.object(sys, '_current_frames', return_value={}), \
                    patch.object(tracemalloc, 'get_traced_memory', side_effect=traced), \
                    patch.object(tracemalloc, 'reset_peak'), \
                    patch.object(tracemalloc, 'is_tracing', return_value=True), \
                    patch.object(tracemalloc, 'get_tracemalloc_memory', return_value=book_bytes), \
                    patch.object(p.memory, 'snapshot', side_effect=lambda _t: taken.append(current[0][0] / 1e6)):
                p.sampler._run()
            self.assertIsNone(p.sampler.sampler_error)
            return taken, p

    def test_peak_capture_snapshots_on_doubling_and_plateau(self):
        # Gradual growth (no routine spike), a plateau at 17 MB for six samples, then release.
        taken, p = self.run_scripted_memory([1, 5, 9, 13, 17, 17, 17, 17, 17, 17, 1], book_bytes=1_000_000)
        self.assertEqual(taken, [9, 17], 'doubling at 9 MB, then the plateau at 17 MB, and nothing else')
        self.assertEqual(p.memory.peak_snapshots, 2)

    def test_peak_capture_respects_its_budget(self):
        taken, p = self.run_scripted_memory([1, 5, 9, 13, 17, 17, 17, 17, 17, 17, 1], book_bytes=10 ** 12)
        self.assertEqual((taken, p.memory.peak_snapshots), ([], 0), 'a predicted cost far over budget takes no snapshot')

    def test_diagnostics_helper_allocations_stay_with_the_calling_line(self):
        # pmg_diagnostics is not user code, but it is not the profiler's own memory either: a snapshot
        # passes over its frames to the line that called it, as when the profiler was one file.
        source = ('import time\n'
                  'import pmg_diagnostics\n'
                  'KEEP = []\n'
                  'def build():\n'
                  '    KEEP.append(pmg_diagnostics.allocate(20_000_000))\n'
                  'build()\n'
                  'time.sleep(0.3)\n')
        with tempfile.TemporaryDirectory() as tmp:
            script, report = self.run_script(Path(tmp), source, memory='precise', guard='off')
            lines = report['files'][str(script)]
            self.assertIn('5', lines, 'the calling line has an entry')
            self.assertGreaterEqual(lines['5']['end_mb'], 19.9, 'held memory is charged to the calling line')
            self.assertFalse(any('pmg_diagnostics' in path for path in report['files']),
                             'the helper is never reported as user code')
            stacks = report['memory_stacks']
            self.assertGreaterEqual(stacks['exit']['total_bytes'], 20_000_000,
                                    'the exit stack table keeps the helper allocation')

    def test_largest_objects_at_exit_by_holder(self):
        source = ('BIG = bytearray(20_000_000)\n'
                  'CACHE = {i: bytearray(100_000) for i in range(100)}\n'
                  'small = [1, 2, 3]\n'
                  'class Svc:\n'
                  '    def __init__(self):\n'
                  '        self.history = [bytearray(50_000) for _ in range(200)]\n'
                  'class Opaque:\n'                      # stands in for a library that does not report its memory
                  '    def __init__(self):\n'
                  '        self._buffer = None\n'
                  '    def __sizeof__(self):\n'
                  '        return 64\n'
                  'svc = Svc()\n'
                  'opaque = Opaque()\n')
        with tempfile.TemporaryDirectory() as tmp:
            _, report = self.run_script(Path(tmp), source, memory='fast')
        largest = report['largest_objects']
        self.assertTrue(largest['complete'])
        by = {o['holder']: o for o in largest['objects']}
        self.assertEqual(by['global BIG']['type'], 'bytearray')
        self.assertAlmostEqual(by['global BIG']['mb'], 20, delta=1)
        self.assertEqual((by['global CACHE']['type'], by['global CACHE']['items']), ('dict', 100))
        self.assertAlmostEqual(by['global CACHE']['mb'], 10, delta=1, msg='a container counts its items one level deep')
        self.assertAlmostEqual(by['global svc.history']['mb'], 10, delta=1, msg='reachable owner path')
        self.assertNotIn('global small', by, 'under 1 MB is not listed')
        self.assertNotIn('global opaque', by, 'an object reporting a tiny size is not claimed to be large')
        self.assertEqual([o['holder'] for o in largest['objects']][:1], ['global BIG'], 'largest first')

    def test_container_sizes_are_extrapolated_past_the_sample(self):
        size, items, estimated = sized([bytearray(1000) for _ in range(25_000)])
        self.assertEqual((items, estimated), (25_000, True))
        self.assertAlmostEqual(size / 25_000, 1000 + 57 + 8, delta=40)

    def test_sampler_failure_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = profiler.Profiler(tmp, .01, 'off')
            with patch.object(p.sampler, '_sample_loop', side_effect=ValueError('boom')):
                p.sampler._run()
            self.assertEqual(p.sampler.sampler_error, 'ValueError: boom')

    def test_optional_monitoring_reports_executed_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            script, report = self.run_script(Path(tmp),
                'total = 0\nfor i in range(200):\n    total += i\n', monitoring='lines')
            status = report['monitoring']
            self.assertEqual(status['requested'], 'lines')
            if hasattr(sys, 'monitoring'):
                self.assertTrue(status['active'], status)
                self.assertGreater(report['files'][str(script)]['3']['line_events'], 1)
            else:
                self.assertFalse(status['active'])
                self.assertEqual(status['reason'], 'requires Python 3.12+')

    def test_monitoring_disables_library_lines_and_counts_user_lines(self):
        mon = getattr(sys, 'monitoring', None)
        if mon is None:
            self.skipTest('sys.monitoring requires Python 3.12+')
        with tempfile.TemporaryDirectory() as tmp:
            p = profiler.Profiler(tmp, .01, 'off', monitoring='lines')
            p.monitor._disable = mon.DISABLE
            self.assertIs(p.monitor.on_line_event(json.dumps.__code__, 1), mon.DISABLE,
                          'stdlib lines switch themselves off after one event')
            user = str(Path(tmp) / 'work.py')
            code = compile('x = 1\n', user, 'exec')
            for _ in range(3):
                self.assertIsNone(p.monitor.on_line_event(code, 1), 'user lines keep reporting')
            self.assertEqual(p.monitor.events, {(os.path.abspath(user), 1): 3})

    def test_monitoring_busy_tool_falls_back_without_claiming_coverage(self):
        mon = getattr(sys, 'monitoring', None)
        if mon is None:
            self.skipTest('sys.monitoring requires Python 3.12+')
        with tempfile.TemporaryDirectory() as tmp, patch.object(mon, 'get_tool', return_value='another profiler'):
            p = profiler.Profiler(tmp, .01, 'off', monitoring='lines')
            p.monitor.enable()
            self.assertFalse(p.monitor.enabled)
            self.assertIn('already in use', p.monitor.reason)
            self.assertIsNone(p.monitor._tool)

    def test_monitoring_unavailable_falls_back(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(sys, 'monitoring', None,
                                                               create=True):
            p = profiler.Profiler(tmp, .01, 'off', monitoring='lines')
            p.monitor.enable()
            self.assertFalse(p.monitor.enabled)
            self.assertEqual(p.monitor.reason, 'requires Python 3.12+')

    def test_monitoring_releases_tool_and_callback(self):
        mon = getattr(sys, 'monitoring', None)
        if mon is None:
            self.skipTest('sys.monitoring requires Python 3.12+')
        tool = mon.PROFILER_ID
        if mon.get_tool(tool) is not None:
            self.skipTest('profiler tool ID already in use')
        with tempfile.TemporaryDirectory() as tmp:
            p = profiler.Profiler(tmp, .01, 'off', monitoring='lines')
            p.monitor.enable()
            try:
                self.assertTrue(p.monitor.enabled)
                self.assertNotEqual(mon.get_events(tool), 0)
            finally:
                p.monitor.disable()
            self.assertIsNone(mon.get_tool(tool))
            self.assertEqual(mon.get_events(tool), 0)

    @needs_stacks
    def test_changed_source_is_not_certified_fresh(self):
        for restore in (False, True):
            with self.subTest(restore=restore), tempfile.TemporaryDirectory() as tmp:
                script, report = self.run_script(Path(tmp),
                    'from pathlib import Path\nimport time\n'
                    'source = Path(__file__).read_bytes()\n'
                    'Path(__file__).write_text("# replacement source\\n")\n'
                    + ('Path(__file__).write_bytes(source)\n' if restore else '')
                    + 'time.sleep(0.12)\n')
                self.assertIn(str(script), report['files'])
                self.assertNotIn(str(script), report['file_hashes'])
                self.assertTrue(all('scope' not in e and 'assigns' not in e and 'calls' not in e
                                    for e in report['files'][str(script)].values()))

    @needs_stacks
    def test_import_changed_before_first_sample_is_stale(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            module = directory / 'helper.py'
            module.write_text('import time\ndef work():\n    time.sleep(0.12)\n')
            _, report = self.run_script(directory,
                'import helper\nfrom pathlib import Path\n'
                'Path(helper.__file__).write_text("# changed before helper is sampled\\n")\n'
                'helper.work()\n')
            self.assertIn(str(module), report['files'])
            self.assertNotIn(str(module), report['file_hashes'])

    @needs_stacks
    def test_unchanged_import_and_crlf_source_have_matching_hashes(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            module = directory / 'helper.py'
            source = b'import time\r\ndef work():\r\n    time.sleep(0.12)\r\n'
            module.write_bytes(source)
            _, report = self.run_script(directory, 'import helper\nhelper.work()\n')
            self.assertEqual(report['file_hashes'][str(module)],
                             hashlib.sha1(source.replace(b'\r\n', b'\n')).hexdigest())

    @needs_stacks
    def test_created_and_deleted_sources_cannot_become_fresh(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            _, report = self.run_script(directory,
                'from pathlib import Path\n'
                'Path(__file__).with_name("helper.py").write_text("import time\\ndef work():\\n    time.sleep(0.12)\\n")\n'
                'import helper\nhelper.work()\nPath(__file__).unlink()\n')
            self.assertTrue(report['files'])
            self.assertEqual(report['file_hashes'], {})

    def test_peak_survives_sampler_reset(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, report = self.run_script(Path(tmp),
                'import time\ntime.sleep(0.1)\n'
                'data = bytearray(64_000_000)\ndel data\ntime.sleep(0.3)\n',
                memory='precise', interval='0.05')
            self.assertGreaterEqual(report['peak_traced_mb'], 64)
            spikes = [e['transient_bytes'] / 1e6 for e in report['memory_observations']
                      if e['transient_bytes'] is not None]
            self.assertGreaterEqual(report['peak_traced_mb'], max(spikes))

    def test_interval_peak_is_saved_before_reset(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = profiler.Profiler(tmp, .01, 'precise')
            p.sampler.rss, p.sampler.rss_kind = lambda: 0, None
            # One sample after an allocation has already been freed. The loop
            # must preserve its peak even though current traced memory is small.
            with patch.object(time, 'sleep', side_effect=lambda _: p.sampler._stop.set()), \
                    patch.object(sys, '_current_frames', return_value={}), \
                    patch.object(tracemalloc, 'get_traced_memory', return_value=(1000, 64_000_000)), \
                    patch.object(tracemalloc, 'reset_peak'), \
                    patch.object(tracemalloc, 'is_tracing', return_value=True), \
                    patch.object(tracemalloc, 'get_tracemalloc_memory', return_value=0), \
                    patch.object(p.memory, 'snapshot'):
                p.sampler._run()
            self.assertEqual(p.memory.peak_traced, 64_000_000)

    def test_metadata_change_invalidates_even_restored_mtime(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / 'file.py'
            script.write_text('old = 1\n')
            p = profiler.Profiler(tmp, .01, 'off')
            p.sources.remember()
            version = p.sources.source_version(str(script))
            before = script.stat()
            script.write_text('new = 2\n')
            os.utime(script, ns=(before.st_atime_ns, before.st_mtime_ns))
            self.assertIsNone(p.sources.unchanged(str(script)))
            # Simulate metadata that cannot distinguish the two contents (e.g.
            # restored mtime on a platform reporting creation time as ctime).
            with patch.object(p.sources, 'source_version', return_value=version):
                self.assertIsNone(p.sources.unchanged(str(script)))

    def test_source_is_parsed_once_per_reported_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / 'file.py'
            script.write_text('def work():\n    pass\n')
            p = profiler.Profiler(tmp, .01, 'off')
            p.start()
            p.stop()
            for line in (1, 2):
                st = LineStats()
                st.samples, st.func = 1, ('work', 1)
                p.sampler.lines[(str(script), line)] = st
            with patch.object(p.sources, 'symbols', wraps=p.sources.symbols) as symbols:
                p.report(str(script))
                self.assertEqual(symbols.call_count, 1)

    def test_worker_shutdown_is_included_without_joining_idle_executors(self):
        for start in ('threading.Thread(target=work).start()',
                      'pool = ThreadPoolExecutor()\npool.submit(work)'):
            with self.subTest(start=start), tempfile.TemporaryDirectory() as tmp:
                _, report = self.run_script(Path(tmp),
                    'import threading, time\nfrom concurrent.futures import ThreadPoolExecutor\n'
                    'def work():\n    time.sleep(.25)\n' + start + '\n')
                self.assertGreaterEqual(report['wall_s'], .24)
                if not system.free_threaded_build():   # no sampled stacks there
                    self.assertTrue(any(f['name'] == 'work' for f in report['stacks']['frames']))

    def test_cli_preserves_arguments_and_output_after_chdir(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'nested').mkdir()
            script = root / 'args.py'
            script.write_text('import sys, os\nassert sys.argv[1:] == ["--", "-input.txt"]\nos.chdir("nested")\n')
            r = subprocess.run([sys.executable, str(PROFILER), '--out', 'result.json',
                                str(script), '--', '-input.txt'], cwd=tmp, capture_output=True, text=True, timeout=15)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertTrue((root / 'result.json').exists())
            self.assertFalse((root / 'nested' / 'result.json').exists())

    def test_source_hash_uses_decoded_text(self):
        for encoding in ('utf-8-sig', 'latin-1'):
            text = '# coding: ' + encoding + '\nname = "café"\n'
            self.assertEqual(SourceFiles.text_hash(text.encode(encoding)),
                             hashlib.sha1(text.encode('utf-8')).hexdigest())

    @needs_stacks
    def test_stacks_preserve_call_paths_and_full_function_extent(self):
        with tempfile.TemporaryDirectory() as tmp:
            # Each call path must last several sampler periods. A period is the 10 ms interval plus
            # the host's timer overshoot: 2.5 ms on a desktop, but 40-90 ms on macOS CI runners and
            # 70-108 ms at background priority, where a 0.08 s sleep fell between two samples in
            # 2 of 10 runs and its call path was never recorded.
            script, report = self.run_script(Path(tmp),
                'import time\ndef leaf():\n    time.sleep(.4)\n    return 42\n'
                'def left():\n    leaf()\ndef right():\n    leaf()\nleft()\nright()\n')
            frames = report['stacks']['frames']
            paths = [[frames[i]['name'] for i in row['frames']] for row in report['stacks']['samples']]
            self.assertTrue(any('left' in p and 'leaf' in p for p in paths), paths)
            self.assertTrue(any('right' in p and 'leaf' in p for p in paths), paths)
            self.assertEqual(report['functions'][str(script)]['2']['end_line'], 4)
            weights = sum(sum(s[k] for k in ('python_s', 'native_s', 'system_s', 'unsplit_s'))
                          for s in report['stacks']['samples'])
            lines = sum(e['time_s'] for values in report['files'].values() for e in values.values())
            self.assertAlmostEqual(weights, lines, delta=.002)

    def test_retention_evidence_distinguishes_growth_from_release(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / 'case.py'
            script.write_text('growth = []\nscratch = []\n')
            p = profiler.Profiler(tmp, .01, 'precise')
            p.start()
            p.stop()
            growth, scratch = (str(script), 1), (str(script), 2)
            p.memory.snapshots = [(i * .5, {growth: (i + 1) * 2_000_000,
                                    scratch: 10_000_000 if i < 2 else 0}, 0) for i in range(4)]
            for loc in (growth, scratch):
                p.sampler._stats(loc).samples = 1
            rows = p.report(str(script))['files'][str(script)]
            self.assertEqual(rows['1']['leak_runs'], 3)
            self.assertEqual(rows['1']['retention']['growth_mb'], 6)
            self.assertEqual(rows['2']['retention']['releases'], 1)
            self.assertNotIn('leak_runs', rows['2'])

    def test_windows_memory_readers_do_not_share_api_function_objects(self):
        # ctypes.windll.psapi is one object per process. guard.py set argtypes on its
        # GetProcessMemoryInfo, and the profiler's own reader then failed on windows-latest with
        # "expected LP_Counters instance instead of pointer to PMC". The Windows branches run here
        # against stand-in libraries; any use of ctypes.windll fails the test.
        import ctypes
        from pmg_profiler import guard

        class Function:
            def __init__(self, name):
                self.name, self.argtypes, self.restype = name, None, None

            def __call__(self, *args):
                if self.name != 'GetProcessMemoryInfo':
                    return 7                                  # a handle; other results are not read
                counters = args[1]._obj                       # the structure passed with byref()
                setattr(counters, counters._fields_[2][0], 456 << 20)   # peak working set
                setattr(counters, counters._fields_[3][0], 123 << 20)   # working set
                return 1

        class Library:
            loaded = []

            def __init__(self, name):
                self.name, self.functions = name, {}
                Library.loaded.append(self)

            def __getattr__(self, name):
                if name.startswith('__'):
                    raise AttributeError(name)
                return self.functions.setdefault(name, Function(name))

        class NoSharedLibraries:
            def __getattr__(self, name):
                raise AssertionError('ctypes.windll shares its function objects across the process')

        with patch.object(sys, 'platform', 'win32'), \
                patch.object(ctypes, 'WinDLL', Library, create=True), \
                patch.object(ctypes, 'windll', NoSharedLibraries(), create=True), \
                patch.object(guard, '_WINDOWS_MEMORY_API', None):
            read, kind = system.make_rss_reader()
            self.assertEqual((kind, read()), ('current', 123 << 20))
            self.assertEqual(guard.process_memory(1234), (123 << 20, 123 << 20))
            self.assertEqual(guard.process_memory(1234, peak=True)[0], 456 << 20)
            self.assertEqual(read(), 123 << 20, 'still readable after the guard configured its own function')
        readers = [library.functions['GetProcessMemoryInfo'] for library in Library.loaded if library.name == 'psapi']
        self.assertEqual(len(readers), 2, 'the profiler and the guard each load their own psapi')
        self.assertIsNot(readers[0].argtypes[1], readers[1].argtypes[1], 'each keeps its own structure type')

    def test_idle_timer_calibration_ignores_one_scheduling_pause(self):
        elapsed = [.0025] * 8 + [.1]
        ticks = [t for i, extra in enumerate(elapsed) for t in (float(i), i + .01 + extra)]
        with patch.object(time, 'sleep'), \
                patch.object(time, 'perf_counter', side_effect=ticks):
            self.assertAlmostEqual(system.sleep_overhead(.01), .0025)

    @needs_stacks
    def test_time_split_excludes_timer_and_sampler_overhead(self):
        cases = [('native', .0125, 0), ('native', .0125, .005), ('python', .0175, .005)]
        for expected, sleep_duration, sample_work in cases:
            with self.subTest(expected=expected, sample_work=sample_work), tempfile.TemporaryDirectory() as tmp:
                p = profiler.Profiler(tmp, .01, 'off')
                p.sampler.split, p.sampler.switch, p.sampler.sleep_overhead = True, .005, .0025
                p.sampler.rss, p.sampler.rss_kind = lambda: 0, None
                ident = threading.get_ident() + 1
                cpu = iter([1.0, 1.01])
                p.sampler._clocks[ident] = lambda: next(cpu)
                loc = (str(Path(tmp) / 'work.py'), 1)
                sleeps = []

                def sleep(_):
                    sleeps.append(True)
                    if len(sleeps) == 2:
                        p.sampler._stop.set()

                ticks = [0, 0, .0125, .0125 + sample_work, .0125 + sample_work + sleep_duration]
                with patch.object(time, 'sleep', side_effect=sleep), \
                        patch.object(time, 'perf_counter', side_effect=ticks), \
                        patch.object(sys, '_current_frames', return_value={ident: None}), \
                        patch.object(p.sampler, '_walk', return_value=(loc, ('work', 1), ())):
                    p.sampler._run()
                line = p.sampler.lines[loc]
                self.assertAlmostEqual(getattr(line, expected + '_s'), .01)
                other = 'python_s' if expected == 'native' else 'native_s'
                self.assertEqual(getattr(line, other), 0)

    @needs_stacks
    def test_gil_holding_call_is_native_from_scripted_timings(self):
        # Deterministic counterpart of profiler_test's sorted() line. A sampler can take no sample on a
        # line while a C call holds the GIL, so the workload check reports that line as not observed
        # when it has no entry; the classification itself is fixed here with scripted clocks. Both ways
        # the sampler sees a held GIL must give native time: a sleep that overshoots while it waits to
        # re-acquire the GIL, and a stall inside its own work after it lost the GIL there. The second
        # case sleeps 5 ms over its baseline, which alone reads as Python code yielding at the switch
        # interval, so only the stall can make it native.
        cases = [('sleep overshoot', .05, 0), ('stall in the sampler work', .0175, .05)]
        for name, sleep_duration, sample_work in cases:
            with self.subTest(signal=name), tempfile.TemporaryDirectory() as tmp:
                p = profiler.Profiler(tmp, .01, 'off')
                p.sampler.split, p.sampler.switch, p.sampler.sleep_overhead = True, .005, .0025
                p.sampler.rss, p.sampler.rss_kind = lambda: 0, None
                ident = threading.get_ident() + 1
                cpu = iter([1.0, 1.01])
                p.sampler._clocks[ident] = lambda: next(cpu)
                loc = (str(Path(tmp) / 'work.py'), 1)
                sleeps = []

                def sleep(_):
                    sleeps.append(True)
                    if len(sleeps) == 2:
                        p.sampler._stop.set()

                ticks = [0, 0, .0125, .0125 + sample_work, .0125 + sample_work + sleep_duration]
                with patch.object(time, 'sleep', side_effect=sleep), \
                        patch.object(time, 'perf_counter', side_effect=ticks), \
                        patch.object(time, 'thread_time', return_value=0.0), \
                        patch.object(sys, '_current_frames', return_value={ident: None}), \
                        patch.object(p.sampler, '_walk', return_value=(loc, ('work', 1), ())):
                    p.sampler._run()
                self.assertIsNone(p.sampler.sampler_error)
                line = p.sampler.lines[loc]
                self.assertAlmostEqual(line.native_s, .01)
                self.assertEqual(line.python_s, 0)


if __name__ == '__main__':
    unittest.main()
