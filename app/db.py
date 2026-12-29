"""SQLite persistence layer for qualified leads and observability traces."""
from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path

from app.schemas import LeadQualification, LeadRecord, ToolCallTrace

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB = BASE_DIR / os.getenv("SQLITE_PATH", "data/leads.db")


def get_conn(db_path: Path = DEFAULT_DB) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: Path = DEFAULT_DB) -> None:
    with get_conn(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS leads (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                company_name TEXT NOT NULL,
                website TEXT NOT NULL,
                description TEXT NOT NULL,
                qualification_json TEXT NOT NULL,
                tool_trace_json TEXT NOT NULL,
                provider TEXT NOT NULL,
                prompt_tokens INTEGER NOT NULL,
                completion_tokens INTEGER NOT NULL,
                estimated_cost_usd REAL NOT NULL,
                latency_ms INTEGER NOT NULL,
                created_at TEXT DEFAULT (datetime('now'))
            )
            """
        )
        conn.commit()


def save_lead(
    company_name: str,
    website: str,
    description: str,
    qualification: LeadQualification,
    tool_trace: list[ToolCallTrace],
    provider: str,
    prompt_tokens: int,
    completion_tokens: int,
    estimated_cost_usd: float,
    latency_ms: int,
    db_path: Path = DEFAULT_DB,
) -> LeadRecord:
    init_db(db_path)
    with get_conn(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO leads (
                company_name, website, description, qualification_json, tool_trace_json,
                provider, prompt_tokens, completion_tokens, estimated_cost_usd, latency_ms
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                company_name,
                website,
                description,
                qualification.model_dump_json(),
                json.dumps([t.model_dump() for t in tool_trace]),
                provider,
                prompt_tokens,
                completion_tokens,
                estimated_cost_usd,
                latency_ms,
            ),
        )
        lead_id = cur.lastrowid
        row = conn.execute("SELECT * FROM leads WHERE id = ?", (lead_id,)).fetchone()
    return _row_to_record(row)


def list_leads(db_path: Path = DEFAULT_DB) -> list[LeadRecord]:
    init_db(db_path)
    with get_conn(db_path) as conn:
        rows = conn.execute("SELECT * FROM leads ORDER BY id DESC").fetchall()
    records = [_row_to_record(r) for r in rows]
    records.sort(key=lambda r: r.qualification.fit_score, reverse=True)
    return records


def delete_lead(lead_id: int, db_path: Path = DEFAULT_DB) -> bool:
    init_db(db_path)
    with get_conn(db_path) as conn:
        cur = conn.execute("DELETE FROM leads WHERE id = ?", (lead_id,))
        conn.commit()
    return cur.rowcount > 0


def _row_to_record(row: sqlite3.Row) -> LeadRecord:
    return LeadRecord(
        id=row["id"],
        company_name=row["company_name"],
        website=row["website"],
        description=row["description"],
        qualification=LeadQualification.model_validate_json(row["qualification_json"]),
        tool_trace=[ToolCallTrace(**t) for t in json.loads(row["tool_trace_json"])],
        provider=row["provider"],
        prompt_tokens=row["prompt_tokens"],
        completion_tokens=row["completion_tokens"],
        estimated_cost_usd=row["estimated_cost_usd"],
        latency_ms=row["latency_ms"],
        created_at=row["created_at"],
    )
