# Plan: profiling deployed services and pipeline runs

**Status:** proposal, written 2026-11-18. Since version 1.7.0 the profiler runs a module with `-m`, writes
the profile on SIGTERM, and keeps line data when Ctrl+C or SIGTERM stops a guarded run; the rows below that
say otherwise describe the state when this was written. Since version 1.9.0 its phase 1 is implemented as
service mode (`pmg_profiler/service.py`, `pmg_service/sitecustomize.py`): environment variables, a named
entry function, one profile per call written when the call returns. Its phases 2 to 4 (growth across runs,
one file per worker process with an editor import per repository, a system view) are not implemented. It adds a new way to
start the profiler, new signal handling, new profile fields and new extension commands, so each phase
needs approval before code is written.

## The problem

The profiler assumes you can start one script from the editor and let it exit. Real projects often do
not run that way:

- they are driven by config and deployed as Docker images with the code baked in;
- they are split across several repos, each a service in its own container, connected through ports;
- work starts from a request, for example `POST http://host:8080/api/runpipeline/` with a payload, and
  the process keeps running after the pipeline finishes.

On such a project only the static analyzer works today without effort.

## What the profiler can do today

| Area | Current behaviour |
|---|---|
| Entry point | Takes a script path plus arguments. It cannot run `python -m package`, a console command such as `gunicorn` or `celery`, or attach to a running process. |
| Containers | Container mode runs the profiler through `docker compose exec`, and needs the project bind-mounted so it can copy its helpers into `.pmg/`. An image with the code baked in does not fit. |
| Lifetime | The profile is written when the program exits normally. `docker stop` sends SIGTERM, which the profiler does not catch, so the profile is lost. A service that never exits never produces one. |
| Processes | One process only. Worker processes started by a server or a job runner are not seen. |
| Scope | `--trace-function` limits measurement to one named function, but only for a script the profiler started. |
| Editor | The extension holds one profile at a time, and several places assume the first workspace folder. |

## Goal

Profile each service as it is really deployed, without changing its image, command or config, and
produce **one profile per pipeline run**: from the moment the entry function is called until it returns.
Show each profile against the right repo.

**Not a goal:** tracing one request across services. That is distributed tracing, which OpenTelemetry
already does. This plan gives one profile per service and per run, not a request path.

## How it should work for `POST /api/runpipeline/`

1. **While writing code: the static analyzer.** It works on any single file with no run, in any repo.
   This already fits and needs nothing new.
2. **While the service runs: the profiler stays in the background.** The stack starts as usual, with the
   profiler switched on by environment variables. It samples at low cost and writes nothing until a run
   ends.
3. **When a request triggers the pipeline: one profile per run.** You name the function that runs the
   pipeline, for example `pipeline.run`. Each call to it becomes its own profile: time per line, memory
   held at its peak, and what was still held when it returned. The service keeps running; the profile is
   written when that call ends, not when the process exits.
4. **Back in the editor: evidence on your lines.** You open the list of runs, pick one, and see the hot
   lines and the memory peak in your source, static warnings raised on hot lines and lowered on cold
   ones, and a comparison with an earlier run (for example the same endpoint with a small and a large
   payload).
5. **Across runs: whether memory came back.** After several requests it reports whether memory returned
   to its starting level after each run. "Each run leaves 40 MB behind" is the typical service leak, and
   a single-script profiler cannot see it.

## What exists and what is missing

| Need | Today |
|---|---|
| Analyze any file without running it | works |
| Measure only inside one named function | exists as `--trace-function`, for a script started by the profiler |
| Compare two runs | exists |
| Path mapping between container and workspace | exists for container mode; not applied to a profile file made elsewhere |
| Start inside a running service without changing its command | missing |
| Write a profile when a call ends, not at process exit | missing |
| Write a profile on SIGTERM, on a signal or after a duration | missing |
| One profile per pipeline run, listed in the editor | missing |
| Growth across runs | missing |
| One profile per process, for worker pools | missing |
| Several repos and several profiles in one editor session | missing |

## Design

### 1. Start with environment variables, not a command

A startup hook starts the profiler when `PMG_PROFILE_OUT` is set. In a compose override you mount the
helper folder read-only and set the variables; the image and its entry point stay as they are. The
helpers use the standard library only, so they work in any image with Python 3.9 or later.

