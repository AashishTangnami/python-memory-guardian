# Read the memory timeline

Open **Overview** in [the report you just generated](profile.md). Start with the shape of the memory chart. The screenshot below uses a larger input of 200,000 records so the phases are easier to see.

![Overview of the eager and streaming phases with a process memory peak of about 489 MB](../images/report-overview.png)

## Separate a peak from growth

1. In **Phases**, find `process_eager` and `process_streaming`. Change the stack depth with **Shallower** or **Deeper** if necessary.
2. Compare **new RSS**, the extra resident memory above the earlier high point. Memory that Python freed during the first phase can stay resident and serve the second.
3. Select **Focus stacks** to see which calls consumed time in that phase.

A short run can have too few samples to show a function. Increase `--records` if your memory budget allows it. For a direct comparison of process peaks, use [separate runs](compare.md).

## Find the lines that hold memory

Fast mode samples the whole process. To inspect live Python allocations, run a smaller input in **precise** mode.

```bash
pmg profile --memory precise --out .pmg/detail.json generators.py --records 10000 --mode both
pmg report --open .pmg/detail.json
```

In **Memory diagnosis**, compare the peak with the last snapshot. A large amount at the peak with little left at the end points to temporary storage. Inspect the traceback before attributing it to the line that consumed the rows.

![Memory diagnosis for a line that released memory after the peak](../images/report-memory-diagnosis.png)

!!! tip "Use fast mode for timing"
    Allocation tracing adds work. Compare like modes with the same input and interpreter. See [accuracy and cost](../concepts/accuracy.md) for measurement limits.

Next, [compare the implementations in fresh processes](compare.md).
