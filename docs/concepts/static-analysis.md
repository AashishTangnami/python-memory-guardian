# Static analysis

## How it works

1. At start, the client runs `probe.py` with your Python interpreter.
2. The probe measures facts on that interpreter: object sizes, the GIL state, and the memory allocator.
3. The client starts the language server and gives it these facts.
4. When you open or change a Python file, the server reads the file as a syntax tree.
5. The server applies its rules and sends warnings to the editor.

The facts make the messages specific. For example, a message gives the size of a dictionary on your Python version, not a general value. If the probe fails, the messages use general text.

## Rules

PMG has 38 rule codes in 13 groups. The [rules reference](../06-rules.md) lists each code, its trigger, and how to stop one warning.

A rule gives a warning only when its pattern is clear. For example, `memory-swell.list-once` gives no warning if the code uses `len()` on the list. It also gives no warning if the code gets an item by index or uses the list two times. In these cases a one-pass iterator may change the result.

## Two language servers

PMG has two language servers with the same rules:

- **Python server.** It needs Python 3.9 or later on the computer with the editor. The `memory_guardian.rules` package uses `ast` to check the source. The server converts the results to the Language Server Protocol (LSP) format.
- **Rust server.** It uses tree-sitter. It does not need Python.

The setting `pythonMemoryGuardian.backend` selects the server. Both servers use the same message file, `src/python/memory_guardian/messages.json`. A parity test sends the same files to both servers. The test fails if one server gives a different code, range, severity or message.

The two parsers do not give the same tree for the same text. The Rust server adjusts three items, so that it reads the text as the Python server does:

- **Parentheses.** tree-sitter keeps a node for each pair of parentheses that has no effect. `ast` does not. The Rust server ignores these nodes.
- **Line ends.** A carriage return without a line feed is a line end for `ast`. tree-sitter does not accept it as a line end. The Rust server changes it to a line feed before the parse.
- **Depth.** Each server calls itself one time for each level of the syntax tree. The Rust server does not analyze a tree that has more than 400 levels, and its threads have a stack of 16 MB. The Python server stops at the recursion limit of its interpreter, which is near that depth. A file that is too deep gets no warnings. The server continues to operate.

## Project policy

A project can have a policy file, `.memory-guardian.json`. The [project policy guide](../08-project-policy.md) gives its format.

1. At start, the client finds each policy file in the workspace folders.
2. The client gives the text of each file to the server, together with the folder of the file.
3. For each Python file, the server uses the policy of the nearest folder above that file.
4. The server runs its rules, then it applies the policy to each finding.

A policy can do four things:

- It can set the level of a rule or a group of rules, or stop the rule.
- It can limit suppression comments. It can make a reason necessary, and it can prevent the suppression of a rule.
- It can add names from the project to two rules: calls that block, and queue classes that have no size limit.
- It can declare rules for calls: a call that the project does not permit, or a call that must pass specified keyword arguments.

The server applies levels and suppression after the rules run. Thus these two parts cannot change what a rule finds. The server examines the name lists and the declared rules at each call in the source.

Each warning tells the client the source of its level: the default, or the policy. A profile does not change a level that the policy set.

If an entry in a policy file is incorrect, the server ignores that entry and shows a message that lists each problem. The other entries stay in effect. A policy file cannot stop the server.

A policy changes only how the server treats the syntax of one file. It cannot give the server data about types or about other files.

The command `pmg_check.py` calls the same `rules.analyze` function as the Python server. In the pip package, the command is `pmg check`. It uses the Python standard library. It prints one short line for each result, or the full message, or JSON, and sets an exit status. Without a path, [`pmg check`](../reference/cli/check.md) examines the current folder. Its last line gives the result. [`pmg explain`](../reference/cli/explain.md) prints the full advice for a rule code.
