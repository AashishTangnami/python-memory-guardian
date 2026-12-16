"""Service mode in stand-ins for the environments it is meant for, built from the standard library:

- an ASGI-style asyncio server, as uvicorn runs FastAPI: a sync pipeline called inside `async def`, an
  `async` entry awaited by the handler, and work handed to a thread pool (FastAPI's BackgroundTasks);
- a reloader parent that runs the server as a child process (uvicorn --reload);
- an Azure-Functions-style host that starts its worker with its own PYTHONPATH, replacing or extending
  ours, and the remedy for the first case (the hook in the worker's site-packages);
- a profile written under one folder (the container's path) opened by the editor's own parser and path
  mapping against another folder (the host's copy);
- PMG_PROFILE_ROOTS separated by ';' as on Windows.

Run: python3 tests/profiler/service_environments_test.py
"""
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import sysconfig
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
HELPERS = ROOT / 'src' / 'python'
HOOK = HELPERS / 'pmg_service'
sys.path.insert(0, str(HELPERS))
from pmg_profiler import service  # noqa: E402

# A free-threaded build samples no time per line: the profile says so in `stack_sampling`, and a call
# profiled in fast mode has no line data. There, these tests check everything but the sampled lines.
SAMPLED = not sysconfig.get_config_var('Py_GIL_DISABLED')

CORE = '''
def run_pipeline_steps(rows):
    total = 0
    for i in range(rows):
        total += i % 7
    return total

async def run_async(rows):
    return run_pipeline_steps(rows)
'''

# An ASGI-style server: the shape of the integration framework's FastAPI executor under uvicorn.
ASGI = '''
import asyncio, json, sys
from framework.core import run_pipeline_steps, run_async

async def endpoint(reader, writer):
    head = await reader.readuntil(b"\\r\\n\\r\\n")
    length = int([line.split(b":")[1] for line in head.split(b"\\r\\n")
                  if line.lower().startswith(b"content-length")][0])
    config = json.loads(await reader.readexactly(length))
    if config["mode"] == "sync-in-async":       # run_pipeline_steps() called inside async def
        total = run_pipeline_steps(config["rows"])
    elif config["mode"] == "awaited":           # an async entry awaited by the handler
        total = await run_async(config["rows"])
    else:                                       # BackgroundTasks: a sync function in the thread pool
        total = await asyncio.get_running_loop().run_in_executor(None, run_pipeline_steps, config["rows"])
    body = json.dumps({"total": total}).encode()
    writer.write(b"HTTP/1.0 200 OK\\r\\nContent-Length: %d\\r\\n\\r\\n" % len(body) + body)
    await writer.drain()
    writer.close()

async def main(port):
    server = await asyncio.start_server(endpoint, "127.0.0.1", port)
    print("ready", flush=True)
    async with server:
        await server.serve_forever()

asyncio.run(main(int(sys.argv[1])))
'''

# uvicorn --reload: a parent process that runs the server as a child with the same environment.
RELOADER = '''
import subprocess, sys
child = subprocess.Popen([sys.executable, "asgi.py", sys.argv[1]], stdout=subprocess.PIPE, text=True)
print(child.stdout.readline().strip(), flush=True)
sys.stdin.read()                 # the test closes stdin to stop the reloader, on every platform
child.terminate()
child.wait()
'''

# An Azure-Functions-style host: it starts a Python worker with an environment of its own making.
HOST = '''
import os, subprocess, sys
mode, worker_python = sys.argv[1], sys.argv[2]
env = dict(os.environ)
host_path = os.path.join(os.getcwd(), "host_packages")
if mode == "replace":
    env["PYTHONPATH"] = host_path
elif mode == "append":
    env["PYTHONPATH"] = env.get("PYTHONPATH", "") + os.pathsep + host_path
sys.exit(subprocess.run([worker_python, "worker.py"], env=env).returncode)
'''
WORKER = '''
from framework.core import run_pipeline_steps
for invocation in range(3):            # three function invocations
    run_pipeline_steps(2_000_000)
print("worker done")
'''


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def post(port, **config):
    body = json.dumps(config).encode()
    with socket.create_connection(('127.0.0.1', port), timeout=60) as s:
        s.sendall(b'POST /api/runPipelineStep HTTP/1.0\r\nContent-Length: %d\r\n\r\n' % len(body) + body)
        reply = b''
        while chunk := s.recv(4096):
            reply += chunk
        return json.loads(reply.split(b'\r\n\r\n', 1)[1])['total']


def environment(folder, **extra):
    env = {k: v for k, v in os.environ.items() if not k.startswith('PMG_')}
    env.update({'PYTHONPATH': str(HOOK), 'PMG_PROFILE': '1', 'PMG_PROFILE_OUT': str(folder / 'profiles'),
                'PMG_PROFILE_ENTRY': 'framework.core:run_pipeline_steps', 'PMG_PROFILE_SERVICE': 'svc',
                'PMG_PROFILE_ROOTS': str(folder)})
    env.update(extra)
    return env


