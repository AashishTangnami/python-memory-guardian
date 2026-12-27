# Troubleshooting

## Terminal problems

| Symptom | What to check |
|---|---|
| The shell cannot find `pmg` | Run `python -m memory_guardian --version` in the environment that runs your script. If Python cannot find the package, repeat the [installation](getting-started/installation.md). |
| CI prints warnings but passes | The default threshold is `error`. Use [`pmg check --fail-on warning`](reference/cli/check.md#run-it) to fail on warnings too. |
| A check exits with status 2 | Read standard error for invalid syntax, inaccessible paths or policy errors. Fix the first problem and repeat the check. |
| A profile exits with status 3 | Check the [guard evidence](advanced/memory-guard.md#stops-exit-codes-and-saved-evidence). Retry with a smaller workload. |
| The report cannot find a profile | Use `pmg report path/to/profile.json` with the file from [`--out`](reference/cli/profile.md#profiler-options). The default path starts in the current folder. |
| Memory by line is missing | Fast mode measures process memory. Run a smaller input with `--memory precise` for [retained Python allocations](guides/report.md#memory-diagnosis). |

## Extension problems

| Symptom | Fix |
|---|---|
| No warnings at all | Check **View → Output → Python Memory Guardian** for startup errors. Make sure the file's language mode (bottom-right of the window) is *Python* |
| `Interpreter probe failed` in the output | `pythonMemoryGuardian.interpreter` doesn't point at a working Python; warnings fall back to version-neutral wording |
| Error says `….pmg is a symbolic link or a file, not a folder` | the extension writes profiles, summaries and baselines only into a real `.pmg` folder in your project, so it never writes through a link to another place. In container mode this also applies to the helpers. Remove the link (or file) named `.pmg`; the next profile creates the folder again |
| Report note says time was not sampled (free-threaded Python) | on a free-threaded build, such as 3.13t, the profiler cannot read other threads' state safely, so it records memory but no time per line, stacks or phases. Profile with a standard (GIL) build to see time |
| `Rust server binary not found` | the installed package has no Rust binary for this platform; switch `pythonMemoryGuardian.backend` back to `python` |
| Profile command does nothing | Save the file and make sure it runs as a script |
| Status bar says *profile stale* | you edited the file after profiling it; profile again |
| No inline labels after a run | the profile is stale, or the file is outside every workspace folder: only files under the workspace folders count as your code (library and standard-library frames are excluded). Add the folder of other code you want measured, such as a framework in another repository, to the workspace. For containers, check the path mappings |
| Precise mode is slow | expected for allocation-heavy code. Use fast mode for timing, a smaller input, or precise mode for one function |

## Container problems

| Symptom | Cause and fix |
|---|---|
| Output says `Container probe not possible (No pythonMemoryGuardian.container.pathMappings entry covers …)` | `pathMappings` doesn't cover the project folder and the staged `.pmg/` files; check `local` against your bind mount |
| `docker: command not found` in the profile terminal | `docker` isn't on the PATH VS Code sees; use the absolute path in `execPrefix` |
| `service "app" is not running` | start it first: `docker compose up -d` |
| Profile runs but no labels appear | the container path in `pathMappings` doesn't match where the container sees the files. Run `docker compose exec app ls /app` to check |
| Language server fails to start in container mode | the server runs on the **host**: install Python 3.9+ there, or set `"pythonMemoryGuardian.backend": "rust"` |
| Rust backend fails inside a Dev Container | binary built for the wrong OS/CPU (see the [container notes](guides/containers.md#dev-containers-and-codespaces)); use a VSIX built for the container platform, or switch to the Python backend |
| A profile is lost when the container stops | `docker stop` sends SIGTERM, and the profiler writes the profile then, but Docker kills the container after 10 seconds. Give it longer with `docker stop -t 60`, especially in precise mode. A program that installs its own SIGTERM handler decides itself; stop it with `docker kill -s INT <container>` instead |
