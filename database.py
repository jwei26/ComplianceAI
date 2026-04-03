from __future__ import annotations

import sqlite3
import json
from contextlib import contextmanager
from config import settings


def init_db():
    with get_db() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS policies (
                policy_code TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                folder TEXT NOT NULL,
                topics TEXT NOT NULL DEFAULT '[]',
                applicable_to TEXT NOT NULL DEFAULT '[]',
                filename TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS provisions (
                id TEXT PRIMARY KEY,
                policy_code TEXT NOT NULL,
                obligation TEXT NOT NULL,
                actor TEXT,
                conditions TEXT,
                threshold TEXT,
                exact_quote TEXT NOT NULL,
                page INTEGER,
                section TEXT,
                FOREIGN KEY (policy_code) REFERENCES policies(policy_code)
            );

            CREATE TABLE IF NOT EXISTS page_texts (
                policy_code TEXT NOT NULL,
                page INTEGER NOT NULL,
                text TEXT NOT NULL,
                PRIMARY KEY (policy_code, page),
                FOREIGN KEY (policy_code) REFERENCES policies(policy_code)
            );

            CREATE INDEX IF NOT EXISTS idx_provisions_policy ON provisions(policy_code);
            CREATE INDEX IF NOT EXISTS idx_page_texts_policy ON page_texts(policy_code);
        """)


@contextmanager
def get_db():
    conn = sqlite3.connect(settings.db_path)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def insert_policy(policy_code: str, title: str, folder: str, topics: list[str],
                   applicable_to: list[str], filename: str):
    with get_db() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO policies VALUES (?, ?, ?, ?, ?, ?)",
            (policy_code, title, folder, json.dumps(topics),
             json.dumps(applicable_to), filename)
        )


def insert_provision(provision_id: str, policy_code: str, obligation: str,
                      actor: str | None, conditions: str | None,
                      threshold: str | None, exact_quote: str,
                      page: int | None, section: str | None):
    with get_db() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO provisions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (provision_id, policy_code, obligation, actor, conditions,
             threshold, exact_quote, page, section)
        )


def insert_page_text(policy_code: str, page: int, text: str):
    with get_db() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO page_texts VALUES (?, ?, ?)",
            (policy_code, page, text)
        )


def insert_page_texts_batch(rows: list[tuple]):
    with get_db() as conn:
        conn.executemany(
            "INSERT OR REPLACE INTO page_texts VALUES (?, ?, ?)", rows
        )


def get_policy(policy_code: str) -> dict | None:
    with get_db() as conn:
        row = conn.execute(
            "SELECT * FROM policies WHERE policy_code = ?", (policy_code,)
        ).fetchone()
        if row:
            d = dict(row)
            d["topics"] = json.loads(d["topics"])
            d["applicable_to"] = json.loads(d["applicable_to"])
            return d
        return None


def get_all_policies() -> list[dict]:
    with get_db() as conn:
        rows = conn.execute("""
            SELECT p.*, COUNT(pr.id) as num_provisions
            FROM policies p
            LEFT JOIN provisions pr ON p.policy_code = pr.policy_code
            GROUP BY p.policy_code
        """).fetchall()
        result = []
        for row in rows:
            d = dict(row)
            d["topics"] = json.loads(d["topics"])
            d["applicable_to"] = json.loads(d["applicable_to"])
            result.append(d)
        return result


def get_provisions_by_policy(policy_code: str) -> list[dict]:
    with get_db() as conn:
        rows = conn.execute(
            "SELECT * FROM provisions WHERE policy_code = ?", (policy_code,)
        ).fetchall()
        return [dict(r) for r in rows]


def get_page_text(policy_code: str, pages: list[int]) -> list[dict]:
    with get_db() as conn:
        placeholders = ",".join("?" * len(pages))
        rows = conn.execute(
            f"SELECT * FROM page_texts WHERE policy_code = ? AND page IN ({placeholders})",
            [policy_code] + pages
        ).fetchall()
        return [dict(r) for r in rows]


def search_policies_by_topic(topic: str) -> list[dict]:
    with get_db() as conn:
        rows = conn.execute(
            "SELECT * FROM policies WHERE topics LIKE ?",
            (f'%"{topic}"%',)
        ).fetchall()
        result = []
        for row in rows:
            d = dict(row)
            d["topics"] = json.loads(d["topics"])
            d["applicable_to"] = json.loads(d["applicable_to"])
            result.append(d)
        return result


def get_counts() -> dict:
    with get_db() as conn:
        policies = conn.execute("SELECT COUNT(*) FROM policies").fetchone()[0]
        provisions = conn.execute("SELECT COUNT(*) FROM provisions").fetchone()[0]
        return {"policies": policies, "provisions": provisions}


def delete_policy(policy_code: str):
    """Delete a single policy and all its provisions and page texts."""
    with get_db() as conn:
        conn.execute("DELETE FROM page_texts WHERE policy_code = ?", (policy_code,))
        conn.execute("DELETE FROM provisions WHERE policy_code = ?", (policy_code,))
        conn.execute("DELETE FROM policies WHERE policy_code = ?", (policy_code,))


def get_policy_codes() -> list[str]:
    """Return all indexed policy codes."""
    with get_db() as conn:
        rows = conn.execute("SELECT policy_code FROM policies").fetchall()
        return [r[0] for r in rows]


def search_provisions_keyword(keywords: list[str], top_k: int = 20) -> list[dict]:
    """Search provisions by keyword matching on obligation + exact_quote fields."""
    with get_db() as conn:
        conditions = []
        params = []
        for kw in keywords:
            conditions.append("(obligation LIKE ? OR exact_quote LIKE ?)")
            params.extend([f"%{kw}%", f"%{kw}%"])

        if not conditions:
            return []

        where = " OR ".join(conditions)
        rows = conn.execute(
            f"SELECT * FROM provisions WHERE {where} LIMIT ?",
            params + [top_k]
        ).fetchall()
        return [dict(r) for r in rows]


def search_provisions_by_policy_codes(policy_codes: list[str]) -> list[dict]:
    """Get all provisions for a list of policy codes."""
    if not policy_codes:
        return []
    with get_db() as conn:
        placeholders = ",".join("?" * len(policy_codes))
        rows = conn.execute(
            f"SELECT * FROM provisions WHERE policy_code IN ({placeholders})",
            policy_codes
        ).fetchall()
        return [dict(r) for r in rows]


def clear_all():
    with get_db() as conn:
        conn.executescript("""
            DELETE FROM page_texts;
            DELETE FROM provisions;
            DELETE FROM policies;
        """)
