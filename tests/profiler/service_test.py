"""Service mode: environment variables switch on one profile per call of an entry function inside a
long-running process, without changing its command (pmg_service/sitecustomize.py, pmg_profiler/service.py).

Run: python3 tests/profiler/service_test.py
"""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import sysconfig
import tempfile
import threading
import unittest

ROOT = Path(__file__).resolve().parents[2]
HOOK = ROOT / 'src' / 'python' / 'pmg_service'
sys.path.insert(0, str(ROOT / 'src' / 'python'))
from pmg_profiler import service  # noqa: E402

# A free-threaded build samples no time per line: the profile says so in `stack_sampling`, and a call
# profiled in fast mode has no line data. There, these tests check everything but the sampled lines.
SAMPLED = not sysconfig.get_config_var('Py_GIL_DISABLED')

# The shape of the integration framework: the server imports the pipeline function by name.
CORE = '''
import time

def run_pipeline_steps(rows):
    total = 0
    for i in range(rows):
        total += i % 7
    if rows < 0:
        raise ValueError("negative")
    return total

async def run_async(rows):
    return run_pipeline_steps(rows)

class Runner:
    @staticmethod
    def run(rows):
        return run_pipeline_steps(rows)
'''
SERVER = '''
import json, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from framework.core import run_pipeline_steps

class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        config = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        try:
            body = json.dumps({"total": run_pipeline_steps(config["rows"])}).encode()
            self.send_response(200)
        except ValueError:
            body = b"{}"
            self.send_response(400)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass

print("ready", flush=True)
ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), Handler).serve_forever()
'''


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def post(port, rows):
    body = json.dumps({'rows': rows}).encode()
    with socket.create_connection(('127.0.0.1', port), timeout=60) as s:
        s.sendall(b'POST /api/runPipelineStep HTTP/1.0\r\nContent-Length: %d\r\n\r\n' % len(body) + body)
        return s.recv(4096).split(b' ')[1]


def environment(folder, **extra):
    env = {k: v for k, v in os.environ.items() if not k.startswith('PMG_')}
    env.update({'PYTHONPATH': str(HOOK), 'PMG_PROFILE': '1', 'PMG_PROFILE_OUT': str(folder / 'profiles'),
                'PMG_PROFILE_ENTRY': 'framework.core:run_pipeline_steps', 'PMG_PROFILE_SERVICE': 'framework',
                'PMG_PROFILE_ROOTS': str(folder)})
    env.update(extra)
    return env


def write_app(folder):
    (folder / 'framework').mkdir()
    (folder / 'framework' / '__init__.py').write_text('')
    (folder / 'framework' / 'core.py').write_text(CORE)
    (folder / 'server.py').write_text(SERVER)


class Configuration(unittest.TestCase):
    def test_off_without_the_switch(self):
        self.assertIsNone(service.config_from_env({'PMG_PROFILE_OUT': '/x', 'PMG_PROFILE_ENTRY': 'a:b'}))
        self.assertIsNone(service.config_from_env({'PMG_PROFILE': 'true', 'PMG_PROFILE_OUT': '/x', 'PMG_PROFILE_ENTRY': 'a:b'}))

    def test_values_are_checked(self):
        good = {'PMG_PROFILE': '1', 'PMG_PROFILE_OUT': '/out', 'PMG_PROFILE_ENTRY': 'pkg.jobs:Runner.run'}
        config = service.config_from_env(good)
        self.assertEqual((config.module, config.qualname, config.memory), ('pkg.jobs', 'Runner.run', 'fast'))
        for change, text in (({'PMG_PROFILE_ENTRY': 'pkg.jobs.run'}, 'module:function'),
                             ({'PMG_PROFILE_ENTRY': 'pkg jobs:run'}, 'module:function'),
                             ({'PMG_PROFILE_OUT': ''}, 'PMG_PROFILE_OUT'),
                             ({'PMG_PROFILE_MEMORY': 'heavy'}, 'PMG_PROFILE_MEMORY'),
                             ({'PMG_PROFILE_SERVICE': '../up'}, 'PMG_PROFILE_SERVICE')):
            with self.assertRaisesRegex(ValueError, text):
                service.config_from_env({**good, **change})


