# Polars query execution

[polars_example.py](../../examples/profiling-workloads/polars_example.py) compares Python loops, eager DataFrame operations and a lazy query. Run from a checkout with [PMG installed](../getting-started/installation.md).

```bash
python -m pip install "polars>=1.0"
cd examples/profiling-workloads
pmg profile --memory fast polars_example.py --records 100000 --mode all --in-process
pmg report --open
```

Use `--in-process` so the work stays in the profiled process. The default worker isolation is useful for the example’s own measurements, but PMG does not follow child processes.

## Compare execution strategies

Find the eager and lazy phases in **Overview**. A lazy expression can defer work to the output step. Inspect the whole query, including the sink. Check that the results agree before comparing costs.

Use **fast** mode for process memory. Python allocation tracing cannot attribute all native buffers to source lines. For independent peaks, repeat with `--mode eager` and `--mode lazy`, saving each profile with a different [`--out` path](../reference/cli/profile.md#profiler-options).
