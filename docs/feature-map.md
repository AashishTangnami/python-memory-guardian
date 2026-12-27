# Python Memory Guardian: implemented feature map

Use this map to trace a feature from its trigger to its result, implementation and tests. Static analysis examines source text; runtime profiling executes the saved script. Source code is the authority for implemented behavior. See the [README](../README.md) for product context and the [user guide](user-guide.md) for usage instructions.

## Start here

| What do you want to understand? | Start with |
|---|---|
| How the main pieces fit together | [System overview](#system-overview) |
| Where a static warning comes from, or where to add a rule | [Static diagnostics](#static-diagnostics) |
| How a `.memory-guardian.json` file changes levels, suppression and rules | [Project policy](#project-policy) |
| What happens when you profile a script | [Runtime profiling](#runtime-profiling) |
| Why a profile fails to load or becomes stale | [Profile loading and freshness](#profile-loading-and-freshness) |
| How line labels, runtime warnings and severity changes work | [Editor annotations and warnings](#editor-annotations-and-warnings) |
| How report charts and source navigation work | [Reports and source navigation](#reports-and-source-navigation) |
| What `.pmg/summary.json` contains and when it is written | [Run summary](#run-summary) |
| Which Python or language server runs | [Interpreter and backend setup](#interpreter-and-backend-setup) |
| How host and container paths connect | [Container execution](#container-execution) |
| How resources reach the installed extension | [Build and packaging](#build-and-packaging) |
| What the pip package holds and what the `pmg` command starts | [The Python package and the `pmg` command](#the-python-package-and-the-pmg-command) |
| How the documentation site is built, checked and published | [Documentation site](#documentation-site) |
| What `npm run dev` sets up, builds and watches | [Development mode](#development-mode) |
| Which components must change together | [Shared contracts and coordinated changes](#shared-contracts-and-coordinated-changes) |

**Contents:** [Overview](#system-overview) · [Implemented features](#implemented-features) · [Developer reference](#developer-reference) · [Planned capabilities](#planned-incomplete-or-unused-capabilities) · [Verification and limits](#verification-and-limits)

Each feature below follows the same order: **behavior → trigger/result → flow → code → branches → tests**. Filenames link to source; named functions identify the relevant entry points. Tables are the feature-to-code map, placed beside the behavior they explain.

## System overview

**Where static and runtime analysis meet**

```mermaid
%%{init: {"fontFamily":"Arial, sans-serif","themeVariables":{"fontSize":"18px","fontFamily":"Arial, sans-serif"},"flowchart":{"curve":"linear","nodeSpacing":32,"rankSpacing":40,"diagramPadding":8,"padding":18,"subGraphTitleMargin":{"top":10,"bottom":24},"htmlLabels":false},"layout":"dagre","htmlLabels":false,"themeCSS":".node rect, .cluster rect { rx: 10px; ry: 10px; } .label, .nodeLabel, .edgeLabel, .cluster-label { letter-spacing: normal; word-spacing: normal; } .edgeLabel rect { stroke: currentColor !important; stroke-width: 1px !important; stroke-dasharray: none; opacity: 1 !important; fill-opacity: 1; rx: 4px; ry: 4px; }"}}%%
flowchart TD
    Src("Python source") -->|open / edit| LSP("Language<br/>server")
    Facts("Interpreter facts") -->|initialize| LSP
    LSP -->|publish findings| MW("Diagnostic<br/>middleware")
    Prof("Profiler") -->|write JSON| JSON("Profile JSON")
    JSON -->|validate| Gate{"Source hash<br/>matches?"}
    Gate -->|fresh: heat| MW
    Gate -->|fresh: annotate| Ed("Editor<br/>annotations")
    MW -->|adjusted<br/>or raw| Probs("Problems")
    JSON -->|render| Rep("Report")
    classDef decision stroke-width:2px,stroke-dasharray:4 3;
    class Gate decision;
```

Static findings come from the selected language server; runtime evidence comes from a validated profile. They meet in the diagnostic middleware, and only when the current source text matches the profiled hash. A stale or absent profile leaves static findings unchanged, while the report can still show historical measurements.

**Diagram key:** rounded rectangles show actions, components or data; dashed diamonds show decisions. Bordered arrow labels describe calls and transfers. Solid arrows show runtime calls or data flow; dotted arrows show build-time dependencies. Diagrams that cross a process boundary group nodes in borderless-titled boxes and name the owning process inside the first node of each box, keeping process names clear of arrow labels. When a flow returns to a process it left, that process appears as a second box below, so arrows run top-down instead of crossing back. Single-process diagrams name the owner in the caption; overview and build diagrams are unboxed. Each diagram shows one complete mechanism, including its main failure branches; repeated nodes refer to the same component. Labels use SVG text with a consistent Arial/sans-serif font at 18 px, explicit line breaks and room around words and process titles. Nodes and process boxes have rounded corners; arrows remain straight and colors follow the viewer.

## Implemented features

### Static diagnostics

The selected Python or Rust language server recognizes source patterns and publishes findings with advice. These are suggestions in diagnostic text; no code actions or automatic edits are registered.

**Trigger:** open, edit, save or close a Python `file` or `untitled` document. **Result:** editor squiggles and Problems entries, optionally adjusted using a fresh runtime profile.

**Analyze and publish — both servers**

```mermaid
%%{init: {"fontFamily":"Arial, sans-serif","themeVariables":{"fontSize":"18px","fontFamily":"Arial, sans-serif"},"flowchart":{"curve":"linear","nodeSpacing":32,"rankSpacing":40,"diagramPadding":8,"padding":18,"subGraphTitleMargin":{"top":10,"bottom":24},"htmlLabels":false},"layout":"dagre","htmlLabels":false,"themeCSS":".node rect, .cluster rect { rx: 10px; ry: 10px; } .label, .nodeLabel, .edgeLabel, .cluster-label { letter-spacing: normal; word-spacing: normal; } .edgeLabel rect { stroke: currentColor !important; stroke-width: 1px !important; stroke-dasharray: none; opacity: 1 !important; fill-opacity: 1; rx: 4px; ry: 4px; }"}}%%
flowchart TD
    subgraph IN[" "]
      Event("Extension host<br/>Open, edit or save")
    end
    subgraph LSP[" "]
      Python("Python server<br/>_publish")
      Analyze("rules.analyze<br/>CPython ast")
      Convert("_lsp_diagnostic")
      Rust("Rust server<br/>publish")
      Native("analyze<br/>tree-sitter")
    end
    subgraph OUT[" "]
      MW("Extension host<br/>Diagnostic middleware")
      Keep("Previous<br/>findings stay")
      UI("Problems")
    end
    Event -->|Python selected| Python
    Event -->|Rust selected| Rust
    Python -->|text, URI, facts, policy| Analyze
    Rust -->|text, URI, facts, policy| Native
    Analyze -->|convert each result| Convert
    Analyze -->|None skips publish| Keep
    Native -->|None skips publish| Keep
    Convert -->|publish via pygls| MW
    Native -->|publish via tower-lsp| MW
    MW -->|apply evidence| UI
```

**Implementation**

| Responsibility | Files and symbols |
|---|---|
| Receive events, debounce edits and publish findings | [Python event handlers](../src/python/memory_guardian/lsp.py#L103) call [`_publish`](../src/python/memory_guardian/lsp.py#L85) directly or through [`_schedule`](../src/python/memory_guardian/lsp.py#L96). [Rust event handlers](../src/rust/src/lsp.rs#L95) use [`publish`](../src/rust/src/lsp.rs#L41). Both close handlers send an empty list directly. |
| Share Python results with other callers | The visitor, [`_list_once`](../src/python/memory_guardian/rules/list_once.py#L49) and [`_module_growth`](../src/python/memory_guardian/rules/module_growth.py#L55) produce [`Finding`](../src/python/memory_guardian/rules/model.py#L18) objects with AST nodes. [`_analyze`](../src/python/memory_guardian/rules/analyze.py#L49) applies policy, deduplicates, renders messages and returns sorted [`Diagnostic`](../src/python/memory_guardian/rules/model.py#L56) records with source ranges and evidence. Each record also has a `summary`, the one-line text for the check command; the server publishes `message` and never the summary. |
| Convert Python diagnostics to LSP | [`_lsp_diagnostic`](../src/python/memory_guardian/lsp.py#L69) converts severity and related locations, copies the message and evidence, and calls [`_lsp_range`](../src/python/memory_guardian/lsp.py#L62) for the main and related ranges. Only the server needs the bundled protocol classes. |
| Parse source, build scope indexes and visit patterns | [rules/analyze.py](../src/python/memory_guardian/rules/analyze.py#L28): `analyze`; [rules/index.py](../src/python/memory_guardian/rules/index.py#L97): `index_file`; [rules/threads.py](../src/python/memory_guardian/rules/threads.py#L19): `classify`; [rules/visitor.py](../src/python/memory_guardian/rules/visitor.py#L73): `Visitor`; [analyze.rs](../src/rust/src/analyze.rs#L61): `analyze`; [index.rs](../src/rust/src/index.rs#L167): `index_with_imports`; [threads.rs](../src/rust/src/threads.rs#L32): `classify`; [visitor.rs](../src/rust/src/visitor.rs#L167): `Visitor::visit` |
| Render advice and sized or neutral messages | [messages.json](../src/python/memory_guardian/messages.json); `render` in [rules/messages.py](../src/python/memory_guardian/rules/messages.py#L21) and [messages.rs](../src/rust/src/messages.rs#L62); `summary` in [rules/messages.py](../src/python/memory_guardian/rules/messages.py#L15) fills a rule's `short` text, in Python only; `prefix` in [rules/positions.py](../src/python/memory_guardian/rules/positions.py#L47) and [positions.rs](../src/rust/src/positions.rs#L46) |
| Convert ranges and suppress marked findings | [rules/positions.py](../src/python/memory_guardian/rules/positions.py#L9): `_utf16`, `_range`; [positions.rs](../src/rust/src/positions.rs#L8): `to_utf16`, `lsp_range`; the marker and its parser are in the policy modules, see [Project policy](#project-policy) |
| Apply runtime evidence before display | [language/client.ts](../src/typescript/language/client.ts#L30): `startClient` middleware; [profiling/diagnostics.ts](../src/typescript/profiling/diagnostics.ts#L31): `StaticDiagnostics.adjust` |

**Important branches and limits**

- Open/save analyze immediately; edits debounce for 350 ms. Invalid syntax retains the last good diagnostics; closing publishes an empty list.
- A source that nests too deeply is treated like invalid syntax: nothing is published and the server goes on. Both analyzers recurse once per tree level. Rust refuses a tree deeper than `MAX_DEPTH` (400) with `deeper_than` in [analyze.rs](../src/rust/src/analyze.rs), which walks with a cursor, and [main.rs](../src/rust/src/main.rs) runs the server and the tokio workers on 16 MB stacks (`STACK_BYTES`), because the default main-thread stack is 1 MB on Windows and 8 MB elsewhere. Without the limit, about 2,600 chained operators ended the Rust process with a stack overflow on macOS. Python stops at the interpreter's recursion limit (measured on 3.13: about 485 chained `+`, about 195 chained calls); `analyze` in [rules/analyze.py](../src/python/memory_guardian/rules/analyze.py) catches the `RecursionError`. The two limits are near each other and not equal. tree-sitter also reports an error for more than 63 nested blocks, where CPython accepts 99.
- Redundant parentheses: CPython's `ast` has no node for them, and tree-sitter keeps a `parenthesized_expression` for each pair. In [syntax.rs](../src/rust/src/syntax.rs), `field`, `call_args`, `decorators` and `outer` (the parent) step over these nodes, so a rule sees `values = (list(produce(n)))`, `(cur.fetchall)()` and `lru_cache(maxsize=(None))` as the Python server does. Before, the Rust server missed 45 findings of the rule fixtures when each callee was in parentheses. Rust code that tests the kind or the identity of a node uses these helpers and not `child_by_field_name` or `Node::parent`.
- Format specs: CPython reads `{x:=^9}` in an f-string as `x` with the spec `=^9`, and tree-sitter reads the walrus there, with an error for most specs. `plain_format_specs` in [fstring.rs](../src/rust/src/fstring.rs) scans the text before it is parsed and writes that `=` as `_` (same length); the rules still read the original text. The tree cannot be repaired instead: with two such fields, error recovery leaves no field nodes.
- Long functions: a rule that needs the same facts about a whole function or loop at each finding works them out once, or the time grows with the square of the function's length. Python keeps them with `once` in [syntax.py](../src/python/memory_guardian/rules/syntax.py), in the dict `_cache` of the visitor; Rust in `Cache` of [syntax.rs](../src/rust/src/syntax.rs) and `Queries` of [sql.rs](../src/rust/src/sql.rs), by node id. Both hold the names that a scope binds, the names that its nested scopes use (`nested_names`), the lists that a loop starts again (`_restarted`, `restarted`) and what happens to each cursor (`_events`, `events`). A function of 2,000 statements takes 0.8 to 1.6 s in Python and 0.2 to 0.9 s in Rust, process start included. `memory-swell.list-once` and `resource-leak.file-handle` still search the function for each name, so 2,000 lists or files in one function take longer than 8 s.
- Line ends: `\n`, `\r\n` and a lone `\r`, as `ast` and the LSP position rules count them. Rust rewrites a lone `\r` to `\n` before it parses (`line_ends` in [analyze.rs](../src/rust/src/analyze.rs); same length, so columns do not move), because tree-sitter does not end a line there and reported a syntax error. A text that starts with a byte order mark is analysed by both: Python replaces the mark with a form feed, which `ast` skips and which is one column wide. VS Code sends neither a lone `\r` nor the mark; other LSP clients can.
- The Python server and [command-line checker](../src/python/memory_guardian/check.py#L148) each call [`rules.analyze`](../src/python/memory_guardian/rules/analyze.py#L28) in their own process. It needs only the standard library and the shared message file. A clean document returns an empty list. Invalid or excessively deep source returns `None`. The server keeps the previous diagnostics and the checker reports an incomplete run.
- Python uses zero-based lines and UTF-16 columns in [`Position`](../src/python/memory_guardian/rules/model.py#L31). The server preserves those ranges. The separate [`data.evidence.source`](../src/python/memory_guardian/rules/analyze.py#L95) fields use one-based lines and zero-based UTF-16 columns. The checker prints one-based lines and character columns. Rust implements its own analysis with `tree-sitter-python` and publishes through `tower-lsp`.
- Both use the same [diagnostic message contract](#shared-contracts-and-coordinated-changes). Python reads the JSON at module import; Rust embeds it with `include_str!` at build time and parses it through `OnceLock` on first render. Message changes require a Rust rebuild.
- Rule context includes import aliases, lexical bindings, loops and known thread targets. No project-wide dataflow analysis is implemented.
- Each diagnostic's `data` payload (`schema_version` 3, built in `analyze` in both servers) carries the rule's evidence strength (`evidence.strength`) and fix safety (`fix_safety`) beside its severity, and `level_source`: `default`, or `policy` when the [project policy](#project-policy) set the level. Both come from `RULE_TRAITS` in [rules/tables.py](../src/python/memory_guardian/rules/tables.py) and [tables.rs](../src/rust/src/tables.rs), keyed by rule code, a missing code, which includes every declared `policy.<id>` code, falls back to the weaker claim. The extension reads only `level_source` (`StaticDiagnostics.adjust`). Parity compares the payload, and `test_every_rule_states_evidence_strength_and_fix_safety` checks that every code has an entry and that the two tables match ([rules reference](06-rules.md#evidence-strength-and-fix-safety)).
- For runtime severity changes, see [Editor annotations and warnings](#editor-annotations-and-warnings).

**Tests:** `long_function_checks` in [parity_test.py](../tests/static/parity_test.py) requires an answer within 30 s, the same from both servers, for functions with thousands of statements. [static_regression_test.py](../tests/static/static_regression_test.py) proves SQL/pandas growth and safe-alternative counterexamples before source checks; [static_semantics_cases.py](../tests/fixtures/static/static_semantics_cases.py) adds parity cases, and [performance_cases.py](../tests/fixtures/static/performance_cases.py) holds positive and quiet cases for every `cpu-bound`, `io-wait` and data-engineering rule. [parity_test.py](../tests/static/parity_test.py) and its rule fixtures compare backend diagnostics and their publish order. Its `shape_checks` run every rule fixture again with a pair of parentheses around every expression that is read (`with_parentheses`; each server must find what the Python server found in the plain file, and both must agree), and compare the servers on lone and mixed carriage returns, a form feed and a line separator, a byte order mark, a null character, and expressions of 150, 3,000 and 5,000 chained parts, where a skipped document must leave the server able to answer for the next one. [server_lifecycle_test.py](../tests/static/server_lifecycle_test.py#L18) checks the published document version, UTF-16 columns, related locations, severity, evidence, and the difference between invalid and clean source.

#### Static rule families

Both servers emit the following codes through their visitor/analyzer, with text and advice from `src/python/memory_guardian/messages.json`. These are source-pattern suggestions in diagnostic messages; the extension registers no code actions or automatic edits.

| Family | Implemented diagnostic codes | Examples of recognized patterns |
|---|---|---|
| Heap inflation | `heap-inflation` | eager `fetchall`, unless the query text bounds the result ([rules/sql.py](../src/python/memory_guardian/rules/sql.py), [sql.rs](../src/rust/src/sql.rs): `bounded_fetch`); streaming `fetchone` and cursor iteration stay quiet |
| Pointer chasing | `pointer-chasing` | pandas loader, Series or DataFrame calls with explicit object dtype |
| Cycles and GC | `cyclic-reference`, `gc-cycle-risk` | looped construction of back-linked classes; back links with finalizers |
| RAM fragmentation | `ram-fragmentation.append`, `ram-fragmentation.no-slots` | per-row containers; looped instances without slots |
| Text inflation | `text-inflation.concat`, `text-inflation.whole-file`, `text-inflation.whole-object` | string `+=` in loops; whole-file line/token reads; a whole stored object read at once (`readall()`, boto3 `["Body"].read()`) |
| Memory swell | `memory-swell.list-arg`, `memory-swell.list-copy`, `memory-swell.list-once`, `memory-swell.method-cache`, `memory-swell.unbounded-cache`, `memory-swell.deepcopy-loop`, `memory-swell.recompile-loop`, `memory-swell.setdefault-loop`, `memory-swell.list-extend-loop`, `memory-swell.concat-loop`, `memory-swell.unbounded-queue`, `memory-swell.fork-start-method`, `memory-swell.spark-to-pandas`, `memory-swell.to-dict-records`, `memory-swell.module-growth`, `memory-swell.mutable-default` | eager lists, unbounded caches (decorator `_check_cache_decorators` or call form `_check_cache_call`, sharing `_maxsize_none`), repeated copies/compilation/default creation, a DataFrame or array rebuilt from itself in a loop (`_check_concat_loop`), queues with no size limit (`_maxsize_zero`), the fork start method chosen by name (`_names_fork`); `toPandas()` and `to_dict("records")`; module-level containers that only grow; mutable defaults that grow |
| Resource, task and frame retention | `resource-leak.file-handle`, `task-retention.asyncio-task`, `frame-retention.stored-exception` | open handles without visible cleanup; discarded task handles; an `except ... as` exception stored beyond its block (`_check_stored_exception`) |
| Single-thread stalls | `single-thread-stall.async-blocking`, `single-thread-stall.list-membership`, `single-thread-stall.cpu-thread` | blocking async calls, repeated list search, known pure-Python thread targets |
| CPU-bound work | `cpu-bound.pandas-iterrows`, `cpu-bound.pandas-apply-rows`, `cpu-bound.polars-map-elements`, `cpu-bound.spark-python-udf`, `cpu-bound.strptime-loop` | per-row pandas iteration and `apply(axis=1)`, Polars `map_elements`, Spark Python UDFs (also a bare `@udf` decorator, checked with the cache decorators), `strptime` in a loop |
| I/O waits | `io-wait.http-no-timeout`, `io-wait.client-in-loop` | `requests` calls without `timeout=` (none with `**kwargs`); engines and clients created inside a loop |

There are **38 codes in 10 grouped rows** above. The source has thirteen naming prefixes if `cyclic-reference` and `gc-cycle-risk`, and `resource-leak`, `task-retention` and `frame-retention`, are counted separately. Diagnostics carry severity, code, source, UTF-16 range and sometimes related locations. A `memory-guardian: ignore` marker on the finding's starting line suppresses that static finding; `ignore[code, group]` limits it to the named codes, and a [project policy](#project-policy) can refuse it. It does not suppress runtime leak diagnostics.

#### Project policy

A `.memory-guardian.json` file changes how both servers treat the Python files in its folder and below: rule levels, what a suppression comment may do, two project name lists, and declared call rules. The [project policy guide](08-project-policy.md) is the user reference; this section maps it to code.

**Trigger:** server start or restart (the client sends every policy file), and a created, changed or deleted policy file (the client restarts the server). From a terminal: `pmg_check.py`, or `pmg check` of the [pip package](#the-python-package-and-the-pmg-command). **Result:** changed severity, removed or refused suppressions, `policy.<id>` findings, one warning message per policy file with problems; for the command, an exit status.

**Policy files to findings**

```mermaid
%%{init: {"fontFamily":"Arial, sans-serif","themeVariables":{"fontSize":"18px","fontFamily":"Arial, sans-serif"},"flowchart":{"curve":"linear","nodeSpacing":32,"rankSpacing":40,"diagramPadding":8,"padding":18,"subGraphTitleMargin":{"top":10,"bottom":24},"htmlLabels":false},"layout":"dagre","htmlLabels":false,"themeCSS":".node rect, .cluster rect { rx: 10px; ry: 10px; } .label, .nodeLabel, .edgeLabel, .cluster-label { letter-spacing: normal; word-spacing: normal; } .edgeLabel rect { stroke: currentColor !important; stroke-width: 1px !important; stroke-dasharray: none; opacity: 1 !important; fill-opacity: 1; rx: 4px; ry: 4px; }"}}%%
flowchart TD
    subgraph HOST[" "]
      Files(".memory-guardian.json<br/>in workspace folders")
      Client("Extension host<br/>readPolicies /<br/>watchPolicies")
    end
    subgraph LSP[" "]
      Load("Language server<br/>load each file")
      Apply("analyze<br/>nearest policy")
    end
    subgraph OUT[" "]
      Notice("Warning message<br/>invalid entries")
      UI("Problems")
    end
    Files -->|findFiles; read text| Client
    Files -->|watcher: restart server| Client
    Client -->|initializationOptions<br/>.policies| Load
    Load -->|problems:<br/>window/showMessage| Notice
    Load -->|policy per folder URI| Apply
    Apply -->|publish: level,<br/>level_source| UI
```

**Implementation**

| Responsibility | Files and symbols |
|---|---|
| Find, read and watch policy files; send them at start; merge queued restarts | [language/policy.ts](../src/typescript/language/policy.ts#L154): `readPolicies`, `watchPolicies`, `folderUri`; [language/client.ts](../src/typescript/language/client.ts#L30): `startClient` (`initializationOptions.policies`); [extension.ts](../src/typescript/extension.ts#L47): the watcher calls `restartClient` |
| Load a policy and report problems | [rules/policy.py](../src/python/memory_guardian/rules/policy.py#L153): `load`, `_strict`, `from_options`, `notice`; [policy.rs](../src/rust/src/policy.rs#L221): `load`, `Policies::from_options`, `Policies::notices` |
| Choose the policy of a document; send the warning messages | `select` in [rules/policy.py](../src/python/memory_guardian/rules/policy.py#L318), `on_initialize`, `on_initialized` and `_publish` in [memory_guardian/lsp.py](../src/python/memory_guardian/lsp.py#L37); `Policies::select` in [policy.rs](../src/rust/src/policy.rs#L364), `initialize`, `initialized` and `publish` in [lsp.rs](../src/rust/src/lsp.rs#L41) |
| Apply levels and suppression comments | `analyze` in [rules/analyze.py](../src/python/memory_guardian/rules/analyze.py#L28) with `Policy.level`, `Policy.suppressed` and `parse_suppression`; `analyze` in [analyze.rs](../src/rust/src/analyze.rs#L61) with `Policy::level`, `Policy::forbids` and `parse_suppression` |
| Declared rules and name lists in the call hook | [rules/visitor.py](../src/python/memory_guardian/rules/visitor.py#L382): `_check_declared`, `visit_Call`; `Declared.text` in [rules/policy.py](../src/python/memory_guardian/rules/policy.py#L51); [visitor.rs](../src/rust/src/visitor.rs#L138): `check_declared`, `add_declared` |
| Texts of policy findings | `_policy` in [messages.json](../src/python/memory_guardian/messages.json); `policy_text` and `rule_codes` in [messages.rs](../src/rust/src/messages.rs#L17) |
| Keep a policy-set level when a profile is loaded | [profiling/diagnostics.ts](../src/typescript/profiling/diagnostics.ts#L21): `levelSetByPolicy`, `StaticDiagnostics.adjust` |
| Editor completion, checks and the starter policy for the file | [memory-guardian-policy.schema.json](../schemas/memory-guardian-policy.schema.json) (`defaultSnippets`: **Starter policy**), registered by `contributes.jsonValidation` in [package.json](../package.json) |
| Check files from a terminal | [`main`](../src/python/memory_guardian/check.py#L186) uses `python_files` and [`Policies`](../src/python/memory_guardian/check.py#L94) to select files and policies. [`check`](../src/python/memory_guardian/check.py#L148) turns the shared diagnostics into rows, each with the `summary` and the `message`, or calls `unparsed` to explain a failure. [`FORMATS`](../src/python/memory_guardian/check.py#L179) prints a row as `concise` (the default) or `full`. The command line names the launcher [pmg_check.py](../src/python/pmg_check.py), which calls that `main`. |

**Important branches and limits**

- The client sends the text of each file; the servers parse and validate it. The two loaders are separate implementations of one format, like the analyzers. Problem strings, their order and the warning text are compared by the parity test.
- An entry with a problem is dropped and the rest applies. A file that is not valid JSON, or whose top level is not an object, gives the empty policy. A policy never stops a server: both ignore any other shape of `initializationOptions.policies`.
- The nearest policy applies alone: among the entries whose folder URI equals the document URI or is followed by `/` in it, the longest wins, and the first of two equal ones. Policies are not merged. Python compares the URI strings as sent; Rust compares them after `Url` parsing. VS Code sends both sides from `Uri.toString()`. An untitled document, or a file outside every policy folder, gets built-in behaviour.
- Levels and suppression are applied after the visitor, in the loop that builds diagnostics, so they cannot change what a rule finds. A level of `off` drops the finding. Python resolves the level of a declared rule in `Policy.level`; Rust resolves it in `add_declared` and does not emit an `off` rule. The output is the same.
- Suppression stays line-based: the marker on the finding's starting line, also inside a string literal. Trimming is spaces and tabs only in both servers. Python splits the source with `split_lines` in [rules/analyze.py](../src/python/memory_guardian/rules/analyze.py#L23) (the line ends that `ast` counts), not `str.splitlines`, which also splits on form feed and Unicode separators and moved every later line; `pmg_check.py` uses the same function for its character columns.
- Declared rules run at the top of the call hook, before the built-in checks, so both servers emit findings in the same order; the parity test compares the publish order of every fixture. Both visitors reach calls in decorators, parameter annotations, default values and annotated assignments (`_visit_func` visits decorators before `_check_cache_decorators`; the Rust `assignment` arm visits `type`); neither visits a return annotation. They match the alias-resolved callee name of one file. A method on an object and a locally bound name do not match. `required_arguments` counts keyword arguments only and skips a call with a `**mapping`.
- The two name lists extend the lookups of `single-thread-stall.async-blocking` and `memory-swell.unbounded-queue`. The thread-classification tables are not extended.
- The client reads the policy file of every workspace folder and of each folder above it directly, then searches below the workspace folders with `findFiles` (`exclude` is `null`, so `files.exclude` cannot hide a policy file; results inside `node_modules` are dropped). The search returns at most 200 files and is cancelled after 5 s; a cancelled search returns nothing, and the output channel says which files were not searched. A file over 1 MB or unreadable is skipped and logged. Entries are de-duplicated by file URI.
- Restart triggers: a watcher event on a policy file (one recursive watcher for the workspace, one non-recursive watcher per parent folder), a delete or rename of a policy file or of a folder that holds one that was sent (`onDidDeleteFiles`, `onDidRenameFiles`), and a change of workspace folders. Events within 300 ms give one restart, and `restartClient` returns the already queued restart when one has not started, so a series of saves gives at most one more start. Each restart runs the interpreter probe again. A folder renamed outside the editor is noticed only if the platform watcher reports the policy file inside it.
- One more read, 5 s after `watchPolicies` is called (`RECHECK_MS`, `changedSinceRead`): if the files on disk are not the list that `readPolicies` last returned, the server restarts. VS Code starts its file watchers in the background, and on the first start of a new profile a policy file created about one second after activation gave no event (seen once in five runs of the extension in VS Code 1.146 on macOS). The read is not repeated.
- `pmg_check.py` is Python only and uses `rules.analyze` directly, with facts from `probe.probe()` in its own process. It finds the nearest policy file by walking up the folders, not by URI, reads it as `utf-8-sig` (the client strips a byte order mark too), analyses a file once however it is spelled, reports a folder it cannot list, and prints one line per finding with character columns. The default line is `path:line:column: level: summary  [code]`: the summary is the scope and subject of the message, then the rule's `short` text from `messages.json` in place of the whole advice, so it quotes no fact of the interpreter and is the same on every Python. `--format full` (earlier name `text`, still accepted) prints `level code message` with the whole message, and `--format json` gives both texts in each row. A declared policy rule has one text, used for both, and a refused suppression adds its sentence to both. After concise findings one line on standard error names `--format full`, and `pmg explain` when the command is `pmg check`. Without a path it checks the current folder. Its last line on standard error states the result (`Files checked: N. Findings: ... Result: pass | fail | not complete`), and standard output is flushed first so that a joined log keeps the order. A file that `rules.analyze` returns nothing for is a problem (exit 2) with the reason from `unparsed`: the syntax error and its line, or the nesting depth. There is no Rust command and no extension command for it.
- Files are left out by `--exclude GLOB` (`excluded`, applied while `python_files` walks, relative to each `PATH`) and by the nearest policy's `exclude` list (`Policies.excludes`, relative to the policy file's folder, also for a file named as a `PATH`, as pre-commit passes them). A pattern matches the relative path or any name in it (`fnmatch`). Both servers validate `exclude` with the same problem texts and ignore it otherwise.
- [The isolation test](../tests/static/policy_test.py#L247) imports `rules` and `pmg_check` with `python -I -S`. It checks that neither changes `sys.path` or loads `_vendor`, `lsprotocol`, `pygls` or the server. [The standalone test](../tests/static/policy_test.py#L665) compares fixture results from the [minimum set of files](08-project-policy.md) with those from a full checkout. It normalizes digits in messages because the probe can measure different sizes on separate runs.
- Known differences between the servers that remain: tree-sitter reads `type(x).attr = v` as a type alias, so Rust sees no call there; Python's `ast` normalizes identifiers (NFKC) and Rust compares source text; `serde_json` and `_strict` disagree at the exact float limit; Rust rejects `initializationOptions` nested deeper than about 128 levels with a parse error (no client builds this from policy files, whose text travels as a string).
- The schema is for the editor only. The servers do not read it; `policy_test.py` checks that its rule list equals the codes and groups of `messages.json`, and that its starter snippet loads without a problem and gives the two findings it promises.

**Tests:** `policy_checks` in [parity_test.py](../tests/static/parity_test.py) runs [policy_cases.py](../tests/fixtures/static/policy_cases.py) under [policy_cases.policy.json](../tests/fixtures/static/policy_cases.policy.json) on each server (levels, rejected suppressions, messages, payload), checks which policy applies to a document, and compares the warning for [policy_invalid.policy.json](../tests/fixtures/static/policy_invalid.policy.json) with [policy_invalid.problems.json](../tests/fixtures/static/policy_invalid.problems.json); then it requires both servers to agree on every run. [policy_test.py](../tests/static/policy_test.py) tests the Python loader, parser, analysis and `pmg_check.py` directly. [test_policy.js](../tests/client/test_policy.js) tests the client with a simulated VS Code. No automated test runs in a real VS Code window. The feature was run once with a script in the extension host of VS Code 1.146 on macOS, with both backends: a policy above the workspace folder, a created, changed, unreadable and deleted nearer policy, ten quick saves, an edit and its undo, an untitled document, the schema marks for a misspelled rule and an unknown key, and the starter policy inserted from an empty file. That script is not in the repository, and Windows and Linux were not run.

`memory-swell.list-once` is a separate pass in both servers ([rules/list_once.py](../src/python/memory_guardian/rules/list_once.py#L49) `_list_once`, [list_once.rs](../src/rust/src/list_once.rs#L82) `list_once`) rather than part of the visitor. For the module and every function, it takes `name = list(x)` (one positional argument, no keywords) or `name = [comprehension]` with a plain name target and no annotation or chained target, and reports it when, in that scope's body (nested scopes included), `name` is bound exactly once and loaded exactly once, after the assignment, outside any nested function, and that load only iterates it: a `for` or comprehension iterable, an argument to `sum`/`any`/`all`/`min`/`max`/`iter`/`enumerate`/`zip`, or a positional argument to a module-level function of the file whose matching parameter is itself loaded once, never rebound, and only iterated. It stays quiet when a generator would not work: `_eager_only` / `eager_only` finds `await` or a call that starts work, `_read_in_same_block` / `read_in_same_block` requires the load in the block of the assignment or below it, `_read_again` / `read_again` finds the load (or the callee's load of its parameter) in a loop or comprehension part that runs again without the assignment running again, and `_source_changes` / `source_changes` finds a name that the list is built from being changed or rebound before the statement that reads the list ends (`GROW_METHODS`, `SHRINK_METHODS`, `sort`, `reverse`, `close`, `execute`, the in-place set methods, subscript and name writes); unless the list is independent (`_independent` / `independent`: its own source and no calls in its element or filters), any call outside a short read-only list, `await` or `yield` in that range counts as a change; for an independent list only a second `open` does. A list of calls read by `all` or `any` is left alone. Bindings counted are assignment, for and comprehension targets, walrus, `with`/`except`/`match` `as`, `del`, `global`/`nonlocal`, parameters, def/class names, and any name in an import (both servers treat import names alike so parity holds). [list_once_cases.py](../tests/fixtures/static/list_once_cases.py) has the positive and quiet cases with `# expect:` markers.

`text-inflation.concat` and `resource-leak.file-handle` each ask one more question before they report, with the same two helpers in both servers ([rules/syntax.py](../src/python/memory_guardian/rules/syntax.py), [syntax.rs](../src/rust/src/syntax.rs)). `fresh_each_pass` silences a `+=` whose target is the loop variable or a part of it, or is assigned, without reading itself, by an earlier statement (also an `if` whose every branch assigns or leaves, or a `with` body) on the way from the innermost loop to the `+=`; an assignment in a branch that the `+=` is not in does not count. `handed_on` silences an `open` whose named handle is closed, returned, yielded, stored or entered by `with` in its scope, directly or through a wrapper (a callee whose name starts with a capital, or `closing`); an `open` assigned to an attribute or subscript is stored from the start. What `open(p).read()` or `[0]` returns is not the handle, so storing that value does not count. [new_rules_cases.py](../tests/fixtures/static/new_rules_cases.py) has the cases of both.

`ram-fragmentation.append` reports only inside a loop that takes its items from a stream: `in_stream_loop` in both servers (the names are `STREAM_CALLS`, `STREAM_METHODS`, `ROW_READS` and `ITEM_WRAPPERS` in the rule tables), and only when the list is not assigned again or cleared inside that loop.

`memory-swell.list-copy` stays quiet when the loop needs its copy (`_needs_copy` in [rules/visitor.py](../src/python/memory_guardian/rules/visitor.py), `needs_copy` in [visitor.rs](../src/rust/src/visitor.rs), with `SNAPSHOT_MUTATORS` in the tables of both).

`single-thread-stall.list-membership` follows names bound to a list (`list_names`). A loop, comprehension, `with` or unpacking target forgets the name (`_forget_lists`), and a short constant list that is only read is quiet (`_short_constant_list`, `SHORT_LIST`); each scope is walked once.

`text-inflation.concat` uses the same `once` mechanism, per string name and outermost loop (`_accumulation` / `accumulation`). `_appends_in_place` / `appends_in_place` lowers it to Info with the `local` texts of its [messages.json](../src/python/memory_guardian/messages.json) entry, chosen by a `variant` value in the finding.

`ram-fragmentation.no-slots` is reported once per class: the finding carries the line of the class (`once`), and `analyze` in both servers keeps the first by position after levels and suppression comments. The kept finding lists the other places in `data.other_sites`; `StaticDiagnostics.adjust` moves it to the hottest one of a fresh profile.

`memory-swell.module-growth` is a second separate pass, run after `list_once` ([rules/module_growth.py](../src/python/memory_guardian/rules/module_growth.py) `_module_growth`, [module_growth.rs](../src/rust/src/module_growth.rs) `module_growth`), because it needs the whole file: the module-level bindings first, then every function. It takes the visitor's final module-level import table (`v.idx.imports`), so `deque` or `defaultdict` resolve as in the visitor. A name counts only when it is bound once at module level to an empty container (`EMPTY_CONTAINER_CALLS`), a function that does not bind the name locally (`bound_names`) adds to it (`GROW_METHODS`, or a stored subscript), and nothing in the file takes from it (`SHRINK_METHODS`, `del name[key]`, `global` plus rebinding). The related location is the earliest growth site by position, so the order in which each server walks the tree does not matter.

The other new rules sit in the visitor. `_check_performance` / `check_performance` runs right after the async-blocking check in `visit_Call` / `visit_call`, so two findings on one callee (`requests.get` in `async def`) are published in the same order by both servers; methods sit on the method name, calls by name on the callee, as `heap-inflation` and `single-thread-stall.async-blocking` do. `_check_mutable_defaults` / `check_mutable_defaults` runs after the cache-decorator check, before the defaults are visited. A parameter counts as rebound when any binding of its name appears in the function body (`is_binding` in Rust; a stored or deleted name, an `except ... as`, or an import alias in Python); an augmented assignment (`acc += rows`) counts as growth. The name tables are `HTTP_CALLS`, `CLIENT_CTORS`, `SPARK_UDF`, `STRPTIME`, `GROW_METHODS`, `SHRINK_METHODS` and `EMPTY_CONTAINER_CALLS` in [rules/tables.py](../src/python/memory_guardian/rules/tables.py) and [tables.rs](../src/rust/src/tables.rs). The rule set came from the rule plan; its prototype counts on the example repositories, the standard library and installed packages were reproduced by the finished rules.

`frame-retention.stored-exception`, `memory-swell.concat-loop`, `memory-swell.unbounded-queue` and `memory-swell.fork-start-method` run inside the visitor's single descent and add no tracked scope state. The three call rules are checks in `visit_Call` / `visit_call`. The stored-exception rule is the visitor's `except` hook (`visit_ExceptHandler`, the `except_clause` arm): for a handler with an `as` name it walks that handler's body once with `_occurrences` / `occurrences` (`skip_handlers`), stays quiet if the name is rebound there, and reports each load that `stored_into` recognizes as a store and `in_nested_scope` places in the handler's own scope. With `skip_handlers` the walk does not enter a nested `except ... as` block, which its own check covers, so each node is searched by at most one handler and the cost stays proportional to the file. `_occurrences`, `stored_into` and `in_nested_scope` live in [rules/syntax.py](../src/python/memory_guardian/rules/syntax.py) and [syntax.rs](../src/rust/src/syntax.rs); `list_once` uses the same `_occurrences` (it moved there from `list_once` so that the visitor can call it without an import cycle). The name tables are `QUEUE_CTORS`, `START_METHOD_CALLS`, `CONCAT_SEQUENCE_CALLS`, `CONCAT_FIRST_ARG_CALLS` and `STORE_METHODS` in [rules/tables.py](../src/python/memory_guardian/rules/tables.py) and [tables.rs](../src/rust/src/tables.rs). Rust-only helpers cover tree-sitter shapes that CPython's `ast` has already normalized: `wrapped` and `unwrap_target` (redundant parentheses), `assign_targets` (a chained assignment, which nests here and is one `Assign` with several targets in `ast`; code that reads an assignment's value or all its targets uses it), `sole_assignment` (one plain target), `is_str_literal` and `is_zero_literal` (literal values). [new_rules_cases.py](../tests/fixtures/static/new_rules_cases.py) has the cases that must and must not fire; [static_regression_test.py](../tests/static/static_regression_test.py) checks their severity and advice on both servers and runs the stored-exception cost witness.

[Back to navigation](#start-here)

### Runtime profiling

The editor command and standalone CLI run the same profiler. It executes the target script, samples thread timing and records memory evidence according to the chosen mode.

**Trigger:** `pythonMemoryGuardian.profileFile` (Profile Current File, no script arguments, no prompt), `pythonMemoryGuardian.profileFileWithArgs` (Profile Current File with Arguments..., asks for arguments remembered per file), or direct `pmg_profile.py` invocation, also through `pmg profile` of the [pip package](#the-python-package-and-the-pmg-command). **Result:** task/terminal output and schema-3 `.pmg/profile.json`.

**Launch the profiler**

```mermaid
%%{init: {"fontFamily":"Arial, sans-serif","themeVariables":{"fontSize":"18px","fontFamily":"Arial, sans-serif"},"flowchart":{"curve":"linear","nodeSpacing":32,"rankSpacing":40,"diagramPadding":8,"padding":18,"subGraphTitleMargin":{"top":10,"bottom":24},"htmlLabels":false},"layout":"dagre","htmlLabels":false,"themeCSS":".node rect, .cluster rect { rx: 10px; ry: 10px; } .label, .nodeLabel, .edgeLabel, .cluster-label { letter-spacing: normal; word-spacing: normal; } .edgeLabel rect { stroke: currentColor !important; stroke-width: 1px !important; stroke-dasharray: none; opacity: 1 !important; fill-opacity: 1; rx: 4px; ry: 4px; }"}}%%
flowchart TD
    subgraph EXT[" "]
      Editor("Extension host<br/>Prepare run")
      Prepare("Check output folder<br/>or stage helpers")
      Plan("buildProfileLaunch")
      Task("VS Code<br/>ProcessExecution")
      Stop{"Invalid file,<br/>save fails,<br/>or cancel?"}
      Cancel("No task")
    end
    subgraph PROC[" "]
      Main("Target Python<br/>Profiler main")
    end
    Editor -->|validate, save, mode, arguments if asked| Stop
    Stop -->|yes: stop| Cancel
    Stop -->|no, read settings| Prepare
    Prepare -->|unsafe path or staging error| Cancel
    Prepare -->|run options and target| Plan
    Plan -->|required mapping missing| Cancel
    Plan -->|command, argv and cwd| Task
    Task -->|executeTask| Main
    CLI("CLI + script args") -->|call main| Main
    classDef decision stroke-width:2px,stroke-dasharray:4 3;
    class Stop decision;
```

**Capture and write**

```mermaid
%%{init: {"fontFamily":"Arial, sans-serif","themeVariables":{"fontSize":"18px","fontFamily":"Arial, sans-serif"},"flowchart":{"curve":"linear","nodeSpacing":32,"rankSpacing":40,"diagramPadding":8,"padding":18,"subGraphTitleMargin":{"top":10,"bottom":24},"htmlLabels":false},"layout":"dagre","htmlLabels":false,"themeCSS":".node rect, .cluster rect { rx: 10px; ry: 10px; } .label, .nodeLabel, .edgeLabel, .cluster-label { letter-spacing: normal; word-spacing: normal; } .edgeLabel rect { stroke: currentColor !important; stroke-width: 1px !important; stroke-dasharray: none; opacity: 1 !important; fill-opacity: 1; rx: 4px; ry: 4px; }"}}%%
flowchart TD
    subgraph PROC[" "]
      Start("Target interpreter<br/>prepare_capture")
      Run("runner.run<br/>Execute and sample")
      Stop("Capture.stop")
      Data("Profiler.measurements")
      Finish("build_report")
    end
    Guard("Guard parent") -->|auto launches child| Start
    Direct("Guard off") -->|run in process| Start
    Start -->|start selected collectors| Run
    Run -->|exit, exception or atexit| Stop
    Stop -->|collect final evidence| Data
    Data -->|detached records| Finish
    Finish -->|add allocator result,<br/>write atomically| JSON("Profile or child JSON")
    Start -->|setup fails| Missing("No new target profile")
    Finish -->|write fails| Missing
```

**Implementation**

| Responsibility | Files and symbols |
|---|---|
| Validate and save the document, prompt for run options, resolve the interpreter or stage helpers, then submit the task | [`ProfileView.profile`](../src/typescript/profiling/controller.ts#L92) connects both commands to [`runProfiler`](../src/typescript/profiling/runner.ts#L28). [`splitArgs` and `enclosingFunction`](../src/typescript/profiling/runOptions.ts) parse editor input. [`processExecution`](../src/typescript/profiling/runner.ts#L109) passes the executable and arguments separately to VS Code. |
| Build local and container profiler commands | [`buildProfileLaunch`](../src/typescript/profiling/launch.ts#L36) takes plain settings, paths and the selected target. It returns the command, argument array and working directory. [`profileOutput`](../src/typescript/profiling/launch.ts#L32) supplies the same host output path for the folder check and the launch. |
| Parse options and dispatch the process | [pmg_profile.py](../src/python/pmg_profile.py#L85) calls [`parse_args`](../src/python/pmg_profiler/cli.py#L20) and [`runner.run`](../src/python/pmg_profiler/runner.py#L24). An auto-guard parent delegates to [`supervise`](../src/python/pmg_profiler/guard.py#L204) before module resolution or collector startup. |
| Load and execute a script or module | [`resolve_target`](../src/python/pmg_profiler/target.py#L56) resolves roots and the module spec. [`Target.load_main`](../src/python/pmg_profiler/target.py#L38) prepares a persistent `__main__`. [`exec` stays in `run`](../src/python/pmg_profiler/runner.py#L80) so the CLI adds only two launcher frames to bounded tracebacks. |
| Start and stop CLI collectors | [`prepare_capture`](../src/python/pmg_profiler/backends.py#L77) selects optional helpers. [`Capture.start`](../src/python/pmg_profiler/backends.py#L27) starts Memray when selected, then the standard profiler and optional diagnostics. [`Capture.stop`](../src/python/pmg_profiler/backends.py#L55) reverses that order so Memray includes the exit snapshot. |
| Publish the CLI report | [`finish`](../src/python/pmg_profiler/runner.py#L65) stops the collectors, requests [`Capture.report`](../src/python/pmg_profiler/backends.py#L62) and writes the result atomically. A guarded child writes its own file for the parent to read. Service mode calls `Profiler.report` directly. |
| Sample stacks, time and RSS | [pmg_profiler/session.py](../src/python/pmg_profiler/session.py#L49): `Profiler.start`; [pmg_profiler/sampler.py](../src/python/pmg_profiler/sampler.py#L159): `_run`/`_sample_loop`, `_walk`, `_code`, `_record_stack`; [pmg_profiler/system.py](../src/python/pmg_profiler/system.py#L13): `make_rss_reader`, `thread_cpu_clock`, `sleep_overhead` |
| Timestamped process memory observations, timeline stack context and snapshot budgets | [pmg_profiler/memory.py](../src/python/pmg_profiler/memory.py#L96): `sample`, `native_estimate`; [pmg_profiler/timeline.py](../src/python/pmg_profiler/timeline.py#L21): `observe`, `record` |
| GC frequency, pause, collected and uncollectable counts | [pmg_profiler/gc_recorder.py](../src/python/pmg_profiler/gc_recorder.py#L24): `GCRecorder.start`, `callback`, `stop`, `report` |
| Bounded nested owner paths and object footprints | [pmg_profiler/retention.py](../src/python/pmg_profiler/retention.py#L61): `root_walk`, `find_holders`, `largest_objects`, `sized` |
| Explicit workload, cleanup, cycle, copy, structure and shared-access evidence | [pmg_diagnostics.py](../src/python/pmg_diagnostics.py): `install`, `checkpoint`, `operation_cleanup`, `shared_read`, `shared_write`, `shared_outcome`, `merge_traces`; [diagnostic API](advanced/diagnostics.md) |
| Optional actual Python/native allocator records and saved binary capture | [pmg_profiler/allocations.py](../src/python/pmg_profiler/allocations.py); [allocator guide](advanced/allocator-capture.md) |
| Precise mode for one function | [pmg_profiler/trace_function.py](../src/python/pmg_profiler/trace_function.py#L24): `TraceFunction.enable`, `_on_start`, `_exit`, `disable` |
| Collect precise retention and possible holders | [pmg_profiler/memory.py](../src/python/pmg_profiler/memory.py#L214): `snapshot`, `leaks`; [pmg_profiler/retention.py](../src/python/pmg_profiler/retention.py#L162): `find_holders` |
| Snapshot memory per traceback; name frames; capture the peak | [pmg_profiler/memory.py](../src/python/pmg_profiler/memory.py#L214): `snapshot` (one append per trace, C-level `sum()` per traceback), `memory_stacks`, `sample` (plateau and doubling triggers); [pmg_profiler/sources.py](../src/python/pmg_profiler/sources.py#L158): `function_at` |
| Count optional line execution events | [pmg_profiler/line_monitor.py](../src/python/pmg_profiler/line_monitor.py#L22): `LineMonitor.enable`, `on_line_event` |
| End collection and detach measurements | [`Profiler.stop`](../src/python/pmg_profiler/session.py#L65) closes the sampling window. [`Profiler.measurements`](../src/python/pmg_profiler/session.py#L97) collects [sample counters and frame descriptors](../src/python/pmg_profiler/sampler.py#L71), [memory evidence](../src/python/pmg_profiler/memory.py#L365) and [verified source hashes and symbols](../src/python/pmg_profiler/sources.py#L77). It runs after service metadata is available. |
| Build the report | [`Profiler.report`](../src/python/pmg_profiler/session.py#L124) passes a detached [`Measurements`](../src/python/pmg_profiler/measurements.py#L74) to [`build_report`](../src/python/pmg_profiler/report.py#L8). The builder computes line and function rows, stack indexes and a bounded timeline without any collector, source lookup or process query. |

**Important branches and limits**

| Mode | Collected memory evidence |
|---|---|
| `fast` | Timestamped process RSS observations; no allocating-line or thread attribution |
| `precise` | Live traced block bytes and allocation tracebacks at snapshots; recent retention candidates and bounded owner paths; net growth, transient peaks and bookkeeping remain process observations |
| `off` / time only | RSS and traced memory unavailable; sampled time and process GC callbacks remain |

- The editor requires a saved Python file and saves dirty text before prompting. Invalid editors warn; save failure or Quick Pick cancellation launches no task. The `memoryMode` setting supplies placeholder text; the actual selected item supplies the CLI mode.
- Timing is sampled per thread and classified as Python, native, waiting or unsplit where clocks/GIL signals permit. The GIL signal in `Sampler._sample_loop` is the sleep overshoot plus `held`: a stall of the sampler's own work beyond twice its `time.thread_time()` CPU and 4 switch intervals (it lost the GIL mid-sample and waited out a GIL-holding call; on 3.9 `sorted()` in `workload.py` read as Python in 2 of 3 runs without it). Native timing is estimated at Python call sites; native stacks are not captured. Each sample walks a thread's frames once (`_walk`): the innermost user frame gives line attribution, and the frames from the outermost user call to the active frame (at most 128) become the stack, keyed by interned code ids so the sampler hashes small ints; `report` decodes them into frame records, merged by content.
- `profile.frames` / `--frames` controls precise traceback depth (1–64, default 4; `Profiler` defaults to 4 too, so service mode matches). Profiles without `frames` were recorded at 2, and readers fall back to 2. `profile.monitoring=lines` / `--monitoring lines` uses Python 3.12+ `sys.monitoring` for line-event counts and records why activation failed when unavailable. Timing remains sampled. `LineMonitor.on_line_event` returns `sys.monitoring.DISABLE` for library and stdlib lines, turning LINE events off at that location for this tool after one event, and resolves user paths once per file name; user lines keep exact counts.
- Only **Profile Current File with Arguments...** asks for the script's arguments after the mode (an input box remembered per file in workspace state; Escape cancels). `splitArgs` splits them like a shell does for plain words (quotes and backslash escapes, no variables or globs; unterminated quotes are rejected in the input box), and they follow the script path in argv. When the cursor is inside a function (`enclosingFunction`: the nearest `def` above with smaller indentation, skipping blank and comment lines), the Quick Pick adds **precise, only while `f()` runs**, which passes `--trace-function f`.
- The CLI also accepts `--root`, `--out`, `--interval` and target-script arguments. `Profiler.measurements` records how the run started as `run`: the script's own arguments, the UTC start time and `sys.platform`; [compare/compare.ts](../src/typescript/compare/compare.ts) uses it to warn when compared runs differ.
- **Precise mode for one function** (`--trace-function NAME`, needs `--memory precise` and Python 3.12+; argparse rejects otherwise): `tracemalloc` is not started at launch. A `sys.monitoring` tool (ID 4 or 3, whichever is free) receives PY_START for every function once; non-matching code returns `DISABLE`, so it runs untouched after its first call (toggling the global event set does not re-enable it, measured). Matching code (`co_name` or `co_qualname` without `.<locals>` equal to the name, in user files) gets a local PY_RETURN; the first outermost call starts `tracemalloc` and enables PY_UNWIND, and when the depth returns to 0 (return or exception) `TraceFunction._exit` snapshots and then stops tracing, because `stop()` clears every trace. Recursion and several threads share one depth counter; a generator's window lasts until it finishes or is closed. A lock keeps the sampler from snapshotting while a window opens or closes. `MemoryTracker.precise` treats tracing that is off between calls as expected, not lost. Leak detection and holder search are off, because each call starts tracing afresh (the Overview shows "Leak detection: off" instead of a count). There is no native estimate (`native_untraced_mb` is null, source native values are unavailable, and the Overview says "not measured"): Python memory allocated outside the traced calls is untraced, so RSS minus traced memory would count it as native (measured: 219 MB of plain strings). `report` writes `trace_function` (`name`, `calls`, `traced_s`; a call still running at exit, in a background thread, is counted up to exit), and the exit memory-stack table is the last call's end. Measured on `generators.py` (200,000 records): 48.6 s tracing only `process_eager` against 122.0 s for the whole run and 11.4 s untraced; the function itself costs the same either way (`tracemalloc` alone took it from 3.95 s to 30.6 s, and to 32.5 s when started just around the call).
- **Bookkeeping and RSS residual:** tracer bookkeeping is a process observation. `MemoryTracker.native_estimate` subtracts independently observed peaks from RSS growth, so its value is an uncertain residual. Ambiguous values are null: the residual is reported only above twice the largest bookkeeping plus the snapshot memory that RSS kept (`MemoryTracker.snap_rss_max`, measured at the sample after each snapshot as RSS growth beyond traced and bookkeeping growth, at most `SNAPSHOT_RSS_PER_BOOK` × that snapshot's bookkeeping). A reported value still includes that snapshot memory. Tests: `test_native_estimate_excludes_snapshot_memory_the_allocator_kept` (scripted) and `test_native_estimate_excludes_tracemalloc_bookkeeping_in_a_real_run` (a real 300k-dict run). It is unavailable after scoped/lost traces. No source line or sampled stack receives native allocation bytes.
- **Allocation by call path:** snapshot tracebacks provide source paths for live traced blocks. Sampled time stacks do not provide allocation provenance; new profiles omit their legacy `alloc_bytes`. The optional allocator backend provides separate actual allocating-thread records and native stacks where available.
- **Timeline stacks:** each kept timeline point also records the main thread's stack key in a parallel list, thinned together with the timeline; `report` writes `timeline_stacks` (an index into `stacks.samples`, or -1 when the main thread had no user frame; -1 for the exit point).
- A snapshot holds the GIL, so user threads only wait while it runs. `Sampler._sample_loop` restarts its wall and process clocks after each snapshot, so that pause is not charged to the next sampled line (it remains in `wall_s` and `snapshot_cost_s`). Before this, 2.1 s of snapshots in a `generators.py` run put 0.5 s of waiting time on a generator that takes 0.04 s.
- Recent growth candidates use the last four to six snapshots (both `leaks` callers run after the exit snapshot, which adds a point but no time), at least three meaningful rises, no meaningful decline, a rise in the last three changes and at least 1 MiB held at actual exit. With five snapshots and a rise required in the last two, growth that ended just before a later line's spike snapshot and the exit snapshot had only two rises (3.13t: 1 run in 5 of `workload.py` L24). A plateau discards warmup rises. This is not a confirmed leak; the diagnostic API requires declared cleanup or repeated workload evidence. Owner search has depth, node, item and time limits.
- A snapshot charges a traceback to its innermost user frame. Frames in the `pmg_profiler` package, in `pmg_profile.py` and in `tracemalloc` mark the profiler's own memory, which is left out. Frames in `pmg_diagnostics.py` are neither: the snapshot passes over them like library frames, so memory that a user line allocates through the helper stays with that line (`test_diagnostics_helper_allocations_stay_with_the_calling_line`).
- Each snapshot sums bytes per allocation traceback. The loop runs while `tracemalloc` traces it, so each trace only appends a reference to its existing size object and `sum()` totals each traceback in C (about 9x faster than adding in Python, which created one traced integer per trace); per-line `held` totals and the memory-stack tables derive from those sums. The bytes-per-traceback tables of the snapshot where user lines held the most and of the latest snapshot are kept; `MemoryTracker.memory_stacks` writes them as `memory_stacks.peak` and `.exit`, at most 20,000 stacks each (the rest summed as `other_bytes`), outermost frame first, trimmed to start at the outermost user frame like time stacks, and flagged when `tracemalloc` cut the traceback. `SourceFiles.function_at` names frames from source (`co_qualname`-style names and decorator-adjusted first lines, inline-scope callers resolved from the traceback, comprehension scopes before 3.12, a 2 s parse budget) so time and memory frames share an identity.
- Peak capture: routine snapshots stay within 10% of the traced time (the run, or with `--trace-function` only the traced calls), predicted with the larger of the clamped rate and the last large snapshot's measured rate, so the cap holds against actual cost (with only the clamped rate, routine snapshots reached 11.3% at 6 frames). A routine snapshot may use at most half the remaining headroom (`MemoryTracker.sample` charges twice its predicted cost): on a slow host, snapshots during `workload.py`'s 48 MB list build cost up to 15 ns/B against an 11 ns/B prediction, overshot the cap (11.2%), and left no budget for the later `leaky()` trend, so L24 was not flagged. Peak-capture budgets (`PLATEAU_BUDGET`, `DOUBLING_BUDGET`) are shares of the same traced time; halving them on `generators.py` changed neither their cost (16 s, each snapshot about 1.6 s at 400 MB) nor the peak captured (98%), so they were kept. A plateau snapshot is taken when the running maximum of traced memory has not risen 1% for five samples, is still within 10% of it, and is 25% and 5 MB above any captured high (budget: the elapsed time, at least 2 s); a doubling snapshot whenever traced memory is twice the captured high (budget: half the elapsed time, at least 1 s). `peak_snapshots` and `peak_snapshot_cost_s` report them. Cost is predicted from `tracemalloc` bookkeeping at 8 ns/byte (measured 5–8), refined only from snapshots with at least 8 MB of bookkeeping and clamped to 4–20 ns. On free-threaded builds (`system.free_threaded_build`) the prior is 150 ns/byte, clamped to 10–300 ns (measured 113–256 on a state's first snapshot, 15 repeated, on 3.13.18t): with the GIL-build prior, a first 22 MB snapshot was predicted at 0.9 s, took 3.05 s and spent the routine budget until after `leaky()` ended. `tracemalloc.reset_peak()` runs after each snapshot so its own objects do not inflate the traced peak.
- At exit, fast and precise modes list bounded user-root footprints and nested owner paths. Values from `sys.getsizeof` and immediate items overlap parent/child rows. Native buffers absent from `__sizeof__` are unavailable. `complete` describes this bounded scan, with explicit scope and traversal limits.
- `stop` adds a post-script RSS/traced-memory sample; `report` retains the endpoint while bounding the timeline to 300 points. During the run, `Timeline.record` keeps at most `TIMELINE_CAP` (600) evenly spaced samples, halving the keep rate each time it fills, so the profiler's own memory stays constant instead of growing with run length and being charged to user lines. RSS is read once per sample; `rss_max` tracks every sample, so `rss_peak_mb` and `native_untraced_mb` include spikes that thinning drops from the timeline. It also emits line/function data, stack samples, source metadata and verified hashes.
- Normal exit, `SystemExit`, `KeyboardInterrupt` and script exceptions all attempt finalization. Non-daemon threads can defer it through `atexit`. Failure during setup or report writing can prevent output.
- If the script stops `tracemalloc` (for example an interpreter probe or a memory test), `MemoryTracker.precise` records `memory_tracing_lost_s` and precise collection ends: no further snapshots, traced-memory samples or exit leak/holder search, and `report` emits no `leak_runs`. Time sampling and RSS continue and the profile is still written. A `stop()` followed by `start()` between two samples is not detected.
- On a free-threaded build (`system.free_threaded_build`, which falls back to the current GIL state when the build configuration cannot be read), `Sampler` never calls `sys._current_frames()`: reading a running thread's frames without the GIL crashed 3.13.3t and 3.14.0a6t. Memory sampling continues; the report sets `stack_sampling.active` to `false` with a reason, and `runNotes` shows it. Such a profile has no per-line time, stacks, function totals or phases; `compareProfiles` marks time changes against it as context, and `buildSummary` states that time was not sampled. `heat` returns "unknown" instead of "cold" for lines without evidence, so static findings are not demoted; the report view opens the Stack Explorer on `mem_peak` and explains the empty top-lines and Phases panels.
- The exit scans in `retention.py` (`sized`, `root_walk`, `find_holders`) keep a partial sample and mark the scan truncated when another thread changes a container during the scan, instead of raising and losing the profile.
- `common.write_json_atomic` writes through a new temporary file with a random name (`tempfile.mkstemp`, exclusive create) and replaces the output, so a link planted in the output folder is never followed. It sets mode 0644 (mkstemp creates 0600), so the extension can read a report that a root container wrote.
- Service mode ([pmg_profiler/service.py](../src/python/pmg_profiler/service.py)): [pmg_service/sitecustomize.py](../src/python/pmg_service/sitecustomize.py), on `PYTHONPATH`, runs at interpreter start in every process. With `PMG_PROFILE=1` it reads `config_from_env` and calls `install`, which patches the entry function when its module is imported (`_PatchAfterImport`, a meta-path finder that wraps the loader's `exec_module`), or at once if it is loaded; then it imports any `sitecustomize` it hides (`_chain`). Copied into `site-packages` (for workers whose `PYTHONPATH` a process manager replaces), it finds the profiler through `PMG_PROFILE_HELPERS`. The start-up line names the process ID, so a log shows which process loaded the hook. `CallProfiler.wrap` (sync or async) runs a new `Profiler` session per call, one at a time (`lock`, non-blocking; skipped calls are counted), with one shared `SourceFiles` inventory (`remember` runs once), and `Sampler.only_threads` limited to the calling thread and threads started during the call. `end` writes `<out>/<service>/<pid>-<call>.json` with `run.service`; an error there is logged and never raised into the service. There is no guard.
- Several roots: `--root` may be given more than once (`cli.parse_args`); `common.UserFiles` keeps the folders as `roots` (a folder inside another is dropped) and `is_user` matches any of them; `sources.SourceFiles.remember` walks each, and `allocations._under_root` accepts a tuple. The profile lists them in `run.roots`. The [launch builder](../src/typescript/profiling/launch.ts#L41) puts the file's workspace folder first, or its parent directory outside a workspace. In container mode [`rootArgs`](../src/typescript/profiling/launch.ts#L66) skips unmapped secondary folders. The primary folder must map.
- Allocator retention: `report._memory_metadata` writes `snapshot_kept_mb` (`MemoryTracker.snap_rss_max`). `profile/metrics.allocatorRetention` subtracts what Python holds at exit, twice the bookkeeping and that snapshot memory from the RSS growth, and with 50 MB or more (and Python freed 50 MB or more of its peak, and holds at most half of the remainder) `allocatorRetentionAdvice` text goes to the report's **Kept by the allocator** card (`overview.allocatorRetention`) and to `summary.json` `next_steps`. A profile without `snapshot_kept_mb` gets no advice.
- `runner.run` installs a SIGTERM handler (`_on_sigterm`, raising `Terminated`) before the target runs, so `docker stop` ends the run like Ctrl+C and writes the profile (exit 143); `finish` ignores further SIGTERM while it writes. A handler that the target installs replaces it. With `-m MODULE` (`cli.split_module` gives every argument after the module to the module), `runner.module_spec` finds the module or a package's `__main__` as runpy does, the current folder goes first on `sys.path` and is the default root, and the module's code runs in the runner's own `__main__` module with `__spec__`, `__package__` and `__loader__` set. The guard passes `-m` through to its child unchanged and reports the module name until the child has resolved it.
- `runner.run` calls `common.check_output_folder` before anything runs: an output folder named `.pmg` that is a link or a file stops the profiler with exit code 2, also from a terminal. `pmg_diagnostics._create_fresh` (the events trace) and `AllocationRecorder.start` (the Memray capture) remove a link at their file name before they create the file; `AllocationRecorder` resolves only the folder, never the file name.
- `Sampler._run` wraps the sampling loop: an unexpected sampler exception is recorded as `sampler_error` and ends sampling instead of killing the thread silently; finalization still writes the profile.
- Container task staging and path arguments are described under [Container execution](#container-execution).

**Launch tests**

- [profile_contract_test.py](../tests/profiler/profile_contract_test.py#L50) replays measurements after the source files disappear and collector state changes. It checks caller-only hashes, stack indexes and the CPU clock flag.
- [CaptureLifecycle](../tests/profiler/profiler_regression_test.py#L38) tests startup, shutdown, reporting order and cleanup on errors. [stop_and_module_test.py](../tests/profiler/stop_and_module_test.py#L172) checks the two launcher frames, the exit code and which optional helpers load.
- [memory_guard_test.py](../tests/guard/memory_guard_test.py#L30) simulates Linux address-space limits at and above the cutoff without changing the test process limit.
- [test_run_options.js](../tests/client/test_run_options.js#L28) exercises local and container plans directly in Node. It checks root order, mapping, working directories and literal script arguments.
- [test_pmg_writes.js](../tests/client/test_pmg_writes.js#L105) captures the default local task and a [container task with Memray](../tests/client/test_pmg_writes.js#L123), scoped tracing, guard settings and diagnostics. It stages the helper in a temporary project and checks that a missing mapping prevents launch.

**Tests:** [profiler_test.py](../tests/profiler/profiler_test.py) and [profiler_regression_test.py](../tests/profiler/profiler_regression_test.py) cover measurements, retention, monitoring and output; [stop_and_module_test.py](../tests/profiler/stop_and_module_test.py) profiles an HTTP server under load and stops it with Ctrl+C or SIGTERM, with and without the guard, requiring line data each time (POSIX only), runs a module and a package with `-m`, and profiles a framework in a second folder with two roots; [service_test.py](../tests/profiler/service_test.py) runs a threaded HTTP server with only the environment variables set and requires one profile per request, the calling thread only, a raised call profiled, a concurrent call counted, async functions and static methods, and a hidden `sitecustomize` still run; [service_environments_test.py](../tests/profiler/service_environments_test.py) uses standard-library stand-ins for uvicorn (sync work inside `async def`, an async entry, thread-pool work), a reloader child process, a function host that replaces or extends `PYTHONPATH` (and the `site-packages` remedy, in a `venv` made with `--without-pip`), and the client's `parseProfile` and `remapProfileKeys` on a profile written under another folder; [test_interpreter_roots.js](../tests/client/test_interpreter_roots.js) covers the environment search, `rootArgs` and the allocator-retention thresholds; [test_model.js](../tests/client/test_model.js) checks consumed line-event data; [test_report.js](../tests/client/test_report.js) checks diagnosis from precise evidence. `test_script_stopping_tracemalloc_keeps_profile` and `test_sampler_failure_is_reported` cover lost tracing and sampler failure; `test_timeline_memory_is_bounded_and_evenly_spaced` and `test_rss_peak_survives_timeline_thinning` cover the timeline bound; `test_monitoring_disables_library_lines_and_counts_user_lines` covers the line-event callback; `test_single_walk_attributes_line_and_stack` covers the single stack walk; `test_memory_stacks_attribute_bytes_to_call_paths` and `test_memory_frame_names_match_code_objects` cover memory stacks and frame naming (run on Python 3.9 and 3.13), `test_peak_capture_snapshots_on_doubling_and_plateau` and `test_peak_capture_respects_its_budget` cover peak capture, `test_largest_objects_at_exit_by_holder` and `test_container_sizes_are_extrapolated_past_the_sample` cover largest objects, `test_snapshot_pause_is_not_charged_to_user_lines` checks with a scripted clock that a 0.5 s snapshot adds nothing to line time, `test_tracemalloc_bookkeeping_is_not_counted_as_native_memory` (scripted) and `test_native_estimate_excludes_tracemalloc_bookkeeping_in_a_real_run` cover process bookkeeping and the absence of fabricated allocation-by-stack attribution, `test_timeline_points_carry_the_main_thread_stack` covers timeline stacks, `test_trace_function_traces_only_that_function` (Python 3.12+) covers repeated calls, an exception exit, recursion and a name never called, `test_trace_function_reports_no_native_estimate_and_counts_open_calls` covers the missing native estimate and a call still open at exit, `test_trace_function_needs_precise_mode` the CLI check, `test_routine_snapshots_stay_within_budget_by_measured_cost` the routine cap against measured cost, and `test_gil_holding_call_growth_stays_at_process_level` verifies that sampled growth and transient bytes stay at process scope; [test_model.js](../tests/client/test_model.js) checks the new fields' validation and notes.

**Acceptance evidence:** [runtime_acceptance_test.py](../tests/profiler/runtime_acceptance_test.py) first executes independent witnesses for finalizer observer effects, sustained growth versus plateaus, wrong-thread attribution, lost traces, nested owners, GC pressure and real legacy uncollectable cycles. [diagnostics_test.py](../tests/profiler/diagnostics_test.py) supplies positive/fixed workload and concurrency cases. [Acceptance validation](contributing/acceptance.md) describes the saved-artifact runner and [measure_overhead.py](../tests/acceptance/measure_overhead.py) measures fixed-budget baseline overhead. Unsupported and skipped cases are incomplete. `npm run test:acceptance` builds and compares Rust before passing `--reuse-rust-build` to the runner, which checks source freshness. Editor, summary and container tests assert the exact rooted owner path `global svc.history`.

[Back to navigation](#start-here)

#### Memory guard process boundary

The default profiling CLI uses [pmg_profiler/guard.py](../src/python/pmg_profiler/guard.py):
`system_memory` and `choose_budget` select a budget from current availability;
`supervise` launches a separate child and waits 100 ms between observation rounds.
`terminate_family` stops it on measured budget/reserve pressure or unavailable
observations. On Ctrl+C or SIGTERM, `stop_gently` sends SIGINT to the child's
process group (POSIX; on Windows the console delivers Ctrl+C itself) and keeps
calling `observe` for up to `INTERRUPT_GRACE_S` (60 s), so the child's `runner.run`
writes its complete profile with line data; `supervise` then uses that profile
with `stop_reason: "interrupted"`. A second interrupt, pressure or the timeout
falls back to `terminate_family`. On Linux, [`apply_child_limit`](../src/python/pmg_profiler/guard.py#L362)
uses the smaller of the budget and any finite hard limit. It applies and acknowledges
`RLIMIT_AS` before target execution if mapped address space is at most half that limit.
POSIX group RSS includes descendants. Windows covers only the root process.
This guard includes in-process profiler costs and cannot attribute RSS to a
Python line or guarantee a hard family RSS ceiling. Full limits and policy live
in the [memory guard guide](advanced/memory-guard.md).

```mermaid
flowchart TD
  subgraph Supervisor["Supervisor process"]
    Guard["guard.supervise"]
  end
  OS["OS memory observations"]
  subgraph Target["Instrumented process / POSIX group"]
    Child["runner.run → exec target"]
  end
  Raw["Raw child profile / captures"]
  Final["profile.json / .guard.json"]
  OS -->|system_memory / process_memory| Guard
  Guard -->|Popen / guard budget| Child
  Guard -->|terminate_family on pressure| Child
  Guard -->|SIGINT on Ctrl+C / SIGTERM, then wait| Child
  Child -->|finish writes profile and captures| Raw
  Raw -->|bounded report decode| Guard
  Guard -->|write_json final or incomplete report| Final
```

[`runProfiler`](../src/typescript/profiling/runner.ts#L68) reads guard settings.
[`buildProfileLaunch`](../src/typescript/profiling/launch.ts#L49) passes them to Python. `validMemoryGuard` validates observations. `runNotes` shows stopped
execution. `compareProfiles` marks incomplete guarded deltas as context.
`buildSummary` preserves guard evidence; `remapProfileKeys` maps raw-artifact
paths. [memory_guard_test.py](../tests/guard/memory_guard_test.py) checks
independent growth/fixed witnesses, GIL starvation and descendant pressure
(corrected-run ceilings `FIXED_PEAK`/`FIXED_FAMILY_PEAK` are higher on free-threaded builds, for mimalloc's cache);
[test_memory_guard.js](../tests/guard/test_memory_guard.js) checks consumer
contracts. Both run through `npm run test:guard`; acceptance includes the Python
fixtures and keeps unsupported cases incomplete.

### Profile loading and freshness

A profile must pass schema validation before it replaces the loaded profile. Its measurements can inform current source only when the mapped path and source hash match.

**Trigger:** startup discovery; `.pmg/profile.json` create/change; saved-report selection; JSON editor graph action; Python source edit. **Result:** an indexed profile, a warning on invalid data, or a freshness decision for each source file.

**Load, validate and check freshness — extension host**

```mermaid
%%{init: {"fontFamily":"Arial, sans-serif","themeVariables":{"fontSize":"18px","fontFamily":"Arial, sans-serif"},"flowchart":{"curve":"linear","nodeSpacing":32,"rankSpacing":40,"diagramPadding":8,"padding":18,"subGraphTitleMargin":{"top":10,"bottom":24},"htmlLabels":false},"layout":"dagre","htmlLabels":false,"themeCSS":".node rect, .cluster rect { rx: 10px; ry: 10px; } .label, .nodeLabel, .edgeLabel, .cluster-label { letter-spacing: normal; word-spacing: normal; } .edgeLabel rect { stroke: currentColor !important; stroke-width: 1px !important; stroke-dasharray: none; opacity: 1 !important; fill-opacity: 1; rx: 4px; ry: 4px; }"}}%%
flowchart TD
    Load("Read profile JSON") -->|parseProfile| Valid{"Schema 2/3<br/>valid?"}
    Valid -->|no: warn| Old("Previous profile kept")
    Valid -->|yes| Index("Map paths;<br/>create index")
    Index -->|update report| Report("Historical<br/>measurements")
    Index -->|hash current text| Check{"Source hash<br/>matches?"}
    Check -->|fresh: enable| Editor("Editor evidence")
    Check -->|stale / absent: hide| Stale("Raw diagnostics;<br/>re-run cue")
    classDef decision stroke-width:2px,stroke-dasharray:4 3;
    class Valid,Check decision;
```

**Implementation**

| Responsibility | Files and symbols |
|---|---|
| Discover/watch profiles and refresh on Python edits | [profiling/controller.ts](../src/typescript/profiling/controller.ts#L45): constructor, `PROFILE_GLOB` |
| Select a saved JSON file or receive an editor URI | [profiling/controller.ts](../src/typescript/profiling/controller.ts#L111): `openSavedReport`, `visualizeReport`; [package.json](../package.json): `visualizeReport` command and editor/title menu |
| Profile structure | [pmg-profile.schema.json](pmg-profile.schema.json) describes versions 2 and 3. [contracts.ts](../src/typescript/contracts.ts) supplies the accepted versions and choices. At runtime [parseProfile](../src/typescript/profile/parse.ts#L7) checks incoming JSON, including timeline order, stack references and diagnostic event relationships. [Contract tests](../tests/client/test_contracts.js#L121) show where the schema and runtime checks differ. |
| Read, validate, replace index and update consumers | [profiling/controller.ts](../src/typescript/profiling/controller.ts#L127): `load`; [profile/parse.ts](../src/typescript/profile/parse.ts#L7): `parseProfile`; [profile/index.ts](../src/typescript/profile/index.ts#L18): `ProfileIndex` |
| Normalize paths and compare current text with recorded hashes | [profile/index.ts](../src/typescript/profile/index.ts#L7): `normPath`, `textHash`, `ProfileIndex.state` |
| Rewrite container paths before indexing | [container/paths.ts](../src/typescript/container/paths.ts#L72): `remapProfileKeys`, `toLocal` |
| Clear loaded evidence and report state | [profiling/controller.ts](../src/typescript/profiling/controller.ts#L184): `clear` |

**Important branches and limits**

- Startup loads the first discovered profile. The watcher reads disk; saved-report selection and the JSON graph action use `load` with reveal, which reads an open document's current text, including unsaved edits.
- The graph action is contributed for any local JSON file. It passes its URI to `visualizeReport`; validation decides whether it is a supported profile.
- When a selected file cannot be read or `parseProfile` rejects its contents, the extension warns and keeps the previous profile. The parser checks many numeric measurements but passes through some metadata, including `run.service` and `frames`. The [schema](pmg-profile.schema.json) checks their structure during development. A [malformed `frames` value](../tests/client/test_contracts.js#L133) in a precise profile can pass through to [`run.traceback_frames`](../src/typescript/summary/summary.ts#L242) and fail summary validation.
- `ProfileIndex.state` returns `fresh`, `stale` or `absent`. Freshness requires a matching normalized file path and SHA-1 of decoded source text with CRLF normalized to LF. The producer records hashes only for verified unchanged source; the consumer hashes current editor text. See the [source identity contract](#shared-contracts-and-coordinated-changes).
- Editing a profiled file does work only when its freshness changes (`onEdit`): the first edit after profiling makes it stale, and an undo back to the profiled text makes it fresh again. That transition re-adjusts that file's diagnostics, refreshes the report once and re-renders decorations. Stale files lose current editor evidence and regain unadjusted static diagnostics; historical measurements can still appear in the report. Typing in an unprofiled or already-stale file, or with no profile loaded, does no profile work.
- `docState` hashes an open document at most once per `TextDocument.version`; the decorations, middleware and report freshness checks share that hash. Closing a document, or a server publishing an empty list for it, drops its stored findings and cached hash.
- `pythonMemoryGuardian.clearProfile`, or deletion of the loaded profile file (`profileDeleted`), clears the index, runtime diagnostics and report, restores raw static findings and removes decorations/status. Deleting another `.pmg/profile.json` (another folder of a multi-root workspace) leaves the loaded profile in place. The [summary writer](#run-summary) handles deletion of the tracked run independently.

**Tests:** [test_model.js](../tests/client/test_model.js), [test_report.js](../tests/client/test_report.js), [test_report_entry.js](../tests/client/test_report_entry.js) and [profiler_regression_test.py](../tests/profiler/profiler_regression_test.py) cover validation, report entry, hashing and freshness; [test_editor_events.js](../tests/client/test_editor_events.js) counts per-keystroke diagnostics publishes, report refreshes and hashes across unprofiled, fresh, stale and closed files.

[Back to navigation](#start-here)

### Editor annotations and warnings

A fresh profile supplies line/function labels, suspected runtime leak warnings and prioritization of static findings. The extension stores raw static diagnostics so it can restore them when the profile becomes stale or is cleared.

**Trigger:** valid profile load, editor visibility/source change, static diagnostic publication or overlay toggle. **Result:** end-of-line annotations, runtime Problems entries, adjusted static severity and profile status.

**Runtime evidence in the editor — extension host**

```mermaid
%%{init: {"fontFamily":"Arial, sans-serif","themeVariables":{"fontSize":"18px","fontFamily":"Arial, sans-serif"},"flowchart":{"curve":"linear","nodeSpacing":32,"rankSpacing":40,"diagramPadding":8,"padding":18,"subGraphTitleMargin":{"top":10,"bottom":24},"htmlLabels":false},"layout":"dagre","htmlLabels":false,"themeCSS":".node rect, .cluster rect { rx: 10px; ry: 10px; } .label, .nodeLabel, .edgeLabel, .cluster-label { letter-spacing: normal; word-spacing: normal; } .edgeLabel rect { stroke: currentColor !important; stroke-width: 1px !important; stroke-dasharray: none; opacity: 1 !important; fill-opacity: 1; rx: 4px; ry: 4px; }"}}%%
flowchart TD
    Raw("Raw LSP<br/>findings") -->|store| Adjust("Adjust<br/>severity")
    Fresh("Fresh profile") -->|heat + evidence| Adjust
    Fresh -->|measurements| Render("Render visible<br/>editors")
    Adjust -->|hot up,<br/>cold down| UI("Static<br/>Problems")
    Render -->|overlay on:<br/>draw| Labels("Line + function<br/>labels")
    Render -->|isGrowingRetention<br/>publish warning| Warnings("Runtime<br/>warnings")
```

**Implementation**

| Responsibility | Files and symbols |
|---|---|
| Store raw findings, check freshness and adjust severity | [profiling/diagnostics.ts](../src/typescript/profiling/diagnostics.ts#L31): `StaticDiagnostics.adjust`, `refresh` (all files, or only the edited one); [profiling/controller.ts](../src/typescript/profiling/controller.ts#L205): `onEdit`, `docState`, `forget` |
| Classify heat and format diagnostic evidence | [profile/metrics.ts](../src/typescript/profile/metrics.ts#L83): `heat`, `memoryMb`, `adjustSeverity`; [profile/labels.ts](../src/typescript/profile/labels.ts#L39): `evidence`; [profile/index.ts](../src/typescript/profile/index.ts#L54): `ProfileIndex.insideSampledFunction` |
| Render decorations, runtime diagnostics and status | [profiling/annotations.ts](../src/typescript/profiling/annotations.ts#L31): `Annotations.render`; [profiling/controller.ts](../src/typescript/profiling/controller.ts#L105): `thresholds` |
| Format line/function totals and leak advice | [profile/labels.ts](../src/typescript/profile/labels.ts#L9): `lineLabel`, `funcLabel`, `leakMessage`, `unattributedNote` |
| Register overlay and clear controls | [profiling/controller.ts](../src/typescript/profiling/controller.ts#L45): constructor; `pythonMemoryGuardian.toggleProfileOverlay` and `pythonMemoryGuardian.clearProfile` |

**Important branches and limits**

| Evidence state | Editor behavior |
|---|---|
| Fresh, hot line | Static severity rises one level; measured evidence is prefixed |
| Fresh, cold line | Non-error findings become hints |
| Sampled-function gap or line-event-only evidence | Heat stays unknown; severity stays unchanged |
| Stale/absent profile evidence | Raw static diagnostics; no current runtime annotations/warnings |

- For lines with samples or a positive precise `peak_mb`, [`heat`](../src/typescript/profile/metrics.ts#L83) checks `profile.hotShare` and `profile.hotMB`. It can also mark a line hot when `leak_runs` is present, tracing was intact and unscoped, the exit flag is not false and any saved trend passes `retentionGrowing`. [Runtime warnings](../src/typescript/profiling/annotations.ts#L55) use [`isGrowingRetention`](../src/typescript/profile/metrics.ts#L70), which requires exit evidence.
- In precise mode, [`lineLabel` and `funcLabel`](../src/typescript/profile/labels.ts#L9) show memory held at the peak snapshot from 1 MB upward. Time labels can include a time split. Sampled allocation changes and transient peaks stay at process level.
- Overlay toggling skips decorations only. Runtime leak warnings still publish, and the static adjustment path is unchanged.
- `render` publishes runtime leak warnings per **visible** editor whose source is fresh. A profiled file that is not open in a visible editor has no runtime warnings in Problems until it becomes visible; static severity adjustment does not depend on visibility.
- `memory-guardian: ignore` suppresses a static finding, not runtime leak warnings.
- A finding whose `data.level_source` is `policy` keeps its severity on hot and cold lines; the evidence text is still prefixed. `StaticDiagnostics` stores the diagnostics as the language client delivered them, with `data`, so a later refresh applies the same rule ([test_policy.js](../tests/client/test_policy.js)).
- Status shows run duration, memory mode/peak or a stale re-run cue. Its click opens the report; the tooltip explains substantial unattributed precise memory and traceback-depth tuning, plus `runNotes` for lost tracing, a sampler error, allocator capture or cooperative-observer overhead. The report summary repeats those notes, and the Overview stops the traced-memory line at `memory_tracing_lost_s`. `compareProfiles` warns when allocator detail, capture availability or cooperative diagnostics differ; `test_compare.js` checks these instrumentation differences.

**Tests:** [test_model.js](../tests/client/test_model.js) and [test_report.js](../tests/client/test_report.js) cover model and consumed evidence behavior. These checks do not constitute an automated VS Code editor integration run.

[Back to navigation](#start-here)

### Reports and source navigation

The webview presents an Overview, precise-memory diagnosis and a time-weighted Stack Explorer. It can display historical measurements when source is stale, but source navigation requires verified current text.

**Trigger:** `pythonMemoryGuardian.showReport`, `pythonMemoryGuardian.openSavedReport`, `pythonMemoryGuardian.visualizeReport`, status click, or automatic opening after a profiling task's next valid load; `pythonMemoryGuardian.saveBaseline` for baselines. **Result:** interactive charts, evidence cards, stack filters, run comparisons and verified source navigation.

**Render and filter**

```mermaid
%%{init: {"fontFamily":"Arial, sans-serif","themeVariables":{"fontSize":"18px","fontFamily":"Arial, sans-serif"},"flowchart":{"curve":"linear","nodeSpacing":32,"rankSpacing":40,"diagramPadding":8,"padding":18,"subGraphTitleMargin":{"top":10,"bottom":24},"htmlLabels":false},"layout":"dagre","htmlLabels":false,"themeCSS":".node rect, .cluster rect { rx: 10px; ry: 10px; } .label, .nodeLabel, .edgeLabel, .cluster-label { letter-spacing: normal; word-spacing: normal; } .edgeLabel rect { stroke: currentColor !important; stroke-width: 1px !important; stroke-dasharray: none; opacity: 1 !important; fill-opacity: 1; rx: 4px; ry: 4px; }"}}%%
flowchart TD
subgraph EXT[" "]
      Profile("Extension host<br/>Indexed profile")
      State("Report controls")
      Models("Build report<br/>or neighbors")
      Bridge("GuardianReport")
    end
    subgraph WEB[" "]
      Panel("Webview<br/>Charts / cards / stacks")
    end
    Profile -->|load index| Bridge
    Bridge -->|profile or control message| State
    State -->|validated state| Bridge
    Bridge -->|profile, state and context| Models
    Models -->|return view data| Bridge
    Bridge -->|post report, neighbors or clear| Panel
    Panel -->|filters, focus, window or neighbors| Bridge
```

**Save a baseline and compare**

```mermaid
%%{init: {"fontFamily":"Arial, sans-serif","themeVariables":{"fontSize":"18px","fontFamily":"Arial, sans-serif"},"flowchart":{"curve":"linear","nodeSpacing":32,"rankSpacing":40,"diagramPadding":8,"padding":18,"subGraphTitleMargin":{"top":10,"bottom":24},"htmlLabels":false},"layout":"dagre","htmlLabels":false,"themeCSS":".node rect, .cluster rect { rx: 10px; ry: 10px; } .label, .nodeLabel, .edgeLabel, .cluster-label { letter-spacing: normal; word-spacing: normal; } .edgeLabel rect { stroke: currentColor !important; stroke-width: 1px !important; stroke-dasharray: none; opacity: 1 !important; fill-opacity: 1; rx: 4px; ry: 4px; }"}}%%
flowchart TD
subgraph WEB[" "]
      Tab("Webview<br/>Compare tab")
    end
    subgraph EXT[" "]
      Save("Extension host<br/>Save as baseline")
      Report("GuardianReport")
      Cache("ReportComparisons")
      Model("compareProfiles")
    end
    Tab -->|saveBaseline| Save
    Save -->|loaded JSON + git commit| File("Baseline JSON<br/>.pmg/baselines")
    File -->|read and parse on change| Cache
    Tab -->|compare / compareFile| Report
    Report -->|selection and current index| Cache
    Cache -->|compare on cache miss| Model
    Model -->|ranked deltas| Cache
    Cache -->|bounded result or error| Report
    Report -->|comparison or error| Tab
```

**Navigate to source**

```mermaid
%%{init: {"fontFamily":"Arial, sans-serif","themeVariables":{"fontSize":"18px","fontFamily":"Arial, sans-serif"},"flowchart":{"curve":"linear","nodeSpacing":32,"rankSpacing":40,"diagramPadding":8,"padding":18,"subGraphTitleMargin":{"top":10,"bottom":24},"htmlLabels":false},"layout":"dagre","htmlLabels":false,"themeCSS":".node rect, .cluster rect { rx: 10px; ry: 10px; } .label, .nodeLabel, .edgeLabel, .cluster-label { letter-spacing: normal; word-spacing: normal; } .edgeLabel rect { stroke: currentColor !important; stroke-width: 1px !important; stroke-dasharray: none; opacity: 1 !important; fill-opacity: 1; rx: 4px; ry: 4px; }"}}%%
flowchart TD
subgraph WEB[" "]
      Request("Webview<br/>Source request")
    end
    subgraph EXT[" "]
      Check("Extension host<br/>Check location<br/>and freshness")
      Source("Source editor")
      Warning("Navigation warning")
    end
    Request -->|open file / line| Check
    Check -->|listed + fresh: open| Source
    Check -->|invalid / stale: warn| Warning
```

**Pending report flag — extension host**

```mermaid
%%{init: {"fontFamily":"Arial, sans-serif","themeVariables":{"fontSize":"18px","fontFamily":"Arial, sans-serif"},"flowchart":{"curve":"linear","nodeSpacing":32,"rankSpacing":40,"diagramPadding":8,"padding":18,"subGraphTitleMargin":{"top":10,"bottom":24},"htmlLabels":false},"layout":"dagre","htmlLabels":false,"themeCSS":".node rect, .cluster rect { rx: 10px; ry: 10px; } .label, .nodeLabel, .edgeLabel, .cluster-label { letter-spacing: normal; word-spacing: normal; } .edgeLabel rect { stroke: currentColor !important; stroke-width: 1px !important; stroke-dasharray: none; opacity: 1 !important; fill-opacity: 1; rx: 4px; ry: 4px; }"}}%%
flowchart TD
    Run("runProfiler") -->|set before task| Flag("showNextReport set")
    Flag -->|next valid load| Open("Clear flag;<br/>open report")
    Flag -->|task fails / JSON invalid| Wait("Flag stays set")
    Wait -->|later valid load| Open
```

**Implementation**

| Responsibility | Files and symbols |
|---|---|
| Register report commands and update after valid loads | [profiling/controller.ts](../src/typescript/profiling/controller.ts#L45): constructor, `openSavedReport`, `visualizeReport`, `load`, `showNextReport` |
| Create and reveal the panel, collect source freshness and post messages | [`GuardianReport.show`](../src/typescript/report/view.ts#L52) and [`refresh`](../src/typescript/report/view.ts#L121) |
| Reset and validate report controls | [`stateForProfile`](../src/typescript/report/model/state.ts#L17) and [`updateReportState`](../src/typescript/report/model/state.ts#L36) use the [frame views](../src/typescript/report/model/callTree.ts#L10) and [metrics](../src/typescript/report/model/callTree.ts#L50) that define the TypeScript types. |
| Format data for the webview | [`buildReportPayload`](../src/typescript/report/model/payload.ts#L40) combines the profile, controls, freshness and comparison. [`buildNeighborsPayload`](../src/typescript/report/model/payload.ts#L66) answers a request for one function. |
| Project bounded timeline and top sampled lines | [report/model/overview.ts](../src/typescript/report/model/overview.ts#L22): `overview` |
| Classify whole-run and windowed retention, rank released lines by peak and calculate the displayed percentage | [report/model/diagnosis.ts](../src/typescript/report/model/diagnosis.ts#L17): `diagnose`, `diagnoseWindow`, `recommendations`, `shareOfPeak`, `LARGE_PEAK_SHARE` |
| Aggregate sampled stacks by time metric and thread; label frame origins | [report/model/callTree.ts](../src/typescript/report/model/callTree.ts#L93): `callTree` (views `all`/`grouped`/`mine`, `inverted`; node limit keeps the stack prefix and counts the rest as `omitted`), `frameOrigin` |
| Split the run into phases and select stacks by metric and focus | [`phases`](../src/typescript/report/model/phases.ts#L24), [`hasMetric` and `stackSource`](../src/typescript/report/model/callTree.ts#L55) |
| Rank functions across call paths; callers and callees of one function | [report/model/callTree.ts](../src/typescript/report/model/callTree.ts#L229): `topFunctions`, `neighbors`, `functionKey` |
| Render charts, cards, filters and source controls | [report/webview.ts](../src/typescript/report/webview.ts): `reportHtml`, `memoryChart`, `overview` |
| Save the loaded profile as a baseline | [profiling/baselines.ts](../src/typescript/profiling/baselines.ts#L20): `saveBaseline`, `baselineDir`; [profiling/controller.ts](../src/typescript/profiling/controller.ts#L155): `parse`; [compare/compare.ts](../src/typescript/compare/compare.ts#L405): `baselineFileName` |
| List and compare baselines | [`ReportComparisons.list`](../src/typescript/report/comparison.ts#L25) reads the directory. [`compare`](../src/typescript/report/comparison.ts#L38) uses the [controller’s parser](../src/typescript/profiling/controller.ts#L64), calls `compareProfiles` and caches the result of [`boundedComparison`](../src/typescript/report/model/payload.ts#L23). |
| Match runs, compute deltas, variation, context and warnings | [compare/compare.ts](../src/typescript/compare/compare.ts#L209): `compareProfiles`, `timeNoise`, `memoryNoise`, `enclosingName`, `baselineMeta` |
| Render the Compare tab | [report/webview.ts](../src/typescript/report/webview.ts): `compareView`, `deltaTable` |
| Validate the location and current source | [`recordedLocation`](../src/typescript/report/model/state.ts#L71) checks the line or user time-stack frame. [`GuardianReport`](../src/typescript/report/view.ts#L91) checks freshness before opening the document and checks its text again before navigation. |

**Important branches and limits**

- Overview shows run metrics, bounded RSS/traced-memory timeline and top sampled-line bars. Time-only mode hides the memory chart. `timeline` and `rss_kind` come from the profiler through schema validation.
- Only precise profiles produce memory cards (`growing`, `retained`, `released`) and recommendations. Editor leak text and report recommendations are separate consumers of the same evidence.
- Stack Explorer aggregates Python call stacks, including library frames, by elapsed/Python/native/system/unsplit time and thread. Missing stacks leave it empty. Sampled time across threads may exceed run duration; widths are aggregated time, not chronological order or allocation weights. `callTree` sends only the stack frames its nodes reference, renumbered in node order, and the webview skips drawing the explorer while its tab is hidden. `frameOrigin` classifies each sent frame from its path alone (so older reports work too) as your code, an installed package (`site-packages`/`dist-packages`), the standard library, or Python internals (frozen import machinery, `<string>`, generated code), with a plain label such as `Python import system` or `pandas (installed package)`. The webview colors boxes by that kind (one hue per package) with a legend, shows durations in ms below one second, and its details line gives origin, total, share of sampled time and whether the time was spent in the function or its callees; the raw `file:line` stays in the tooltip, and search also matches origin labels. A **Frames** control picks the `callTree` view: `grouped` (the report's default) merges each run of consecutive non-user frames with the same origin into one box such as `Python import system · 8 frames`, showing a run that holds one distinct function as that function; `all` keeps every frame (the function's default); `mine` keeps only user frames, so library and internal time becomes self time of the nearest calling user frame. Total and self time are the same in every view. `updateReportState` accepts a `filter` only if the metric is available, the view is valid, the thread is a string and the direction flag is boolean.
- Stack Explorer stays legible at scale: the webview draws boxes in pixels and merges children narrower than 40 px into one striped `+N smaller calls` box per caller (its details list them, each zoomable); a box shows text only when at least 56 px wide; it draws 12 levels below the zoom point, marking deeper boxes with ▸; a breadcrumb shows the zoom path; **Hottest path** follows the biggest callee while it carries at least 5% of the starting time and the caller does not spend more in itself, then highlights the chain. At the 25,000-node limit `callTree` keeps the part of a stack already in the tree and counts the rest as `omitted` on the deepest node shown, drawn as a striped "beyond display limit" box, so upper levels keep their full time.
- With [memory stacks](../src/typescript/report/model/callTree.ts#L55), `mem_peak` selects the peak snapshot and `mem_exit` the last observed one. The [webview](../src/typescript/report/webview.ts#L136) labels the latter **Memory held at exit** only with exit evidence. `callTree`, `topFunctions` and `neighbors` read the memory-stack table instead of time samples (one internal stack source), values show in bytes, frames without a recoverable name show as `line N`, and the thread filter is disabled because memory stacks are not per thread. The notice states the traceback depth and truncation, the snapshot's time and total, and warns when the traced peak exceeds the snapshot total by 50%.
- **Direction** sets `callTree`'s `inverted` option. Bottom-up first maps every frame to one representative per function (`functionKey`), so a function reached from several lines is one box pointing at its first line, then reverses each display path: the top level is where time was spent or memory allocated (it equals each function's self value in Top functions, for time and memory measures) and the boxes below are callers. Frames views apply before the reversal. The details line says how much of the top function's value was reached through each caller chain.
- **Time windows:** in precise mode, dragging across the Overview memory chart posts `window` (`{from, to}` in elapsed seconds, or `{clear: true}`); `updateReportState` validates the interval and `buildReportPayload` recomputes `diagnose(profile, window)`. [`diagnoseWindow`](../src/typescript/report/model/diagnosis.ts#L75) computes the high point, last value, rises and releases from each line’s points inside the window. It applies `retentionGrowing` without requiring `leak_runs` or exit evidence. It cites holders only when the window reaches the last point for that line. Lines without points in the window get no card. The Memory tab shows the window with a **Show whole run** button. Retention points are per line (at most 60 per line); memory stacks are not windowed.
- **Process RSS residual (precise mode):** `native_untraced_mb` is a run-level, uncertain RSS residual, not a native allocation measurement. `processResidualMb` ([metrics.ts](../src/typescript/profile/metrics.ts)) passes it on only when it is positive, in whole-run precise profiles with tracing intact: to the Overview card **Process RSS residual** ("unavailable" for null), to the summary's `native_estimate_mb`, and to the compare row **Process RSS residual (uncertain)**, which appears only when both profiles have a value. No line or function carries a native estimate: `nativeMb` is a legacy helper that returns 0, and `functionNative` returns null. The value inherits RSS's limits: charged where memory is first written, rarely falling.
- The Memory diagnosis tab starts with the `unattributedNote` (from `labels.ts`, the status-bar note, sent as `unattributed` in the report message) when 1 MB or more of the peak reached no user frame, labels released lines "Peak, then released", and lists `largest_objects` (holder, type, size, items) in both memory modes and [warns that the estimates can overlap](../src/typescript/report/webview.ts#L126).
- **Top functions** (`topFunctions`) ranks up to 200 functions, identified by file, first line and name, summed across call paths: self time (innermost frame), total time (counted once per stack, so recursion is not doubled), distinct calling functions, and memory from [`functionMemory`](../src/typescript/report/model/callTree.ts#L217). It returns the matching user function's `peak_mb` in precise mode and null otherwise. It follows the measure, thread and `mine` view. Selecting a row highlights the function in the chart and posts `neighbors`; the controller answers with `neighbors` (callers and callees merged across call paths, each counted once per stack). A user function's **Where** label names its first line (`frameOrigin` of the frame with `line` set to `first_line`), and when `freshness` marks the file unchanged it is a `button.path` that posts `open` with that first line and stops the row's click; library, internal and changed-file rows show text, the last with a tooltip to profile again. Source opening also accepts a profiled user frame's first line.
- **Baselines:** `saveBaseline` asks for a name (letters, digits, `.`, `-`, `_`; confirms before replacing), reads `git rev-parse HEAD` and `git status --porcelain --untracked-files=no` in the workspace folder (either may be null), adds a `baseline` block (`name`, `saved_at`, `git_commit`, `git_dirty`) to the loaded profile's JSON as written (container paths unmapped) and writes `<workspace folder>/.pmg/baselines/<name>.json` atomically. A baseline is still a valid profile, so it can also be opened as a report. The profile watcher (`**/.pmg/profile.json`) ignores the folder.
- **Compare tab** — The report lists `.pmg/baselines/*.json` newest first. A listed name selects that file. An unmatched name clears the selection. `compareFile` opens a file picker. The selected file persists across profile loads. The cache retains one parsed baseline by file path and modification time, and one comparison for that baseline and the current profile index. A read or validation failure produces `compareError` and a null comparison. The webview gets at most 300 function rows, 300 line rows and 100 sites, with the original counts. [`comparisonFor`](../src/typescript/report/view.ts#L40) exposes the same bounded result to the summary only for the matching index.
- **Matching:** files are keyed relative to each profile's script folder (so another checkout matches); functions by file and qualified name, with generator expressions, lambdas and comprehensions merged into their enclosing function (`enclosingName`), because samples and allocations move between them from run to run (measured: 1.2 vs 25.4 MB on one of a pair of identical runs, the same 27.1 MB in total). A line belongs to the function its `func_line` names, or its source `scope` when never sampled. Lines match by number when both runs recorded the same file hash; otherwise by function plus assignments and calls when that signature is unique in the function in both runs, else by offset from the function's first line (from `functions`, time stacks or memory stacks). Module-level lines in a changed file stay unmatched and are counted. Memory-stack sites are the innermost user frame of each stack; a site missing from a table held 0 bytes there.
- **Variation and verdicts:** each value gets `better`, `worse`, `same` (within variation), `new`, `gone` or `context`. Thresholds come from three identical runs each of `generators.py` in fast and precise mode: time uses the counting error of each value's samples, 2·√(t₁²/n₁ + t₂²/n₂), at least 10% (precise mode slows the sampler, so one line had 0.54 s from 6 samples and 0.61 s from 2); traced memory 1 MB or 15% (held at the peak snapshot moved 47.3–52.0 MB); RSS growth and the native estimate 10 MB or 20% (8.8 MB swings on small functions); run duration 10%. A line's change counts only when its function's total changed in the same measure (`shifted` otherwise; 24 MB moved between two lines of identical runs). On those runs no function, line, site or run value was marked better or worse; the thresholds were set on the same runs. A row is `significant` when a measure got better or worse, a leak appeared or went, or a new or removed row has a value beyond its variation.
- **Different tracing scopes:** when both runs are precise but only one, or each a different function, was traced with `--trace-function`, a warning says so and every better/worse verdict becomes `context`: code traced in one run and not the other has memory in one only, and untraced code runs faster.
- **Context:** when the largest peak site differs between runs, held-at-peak changes become `context` with a note: the peak moved, so functions there rise without changing (measured: 0 → 27 MB on an unchanged function after the code that peaked was fixed). When peak RSS fell beyond variation, RSS and native increases become `context` (and decreases when it rose): memory freed earlier stays resident for reuse, so later code can show growth it did not show before (measured: 0 → 73 MB). Warnings cover different scripts, arguments, Python versions, platforms, memory modes (only common measures are compared), traceback depths and sampling intervals, and a GIL difference.
- **Phases** ([report/model/phases.ts](../src/typescript/report/model/phases.ts#L24) `phases`): from `timeline_stacks`, each timeline point's main-thread user frames give a path; at depth *d*, contiguous points with the same function path (functionKeys from depth 0 to *d*) form a phase, bridging up to two points with a shallower stack. Phases are stretches of time, so a function that runs again later is a new phase. Each has from/to, duration, peak traced and peak RSS over its points, and new RSS: its peak RSS above the highest RSS before it (starting from `rss_start_mb`). Automatic depth: the shallowest level with 3 to 12 phases of at least 1% of the run covering at least 90% of it and none over half; otherwise the deepest level still covering 90%. On `generators.py` that is the ingest/process/verify level (largest phase 26-30%); the level above is one `measure` phase, the levels below are helper calls covering 80% or less. With `--trace-function`, the traced function dominates the run and the level inside it is chosen. The Overview's Phases card lists phases of at least 1% with **Shallower**/**Deeper**/**Automatic** (`phaseDepth` message, validated 0-128 or null, reset on load), draws them as bands on the memory chart, and offers **Memory diagnosis** (posts the phase as a `window`) and **Focus stacks** (posts `focus`).
- [`hasMetric`](../src/typescript/report/model/callTree.ts#L55) disables the legacy `mem_alloc` selector even when time stacks carry `alloc_bytes`. Those process samples cannot identify an allocating stack. [Memray evidence](advanced/allocator-capture.md) travels separately in `allocationBackend`.
- **Focus** (`focus` message with a functionKey, or `''`): `updateReportState` accepts only a key present in the profile's time or memory-stack frames, and `stackSource` keeps only stacks through that function for the call tree, Top functions and callers/callees. The Stack Explorer shows a focus bar with **Show all stacks**; the callers/callees panel and phases set focus. Focus resets when a profile loads. On `generators.py`, `normalize` allocated 146.6 MB under `process_eager` and 0 under `process_streaming`.
- A new profile clears the thread, time window, phase depth and focus. It retains the frame view, direction and any available metric. If the metric becomes unavailable, the default is elapsed time. If time sampling is inactive and memory stacks are available, the initial time view switches to `mem_peak`.
- Outside the editor the same page runs with [`standaloneHost`](../src/typescript/report/standalone.ts#L43) in the place of `GuardianReport` ([the Python package](#the-python-package-and-the-pmg-command)). With `baselines: null` the Compare tab hides **Save this run as a baseline** and names the file button.
- `ready` requests a refresh. `GuardianReport` handles `open`, `compare`, `compareFile` and `saveBaseline`. Invalid controls leave the current state and display unchanged. Report messages include up to 200 diagnoses, 200 top functions and 200 phases. Diagnosis and growth counts cover the full set. A separate `neighbors` response includes up to 20 callers and 20 callees.
- Navigation accepts a profiled line or user stack-frame location only if its source hash is fresh; freshness is checked again after opening the document. Stale, unavailable or unverified source warns. Historical measurements remain visible with freshness warnings.
- Opening a report with no loaded profile shows an information message.
- [`runProfiler`](../src/typescript/profiling/runner.ts#L104) invokes the [`started` callback](../src/typescript/profiling/controller.ts#L95) to set `showNextReport` before task execution. A valid `load` clears it and opens the report. If the task fails or its JSON is invalid, a later valid watcher load can still auto-open the report. This is a specific lifecycle coupling.

**Tests:** [test_report.js](../tests/client/test_report.js) covers report projection, diagnosis, call trees (including frame origins, the three frame views, and the node limit, with conserved totals), top functions and callers/callees, the memory measures (table totals, nameless frames, thread filter, validation), the bottom-up view (top level equals self values; callers below; one box per function), windowed diagnosis (window peak and end, holders only when the window reaches exit), phases (automatic depth, a function that runs again is a new phase, new RSS, a one-point gap bridged, older profiles without timeline stacks), the disabled legacy allocation measure and focus on one caller of a shared helper, the native estimate gated by the run, path remapping, webview script syntax, and the Top functions table run on a stand-in page (a link only for unchanged user code, opening the first line without selecting the row); [test_run_options.js](../tests/client/test_run_options.js) covers argument splitting and the function around the cursor; [test_compare.js](../tests/client/test_compare.js) covers matching across a 5-line shift, a line inserted inside a function and a different checkout folder, exact deltas and thresholds, generator-expression merging, identical files matched by line, attribution moving between lines, comparability warnings, different tracing scopes (warning and context), peak-moved context and baseline names; [test_report_entry.js](../tests/client/test_report_entry.js) checks the JSON editor URI and validation path; [profiler_test.py](../tests/profiler/profiler_test.py) checks produced report data. [Plain Node tests](../tests/client/test_report.js#L305) cover message contents, control resets, unavailable metrics and display limits. [test_report_view.js](../tests/client/test_report_view.js#L35) drives the real panel adapter with a simulated VS Code API and temporary baseline files. It checks source freshness before and after opening a document, message rejection, cache reuse and invalidation, errors and summary selection.

[Back to navigation](#start-here)

### Run summary

When the [extension loads `.pmg/profile.json`](../src/typescript/profiling/controller.ts#L145), it schedules a write to `.pmg/summary.json`, so scripts and agents can use the results without reading the report. Format `pmg-summary/1`, described by [pmg-summary.schema.json](pmg-summary.schema.json).

The writer tracks the most recently loaded valid `.pmg/profile.json` across all workspace folders. Opening a saved report at another path or clearing the display keeps the same run. A newer run replaces the pending one.

```mermaid
%%{init: {"fontFamily":"Arial, sans-serif","themeVariables":{"fontSize":"18px","fontFamily":"Arial, sans-serif"},"flowchart":{"curve":"linear","nodeSpacing":32,"rankSpacing":40,"diagramPadding":8,"padding":18,"subGraphTitleMargin":{"top":10,"bottom":24},"htmlLabels":false},"layout":"dagre","htmlLabels":false,"themeCSS":".node rect, .cluster rect { rx: 10px; ry: 10px; } .label, .nodeLabel, .edgeLabel, .cluster-label { letter-spacing: normal; word-spacing: normal; } .edgeLabel rect { stroke: currentColor !important; stroke-width: 1px !important; stroke-dasharray: none; opacity: 1 !important; fill-opacity: 1; rx: 4px; ry: 4px; }"}}%%
flowchart TD
subgraph EXT[" "]
      Load("ProfileView.load")
      Inputs("Diagnostics, edits,<br/>baseline selection")
      Delete("Tracked profile<br/>deleted")
      Wait("SummaryWriter<br/>Wait 500 ms")
      Sources("summaryContext<br/>and summarySources")
      Build("buildSummary")
      Write("SummaryWriter.write")
    end
    Load -->|valid .pmg/profile.json| Wait
    Inputs -->|restart timer| Wait
    Delete -->|cancel timer| Wait
    Wait -->|request run inputs| Sources
    Sources -->|source evidence,<br/>settings, comparison| Build
    Build -->|summary object| Write
    Write -->|check folder,<br/>replace atomically| Out("summary.json<br/>beside profile.json")
    Write -->|first failure| Warn("VS Code warning")
    Delete -->|check folder,<br/>attempt removal| Out
```

**Implementation**

| Responsibility | Files and symbols |
|---|---|
| Track the run and schedule writes | [`ProfileView.load`](../src/typescript/profiling/controller.ts#L145) passes the index and path to [`SummaryWriter.loaded`](../src/typescript/summary/writer.ts#L33). [`summaryPathFor`](../src/typescript/summary/writer.ts#L16) recognizes the run path. [Diagnostic and baseline callbacks](../src/typescript/profiling/controller.ts#L60) and [`onEdit`](../src/typescript/profiling/controller.ts#L212) call [`schedule`](../src/typescript/summary/writer.ts#L41). |
| Collect inputs when the timer fires | [`ProfileView.summaryContext`](../src/typescript/profiling/controller.ts#L166) supplies workspace, version, thresholds and comparison. [`summarySources`](../src/typescript/profiling/summaryInputs.ts#L19) checks source text and converts VS Code diagnostics to plain findings with [`staticFinding`](../src/typescript/profiling/summaryInputs.ts#L9). |
| Write and remove the file | [`SummaryWriter.write`](../src/typescript/summary/writer.ts#L47) calls `buildSummary` and [`writeFileAtomic`](../src/typescript/container/pmgFolder.ts#L25). Both writes and [`profileDeleted`](../src/typescript/summary/writer.ts#L64) call [`checkRealFolder`](../src/typescript/container/pmgFolder.ts#L15). |
| Build the summary from the profile and the report models | [summary/summary.ts](../src/typescript/summary/summary.ts#L162): `buildSummary`, `methods`, `memoryStacks`, `nextSteps`; uses `diagnose` ([report/model/diagnosis.ts](../src/typescript/report/model/diagnosis.ts)) and `Comparison` ([compare/compare.ts](../src/typescript/compare/compare.ts)) |
| Comparison for the summarized profile | [report/view.ts](../src/typescript/report/view.ts#L40): `GuardianReport.comparisonFor` |
| Contract | [pmg-summary.schema.json](pmg-summary.schema.json) defines the output. [contracts.ts](../src/typescript/contracts.ts) supplies `SUMMARY_FORMAT` to `buildSummary`. |
| Shared test inputs | [profile_contract_test.py](../tests/profiler/profile_contract_test.py) checks Python output against [profiles.json](../tests/fixtures/contracts/profiles.json) and [retention-cases.json](../tests/fixtures/contracts/retention-cases.json). [test_contracts.js](../tests/client/test_contracts.js) reads the same fixtures through `parseProfile` and checks selected `buildSummary` fields against [expected-summaries.json](../tests/fixtures/contracts/expected-summaries.json). |

**Important branches and limits**

- Sections: `run` (script, Python, platform, arguments, start time, mode, interval, samples, traceback depth, incomplete-evidence notes from `runNotes`, and `traced_function` with `--trace-function`), `phases` (the automatic-depth phases of at least 1% with peak traced, peak RSS and new RSS, or null without timeline stacks), `totals.tracemalloc_peak_mb`, `methods` (time and, per mode, traced/process/native measurement method and limits), `totals` (each a value with unit, method and limits; unavailable totals are `null`), `functions` and `lines` (your code: the top 20 by sampled time plus the top 20 by memory, with samples and per-mode memory fields), `memory_stacks` (peak, last observed and, with exit evidence, exit tables by innermost user function and the 10 largest stacks), `retention` (precise: `diagnose` findings with evidence, holders and recommendations), `largest_objects`, `static_diagnostics`, `source` (hash and current freshness per file), `comparison` (when a baseline is selected in the Compare tab: run rows and significant functions with baseline, current, change, variation and verdict) and `next_steps`.
- Traceability: profile values are copied unchanged (only values derived from bytes, shares and the native estimate are rounded to 0.001); `functions` and `lines` keep the profile's own names, so a generator expression is its own row (the comparison merges them). Paths are relative to the workspace folder (or the folder containing `.pmg`) when inside it.
- Static findings come from the language client's diagnostic collection, so they carry the profile's severity adjustment and evidence prefix. Both language servers analyze only open documents, so only open profiled files have findings; the others are listed in `static_diagnostics.limits`. Each finding states whether its line was `hot`, `cold` or `unknown` in this run (`heat` with the configured thresholds), or `source changed` when the file is no longer fresh.
- When the displayed index matches the run, open files use the [cached hash per document version](../src/typescript/profiling/controller.ts#L184). Otherwise the run checks the open text against its own hashes. Closed files use UTF-8 text from disk with a leading BOM removed and are `unverified` if unreadable. `next_steps` puts a re-run first when any file is stale; it also covers a time-only or fast run (re-run in a memory mode), growing retention, released lines where `shareOfPeak` reaches `LARGE_PEAK_SHARE` (10%, see the calculation below), static findings on hot lines, at least 1 MB never reaching user code within the traceback depth (not mere truncation, which nearly every stack has at the default depth), functions with fewer than 10 samples, and saving a baseline or checking comparison warnings.
- Calling [`StaticDiagnostics.adjust`](../src/typescript/profiling/diagnostics.ts#L35) for a file in the tracked run restarts the 500 ms delay. This includes new diagnostics and [reapplying stored findings](../src/typescript/profiling/diagnostics.ts#L58) when the display changes or clears. A freshness transition in the displayed profile or a baseline selection change also restarts it. A comparison is available only when the report shows the tracked index and the selected baseline can be compared. A write failure warns once until a write succeeds.
- [Deleting the tracked profile](../src/typescript/profiling/controller.ts#L179) cancels the timer and attempts to remove its summary. Cleanup skips a linked `.pmg` folder. The report clears only if it shows the deleted file. [Disposal](../src/typescript/summary/writer.ts#L80) cancels pending work and leaves the file in place.
- `summary.json` is written by the extension only. The pip package prints a text summary of a run and shows the report as an HTML page ([the Python package](#the-python-package-and-the-pmg-command)); it writes no `summary.json`, and its text summary has no diagnosis, native estimate or comparison. Those are in the page, computed by the TypeScript model.

**Current differences recorded by the contract tests**

- In the `precise` case, Python reports a [100 MB traced peak](../src/python/pmg_profiler/report.py#L188) and [4 MB of profiler bookkeeping](../src/python/pmg_profiler/report.py#L46). [`shareOfPeak`](../src/typescript/report/model/diagnosis.ts#L17) divides a line's 5 MB by the bookkeeping value and caps the result at 100%. The summary reports that percentage even though the line held 5% of the program's traced peak.
- In `sixPointPlateau`, [`MemoryTracker.leaks`](../src/python/pmg_profiler/memory.py#L288) checks up to six byte counts and requires a rise in the last three changes. It emits `leak_runs: 3`. [`retentionGrowing`](../src/typescript/profile/metrics.ts#L59) checks up to five [rounded MB values](../src/python/pmg_profiler/report.py#L96) and requires a rise in the last two changes. The summary labels this line `retained`. The tolerance cases also record when rounding changes the growth decision. [`isGrowingRetention`](../src/typescript/profile/metrics.ts#L70) requires Python's flag and a whole-run exit snapshot before it can report growth.

**Tests**

- [test_summary.js](../tests/client/test_summary.js) uses the [shared Ajv validator](../scripts/contracts.js) on live Python profiles and their serialized summaries. It checks function, line and total values against the profile, measurement methods and limits, static findings on hot or stale lines, and comparisons. It also checks that the schema rejects extra sections and an unsupported format.
- [test_summary_writer.js](../tests/client/test_summary_writer.js#L20) runs without VS Code. It checks which run wins, validates each saved fixture summary and compares the JSON bytes with the output of `buildSummary`.
- [test_editor_events.js](../tests/client/test_editor_events.js#L128) advances a simulated clock to check the delay and rescheduling. It covers open, closed and missing files, edits, baseline changes, switching and clearing reports, deletion and disposal.
- [test_pmg_writes.js](../tests/client/test_pmg_writes.js#L188) covers linked folders on write and deletion, replacing a linked summary file, and warning recovery after a successful write.

[Back to navigation](#start-here)

### Interpreter and backend setup

Activation probes the target interpreter, then starts the selected language server over stdio. Probe facts let either backend render messages for the target Python.

**Trigger:** Python document activation, `pythonMemoryGuardian.restart`, a change to `backend`, `interpreter` or `container.*` settings, a created, changed or deleted `.memory-guardian.json`, or a change of workspace folders (see [Project policy](#project-policy)). **Result:** a running language client, logs/trace, or a startup error.

**Probe interpreter facts**

```mermaid
%%{init: {"fontFamily":"Arial, sans-serif","themeVariables":{"fontSize":"18px","fontFamily":"Arial, sans-serif"},"flowchart":{"curve":"linear","nodeSpacing":32,"rankSpacing":40,"diagramPadding":8,"padding":18,"subGraphTitleMargin":{"top":10,"bottom":24},"htmlLabels":false},"layout":"dagre","htmlLabels":false,"themeCSS":".node rect, .cluster rect { rx: 10px; ry: 10px; } .label, .nodeLabel, .edgeLabel, .cluster-label { letter-spacing: normal; word-spacing: normal; } .edgeLabel rect { stroke: currentColor !important; stroke-width: 1px !important; stroke-dasharray: none; opacity: 1 !important; fill-opacity: 1; rx: 4px; ry: 4px; }"}}%%
flowchart TD
    subgraph IN[" "]
      Probe("Extension host<br/>Start / restart probe")
    end
    subgraph TARGET[" "]
      Facts("Target Python<br/>probe.py")
    end
    subgraph OUT[" "]
      Init("Extension host<br/>Initialization facts")
    end
    Probe -->|execFile| Facts
    Facts -->|JSON stdout| Init
    Probe -->|failure: use empty facts| Init
```

**Python and Rust backends**

```mermaid
%%{init: {"fontFamily":"Arial, sans-serif","themeVariables":{"fontSize":"18px","fontFamily":"Arial, sans-serif"},"flowchart":{"curve":"linear","nodeSpacing":32,"rankSpacing":40,"diagramPadding":8,"padding":18,"subGraphTitleMargin":{"top":10,"bottom":24},"htmlLabels":false},"layout":"dagre","htmlLabels":false,"themeCSS":".node rect, .cluster rect { rx: 10px; ry: 10px; } .label, .nodeLabel, .edgeLabel, .cluster-label { letter-spacing: normal; word-spacing: normal; } .edgeLabel rect { stroke: currentColor !important; stroke-width: 1px !important; stroke-dasharray: none; opacity: 1 !important; fill-opacity: 1; rx: 4px; ry: 4px; }"}}%%
flowchart TD
    subgraph EXT[" "]
      Client("Extension host<br/>serverOptions")
    end
    subgraph PY[" "]
      Python("Python LSP<br/>guardian_server.py")
    end
    subgraph RS[" "]
      Rust("Rust LSP<br/>bin/guardian-server")
    end
    Client -->|python: run<br/>on interpreter| Python
    Client -->|rust: run<br/>binary| Rust
    Python -->|imports via<br/>sys.path| Libs("src/python/libs")
    Python -->|reads at<br/>import| Msg("messages.json")
    Rust -. build-time<br/>embeds .-> Msg
```

**Implementation**

| Responsibility | Files and symbols |
|---|---|
| Declare activation, commands and settings | [package.json](../package.json): `activationEvents`, `contributes` |
| Construct profile view before starting server | [extension.ts](../src/typescript/extension.ts#L27): `activate` |
| Select interpreter and launch probe with fallback | [language/interpreter.ts](../src/typescript/language/interpreter.ts#L5): `interpreter`; [language/probe.ts](../src/typescript/language/probe.ts#L10): `probeInterpreter`; [probe.py](../src/python/memory_guardian/probe.py#L56): `probe` |
| Select server command and initialize stdio client | [language/serverOptions.ts](../src/typescript/language/serverOptions.ts#L9): `serverOptions`; [language/client.ts](../src/typescript/language/client.ts#L30): `startClient`, `LanguageClient` |
| Serialize stop/start and stop on deactivation | [language/client.ts](../src/typescript/language/client.ts#L69): `restartClient`, `stopClient`; [extension.ts](../src/typescript/extension.ts#L53): `deactivate` |
| Consume initialization facts and serve LSP | [memory_guardian/lsp.py](../src/python/memory_guardian/lsp.py#L37): `on_initialize`, and `main`, which calls `start_io`; the client runs it through the launcher [guardian_server.py](../src/python/guardian_server.py); [lsp.rs](../src/rust/src/lsp.rs#L55): `Backend::initialize`; [main.rs](../src/rust/src/main.rs#L37): `main` |

**Important branches and limits**

- `pythonMemoryGuardian.backend` selects Python or Rust. `pythonMemoryGuardian.interpreter` (scope `resource`) chooses Python; an empty setting falls back to `python3` (`python` on Windows). The probe and the Python server call `interpreter()` without a file, so they use the workspace-level value. Profile Current File calls `interpreter(file)`: the setting of the file's workspace folder, else `findVirtualEnvPython` ([language/venv.ts](../src/typescript/language/venv.ts)), the nearest `.venv` or `venv` from the file's folder up to its workspace folder (only the file's own folder when it is in none), else the default.
- The Python server runs on that interpreter. Rust runs the packaged `bin/guardian-server[.exe]`; missing binaries report a startup error. The server command is launched from the extension host in both cases.
- **Container mode changes the probe and profiler, not the language-server launch.** Both backends receive target-interpreter facts via `initializationOptions.profile`.
- Probe failure supplies `{}` and neutral wording where sized facts are unavailable. Python probes itself only if initialization supplies no facts object; an explicit empty object does not trigger a host probe.
- Failed server start leaves static analysis unavailable. Profile tasks/report commands remain registered because `ProfileView` was constructed first.
- Changing `backend`, `interpreter` or any `container.*` setting re-probes and restarts the client (`RESTART_SETTINGS`); deactivation waits for the serialized lifecycle and stops it. `profile.*` settings are client-only: they call `ProfileView.settingsChanged` to re-apply thresholds without a restart. `trace.server` controls LSP traffic in the output channel; `vscode-languageclient` applies changes to it without a restart.

**Tests:** [test_extension_lifecycle.js](../tests/client/test_extension_lifecycle.js), [server_lifecycle_test.py](../tests/static/server_lifecycle_test.py) and [parity_test.py](../tests/static/parity_test.py) cover lifecycle, settings that do and do not restart the server, facts and backend behavior.

[Back to navigation](#start-here)

### Container execution

With the editor on the host, a configured exec prefix launches the probe/profiler in a container. Path translation connects staged helpers and generated profile data to host-side source.

**Trigger:** nonempty `pythonMemoryGuardian.container.execPrefix`. **Result:** target measurements from container Python, remapped editor/report paths, or a mapping/execution error.

**Map outbound paths and execute**

```mermaid
%%{init: {"fontFamily":"Arial, sans-serif","themeVariables":{"fontSize":"18px","fontFamily":"Arial, sans-serif"},"flowchart":{"curve":"linear","nodeSpacing":32,"rankSpacing":40,"diagramPadding":8,"padding":18,"subGraphTitleMargin":{"top":10,"bottom":24},"htmlLabels":false},"layout":"dagre","htmlLabels":false,"themeCSS":".node rect, .cluster rect { rx: 10px; ry: 10px; } .label, .nodeLabel, .edgeLabel, .cluster-label { letter-spacing: normal; word-spacing: normal; } .edgeLabel rect { stroke: currentColor !important; stroke-width: 1px !important; stroke-dasharray: none; opacity: 1 !important; fill-opacity: 1; rx: 4px; ry: 4px; }"}}%%
flowchart TD
subgraph HOST[" "]
      Config("Extension host<br/>Container settings")
      Stage("Stage helper")
      Map("Map helper and<br/>required paths")
      Error("Probe fallback /<br/>task error")
    end
    subgraph CONT[" "]
      Target("Container<br/>Probe / profiler")
    end
    Config -->|resolve mappings| Stage
    Stage -->|host paths| Map
    Map -->|exec prefix + argv| Target
    Stage -->|staging fails| Error
    Map -->|required mapping missing| Error
```

**Remap incoming profile paths**

```mermaid
%%{init: {"fontFamily":"Arial, sans-serif","themeVariables":{"fontSize":"18px","fontFamily":"Arial, sans-serif"},"flowchart":{"curve":"linear","nodeSpacing":32,"rankSpacing":40,"diagramPadding":8,"padding":18,"subGraphTitleMargin":{"top":10,"bottom":24},"htmlLabels":false},"layout":"dagre","htmlLabels":false,"themeCSS":".node rect, .cluster rect { rx: 10px; ry: 10px; } .label, .nodeLabel, .edgeLabel, .cluster-label { letter-spacing: normal; word-spacing: normal; } .edgeLabel rect { stroke: currentColor !important; stroke-width: 1px !important; stroke-dasharray: none; opacity: 1 !important; fill-opacity: 1; rx: 4px; ry: 4px; }"}}%%
flowchart TD
subgraph CONT[" "]
      JSON("Container<br/>Profile JSON")
    end
    subgraph HOST[" "]
      Remap("Extension host<br/>toLocal")
      Index("Host profile index")
      Unmapped("Unchanged path")
    end
    JSON -->|bind mount: load| Remap
    Remap -->|matched host paths| Index
    Remap -->|no mapping: keep path| Unmapped
    Unmapped -->|index may miss source| Index
```

**Implementation**

| Responsibility | Files and symbols |
|---|---|
| Read container configuration and stage probe | [language/interpreter.ts](../src/typescript/language/interpreter.ts#L18): `containerConfig`; [container/staging.ts](../src/typescript/container/staging.ts#L35): `stageHelper`, which copies the source `PROBE` (`memory_guardian/probe.py`) to `.pmg/probe.py`; [language/probe.ts](../src/typescript/language/probe.ts#L10): `probeInterpreter` |
| Resolve mapping settings and compose container argv | [container/paths.ts](../src/typescript/container/paths.ts#L24): `resolveMappings`, `toContainer`, `containerCommand` |
| Copy profiler under workspace `.pmg` and map task paths | [`runProfiler`](../src/typescript/profiling/runner.ts#L85) calls [`stageProfiler`](../src/typescript/container/staging.ts#L65) to copy `pmg_profile.py`, `pmg_diagnostics.py` and the `pmg_profiler` folder and remove stale staged `.py` files. [`buildProfileLaunch`](../src/typescript/profiling/launch.ts#L36) maps the staged helper, roots, output and script. It leaves script arguments unchanged. |
| Rewrite profile paths on load | [profiling/controller.ts](../src/typescript/profiling/controller.ts#L127): `load`; [container/paths.ts](../src/typescript/container/paths.ts#L53): `toLocal`, `remapProfileKeys` |

**Important branches and limits**

- Empty `execPrefix` keeps local or remote-extension-host execution. Dev Containers, Codespaces, WSL and Remote-SSH normally run the extension beside Python and do not need this branch.
- Plain Docker/Compose requires a bind-mounted workspace and configured path mappings. Helpers are staged under workspace `.pmg` so container Python can read them.
- Writes into `.pmg` never follow a link that a cloned repository could plant there. [container/pmgFolder.ts](../src/typescript/container/pmgFolder.ts#L15): `checkRealFolder` refuses a `.pmg` (or `baselines`) that is a symbolic link or a file, before staging, before a host-mode run (`runProfiler`), and before writing or removing `summary.json`, and before writing a baseline ([test_pmg_writes.js](../tests/client/test_pmg_writes.js) checks each call site); `writeFileAtomic` (#L25) writes a new randomly named temporary file and renames it over the target. `stageHelper` ([container/staging.ts](../src/typescript/container/staging.ts#L35)) removes anything but a plain, singly linked file at a helper's path (symbolic link, hard link, pipe) before it reads or copies. The probe falls back to neutral facts on a refusal; profiler setup reports the error.
- Probe and profiler intentionally share mapping/prefix helpers. The language server remains launched from the extension host.
- `toContainer` throws on an unmapped outbound path: the probe falls back to neutral facts, while profiler setup reports an error.
- `toLocal` leaves unmapped inbound paths unchanged. If they differ from host paths, source lookup/freshness can miss.
- `remapProfileKeys` rewrites script, file/function keys, source hashes, time stack-frame paths and memory-stack frame paths ([test_container.js](../tests/client/test_container.js) checks both); baselines and compared files go through the same remapping. Changes to profile path fields must update this contract.

**Tests:** [test_container.js](../tests/client/test_container.js#L92) stages the profiler, builds its command with `buildProfileLaunch` and runs Python through an exec prefix. It checks that Python receives the script arguments unchanged, including a host path, an empty argument and a second `--memory` flag. By default a path alias simulates the mount. With `PMG_CONTAINER_TEST=docker` the same test uses Docker. [test_staging.js](../tests/client/test_staging.js) checks that `stageProfiler` removes old flat helpers and stale `pmg_profiler/*.py`, keeps `profile.json`, `summary.json`, `baselines/` and other files, and replaces a symbolic link in place of the package folder or a staged file without following it, and refuses a linked `.pmg`.

[Back to navigation](#start-here)

### Build and packaging

Packaging creates the JavaScript bundle and vendors Python dependencies. Rust compilation is separate; its output must be placed at the path the extension expects.

**Trigger:** npm build/package scripts, `build:rust`, `build:python`, or `node scripts/install-local.js`. **Result:** bundled resources, an optional Rust executable, a VSIX and optionally local VS Code installation; for `build:python`, a wheel and a source package in `dist/python/`.

#### Extension and Python resources

**Prepublish build**

```mermaid
%%{init: {"fontFamily":"Arial, sans-serif","themeVariables":{"fontSize":"18px","fontFamily":"Arial, sans-serif"},"flowchart":{"curve":"linear","nodeSpacing":32,"rankSpacing":40,"diagramPadding":8,"padding":18,"subGraphTitleMargin":{"top":10,"bottom":24},"htmlLabels":false},"layout":"dagre","htmlLabels":false,"themeCSS":".node rect, .cluster rect { rx: 10px; ry: 10px; } .label, .nodeLabel, .edgeLabel, .cluster-label { letter-spacing: normal; word-spacing: normal; } .edgeLabel rect { stroke: currentColor !important; stroke-width: 1px !important; stroke-dasharray: none; opacity: 1 !important; fill-opacity: 1; rx: 4px; ry: 4px; }"}}%%
flowchart TD
    Pins("requirements.txt") -. build-time<br/>pins .-> Vendor("vendor:python")
    Prepub("vscode:prepublish") -. build-time<br/>invokes .-> Vendor
    Prepub -. build-time<br/>invokes .-> Compile("compile / bundle")
    Sources("TypeScript<br/>source") -. build-time<br/>esbuild input .-> Compile
    Vendor -. build-time<br/>installs .-> Libs("src/python/libs")
    Compile -. build-time<br/>writes .-> Bundle("dist/extension.js")
```

#### Rust executable

**Compile and place the Rust binary**

```mermaid
%%{init: {"fontFamily":"Arial, sans-serif","themeVariables":{"fontSize":"18px","fontFamily":"Arial, sans-serif"},"flowchart":{"curve":"linear","nodeSpacing":32,"rankSpacing":40,"diagramPadding":8,"padding":18,"subGraphTitleMargin":{"top":10,"bottom":24},"htmlLabels":false},"layout":"dagre","htmlLabels":false,"themeCSS":".node rect, .cluster rect { rx: 10px; ry: 10px; } .label, .nodeLabel, .edgeLabel, .cluster-label { letter-spacing: normal; word-spacing: normal; } .edgeLabel rect { stroke: currentColor !important; stroke-width: 1px !important; stroke-dasharray: none; opacity: 1 !important; fill-opacity: 1; rx: 4px; ry: 4px; }"}}%%
flowchart TD
    Source("Rust crate") -. build-time compiled by .-> Cargo("cargo build --release")
    Messages("messages.json") -. build-time include_str .-> Cargo
    Cargo -. build-time writes .-> Target("target/release binary")
    Target -. manual copy: no script .-> Bin("bin/guardian-server")
    Client("serverOptions") -->|load at startup| Bin
```

The manual-copy edge has no repository script. See [optional Rust packaging](contributing/extension.md#optional-a-package-with-the-rust-backend-for-your-machine) for placing the binary; a missing binary produces a startup error.

#### Local installer

**Install locally**

```mermaid
%%{init: {"fontFamily":"Arial, sans-serif","themeVariables":{"fontSize":"18px","fontFamily":"Arial, sans-serif"},"flowchart":{"curve":"linear","nodeSpacing":32,"rankSpacing":40,"diagramPadding":8,"padding":18,"subGraphTitleMargin":{"top":10,"bottom":24},"htmlLabels":false},"layout":"dagre","htmlLabels":false,"themeCSS":".node rect, .cluster rect { rx: 10px; ry: 10px; } .label, .nodeLabel, .edgeLabel, .cluster-label { letter-spacing: normal; word-spacing: normal; } .edgeLabel rect { stroke: currentColor !important; stroke-width: 1px !important; stroke-dasharray: none; opacity: 1 !important; fill-opacity: 1; rx: 4px; ry: 4px; }"}}%%
flowchart TD
Installer("Local installer") -->|run npm ci| Ci("Dependencies")
    Ci -->|success: run package| Pack("VSIX packaging")
    Pack -. build-time prepublish output .-> VSIX("Versioned VSIX")
    VSIX -->|exists: code --install| Code("VS Code installation")
```

**Implementation**

| Responsibility | Files and symbols |
|---|---|
| Define compile, bundle, vendor, package and Rust build commands | [package.json](../package.json): `scripts`, `main` |
| Pin Python packages and load vendored dependencies | [requirements.txt](../requirements.txt) pins the server packages. The launcher [guardian_server.py](../src/python/guardian_server.py#L7) imports [_vendor.py](../src/python/_vendor.py) to prepend `libs` to `sys.path`, and only then imports [memory_guardian/lsp.py](../src/python/memory_guardian/lsp.py#L23), which imports `lsprotocol` and `pygls` as it finds them. The package itself never changes `sys.path`. |
| Compile Rust and embed diagnostic messages | [Cargo.toml](../src/rust/Cargo.toml); [messages.rs](../src/rust/src/messages.rs#L7): `MESSAGES_JSON` |
| Check/load installed Rust binary | [language/serverOptions.ts](../src/typescript/language/serverOptions.ts#L9): `serverOptions` |
| Derive VSIX filename, run ordered commands and stop on failure | [install-local.js](../scripts/install-local.js#L8): `manifest`, `vsix`, `run` |

**Important branches and limits**

- `vscode:prepublish` runs Python vendoring through `uv` and TypeScript compilation/bundling through `tsc`/`esbuild`. `_vendor` prepends `src/python/libs` before third-party imports; `package.json` points the extension entry to `dist/extension.js`.
- `build:rust` writes into `src/rust/target/release`; `serverOptions` expects `bin/guardian-server[.exe]`. Only [development mode](#development-mode) copies the binary; packaging does not. Missing it breaks Rust startup; that gap does not mean the Rust implementation is unused.
- The project policy schema is a plain file: `contributes.jsonValidation` in `package.json` points to `schemas/memory-guardian-policy.schema.json`, which `.vscodeignore` leaves in the package. [package_test.py](../tests/packaging/package_test.py#L42) requires the schema, the two launchers (`guardian_server.py`, `pmg_check.py`), every module of the `memory_guardian` package with its rules and `messages.json`, and the profiler modules, including `measurements.py`, `backends.py` and `target.py`, in the VSIX. It also starts the packaged Python server.
- `.vscodeignore` is an allow-list: its first line `**` leaves everything out, and `!` lines name what ships: `package.json`, `README.md`, `CHANGELOG.md`, `LICENSE`, `images/icon.png`, `dist/extension.js`, the policy schema, the `.py` files of `src/python`, `memory_guardian/`, `memory_guardian/rules/`, `pmg_profiler/` and `pmg_service/`, `memory_guardian/messages.json`, the `.py` files and `*.dist-info` folders (licences) of `src/python/libs`, and `bin/guardian-server[.exe]`. A file added to the repository later stays out until it is named. In vsce a `!` line wins over every exclude line, so the list names file types and never a whole folder: `!src/python/libs/**` brought back 63 `__pycache__` files and uv's `.lock`.
- `package_test.py` checks the same list (`SHIPPED`, `shipped`) and fails on any other file in the VSIX. So the guides in `docs/`, `AGENTS.md`, `MEMORY.md`, `requirements.txt` and `example_docker_file/` (other projects copied in for local trials, which can hold credentials; it is also in `.gitignore`) do not ship. On the Marketplace, vsce rewrites the README's relative links to `docs/` to the repository named in `package.json`, so those links work only when the repository is public.
- The local installer supports macOS/Linux, runs `npm ci` then packaging then `code --install-extension --force`, and stops when a command fails or the VSIX is missing.
- `PMG_CODE_CLI` overrides the VS Code executable; `--dry-run` prints commands without running them. The filename comes from manifest name/version.
- The installer does not build/copy Rust or reload an open VS Code window. See [Build and install](contributing/extension.md) and [Development](contributing/development.md) for those steps.

**Checks:** `node scripts/install-local.js --dry-run` previews installer commands; [package_test.py](../tests/packaging/package_test.py) checks the VSIX.

#### The Python package and the `pmg` command

The Python sources of the extension also build a pip package, `python-memory-guardian`. It is a second way to ship the same files: the extension does not install it, import it or call `pmg`.

**Trigger:** `npm run build:python` (build), `npm run build:report` (the report page), `npm run test:wheel` (build and check); a pushed tag `v<version>` or a run by hand of the upload workflow; a pre-commit run of the hook `pmg-check`; `pmg <command>` or `python -m memory_guardian <command>` in an environment where the package is installed, or from a checkout with `src/python` on the import path. **Result:** `dist/python/python_memory_guardian-<version>-py3-none-any.whl` and `.tar.gz`; for the command, the output and exit status of the selected command.

**Implementation**

| Responsibility | Files and symbols |
|---|---|
| Declare the package, its extras, the `pmg` script and what a wheel holds | [pyproject.toml](../pyproject.toml): `[project]`, `[project.optional-dependencies]`, `[project.scripts]`, `[tool.hatch.build.targets.wheel]` and `.sdist` |
| Give the package its version | `__version__` in [memory_guardian/__init__.py](../src/python/memory_guardian/__init__.py#L23), read at build time by `[tool.hatch.version]` |
| Build, and build then test | `build:python` in [package.json](../package.json) runs `uv build --out-dir dist/python`; `test:wheel` runs it and then [wheel_test.py](../tests/packaging/wheel_test.py) |
| Select a command and pass its arguments on unchanged | [`main`](../src/python/memory_guardian/cli.py#L122) and `COMMANDS` in [memory_guardian/cli.py](../src/python/memory_guardian/cli.py#L118); [__main__.py](../src/python/memory_guardian/__main__.py) for `python -m` |
| `pmg check` | [`_check`](../src/python/memory_guardian/cli.py#L52) calls [`check.main`](../src/python/memory_guardian/check.py#L186) with `prog="pmg check"` and `explain="pmg explain"`, the command that its hint names |
| `pmg explain` | [`_explain`](../src/python/memory_guardian/cli.py#L57) calls [`explain.main`](../src/python/memory_guardian/explain.py#L59): [`listing`](../src/python/memory_guardian/explain.py#L35) for every rule or one group, [`explanation`](../src/python/memory_guardian/explain.py#L41) for a code (the `short` text, the message that `render` gives with the facts of `probe.probe()` and no finding, the traits of `RULE_TRAITS`, the suppression comment from `policy.MARKER` and the policy entry) |
| Offer the check as a pre-commit hook | [.pre-commit-hooks.yaml](../.pre-commit-hooks.yaml): hook `pmg-check`, `language: python`, `entry: pmg check`. pre-commit installs the repository as this package |
| Show the README as the page on PyPI | `[tool.hatch.metadata.hooks.fancy-pypi-readme]` in [pyproject.toml](../pyproject.toml): the page is `README.md`, with each relative link written as an address in the repository at the tag `v<version>` (an image as a raw file). The source package holds `README.md` so that a wheel built from it has the same page |
| Upload a release (on hold) | `.github/workflows/publish-python.yml`, which `.gitignore` keeps out of the repository until the first release, with trusted publishing: a pushed tag `v<version>` uploads to PyPI (job and environment `pypi`), and a run by hand uploads to TestPyPI (`testpypi`). The `build` job runs [publish_check.py](../scripts/ci/publish_check.py) first, then `uv build`, `twine check --strict` and `wheel_test.py --with-lsp`; the upload job takes the two files it built. Steps: [Publish to PyPI](contributing/pypi.md) |
| `pmg profile` | [`_profile`](../src/python/memory_guardian/cli.py#L62) sets `PMG_SUMMARY=1` unless the variable has a value, then replaces the process with `python <HOME>/pmg_profile.py ...` (`os.execv`); on Windows it starts that command as a child process and waits |
| Print a summary when a run ends | [`print_summary`](../src/python/pmg_profiler/common.py#L129), called where the final profile is written: by `finish` in [runner.py](../src/python/pmg_profiler/runner.py#L65) for a run without the guard, and by [`supervise`](../src/python/pmg_profiler/guard.py#L204) for a guarded run (the guarded child prints none). With `PMG_SUMMARY=1` it imports `memory_guardian.report` and calls [`after_run`](../src/python/memory_guardian/report.py#L279), which prints [`summary`](../src/python/memory_guardian/report.py#L179) on standard error, with paths shown from `run.cwd` |
| `pmg report` | [`_report`](../src/python/memory_guardian/cli.py#L91) calls [`report.main`](../src/python/memory_guardian/report.py#L293). [`load`](../src/python/memory_guardian/report.py#L44) reads the file and accepts format version 2 or 3. Without `--html` and `--open` it prints `summary`: the run and its totals, time by function (`functions`) and by line (`files`), in precise mode `peak_mb` and `end_mb` by line, `largest_objects`, and [`notes`](../src/python/memory_guardian/report.py#L149). [`Sources`](../src/python/memory_guardian/report.py#L70) gives the text of a line only while the file has the hash in `file_hashes` |
| `pmg report --html`, `--open` | [`page`](../src/python/memory_guardian/report.py#L262) fills `report_page.html`: a new nonce, and one JSON value with the text of the profile, the freshness of each measured file (`Sources.fresh`) and the baseline of `--compare`. `<`, `>` and `&` in it are written as `\\u` escapes. `--open` passes the file's address to `webbrowser.open` |
| The report page outside the editor | [report_page.html](../src/python/memory_guardian/report_page.html), built by [build-report.js](../scripts/build-report.js) (`npm run build:report`) and committed: the page of [webview.ts](../src/typescript/report/webview.ts), colours for its `--vscode-*` variables in a light and a dark set, and [standalone.ts](../src/typescript/report/standalone.ts) bundled for a browser. [`mount`](../src/typescript/report/standalone.ts#L93) defines `acquireVsCodeApi` for the page; [`standaloneHost`](../src/typescript/report/standalone.ts#L43) holds the report state and answers `ready`, the controls, `neighbors`, `compare`, `compareFile` and `open` from `buildReportPayload`, `buildNeighborsPayload`, `updateReportState`, `compareProfiles` and `recordedLocation`, as [`GuardianReport`](../src/typescript/report/view.ts) does |
| `pmg lsp` | [`_lsp`](../src/python/memory_guardian/cli.py#L96) imports [memory_guardian/lsp.py](../src/python/memory_guardian/lsp.py) and calls its `main` |
| `pmg service-path` | [`_service_path`](../src/python/memory_guardian/cli.py#L108) prints `<HOME>/pmg_service`, the folder of the [startup hook](../src/python/pmg_service/sitecustomize.py) |

**Important branches and limits**

- A wheel holds, each at the top of `site-packages`: the `memory_guardian` package with `messages.json`, `pmg_profiler/`, `pmg_service/`, `pmg_profile.py` and `pmg_diagnostics.py`. That is the layout of `src/python`, so the profiler finds its own files as it does in a checkout: [common.py](../src/python/pmg_profiler/common.py) takes `pmg_profile.py` and `pmg_diagnostics.py` from the folder above `pmg_profiler/`, and the startup hook takes `pmg_profiler/` from the folder above its own. `HOME` in `cli.py` is that same folder.
- Not in a wheel: `guardian_server.py`, `pmg_check.py`, `_vendor.py` and `libs/`. `pmg` stands in for the two launchers. The `lsp` extra (`pygls`, `lsprotocol`) stands in for the bundled packages, with version ranges, not the pins of `requirements.txt`: on Python 3.13 a fresh install resolved `cattrs` 26.2.1 where the extension bundles 25.3.0. The Rust server, the TypeScript client and the report are not in it either.
- The package has no dependency. `pmg check` and `pmg profile` use the standard library; `pmg lsp` without the extra prints the `pip install` command for it and exits with status 2. `import memory_guardian` loads no module of the package, so the checker never loads the server ([cli_test.py](../tests/static/cli_test.py), `test_lsp_without_its_packages_says_how_to_install_them`).
- `pmg profile` starts `pmg_profile.py` as a file and does not call it as a function. The guard starts that file again, the profile records it in `run.command`, and each frame between the interpreter and the target counts against the traceback depth of precise mode. With `os.execv` the profiler is the process itself, so Ctrl+C, SIGTERM and the exit status behave as in [when the profile is written](reference/cli/profile.md#when-the-profile-is-written). The Windows branch was not run.
- Python puts the folder of the file it runs first on `sys.path`. For an installed `pmg_profile.py` that folder is `site-packages`, which would then come before the standard library for the profiled program. [pmg_profile.py](../src/python/pmg_profile.py#L63) removes that first entry when the same folder is on the path again. In a checkout or a staged `.pmg` copy the folder is there once and stays, so the program can still import `pmg_diagnostics`.
- The source package holds the same files at their repository paths plus `CHANGELOG.md`; `uv build` makes the wheel from it, so a file that the source package lacks is missing from the wheel too, and the hand check of the wheel covers both.
- `pmg report` reads the profile as it is. It does not map the paths of a container profile to host paths, as the extension does, so on the host such a profile has no source text in the summary and no location link in the page.
- The summary and the page count time by function in two ways. The summary sums the function's own lines from `functions`, and a line's time includes the library calls that the line makes. **Self time** in the page's Top functions counts library functions on their own. On one precise run, `parse` had 11.24 s in the summary and 3.12 s of self time in the page, with `JSONEncoder.iterencode` listed apart.
- The summary marks a line as a growth candidate from `leak_runs` alone. The page checks the saved trend again (`isGrowingRetention`), so a line that the summary marks can be `retained` and not `growing` there.
- The page was opened in a browser by hand (Chrome on macOS, light and dark): the four tabs, a row of Top functions with its callers, a comparison given with `--compare`, and a location shown in the bar. No test runs the page's own script against a real document; [test_report_standalone.js](../tests/client/test_report_standalone.js) runs the host on a stand-in page.
- In the page, **Other profile file…** reads a file that the user chooses, in the browser. There is no saved baseline and no **Save this run as a baseline**: `baselines` is null, and the page then says to use the file button.
- `report_page.html` is a build output in the repository. A change of the report sources needs `npm run build:report`; the test above fails until the file is built again. The wheel holds the file; the VSIX does not.
- `PMG_SUMMARY` is in the environment of the profiled program and of the processes it starts. A summary that fails prints one line, `[pmg] no summary of the run: ...`, and the exit status of the run is not changed.
- `pmg explain` fills no name from a finding, because it has none: `{name}`, `{call}`, `{use}` and `{func}` stay in the text, with a line that says so. It prints no default level, because a rule's level is set where the visitor reports the finding and is in no table; the levels are in [the rules reference](06-rules.md).
- The hook file was tried with `pre-commit try-repo` and `pre-commit run` (pre-commit through uvx, macOS) against a committed copy of this tree: pre-commit built and installed the package, and the hook passed on a warning by default and failed with `args: [--fail-on, warning]`. It was not tried from the GitHub address, which holds the file only after this change is pushed.
- No version is on PyPI or TestPyPI yet: when 1.11.1 was written, neither index had a project `python-memory-guardian`, and the upload workflow had never run. Its first run needs the [one-time setup](contributing/pypi.md#set-up-pypi-one-time) on both indexes and in the repository. It was checked with actionlint and zizmor, and its `build` steps were run by hand on macOS, where `publish_check.py` stopped for the placeholder that `LICENSE` had then; since 1.12.13 `LICENSE` names the copyright holder and the check passes.
- The upload workflow runs the wheel test and not the other suites. The runtime job of [validate.yml](../.github/workflows/validate.yml) builds the package (`npm run build:python`) and runs `wheel_test.py --with-lsp` after the VSIX check.
- The links on the PyPI page go to the tag `v<version>`, so the page of a build that has no such tag (a rehearsal on TestPyPI) has links that do not open. A link from the page to one of its own headings is left as written.
- PyPI has another project named `pmg`. It installs a module `pmg` and no command, so the two can be installed together; `pip install pmg` does not install this package.

**Checks:** [report_test.py](../tests/static/report_test.py) checks every line of the summary of a profile whose numbers are known, that an absent value is left out and never shown as zero, each note, the source text only while the file has the profiled hash (the hash of the profiler, for CRLF, a BOM and a declared encoding), a summary for every profile of the contract fixtures, the page (the profile text, freshness and baseline in it, a new nonce on every script element, no placeholder left, a hostile script name that cannot end the data element, no address of a network), the command (the default and a named profile, status 2 with one line for what is not a profile, `--html`, `-o`, `--compare`, `--open` with a stand-in browser), and real runs: the summary once on standard error after the profiler's last line with and without the guard, the same lines from `pmg report` afterwards, none with `PMG_SUMMARY=0` or from `pmg_profile.py` by its path, the hint from the folder of the start when the program changes folder, and one line when the summary fails. [test_report_standalone.js](../tests/client/test_report_standalone.js) checks that `report_page.html` is the build of the current sources, the host's answers (report, controls, neighbors, a location only when the profile recorded it, a baseline given, removed and chosen from a file, a file that is no profile), and that the two scripts of the built page run in order in a context with no Node global and deliver the report. [cli_test.py](../tests/static/cli_test.py) runs `python -m memory_guardian` from the checkout: the version, the usage and unknown commands, `check` against `pmg_check.py` for exit status 0, 1 and 2 and in the full format, the shape of every concise line and the hint that names `pmg explain`, that every rule has a `short` text of one line with no placeholder of the probe, that every finding of the rule fixtures gets a complete summary with the scope and subject of its message, `explain` for the list, a group, a code, a declared rule and an unknown code, that the suppression comment and policy entry it prints do silence the finding, `profile` with script arguments that look like profiler options, the script's exit status and the recorded command, `service-path`, `lsp` without its packages, and the import path that a profiled program sees with and without the profiler's folder on the path twice. [server_lifecycle_test.py](../tests/static/server_lifecycle_test.py) checks that `__version__` is the manifest version and that `pyproject.toml` holds no version of its own, and runs `publish_check.py` without a tag, with the tag of the version and with a wrong tag. [wheel_test.py](../tests/packaging/wheel_test.py) checks the built wheel (`npm run test:wheel` builds it first; not part of `npm test`). [`check_contents`](../tests/packaging/wheel_test.py#L76) requires that the archive holds exactly the `.py`, `.json` and `.html` files of the three folders and the two files that `pyproject.toml` names, no launcher, `_vendor.py`, `libs/` or compiled file, the `pmg` entry point, the manifest version, no required package, and the README as the page for PyPI with every link into the repository absolute at the tag of the version. [`Installed`](../tests/packaging/wheel_test.py#L110) makes a virtual environment with the `venv` module of the interpreter that runs the test and installs the wheel with `pip --no-index`, which fails if the package needs another package. The other checks compare each installed command with the same command from the checkout on that interpreter: [`check_install`](../tests/packaging/wheel_test.py#L148) (`pmg --version`, `python -m memory_guardian`, imports from `site-packages`, no server module loaded), [`check_static`](../tests/packaging/wheel_test.py#L168) (`pmg check` against `pmg_check.py` on the rule fixtures for exit status 0, 1 and 2 and in the full format; `pmg explain`; `pmg lsp` without the extra), [`check_profiler`](../tests/packaging/wheel_test.py#L236) (precise mode under the guard: the script's arguments and import path against plain `python`, the recorded command, user files, the launcher frames, and the call paths and truncated flags of memory held at exit against a run of `pmg_profile.py` from the checkout), [`check_service`](../tests/packaging/wheel_test.py#L296) (`pmg service-path` on `PYTHONPATH`, one profile per call) and, with `--with-lsp`, [`check_language_server`](../tests/packaging/wheel_test.py#L314) (the `lsp` extra from the package index, then a real LSP session). Each of these was seen to fail on a wheel built with one fault: the `sys.path` correction removed, a required package added, `_vendor.py` added, and `messages.json` left out. The page check was seen to fail on a wheel built without the link substitution. For 1.12.0 the test passed (35 checks, with `--with-lsp`; they include `--format full`, `pmg explain CODE`, the list of `pmg explain`, the page for PyPI, the summary that ends `pmg profile`, `pmg report` and its HTML page) on Python 3.9.6, 3.11.0, 3.13.0, 3.14.0 and free-threaded 3.13.3t, all on macOS ARM. The workflow runs it on Linux only, since the macOS and Windows jobs are switched off; no run of it in CI was observed, so the Windows branch of `pmg profile` is untested, and Docker was not available for the local Linux images.

#### Development mode

`./dev.sh` (Linux, macOS, Git Bash, WSL), `dev.cmd` (Windows) or `npm run dev` runs the set-up and build steps of this section in order, opens an Extension Development Host on the checkout, and rebuilds on change. With `--check` (`npm run dev:check`) it stops after the build and runs the linters and test suites. The [developer guide](contributing/development.md#one-command) is the user reference. Nothing here ships: `.vscodeignore` excludes `scripts/`, `dev.sh` and `dev.cmd`, and `package_test.py` fails if either file is in the VSIX.

**Trigger:** one of those commands in a shell. **Result:** `node_modules`, `src/python/libs`, `bin/guardian-server[.exe]`, `out/` and `dist/extension.js` are current; a development window is open; two watch processes and a file watcher run until Ctrl+C. For the check: one result line per suite and exit status 0 or 1.

| Responsibility | Files and symbols |
|---|---|
| Commands | [dev.sh](../dev.sh) and [dev.cmd](../dev.cmd): check for Node.js, then start the script with the arguments unchanged; [package.json](../package.json): `scripts.dev`, `scripts.dev:check` |
| Find the tools and stop with a reason | [dev.js](../scripts/dev.js): `findPython` (the candidates of [py.js](../scripts/py.js)), `firstLine` |
| Decide whether a set-up step is needed | `packagesInstalled` (each non-optional entry of `package-lock.json` against `node_modules/.package-lock.json`), `pythonPackagesVendored` (each pin of `requirements.txt` against a `dist-info` folder in `src/python/libs`) |
| Build the Rust server and place it | `buildRust`, `installServer` |
| Open the window | `code --extensionDevelopmentPath=<checkout> <folder>` through `run` |
| Rebuild on change and stop cleanly | `keepRunning` (TypeScript watch, `npm run bundle -- --watch`), the `fs.watch` block with `stamp`, `shutDown` |

**Important branches and limits**

- The two launcher files hold no step of their own, so the three systems cannot drift apart. `.gitattributes` gives `*.sh` files LF line ends and `*.cmd` files CRLF in every checkout; a shell script with CRLF stops at its first line in Git Bash, WSL and the Linux containers of `scripts/ci`.
- A folder argument is relative to where the command was typed (`INIT_CWD` under npm, else the working directory); the default folder is relative to the checkout.
- A set-up step is compared by content, not by file time: the project's own version in `package-lock.json` changes with every release and must not cause `npm ci`. `--fresh` runs both steps anyway.
- `installServer` replaces `bin/guardian-server` by a rename of a new file. A server that is running keeps the old file, and the next restart starts the new one. On Windows a running program cannot be replaced, so the old file is renamed aside first and removed at the next run.
- The bundle command is read from `scripts.bundle`, so watch mode and `npm run compile` build `dist/extension.js` with the same options. `tsc` watch reports type errors and writes `out/`, which the client tests read.
- The Rust watcher covers `src/rust/src`, `Cargo.toml` and `src/python/memory_guardian/messages.json` (the Rust server embeds the message texts at build time). `fs.watch` on macOS reported events for files that had not changed, so a build starts only when the time or size of one of those files differs (`stamp`).
- Neither watch process outlives the script. Both get a pipe as standard input: the bundler stops when it closes, and a line in front of `tsc` ends that process on the same event. This also holds when the script is killed.
- The script does not reload the development window or restart a server; it prints which command to run. A Python source change needs no build.
- `dev:check` runs `format:check`, `lint:client`, `lint:python` when Ruff is importable, `lint:rust` and the Rust-required parity test when `cargo` exists, `test:runtime` and `test:guard`. It goes on after a failure and lists every result. It is not the acceptance suite.

**Checks:** no test in the repository runs this script. It was run by hand on macOS (Node 22, VS Code 1.146): through `./dev.sh`, `npm run dev` and the script itself: a dry run with `--fresh`, a build without a window, watch mode with a stand-in for `code` (a TypeScript change rebuilt the bundle in under a second, a Rust change rebuilt the server once, Ctrl+C and a kill of the script left no process), the real `code` command in a separate profile, and `dev:check`. `npm ci`, the vendoring step, `dev.cmd`, Windows and Linux were not run.

[Back to navigation](#start-here)

#### Documentation site

Use `mkdocs serve` for a local preview or `mkdocs build --strict` for static output. A push to `main` publishes the checked site to GitHub Pages independently of the VSIX and Python wheel. See the [preview and publishing instructions](contributing/documentation.md).

| Responsibility | Files and symbols |
|---|---|
| Set navigation, Markdown handling, search, theme and exclusions | [mkdocs.yml](../mkdocs.yml), [documentation dependencies](../requirements-docs.txt) and [site styles](stylesheets/site.css) |
| Reuse the changelog and icon, resolve repository links | [docs_site.py](../scripts/docs_site.py), `on_files` and `on_page_markdown` |
| Check example diagnostics, policies, command coverage and extension settings | [check_docs.py](../scripts/check_docs.py) reads the Markdown against the Python analyzer, CLI and [manifest](../package.json) |
| Build and publish the site | [validate.yml](../.github/workflows/validate.yml) sets `PMG_DOCS_SITE_URL` from Pages on pushes to `main`. The `documentation` job uploads `.validation/docs-site/` and `publish-documentation` deploys that artifact to the `github-pages` environment. |

The `documentation` job checks examples, runs a strict build and verifies that the site has a nonempty `index.html`. Invalid site links and missing repository targets fail the build. Pull requests and manual runs skip upload and deployment. Local plans and notes stay outside the site.

## Developer reference

### Shared contracts and coordinated changes

Feature sections own their detailed code/test mappings. This table identifies the data and configuration shared across features; repeated references describe the same contract, not additional services.

| Contract | Producer / definition | Consumers |
|---|---|---|
| Commands and settings | [package.json](../package.json) | [extension.ts](../src/typescript/extension.ts), [profiling/controller.ts](../src/typescript/profiling/controller.ts), build/install scripts |
| Interpreter facts: `initializationOptions.profile` | [probe.py](../src/python/memory_guardian/probe.py) via `probeInterpreter` | Python/Rust initialization and message renderers |
| Diagnostic codes and text | [messages.json](../src/python/memory_guardian/messages.json), Python/Rust analyzers. `sized` and `neutral` are read by both servers; `short` only by the Python check command and `pmg explain` (the Rust server embeds the file and ignores the key) | LSP handlers, `ProfileView.adjust` and editor diagnostics; for `short`, the lines of `pmg check` |
| Project policy: the `.memory-guardian.json` format, `initializationOptions.policies` (`uri`, `path`, `text` per file), the `_policy` texts and `data.level_source` | [08-project-policy.md](08-project-policy.md); [language/policy.ts](../src/typescript/language/policy.ts): `readPolicies`; [messages.json](../src/python/memory_guardian/messages.json) | `load` in [rules/policy.py](../src/python/memory_guardian/rules/policy.py) and [policy.rs](../src/rust/src/policy.rs); [pmg_check.py](../src/python/pmg_check.py); [memory-guardian-policy.schema.json](../schemas/memory-guardian-policy.schema.json); `StaticDiagnostics.adjust` |
| [Profile schema 2/3](pmg-profile.schema.json), modes, timeline, `timeline_stacks`, measurements, legacy `profiler_mb` and stack `alloc_bytes`, `memory_stacks`, `largest_objects`, `tracemalloc_peak_mb`, `trace_function` and `run` | [pmg_profiler/report.py](../src/python/pmg_profiler/report.py#L8): `build_report` | [profile/types.ts](../src/typescript/profile/types.ts#L35): `Profile`; [profile/parse.ts](../src/typescript/profile/parse.ts#L7): `parseProfile`; editor, report and comparison models |
| Run summary `pmg-summary/1`: `.pmg/summary.json` beside a run's `.pmg/profile.json` | [summary/summary.ts](../src/typescript/summary/summary.ts): `buildSummary`, written by [`SummaryWriter.write`](../src/typescript/summary/writer.ts#L47); [pmg-summary.schema.json](pmg-summary.schema.json) | Scripts and agents outside the extension; [test_summary.js](../tests/client/test_summary.js) validates it against the schema |
| Baseline files: a profile plus a `baseline` block, in `.pmg/baselines/<name>.json` | [profiling/baselines.ts](../src/typescript/profiling/baselines.ts#L20): `saveBaseline` | [report/comparison.ts](../src/typescript/report/comparison.ts#L38): `ReportComparisons.compare`; [compare/compare.ts](../src/typescript/compare/compare.ts#L396): `baselineMeta` |
| Source identity: `file_hashes` and normalized text | [pmg_profiler/sources.py](../src/python/pmg_profiler/sources.py#L95): `text_hash`, verified source | [profile/index.ts](../src/typescript/profile/index.ts#L13): `textHash`/`ProfileIndex.state`; report navigation |
| Host/container paths | [container/paths.ts](../src/typescript/container/paths.ts), container settings | Probe/task argv, profile loader, source identity |
| Runtime retention: `leak_runs`, `held_by`, trends | [pmg_profiler/memory.py](../src/python/pmg_profiler/memory.py#L288): `leaks`; [pmg_profiler/retention.py](../src/python/pmg_profiler/retention.py#L162): `find_holders`; [pmg_profiler/report.py](../src/python/pmg_profiler/report.py#L8): `build_report` | `leakMessage` in [profile/labels.ts](../src/typescript/profile/labels.ts); `diagnose`/`recommendations` in [report/model/diagnosis.ts](../src/typescript/report/model/diagnosis.ts) |
| Webview `report` (including `baselines`, `compareWith`, `comparison`, `compareError`)/`clear`/`neighbors` and `ready`/`filter` (metric, thread, frames, inverted)/`open`/`neighbors`/`window`/`compare`/`compareFile`/`saveBaseline`/`phaseDepth`/`focus` messages; `report` also carries `phases`, `focus`, `allocAvailable`, `traceFunction` and `tracemallocPeakMb` | [report/view.ts](../src/typescript/report/view.ts) ↔ [report/webview.ts](../src/typescript/report/webview.ts); in the page of `pmg report`, [report/standalone.ts](../src/typescript/report/standalone.ts) is the host and takes no `saveBaseline` | [Report messages](../src/typescript/report/model/payload.ts#L40), [controls and recorded locations](../src/typescript/report/model/state.ts#L36) |

**Build and test dependencies**

- [generate-contracts.js](../scripts/generate-contracts.js) reads both schemas and checks the matching [manifest](../package.json) settings. It writes [`_contract.py`](../src/python/pmg_profiler/_contract.py) for the Python writer, [CLI](../src/python/pmg_profiler/cli.py#L20) and [service](../src/python/pmg_profiler/service.py#L33), and [`contracts.ts`](../src/typescript/contracts.ts) for the profile reader and summary builder. The [packaging test](../tests/packaging/package_test.py) requires the Python module. [`stageProfiler`](../src/typescript/container/staging.ts) copies it with the other profiler modules.
- [`contracts.js`](../scripts/contracts.js) compiles both schemas with Ajv 2020-12 in strict mode. [`test_contracts.js`](../tests/client/test_contracts.js) checks valid fixtures and malformed inputs against the schemas and parser. [`profile_contract_test.py`](../tests/profiler/profile_contract_test.py) checks field coverage, the writer version and the CLI and service modes. Its [function test](../tests/profiler/profile_contract_test.py#L196) checks that a 5 MB peak can coexist with a zero function `transient_peak_mb` and no such line field. [CI](../.github/workflows/validate.yml) runs `npm run check:contracts` to detect stale outputs. See [how to change a contract](contributing/changes.md#change-a-profile-or-summary-contract).

**When changing a contract**

- **Static rule or diagnostic wording:** coordinate Python/Rust rules, message keys/placeholders and parity fixtures. Python loads messages at import; Rust needs a rebuild.
- **Project policy format:** coordinate both loaders, the schema, the fixtures and the guide; the steps are in [developer setup](contributing/changes.md#change-the-project-policy-format). A new rule code needs an entry in the schema's list.
- **Interpreter facts:** coordinate the probe, initialization bridge, both server renderers and message placeholders. Missing sized facts select neutral wording; GIL facts also affect CPU-thread findings.
- **Profile fields or mode/schema names:** coordinate Python production, TypeScript types/validation, editor and report consumers. Schema 2 compatibility is explicit; validator rejection preserves the old profile. Timeline changes involve sampler/exit production, report bounds, validation and Overview rendering.
- **Retention criteria/advice:** coordinate produced evidence with both editor leak messages and report diagnosis/recommendations. These consumers have separate formatters.
- **Source identity:** coordinate Python and TypeScript hash algorithms. A normalization mismatch suppresses editor evidence and report navigation.
- **Paths:** update outbound mapping and every inbound profile path field. Missing outbound mappings error; unmatched inbound paths can prevent freshness matches.
- **Webview payloads:** update both message producers/consumers and extension validation together.
- **Run summary:** a field added to or renamed in the summary needs the same change in [pmg-summary.schema.json](pmg-summary.schema.json) (its top level rejects unknown sections). A profile field the summary copies keeps its value; consumers rely on that to trace numbers back to `profile.json`.
- **Commands/settings or packaging:** keep manifest IDs, registrations, argv and resource lookup paths consistent. The local installer derives version/output path from the manifest. The language servers report their own version at initialization: Rust uses `CARGO_PKG_VERSION` from [Cargo.toml](../src/rust/Cargo.toml) and Python uses `__version__` in [memory_guardian/__init__.py](../src/python/memory_guardian/__init__.py#L23), which the `LanguageServer` constructor in [memory_guardian/lsp.py](../src/python/memory_guardian/lsp.py#L30), `pmg --version` and the pip package read; neither reads `package.json`, so every change that ships raises all of them together with `package-lock.json` and names the first `CHANGELOG.md` section after the new number ([rule](contributing/updates.md#version-numbers)). [server_lifecycle_test.py](../tests/static/server_lifecycle_test.py) fails when they differ.
- **Task/report lifecycle:** review `showNextReport` set/clear paths; failed tasks or invalid loads can leave automatic opening pending for a later valid profile.

Shared messages, facts, path helpers and the profile model are intentional reuse. Separate Python/Rust analyzers and Python/TypeScript hash algorithms create coordination risks; parity and freshness checks exercise them. The pending-report flag is the specific lifecycle coupling identified in [Reports](#reports-and-source-navigation).

### Imports and process boundaries

Local imports are acyclic in this checkout. Runtime refresh/message loops are distinct from import cycles; some TypeScript imports are type-only and can be elided during compilation.

| Module | Local imports |
|---|---|
| [extension.ts](../src/typescript/extension.ts) | `language/client`, `language/interpreter`, `language/policy`, `profiling/controller` |
| [contracts.ts](../src/typescript/contracts.ts) | Generated constants with no local imports |
| [language/client.ts](../src/typescript/language/client.ts) | `language/policy`, `language/probe`, `language/serverOptions` |
| [language/probe.ts](../src/typescript/language/probe.ts) | `language/interpreter`, `container/paths`, `container/staging` |
| [language/serverOptions.ts](../src/typescript/language/serverOptions.ts) | `language/interpreter`, `container/staging` |
| [language/interpreter.ts](../src/typescript/language/interpreter.ts) | `container/paths`, `language/venv` |
| [language/venv.ts](../src/typescript/language/venv.ts), [language/policy.ts](../src/typescript/language/policy.ts) | No local imports |
| [container/paths.ts](../src/typescript/container/paths.ts) | No local imports (pure) |
| [container/staging.ts](../src/typescript/container/staging.ts) | `container/pmgFolder` |
| [container/pmgFolder.ts](../src/typescript/container/pmgFolder.ts) | No local imports |
| [profile/*.ts](../src/typescript/profile) | `allocation` imports `contracts`. Both `parse` and `types` import `contracts`, `allocation` and `memoryGuard`. `parse`, `index`, `metrics` and `labels` import `types`. `labels` also imports `metrics`. |
| [profiling/controller.ts](../src/typescript/profiling/controller.ts) | `container/paths`, `profile/index`, `profile/parse`, `profile/types`, `report/view`, `summary/writer`, `profiling/annotations`, `profiling/baselines`, `profiling/diagnostics`, `profiling/runner`, `profiling/summaryInputs` |
| [profiling/summaryInputs.ts](../src/typescript/profiling/summaryInputs.ts) | `profile/index` and `summary/summary` for types. Reads VS Code documents, diagnostics and closed files. |
| [profiling/runner.ts](../src/typescript/profiling/runner.ts) | `container/paths` (type only), `container/pmgFolder`, `container/staging`, `profiling/launch`, `profiling/runOptions` |
| [profiling/launch.ts](../src/typescript/profiling/launch.ts) | `container/paths`, `contracts` (types only). No VS Code, filesystem or subprocess dependency. |
| [profiling/annotations.ts](../src/typescript/profiling/annotations.ts) | `profile/index`, `profile/labels`, `profile/metrics`, `profile/types` |
| [profiling/diagnostics.ts](../src/typescript/profiling/diagnostics.ts) | `profile/index`, `profile/labels`, `profile/metrics`, `profile/types` |
| [profiling/baselines.ts](../src/typescript/profiling/baselines.ts) | `compare/compare`, `container/pmgFolder`, `profile/types` |
| [profiling/runOptions.ts](../src/typescript/profiling/runOptions.ts) | No local imports (pure) |
| [report/view.ts](../src/typescript/report/view.ts) | `compare/compare` and `profile/index` for types, `report/comparison`, `report/model/payload`, `report/model/state`, `report/webview` |
| [report/standalone.ts](../src/typescript/report/standalone.ts) | `compare/compare`, `contracts`, `profile/parse`, `report/model/payload`, `report/model/state`. No `vscode` and no Node module: [build-report.js](../scripts/build-report.js) bundles it for a browser, with a stub for the `crypto` import of `profile/index` and `process.platform` set to a constant |
| [report/comparison.ts](../src/typescript/report/comparison.ts) | `compare/compare`, `contracts`, `report/model/payload`, `profile/index` and `profile/types` for types |
| [report/model/*.ts](../src/typescript/report/model) | The models use `profile/types`. `diagnosis` and `overview` use `profile/metrics`. `phases` and `state` use `callTree`. `state` uses the `TimeWindow` type from `diagnosis`. `payload` combines these models with `profile/labels`, `profile/metrics` and types from `compare/compare` and `state`. |
| [report/webview.ts](../src/typescript/report/webview.ts) | No local imports |
| [compare/compare.ts](../src/typescript/compare/compare.ts) | `profile/*` (pure) |
| [summary/writer.ts](../src/typescript/summary/writer.ts) | `container/pmgFolder`, `profile/index` (type only), `summary/summary`. Uses Node timers and files without VS Code. |
| [summary/summary.ts](../src/typescript/summary/summary.ts) | `contracts`, `profile/*`, `report/model/diagnosis`, `report/model/phases`, `compare/compare` (type only) (pure) |
| [guardian_server.py](../src/python/guardian_server.py) | Launcher: `_vendor` first, then `memory_guardian.lsp.main`. Run by path, it has `src/python` first on `sys.path`, which is how it finds the package. |
| [pmg_check.py](../src/python/pmg_check.py) | Launcher: `memory_guardian.check.main`. It needs only the `memory_guardian` folder beside it. |
| [memory_guardian/](../src/python/memory_guardian) | The static analysis as one package with relative imports. [lsp.py](../src/python/memory_guardian/lsp.py) uses `probe`, `rules`, and `lsprotocol` and `pygls` from wherever they are importable. [check.py](../src/python/memory_guardian/check.py) uses `probe`, `rules` and `rules.analyze.split_lines`. [cli.py](../src/python/memory_guardian/cli.py) imports `check` or `lsp` only for the command that needs it, and starts `pmg_profile.py` as a process. [probe.py](../src/python/memory_guardian/probe.py) imports only the standard library, because the client also runs it as a script and stages it alone. `__init__.py` imports nothing, so the rules and the checker load no server package ([isolated import test](../tests/static/policy_test.py#L247)). |
| [memory_guardian/rules/](../src/python/memory_guardian/rules) | `analyze` uses `index`, `visitor`, `list_once`, `module_growth`, `messages`, `model`, `policy`, `positions` and `tables`. The three analysis passes share `model`, `syntax` and `tables`. `visitor` also uses `index`, `policy` and `threads`. `module_growth` also uses `index`. |
| [Rule helpers](../src/python/memory_guardian/rules/model.py) | `positions` uses `model`. `policy` uses `messages` and `model`. `threads` uses `index`, `syntax` and `tables`. `index` uses `syntax` and `tables`. `syntax` uses `tables`. The model uses only the standard library. |
| [pmg_profile.py](../src/python/pmg_profile.py) | `pmg_profiler.cli`, `.common`, `.runner`, `.session`; the guard relaunches this file, and `pmg profile` starts it. Before those imports it removes its own folder from the front of `sys.path` when that folder is on the path a second time. |
| [pmg_profiler/](../src/python/pmg_profiler) | The runner calls [`prepare_capture`](../src/python/pmg_profiler/backends.py#L77) before adding a script’s folder to `sys.path`. The `-m` path adds the current directory first to resolve the module. The capture factory imports `pmg_diagnostics` and the Memray adapter only when requested. |

The diagram shows the main profiler dependencies. The CLI and service hook share `session`. The [report builder](../src/python/pmg_profiler/report.py#L4) imports only the measurement types and generated schema constant. The sampler and `trace_function` still coordinate snapshots through the memory tracker’s `trace_lock` and window start time.

```mermaid
%%{init: {"fontFamily":"Arial, sans-serif","themeVariables":{"fontSize":"18px","fontFamily":"Arial, sans-serif"},"flowchart":{"curve":"linear","nodeSpacing":32,"rankSpacing":40,"diagramPadding":8,"padding":18,"subGraphTitleMargin":{"top":10,"bottom":24},"htmlLabels":false},"layout":"dagre","htmlLabels":false,"themeCSS":".node rect, .cluster rect { rx: 10px; ry: 10px; } .label, .nodeLabel, .edgeLabel, .cluster-label { letter-spacing: normal; word-spacing: normal; } .edgeLabel rect { stroke: currentColor !important; stroke-width: 1px !important; stroke-dasharray: none; opacity: 1 !important; fill-opacity: 1; rx: 4px; ry: 4px; }"}}%%
flowchart TD
    Entry("pmg_profile.py") -->|parse_args| Cli("cli")
    Entry -->|run| Runner("runner")
    Runner -->|guard mode| Guard("guard")
    Runner -->|load target| Target("target")
    Runner -->|prepare_capture| Backends("backends")
    Backends -->|Memray| Alloc("allocations")
    Backends -->|create profiler| Session("session")
    Service("service") -->|one call| Session
    Session -->|verify| Sources("sources")
    Session -->|build_report| Report("report")
    Session -->|sample| Sampler("sampler")
    Session -->|trace| Memory("memory")
    Sampler -->|observe| Memory
    Sampler -->|counters| Data("measurements")
    Memory -->|snapshots| Data
    Session -->|assemble| Data
    Report -->|inputs| Data
```

The session also owns `retention`, `trace_function`, `timeline`, `line_monitor` and `gc_recorder`. The sampler uses `system` for RSS and CPU clocks. `common` imports `SCHEMA` from `_contract` and provides `write_json_atomic`, `UserFiles`, `is_profiler_file`, `own_memory_paths` and the `register_entry_point` / `register_helper` hooks. `is_profiler_file` covers the `pmg_profiler` folder, `pmg_profile.py` and `pmg_diagnostics.py`, as written and with symbolic links resolved; `UserFiles` uses it, so none of them is user code. `own_memory_paths` covers only the package and `pmg_profile.py`: `memory.snapshot` checks it inline, without the disk read of the symbolic-link fallback, and passes over `pmg_diagnostics.py` frames. `pmg_diagnostics._location` still skips only its own file, so its call sites name the user's line.

The extension uses `vscode-languageclient` to communicate with the selected language server over stdio LSP (`textDocument/publishDiagnostics` carries findings), launches the probe/profiler as separate processes, reads persisted profile JSON and exchanges `postMessage` messages with the report webview. A configured container changes the probe/profiler process location. Runtime and build-time relationships are separated in the feature diagrams.

[Back to navigation](#start-here)

## Optional allocator capture and validation gates

`pmg_profiler.runner.run` executes compiled script code in a persistent target
`__main__` module, instead of a temporary runpy module. Late non-daemon workers
can resolve their classes for pickle until shutdown. The exit scan uses the same
target global dictionary, including after exceptions. `runtime_acceptance_test`
checks baseline equality for late workers and an explicitly joined variant in
all memory modes. This is an execution-preservation check, not a confirmed race.

`npm run lint` runs `scripts/check-format.js`, TypeScript/ESLint, Ruff and
Clippy checks. `eslint.config.mjs` and `pyproject.toml` define correctness rules
without a bulk style migration. Four static input fixtures have explicit Ruff
exceptions for intentional unresolved names or unused imports. Runtime source
and acceptance scripts are checked. Rust optional predicates use `is_some_and`
instead of equivalent `map_or(false, ...)` expressions to satisfy Clippy.
These targeted edits preserve the existing file layout. See
[developer checks](contributing/testing.md#lint-and-ci-jobs).

[`prepare_capture`](../src/python/pmg_profiler/backends.py#L77) uses sampled evidence by
default. With Memray selected, it creates an [`AllocationRecorder`](../src/python/pmg_profiler/allocations.py#L144).
[`Capture.report`](../src/python/pmg_profiler/backends.py#L62) reads the capture after it stops.
Each invocation uses unique artifact names to
preserve prior captures and prevent stale fork-file reuse. The recorder streams
request sites into bounded summaries with Python/native stacks, capture thread
IDs, process IDs, domain totals, outstanding blocks and hashed binary artifacts.
Individual event timestamps and complete native hooks remain unavailable.
The reader uses cached allocator IDs and aggregates domain/scope totals from sites once; overflow remains in totals with incomplete site coverage. `allocations._bound_site_bytes` then limits the stored sites of all capture files to `MAX_SITE_SUMMARY_BYTES` (4 MiB of JSON), below the guard reader limit `guard.MAX_REPORT_BYTES` (8 MiB), ranking sites across files by requested bytes and moving the smallest to their file's omitted totals (`test_site_summary_fits_the_guard_reader_limit`). Domain totals overlap; outstanding blocks do not establish leaks. The `system` allocation detail omits Python allocator interception and explicitly reports that coverage as unavailable. See
[allocator semantics](advanced/allocator-capture.md).

`allocations._site_source` excludes instrumentation before the target-root
check, including helpers outside that root. Package/virtual-environment frames
within a workspace remain external frames; a captured user caller can supply
call-site provenance. Helper paths include staged/symlink aliases and resolved
paths. Factory calls through instrumentation retain conservative profiler scope.

`src/typescript/profile/allocation.ts::validAllocationBackend` validates counts, source roles
and artifact metadata. `parseProfile` accepts this additive schema-3 field and
retains schema-2 compatibility. [`buildReportPayload`](../src/typescript/report/model/payload.ts#L40) forwards allocator evidence to the webview.
`buildSummary` preserves capture data and marks event coverage as partial. RSS
residuals remain separate. [`buildProfileLaunch`](../src/typescript/profiling/launch.ts#L47) forwards allocator and diagnostics
settings for local and container runs, and `stageProfiler` stages the profiler folder and diagnostics helper.
`remapProfileKeys` maps structured source and artifact paths without changing
capture commands or target argv.

`pmg_diagnostics._children` traverses builtin containers, instance dictionaries
and native slot descriptors without Python properties. `inspect_roots` bounds
visited and pending graph nodes and reports incomplete traversal. Collectibility
requires an actual cleanup/collection witness. Concurrency confirmation remains
a demonstrated logical lost update from cooperative events. Native data races
and arbitrary unannotated accesses remain unavailable. The runtime does not
infer generally safe structure replacements.

Tests: [allocation_backend_test.py](../tests/profiler/allocation_backend_test.py)
checks independent positive/fixed witnesses, native mappings, worker provenance,
exception capture and unavailable dependencies.
For live Memray captures, [allocation_events_workload.py](../tests/fixtures/profiler/allocation_events_workload.py#L102)
passes its source directory as a single string to [`AllocationRecorder`](../src/python/pmg_profiler/allocations.py#L159).
The [profile contract test](../tests/profiler/profile_contract_test.py) also checks the omitted counts
and byte totals when the summary budget excludes a site, even without Memray installed.
[test_allocation_model.js](../tests/client/test_allocation_model.js) rejects
invalid evidence. [diagnostics_test.py](../tests/profiler/diagnostics_test.py)
checks slot ownership, property safety and graph bounds, plus thread/process/task
fixtures. [test_container.js](../tests/client/test_container.js) checks nested
source/artifact mapping without mutation.

[validate.yml](../.github/workflows/validate.yml) defines Python 3.9/3.13 runtime
and package checks on Linux (the jobs for macOS, Windows and free-threaded 3.13t are switched off as
comment lines in the matrix, so no workflow checks those; the free-threaded RSS and GC limits stay in the tests) and a container job that runs [test_container.js](../tests/client/test_container.js)
against real Docker (`PMG_CONTAINER_TEST=docker`, temp project under `RUNNER_TEMP`). A separate Linux acceptance job
runs [acceptance_suite.py](../tests/acceptance/acceptance_suite.py) with `--gate regression` (failed, skipped or
unsupported cases block; documented-limit partials do not), then
[measure_overhead.py](../tests/acceptance/measure_overhead.py) as a non-blocking step, and uploads saved evidence. The workflow definition does not prove remote platform checks ran.
[package_test.py](../tests/packaging/package_test.py) checks the profiler folder, the rules package and the helper modules,
and invokes the extracted profiler. After it, the runtime job builds the pip package and runs [wheel_test.py](../tests/packaging/wheel_test.py) with `--with-lsp` on the job's Python. [Acceptance validation](contributing/acceptance.md)
explains serial overhead, preregistered budgets and incomplete observations.

## Planned, incomplete or unused capabilities

| Item | Source-grounded status |
|---|---|
| Automatic quick fixes or code actions | Diagnostic text recommends changes, but no code-action provider, `WorkspaceEdit`, or fix command is registered in `src/typescript`, `src/python`, or `src/rust/src`. |
| Automatic environment/interpreter discovery | **Partly implemented:** profiling a file finds the nearest `.venv` or `venv` up to its workspace folder (`findVirtualEnvPython`). The probe and the language server still use the setting or `python3`/`python`; the VS Code Python extension is not queried. |
| General native heap/object attribution | Optional Memray capture supplies bounded native request stacks and artifacts. Complete native hooks, object identity, per-event timestamps and native memory-weighted explorer navigation remain incomplete. See [allocator capture](advanced/allocator-capture.md). |
| Memory budgets; `summary.json` from the command line | Runs can be compared in the report's Compare tab, also in the page of `pmg report --html --compare`, and each profiling run in the editor writes `.pmg/summary.json` (see [Run summary](#run-summary)). `pmg profile` prints a text summary, but no command writes `summary.json` and no option fails a run on a budget. These are roadmap items. |
| First release on PyPI | On hold. `.github/workflows/publish-python.yml` uploads on a tag `v<version>`, has not run, and is in `.gitignore` until the first release. The name `python-memory-guardian` is free and not registered; the publishers on PyPI and TestPyPI and the two GitHub environments are still to do. |
| Policy in `pyproject.toml` | The pip package reads only `.memory-guardian.json`, as the servers and the client do. No code reads a `[tool.*]` table. |
| Service profiling beyond one call | Service mode profiles each call of a named function. Not built: memory growth across calls, one labelled file per worker process with a fork-safe sampler, an editor command that imports a folder of profiles and maps each service to its repository, and one view of all services in a run. |
| Deferred static rules | A query inside a loop (N+1), `json.load` of a whole file, catastrophic regex backtracking, an executor without `with`, and a loop over NumPy values. Each needs a more reliable signal than one syntax pattern, because prototypes gave mostly intended uses, no hits or weak evidence. |
| General task provider | `package.json` declares the `pmg-profile` task type and `runProfiler` creates a task, but no `registerTaskProvider` implementation exists. |

### Planned completion criteria

These criteria describe proposed work, not current app behavior. The current Stack Explorer weights sampled Python call stacks by time. Precise memory evidence is attributed to lines, and native timing is estimated at a Python call site; the sampled backend does not unwind C/C++ stacks or attribute native heap allocations. The optional Memray backend captures allocator request stacks with partial native coverage.

| Planned capability | Completion criterion | Reference |
|---|---|---|
| Memory-weighted stack graph | **Implemented:** Memory at peak snapshot and Memory held at exit measures, with peak capture. Remaining: a Memory diagnosis card opens its allocation stacks in the Stack Explorer. | Memray's default flame graph shows memory alive at peak; `--leaks` shows memory never freed. |
| Inverted (callers-first) view | **Implemented** as the Stack Explorer's Direction control (bottom-up), for time and memory measures; tests check that its top level equals Top functions' self values. | Memray `--inverted`. |
| Time-window memory analysis | **Implemented** for line-level retention: dragging on the Overview memory chart narrows Memory diagnosis to the window, and the Phases card does the same for one phase, which it finds from the main thread's stack over time. Remaining: windowed memory stacks, which would need allocation stacks from more than the peak and exit snapshots. | Memray `--temporal` flame graphs with time sliders. |
| Allocator-aware RSS guidance | Where fast-mode RSS evidence is shown, explain that RSS grows where memory is first written and stays high while pymalloc arenas still hold any live object, and point to precise mode, which tracks Python objects directly. Do not offer `PYTHONMALLOC=malloc`: measured on macOS/CPython 3.13 it was about 33% slower on small objects and returned none of their memory after a full free, while pymalloc returned almost all of it. | Memray's notes on pymalloc and resident vs heap memory. Memray's `PYTHONMALLOC=malloc` advice is about what Memray's allocator hooks can observe, which does not apply to `tracemalloc`. |
| Memory budgets for tests and CI | A test or CLI option fails a run whose peak or retained memory exceeds a stated budget, reporting the measurement method and the top allocation sites. It builds on the machine-readable report below. | `pytest-memray` with `@pytest.mark.limit_memory(...)`. |
| Native C-extension visibility | **Implemented, library-agnostic:** a run-level, uncertain RSS residual (RSS growth beyond traced growth and `tracemalloc`'s own bookkeeping, shown only when it clears twice the bookkeeping plus the snapshot memory that RSS kept; no per-line or per-function native value) and largest live objects sized by `sys.getsizeof`. **Not adopting Memray as a backend:** on `examples/profiling-workloads` it reported 1,073.8 MB for an 8 MB PyArrow array (mimalloc reserves a 1 GiB region and Memray counts the reservation), attributed 1,555.8 MB of Polars memory to no stack (native worker threads), peaked at 1.42 GB and 1.60 GB against 360 MB and 406 MB of RSS, and runs only on Linux and macOS. Per-library counters (such as `pyarrow.total_allocated_bytes()`) are exact but do not scale across libraries and were not added. Remaining: native call stacks. | Memray `run --native`. |
| Cross-run diffing | **Implemented:** Save Profile as Baseline and the Compare tab: functions matched by file and name, lines by hash, signature or offset, per-function and per-line time and memory deltas, memory stacks by allocating function, run-to-run variation thresholds, context for a moved peak, and environment and argument warnings. Remaining: compare time stacks (call paths), and compare runs whose script moved to another file. | |
| Agent-ready telemetry | **Implemented in the editor:** each profiling run writes `.pmg/summary.json` (`pmg-summary/1`, [schema](pmg-summary.schema.json)) with evidence, static findings for open files, source identity, measurement method and limits, a comparison when a baseline is selected, and next steps. Remaining: `summary.json` from the command line for CI. `pmg profile` and `pmg report` give a text summary and the HTML report outside VS Code, and no machine-readable summary. | |
| End-to-end verification | Move from a finding to a candidate fix and a repeat run in VS Code, with a comparison showing whether retention improved under the same workload. The comparison exists (Compare tab); the step from a finding to a fix does not. | |

[Memray](https://github.com/bloomberg/memray) is a reference for several of these items. It traces every allocation and measures memory only, on Linux and macOS; this extension samples time and memory, works in the editor alongside static analysis, and runs on Windows too. Ideas are adopted only where they fit that design, and their implementation here is independent.

The intended priority is memory-stack attribution and leak diagnosis (memory-weighted stacks, allocator-aware guidance), then interactive exploration (inverted view, time windows), native visibility, cross-run diffing with memory budgets, and telemetry. New measurements should expose their source and limits so sampled or inferred data is not presented as proof of ownership or causality.

## Verification and limits

This map describes the current `package.json`, `src/typescript`, `src/python`, `src/rust/src`, shared messages and test entry points. Feature tables identify relevant checks; their presence does not establish full UI coverage.

- Rust startup requires `bin/guardian-server[.exe]`. The build output is under `src/rust/target/release` and requires placement at the installed lookup path. Parity tests can exercise the release binary directly.
- Container tests simulate an exec prefix and mapped paths; they do not start Docker.
- UI flows are supported by source inspection and model/entry/lifecycle tests, rather than an automated VS Code-host integration run.
- Local file/heading links, Mermaid block structure, edge labels and styling JSON were checked. Mermaid 11.17.2 parsed all 21 diagrams. In headless Chrome the static diagnostics diagram measured about 691 px wide and the run summary diagram about 684 px. Neither had overlapping nodes or edge labels. Earlier layout checks covered 16 diagrams at 720 px and 480 px and "Save a baseline and compare" at 720 px. In those checks, all fit a 720 px column at 18 px type except the system overview (727 px wide, about 17.8 px). In the 480 px check the smallest scaled type was about 12 px in the overview and at least 13.7 px elsewhere. Edge-label bounds were checked against each other and against nodes, with no overlaps detected; rounded corners, bordered arrow labels and the decision diamonds were inspected in rendered screenshots. The unspecified Markdown viewer may use a different Mermaid version or override styling.

[Back to navigation](#start-here)
