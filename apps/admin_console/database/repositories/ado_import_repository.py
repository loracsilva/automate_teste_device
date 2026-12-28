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

"""Persists the current ADO import snapshot (parsed user stories / test
cases) so it survives a page reload or a new browser session, and stays
available to the Organograma / Fluxos screens as a shared source of test
cases -- not just in-memory state tied to one open tab.
"""

import json
import sqlite3
import time
from typing import Any

try:
    from admin_console.database.connection import db_session
except ImportError:
    from apps.admin_console.database.connection import db_session

_SNAPSHOT_ID = 1


class AdoImportRepository:
    def __init__(self):
        self._table_ready = False

    def _ensure_table(self, conn: sqlite3.Connection) -> None:
        if self._table_ready:
            return
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS ado_import_snapshot (
                id INTEGER PRIMARY KEY,
                data_json TEXT NOT NULL,
                updated_at REAL NOT NULL
            )
            """
        )
        conn.commit()
        self._table_ready = True

    def get_snapshot(self) -> dict[str, Any] | None:
        with db_session() as conn:
            self._ensure_table(conn)
            row = conn.execute(
                "SELECT data_json FROM ado_import_snapshot WHERE id = ?", (_SNAPSHOT_ID,)
            ).fetchone()
            return json.loads(row["data_json"]) if row else None

    def save_snapshot(self, user_stories: list[dict[str, Any]]) -> None:
        now = time.time()
        with db_session() as conn:
            self._ensure_table(conn)
            conn.execute(
                """
                INSERT INTO ado_import_snapshot (id, data_json, updated_at) VALUES (?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET data_json = excluded.data_json, updated_at = excluded.updated_at
                """,
                (_SNAPSHOT_ID, json.dumps(user_stories), now),
            )
            conn.commit()

    def merge_snapshot(self, new_user_stories: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Adds a freshly parsed spreadsheet's groups/cases onto whatever was
        imported before, instead of replacing it, so importing a second
        spreadsheet never erases the first one's test cases.

        A new group whose ``us_key`` already exists gets its new cases
        appended onto that existing group (cases with an ``id`` already
        present are replaced in place -- re-importing the same case updates
        it instead of duplicating it); otherwise the whole group is appended.
        """
        existing = self.get_snapshot() or []
        merged: list[dict[str, Any]] = [dict(g, cases=list(g.get("cases", []))) for g in existing]
        groups_by_key = {g["us_key"]: g for g in merged}

        for new_group in new_user_stories:
            us_key = new_group.get("us_key")
            existing_group = groups_by_key.get(us_key)
            if existing_group is None:
                new_group_copy = dict(new_group, cases=list(new_group.get("cases", [])))
                merged.append(new_group_copy)
                groups_by_key[us_key] = new_group_copy
                continue

            cases_by_id = {c["id"]: idx for idx, c in enumerate(existing_group["cases"])}
            for new_case in new_group.get("cases", []):
                existing_idx = cases_by_id.get(new_case.get("id"))
                if existing_idx is not None:
                    existing_group["cases"][existing_idx] = new_case
                else:
                    existing_group["cases"].append(new_case)
                    cases_by_id[new_case.get("id")] = len(existing_group["cases"]) - 1

        self.save_snapshot(merged)
        return merged

    def delete_case(self, case_id: str) -> list[dict[str, Any]]:
        """Removes a single test case from whichever group holds it. A group
        left with no cases is removed too."""
        existing = self.get_snapshot() or []
        updated: list[dict[str, Any]] = []
        for group in existing:
            remaining_cases = [c for c in group.get("cases", []) if c.get("id") != case_id]
            if remaining_cases:
                updated.append(dict(group, cases=remaining_cases))
        self.save_snapshot(updated)
        return updated

    def delete_group(self, us_key: str) -> list[dict[str, Any]]:
        """Removes a whole User Story group (and all its cases)."""
        existing = self.get_snapshot() or []
        updated = [g for g in existing if g.get("us_key") != us_key]
        self.save_snapshot(updated)
        return updated

    def clear_snapshot(self) -> None:
        with db_session() as conn:
            self._ensure_table(conn)
            conn.execute("DELETE FROM ado_import_snapshot WHERE id = ?", (_SNAPSHOT_ID,))
            conn.commit()


ado_import_repo = AdoImportRepository()
