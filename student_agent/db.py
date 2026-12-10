import os
import threading
import time

import psycopg2
from dotenv import load_dotenv
from psycopg2.pool import ThreadedConnectionPool

from student_agent.config import DB_IDLE_PING_SECONDS, DB_POOL_MAX

load_dotenv()

REQUIRED_VARS = ["DB_HOST", "DB_NAME", "DB_USER", "DB_PASSWORD", "DB_PORT"]

_pool = None
_lock = threading.Lock()
_idle_since = {}   # id(connection) -> when it was last given back to the pool


def _now():
    return time.monotonic()


def _make_pool():
    missing = [name for name in REQUIRED_VARS if os.getenv(name) is None]
    if missing:
        raise RuntimeError(f"Missing in .env: {', '.join(missing)}")
    return ThreadedConnectionPool(
        1, DB_POOL_MAX,
        host=os.getenv("DB_HOST"), dbname=os.getenv("DB_NAME"),
        user=os.getenv("DB_USER"), password=os.getenv("DB_PASSWORD"),
        port=os.getenv("DB_PORT"),
    )


def _get_pool():
    global _pool
    with _lock:
        if _pool is None:
            _pool = _make_pool()
        return _pool


def _is_alive(raw):
    """A cheap round trip to the server: the connection may have been closed while idle."""
    if raw.closed:
        return False
    try:
        with raw.cursor() as cur:
            cur.execute("SELECT 1")
        raw.rollback()
        return True
    except psycopg2.Error:
        return False


def _needs_check(raw):
    """Trust a connection used a moment ago. Test one that has been idle for a while."""
    idle_since = _idle_since.get(id(raw))
    return idle_since is None or _now() - idle_since > DB_IDLE_PING_SECONDS


def _release(raw):
    pool = _get_pool()
    if raw.closed:
        _idle_since.pop(id(raw), None)
        pool.putconn(raw, close=True)
        return
    try:
        raw.rollback()
    except psycopg2.Error:
        _idle_since.pop(id(raw), None)
        pool.putconn(raw, close=True)
        return
    _idle_since[id(raw)] = _now()
    pool.putconn(raw)


class PooledConnection:
    """What get_connection returns. close() gives the connection back to the pool."""

    def __init__(self, raw):
        self._raw = raw
        self._released = False

    def cursor(self, *args, **kwargs):
        return self._raw.cursor(*args, **kwargs)

    def close(self):
        if self._released:
            return
        self._released = True
        _release(self._raw)


def get_connection():
    """A connection from the pool. Callers keep using conn.cursor() and conn.close()."""
    pool = _get_pool()
    raw = pool.getconn()
    if _needs_check(raw) and not _is_alive(raw):
        _idle_since.pop(id(raw), None)
        pool.putconn(raw, close=True)
        raw = pool.getconn()
    return PooledConnection(raw)