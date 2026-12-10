import psycopg2
import pytest

from student_agent import db as db_module
from student_agent.config import DB_IDLE_PING_SECONDS


class FakeCursor:
    def __init__(self, conn):
        self.conn = conn

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, query):
        if not self.conn.alive:
            raise psycopg2.OperationalError("server closed the connection")
        self.conn.queries.append(query)


class FakeConn:
    def __init__(self, alive=True):
        self.alive = alive
        self.closed = 0
        self.queries = []
        self.rollbacks = 0

    def cursor(self):
        return FakeCursor(self)

    def rollback(self):
        self.rollbacks += 1


class FakePool:
    def __init__(self, conns):
        self.free = list(conns)
        self.returned = []
        self.discarded = []

    def getconn(self):
        return self.free.pop(0)

    def putconn(self, conn, close=False):
        if close:
            self.discarded.append(conn)
        else:
            self.returned.append(conn)
            self.free.append(conn)


@pytest.fixture
def clock(monkeypatch):
    state = {"now": 1000.0}
    monkeypatch.setattr(db_module, "_now", lambda: state["now"])
    return state


def install(monkeypatch, pool):
    monkeypatch.setattr(db_module, "_pool", pool)
    monkeypatch.setattr(db_module, "_idle_since", {})


def test_close_gives_the_connection_back(monkeypatch, clock):
    conn = FakeConn()
    pool = FakePool([conn])
    install(monkeypatch, pool)

    db_module.get_connection().close()

    assert pool.returned == [conn]
    assert conn.closed == 0
    assert conn.rollbacks >= 1


def test_closing_twice_gives_it_back_once(monkeypatch, clock):
    conn = FakeConn()
    pool = FakePool([conn])
    install(monkeypatch, pool)

    wrapper = db_module.get_connection()
    wrapper.close()
    wrapper.close()

    assert pool.returned == [conn]


def test_a_connection_used_a_moment_ago_is_not_tested_again(monkeypatch, clock):
    conn = FakeConn()
    install(monkeypatch, FakePool([conn]))

    db_module.get_connection().close()
    assert conn.queries == ["SELECT 1"]        # a new connection is tested once

    clock["now"] += 5
    second = db_module.get_connection()
    assert second._raw is conn
    assert conn.queries == ["SELECT 1"]        # no second round trip


def test_a_connection_idle_for_a_while_is_tested(monkeypatch, clock):
    conn = FakeConn()
    install(monkeypatch, FakePool([conn]))

    db_module.get_connection().close()
    clock["now"] += DB_IDLE_PING_SECONDS + 1
    db_module.get_connection()

    assert conn.queries == ["SELECT 1", "SELECT 1"]


def test_a_dead_idle_connection_is_replaced(monkeypatch, clock):
    dead, fresh = FakeConn(alive=False), FakeConn()
    pool = FakePool([dead, fresh])
    install(monkeypatch, pool)

    wrapper = db_module.get_connection()

    assert wrapper._raw is fresh
    assert pool.discarded == [dead]


def test_a_connection_that_closed_while_in_use_is_discarded(monkeypatch, clock):
    conn = FakeConn()
    pool = FakePool([conn])
    install(monkeypatch, pool)

    wrapper = db_module.get_connection()
    conn.closed = 1
    wrapper.close()

    assert pool.discarded == [conn]
    assert pool.returned == []


def test_the_cursor_comes_from_the_real_connection(monkeypatch, clock):
    conn = FakeConn()
    install(monkeypatch, FakePool([conn]))

    wrapper = db_module.get_connection()
    with wrapper.cursor() as cur:
        cur.execute("SELECT 2")

    assert conn.queries[-1] == "SELECT 2"


def test_the_pool_is_created_only_once(monkeypatch, clock):
    conn = FakeConn()
    made = []

    def fake_make():
        made.append(1)
        return FakePool([conn])

    monkeypatch.setattr(db_module, "_make_pool", fake_make)
    monkeypatch.setattr(db_module, "_pool", None)
    monkeypatch.setattr(db_module, "_idle_since", {})

    db_module.get_connection().close()
    db_module.get_connection().close()

    assert made == [1]


def test_missing_settings_are_named(monkeypatch):
    for name in db_module.REQUIRED_VARS:
        monkeypatch.setenv(name, "x")
    monkeypatch.delenv("DB_HOST")

    with pytest.raises(RuntimeError) as error:
        db_module._make_pool()

    assert "DB_HOST" in str(error.value)
    assert "DB_PORT" not in str(error.value)