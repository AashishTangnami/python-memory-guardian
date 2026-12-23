//! Rule tables, shared in meaning with src/python/rules/tables.py.
// ---------------------------------------------------------------- rule tables (= rules/tables.py)
pub(crate) const PANDAS_LOADERS: &[&str] = &["read_csv", "read_json", "read_table", "read_sql",
    "read_sql_query", "read_sql_table", "read_excel", "read_fwf"];
pub(crate) const LINK_ATTRS: &[&str] = &["parent", "prev", "previous", "next", "left", "right", "sibling",
    "owner", "back", "peer", "twin", "partner", "container", "root"];
pub(crate) const WEAKREF_CALLS: &[&str] = &["ref", "proxy", "WeakValueDictionary", "WeakKeyDictionary", "WeakSet"];
pub(crate) const LITERALS: &[&str] = &["none", "integer", "float", "string", "concatenated_string", "true", "false"];
pub(crate) const BLOCKING_CALLS: &[&str] = &["time.sleep", "requests.get", "requests.post", "requests.put",
    "requests.patch", "requests.delete", "requests.head", "requests.request",
    "urllib.request.urlopen", "subprocess.run", "subprocess.call", "subprocess.check_call",
    "subprocess.check_output", "socket.create_connection"];
pub(crate) const AGGREGATORS: &[&str] = &["sum", "any", "all", "min", "max"];
// Streams, for ram-fragmentation.append (= rules/tables.py).
pub(crate) const STREAM_CALLS: &[&str] = &["open", "io.open", "gzip.open", "bz2.open", "lzma.open",
    "codecs.open", "csv.reader", "csv.DictReader", "fileinput.input", "ijson.items"];
pub(crate) const STREAM_METHODS: &[&str] = &["open", "execute", "fetchall", "fetchmany", "iterrows",
    "itertuples", "readlines", "iter_lines", "iter_rows", "aiter_lines", "iter_content", "iter_batches",
    "toLocalIterator", "to_pylist", "scalars", "mappings", "yield_per", "paginate"];
pub(crate) const ROW_READS: &[&str] = &["readline", "fetchone", "fetchmany"];
pub(crate) const ITEM_WRAPPERS: &[&str] = &["enumerate", "zip", "reversed", "iter", "map", "filter", "sorted",
    "tqdm", "tqdm.tqdm", "itertools.islice", "list", "tuple", "chain", "itertools.chain"];
pub(crate) const THREAD_CTORS: &[&str] = &["threading.Thread"];
pub(crate) const EXECUTOR_CTORS: &[&str] = &["concurrent.futures.ThreadPoolExecutor",
    "multiprocessing.pool.ThreadPool", "multiprocessing.dummy.Pool"];
pub(crate) const EXECUTOR_METHODS: &[&str] = &["submit", "map", "apply", "apply_async", "imap",
    "imap_unordered", "starmap"];
pub(crate) const IO_PREFIXES: &[&str] = &["requests.", "urllib.", "http.", "socket.", "subprocess.", "httpx.",
    "boto3.", "ftplib.", "smtplib.", "sqlite3.", "psycopg2.", "pymysql.", "shutil."];
pub(crate) const IO_NAMES: &[&str] = &["open", "input", "time.sleep"];
pub(crate) const IO_ATTRS: &[&str] = &["read", "readline", "readlines", "write", "writelines", "recv",
    "recv_into", "send", "sendall", "connect", "execute", "executemany", "fetchone", "fetchmany",
    "fetchall", "commit", "urlopen", "read_text", "read_bytes", "write_text", "write_bytes",
    "download_file", "upload_file", "get_object", "put_object"];
pub(crate) const NATIVE_PREFIXES: &[&str] = &["numpy.", "polars.", "pyarrow.", "hashlib.", "zlib.", "bz2.",
    "lzma.", "duckdb.", "scipy.", "numexpr."];
pub(crate) const SLOTS_EXEMPT_BASES: &[&str] = &["NamedTuple", "Enum", "IntEnum", "StrEnum", "Flag",
    "IntFlag", "TypedDict", "Protocol", "Exception", "BaseException"];
pub(crate) const COMPREHENSIONS: &[&str] = &["list_comprehension", "set_comprehension",
    "dictionary_comprehension", "generator_expression"];
pub(crate) const QUEUE_CTORS: &[&str] = &["queue.Queue", "queue.LifoQueue", "queue.PriorityQueue",
    "asyncio.Queue", "asyncio.LifoQueue", "asyncio.PriorityQueue", "multiprocessing.Queue",
    "multiprocessing.JoinableQueue"];
pub(crate) const START_METHOD_CALLS: &[&str] = &["multiprocessing.set_start_method", "multiprocessing.get_context"];
pub(crate) const CONCAT_SEQUENCE_CALLS: &[&str] = &["pandas.concat", "numpy.concatenate", "numpy.vstack",
    "numpy.hstack"];
pub(crate) const CONCAT_FIRST_ARG_CALLS: &[&str] = &["numpy.append"];
pub(crate) const STORE_METHODS: &[&str] = &["append", "appendleft", "add"];

// Performance and data-engineering rules (= rules/tables.py).
pub(crate) const HTTP_CALLS: &[&str] = &["requests.get", "requests.post", "requests.put", "requests.patch",
    "requests.delete", "requests.head", "requests.options", "requests.request"];