Proposed variables (names are not final):

| Variable | Purpose |
|---|---|
| `PMG_PROFILE_OUT` | output folder; its presence asks for profiling |
| a second, explicit switch | must also be set, so one stray variable cannot turn profiling on |
| service name | labels the profiles and selects the repo in the editor |
| run ID | shared by all services of one test run |
| entry function | the function whose calls become per-run profiles, for example `pipeline.run` |

How the hook is loaded without changing the command is still to be decided. A `sitecustomize` module on
`PYTHONPATH`, pointing at the mounted helper folder, is the first candidate to test.

### 2. One profile per call of the entry function

Each call of the named function is measured as its own profile and written when the call returns. This
reuses the scoped tracing behind `--trace-function` and the existing comparison of two profiles.

Each profile carries a label you choose, such as a payload type or size, so runs can be compared like
with like. The payload itself is not stored: it may hold private data.

### 3. Write a whole-process profile without a clean exit

Flush on SIGTERM (so `docker stop` works), on a chosen signal, and optionally after a set duration or
every N minutes. Any signal handler the service already installed is called afterwards, not replaced.

### 4. Growth across runs

Record process memory before and after each run of the entry function, and report whether it returned
to its starting level. The report states the growth per run and which lines still hold memory.

### 5. One file per process, labelled

Each process writes `<out>/<service>/<pid>.json` and records the service name, PID and run ID. Worker
processes inherit the variables and profile themselves. Servers that fork workers need the sampler
restarted in each child, because threads do not survive a fork.

### 6. Load profiles in the editor per repo

A new command imports a folder of profiles. A setting maps each service to its repo folder and its path
inside the image (`/app` to `orders-service/`). Existing protection carries over: a profile whose source
hashes do not match your checkout is shown as stale, so a profile from an older image cannot mislead you.

### 7. A system view

One table per run ID: each service with its peak memory, retained growth and hottest lines, aligned by
wall-clock start time. It shows which service grew during a load test, not why one request was slow.

## Complications

- **Where the pipeline runs.** In the request thread, a background thread or an async task it is all one
  process, which the sampler sees. If the endpoint hands the work to a worker process or a queue, that
  process needs the profiler too (design item 5).
- **Different payloads take different paths.** Hence the label in item 2.
- **A memory budget must not kill the server.** The existing guard stops a script that exceeds its
  budget. In a service it should mark the run and warn, not end the process.
- **The profile is only as good as the workload.** A config-driven pipeline profiled on a ten-row test
  config shows nothing. A representative run is still needed: a staging deployment, or the real config
  with a capped input.

## Risks

- **Signals.** Servers such as gunicorn use signals for their own control. The flush must not interfere,
  which needs testing per server.
- **Overhead.** Every process pays it once the variables are set. Fast memory mode should be the default
  here, with precise mode on one service at a time.
- **Accidental use in production.** Hence the explicit second variable, plus one line printed at startup.
- **Editor limits.** Multi-repo viewing needs the one-profile and first-workspace-folder assumptions
  changed.

## Order of work

| Phase | Content | Result |
|---|---|---|
| 1 | Items 1 and 2: environment switch, named entry function, profile written when the call returns | the `/api/runpipeline/` scenario works end to end for one service whose pipeline runs in the server process |
| 2 | Items 3 and 4: flush without a clean exit, growth across runs | long-running services and `docker stop` work; leaks per run are reported |
| 3 | Items 5 and 6: one file per process, import per repo | worker pools and several services, each viewed against its repo |
| 4 | Item 7: system view | one view of the whole system |

Phase 1 should reuse the current profile format where it can. Phases 2 to 4 add profile fields and
extension commands. Each phase also needs its documentation updated in the same change, as
[AGENTS.md](../AGENTS.md) requires.

## Open questions

1. Does `/api/runpipeline/` run the pipeline inside the web server process, or hand it to a worker such
   as Celery or a subprocess? This decides whether phase 1 is enough for a first useful result.
2. Which servers run these services: gunicorn, uvicorn, celery, plain `python -m`, something else?
3. Can test deployments mount a volume and set environment variables through a compose override?
4. Are the repos opened in one multi-root workspace or in separate windows?
5. Is phase 1 alone worth shipping first, or should the multi-service parts be designed in more detail
   before any code?
