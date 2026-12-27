# VS Code commands and settings

Open the Command Palette and type **Python Memory Guardian**. Use the settings table below to configure the [extension](../guides/vscode.md).

## Commands

| Command | What it does |
|---|---|
| **Profile Current File** | Runs the profiler on the current file (also the pulse icon in the editor title bar) |
| **Profile Current File with Arguments...** | The same, after it asks for the script's arguments |
| **Open Profile Report** | Opens the report of the loaded profile (also the status bar item) |
| **Open Saved Profile Report** | Opens a profile JSON file that you select |
| **Visualize This Report** | Opens the report of the profile JSON open in the editor (also the graph icon in its title bar) |
| **Save Profile as Baseline** | Keeps a copy of the loaded profile for the Compare tab |
| **Toggle Profile Overlay** | Shows or hides the inline labels |
| **Clear Profile** | Removes the loaded profile from the editor and the report |
| **Restart Server** | Starts the language server again |

## Settings

Use the full key in `settings.json`. For example, this configuration offers precise mode first and records deeper tracebacks.

```json
{
  "pythonMemoryGuardian.profile.memoryMode": "precise",
  "pythonMemoryGuardian.profile.frames": 6
}
```

| Setting | Default | Type and allowed values | What it does |
|---|---|---|---|
| `pythonMemoryGuardian.interpreter` | `""` | string | Interpreter to probe and profile with (and to run the Python backend). Empty = `python3`/`python` on PATH |
| `pythonMemoryGuardian.backend` | `python` | string · `python`, `rust` | `python` or `rust`. Same rules and messages; Rust needs no Python on the machine running the server |
| `pythonMemoryGuardian.profile.memoryMode` | `fast` | string · `fast`, `precise`, `off` | Memory mode offered first when profiling |
| `pythonMemoryGuardian.profile.hotShare` | `0.05` | number · 0 to 1 | Runtime share that makes a line hot |
| `pythonMemoryGuardian.profile.hotMB` | `50` | number ≥ 0 | Memory (MB) that makes a line hot |
| `pythonMemoryGuardian.profile.frames` | `4` | integer · 1 to 64 | Precise mode: traceback depth. Higher ties more library-internal memory back to your lines, but is slower (on `import pandas`: 2 frames 1.3 s, 8 frames 2.9 s, 32 frames 7.5 s; on `generators.py --mode both --records 60000`: 2 frames 21 s, 4 frames 33 s, 8 frames 82 s). At 2 frames, 58 MB of that run's 84 MB traced peak reached no line of your code; at 4, 0.1 MB |
| `pythonMemoryGuardian.profile.monitoring` | `off` | string · `off`, `lines` | Optional Python 3.12+ line-event coverage (`lines`); may add overhead, with sampling retained for timing |
| `pythonMemoryGuardian.profile.memoryGuard` | `auto` | string · `auto`, `off` | `auto` or `off`: the external [memory guard](../advanced/memory-guard.md) |
| `pythonMemoryGuardian.profile.memoryLimitMiB` | `0` | number ≥ 0 | A smaller memory budget in MiB. Zero uses 25% of initially available memory |
| `pythonMemoryGuardian.profile.memoryReserveMiB` | `512` | number ≥ 1 | Available memory at which a run stops, in MiB, bounded to half the initial availability |
| `pythonMemoryGuardian.profile.diagnostics` | `false` | boolean | Records [cooperative diagnostics](../advanced/diagnostics.md) and saves a JSONL trace |
| `pythonMemoryGuardian.profile.allocationBackend` | `sampled` | string · `sampled`, `memray` | `sampled` or `memray`: optional [allocator capture](../advanced/allocator-capture.md) |
| `pythonMemoryGuardian.profile.allocationDetail` | `full` | string · `full`, `system` | With Memray: `full`, or `system` to leave out individual Python allocator requests |
| `pythonMemoryGuardian.container.execPrefix` | `[]` | array | Container mode only, see [Docker or Compose](../guides/containers.md#docker-or-compose-with-vs-code-on-the-host) |
| `pythonMemoryGuardian.container.interpreter` | `python3` | string | Container mode only: Python inside the container |
| `pythonMemoryGuardian.container.pathMappings` | `[]` | array | Container mode only: host ↔ container folders |
| `pythonMemoryGuardian.trace.server` | `off` | string · `off`, `messages`, `verbose` | Log LSP traffic to the output channel (`messages` / `verbose`) |