pub(crate) const CLIENT_CTORS: &[&str] = &["sqlalchemy.create_engine", "boto3.client", "boto3.resource",
    "requests.Session", "httpx.Client", "httpx.AsyncClient", "pymongo.MongoClient",
    "azure.storage.blob.BlobServiceClient", "azure.storage.blob.BlobServiceClient.from_connection_string"];
pub(crate) const SPARK_UDF: &str = "pyspark.sql.functions.udf";
pub(crate) const STRPTIME: &str = "datetime.datetime.strptime";
pub(crate) const GROW_METHODS: &[&str] = &["append", "appendleft", "add", "update", "extend", "extendleft",
    "setdefault", "insert"];
pub(crate) const SHRINK_METHODS: &[&str] = &["pop", "popleft", "popitem", "clear", "remove", "discard"];
pub(crate) const EMPTY_CONTAINER_CALLS: &[&str] = &["list", "dict", "set", "collections.OrderedDict",
    "collections.deque", "collections.defaultdict"];
// Evidence strength and fix safety of every rule code, for the diagnostic `data` payload
// (docs/06-rules.md); the meaning of each value is in src/python/rules/tables.py.
pub(crate) const RULE_TRAITS: &[(&str, &str, &str)] = &[
    ("heap-inflation", "syntactic", "manual"),
    ("pointer-chasing", "syntactic", "manual"),
    ("cyclic-reference", "structural", "manual"),
    ("gc-cycle-risk", "structural", "manual"),
    ("ram-fragmentation.append", "structural", "manual"),
    ("ram-fragmentation.no-slots", "structural", "maybe-incorrect"),
    ("text-inflation.concat", "structural", "maybe-incorrect"),
    ("text-inflation.whole-file", "syntactic", "maybe-incorrect"),
    ("memory-swell.list-arg", "syntactic", "maybe-incorrect"),
    ("memory-swell.list-copy", "syntactic", "maybe-incorrect"),
    ("memory-swell.list-once", "structural", "maybe-incorrect"),
    ("memory-swell.method-cache", "structural", "manual"),
    ("memory-swell.unbounded-cache", "syntactic", "manual"),
    ("memory-swell.deepcopy-loop", "structural", "manual"),
    ("memory-swell.recompile-loop", "structural", "maybe-incorrect"),
    ("memory-swell.setdefault-loop", "structural", "maybe-incorrect"),
    ("memory-swell.list-extend-loop", "structural", "maybe-incorrect"),
    ("memory-swell.concat-loop", "structural", "maybe-incorrect"),
    ("memory-swell.unbounded-queue", "syntactic", "manual"),
    ("memory-swell.fork-start-method", "syntactic", "manual"),
    ("task-retention.asyncio-task", "syntactic", "maybe-incorrect"),
    ("frame-retention.stored-exception", "structural", "manual"),
    ("resource-leak.file-handle", "structural", "maybe-incorrect"),
    ("single-thread-stall.async-blocking", "structural", "maybe-incorrect"),
    ("single-thread-stall.list-membership", "structural", "maybe-incorrect"),
    ("single-thread-stall.cpu-thread", "structural", "manual"),
    ("cpu-bound.pandas-iterrows", "syntactic", "manual"),
    ("cpu-bound.pandas-apply-rows", "syntactic", "manual"),
    ("cpu-bound.polars-map-elements", "syntactic", "manual"),
    ("cpu-bound.spark-python-udf", "syntactic", "manual"),
    ("cpu-bound.strptime-loop", "structural", "manual"),
    ("memory-swell.spark-to-pandas", "syntactic", "manual"),
    ("memory-swell.to-dict-records", "syntactic", "manual"),
    ("memory-swell.module-growth", "structural", "manual"),
    ("memory-swell.mutable-default", "structural", "maybe-incorrect"),
    ("text-inflation.whole-object", "syntactic", "manual"),
    ("io-wait.http-no-timeout", "syntactic", "maybe-incorrect"),
    ("io-wait.client-in-loop", "structural", "maybe-incorrect"),
];
// A code that is missing above still gets a payload, with the weaker claim in both fields.
pub(crate) const DEFAULT_TRAITS: (&str, &str) = ("syntactic", "manual");

// Methods that change the collection they are called on: a loop that calls one needs a copy to walk.
pub(crate) const SNAPSHOT_MUTATORS: &[&str] = &[
    "add", "append", "appendleft", "clear", "difference_update", "discard", "extend", "extendleft", "insert", "intersection_update",
    "move_to_end", "pop", "popitem", "popleft", "remove", "reverse", "rotate", "setdefault", "sort", "symmetric_difference_update", "update",
];

// Method names that start with one of these change their object, such as `graph.remove_node`.
pub(crate) const MUTATOR_PREFIXES: &[&str] = &["add_", "delete_", "remove_"];

// Methods whose result is the collection itself, or a live view of a part of it.
pub(crate) const VIEW_METHODS: &[&str] = &["get", "items", "keys", "values"];

// Builtins that walk their first argument while the loop runs.
pub(crate) const ITERATOR_WRAPPERS: &[&str] = &["enumerate", "iter", "reversed"];

// Builtins that return a namespace, which the loop may change under any name.
pub(crate) const NAMESPACE_CALLS: &[&str] = &["globals", "locals", "vars"];

// Builtins that cannot change a collection handed to them.
pub(crate) const PURE_BUILTINS: &[&str] = &["bool", "float", "format", "int", "isinstance", "len", "print", "repr", "str"];

// A list of this many constants or fewer, that nothing adds to, is not worth a set.
pub(crate) const SHORT_LIST: usize = 10;
