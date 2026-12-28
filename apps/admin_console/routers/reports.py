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

import time

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import HTMLResponse

try:
    from admin_console.database.repositories.session_repository import session_repo
    from admin_console.services.report_service import build_report_data, render_report_html
except ImportError:
    from apps.admin_console.database.repositories.session_repository import session_repo
    from apps.admin_console.services.report_service import build_report_data, render_report_html

router = APIRouter(tags=["reports"])


@router.get("/api/reports/export")
async def export_report(session_ids: str | None = Query(default=None)):
    """Self-contained HTML test report (summary, per-test steps, screenshots,
    durations and errors) for the given sessions, or every session when
    ``session_ids`` is omitted. Served as a downloadable attachment.
    """
    if session_ids:
        ids = [s for s in session_ids.split(",") if s.strip()]
    else:
        ids = [str(r["session_id"]) for r in session_repo.get_all_sessions()]

    if not ids:
        raise HTTPException(status_code=404, detail="No sessions to report")

    data = build_report_data(ids)
    title = "Relatório de Testes — Artemis QA"
    html_content = render_report_html(data, title=title)
    filename = f"artemis-relatorio-{time.strftime('%Y%m%d-%H%M%S')}.html"
    return HTMLResponse(
        content=html_content,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