def app(folder):
    (folder / 'framework').mkdir()
    (folder / 'framework' / '__init__.py').write_text('')
    (folder / 'framework' / 'core.py').write_text(CORE)
    for name, text in (('asgi.py', ASGI), ('reloader.py', RELOADER), ('host.py', HOST), ('worker.py', WORKER)):
        (folder / name).write_text(text)
    (folder / 'host_packages').mkdir()


def profiles(folder):
    found = sorted((folder / 'profiles' / 'svc').glob('*.json'), key=lambda p: [int(x) for x in p.stem.split('-')])
    return [json.loads(p.read_text()) for p in found]


def serve(folder, script, env):
    port = free_port()
    server = subprocess.Popen([sys.executable, script, str(port)], cwd=folder, env=env,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    assert server.stdout.readline().strip() == 'ready', server.stderr.read()
    return server, port


def stop(server):
    server.terminate()
    try:
        return server.communicate(timeout=30)[1]
    except subprocess.TimeoutExpired:
        server.kill()
        return server.communicate()[1]


class UvicornStyle(unittest.TestCase):
    def test_sync_in_async_awaited_and_thread_pool_calls(self):
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name).resolve()
            app(folder)
            # The entry is the sync pipeline; the awaited case below goes through run_async, which calls it.
            server, port = serve(folder, 'asgi.py', environment(folder))
            try:
                expected = sum(i % 7 for i in range(5_000_000))
                for mode in ('sync-in-async', 'awaited', 'pool', 'pool'):
                    self.assertEqual(post(port, mode=mode, rows=5_000_000), expected)
            finally:
                err = stop(server)
            data = profiles(folder)
            self.assertEqual(len(data), 4, err)
            core = str(folder / 'framework' / 'core.py')
            threads = [d['run']['service']['thread'] for d in data]
            self.assertEqual(threads[0], threads[1], 'the event loop thread runs the first two calls')
            self.assertNotEqual(threads[2], threads[0], 'BackgroundTasks run in a pool thread')
            for d in data:
                times = {path: sum(e['time_s'] for e in lines.values()) for path, lines in d['files'].items()}
                if SAMPLED:
                    self.assertGreater(times.get(core, 0), sum(times.values()) / 2, (d['run']['service'], times))
                else:
                    self.assertFalse(d['stack_sampling']['active'], 'a free-threaded build says that it sampled no time')

    def test_an_async_entry_awaited_by_the_handler(self):
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name).resolve()
            app(folder)
            server, port = serve(folder, 'asgi.py', environment(folder, PMG_PROFILE_ENTRY='framework.core:run_async'))
            try:
                post(port, mode='awaited', rows=2_000_000)
                post(port, mode='sync-in-async', rows=10)        # not the entry: no profile
            finally:
                err = stop(server)
            data = profiles(folder)
            self.assertEqual([d['run']['service']['entry'] for d in data], ['framework.core:run_async'], err)
            if SAMPLED:
                self.assertIn(str(folder / 'framework' / 'core.py'), data[0]['files'])

    def test_a_reloader_child_process_profiles_with_its_own_process_id(self):
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name).resolve()
            app(folder)
            port = free_port()
            parent = subprocess.Popen([sys.executable, 'reloader.py', str(port)], cwd=folder, env=environment(folder),
                                      stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            try:
                self.assertEqual(parent.stdout.readline().strip(), 'ready')
                post(port, mode='sync-in-async', rows=1_000_000)
            finally:
                _, err = parent.communicate(input='', timeout=60)   # closing stdin stops parent and child
            data = profiles(folder)
            self.assertEqual(len(data), 1, err)
            self.assertNotEqual(data[0]['run']['service']['pid'], parent.pid, 'written by the child process')
            self.assertEqual(err.count('[pmg] service profiling is on'), 2, 'the hook loads in both processes')


class AzureFunctionsStyle(unittest.TestCase):
    def host(self, folder, mode, worker_python=sys.executable, **extra):
        run = subprocess.run([sys.executable, 'host.py', mode, worker_python], cwd=folder,
                             env=environment(folder, **extra), capture_output=True, text=True, timeout=180)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn('worker done', run.stdout)
        return run, profiles(folder)

    def test_a_host_that_extends_pythonpath_keeps_the_hook(self):
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name).resolve()
            app(folder)
            run, data = self.host(folder, 'append')
            self.assertEqual(len(data), 3, run.stderr)

    def test_a_host_that_replaces_pythonpath_drops_the_hook_and_site_packages_restores_it(self):
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name).resolve()
            app(folder)
            run, data = self.host(folder, 'replace')
            self.assertEqual(data, [], 'the worker never sees the hook')
            # Only the host (here a Python process too) reports the hook; the worker's line is missing.
            self.assertEqual(run.stderr.count('[pmg] service profiling is on in process'), 1, run.stderr)
            # The remedy: the hook in the worker interpreter's site-packages (in a container, a file
            # mount), with PMG_PROFILE_HELPERS naming the profiler's folder.
            venv = folder / 'worker-env'
            subprocess.run([sys.executable, '-m', 'venv', '--without-pip', str(venv)], check=True, timeout=180)
            python = venv / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
            purelib = subprocess.run([str(python), '-c', 'import sysconfig; print(sysconfig.get_paths()["purelib"])'],
                                     capture_output=True, text=True, check=True).stdout.strip()
            shutil.copy(HOOK / 'sitecustomize.py', Path(purelib) / 'sitecustomize.py')
            run, data = self.host(folder, 'replace', str(python), PMG_PROFILE_HELPERS=str(HELPERS))
            self.assertEqual(len(data), 3, run.stderr)
            self.assertEqual(run.stderr.count('[pmg] service profiling is on in process'), 2, 'host and worker')
            worker = {d['run']['service']['pid'] for d in data}
            self.assertEqual(len(worker), 1)
            self.assertIn(f'on in process {worker.pop()}', run.stderr, 'the log names the worker process')
            # Without PMG_PROFILE_HELPERS the copied hook cannot find the profiler, and says so.
            shutil.rmtree(folder / 'profiles')
            run, data = self.host(folder, 'replace', str(python))
            self.assertEqual(data, [])
            self.assertIn('set PMG_PROFILE_HELPERS', run.stderr)


