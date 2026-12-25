"""SQLite layer for the weekly menu store.

One row per calendar day. A day's breakfast/lunch/dinner are stored as
newline-free strings (multiple dishes separated by " / "). The page that
shows "today" simply reads the row whose date == current Seoul date.
"""
from __future__ import annotations

import json
import os
import sqlite3
import time
from datetime import date, datetime, timedelta, timezone

DB_PATH = os.environ.get("MENU_DB_PATH", os.path.join(os.path.dirname(__file__), "data", "menu.db"))
# Asia/Seoul is a fixed UTC+9 with no DST. Use a concrete offset so we need no
# tzdata / zoneinfo (avoids failures on Windows and slim Docker images).
SEOUL = timezone(timedelta(hours=9), "Seoul")

SCHEMA = """
CREATE TABLE IF NOT EXISTS menu_item (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    date       TEXT UNIQUE NOT NULL,     -- YYYY-MM-DD
    day_label  TEXT,                      -- e.g. "월" or "12/21(월)"
    breakfast  TEXT DEFAULT '',
    lunch      TEXT DEFAULT '',
    dinner     TEXT DEFAULT '',
    notes      TEXT DEFAULT '',          -- 특이사항 / 간편식 등 부가 메모
    source     TEXT DEFAULT '',           -- source image filename
    raw_json   TEXT DEFAULT '',          -- 원본 OCR JSON (감사용)
    created_at TEXT DEFAULT (datetime('now')),
    updated_at TEXT DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_menu_date ON menu_item(date);
"""

MIGRATIONS = [
    ("raw_json", "ALTER TABLE menu_item ADD COLUMN raw_json TEXT DEFAULT ''"),
    ("notes", "ALTER TABLE menu_item ADD COLUMN notes TEXT DEFAULT ''"),
]


def _migrate(conn: sqlite3.Connection) -> None:
    cols = {r[1] for r in conn.execute("PRAGMA table_info(menu_item)")}
    for name, ddl in MIGRATIONS:
        if name not in cols:
            conn.execute(ddl)
            conn.commit()


def _connect() -> sqlite3.Connection:
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn


def init_db() -> None:
    with _connect() as conn:
        conn.executescript(SCHEMA)
        _migrate(conn)


def today_seoul() -> str:
    """Current calendar date in Asia/Seoul (UTC+9) as YYYY-MM-DD."""
    return datetime.now(SEOUL).date().isoformat()


def _clean(s: str | None) -> str:
    """Collapse the model's / user's output into a compact 'a / b / c' string.

    Newlines (e.g. from the editable review cells) and bare ' / ' both become
    single ' / ' separators.
    """
    if not s:
        return ""
    s = str(s)
    s = s.replace("\n", " / ").replace("\t", " / ")
    s = " ".join(s.split())
    parts = [p.strip() for p in s.replace(" / ", "/").split("/") if p.strip()]
    return " / ".join(parts)


def upsert_menu(items: list[dict], source: str = "", raw_json: str = "") -> dict:
    """Insert/replace rows keyed by date. Returns counts + any unplaced rows.

    items: list of {"date","day_label","breakfast","lunch","dinner","notes"}.
    Rows whose "date" is empty/None are NOT written; they are returned in
    "unplaced" so the UI can surface them for manual fixing.
    raw_json: the model's raw OCR output, stored on each written row for audit.
    """
    placed, unplaced = 0, []
    with _connect() as conn:
        for it in items:
            d = (it.get("date") or "").strip()
            if not d:
                unplaced.append(it)
                continue
            notes = " ".join(str(it.get("notes") or "").split())
            conn.execute(
                """
                INSERT INTO menu_item(date, day_label, breakfast, lunch, dinner, notes, source, raw_json, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, datetime('now'))
                ON CONFLICT(date) DO UPDATE SET
                    day_label = excluded.day_label,
                    breakfast = excluded.breakfast,
                    lunch     = excluded.lunch,
                    dinner    = excluded.dinner,
                    notes     = excluded.notes,
                    source    = excluded.source,
                    raw_json  = excluded.raw_json,
                    updated_at = datetime('now')
                """,
                (
                    d,
                    (it.get("day_label") or "").strip(),
                    _clean(it.get("breakfast")),
                    _clean(it.get("lunch")),
                    _clean(it.get("dinner")),
                    notes,
                    source,
                    raw_json,
                ),
            )
            placed += 1
    return {"placed": placed, "unplaced": unplaced}


def get_for_date(day: str) -> dict | None:
    with _connect() as conn:
        row = conn.execute("SELECT * FROM menu_item WHERE date = ?", (day,)).fetchone()
    return dict(row) if row else None


def get_week(week_start: str) -> list[dict]:
    """The 7 days starting from week_start (inclusive). Missing days -> None row."""
    start = date.fromisoformat(week_start)
    with _connect() as conn:
        rows = {r["date"]: dict(r) for r in conn.execute("SELECT * FROM menu_item")}
    out = []
    for i in range(7):
        d = (start + timedelta(days=i)).isoformat()
        out.append(rows.get(d))
    return out


def all_items() -> list[dict]:
    with _connect() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM menu_item ORDER BY date DESC")]


def delete_range(start: str, end: str) -> int:
    with _connect() as conn:
        cur = conn.execute("DELETE FROM menu_item WHERE date BETWEEN ? AND ?", (start, end))
    return cur.rowcount


def delete_date(day: str) -> int:
    with _connect() as conn:
        cur = conn.execute("DELETE FROM menu_item WHERE date = ?", (day,))
    return cur.rowcount


def clear_all() -> int:
    with _connect() as conn:
        cur = conn.execute("DELETE FROM menu_item")
    return cur.rowcount


def stats() -> dict:
    with _connect() as conn:
        total = conn.execute("SELECT COUNT(*) c FROM menu_item").fetchone()["c"]
        first = conn.execute("SELECT MIN(date) d FROM menu_item").fetchone()["d"]
        last = conn.execute("SELECT MAX(date) d FROM menu_item").fetchone()["d"]
    return {"total": total, "first": first, "last": last}


# ---------------------------------------------------------------------------
# 임시 OCR 결과 저장 (저장 전 확인 화면용)
# ---------------------------------------------------------------------------


def _tmp_dir() -> str:
    d = os.path.join(os.path.dirname(DB_PATH), "tmp")
    os.makedirs(d, exist_ok=True)
    return d


def save_tmp_ocr(payload: dict) -> str:
    """Save an OCR result pending confirmation; returns the token (file stem)."""
    import time

    token = time.strftime("%Y%m%d%H%M%S") + f"-{os.getpid()}"
    path = os.path.join(_tmp_dir(), f"{token}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False)
    return token


def get_tmp_ocr(token: str) -> dict | None:
    path = os.path.join(_tmp_dir(), f"{token}.json")
    if not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (ValueError, OSError):
        return None


def delete_tmp_ocr(token: str) -> None:
    path = os.path.join(_tmp_dir(), f"{token}.json")
    try:
        os.remove(path)
    except OSError:
        pass
