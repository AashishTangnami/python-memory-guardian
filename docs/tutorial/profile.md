# Profile the pipeline

The example already includes a streaming implementation. Compare it with the list-based version in one run from `examples/profiling-workloads`.

```bash
pmg profile --out .pmg/both.json generators.py --records 20000 --mode both
```

`pmg profile` executes the script. Everything after `generators.py` goes to the script. Here `--mode both` selects the two implementations, while PMG uses its default **fast** memory mode.

## Check the output first

Look for these lines among the phase timings.

```text
eager: 20,000 input -> 17,922 output records, 1 gzip files
streaming: 20,000 input -> 17,922 output records, 1 gzip files
Verified: eager and streaming decompressed outputs match exactly.
```

The example filters cancelled records. It checks the output counts and digest for both versions. If verification fails, investigate the output difference before you compare performance.

## Keep the profile

The example cleans up its temporary data. The profiler keeps `.pmg/both.json`, so you can inspect it without another run.

```bash
pmg report .pmg/both.json
pmg report --open .pmg/both.json
```

The first command prints the summary. The second writes a standalone HTML report and opens it in a browser. On a remote machine use `--html` and copy the generated file to a machine with a browser.

Next, [read the timeline](report.md).
