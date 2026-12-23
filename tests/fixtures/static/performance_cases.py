"""Performance and data-engineering rules. A line with an expect comment must give exactly that code,
and every other line must give nothing (parity_test.py checks both servers against these markers)."""
import datetime
from collections import defaultdict, deque

import boto3
import pandas as pd
import requests
from pyspark.sql import functions as F
from pyspark.sql.functions import udf
from sqlalchemy import create_engine

# ---- memory-swell.module-growth
TASKS = {}  # expect: memory-swell.module-growth
EVENTS: list = []  # expect: memory-swell.module-growth
SEEN = set()  # expect: memory-swell.module-growth
WINDOW = deque()  # expect: memory-swell.module-growth
GROUPS = defaultdict(list)  # expect: memory-swell.module-growth
BOUNDED = deque(maxlen=100)
REGISTRY = {}
CLEARED = []
DELETED = {}
ONLY_AT_IMPORT = []
ONLY_AT_IMPORT.append(1)
SHADOWED = []
RESET = []
SEEDED = [0]
TWICE = []
TWICE = []


def track(task_id, status):
    TASKS[task_id] = status
    EVENTS.append(status)
    SEEN.add(task_id)
    BOUNDED.append(task_id)
    WINDOW.append(task_id)
    GROUPS[status] = task_id
    SEEDED.append(task_id)
    TWICE.append(task_id)


def register(name, handler):
    REGISTRY[name] = handler


def unregister(name):
    REGISTRY.pop(name, None)


def drain(key):
    CLEARED.append(key)
    CLEARED.clear()
    DELETED[key] = 1
    del DELETED[key]


def shadow(SHADOWED):
    SHADOWED.append(1)


def reset():
    global RESET
    RESET.append(1)
    RESET = []


# ---- memory-swell.mutable-default
def collect(row, acc=[]):  # expect: memory-swell.mutable-default
    acc.append(row)
    return acc


def merge(update, *, into={}):  # expect: memory-swell.mutable-default
    into.update(update)
    return into


def extend(rows, acc=list()):  # expect: memory-swell.mutable-default
    acc += rows
    return acc


def keyed(key, value, cache={}):  # expect: memory-swell.mutable-default
    cache[key] = value
    return cache


def read_only(row, defaults={}):
    return {**defaults, **row}


def copied(row, acc=[]):
    acc = list(acc)
    acc.append(row)
    return acc


def none_default(row, acc=None):
    acc = [] if acc is None else acc
    acc.append(row)
    return acc


# ---- cpu-bound.pandas-*, polars, Spark, to_dict
def frame_rules(df, sdf, lf):
    for _, row in df.iterrows():  # expect: cpu-bound.pandas-iterrows
        print(row)
    for row in df.itertuples():
        print(row)
    totals = df.apply(sum, axis=1)  # expect: cpu-bound.pandas-apply-rows
    named = df.apply(len, axis="columns")  # expect: cpu-bound.pandas-apply-rows
    per_column = df.apply(sum)
    explicit = df.apply(sum, axis=0)
    flag = df.apply(sum, axis=True)
    doubled = lf.map_elements(lambda x: x * 2)  # expect: cpu-bound.polars-map-elements
    local = sdf.toPandas()  # expect: memory-swell.spark-to-pandas
    sample = sdf.limit(100).toPandas()
    records = df.to_dict("records")  # expect: memory-swell.to-dict-records
    by_orient = df.to_dict(orient="records")  # expect: memory-swell.to-dict-records
    plain = df.to_dict()
    listed = df.to_dict(orient="list")
    frame = pd.DataFrame({"a": [1]})
    return totals, named, per_column, explicit, flag, doubled, local, sample, records, by_orient, plain, listed, frame


@udf("int")  # expect: cpu-bound.spark-python-udf
def length(value):
    return len(value)


@udf  # expect: cpu-bound.spark-python-udf
def upper(value):
    return value.upper()


squared = F.udf(lambda x: x * x, "int")  # expect: cpu-bound.spark-python-udf
vectorized = F.pandas_udf(lambda s: s * 2, "int")


# ---- cpu-bound.strptime-loop
def parse(values):
    parsed = []
    for text in values:
        parsed.append(datetime.datetime.strptime(text, "%Y-%m-%d"))  # expect: cpu-bound.strptime-loop
    stamps = [datetime.datetime.strptime(v, "%H") for v in values]  # expect: cpu-bound.strptime-loop
    once = datetime.datetime.strptime(values[0], "%Y")
    return parsed, stamps, once


# ---- io-wait.http-no-timeout
def fetch(url, options):
    a = requests.get(url)  # expect: io-wait.http-no-timeout
    b = requests.post(url, json={})  # expect: io-wait.http-no-timeout
    c = requests.request("GET", url)  # expect: io-wait.http-no-timeout
    d = requests.get(url, timeout=10)
    e = requests.get(url, **options)
    return a, b, c, d, e


# ---- io-wait.client-in-loop
def per_item(items):
    for item in items:
        engine = create_engine(item)  # expect: io-wait.client-in-loop
        s3 = boto3.client("s3")  # expect: io-wait.client-in-loop
        session = requests.Session()  # expect: io-wait.client-in-loop
        print(engine, s3, session)
    shared = boto3.client("s3")
    return shared


# ---- text-inflation.whole-object
def download(s3, blob, stream, key):
    body = s3.get_object(Bucket="b", Key=key)["Body"].read()  # expect: text-inflation.whole-object
    data = blob.download_blob().readall()  # expect: text-inflation.whole-object
    part = stream.read(1024)
    head = s3.get_object(Bucket="b", Key=key)["Body"].read(64)
    return body, data, part, head


class Reader:
    def everything(self):
        return self.readall()
