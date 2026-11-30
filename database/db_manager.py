import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any


class Database:
    """SQLite persistence using the existing Phase 1 schema."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        return connection

    def initialize(self) -> None:
        with closing(self.connect()) as connection, connection:
            connection.execute(
                """CREATE TABLE IF NOT EXISTS scan_results(
                    event_id INTEGER PRIMARY KEY,
                    status TEXT NOT NULL,
                    http_status INTEGER,
                    event_name TEXT,
                    registration_end_at TEXT,
                    event_start_at TEXT,
                    event_status_code TEXT,
                    current_uid_registered INTEGER,
                    note TEXT,
                    scanned_at_utc TEXT,
                    raw_json TEXT
                )"""
            )
            connection.execute(
                """CREATE TABLE IF NOT EXISTS registration_results(
                    event_id INTEGER PRIMARY KEY,
                    registration_status TEXT NOT NULL,
                    http_status INTEGER,
                    response_event_player_id INTEGER,
                    response_uid TEXT,
                    verified_by_detail INTEGER,
                    note TEXT,
                    registered_at_utc TEXT
                )"""
            )

    def upsert_scan_result(self, result: Any) -> None:
        data = result.to_dict()
        with closing(self.connect()) as connection, connection:
            connection.execute(
                """INSERT INTO scan_results VALUES(?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(event_id) DO UPDATE SET
                    status=excluded.status,
                    http_status=excluded.http_status,
                    event_name=excluded.event_name,
                    registration_end_at=excluded.registration_end_at,
                    event_start_at=excluded.event_start_at,
                    event_status_code=excluded.event_status_code,
                    current_uid_registered=excluded.current_uid_registered,
                    note=excluded.note,
                    scanned_at_utc=excluded.scanned_at_utc,
                    raw_json=excluded.raw_json""",
                (
                    data["event_id"], data["status"], data["http_status"],
                    data["event_name"], data["registration_end_at"],
                    data["event_start_at"], str(data["event_status_code"]),
                    None if data["current_uid_registered"] is None else int(data["current_uid_registered"]),
                    data["note"], data["scanned_at_utc"],
                    json.dumps(data, ensure_ascii=False),
                ),
            )

    def upsert_registration_result(self, result: Any) -> None:
        data = result.to_dict()
        with closing(self.connect()) as connection, connection:
            connection.execute(
                """INSERT INTO registration_results VALUES(?,?,?,?,?,?,?,?)
                ON CONFLICT(event_id) DO UPDATE SET
                    registration_status=excluded.registration_status,
                    http_status=excluded.http_status,
                    response_event_player_id=excluded.response_event_player_id,
                    response_uid=excluded.response_uid,
                    verified_by_detail=excluded.verified_by_detail,
                    note=excluded.note,
                    registered_at_utc=excluded.registered_at_utc""",
                (
                    data["event_id"], data["registration_status"], data["http_status"],
                    data["response_event_player_id"], data["response_uid"],
                    None if data["verified_by_detail"] is None else int(data["verified_by_detail"]),
                    data["note"], data["registered_at_utc"],
                ),
            )

    def get_registration_result(self, event_id: int) -> dict[str, Any] | None:
        with closing(self.connect()) as connection, connection:
            row = connection.execute(
                "SELECT * FROM registration_results WHERE event_id = ?",
                (event_id,),
            ).fetchone()
            return dict(row) if row is not None else None

    def list_registration_results(self) -> list[dict[str, Any]]:
        with closing(self.connect()) as connection, connection:
            rows = connection.execute(
                "SELECT * FROM registration_results ORDER BY event_id"
            ).fetchall()
            return [dict(row) for row in rows]
