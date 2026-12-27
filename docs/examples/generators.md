# Lists and generators

Use [generators.py](../../examples/profiling-workloads/generators.py) to compare the cost of reading a whole dataset and processing it as a stream. The simulated API uses no network. Run these commands from a checkout with [PMG installed](../getting-started/installation.md).

```bash
cd examples/profiling-workloads
pmg profile generators.py --records 20000 --mode both --basics
pmg report --open
```

The extra `--basics` examples compare lists with generators, `readlines()` with direct iteration, and concatenation with `join` and file writes. Each pair must produce the same result. In **Overview**, compare **new RSS** across phases. The larger pipeline prints a verification message after it compares the two outputs.

## Investigate one function

On CPython 3.12 or later, narrow allocation tracing to the eager transformation.

```bash
pmg profile --memory precise --trace-function process_eager generators.py --records 20000 --mode eager
pmg report --open
```

In **Stack Explorer**, select retained bytes at the peak and follow the calls below `process_eager`. Function-scoped tracing ends before process exit, so it cannot establish exit retention.

![Stack Explorer showing the call paths below the selected function](../images/report-stack-explorer.png)

For separate process measurements, follow the [comparison tutorial](../tutorial/compare.md).