@unittest.skipIf(shutil.which('node') is None or not (ROOT / 'out' / 'profile' / 'parse.js').is_file(),
                 'needs node and the compiled client (npm run compile)')
class OpenedInTheEditorFromAContainer(unittest.TestCase):
    def test_the_editor_parses_a_service_profile_and_maps_its_container_paths(self):
        with tempfile.TemporaryDirectory() as name:
            top = Path(name).resolve()
            container, host = top / 'container_root', top / 'host_checkout'
            container.mkdir()
            app(container)
            run = subprocess.run([sys.executable, 'worker.py'], cwd=container, env=environment(container),
                                 capture_output=True, text=True, timeout=120)
            self.assertEqual(run.returncode, 0, run.stderr)
            path = sorted((container / 'profiles' / 'svc').glob('*.json'))[0]
            shutil.copytree(container / 'framework', host / 'framework')
            script = f'''
const fs = require("fs");
const {{ parseProfile }} = require({json.dumps(str(ROOT / "out" / "profile" / "parse.js"))});
const {{ remapProfileKeys, toLocal }} = require({json.dumps(str(ROOT / "out" / "container" / "paths.js"))});
const p = parseProfile(fs.readFileSync({json.dumps(str(path))}, "utf8"));
if (!p) {{ console.log(JSON.stringify({{ parsed: false }})); process.exit(0); }}
const mappings = [{{ local: {json.dumps(str(host))}, container: {json.dumps(str(container))} }}];
const local = remapProfileKeys(p, k => toLocal(k, mappings));
console.log(JSON.stringify({{ parsed: true, service: p.run.service, files: Object.keys(local.files), script: local.script }}));
'''
            out = subprocess.run(['node', '-e', script], capture_output=True, text=True, timeout=60)
            self.assertEqual(out.returncode, 0, out.stderr)
            result = json.loads(out.stdout)
            self.assertTrue(result['parsed'], 'the editor accepts a service-mode profile')
            self.assertEqual(result['service']['entry'], 'framework.core:run_pipeline_steps')
            core = str(host / 'framework' / 'core.py')
            self.assertEqual(result['script'], core)
            if SAMPLED:
                self.assertIn(core, result['files'])
            self.assertTrue(all(f.startswith(str(host) + os.sep) for f in result['files']), result['files'])
            self.assertTrue(Path(core).is_file(), 'the pipeline lines point at the host copy')


class WindowsSeparators(unittest.TestCase):
    def test_roots_are_split_with_the_platform_separator(self):
        env = {'PMG_PROFILE': '1', 'PMG_PROFILE_OUT': 'out', 'PMG_PROFILE_ENTRY': 'a:b',
               'PMG_PROFILE_ROOTS': 'C:\\repo\\app;C:\\repo\\framework'}
        with mock.patch.object(service.os, 'pathsep', ';'), \
                mock.patch.object(service.os.path, 'abspath', lambda p: p):
            self.assertEqual(service.config_from_env(env).roots, ['C:\\repo\\app', 'C:\\repo\\framework'])


if __name__ == '__main__':
    unittest.main()
