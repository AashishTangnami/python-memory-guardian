# pmg report

Read a saved profile without running the script again. Use the terminal summary for a quick check or open the interactive report to explore calls and compare runs.

```
pmg report [PROFILE] [--top N]
pmg report --html [-o FILE] [--compare BASELINE] [PROFILE]
pmg report --open [-o FILE] [--compare BASELINE] [PROFILE]
```

| Argument | Function |
|---|---|
| `PROFILE` | The profile to read. The default is `.pmg/profile.json` |
| none of `--html` and `--open` | Print the summary on standard output |
| `--top N` | Rows in each table of the summary. Use at least 1. The default is 5 |
| `--html` | Write the full report as one HTML file: `report.html` beside the profile, or the file of `-o`. Its path goes to standard error |
| `-o FILE`, `--out FILE` | Name the output file for `--open` or `--html` |
| `--open` | Write that file and open it in the default browser |
| `--compare BASELINE` | With `--html` or `--open`: put the profile of an earlier run into the page. Its Compare tab then shows what changed |

```bash
pmg report --top 10
pmg report --html --out comparison.html --compare .pmg/before.json .pmg/after.json
```

## Terminal summary

With the [Python package](../../contributing/python.md) installed, `pmg profile` ends with a summary of the run on standard error. Your program's own output is not changed. This is a run of a small script in fast mode:

```
Python Memory Guardian: app.py
  1.35 s (CPU 754 ms), 26 samples, Python 3.13.0, memory mode fast
  Process memory (RSS): 25.6 MB at the start, 219.3 MB at the peak, 174.2 MB at the end

  Time by function of your code (with the library calls that its lines make)
    main      app.py:23  548 ms  42%
    parse     app.py:7   497 ms  38%
    remember  app.py:12  184 ms  14%
    slow_sum  app.py:16   76 ms   6%

  Time by line
    app.py:28  548 ms  42%  time.sleep(0.05)
    app.py:9   264 ms  20%  return json.loads(json.dumps(rows))
    app.py:8   232 ms  18%  rows = [{"id": i, "name": "row %d" % i, "tags": ["a", "b"]} for i in ...
    app.py:13  184 ms  14%  CACHE.append([r["name"] * 4 for r in rows])
    app.py:19   76 ms   6%  total += len(r["name"]) ** 2

  Largest objects reachable from the module globals of your code
    global CACHE[0]  9.7 MB (estimated)  list, 120000 items
    global CACHE[1]  9.7 MB (estimated)  list, 120000 items
    global CACHE[2]  9.7 MB (estimated)  list, 120000 items

  Notes
    Memory per line was not measured: add --memory precise (slower) to see which lines hold memory.

  The full report (memory over time, call stacks, memory diagnosis, comparison): pmg report --open
```

With `--memory precise` the summary also has the memory that each line held:

```
  Memory by line: held at the snapshot where your code held the most, and at the end of the run
                  peak      end
    app.py:9   92.8 MB        0  return json.loads(json.dumps(rows))
    app.py:13  51.4 MB  61.7 MB  CACHE.append([r["name"] * 4 for r in rows])
    app.py:8   41.6 MB    14 KB  rows = [{"id": i, "name": "row %d" % i, "tags": ["a", "b"]} for ...
```

## Browser report

The HTML file is the [report of the extension](../../guides/report.md): the same Overview, Memory diagnosis, Stack Explorer and Compare tabs, computed by the same code from the same profile. The differences:

- The file holds the profile and loads nothing from a network. You can keep it, attach it to a CI job or send it to another person. It shows what the profile holds, which includes the paths of your files and the names of your functions.
- A click on a location of your code shows its `path:line` at the foot of the page, and copies it where the browser allows that. A browser cannot open your editor.
- A location is a link only when the file was still the profiled text at the time the page was written. A page made on another machine, or from a [container](../../guides/containers.md#run-the-profiler-in-a-container-by-hand) profile on the host, has locations as text only, and the summary has no source text.
- The Compare tab has no saved baselines. Use `--compare`, or **Other profile file…** in the page.
- The page uses the light or the dark colours of the browser.

The summary shows a number only when the profile holds it: a run that the memory guard stopped has no time tables, and a run in fast mode has no memory by line. Time by function is the sum of the function's own lines. A line's time includes the library calls that the line makes, so these numbers differ from **Self time** in the Stack Explorer, which counts library functions separately.

Set `PMG_SUMMARY=0` to end `pmg profile` without the summary. `python src/python/pmg_profile.py`, the form that the editor runs, never prints it.

`pmg report` exits with status 2 when the file is missing, is not JSON, or is not a profile of format version 2 or 3.
