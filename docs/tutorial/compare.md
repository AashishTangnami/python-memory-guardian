# Compare two runs

The [first check](check.md) suggested removing a list. Look at the change in `process_streaming`. This function passes an iterator through both transformations and hands the result to the writer.

```python
def process_streaming(raw_folder, output_folder, rows_per_file):
    rows = processed_records(iter_raw_records(raw_folder))
    return write_compressed_shards(serialized_records(rows), output_folder, rows_per_file)
```

## Give each version a fresh process

Use fast mode for both profiles. Save each run under a different name so that the second run preserves your baseline.

```bash
pmg profile --out .pmg/eager.json generators.py --records 20000 --mode eager
pmg profile --out .pmg/streaming.json generators.py --records 20000 --mode streaming
pmg report --open --compare .pmg/eager.json .pmg/streaming.json
```

## Interpret the comparison

**Compare** treats `eager.json` as the baseline. It can warn that the arguments differ. Here only the implementation selector changed. The record count stayed fixed, and the combined run already checked the outputs.

One local run on macOS with CPython 3.13 produced these values.

| Run | Output records | Peak resident memory |
|---|---:|---:|
| Eager | 17,922 | 77.1 MB |
| Streaming | 17,922 | 45.1 MB |

The streaming version used 32 MB less peak resident memory in that pair of runs. Both the reader and writer changed, so this difference covers the full pipeline. To isolate a single edit, change one step at a time. Repeat the runs before drawing a conclusion about small differences.

For your own project, keep the script arguments fixed as well. See [how the report matches functions and evaluates changes](../concepts/runtime-profiler.md#comparison-of-two-runs).

Next, [set a policy for your team](policy.md).
