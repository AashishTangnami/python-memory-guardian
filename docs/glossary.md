# Glossary

| Term | Definition |
|---|---|
| Allocation | A request for memory to keep a new object |
| Allocator | The part of Python or of the operating system that gives memory to a program |
| Baseline | A saved profile that you compare with a later profile |
| Bookkeeping | The memory that `tracemalloc` uses to record allocations |
| Call stack | The list of functions that are active at one time, from the first caller to the current function |
| Extension host | The VS Code process that runs extensions |
| GIL | Global Interpreter Lock. Only the thread with the GIL can run Python bytecode. |
| Hot line | A line that used more time or memory than the settings `hotShare` and `hotMB` |
| Language server | A program that analyzes code and sends warnings to the editor by the Language Server Protocol (LSP) |
| Native code | Code in C, C++ or Rust that a Python library calls |
| Phase | A continuous period of the run in one function of the main thread |
| Profile | The measurements of one run, in `profile.json` |
| RSS | Resident set size: the physical memory that a process uses |
| Sample | One measurement by the sampler thread, every 10 ms |
| Snapshot | A full record of the traced memory in use at one time |
| Static analysis | Analysis that reads the code and does not run it |
| `tracemalloc` | A Python standard module that records Python allocations |
| Webview | A panel in VS Code that shows HTML |
