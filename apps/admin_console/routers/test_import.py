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

"""Import Azure DevOps Test Plan spreadsheets and run them as Pro-profile tasks."""

from fastapi import APIRouter, File, HTTPException, UploadFile
from pydantic import BaseModel

try:
    from admin_console.database.repositories.ado_import_repository import ado_import_repo
    from admin_console.routers.tasks import run_task
    from admin_console.schemas.task_schema import RunRequest
    from admin_console.services.ado_test_import_service import (
        group_cases_by_user_story,
        parse_ado_test_plan_xlsx,
    )
except ImportError:
    from apps.admin_console.database.repositories.ado_import_repository import ado_import_repo
    from apps.admin_console.routers.tasks import run_task
    from apps.admin_console.schemas.task_schema import RunRequest
    from apps.admin_console.services.ado_test_import_service import (
        group_cases_by_user_story,
        parse_ado_test_plan_xlsx,
    )


router = APIRouter(tags=["test_import"])


class AdoStepPayload(BaseModel):
    step_no: int
    action: str
    expected_result: str


class AdoCasePayload(BaseModel):
    id: str
    title: str
    case_title: str | None = None
    us_key: str | None = None
    us_title: str | None = None
    goal: str
    expected_output: str
    area_path: str | None = None
    priority: str | None = None
    steps: list[AdoStepPayload] = []
    # User-entered, not from the spreadsheet: freeform setup/execution notes
    # and the test data ("massa") to use, merged into the goal at run time.
    context: str | None = None
    test_data: str | None = None
    # Position in a user-defined (drag-and-drop) execution sequence plan, so
    # the report can show where this run fell in that plan.
    order_index: int | None = None
    sequence_total: int | None = None


class RunImportedCasesRequest(BaseModel):
    cases: list[AdoCasePayload]
    device_serial: str | None = None


class SequenceItemPayload(BaseModel):
    """One box on the flow-chart screen: either a reusable "flow" (e.g. "Open
    the app") or an imported test case, both run the same way once in the
    chart-defined order."""

    id: str
    label: str
    kind: str  # 'flow' | 'test'
    goal: str
    expected_output: str | None = None
    context: str | None = None
    test_data: str | None = None
    order_index: int | None = None
    sequence_total: int | None = None


class RunSequenceRequest(BaseModel):
    items: list[SequenceItemPayload]
    device_serial: str | None = None


def _build_effective_goal(case: AdoCasePayload) -> str:
    sections = []
    if case.order_index and case.sequence_total:
        sections.append(
            f"Sequência de execução planejada: passo {case.order_index} de {case.sequence_total}."
        )
    if case.context and case.context.strip():
        sections.append(f"Contexto e instruções adicionais para este caso:\n{case.context.strip()}")
    sections.append(case.goal)
    if case.test_data and case.test_data.strip():
        sections.append(f"Massa de teste a utilizar nos passos acima:\n{case.test_data.strip()}")
    return "\n\n".join(sections)


def _build_sequence_goal(item: SequenceItemPayload) -> str:
    sections = []
    if item.order_index and item.sequence_total:
        sections.append(
            f"Sequência de execução planejada: passo {item.order_index} de {item.sequence_total}."
        )
    prefix = "Fluxo" if item.kind == "flow" else "Caso de teste"
    sections.append(f"{prefix}: {item.label}")
    if item.context and item.context.strip():
        sections.append(f"Contexto e instruções adicionais para este item:\n{item.context.strip()}")
    sections.append(item.goal)
    if item.test_data and item.test_data.strip():
        sections.append(f"Massa de teste a utilizar nos passos acima:\n{item.test_data.strip()}")
    return "\n\n".join(sections)


async def _resolve_device_serial(explicit: str | None) -> str | None:
    if explicit:
        return explicit
    from artemis.runtime import device_pool

    try:
        return await device_pool.select_device_async()
    except Exception:
        return None


