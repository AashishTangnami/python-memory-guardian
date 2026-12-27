# PyArrow batches

Compare row dictionaries, whole Arrow tables and streamed batches with [pyarrow_example.py](../../examples/profiling-workloads/pyarrow_example.py). Run from the checkout with [PMG installed](../getting-started/installation.md).

```bash
python -m pip install "pyarrow>=14"
cd examples/profiling-workloads
pmg profile --memory fast pyarrow_example.py --records 100000 --mode all --in-process
pmg report --open
```

The example normally starts separate worker processes. `--in-process` keeps all variants inside the process PMG measures. Look for the conversion and write phases. Compare **new RSS** to see how much additional memory each phase required. Arrow buffers can live outside the Python heap.

## Try a smaller batch

```bash
pmg profile --out .pmg/batches.json pyarrow_example.py --records 100000 --mode streaming --batch-size 10000 --in-process
pmg report --open .pmg/batches.json
```

Check the output record count. Repeat the streaming run with the default batch size to isolate the effect of the change. Look for a tradeoff between peak memory and write time.