class InAService(unittest.TestCase):
    def test_one_profile_per_call_and_the_service_goes_on(self):
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name).resolve()
            write_app(folder)
            port = free_port()
            server = subprocess.Popen([sys.executable, 'server.py', str(port)], cwd=folder, env=environment(folder),
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            try:
                self.assertEqual(server.stdout.readline().strip(), 'ready')
                self.assertEqual([post(port, 3_000_000) for _ in range(3)], [b'200'] * 3)
                self.assertEqual(post(port, -1), b'400')           # the call raises: still profiled
                # Two calls at once: one is profiled, the other runs unprofiled and is counted.
                results = []
                threads = [threading.Thread(target=lambda: results.append(post(port, 3_000_000))) for _ in range(2)]
                for t in threads:
                    t.start()
                for t in threads:
                    t.join()
                self.assertEqual(results, [b'200', b'200'])
                self.assertEqual(post(port, 100_000), b'200')
            finally:
                server.terminate()
                _, err = server.communicate(timeout=30)
            profiles = sorted((folder / 'profiles' / 'framework').glob('*.json'),
                              key=lambda p: int(p.stem.split('-')[1]))
            self.assertEqual(len(profiles), 6, err)
            data = [json.loads(p.read_text()) for p in profiles]
            calls = [d['run']['service'] for d in data]
            self.assertEqual([c['call'] for c in calls], [1, 2, 3, 4, 5, 6])
            self.assertEqual([c['outcome'] for c in calls[:4]], ['returned'] * 3 + ['raised ValueError'])
            self.assertEqual([c['skipped_concurrent_calls'] for c in calls], [0, 0, 0, 0, 1, 0],
                             'the call that started during the fifth profile ran unprofiled and is counted there')
            self.assertEqual({c['entry'] for c in calls}, {'framework.core:run_pipeline_steps'})
            core = str(folder / 'framework' / 'core.py')
            self.assertEqual(data[0]['script'], core)
            if SAMPLED:
                self.assertIn(core, data[0]['files'], 'the pipeline lines are measured')
                self.assertGreater(sum(e['time_s'] for e in data[0]['files'][core].values()), 0)
            else:
                self.assertEqual([d['stack_sampling']['active'] for d in data], [False] * 6,
                                 'a free-threaded build says that it sampled no time')
            # Only the calling thread: the server's main thread, waiting in serve_forever (line 23), is not
            # sampled. The call site (line 10) can get a sample of the profiler's own start and stop.
            for profile in data[:3]:
                self.assertLessEqual(set(profile['files'].get(str(folder / 'server.py'), {})), {'10'})
                times = {path: sum(e['time_s'] for e in lines.values()) for path, lines in profile['files'].items()}
                if SAMPLED:
                    self.assertGreater(times[core], sum(times.values()) / 2, times)
            self.assertEqual(data[0]['run']['roots'], [str(folder)])
            self.assertIn('[pmg] service profiling is on in process', err)
            self.assertIn('[pmg] profiling calls of framework.core:run_pipeline_steps', err)

    def run_once(self, folder, entry, code, **extra):
        script = folder / 'job.py'
        script.write_text(code)
        run = subprocess.run([sys.executable, 'job.py'], cwd=folder, env=environment(folder, PMG_PROFILE_ENTRY=entry, **extra),
                             capture_output=True, text=True, timeout=120)
        return run, sorted((folder / 'profiles' / 'framework').glob('*.json'))

    def test_async_functions_methods_and_precise_mode(self):
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name).resolve()
            write_app(folder)
            run, profiles = self.run_once(
                folder, 'framework.core:run_async',
                'import asyncio\nfrom framework.core import run_async\nprint(asyncio.run(run_async(200_000)))\n',
                PMG_PROFILE_MEMORY='precise')
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual(len(profiles), 1, run.stderr)
            profile = json.loads(profiles[0].read_text())
            self.assertEqual((profile['memory_mode'], profile['run']['service']['outcome']), ('precise', 'returned'))
            for p in profiles:
                p.unlink()
            run, profiles = self.run_once(folder, 'framework.core:Runner.run',
                                          'from framework.core import Runner\nprint(Runner.run(1000), Runner().run(10))\n')
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertIn('2997 24', run.stdout, 'a static method still works when called on the class and on an instance')
            self.assertEqual(len(profiles), 2, run.stderr)

    def test_switched_off_wrong_or_missing(self):
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name).resolve()
            write_app(folder)
            code = 'from framework.core import run_pipeline_steps\nprint(run_pipeline_steps(10))\n'
            run, profiles = self.run_once(folder, 'framework.core:run_pipeline_steps', code, PMG_PROFILE='0')
            self.assertEqual((run.returncode, run.stderr, profiles), (0, '', []), 'off: not a line, not a file')
            run, profiles = self.run_once(folder, 'framework.core:missing', code)
            self.assertEqual((run.returncode, profiles), (0, []))
            self.assertIn('framework.core:missing: no such function', run.stderr)
            run, profiles = self.run_once(folder, 'nonsense', code)
            self.assertEqual((run.returncode, profiles), (0, []), 'a wrong setting never stops the program')
            self.assertIn('service profiling is not on: PMG_PROFILE_ENTRY must be module:function', run.stderr)

    def test_an_existing_sitecustomize_still_runs(self):
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name).resolve()
            write_app(folder)
            other = folder / 'image_site'
            other.mkdir()
            (other / 'sitecustomize.py').write_text('import builtins\nbuiltins.IMAGE_HOOK = True\n')
            env = environment(folder)
            env['PYTHONPATH'] = os.pathsep.join([str(HOOK), str(other)])
            run = subprocess.run([sys.executable, '-c', 'print(IMAGE_HOOK)'], cwd=folder, env=env,
                                 capture_output=True, text=True, timeout=60)
            self.assertEqual(run.stdout.strip(), 'True', run.stderr)


if __name__ == '__main__':
    unittest.main()