@router.post("/api/test-import/ado/parse")
async def parse_ado_spreadsheet(file: UploadFile = File(...)):
    """Parse an uploaded ADO Test Plan "Export to Excel" workbook into test cases."""
    if not file.filename or not file.filename.lower().endswith((".xlsx", ".xlsm")):
        raise HTTPException(
            status_code=400, detail="Envie um arquivo .xlsx exportado do Test Plans do ADO."
        )
    content = await file.read()
    try:
        cases = parse_ado_test_plan_xlsx(content)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Falha ao ler a planilha: {e}")

    if not cases:
        raise HTTPException(
            status_code=400,
            detail="Nenhum caso de teste encontrado na planilha. Verifique o formato de export do ADO.",
        )
    user_stories = group_cases_by_user_story(cases)
    merged_user_stories = ado_import_repo.merge_snapshot(user_stories)
    return {"user_stories": merged_user_stories}


@router.get("/api/test-import/ado/current")
async def get_current_import():
    """Returns the last imported ADO snapshot, so it is available again after
    a page reload or in a fresh browser tab -- not just for the tab that
    uploaded it."""
    return {"user_stories": ado_import_repo.get_snapshot() or []}


@router.delete("/api/test-import/ado/current")
async def clear_current_import():
    ado_import_repo.clear_snapshot()
    return {"status": "cleared"}


@router.delete("/api/test-import/ado/case/{case_id}")
async def delete_imported_case(case_id: str):
    """Removes a single imported test case (CRUD delete), leaving the rest of
    the import untouched."""
    user_stories = ado_import_repo.delete_case(case_id)
    return {"user_stories": user_stories}


@router.delete("/api/test-import/ado/group/{us_key}")
async def delete_imported_group(us_key: str):
    """Removes a whole imported User Story group and its cases."""
    user_stories = ado_import_repo.delete_group(us_key)
    return {"user_stories": user_stories}


@router.post("/api/test-import/ado/run")
async def run_imported_cases(request: RunImportedCasesRequest):
    """Queue each selected ADO test case as its own Pro-profile Artemis run.

    Cases are submitted one at a time, each pinned to the same resolved
    device, so the FIFO task queue executes them strictly in sequence
    (never fanned out across multiple connected devices) and each one's
    result and step evidence land in its own session on the Results page.
    """
    if not request.cases:
        raise HTTPException(status_code=400, detail="Nenhum caso de teste selecionado.")

    device_serial = await _resolve_device_serial(request.device_serial)

    results = []
    for case in request.cases:
        try:
            result = await run_task(
                RunRequest(
                    goal=_build_effective_goal(case),
                    profile="pro",
                    expected_output=case.expected_output or None,
                    device_serial=device_serial,
                    ingress="ado_import",
                )
            )
            session_id = None
            if isinstance(result, dict) and result.get("tasks"):
                session_id = result["tasks"][0].get("session_id")
            results.append({"case_id": case.id, "status": "queued", "session_id": session_id})
        except HTTPException as e:
            results.append({"case_id": case.id, "status": "error", "error": e.detail})
        except Exception as e:
            results.append({"case_id": case.id, "status": "error", "error": str(e)})

    return {"results": results}


@router.post("/api/test-import/sequence/run")
async def run_sequence(request: RunSequenceRequest):
    """Queue an organogram-defined mix of reusable flows and test cases.

    Each box (flow or test) is submitted one at a time, all pinned to the
    same resolved device, so they run strictly in the chart-defined order on
    a single device -- the same sequencing guarantee as the ADO batch runner.
    """
    if not request.items:
        raise HTTPException(status_code=400, detail="Nenhum item na sequência.")

    device_serial = await _resolve_device_serial(request.device_serial)

    results = []
    for item in request.items:
        try:
            result = await run_task(
                RunRequest(
                    goal=_build_sequence_goal(item),
                    profile="pro",
                    expected_output=item.expected_output or None,
                    device_serial=device_serial,
                    ingress="flow_sequence",
                )
            )
            session_id = None
            if isinstance(result, dict) and result.get("tasks"):
                session_id = result["tasks"][0].get("session_id")
            results.append({"case_id": item.id, "status": "queued", "session_id": session_id})
        except HTTPException as e:
            results.append({"case_id": item.id, "status": "error", "error": e.detail})
        except Exception as e:
            results.append({"case_id": item.id, "status": "error", "error": str(e)})

    return {"results": results}
