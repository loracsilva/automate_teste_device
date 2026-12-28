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

"""CRUD for reusable "flow" blocks (e.g. "Open the app"), used as prerequisite
building blocks on the flow-chart execution-order screen."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

try:
    from admin_console.database.repositories.flow_repository import flow_repo
except ImportError:
    from apps.admin_console.database.repositories.flow_repository import flow_repo


router = APIRouter(tags=["flows"])


class FlowStepPayload(BaseModel):
    step_no: int
    action: str
    expected_result: str | None = None


class FlowPayload(BaseModel):
    name: str
    steps: list[FlowStepPayload] = []


@router.get("/api/flows")
async def list_flows():
    return {"flows": flow_repo.list_flows()}


@router.post("/api/flows")
async def create_flow(payload: FlowPayload):
    if not payload.name.strip():
        raise HTTPException(status_code=400, detail="Nome do fluxo é obrigatório.")
    steps = [s.model_dump() for s in payload.steps]
    return flow_repo.create_flow(payload.name.strip(), steps)


@router.put("/api/flows/{flow_id}")
async def update_flow(flow_id: str, payload: FlowPayload):
    if not payload.name.strip():
        raise HTTPException(status_code=400, detail="Nome do fluxo é obrigatório.")
    steps = [s.model_dump() for s in payload.steps]
    updated = flow_repo.update_flow(flow_id, payload.name.strip(), steps)
    if not updated:
        raise HTTPException(status_code=404, detail="Fluxo não encontrado.")
    return updated


@router.delete("/api/flows/{flow_id}")
async def delete_flow(flow_id: str):
    ok = flow_repo.delete_flow(flow_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Fluxo não encontrado.")
    return {"status": "deleted"}
