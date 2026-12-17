"""Tiny database layer: Postgres if DATABASE_URL is set, otherwise SQLite."""
import json
import sqlite3
import time
import uuid
from contextlib import contextmanager

import config

SCHEMA = [
    "CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS messages (id TEXT PRIMARY KEY, ts DOUBLE PRECISION, role TEXT, text TEXT)",
    "CREATE TABLE IF NOT EXISTS signals (id TEXT PRIMARY KEY, ts DOUBLE PRECISION, symbol TEXT, data TEXT)",
    """CREATE TABLE IF NOT EXISTS trades (
        id TEXT PRIMARY KEY, signal_id TEXT UNIQUE, symbol TEXT, side TEXT, bar TEXT,
        entry DOUBLE PRECISION, stop DOUBLE PRECISION, target DOUBLE PRECISION,
        units DOUBLE PRECISION, risk DOUBLE PRECISION, status TEXT,
        opened DOUBLE PRECISION, closed DOUBLE PRECISION,
        exit_price DOUBLE PRECISION, pnl DOUBLE PRECISION, note TEXT)""",
    "CREATE TABLE IF NOT EXISTS logs (id TEXT PRIMARY KEY, ts DOUBLE PRECISION, event TEXT, detail TEXT)",
    "CREATE TABLE IF NOT EXISTS reminders (id TEXT PRIMARY KEY, text TEXT, due DOUBLE PRECISION, done INTEGER)",
    """CREATE TABLE IF NOT EXISTS affiliate (
        id TEXT PRIMARY KEY, name TEXT, url TEXT, clicks INTEGER, orders INTEGER,
        commission DOUBLE PRECISION, updated DOUBLE PRECISION)""",
    """CREATE TABLE IF NOT EXISTS alerts (
        id TEXT PRIMARY KEY, symbol TEXT, direction TEXT, price DOUBLE PRECISION,
        created DOUBLE PRECISION, triggered DOUBLE PRECISION, hit_price DOUBLE PRECISION)""",
]


@contextmanager
def connect():
    if config.DATABASE_URL:
        import psycopg
        from psycopg.rows import dict_row
        con = psycopg.connect(config.DATABASE_URL, row_factory=dict_row)
    else:
        con = sqlite3.connect(config.SQLITE_PATH, timeout=10)
        con.row_factory = sqlite3.Row
    try:
        yield con
        con.commit()
    finally:
        con.close()


def _sql(q):
    return q.replace("?", "%s") if config.DATABASE_URL else q


def run(q, args=()):
    with connect() as con:
        con.execute(_sql(q), args)


def rows(q, args=()):
    with connect() as con:
        return [dict(r) for r in con.execute(_sql(q), args).fetchall()]


def init():
    for q in SCHEMA:
        run(q)


def new_id():
    return uuid.uuid4().hex[:12]


def get(key, default=None):
    r = rows("SELECT v FROM kv WHERE k=?", (key,))
    return json.loads(r[0]["v"]) if r else default


def put(key, value):
    run("INSERT INTO kv (k,v) VALUES (?,?) ON CONFLICT (k) DO UPDATE SET v=excluded.v",
        (key, json.dumps(value)))


def log(event, detail):
    run("INSERT INTO logs VALUES (?,?,?,?)", (new_id(), time.time(), event, str(detail)[:500]))
