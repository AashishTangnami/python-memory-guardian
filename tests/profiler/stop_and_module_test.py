"""The profiler on long-running programs and modules: stopping with Ctrl+C or SIGTERM keeps the line
data, with and without the memory guard, `-m module` runs a module or a package as `python -m`, and
`--root` given more than once makes code in several repositories count as your code.

Run: python3 tests/profiler/stop_and_module_test.py
"""
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import sysconfig
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[2]
PROFILER = ROOT / 'src' / 'python' / 'pmg_profile.py'
# A free-threaded build samples no time per line: the profile says so in `stack_sampling`, and a run
# in fast mode has no line data. There, these tests check everything but the sampled lines.
SAMPLED = not sysconfig.get_config_var('Py_GIL_DISABLED')

# A server that does real work per request, the shape of an API that runs a pipeline step.
SERVER = '''
import json, sys
from http.server import BaseHTTPRequestHandler, HTTPServer

def pipeline(rows):
    total = 0
    for i in range(rows):
        total += sum(range(i % 500))
    return total

class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        size = int(self.headers["Content-Length"])
        config = json.loads(self.rfile.read(size))
        body = json.dumps({"total": pipeline(config["rows"])}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass

HTTPServer(("127.0.0.1", int(sys.argv[1])), Handler).serve_forever()
'''


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def post(port, rows):
    body = json.dumps({'rows': rows}).encode()
    with socket.create_connection(('127.0.0.1', port), timeout=60) as s:
        s.sendall(b'POST /api/runPipelineStep HTTP/1.0\r\nContent-Length: %d\r\n\r\n' % len(body) + body)
        return s.recv(4096)


def line_times(profile, name):
    """Sampled seconds per line of the file `name` in the profile."""
    for path, lines in profile['files'].items():
        if os.path.basename(path) == name:
            return {int(no): line['time_s'] for no, line in lines.items()}
    return {}


