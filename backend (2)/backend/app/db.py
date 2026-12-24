"""SQLite access. Money is stored in whole cents, dates as ISO text."""
import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS invoices (
    id INTEGER PRIMARY KEY,
    number TEXT NOT NULL UNIQUE,
    client_name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    issue_date TEXT NOT NULL,
    due_date TEXT NOT NULL,
    po_number TEXT,
    primary_name TEXT NOT NULL, primary_email TEXT NOT NULL,
    ap_name TEXT, ap_email TEXT,
    escalation_name TEXT, escalation_email TEXT,
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'paid')),
    current_blocker TEXT,
    reminders_sent INTEGER NOT NULL DEFAULT 0,
    last_contacted_on TEXT,
    next_follow_up_on TEXT
);
CREATE TABLE IF NOT EXISTS analyses (
    id INTEGER PRIMARY KEY,
    invoice_id INTEGER NOT NULL REFERENCES invoices(id) ON DELETE CASCADE,
    reply_text TEXT NOT NULL,
    classification TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS drafts (
    id INTEGER PRIMARY KEY,
    invoice_id INTEGER NOT NULL REFERENCES invoices(id) ON DELETE CASCADE,
    analysis_id INTEGER REFERENCES analyses(id) ON DELETE CASCADE,
    status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'approved', 'discarded')),
    recipient_name TEXT NOT NULL, recipient_email TEXT NOT NULL,
    subject TEXT NOT NULL, body TEXT NOT NULL,
    decision TEXT NOT NULL,
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY,
    invoice_id INTEGER NOT NULL REFERENCES invoices(id) ON DELETE CASCADE,
    type TEXT NOT NULL, actor TEXT NOT NULL,
    title TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '',
    data TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS events_by_invoice ON events(invoice_id, created_at);
"""


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


@contextmanager
def session() -> Iterator[sqlite3.Connection]:
    """One connection per request. Commits on success, rolls back on any error."""
    conn = sqlite3.connect(config.database_path(), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def insert(conn: sqlite3.Connection, table: str, **values) -> int:
    """Table and column names come from this codebase only, never from a request."""
    columns = ", ".join(values)
    marks = ", ".join("?" for _ in values)
    return conn.execute(f"INSERT INTO {table} ({columns}) VALUES ({marks})", tuple(values.values())).lastrowid


def update(conn: sqlite3.Connection, table: str, row_id: int, **values) -> None:
    sets = ", ".join(f"{column} = ?" for column in values)
    conn.execute(f"UPDATE {table} SET {sets} WHERE id = ?", (*values.values(), row_id))


def add_event(conn: sqlite3.Connection, invoice_id: int, type: str, actor: str, title: str,
              detail: str = "", data: dict | None = None, created_at: str | None = None) -> None:
    insert(conn, "events", invoice_id=invoice_id, type=type, actor=actor, title=title, detail=detail,
           data=json.dumps(data or {}), created_at=created_at or now())
