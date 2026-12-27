# Find a warning in a data pipeline

Can you use less memory without changing a single output record? In this tutorial you’ll check a Python file, run its two implementations, compare the results and turn a warning into a project rule.

## Get the example

[Install PMG](../getting-started/installation.md). If you already have a checkout, open `examples/profiling-workloads` in your terminal. Otherwise, get a copy with Git.

```bash
git clone https://github.com/AashishTangnami/python-memory-guardian
cd python-memory-guardian/examples/profiling-workloads
```

Stay in this directory for the tutorial. [generators.py](../../examples/profiling-workloads/generators.py) uses the standard library and a simulated API. It reads pages of records, normalizes them and writes compressed files.

## Check the file without running it

```bash
pmg check generators.py
```

Look for `process_eager()` in the output. One finding reads, in part,

```text
process_eager() › `raw_records` — `raw_records` holds every item of list(...) but is used only once, by processed_records(), which only iterates it; pass a generator  [memory-swell.list-once]
```

The code in brackets identifies the rule. Ask PMG to explain it.

```bash
pmg explain memory-swell.list-once
```

## Form a hypothesis

In `process_eager`, these two lists can be alive at the same time.

```python
raw_records = list(iter_raw_records(raw_folder))
normalized = list(processed_records(raw_records))
```

The first list supplies rows to the second. If the consumer reads them only once, it might be possible to process one row at a time. [The rule](../reference/rules/memory-swell.list-once.md) can see the use of the list, but it cannot tell how large the input will be.

Next, [measure the cost on the same input](profile.md).
