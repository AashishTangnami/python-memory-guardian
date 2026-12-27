# Profile a running service

A service, such as a web API that runs a pipeline for each request, does not stop after one run. Service mode profiles each call of one function inside the running process, from the moment it is called until it returns or raises, and writes a profile for each call. The service keeps running. It needs no change to the service's command or code: environment variables switch it on, and a startup hook loads it into every Python process that starts with them.

For a terminal example, see [`pmg service-path`](../reference/cli/service-path.md#use-the-hook-for-one-process).

## Environment variables

| Variable | Required | Value |
|---|---|---|
| `PYTHONPATH` | yes | the folder `src/python/pmg_service` (it holds the startup hook, `sitecustomize.py`); add it in front of any existing value. With the Python package installed, `pmg service-path` prints this folder |
| `PMG_PROFILE` | yes | `1`. Without it the hook does nothing, so one stray variable cannot switch profiling on |
| `PMG_PROFILE_OUT` | yes | the folder for the profiles. Each call writes `<folder>/<service>/<process id>-<call number>.json` |
| `PMG_PROFILE_ENTRY` | yes | the function whose calls become profiles, as `module:function`, for example `integration_framework.executors.shared.core:run_pipeline_steps`. `module:Class.method` works too, and an `async def` function |
| `PMG_PROFILE_SERVICE` | no | a name for the service, also the sub-folder; default: the name of the current folder |
| `PMG_PROFILE_MEMORY` | no | `fast` (default), `precise` or `off` |
| `PMG_PROFILE_ROOTS` | no | the folders whose files count as your code, separated by `:` (`;` on Windows); default: the current folder |
| `PMG_PROFILE_HELPERS` | no | the folder that holds `pmg_profiler` (`src/python`). Needed only when `sitecustomize.py` is copied away from it, into `site-packages` (see below) |

The hook prints one line when profiling is on, with the process ID (`[pmg] service profiling is on in process 4321 ...`), one when it finds the function, and one for each profile written. A wrong value prints the reason and the service starts without profiling; the hook never stops a service. If the image already has a `sitecustomize` module, the hook runs it too.

**When a process manager replaces `PYTHONPATH`.** Some servers and function hosts start their Python workers with a `PYTHONPATH` of their own, which drops the hook's folder: no profile appears, and the log has no start-up line from the worker's process ID (a Python-based manager can still print one for itself). Then put the hook where every Python process finds it whatever `PYTHONPATH` says, the interpreter's `site-packages`, and set `PMG_PROFILE_HELPERS` to the folder that holds `pmg_profiler`. In a container, mount the file there (see the [container recipe](#profile-a-service-that-runs-in-a-container)). A `sitecustomize.py` that the image already has in that folder is then hidden by the mount.

## Tested environments

`tests/profiler/service_test.py` and `tests/profiler/service_environments_test.py` run service mode in stand-ins built from the standard library: a threaded HTTP server; an asyncio server shaped like uvicorn running FastAPI (a sync function called inside `async def`, an `async` entry, and work in a thread pool as `BackgroundTasks` does); a reloader parent with the server as a child process; a host that starts its worker with a replaced or an extended `PYTHONPATH`, and the `site-packages` remedy; and the editor's parser and container path mapping on a profile written under another folder. Real uvicorn, FastAPI, Azure Functions and Docker were not run, and none of it ran on Windows or Linux.

## What one profile contains

- The calling thread, and threads that start during the call (for example a pipeline's worker pool). Threads that were already waiting, such as the server's own, are not sampled. A server that starts a thread per request puts a concurrent request's thread in the profile too.
- One call at a time. A call that starts while another is being profiled runs unprofiled, and the profile being recorded counts it in `run.service.skipped_concurrent_calls`.
- `run.service` also gives the entry, the call number, the process ID, the thread, the start time and the outcome (`returned`, or `raised` and the exception type).
- No memory guard: a budget stop would end the service. Use fast mode for a service under load, and precise mode for one call at a time.
- The line where your code calls the function can get a sample of the profiler's own start and stop.

Open a profile with **Python Memory Guardian: Open Saved Profile Report** in the editor, or name it to `pmg report`. In container mode the editor maps the container paths in it to your files; `pmg report` does not.

## Profile a service that runs in a container

For a service that runs in a container and does its work per request, such as `POST /api/runPipelineStep`, use a startup hook to profile each call of the function you name. Add it with a compose override file, so the image, its command and your code stay as they are:

```yaml
# docker-compose.profile.yml: docker compose -f docker-compose.yml -f docker-compose.profile.yml up
services:
  app:
    volumes:
      - /path/to/python-memory-guardian/src/python:/pmg:ro      # the profiler, read-only
    environment:
      - PYTHONPATH=/pmg/pmg_service
      - PMG_PROFILE=1
      - PMG_PROFILE_OUT=/home/site/wwwroot/.pmg/profiles         # inside a bind mount, so the host sees them
      - PMG_PROFILE_ENTRY=integration_framework.executors.shared.core:run_pipeline_steps
      - PMG_PROFILE_SERVICE=starter
      - PMG_PROFILE_ROOTS=/home/site/wwwroot:/integration-framework/framework
```

1. Start the stack with both files. The container's log shows `[pmg] service profiling is on` and, once the module is imported, `[pmg] profiling calls of ...`.
2. Send requests as usual. Each call writes a profile and logs its path.
3. On the host, open one with **Python Memory Guardian: Open Saved Profile Report**. Set `pathMappings` for both mounted folders (here `/home/site/wwwroot` and `/integration-framework/framework`) so that the lines map to your files.

If `PYTHONPATH` is already set in the image, keep its value after the hook's folder (`/pmg/pmg_service:<existing value>`).

Check the log: it needs a line `[pmg] service profiling is on in process <id>` from the process that runs your code. If no profile appears and no such line comes from that process, the process manager started its workers with a `PYTHONPATH` of its own (some function hosts do). Then mount the hook into the interpreter's `site-packages`, which every Python process reads, and tell it where the profiler is:

```yaml
    volumes:
      - /path/to/python-memory-guardian/src/python:/pmg:ro
      - /path/to/python-memory-guardian/src/python/pmg_service/sitecustomize.py:/usr/local/lib/python3.12/site-packages/sitecustomize.py:ro
    environment:
      - PMG_PROFILE_HELPERS=/pmg
      # and the PMG_PROFILE variables above; PYTHONPATH is no longer needed
```

Find the right folder with `docker compose exec app python -c "import sysconfig; print(sysconfig.get_paths()['purelib'])"`. The mount hides a `sitecustomize.py` that the image already has there.

These steps were tested with stand-ins for uvicorn, a reloader and a function host that replaces `PYTHONPATH` (see [tested environments](#tested-environments)), not with a real Docker container.
