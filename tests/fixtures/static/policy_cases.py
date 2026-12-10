"""Cases for a project policy (policy_cases.policy.json): levels, suppression, name lists, declared rules.

A `# next:` comment lists what the following line must report, as `code level` and, when the policy
rejects a suppression comment, the reason (`needs-reason` or `forbidden`). Several findings are
separated by `;`. A line with no `# next:` comment before it must report nothing.
"""
import asyncio
import functools
import queue
from typing import Annotated

import requests
import requests as rq
from requests import get as fetch

from mycorp import db
from mycorp.http import fetch_page
from mycorp.queues import WorkQueue


# Levels: an exact code wins over its group; a rule the policy does not name keeps its default.
def levels(cur, xs, out):
    # next: heap-inflation error
    rows = cur.fetchall()
    out.append(sum([x * 2 for x in xs]))
    # next: memory-swell.list-copy hint
    for x in list(xs):
        out.append(x)
    return rows


# next: memory-swell.unbounded-queue warning
pending = queue.Queue()


async def work():
    return 1


async def spawn():
    # next: task-retention.asyncio-task warning
    asyncio.create_task(work())


# Suppression: this policy requires a reason and does not allow `heap-inflation` to be ignored.
def suppression(cur, xs, out):
    # next: memory-swell.list-copy hint needs-reason
    for x in list(xs):  # memory-guardian: ignore
        out.append(x)
    for x in list(xs):  # memory-guardian: ignore ten items at most
        out.append(x)
    for x in list(xs):  # memory-guardian: ignore[memory-swell.list-copy] ten items at most
        out.append(x)
    for x in list(xs):  # memory-guardian: ignore[memory-swell] ten items at most
        out.append(x)
    for x in list(xs):  # memory-guardian: ignore[ heap-inflation , memory-swell.list-copy ]   ten items at most
        out.append(x)
    # next: memory-swell.list-copy hint
    for x in list(xs):  # memory-guardian: ignore[heap-inflation] another rule
        out.append(x)
    # next: memory-swell.list-copy hint
    for x in list(xs):  # memory-guardian: ignore[heap-inflation] the first marker decides, not memory-guardian: ignore
        out.append(x)
    # next: memory-swell.list-copy hint
    for x in list(xs):  # memory-guardian: ignore[] no rule named
        out.append(x)
    # next: memory-swell.list-copy hint needs-reason
    for x in list(xs):  # memory-guardian: ignore[memory-swell.list-copy]
        out.append(x)
    # next: memory-swell.list-copy hint needs-reason
    for x in list(xs):  # memory-guardian: ignore[memory-swell.list-copy
        out.append(x)
    # next: heap-inflation error forbidden
    rows = cur.fetchall()  # memory-guardian: ignore[heap-inflation] the cursor is small
    # next: heap-inflation error forbidden
    more = cur.fetchall()  # memory-guardian: ignore
    # next: heap-inflation error forbidden
    for row in list(cur.fetchall()):  # memory-guardian: ignore[memory-swell.list-copy, heap-inflation] both named
        out.append(row)
    return rows, more


# Name lists: the policy adds a blocking call and a queue type of this project.
async def handler(url):
    # next: single-thread-stall.async-blocking warning
    page = fetch_page(url)
    await asyncio.sleep(0)
    return page


# next: memory-swell.unbounded-queue warning
jobs = WorkQueue()
bounded = WorkQueue(maxsize=10)


def not_async(url):
    return fetch_page(url)


# Declared rules: calls the project does not allow, and arguments it requires.
def declared(session, options, parts):
    # next: policy.no-fetch-all error
    db.fetch_all("select 1")
    # next: policy.no-raw-sql info
    db.raw("select 1")
    # next: policy.requests-timeout error
    requests.get("https://example.com")
    rq.get("https://example.com", timeout=5)
    # next: policy.requests-timeout error
    fetch("https://example.com")
    requests.get("https://example.com", **options)
    requests.get(**options, verify=False)
    # next: policy.requests-timeout error
    requests.get(*parts)
    # next: policy.requests-timeout error
    (requests.get)("https://example.com")
    session.get("https://example.com")
    db.legacy("select 1")
    # next: policy.page-size warning
    db.query("t", limit=10)
    db.query("t", limit=10, offset=0)
    # next: policy.page-size warning
    db.query("t", 10, 0)
    # next: policy.requests-timeout error forbidden
    requests.get("https://example.com")  # memory-guardian: ignore[policy.requests-timeout] internal host
    db.raw("select 1")  # memory-guardian: ignore[policy] migration script
    # next: policy.no-raw-sql info needs-reason
    db.raw("select 1")  # memory-guardian: ignore[policy.no-raw-sql]


def shadowed(requests):
    requests.get("https://example.com")


def rebound_by_a_relative_import(url):
    from . import requests
    return requests.get(url)


# Calls in annotations and decorators are calls too.
class Model:
    # next: policy.no-fetch-all error
    rows: Annotated[list, db.fetch_all("select 1")]
    # next: policy.no-fetch-all error
    more: Annotated[list, db.fetch_all("select 2")] = None


# next: policy.no-fetch-all error; policy.no-raw-sql info
def annotated(value: Annotated[list, db.fetch_all("select 3")], *rest: db.raw("select 4"), key=db.legacy("x")):
    return value, rest, key


# Two findings start at this decorator: the declared rule is published first by both servers.
# next: policy.no-lru info; memory-swell.unbounded-cache hint
@functools.lru_cache(maxsize=None)
def cached(value):
    return value


async def declared_and_built_in(url):
    # next: policy.requests-timeout error; single-thread-stall.async-blocking warning
    return requests.get(url)
