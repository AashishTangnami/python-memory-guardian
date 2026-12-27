# Files and report

## Files in .pmg

PMG keeps its data in a folder `.pmg` in your workspace. Add `.pmg/` to your `.gitignore` file.

| File | Written by | Read by | Contents |
|---|---|---|---|
| `profile.json` | The profiler, at the end of a run | The extension and [`pmg report`](../reference/cli/report.md) | Measurements from the run |
| `report.html` | `pmg report --html` or `--open` | A browser | An interactive report with the profile and optional comparison |
| `summary.json` | The extension, after it reads a profile | Scripts and AI agents. PMG does not read it. | A short form of the results, with the method and the limits of each value |
| `baselines/<name>.json` | **Save Profile as Baseline** | The Compare tab | A copy of a profile, with its name and git commit |
| `pmg_profile.py`, `pmg_diagnostics.py`, `pmg_profiler/`, `probe.py` | The extension, in container mode only | The container | Copies of the tools, so that the container can run them |

```mermaid
%%{init: {"fontFamily":"Arial, sans-serif","themeVariables":{"fontSize":"18px","fontFamily":"Arial, sans-serif"},"flowchart":{"curve":"linear","nodeSpacing":32,"rankSpacing":40,"diagramPadding":8,"padding":18,"subGraphTitleMargin":{"top":10,"bottom":24},"htmlLabels":false},"layout":"dagre","htmlLabels":false,"themeCSS":".node rect, .cluster rect { rx: 10px; ry: 10px; } .label, .nodeLabel, .edgeLabel, .cluster-label { letter-spacing: normal; word-spacing: normal; } .edgeLabel rect { stroke: currentColor !important; stroke-width: 1px !important; stroke-dasharray: none; opacity: 1 !important; fill-opacity: 1; rx: 4px; ry: 4px; }"}}%%
flowchart TD
    Profile(".pmg/profile.json") -->|file watcher| Load
    subgraph EXT[" "]
      Load("Extension host<br/>Validate and load")
      Editor("Editor labels<br/>and warnings")
      Build("Report models")
    end
    Load -->|in memory| Editor
    Load -->|in memory| Build
    Build -->|post data| Report("Webview<br/>Report")
    Build -->|write| Summary(".pmg/summary.json")
```

The editor builds each view from the profile in memory. It does not need a saved HTML report. The profile has the measurements. The editor adds the current state: if each source file is the same as when PMG profiled it, and which baseline you selected.

The format of `summary.json` is `pmg-summary/1`. The file [pmg-summary.schema.json](../pmg-summary.schema.json) defines it.

## The report

Read the [report guide](../guides/report.md) for the four tabs and the [annotation guide](../guides/annotations.md) for inline labels.

The labels show only when the source file is the same as when PMG profiled it. To find this, PMG compares a SHA-1 hash of the current text with the hash in the profile. A change to the file hides its labels. An undo of the change shows them again.

The pip package shows the same report without the editor. The command `pmg report --html` writes one HTML file. The file contains the page of the extension, the profile, and the code that calculates each view. A browser shows the file. The file does not use a network. The command makes the same hash test when it writes the file. A location in your code is a link only if the test passes. The link shows the path and the line, because a browser cannot open an editor.

The command `pmg profile` prints a short summary when the run stops. The command `pmg report` prints the summary again from the profile. The summary shows the totals of the run, the time of each function and line, and, in precise mode, the memory that each line held. It shows a value only if the profile contains the value. It does not contain a diagnosis or a comparison. Those are in the HTML report.
