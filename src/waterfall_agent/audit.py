"""Append-only SQLite audit store and schema bootstrapper with atomic transactions.

FDE Observability Note:
Every material state transition (extraction, enqueue, approval, rejection, ledger post,
DLQ routing) is persisted with actor, model, prompt/chunk hashes, token counts, and latency.
"""

import json
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


def _utc_now() -> str:
    """Return an ISO-8601 UTC timestamp for consistent audit ordering."""
    return datetime.now(UTC).isoformat()


class AuditStore:
    """SQLite-backed append-only audit store and schema bootstrapper."""

    def __init__(
        self, db_path: str | Path = ":memory:", schema_path: Path | None = None
    ) -> None:
        self.db_path = str(db_path)
        self._lock = threading.RLock()
        # isolation_level=None enables explicit BEGIN IMMEDIATE / COMMIT / ROLLBACK control.
        self.conn = sqlite3.connect(
            self.db_path, check_same_thread=False, isolation_level=None
        )
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON;")
        self.conn.execute("PRAGMA busy_timeout = 5000;")

        # Bootstrap schema idempotently so fresh SQLite files and :memory: DBs work out of the box.
        if schema_path is None:
            schema_path = Path(__file__).resolve().parents[2] / "db" / "schema.sql"
        if schema_path.exists():
            self.conn.executescript(schema_path.read_text(encoding="utf-8"))

    @contextmanager
    def atomic_write(self) -> Iterator[sqlite3.Connection]:
        """Acquire in-process lock and run a SQLite BEGIN IMMEDIATE transaction."""
        with self._lock:
            self.conn.execute("BEGIN IMMEDIATE")
            try:
                yield self.conn
                self.conn.execute("COMMIT")
            except Exception:
                self.conn.execute("ROLLBACK")
                raise

    def ensure_fund(
        self,
        fund_id: str,
        name: str | None = None,
        hurdle_rate: str = "0.08",
        carry_rate: str = "0.20",
        base_mgmt_fee_rate: str = "0.0150",
        closed_periods: str = "",
    ) -> None:
        """Idempotently seed a fund row so foreign-keyed tables never fail."""
        label = name or fund_id
        with self.atomic_write() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO funds (
                    fund_id, name, hurdle_rate, carry_rate, base_mgmt_fee_rate, closed_periods
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    fund_id,
                    label,
                    hurdle_rate,
                    carry_rate,
                    base_mgmt_fee_rate,
                    closed_periods,
                ),
            )

    def log_event(
        self,
        event_type: str,
        payload: dict[str, Any],
        proposal_id: str | None = None,
        fund_id: str | None = None,
        lp_id: str | None = None,
        actor_id: str | None = None,
        model_id: str | None = None,
        prompt_hash: str | None = None,
        chunk_hashes: list[str] | None = None,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        latency_ms: int | None = None,
    ) -> None:
        """Append an immutable audit record."""
        with self._lock:
            self.conn.execute(
                """
                INSERT INTO audit_events (
                    event_type, proposal_id, fund_id, lp_id, actor_id, model_id, prompt_hash,
                    chunk_hashes, input_tokens, output_tokens, latency_ms,
                    payload_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event_type,
                    proposal_id,
                    fund_id,
                    lp_id,
                    actor_id,
                    model_id,
                    prompt_hash,
                    json.dumps(chunk_hashes or []),
                    input_tokens,
                    output_tokens,
                    latency_ms,
                    json.dumps(payload, default=str),
                    _utc_now(),
                ),
            )

    def list_events(self, event_type: str | None = None) -> list[dict[str, Any]]:
        """Fetch audit events in chronological order for replay/forensics."""
        with self._lock:
            if event_type:
                rows = self.conn.execute(
                    "SELECT * FROM audit_events WHERE event_type = ? ORDER BY event_id ASC",
                    (event_type,),
                ).fetchall()
            else:
                rows = self.conn.execute(
                    "SELECT * FROM audit_events ORDER BY event_id ASC"
                ).fetchall()
            return [dict(r) for r in rows]

    def list_events_for_proposal(self, proposal_id: str) -> list[dict[str, Any]]:
        """Fetch audit events for a single proposal in chronological order."""
        with self._lock:
            rows = self.conn.execute(
                "SELECT * FROM audit_events WHERE proposal_id = ? ORDER BY event_id ASC",
                (proposal_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    def close(self) -> None:
        """Close the underlying SQLite connection."""
        with self._lock:
            self.conn.close()
