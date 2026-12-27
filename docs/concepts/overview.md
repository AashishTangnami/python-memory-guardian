# Architecture overview

PMG has a [command line](../reference/cli/index.md) and a [VS Code extension](../getting-started/vscode.md). Both can check Python source and profile a script.

- **Static analysis** reads the source without execution. It identifies patterns with a known cost or risk.
- **Runtime analysis** executes a script. It samples time and can measure process memory or trace live Python allocations.

In VS Code, a fresh profile can [adjust the level of a warning](../guides/annotations.md#how-a-profile-changes-warnings). An explicit project level takes priority. The [implementation map](../feature-map.md) traces each result to its source and tests.

## Problems that PMG finds

Python keeps each value as a separate object in memory. Each object has a header and a pointer. Many small objects can use much more memory than the data in them. PMG looks for these problem types:

| Problem | What it is | Example |
|---|---|---|
| Heap inflation | Each value becomes a full Python object | `cursor.fetchall()` on a large table |
| RAM fragmentation | Many small objects stay in memory blocks that the allocator cannot release | `rows.append({...})` in a large loop |
| Text inflation | The program copies text, or keeps it as many separate strings | `f.readlines()` on a large file |
| Memory swell | The program makes a full list when one item at a time is sufficient | `values = list(gen())`, then one loop over `values` |
| Retention and leaks | Memory stays in use after the program does not need it | a cache that only grows |
| Single-thread stalls | One thread blocks other work | a call that blocks, inside `async def` |
| CPU-bound work | Python code runs once for each row or value, where the library has a faster form | `df.apply(f, axis=1)` |
| I/O waits | The program waits for the network or opens new connections without need | `requests.get(url)` with no timeout |

The static analysis finds the patterns. The profiler measures if the patterns cost memory or time in your program.

## Parts of PMG

These five parts work together in VS Code. At the terminal, `pmg check` calls the Python analyzer directly and `pmg report --open` shows the report in a browser.

| Part | File | Process | Function |
|---|---|---|---|
| Extension client | `src/typescript/` | VS Code extension host | Starts the other parts, shows labels and warnings, writes the summary |
| Language server | `src/python/memory_guardian/lsp.py` or `src/rust` | Separate process | Analyzes the code and sends warnings |
| Interpreter probe | `src/python/memory_guardian/probe.py` | Your Python, once at start | Measures object sizes and the GIL state of your Python |
| Profiler | `src/python/pmg_profile.py`, `src/python/pmg_profiler/` | Your Python, as a task | Runs your script and measures time and memory |
| Report | `src/typescript/report/webview.ts` | VS Code webview | Shows charts, tables and call stacks |

```mermaid
%%{init: {"fontFamily":"Arial, sans-serif","themeVariables":{"fontSize":"18px","fontFamily":"Arial, sans-serif"},"flowchart":{"curve":"linear","nodeSpacing":32,"rankSpacing":40,"diagramPadding":8,"padding":18,"subGraphTitleMargin":{"top":10,"bottom":24},"htmlLabels":false},"layout":"dagre","htmlLabels":false,"themeCSS":".node rect, .cluster rect { rx: 10px; ry: 10px; } .label, .nodeLabel, .edgeLabel, .cluster-label { letter-spacing: normal; word-spacing: normal; } .edgeLabel rect { stroke: currentColor !important; stroke-width: 1px !important; stroke-dasharray: none; opacity: 1 !important; fill-opacity: 1; rx: 4px; ry: 4px; }"}}%%
flowchart TD
subgraph EXT[" "]
      Client("Extension host<br/>PMG client")
    end
    subgraph PY[" "]
      Probe("Your Python<br/>probe.py")
      Profiler("Your Python<br/>pmg_profile.py")
    end
    Server("Language server<br/>Python or Rust")
    Report("Webview<br/>Report")
    Client -->|start; read facts| Probe
    Client -->|facts, text in; warnings out| Server
    Client -->|start as task| Profiler
    Profiler -->|write .pmg/profile.json| Client
    Client -->|post report data| Report
```

All parts run where the extension runs. With Dev Containers, Codespaces, WSL and Remote-SSH, this is the remote environment. One setup is different: Docker or Docker Compose with the editor on the host computer. In this "container mode", the language server stays on the host, and the probe and the profiler run in the container. [Limits](accuracy.md#limits) gives more data.