def stop_with_its_program(process):
    """Kill a profiler that still runs, and the program that it profiles. Under the memory guard the
    program is in a session of its own (guard.supervise), so the group of `process` does not hold it.
    Left alive, it keeps the pipes of the test open, and the test then waits for them without end."""
    try:
        children = subprocess.run(['pgrep', '-P', str(process.pid)], capture_output=True, text=True, timeout=10).stdout.split()
    except (OSError, subprocess.SubprocessError):
        children = []
    for pid in [process.pid, *map(int, children)]:
        try:
            os.killpg(pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
    try:
        process.communicate(timeout=30)
    except subprocess.TimeoutExpired:       # another process holds the pipes: give them up, do not wait
        for stream in (process.stdout, process.stderr):
            stream.close()
        process.wait(timeout=30)


@unittest.skipIf(os.name != 'posix', 'sends POSIX signals to a process group')
class StopAServer(unittest.TestCase):
    def serve(self, folder, guard, stop_signal, whole_group):
        """Profile the server, send it work, stop it; (exit status, profile, stderr)."""
        (folder / 'server.py').write_text(SERVER)
        out = folder / 'profile.json'
        port = free_port()
        process = subprocess.Popen(
            [sys.executable, str(PROFILER), '--memory-guard', guard, '--out', str(out), 'server.py', str(port)],
            cwd=folder, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
        try:
            deadline = time.time() + 30
            while True:
                try:
                    socket.create_connection(('127.0.0.1', port), timeout=0.2).close()
                    break
                except OSError:
                    self.assertLess(time.time(), deadline, 'the server did not start')
                    time.sleep(0.1)
            for _ in range(3):
                self.assertIn(b'200', post(port, 200_000))
            if whole_group:
                os.killpg(process.pid, stop_signal)     # Ctrl+C in a terminal reaches the whole group
            else:
                os.kill(process.pid, stop_signal)       # docker stop signals one process
            _, err = process.communicate(timeout=90)
        finally:
            if process.poll() is None:
                stop_with_its_program(process)
        self.assertTrue(out.is_file(), err)
        return process.returncode, json.loads(out.read_text()), err

    def check_lines(self, profile, err):
        self.assertIsNone(profile.get('sampler_error'))
        if not SAMPLED:
            self.assertFalse(profile['stack_sampling']['active'], 'a free-threaded build says that it sampled no time')
            return
        times = line_times(profile, 'server.py')
        self.assertTrue(times, 'no line data for server.py: ' + str(profile.get('sampler_error')) + err)
        work = times.get(8, 0) + times.get(7, 0)       # the loop in pipeline()
        self.assertGreater(work, 0, times)

    def test_ctrl_c_with_the_guard_keeps_the_line_data(self):
        with tempfile.TemporaryDirectory() as folder:
            code, profile, err = self.serve(Path(folder), 'auto', signal.SIGINT, True)
            self.assertEqual(code, 130, err)
            self.check_lines(profile, err)
            guard = profile['memory_guard']
            self.assertEqual((guard['status'], guard['stop_reason'], guard['child_exit_code']),
                             ('stopped', 'interrupted', 130))

    def test_sigterm_with_the_guard_keeps_the_line_data(self):
        with tempfile.TemporaryDirectory() as folder:
            code, profile, err = self.serve(Path(folder), 'auto', signal.SIGTERM, False)
            self.assertEqual(code, 130, err)
            self.check_lines(profile, err)

    def test_ctrl_c_without_the_guard(self):
        with tempfile.TemporaryDirectory() as folder:
            code, profile, err = self.serve(Path(folder), 'off', signal.SIGINT, True)
            self.assertEqual(code, 130, err)
            self.check_lines(profile, err)

    def test_sigterm_without_the_guard_writes_the_profile(self):
        with tempfile.TemporaryDirectory() as folder:
            code, profile, err = self.serve(Path(folder), 'off', signal.SIGTERM, False)
            self.assertEqual(code, 143, err)
            self.check_lines(profile, err)


class RunAModule(unittest.TestCase):
    def profile(self, folder, *arguments):
        out = folder / 'profile.json'
        run = subprocess.run([sys.executable, str(PROFILER), '--memory-guard', 'off', '--out', str(out), *arguments],
                             cwd=folder, capture_output=True, text=True, timeout=120)
        return run, (json.loads(out.read_text()) if out.is_file() else None)

    def test_launcher_frames_exit_status_and_sampled_backend(self):
        # Extra launcher frames change the meaning of a bounded tracemalloc traceback.
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            (folder / 'job.py').write_text(
                'import sys\n'
                'frame = sys._getframe().f_back\n'
                'while frame:\n'
                '    print(frame.f_code.co_name)\n'
                '    frame = frame.f_back\n'
                'print("pmg_profiler.allocations" in sys.modules, "pmg_diagnostics" in sys.modules)\n'
                'sys.exit(7)\n')
            run, profile = self.profile(folder, '--memory', 'off', 'job.py', '--flag')
            self.assertEqual(run.returncode, 7, run.stderr)
            self.assertEqual(run.stdout.splitlines(), ['run', '<module>', 'False False'])
            self.assertEqual(profile['run']['argv'], ['--flag'])
            self.assertEqual(profile['allocation_backend']['backend'], 'sampled')
            self.assertFalse(profile['allocation_backend']['available'])
            self.assertIsNone(profile['diagnostics'])

    def test_a_module_and_a_package_run_as_python_m(self):
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            (folder / 'app').mkdir()
            (folder / 'app' / '__init__.py').write_text('LOADED = True\n')
            (folder / 'app' / 'job.py').write_text(
                'import sys\n'
                'from . import LOADED\n'
                'def work(n):\n'
                '    return sum(i * i for i in range(n))\n'
                'if __name__ == "__main__":\n'
                '    print(__name__, __package__, LOADED, sys.argv[1:], work(3_000_000))\n')
            (folder / 'app' / '__main__.py').write_text('import sys\nprint("package main", sys.argv[1:])\n')
            run, profile = self.profile(folder, '-m', 'app.job', '--rows', '5')
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertIn("__main__ app True ['--rows', '5']", run.stdout)
            self.assertEqual(profile['script'], str((folder / 'app' / 'job.py').resolve()))
            self.assertEqual(profile['run']['argv'], ['--rows', '5'])
            if SAMPLED:
                self.assertTrue(line_times(profile, 'job.py'), 'the module counts as your code under the current folder')
            self.assertEqual([Path(root).resolve() for root in profile['run']['roots']], [folder.resolve()],
                             'with -m, the current folder is the root of your code')
            run, profile = self.profile(folder, '-m', 'app', 'x')
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertIn("package main ['x']", run.stdout)
            self.assertEqual(Path(profile['script']).name, '__main__.py')

    def test_a_module_under_the_guard(self):
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            (folder / 'tool.py').write_text('print("ran", __name__)\n')
            out = folder / 'profile.json'
            run = subprocess.run([sys.executable, str(PROFILER), '--out', str(out), '-m', 'tool'],
                                 cwd=folder, capture_output=True, text=True, timeout=120)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertIn('ran __main__', run.stdout)
            self.assertEqual(json.loads(out.read_text())['memory_guard']['status'], 'completed')

    def test_usage_errors(self):
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            for arguments, text in ((['-m', 'no_such_module_here'], "No module named 'no_such_module_here'"),
                                    ([], 'a script or -m MODULE is required')):
                run, _ = self.profile(folder, *arguments)
                self.assertEqual(run.returncode, 2, run.stderr)
                self.assertIn(text, run.stderr)


class SeveralRoots(unittest.TestCase):
    def test_a_framework_in_another_folder_counts_with_a_second_root(self):
        with tempfile.TemporaryDirectory() as name:
            top = Path(name).resolve()
            (top / 'framework' / 'fw').mkdir(parents=True)
            (top / 'framework' / 'fw' / '__init__.py').write_text('')
            (top / 'framework' / 'fw' / 'pipeline.py').write_text(
                'def run(n):\n    total = 0\n    for i in range(n):\n        total += i * i\n    return total\n')
            (top / 'app').mkdir()
            (top / 'app' / 'main.py').write_text(
                'import sys\nsys.path.insert(0, "../framework")\nfrom fw.pipeline import run\nprint(run(3_000_000))\n')
            out = top / 'profile.json'

            def files(*roots, guard='off'):
                args = [a for root in roots for a in ('--root', root)]
                run = subprocess.run([sys.executable, str(PROFILER), '--memory-guard', guard, '--out', str(out), *args,
                                      'main.py'], cwd=top / 'app', capture_output=True, text=True, timeout=120)
                self.assertEqual(run.returncode, 0, run.stderr)
                profile = json.loads(out.read_text())
                return (sorted(str(Path(f).relative_to(top)) for f in profile['files']),
                        [str(Path(r).relative_to(top)) for r in profile['run']['roots']])

            main, pipeline = os.path.join('app', 'main.py'), os.path.join('framework', 'fw', 'pipeline.py')

            def check(found, measured, roots, message=None):
                """The roots always; the files with line data only where time per line is sampled."""
                self.assertEqual(found[1], roots, message)
                self.assertEqual(found[0], measured if SAMPLED else [], message)

            check(files(), [main], ['app'], 'default: the script folder only')
            check(files('.', '../framework'), [main, pipeline], ['app', 'framework'])
            check(files('.', '../framework', guard='auto'), [main, pipeline], ['app', 'framework'])
            check(files('..', '../framework'), [main, pipeline], ['.'], 'a folder inside another adds nothing')


if __name__ == '__main__':
    unittest.main()
