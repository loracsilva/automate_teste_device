# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Reusable "flow" blocks (e.g. "Open the app") that double as execution-order
building blocks alongside imported test cases on the flow-chart screen.
"""

import json
import sqlite3
import time
import uuid
from typing import Any

try:
    from admin_console.database.connection import db_session
except ImportError:
    from apps.admin_console.database.connection import db_session


class FlowRepository:
    def __init__(self):
        self._table_ready = False

    def _ensure_table(self, conn: sqlite3.Connection) -> None:
        if self._table_ready:
            return
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS test_flows (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                steps_json TEXT NOT NULL,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL
            )
            """
        )
        conn.commit()
        self._table_ready = True

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "name": row["name"],
            "steps": json.loads(row["steps_json"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def list_flows(self) -> list[dict[str, Any]]:
        with db_session() as conn:
            self._ensure_table(conn)
            rows = conn.execute("SELECT * FROM test_flows ORDER BY created_at ASC").fetchall()
            return [self._row_to_dict(r) for r in rows]

    def create_flow(self, name: str, steps: list[dict[str, Any]]) -> dict[str, Any]:
        flow_id = str(uuid.uuid4())
        now = time.time()
        with db_session() as conn:
            self._ensure_table(conn)
            conn.execute(
                "INSERT INTO test_flows (id, name, steps_json, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
                (flow_id, name, json.dumps(steps), now, now),
            )
            conn.commit()
        return {"id": flow_id, "name": name, "steps": steps, "created_at": now, "updated_at": now}

    def update_flow(
        self, flow_id: str, name: str, steps: list[dict[str, Any]]
    ) -> dict[str, Any] | None:
        now = time.time()
        with db_session() as conn:
            self._ensure_table(conn)
            cursor = conn.execute(
                "UPDATE test_flows SET name = ?, steps_json = ?, updated_at = ? WHERE id = ?",
                (name, json.dumps(steps), now, flow_id),
            )
            conn.commit()
            if cursor.rowcount == 0:
                return None
            row = conn.execute("SELECT * FROM test_flows WHERE id = ?", (flow_id,)).fetchone()
            return self._row_to_dict(row) if row else None

    def delete_flow(self, flow_id: str) -> bool:
        with db_session() as conn:
            self._ensure_table(conn)
            cursor = conn.execute("DELETE FROM test_flows WHERE id = ?", (flow_id,))
            conn.commit()
            return cursor.rowcount > 0


flow_repo = FlowRepository()
