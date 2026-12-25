import json
import os
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator


_AUDIT_LOCK = threading.Lock()


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class RecordStore:
    def __init__(
        self,
        database_path: str | Path | None = None,
        submissions_path: str | Path | None = None,
    ) -> None:
        data_dir = Path(
            os.environ.get(
                "QUALITY_GATEWAY_DATA_DIR",
                Path(__file__).resolve().parents[1] / "data",
            )
        )
        self.database_path = Path(
            database_path or os.environ.get(
                "QUALITY_GATEWAY_DB", data_dir / "quality_gateway.sqlite3"
            )
        )
        self.submissions_path = Path(
            submissions_path or os.environ.get(
                "QUALITY_GATEWAY_SUBMISSIONS_FILE",
                data_dir / "submitted_records.jsonl",
            )
        )

    def _connect(self) -> sqlite3.Connection:
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.database_path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        connection = self._connect()
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def initialize(self) -> None:
        with self._connection() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS records (
                    record_id TEXT PRIMARY KEY,
                    source_id TEXT NOT NULL,
                    url TEXT NOT NULL,
                    normalized_url TEXT NOT NULL,
                    dedup_status TEXT NOT NULL CHECK (
                        dedup_status IN ('UNIQUE', 'DUPLICATE')
                    ),
                    duplicate_of TEXT REFERENCES records(record_id),
                    record_json TEXT NOT NULL,
                    processed_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_records_source
                    ON records(source_id);
                CREATE INDEX IF NOT EXISTS idx_records_dedup_status
                    ON records(dedup_status);
                CREATE INDEX IF NOT EXISTS idx_records_normalized_url
                    ON records(normalized_url);

                CREATE TABLE IF NOT EXISTS url_index (
                    normalized_url TEXT PRIMARY KEY,
                    first_record_id TEXT NOT NULL REFERENCES records(record_id),
                    first_seen_at TEXT NOT NULL,
                    last_seen_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS duplicate_events (
                    event_id TEXT PRIMARY KEY,
                    record_id TEXT NOT NULL UNIQUE REFERENCES records(record_id),
                    canonical_record_id TEXT NOT NULL REFERENCES records(record_id),
                    normalized_url TEXT NOT NULL,
                    occurred_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS rejected_records (
                    record_id TEXT PRIMARY KEY,
                    source_id TEXT,
                    url TEXT,
                    record_json TEXT NOT NULL,
                    validation_errors TEXT NOT NULL,
                    processed_at TEXT NOT NULL
                );
                """
            )

    @staticmethod
    def _to_json(value: Any) -> str:
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)

    def _append_audit(self, item: dict[str, Any]) -> str | None:
        try:
            self.submissions_path.parent.mkdir(parents=True, exist_ok=True)
            line = self._to_json(item)
            with _AUDIT_LOCK:
                with self.submissions_path.open("a", encoding="utf-8", newline="\n") as audit:
                    audit.write(line + "\n")
        except (OSError, TypeError, ValueError) as exc:
            return f"Audit log write failed: {exc}"
        return None

    def record_rejection(
        self,
        payload: Any,
        validation_errors: list[str],
        source_id: str | None = None,
        url: str | None = None,
    ) -> dict[str, Any]:
        now = utc_now()
        record_id = str(uuid.uuid4())
        try:
            record_json = self._to_json(payload)
            if len(record_json.encode("utf-8")) > 1_000_000:
                record_json = self._to_json(
                    {"truncated": True, "size_bytes": len(record_json.encode("utf-8"))}
                )
                size_error = "Record exceeds the 1,000,000-byte record limit"
                if size_error not in validation_errors:
                    validation_errors = validation_errors + [size_error]
        except (TypeError, ValueError):
            record_json = self._to_json({"unserializable_payload_type": type(payload).__name__})
            validation_errors = validation_errors + ["Record must contain valid JSON values"]
        with self._connection() as connection:
            connection.execute(
                """
                INSERT INTO rejected_records
                    (record_id, source_id, url, record_json, validation_errors, processed_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    record_id,
                    source_id,
                    url,
                    record_json,
                    self._to_json(validation_errors),
                    now,
                ),
            )
        result = {
            "record_id": record_id,
            "validation_status": "invalid",
            "dedup_status": "REJECTED",
            "source_id": source_id,
            "url": url,
            "validation_errors": validation_errors,
            "processed_at": now,
        }
        warning = self._append_audit(
            {"result": result, "record": json.loads(record_json), "logged_at": now}
        )
        if warning:
            result["warning"] = warning
        return result

    def record_valid(
        self,
        payload: dict[str, Any],
        source_id: str,
        url: str,
        normalized_url: str,
    ) -> dict[str, Any]:
        now = utc_now()
        record_id = str(uuid.uuid4())
        record_json = self._to_json(payload)
        duplicate_of = None

        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            existing = connection.execute(
                "SELECT first_record_id FROM url_index WHERE normalized_url = ?",
                (normalized_url,),
            ).fetchone()

            if existing is None:
                dedup_status = "UNIQUE"
                connection.execute(
                    """
                    INSERT INTO records
                        (record_id, source_id, url, normalized_url, dedup_status,
                         duplicate_of, record_json, processed_at)
                    VALUES (?, ?, ?, ?, ?, NULL, ?, ?)
                    """,
                    (
                        record_id,
                        source_id,
                        url,
                        normalized_url,
                        dedup_status,
                        record_json,
                        now,
                    ),
                )
                connection.execute(
                    """
                    INSERT INTO url_index
                        (normalized_url, first_record_id, first_seen_at, last_seen_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (normalized_url, record_id, now, now),
                )
            else:
                dedup_status = "DUPLICATE"
                duplicate_of = existing["first_record_id"]
                connection.execute(
                    """
                    INSERT INTO records
                        (record_id, source_id, url, normalized_url, dedup_status,
                         duplicate_of, record_json, processed_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        record_id,
                        source_id,
                        url,
                        normalized_url,
                        dedup_status,
                        duplicate_of,
                        record_json,
                        now,
                    ),
                )
                connection.execute(
                    """
                    INSERT INTO duplicate_events
                        (event_id, record_id, canonical_record_id, normalized_url, occurred_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (str(uuid.uuid4()), record_id, duplicate_of, normalized_url, now),
                )
                connection.execute(
                    "UPDATE url_index SET last_seen_at = ? WHERE normalized_url = ?",
                    (now, normalized_url),
                )

        result = {
            "record_id": record_id,
            "validation_status": "valid",
            "dedup_status": dedup_status,
            "source_id": source_id,
            "url": url,
            "normalized_url": normalized_url,
            "duplicate_of": duplicate_of,
            "processed_at": now,
            "record": payload,
        }
        warning = self._append_audit(
            {"result": result, "record": payload, "logged_at": now}
        )
        if warning:
            result["warning"] = warning
        return result

    def check_url(self, normalized_url: str) -> dict[str, Any]:
        with self._connection() as connection:
            row = connection.execute(
                """
                SELECT first_record_id, first_seen_at, last_seen_at
                FROM url_index WHERE normalized_url = ?
                """,
                (normalized_url,),
            ).fetchone()
        if row is None:
            return {"is_duplicate": False, "first_record_id": None}
        return {
            "is_duplicate": True,
            "first_record_id": row["first_record_id"],
            "first_seen_at": row["first_seen_at"],
            "last_seen_at": row["last_seen_at"],
        }

    def get_records(
        self,
        limit: int | None = 100,
        offset: int = 0,
        source_id: str | None = None,
        dedup_status: str | None = None,
        validation_status: str | None = None,
    ) -> list[dict[str, Any]]:
        status = (validation_status or "valid").lower()
        with self._connection() as connection:
            if status in {"valid", "accepted"}:
                clauses = []
                values: list[Any] = []
                if source_id:
                    clauses.append("source_id = ?")
                    values.append(source_id)
                if dedup_status:
                    clauses.append("dedup_status = ?")
                    values.append(dedup_status.upper())
                where = " WHERE " + " AND ".join(clauses) if clauses else ""
                pagination = ""
                if limit is not None:
                    pagination = " LIMIT ? OFFSET ?"
                    values.extend((limit, offset))
                rows = connection.execute(
                    f"""
                    SELECT record_id, source_id, url, normalized_url, dedup_status,
                           duplicate_of, record_json, processed_at
                    FROM records{where}
                    ORDER BY processed_at DESC, record_id
                    {pagination}
                    """,
                    values,
                ).fetchall()
                return [
                    {
                        "record_id": row["record_id"],
                        "validation_status": "valid",
                        "source_id": row["source_id"],
                        "url": row["url"],
                        "normalized_url": row["normalized_url"],
                        "dedup_status": row["dedup_status"],
                        "duplicate_of": row["duplicate_of"],
                        "processed_at": row["processed_at"],
                        "record": json.loads(row["record_json"]),
                    }
                    for row in rows
                ]
            if status in {"invalid", "rejected"}:
                clauses = []
                values = []
                if source_id:
                    clauses.append("source_id = ?")
                    values.append(source_id)
                where = " WHERE " + " AND ".join(clauses) if clauses else ""
                pagination = ""
                if limit is not None:
                    pagination = " LIMIT ? OFFSET ?"
                    values.extend((limit, offset))
                rows = connection.execute(
                    f"""
                    SELECT record_id, source_id, url, record_json, validation_errors,
                           processed_at
                    FROM rejected_records{where}
                    ORDER BY processed_at DESC, record_id
                    {pagination}
                    """,
                    values,
                ).fetchall()
                return [
                    {
                        "record_id": row["record_id"],
                        "validation_status": "invalid",
                        "dedup_status": "REJECTED",
                        "source_id": row["source_id"],
                        "url": row["url"],
                        "validation_errors": json.loads(row["validation_errors"]),
                        "processed_at": row["processed_at"],
                        "record": json.loads(row["record_json"]),
                    }
                    for row in rows
                ]
        raise ValueError("validation_status must be valid, accepted, invalid, or rejected")

    def get_record(self, record_id: str) -> dict[str, Any] | None:
        with self._connection() as connection:
            row = connection.execute(
                """
                SELECT record_id, source_id, url, normalized_url, dedup_status,
                       duplicate_of, record_json, processed_at
                FROM records WHERE record_id = ?
                """,
                (record_id,),
            ).fetchone()
            if row is not None:
                return {
                    "record_id": row["record_id"],
                    "validation_status": "valid",
                    "source_id": row["source_id"],
                    "url": row["url"],
                    "normalized_url": row["normalized_url"],
                    "dedup_status": row["dedup_status"],
                    "duplicate_of": row["duplicate_of"],
                    "processed_at": row["processed_at"],
                    "record": json.loads(row["record_json"]),
                }
            row = connection.execute(
                """
                SELECT record_id, source_id, url, record_json, validation_errors,
                       processed_at
                FROM rejected_records WHERE record_id = ?
                """,
                (record_id,),
            ).fetchone()
        if row is None:
            return None
        return {
            "record_id": row["record_id"],
            "validation_status": "invalid",
            "dedup_status": "REJECTED",
            "source_id": row["source_id"],
            "url": row["url"],
            "validation_errors": json.loads(row["validation_errors"]),
            "processed_at": row["processed_at"],
            "record": json.loads(row["record_json"]),
        }

    def get_duplicates(self, limit: int = 100, offset: int = 0) -> list[dict[str, Any]]:
        with self._connection() as connection:
            rows = connection.execute(
                """
                SELECT event_id, record_id, canonical_record_id, normalized_url, occurred_at
                FROM duplicate_events
                ORDER BY occurred_at DESC, event_id
                LIMIT ? OFFSET ?
                """,
                (limit, offset),
            ).fetchall()
        return [dict(row) for row in rows]

    def get_metrics(self) -> dict[str, Any]:
        with self._connection() as connection:
            counts = connection.execute(
                """
                SELECT COUNT(*) AS valid_records,
                       SUM(CASE WHEN dedup_status = 'UNIQUE' THEN 1 ELSE 0 END) AS unique_records,
                       SUM(CASE WHEN dedup_status = 'DUPLICATE' THEN 1 ELSE 0 END) AS duplicate_records
                FROM records
                """
            ).fetchone()
            rejected = connection.execute(
                "SELECT COUNT(*) FROM rejected_records"
            ).fetchone()[0]
            hotspots = connection.execute(
                """
                SELECT normalized_url, COUNT(*) AS duplicate_count
                FROM duplicate_events
                GROUP BY normalized_url
                ORDER BY duplicate_count DESC, normalized_url
                LIMIT 5
                """
            ).fetchall()

        valid = counts["valid_records"] or 0
        unique = counts["unique_records"] or 0
        duplicates = counts["duplicate_records"] or 0
        total = valid + rejected
        return {
            "total_received": total,
            "valid_records": valid,
            "unique_records": unique,
            "duplicate_records": duplicates,
            "rejected_records": rejected,
            "duplicate_rate_percent": round(duplicates / valid * 100, 2) if valid else 0.0,
            "unique_rate_percent": round(unique / valid * 100, 2) if valid else 0.0,
            "rejection_rate": round(rejected / total, 4) if total else 0.0,
            "top_duplicate_urls": [
                {
                    "normalized_url": row["normalized_url"],
                    "duplicate_count": row["duplicate_count"],
                }
                for row in hotspots
            ],
        }

    def export_records(
        self, validation_status: str | None = None
    ) -> list[dict[str, Any]]:
        return self.get_records(
            limit=None,
            offset=0,
            validation_status=validation_status or "valid",
        )
