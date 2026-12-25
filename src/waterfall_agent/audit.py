"""Append-only SQLite audit store and schema bootstrapper.

FDE Observability Note:
Every material state transition (extraction, enqueue, approval, rejection, ledger post,
DLQ routing) is persisted with actor, model, prompt/chunk hashes, token counts, and latency.
"""

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional


def _utc_now() -> str:
    """Return an ISO-8601 UTC timestamp for consistent audit ordering."""
    return datetime.now(timezone.utc).isoformat()


class AuditStore:
    # REVIEW: Fast path — append-only SQLite lineage with prompt/chunk hashes and latency telemetry.
    """SQLite-backed append-only audit store and schema bootstrapper."""

    def __init__(self, db_path: str | Path = ":memory:", schema_path: Optional[Path] = None) -> None:
        self.db_path = str(db_path)
        # check_same_thread=False supports FastAPI worker threads during local/demo runs.
        self.conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON;")

        # Bootstrap schema idempotently so fresh SQLite files and :memory: DBs work out of the box.
        if schema_path is None:
            schema_path = Path(__file__).resolve().parents[2] / "db" / "schema.sql"
        if schema_path.exists():
            self.conn.executescript(schema_path.read_text(encoding="utf-8"))
            self.conn.commit()

    def log_event(
        self,
        event_type: str,
        payload: dict[str, Any],
        proposal_id: Optional[str] = None,
        actor_id: Optional[str] = None,
        model_id: Optional[str] = None,
        prompt_hash: Optional[str] = None,
        chunk_hashes: Optional[list[str]] = None,
        input_tokens: Optional[int] = None,
        output_tokens: Optional[int] = None,
        latency_ms: Optional[int] = None,
    ) -> None:
        """Append an immutable audit record."""
        self.conn.execute(
            """
            INSERT INTO audit_events (
                event_type, proposal_id, actor_id, model_id, prompt_hash,
                chunk_hashes, input_tokens, output_tokens, latency_ms,
                payload_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                event_type,
                proposal_id,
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
        self.conn.commit()

    def list_events(self, event_type: Optional[str] = None) -> list[dict[str, Any]]:
        """Fetch audit events in chronological order for replay/forensics."""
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

    def close(self) -> None:
        """Close the underlying SQLite connection."""
        self.conn.close()
